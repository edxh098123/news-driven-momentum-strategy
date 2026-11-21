"""Summarize auditable beta decisions from derived outputs only."""
import sys
from pathlib import Path
import numpy as np
import pandas as pd

def main(root):
    root=Path(root);d=pd.read_csv(root/'hedge_positions.csv',parse_dates=['date','execution_date']);b=pd.read_csv(root/'daily_beta_exposure.csv',parse_dates=['date']);nav=pd.read_csv(root/'derived_daily_nav.csv',parse_dates=['date']);bench=pd.read_csv(root/'derived_benchmark_nav.csv',parse_dates=['date'])
    periods=[('2010_2020','2010-01-01','2020-12-31'),('2021_2025','2021-01-01','2025-12-31'),('2010_2025','2010-01-01','2025-12-31')];rows=[];annual=[]
    for freq in ('monthly','annual'):
      tag=f'{freq}_hedge_100_strict';g=d[d.strategy.eq(tag)]
      for label,a,z in periods:
        q=g[(g.execution_date>=pd.Timestamp(a))&(g.execution_date<=pd.Timestamp(z))];either=q.capped.fillna(False)|q.execution_budget_capped.fillna(False)
        rows.append(dict(strategy=tag,period=label,executions=len(q),formation_capped=int(q.capped.sum()),execution_capped=int(q.execution_budget_capped.sum()),any_cap=int(either.sum()),any_cap_fraction=either.mean() if len(q) else np.nan,mean_abs_actual_ex_ante_beta=q.actual_ex_ante_net_beta.abs().mean(),unavailable_beta=int(q.beta.isna().sum())))
      bb=b[b.strategy.eq(tag)].copy();v=nav[nav.strategy.eq(tag)].copy().set_index('date').nav
      for year in range(2010,2026):
        x=bb[bb.date.dt.year==year];z=v[v.index.year==year];market=bench[bench.date.dt.year==year].set_index('date').benchmark_nav
        if len(z):
          prev=v[v.index<z.index.min()];base=float(prev.iloc[-1]) if len(prev) else 100.;net=z.iloc[-1]/base-1
          prior=bench[bench.date<market.index.min()];market_base=float(prior.benchmark_nav.iloc[-1]) if len(prior) else 100.;market_return=market.iloc[-1]/market_base-1
          annual.append(dict(strategy=tag,year=year,net_return=net,market_return=market_return,mean_abs_ex_ante_beta=x.ex_ante_net_beta.abs().mean(),rolling_beta_mean=x.rolling_252_realized_beta.mean(),rolling_beta_min=x.rolling_252_realized_beta.min(),rolling_beta_max=x.rolling_252_realized_beta.max(),mean_gross=x.gross_exposure.mean(),gross_above_250_days=int((x.gross_exposure>2.5+1e-10).sum())))
    pd.DataFrame(rows).to_csv(root/'cap_summary.csv',index=False);pd.DataFrame(annual).to_csv(root/'annual_beta_summary.csv',index=False)

if __name__=='__main__':main(sys.argv[1])
