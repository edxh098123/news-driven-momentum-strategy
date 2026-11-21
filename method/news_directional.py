"""Fixed News-Only 21/252 directional score and independent signed portfolios.

Monthly is primary. Archive-complete coverage is an explicit research assumption, not
independent evidence that a vendor observed every news item. UNKNOWN stays NaN.
"""
import numpy as np
import pandas as pd
from method.signals import formation_dates


def source_score(positive,negative,total,coverage,window=21,baseline=252):
    valid=coverage.reindex_like(total).fillna(False).astype(bool)
    # Preceding 252 sessions exclude the entire current formation window.
    prior=total.where(valid).shift(window).rolling(baseline,min_periods=baseline).sum()*window/baseline
    pos=positive.where(valid).rolling(window,min_periods=window).sum()
    neg=negative.where(valid).rolling(window,min_periods=window).sum()
    good=valid.astype(int).rolling(window+baseline,min_periods=window+baseline).sum().eq(window+baseline)
    return ((pos-neg)/(1+prior)).where(good),prior,pos+neg


def signed_standardize(frame):
    """Divide by cross-sectional RMS without centering: signs cannot be reversed."""
    scale=np.sqrt(frame.pow(2).mean(axis=1)).replace(0,1.)
    return frame.div(scale,axis=0)


def build_scores(daily,coverage,calendar,permnos,version,ablation='directional'):
    sources={};details=[]
    fixed_sources=('sec_insiders',) if version=='A' else ('ravenpack','sec_insiders')
    for source in fixed_sources:
        cov=coverage[source]
        g=daily[(daily.source==source)&(daily.version==version)]
        def matrix(c):
            return g.pivot_table(index='date',columns='permno',values=c,aggfunc='sum').reindex(index=calendar,columns=permnos).fillna(0).where(cov)
        p,n,t=matrix('positive'),matrix('negative'),matrix('total')
        if version=='A' and source=='sec_insiders':p=p*0.;n=n*0.  # public-market/security context not verified
        score,prior,count=source_score(p,n,t,cov)
        if ablation=='novelty' and source=='ravenpack':
            novel=matrix('novel_net').where(cov).rolling(21,min_periods=21).sum()
            # A fixed direction-preserving novelty gate: retain only sign-consistent novel evidence.
            score=score.where((novel*score)>0)
        elif ablation=='attention':
            activity=t.rolling(21,min_periods=21).sum()
            score=score*(np.log1p(activity)/(1+prior))
        elif ablation not in ('directional','novelty'):raise ValueError('Unsupported ablation')
        # A measured zero net direction remains neutral. Missing coverage remains NaN.
        sources[source]=signed_standardize(score)
    if not sources:return pd.DataFrame(np.nan,index=calendar,columns=permnos),sources
    # Every fixed source must have qualified archive-window coverage. An UNKNOWN
    # source is never silently set to zero or replaced by another source. Measured
    # neutral source scores may contribute zero; at least one nonzero direction is required.
    stack=np.stack([s.to_numpy(dtype=float) for s in sources.values()]);count=np.isfinite(stack).sum(axis=0)
    values=np.nansum(stack,axis=0)/len(sources)
    valid=(count==len(sources)) & (np.nan_to_num(np.abs(stack),nan=0).sum(axis=0)>0)
    values[~valid]=np.nan
    return pd.DataFrame(values,index=calendar,columns=permnos),sources


def directional_weights(signal,eligible,count=10,book='long_short'):
    if book not in ('long_only','short_only','long_short'):raise ValueError(book)
    s=signal[signal.index.isin(eligible)].dropna().sort_index()
    long=s[s>0].sort_values(ascending=False,kind='stable').head(count)
    short=s[s<0].sort_values(ascending=True,kind='stable').head(count)
    unit=(.5 if book=='long_short' else 1.)/count
    w=pd.concat([pd.Series(unit,index=long.index) if book!='short_only' else pd.Series(dtype=float),
                 pd.Series(-unit,index=short.index) if book!='long_only' else pd.Series(dtype=float)])
    return w,len(s)


def coverage_matrices(reports,links,calendar,permnos):
    result={}
    for source in ('ravenpack','sec_insiders','ciq_keydev','ciq_transcripts','sec','ibes'):
        cov=pd.DataFrame(False,index=calendar,columns=permnos)
        complete=reports[(reports.source==source)&reports.status.eq('archive_query_complete')]
        completed_days=pd.Series(False,index=calendar)
        for r in complete.itertuples():
            completed_days.loc[(calendar>=pd.Timestamp(r.start))&(calendar<pd.Timestamp(r.stop))]=True
        src=links[links.source==source]
        ambiguous=pd.DataFrame(False,index=calendar,columns=permnos)
        for entity,g in src.groupby('source_entity_id'):
            per_security={}
            for permno,rows in g.groupby('permno'):
                covered=np.zeros(len(calendar),dtype=bool)
                for link in rows.itertuples():covered|=(calendar>=link.valid_from)&(calendar<=link.valid_to)
                per_security[int(permno)]=covered
            multiple=sum(per_security.values(),np.zeros(len(calendar),dtype=int))>1
            for permno,mask in per_security.items():
                cov.loc[calendar[mask],permno]=True
                ambiguous.loc[calendar[mask&multiple],permno]=True
        cov=cov.mul(completed_days,axis=0)&~ambiguous
        result[source]=cov
    return result


def news_formation_dates(calendar,frequency):
    """Existing weekly/monthly boundaries; quarterly/yearly last completed session."""
    if frequency in ('weekly','monthly'):return formation_dates(calendar,frequency)
    if frequency not in ('quarterly','annual'):raise ValueError(frequency)
    periods=calendar.to_period('Q' if frequency=='quarterly' else 'Y')
    return pd.DatetimeIndex(pd.Series(calendar,index=calendar).groupby(periods).max().values)
