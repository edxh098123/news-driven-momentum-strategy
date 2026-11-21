"""Interpretable numerical candidates and PIT company-date panels; no fitting."""
import numpy as np
import pandas as pd
from .model import utc_evidence


def numerical_surprise(actual,expected):
    """Only comparable, known-at observations; no future consensus reconstruction."""
    keys=('currency','unit','measure','period','share_basis')
    if any(pd.isna(actual.get(k)) or pd.isna(expected.get(k)) or actual.get(k)!=expected.get(k) for k in keys):
        return {'surprise':np.nan,'status':'incompatible_or_missing_basis'}
    a=utc_evidence(actual.get('available_at'))
    e=utc_evidence(expected.get('available_at'))
    if pd.isna(a) or pd.isna(e) or not e<a:
        return {'surprise':np.nan,'status':'expectation_not_proven_prior'}
    if pd.isna(actual.get('value')) or pd.isna(expected.get('value')):
        return {'surprise':np.nan,'status':'missing_value'}
    return {'surprise':actual['value']-expected['value'],'status':'derived_observed_comparable_values'}


def historical_base_panel(members,calendar):
    rows=[]
    for m in members.itertuples():
        dates=calendar[(calendar>=m.mbrstartdt)&(calendar<=m.mbrenddt)]
        rows.extend((int(m.permno),d) for d in dates)
    return pd.DataFrame(rows,columns=['permno','date']).drop_duplicates().sort_values(['date','permno']).reset_index(drop=True)


def to_company_date_panel(base,events,clock,sources,coverage=None,prices=None,sentiment_scales=None):
    """LEFT JOIN onto ALL PIT members. Unknown coverage is never labeled no-news."""
    if 'pit_evidence_level' in events:
        return tiered_company_features(base,events,clock,sources,coverage,prices)
    base=base[['permno','date']].drop_duplicates().copy();base['date']=pd.to_datetime(base.date)
    parts=[]
    for source in sources:
        x=base.assign(source=source)
        if coverage is not None and len(coverage):
            c=coverage[coverage.source==source].copy();c['date']=pd.to_datetime(c.date)
            if c.duplicated(['permno','date','source']).any():raise ValueError('Ambiguous coverage evidence')
            x=x.merge(c,on=['permno','date','source'],how='left')
        if 'coverage_status' not in x:x['coverage_status']='coverage_gap'
        x['coverage_status']=x.coverage_status.fillna('coverage_gap')
        rows=[];s=events[(events.source==source)&events.permno.notna()].copy()
        for row in x.itertuples():
            loc=clock.sessions.get_indexer([row.date])[0]
            close=clock.closes[loc] if loc>=0 else pd.NaT
            # Reconstruct as-of state separately at every close, including revision selection.
            eligible=s[s.pit_eligible & (s.available_at_utc<close)].copy() if pd.notna(close) else s.iloc[:0]
            eligible=eligible.sort_values(['available_at_utc','event_uid']).drop_duplicates(['source','source_event_id','source_entity_id','permno','event_type'],keep='last')
            eligible=eligible[(eligible.permno==row.permno)&(eligible.signal_session==row.date)]
            count=eligible.source_event_id.nunique();known=row.coverage_status=='covered'
            rows.append(dict(permno=row.permno,date=row.date,source=source,news_count=count if count or known else pd.NA,
                has_news=bool(count) if count or known else pd.NA,
                coverage_status=row.coverage_status,news_state='identified_news' if count else ('no_identified_news' if known else row.coverage_status),
                sentiment_raw_mean=eligible.groupby('source_event_id').sentiment_raw.mean().mean() if len(eligible) else np.nan,
                sentiment_missing_reason='no_valid_score' if eligible.sentiment_raw.dropna().empty else None))
        parts.append(pd.DataFrame(rows))
    panel=pd.concat(parts,ignore_index=True) if parts else base
    if prices is not None:
        p=prices.rename(columns={'dlycaldt':'date'}).copy();p['date']=pd.to_datetime(p.date)
        if p.duplicated(['permno','date']).any():raise ValueError('Duplicate CRSP observations')
        keep=[c for c in ('permno','date','dlyret','dlyvol','dlyretmissflg','dlyretdurflg','dlydelflg') if c in p]
        panel=panel.merge(p[keep],on=['permno','date'],how='left')
        invalid=panel.dlyret.isna()
        if 'dlyretdurflg' in panel:invalid|=panel.dlyretdurflg.fillna('').str.startswith('P')
        panel['price_observation_status']=np.where(invalid,'unresolved_or_multiperiod','observed_total_return')
        panel['move_condition']='unknown'
        valid=~invalid
        news=panel.news_state.eq('identified_news');no=panel.news_state.eq('no_identified_news')
        sentiment_scales=sentiment_scales or {}
        neutral=panel.source.map({k:v['neutral'] for k,v in sentiment_scales.items() if v.get('evidence')})
        for sign,condition in [('positive',panel.sentiment_raw_mean>neutral),('negative',panel.sentiment_raw_mean<neutral)]:
            # No score direction is inferred without an explicitly documented vendor scale.
            for move,up in [('up',panel.dlyret>0),('down',panel.dlyret<0)]:
                panel.loc[valid&news&neutral.notna()&condition&up,'move_condition']=sign+'_news_'+move
        for move,up in [('up',panel.dlyret>0),('down',panel.dlyret<0)]:panel.loc[valid&no&up,'move_condition']='no_news_'+move
    return panel


