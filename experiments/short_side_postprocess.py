"""Summarize already-derived diagnostic observations; no WRDS queries."""
import sys
from pathlib import Path
import numpy as np
import pandas as pd

def main(out):
    out=Path(out);f=pd.read_csv(out/'derived_forecast_observations.csv',parse_dates=['date']);f=f[(f.side=='short_candidate')&f.upside_beta.notna()].copy()
    f['upside_pct']=f.groupby(['date','horizon_sessions']).upside_beta.rank(pct=True,method='first')
    f['upside_group']=pd.cut(f.upside_pct,[-.001,1/3,2/3,1.001],labels=['low','middle','high']);f['extreme']=f.future_residual>.20
    table=f.groupby(['horizon_sessions','upside_group'],observed=True).agg(observations=('permno','size'),formation_dates=('date','nunique'),mean_future_residual=('future_residual','mean'),positive_residual_over_20pct_rate=('extreme','mean'),mean_residual_when_extreme=('future_residual',lambda x:x[x>.2].mean())).reset_index();table.to_csv(out/'rebound_by_upside_beta.csv',index=False)
    pairs=pd.read_csv(out/'paired_bootstrap_results.csv');books=pd.read_csv(out/'long_book_reconciliation.csv');r=pd.read_csv(out/'reconciliation_checks.csv');r['check_type']='daily_pnl_reconciliation';books['check_type']='long_book_reconciliation';pd.concat([r,books],ignore_index=True).to_csv(out/'reconciliation_checks.csv',index=False)
    return table

if __name__=='__main__':main(sys.argv[1])
