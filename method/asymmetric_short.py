"""Prespecified causal short features and constrained allocation."""
import numpy as np
import pandas as pd
from .price_variants import monthly_returns
from .short_diagnostics import INDEX


def residual_history(returns,market,calendar,lookback=36):
    """Monthly market-model one-step residual; coefficients use prior 36 months."""
    stock=monthly_returns(returns,calendar);m=(1+market.reindex(calendar)).groupby(calendar.to_period('M')).prod(min_count=1)-1
    m=m.where(market.reindex(calendar).notna().groupby(calendar.to_period('M')).all()).reindex(stock.index)
    x=stock.to_numpy(float);v=m.to_numpy(float);out=np.full(x.shape,np.nan)
    for i in range(lookback,len(stock)):
        past=x[i-lookback:i];z=v[i-lookback:i]
        if not np.isfinite(z).all() or not np.isfinite(v[i]):continue
        valid=np.isfinite(past).all(axis=0)&np.isfinite(x[i]);X=np.c_[np.ones(lookback),z]
        if valid.any() and np.linalg.matrix_rank(X)==2:
            coef=np.linalg.lstsq(X,past[:,valid],rcond=None)[0];out[i,valid]=x[i,valid]-np.array([1.,v[i]])@coef
    return pd.DataFrame(out,index=stock.index,columns=stock.columns)


def residual_intermediate(residual,calendar,date):
    marks=pd.Series(calendar,index=calendar).groupby(calendar.to_period('M')).max();marks=marks[marks<=date]
    if len(marks)<13:return pd.Series(dtype=float)
    left,right=marks.iloc[-13].to_period('M'),marks.iloc[-7].to_period('M');r=residual.loc[(residual.index>left)&(residual.index<=right)]
    return r.sum().where(r.notna().all())


def recent_six(returns,calendar,date):
    marks=pd.Series(calendar,index=calendar).groupby(calendar.to_period('M')).max();marks=marks[marks<=date]
    if len(marks)<7:return pd.Series(dtype=float)
    x=returns.loc[(returns.index>marks.iloc[-7])&(returns.index<=marks.iloc[-1])]
    return ((1+x).prod()-1).where(x.notna().all())


def recent_residual_six(residual,calendar,date):
    marks=pd.Series(calendar,index=calendar).groupby(calendar.to_period('M')).max();marks=marks[marks<=date]
    if len(marks)<7:return pd.Series(dtype=float)
    left,right=marks.iloc[-7].to_period('M'),marks.iloc[-1].to_period('M')
    x=residual.loc[(residual.index>left)&(residual.index<=right)]
    return x.sum().where(x.notna().all())


def risk_features(returns,market,date,lookback=252,min_obs=126):
    """One-factor OLS beta and residual volatility, on past observed daily returns."""
    x=returns.loc[:date].tail(lookback);m=market.reindex(x.index);x=x.loc[m.notna()];m=m.dropna()
    ok=x.notna();n=ok.sum();y=x.fillna(0.);xm=ok.mul(m,axis=0);sy=y.sum();sx=xm.sum();sxx=xm.mul(m,axis=0).sum();sxy=y.mul(m,axis=0).sum();syy=(y*y).sum()
    den=sxx-sx*sx/n.replace(0,np.nan);beta=((sxy-sx*sy/n.replace(0,np.nan))/den).where((n>=min_obs)&(den>1e-14))
    sse=syy-sy*sy/n.replace(0,np.nan)-beta*(sxy-sx*sy/n.replace(0,np.nan));ivol=np.sqrt((sse.clip(lower=0)/(n-2))*252).where(beta.notna())
    return beta,ivol


def cap_weights(raw,cap=.05,total=.5):
    """Cap a normalized allocation, leaving unallocated amount for index hedge."""
    x=raw.replace([np.inf,-np.inf],np.nan).dropna();x=x[x>0]
    if x.empty:return x
    return (x/x.sum()*total).clip(upper=cap)


def covariance_weights(returns,ids,cap=.05):
    """Past-only 50% diagonal shrinkage; nonnegative inverse-covariance weights."""
    x=returns.reindex(columns=ids).dropna()
    if len(x)<126:return pd.Series(dtype=float)
    cov=x.cov().to_numpy();cov=.5*cov+.5*np.diag(np.diag(cov));inv=np.linalg.pinv(cov)@np.ones(len(ids));inv=np.maximum(inv,0.)
    return cap_weights(pd.Series(inv,index=ids),cap)


def build_target(long_signal,short_signal,recent,ivol,eligible,mode,threshold,ret_window,upbeta=None):
    """Long fixed; insufficient stock shorts explicitly replaced with index exposure."""
    pool=long_signal[long_signal.index.isin(eligible)].dropna().sort_index().sort_values(kind='stable')
    if len(pool)<20:return pd.Series(dtype=float),dict(reason='insufficient_long_universe')
    longs=pool.index[-10:];ranking=short_signal[short_signal.index.isin(eligible)&~short_signal.index.isin(longs)].dropna().sort_index().sort_values(kind='stable')
    original=len(ranking)
    if mode in ('S2','S3','S6'):ranking=ranking[recent.reindex(ranking.index).notna() & (recent.reindex(ranking.index)<=0)]
    after_veto=len(ranking)
    if mode=='S5':ranking=ranking[ivol.reindex(ranking.index).notna()&(ivol.reindex(ranking.index)<=threshold)]
    if mode=='B2':
        group=ranking.iloc[:30].index;u=upbeta.reindex(group).dropna().sort_index().sort_values(kind='stable');chosen=u.index[:10]
    else:chosen=ranking.index[:10]
    if mode in ('S4','S6'):amount=cap_weights(1/ivol.reindex(chosen).where(ivol.reindex(chosen)>0))
    elif mode=='SCOV':amount=covariance_weights(ret_window,chosen)
    else:amount=pd.Series(.05,index=chosen)
    target=pd.Series(.05,index=longs,dtype=float);target=pd.concat([target,-amount])
    if mode=='B1':target=target[target>0];amount=pd.Series(dtype=float)
    fallback=max(0.,.5-float(amount.sum()))
    if fallback>1e-12:target.loc[INDEX]=-fallback
    return target,dict(eligible=original,remaining=after_veto,vetoed=original-after_veto,short_count=len(amount),index_fallback=fallback,reason='')


def dynamic_beta(target,beta,limit=.5):
    """Preserve stocks; index overlay max ±50%, leaving explicit residual beta."""
    if target.empty:return target,dict(reason='empty')
    stocks=target.drop(INDEX,errors='ignore');b=beta.reindex(stocks.index)
    if b.isna().any():return target,dict(reason='beta_unavailable',residual_beta=np.nan)
    fallback=float(target.get(INDEX,0.));base_beta=float((stocks*b).sum()+fallback)
    desired_overlay=-base_beta;overlay=float(np.clip(desired_overlay,-limit,limit));gross_room=max(0.,1.5-float(stocks.abs().sum()))
    actual_index=float(np.clip(fallback+overlay,-gross_room,gross_room));actual_overlay=actual_index-fallback
    out=stocks.copy();out.loc[INDEX]=actual_index;residual=base_beta+actual_overlay
    return out,dict(reason='capped' if abs(residual)>1e-10 else 'ok',theoretical_hedge=desired_overlay,base_index_fallback=fallback,actual_overlay=actual_overlay,actual_hedge=actual_index,residual_beta=residual)