def category_features(events):
    if 'pit_evidence_level' in events:return tiered_category_features(events)
    if events.empty:return pd.DataFrame(columns=['source','permno','signal_session','economic_themes','event_count','sentiment_raw_mean'])
    e=events[events.pit_eligible].sort_values(['available_at_utc','event_uid']).drop_duplicates(
        ['source','source_event_id','source_entity_id','permno','signal_session'],keep='last').explode('economic_themes')
    return e.groupby(['source','permno','signal_session','economic_themes'],dropna=False).agg(
        event_count=('event_uid','nunique'),sentiment_raw_mean=('sentiment_raw','mean')).reset_index()


def observed_price_context(prices,lookback=20,calendar=None,market=None):
    """Derived at-close context. Unknown/multiperiod returns stay unknown; no valuation repair."""
    x=prices.sort_values(['permno','dlycaldt']).copy()
    if calendar is not None:
        index=pd.MultiIndex.from_product([x.permno.unique(),pd.DatetimeIndex(calendar)],names=['permno','dlycaldt'])
        x=x.set_index(['permno','dlycaldt']).reindex(index).reset_index()
    valid=x.dlyret.notna() & ~x.dlyretdurflg.fillna('').str.startswith('P')
    x['observed_single_session_return']=x.dlyret.where(valid)
    g=x.groupby('permno').observed_single_session_return
    prior_sd=g.transform(lambda y:y.shift(1).rolling(lookback,min_periods=lookback).std())
    x['return_standardized_by_prior_vol']=x.observed_single_session_return/prior_sd.where(prior_sd>0)
    if 'dlyvol' in x:
        vol=x.groupby('permno').dlyvol
        avg=vol.transform(lambda y:y.shift(1).rolling(lookback,min_periods=lookback).mean())
        sd=vol.transform(lambda y:y.shift(1).rolling(lookback,min_periods=lookback).std())
        x['volume_standardized_by_prior_history']=(x.dlyvol-avg)/sd.where(sd>0)
    x['context_status']=np.where(prior_sd.notna(),'observed_past_window','insufficient_history')
    x['feat_price_observed_return']=x.observed_single_session_return
    x['feat_price_prior_valid20']=g.transform(lambda y:y.shift(1).rolling(20,min_periods=1).count())
    x['feat_price_prior_valid252']=g.transform(lambda y:y.shift(1).rolling(252,min_periods=1).count())
    x['feat_price_rolling_vol20']=prior_sd*np.sqrt(252)
    x['feat_price_rolling_vol252']=g.transform(lambda y:y.shift(1).rolling(252,min_periods=252).std())*np.sqrt(252)
    x['feat_price_abnormal_return_prior20']=x.observed_single_session_return-g.transform(lambda y:y.shift(1).rolling(20,min_periods=20).mean())
    x['feat_price_abnormal_volume']=x.get('volume_standardized_by_prior_history',np.nan)
    x['feat_price_abnormal_return_market']=x.observed_single_session_return-x.dlycaldt.map(market) if market is not None else np.nan
    # A missing/multiperiod return breaks a scale-free wealth segment; never invent daily returns.
    x['_segment']=x.groupby('permno').observed_single_session_return.transform(lambda y:y.isna().cumsum())
    x['_wealth']=(1+x.observed_single_session_return).groupby([x.permno,x._segment]).cumprod()
    for n in (20,60,252):
        ma=x.groupby(['permno','_segment'])._wealth.transform(lambda y:y.rolling(n,min_periods=n).mean())
        x[f'feat_price_total_return_ma{n}']=ma
        x[f'feat_price_relative_to_ma{n}']=x._wealth/ma-1
    return x.drop(columns=['_segment','_wealth'])


