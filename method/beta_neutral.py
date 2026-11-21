"""Causal beta and fully auditable index-hedge policy."""
import numpy as np
import pandas as pd
from .short_diagnostics import INDEX


def estimate_long_beta(long_returns,market,rf,date,lookback=252,min_obs=126):
    """Only dates <= formation; select last 252 sessions before dropping missing."""
    history=pd.concat([long_returns.rename('long'),market.rename('market'),rf.rename('rf')],axis=1).loc[:date].tail(lookback).dropna()
    if len(history)<min_obs:return np.nan,len(history)
    x=history.market-history.rf;y=history['long']-history.rf;var=x.var(ddof=1)
    return (y.cov(x)/var if var>1e-14 else np.nan),len(history)


def hedge_target(beta,long_weight,current_hedge,max_hedge=1.5,planned_long_weight=1.,max_gross=2.5):
    """Invalid beta: freeze hedge; negative beta: close; valid beta: cap at 150%."""
    if not np.isfinite(beta) or abs(beta)>5:
        return dict(theoretical=np.nan,executed=current_hedge,unhedged_beta=np.nan,reason='invalid_beta_hold',freeze=True,capped=False)
    raw=long_weight*beta
    if beta<0:return dict(theoretical=raw,executed=0.,unhedged_beta=raw,reason='negative_beta_close',freeze=False,capped=False)
    allowed=min(max_hedge,max(0.,max_gross-planned_long_weight));h=min(allowed,raw)
    return dict(theoretical=raw,executed=h,unhedged_beta=raw-h,reason='capped' if raw>allowed else 'ok',freeze=False,capped=raw>allowed)


def hac_alpha(frame,market,rf,lags=21):
    """OLS daily CAPM intercept and Newey–West Bartlett HAC standard error."""
    x=pd.concat([frame.net.rename('r'),market.rename('m'),rf.rename('rf')],axis=1).dropna()
    if len(x)<max(30,lags+3):return (np.nan,np.nan,np.nan)
    X=np.column_stack((np.ones(len(x)),(x.m-x.rf).to_numpy()));y=(x.r-x.rf).to_numpy();inv=np.linalg.pinv(X.T@X);coef=inv@X.T@y;residual=y-X@coef
    if np.max(np.abs(residual))<1e-12:return coef[0]*252,0.,np.nan
    z=X*residual[:,None];S=z.T@z
    for lag in range(1,lags+1):
        gamma=z[lag:].T@z[:-lag];S+=(1-lag/(lags+1))*(gamma+gamma.T)
    var=inv@S@inv;se=np.sqrt(max(var[0,0],0.));return (coef[0]*252,se*252,coef[0]/se if se>0 else np.nan)
