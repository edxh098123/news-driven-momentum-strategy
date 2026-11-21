"""Prespecified, point-in-time short selection and risk transformations."""
import numpy as np
import pandas as pd
from .signals import weights
INDEX=-999999

def estimate_betas(returns,market,date,lookback=252,min_obs=126,min_up=40):
    x=returns.loc[:date].tail(lookback);m=market.reindex(x.index); mask=m.notna(); x=x.loc[mask];m=m.loc[mask]
    def beta(sample,market_,minimum):
        ok=sample.notna();n=ok.sum();safe=sample.fillna(0.);v=ok.mul(market_,axis=0);sx=safe.sum();sy=v.sum();sxy=safe.mul(market_,axis=0).sum();syy=v.mul(market_,axis=0).sum()
        den=syy-sy*sy/n.replace(0,np.nan);return ((sxy-sx*sy/n.replace(0,np.nan))/den).where((n>=minimum)&(den>1e-14))
    return beta(x,m,min_obs),beta(x.loc[m>0],m.loc[m>0],min_up)

def screened_signal(signal,upbeta,count=10):
    s=signal.dropna().sort_index().sort_values(kind='stable')
    if len(s)<max(30,2*count):return pd.Series(dtype=float)
    bottom=s.iloc[:30].index;v=upbeta.reindex(bottom).dropna().sort_index().sort_values(kind='stable')
    if len(v)<count:return pd.Series(dtype=float)
    losers=v.index[:count];winners=s.index[-count:]
    return pd.Series(np.arange(2*count,dtype=float),index=losers.append(winners))

def select_index(signal,members,count):
    target,n=weights(signal,members,count)
    if target.empty:return target,n
    return pd.concat([target[target>0],pd.Series({INDEX:-.5})]),n

def beta_policy(betas):
    def transform(date,target,rows):
        if target.empty:return target
        beta=betas[date].reindex(target.index.drop(INDEX,errors='ignore'))
        if beta.isna().any():return pd.Series(dtype=float)
        target=target.drop(INDEX,errors='ignore');target.loc[INDEX]=-(target*beta).sum();return target
    return transform

def volatility_policy(returns,target_vol=.15,lookback=63,min_obs=42):
    def transform(date,target,rows):
        if target.empty:return target
        x=returns.loc[:date,target.index].tail(lookback);valid=x.notna().all(axis=1);v=x.loc[valid].mul(target,axis=1).sum(axis=1)
        if len(v)<min_obs:return target*0
        sigma=v.std(ddof=1)*np.sqrt(252);return target*(target_vol/sigma) if sigma>0 else target*0
    return transform

def block_bootstrap(difference,block=21,reps=2000,seed=20261112):
    x=np.asarray(difference.dropna(),dtype=float);n=len(x)
    if n<2*block:return (np.nan,np.nan)
    rng=np.random.default_rng(seed);starts=rng.integers(0,n-block+1,size=(reps,int(np.ceil(n/block))))
    indices=(starts[:,:,None]+np.arange(block)).reshape(reps,-1)[:,:n]
    means=x[indices].mean(axis=1)*252
    return tuple(np.quantile(means,[.025,.975]))