def future_return_labels(prices,calendar,horizons=(1,5,21,63)):
    """Separate evaluation labels; caller must never merge these into historical features."""
    x=prices.sort_values(['permno','dlycaldt']).copy();rows=[]
    for permno,g in x.groupby('permno'):
        g=g.set_index('dlycaldt').reindex(pd.DatetimeIndex(calendar)).rename_axis('dlycaldt').reset_index()
        r=g.dlyret.where(~g.dlyretdurflg.fillna('').str.startswith('P'))
        for h in horizons:
            values=pd.concat([r.shift(-k) for k in range(1,h+1)],axis=1)
            label=(1+values).prod(axis=1,min_count=h)-1
            for date,value in zip(g.dlycaldt,label):rows.append(dict(permno=permno,date=date,horizon=h,future_return_label=value))
    return pd.DataFrame(rows)


def event_candidates(events):
    """Actual observed numeric/text candidates with field evidence; no unknown version backfill."""
    import re
    x=events.copy();derived=[]
    for row in x.to_dict('records'):
        text=row.get('semantic_text') or '';numeric=row.get('structured_numeric') or {}
        numbers={k:v for k,v in numeric.items() if isinstance(v,(int,float,np.integer,np.floating)) and np.isfinite(v)}
        analytics={k:row.get(k) for k in ('sentiment_raw','relevance_raw','novelty_raw','event_similarity_days_raw') if pd.notna(row.get(k))}
        similarity=row.get('historical_similarity_max')
        field=row.get('field_pit') or {};semantic=field.get('semantic_text',{})
        item=dict(semantic_feature_level=semantic.get('level','EXPLORATORY'),
           numerical_feature_level=field.get('structured_numeric',{}).get('level','EXPLORATORY'),
           feat_semantic_char_count=len(text) if text else np.nan,
           feat_numeric_mention_count=len(row.get('numeric_mentions',[])) if text else np.nan,
           feat_negation_count=len(re.findall(r'\b(?:not|no|never|neither|without)\b',text,re.I)) if text else np.nan,
           feat_guidance_mention_count=len(re.findall(r'\b(?:guidance|outlook|expect|forecast)\w*\b',text,re.I)) if text else np.nan,
           feat_risk_mention_count=len(re.findall(r'\b(?:risk|uncertain|covenant|liability)\w*\b',text,re.I)) if text else np.nan,
           observed_numeric_feature_count=len(numbers)+len(analytics),observed_analytics_feature_count=len(analytics),
           feat_lexical_novelty_proxy=(1-float(similarity)) if similarity is not None and pd.notna(similarity) else np.nan,
           diffusion_feature_level=semantic.get('level','EXPLORATORY'),diffusion_scope='bounded_observed_sample_not_complete_attention',
           text_sample_scope=row.get('text_sample_scope','source_provided_summary_or_headline'),
           document_observation_count=1,feature_not_backtest_ready=(row.get('pit_evidence_level')!='STRICT'))
        for k,v in numbers.items():item['num_'+k]=v
        item['feat_net_buy_fraction_of_float']=np.nan  # No point-in-time float supplied; no invented denominator.
        item['feat_earnings_surprise']=np.nan  # No currency/unit/period-compatible prior consensus supplied.
        derived.append(item)
    if not derived:return x
    x['numerical_branch_available']=[v['observed_numeric_feature_count']>0 for v in derived]
    for c in sorted(set().union(*(d.keys() for d in derived))):x[c]=[d.get(c,np.nan) for d in derived]
    return x


