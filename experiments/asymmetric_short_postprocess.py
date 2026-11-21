"""Additional paired comparisons from derived portfolios, never raw market data."""
from pathlib import Path
import sys
import pandas as pd
import exchange_calendars as xc
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from method.short_diagnostics import block_bootstrap

OUT=ROOT/'result/experiments/asymmetric_short_forecasting'

def main():
    out=Path(sys.argv[1]) if len(sys.argv)>1 else OUT
    daily=pd.read_csv(out/'derived_daily_portfolios.csv',parse_dates=['date'])
    recon=pd.read_csv(out/'reconciliation_checks.csv')
    metrics=pd.read_csv(out/'portfolio_metrics.csv')
    recon=recon[recon.check!='split_transaction_cost']
    cost=metrics.dropna(subset=['cost_reconciliation_error'])[['model','control','scenario','cost_reconciliation_error']].rename(columns={'cost_reconciliation_error':'max_error'})
    cost['check']='split_transaction_cost'
    recon=pd.concat([recon,cost],ignore_index=True);recon.to_csv(out/'reconciliation_checks.csv',index=False)
    meta=pd.read_csv(out/'feature_diagnostics.csv',parse_dates=['date'])
    forecast=pd.read_csv(out/'derived_forecast_observations.csv')
    comparisons=[]
    parents={'B0_common':'B0','B0':'B1','B2':'B0','S1':'B0_common','S2':'B0','S3':'S1','S4':'S1','S5':'S1','S6':'S3','SCOV':'S1'}
    for control in ('fixed','beta'):
        comparisons.extend((m,p,control,control,'direct_parent') for m,p in parents.items())
        comparisons.extend((m,'B1',control,control,'index_hedge') for m in ('B2','S1','S2','S3','S4','S5','S6','SCOV'))
        comparisons.extend((m,p,control,control,'incremental') for m,p in [('S1','B0'),('S3','S2'),('S6','S4')])
    comparisons.extend((m,m,'beta','fixed','beta_layer') for m in ['B0','B0_common','B1','B2','S1','S2','S3','S4','S5','S6','SCOV'])
    rows=[]
    for a,b,ca,cb,kind in comparisons:
        x=daily[(daily.model==a)&(daily.control==ca)&(daily.scenario=='strict')].set_index('date').net
        y=daily[(daily.model==b)&(daily.control==cb)&(daily.scenario=='strict')].set_index('date').net
        z=pd.concat([x.rename('a'),y.rename('b')],axis=1,join='inner').dropna()
        # Only direct pair reconciliations establish identical realized long sleeves.
        match=recon[(recon.check=='long_book')&(recon.model==a)&(recon.parent==b)&(recon.control==ca)] if ca==cb else pd.DataFrame()
        if not match.empty and pd.notna(match.iloc[0].first_divergence):z=z.loc[z.index<pd.Timestamp(match.iloc[0].first_divergence)]
        if z.empty:continue
        diff=z.a-z.b;lo,hi=block_bootstrap(diff)
        rows.append(dict(model=a,parent=b,control=ca,parent_control=cb,comparison_type=kind,start=z.index.min().date(),end=z.index.max().date(),days=len(z),sample='full' if z.index.max()==pd.Timestamp('2025-12-31') else 'partial',annualized_mean_difference=252*diff.mean(),ci_low=lo,ci_high=hi,block_sessions=21,bootstrap_repetitions=2000,long_book_check='direct pair checked' if not match.empty else 'not separately verified; interpret cautiously'))
    pd.DataFrame(rows).to_csv(out/'paired_comparison_extended.csv',index=False)
    # The denominator counts actual selected stock positions on eligible formations.
    coverage=[]
    for h in (21,63,126):
        # Exclude formations too close to the end to have a complete future horizon.
        calendar=pd.DatetimeIndex(xc.get_calendar('XNYS',start='2009-01-01',end='2025-12-31').schedule.index).tz_localize(None)
        eligible={d for d in meta.date.unique() if len(calendar[calendar>d])>=h+1}
        g=meta[meta.date.isin(eligible)].groupby('model').short_count.sum()
        observed=forecast[forecast.horizon==h].groupby('model').size()
        for model,den in g.items():coverage.append(dict(model=model,horizon_sessions=h,selected_positions=int(den),valid_forecasts=int(observed.get(model,0)),coverage=float(observed.get(model,0)/den) if den else None,denominator='selected positions where full forward horizon fits trading calendar'))
    pd.DataFrame(coverage).to_csv(out/'forecast_coverage.csv',index=False)
    forecasts=forecast.copy();forecasts['market_rally']=forecasts.future_market>0
    forecasts['extreme_positive_residual']=forecasts.future_residual>.2
    summary=forecasts.groupby(['model','horizon','market_rally']).agg(observations=('future_return','size'),mean_future_return=('future_return','mean'),mean_future_residual=('future_residual','mean'),extreme_positive_residual_rate=('extreme_positive_residual','mean')).reset_index()
    summary.to_csv(out/'market_rally_diagnostics.csv',index=False)
    veto=meta[meta.model.isin(['S2','S3','S6'])].copy();veto['veto_fraction']=veto.vetoed/veto.eligible.where(veto.eligible>0);veto.to_csv(out/'veto_counts.csv',index=False)
    annual=[]
    statuses=metrics.set_index(['model','control','scenario']).status.to_dict()
    for (model,control,scenario),g in daily.groupby(['model','control','scenario']):
        for year,y in g.groupby(g.date.dt.year):
            annual.append(dict(model=model,control=control,scenario=scenario,status=statuses.get((model,control,scenario),'unknown'),year=int(year),end=y.date.max().date(),net_return=(1+y.net).prod()-1,short_pnl_contribution=y['short'].sum(),hedge_pnl_contribution=y.hedge.sum(),observation_days=len(y),note='short/hedge daily contributions summed, not compounded attribution'))
    pd.DataFrame(annual).to_csv(out/'annual_derived_comparison.csv',index=False)
if __name__=='__main__':main()