def tiered_company_features(base,events,clock,sources,coverage=None,prices=None):
    """Real at-close field-safe aggregates, separate STRICT and CONSERVATIVE tables.

    Empty/unknown coverage never creates zero-news observations. Unknown-version text
    can appear in an EXPLORATORY event table but never in this historical panel.
    """
    from .pit import RANK
    parts=[];base=base[['permno','date']].drop_duplicates().copy();base['date']=pd.to_datetime(base.date)
    for source in sources:
        s=events[(events.source==source)&events.permno.notna()].copy()
        for level in ('STRICT','CONSERVATIVE'):
            eligible=s[s.pit_evidence_level.map(lambda z:RANK.get(z,2)<=RANK[level]) & s.trading_usable_time.notna()]
            eligible=eligible.sort_values(['trading_usable_time','event_uid']).drop_duplicates(['source_record_id','source_entity_id','permno','signal_session'],keep='last')
            rows=[]
            for (permno,date),g in eligible.groupby(['permno','signal_session']):
                loc=clock.sessions.get_indexer([date])[0]
                if loc<0:continue
                close=clock.closes[loc];g=g[g.trading_usable_time<close]
                if g.empty:continue
                observed=g.source_record_id.nunique()
                r=dict(permno=permno,date=date,news_count=observed,has_news=True,metadata_event_count=observed)
                for group,cols in [('semantic_text',['feat_semantic_char_count','feat_numeric_mention_count','feat_negation_count','feat_guidance_mention_count','feat_risk_mention_count']),
                                   ('structured_numeric',[c for c in events if c.startswith('num_')])]:
                    allowed=g[g.field_pit.map(lambda d:RANK[d[group]['level']]<=RANK[level] and pd.notna(d[group]['usable_at']) and d[group]['usable_at']<close)]
                    if group=='semantic_text':allowed=allowed[allowed.feat_semantic_char_count.notna() & (allowed.feat_semantic_char_count>0)]
                    else:allowed=allowed[allowed.observed_numeric_feature_count>0]
                    r['semantic_event_count' if group=='semantic_text' else 'numerical_event_count']=allowed.source_record_id.nunique()
                    for col in cols:r[col]=allowed[col].sum(min_count=1) if col in allowed else np.nan
                rows.append(r)
            f=pd.DataFrame(rows) if rows else pd.DataFrame(columns=['permno','date','news_count','has_news','metadata_event_count','semantic_event_count','numerical_event_count'])
            f['date']=pd.to_datetime(f.date)
            x=base.merge(f,on=['permno','date'],how='left').assign(source=source,pit_evidence_level=level)
            x['observation_scope']={'ciq_keydev':'vendor_entry_metadata_not_first_public_disclosure','ciq_transcripts':'header_creation_metadata_not_text_publication','ibes':'US_activation_DATE_metadata_not_verified_value_version','ravenpack':'original_receipt_with_uncertified_entity_analytics'}.get(source,'original_accession_under_conservative_publication_bound')
            c=coverage[coverage.source==source] if coverage is not None and len(coverage) else pd.DataFrame()
            if len(c):x=x.merge(c,on=['source','permno','date'],how='left')
            if 'coverage_status' not in x:x['coverage_status']='coverage_gap'
            x['coverage_status']=x.coverage_status.fillna('coverage_gap')
            known=x.coverage_status.eq('covered');identified=pd.to_numeric(x.news_count,errors='coerce').fillna(0)>0
            x.loc[known & ~identified,['news_count','metadata_event_count']]=0
            x['has_news']=x.news_count.map(lambda v:bool(v) if pd.notna(v) else pd.NA)
            x['news_state']=np.where(identified,'identified_news',np.where(known,'no_identified_news',x.coverage_status))
            x['has_actual_news_features']=identified;x['sentiment_raw_mean']=np.nan
            for col in x:
                if col.startswith('feat_') or col.startswith('num_') or col in ('news_count','metadata_event_count','semantic_event_count','numerical_event_count'):
                    x[col]=pd.to_numeric(x[col],errors='coerce').astype(float)
            x['has_news']=x.has_news.astype('boolean')
            parts.append(x)
    out=pd.concat(parts,ignore_index=True) if parts else pd.DataFrame()
    if prices is not None and len(out):
        p=prices.rename(columns={'dlycaldt':'date'}).copy();p['date']=pd.to_datetime(p.date)
        cols=['permno','date']+[c for c in p if c.startswith('feat_price_') or c=='context_status']
        out=out.merge(p[cols],on=['permno','date'],how='left')
        out['news_price_move_condition']='unknown'
        ret='feat_price_observed_return'
        if ret in out:
            identified=out.news_state.eq('identified_news');known_no=out.news_state.eq('no_identified_news')
            out.loc[identified&(out[ret]>0),'news_price_move_condition']='identified_news_up'
            out.loc[identified&(out[ret]<0),'news_price_move_condition']='identified_news_down'
            out.loc[known_no&(out[ret]>0),'news_price_move_condition']='no_identified_news_up'
            out.loc[known_no&(out[ret]<0),'news_price_move_condition']='no_identified_news_down'
    return out


def tiered_category_features(events):
    rows=[]
    for row in events.to_dict('records'):
        level=row.get('pit_evidence_level');proof=(row.get('field_pit') or {}).get('event_type',{})
        if level not in ('STRICT','CONSERVATIVE') or proof.get('level') not in ('STRICT','CONSERVATIVE') or pd.isna(row.get('permno')):continue
        rows.append(dict(source=row['source'],permno=row['permno'],signal_session=row.get('signal_session'),
                         category=str(row.get('event_type')),pit_evidence_level='CONSERVATIVE',source_record_id=row['source_record_id']))
    if not rows:return pd.DataFrame(columns=['source','permno','signal_session','category','pit_evidence_level','event_count'])
    return pd.DataFrame(rows).groupby(['source','permno','signal_session','category','pit_evidence_level']).source_record_id.nunique().rename('event_count').reset_index()
