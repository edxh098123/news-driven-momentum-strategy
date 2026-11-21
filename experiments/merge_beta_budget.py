"""Merge independently rerun annual paths, preserving original files and continuous paths."""
import json,math,shutil,sys,time
from pathlib import Path
import numpy as np
import pandas as pd
import exchange_calendars as xc
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from data.collect import DataAccess

PERIODS={'2010_2020':('2010-01-01','2020-12-31'),'2021_2025':('2021-01-01','2025-12-31'),'2010_2025':('2010-01-01','2025-12-31')}

def main(main_path,annual_path):
    root=Path(main_path);annual=Path(annual_path)
    cols={'subperiod_metrics.csv':'strategy','portfolio_metrics.csv':'strategy','daily_beta_exposure.csv':'strategy','hedge_positions.csv':'strategy','hedge_costs.csv':'strategy','return_attribution.csv':'strategy','reconciliation_checks.csv':'strategy','missing_events.csv':'strategy','execution_diagnostics.csv':'strategy','derived_daily_nav.csv':'strategy'}
    for name,col in cols.items():
        a=root/name;b=annual/name
        backup=root/(a.stem+'_pre_gross_budget.csv')
        if backup.exists():backup=root/(a.stem+f'_pre_gross_budget_{time.time_ns()}.csv')
        shutil.copy2(a,backup)
        x=pd.read_csv(a);y=pd.read_csv(b)
        select=lambda f:f[col].fillna('').str.startswith('annual_')
        pd.concat([x[~select(x)],y[select(y)]],ignore_index=True).to_csv(a,index=False)
    decisions=pd.read_csv(root/'hedge_positions.csv',parse_dates=['date']);ledger=pd.read_csv(root/'return_attribution.csv',parse_dates=['date'])
    if 'target_hedge_ratio' not in decisions:decisions['target_hedge_ratio']=np.nan
    if 'executed' in decisions:decisions['target_hedge_ratio']=decisions.target_hedge_ratio.fillna(decisions.executed);decisions=decisions.drop(columns='executed')
    cal=pd.DatetimeIndex(xc.get_calendar('XNYS',start='2008-01-01',end='2025-12-31').schedule.index).tz_localize(None)
    nextday=pd.Series(cal[1:].values,index=cal[:-1]);decisions['execution_date']=decisions.date.map(nextday)
    outcome=ledger[['strategy','date','hedge_ratio','long_value','nav']].rename(columns={'date':'execution_date','hedge_ratio':'actual_hedge_ratio','long_value':'executed_long_value','nav':'execution_nav'})
    decisions=decisions.drop(columns=['actual_hedge_ratio','actual_ex_ante_net_beta','executed_long_value','execution_nav'],errors='ignore').merge(outcome,on=['strategy','execution_date'],how='left')
    decisions['actual_ex_ante_net_beta']=decisions.beta*decisions.executed_long_value/decisions.execution_nav-decisions.actual_hedge_ratio
    decisions['execution_budget_capped']=(~decisions.freeze.fillna(False)) & decisions.actual_hedge_ratio.notna() & (decisions.actual_hedge_ratio < decisions.target_hedge_ratio-1e-9)
    decisions.to_csv(root/'hedge_positions.csv',index=False)
    capfile=root/'beta_cap_events.csv';shutil.copy2(capfile,root/f'beta_cap_events_pre_gross_budget_{time.time_ns()}.csv')
    decisions[decisions.capped.fillna(False)|decisions.execution_budget_capped].to_csv(capfile,index=False)
    # A carried mark is not an observed zero return.
    path=root/'missing_events.csv';ev=pd.read_csv(path)
    if 'nav_impact' in ev:ev.loc[ev.kind.eq('stale_valuation'),'nav_impact']=np.nan
    ev.to_csv(path,index=False)
    db=DataAccess('edxh')
    try:raw=db.benchmark('2009-12-31','2025-12-31')
    finally:db.close()
    level=raw.assign(datadate=pd.to_datetime(raw.datadate)).set_index('datadate').prccddiv.astype(float).sort_index();market=level.pct_change(fill_method=None).loc['2010-01-01':'2025-12-31'];benchmark=100*(1+market).cumprod()
    old_benchmark=pd.read_csv(root/'portfolio_metrics.csv');known=old_benchmark.loc[old_benchmark.strategy.eq('sp500'),'cumulative_return'].iloc[0]
    if not np.isclose(benchmark.iloc[-1]/100-1,known,rtol=1e-10,atol=1e-10):raise ValueError('Continuous benchmark differs from original run')
    pd.DataFrame({'date':benchmark.index,'benchmark_nav':benchmark.values}).to_csv(root/'derived_benchmark_nav.csv',index=False)
    beta=pd.read_csv(root/'daily_beta_exposure.csv',parse_dates=['date']);table=pd.read_csv(root/'subperiod_metrics.csv')
    for i,row in table.iterrows():
        t=row.get('alpha_hac_t',np.nan)
        table.loc[i,'alpha_hac_p']=math.erfc(abs(t)/math.sqrt(2)) if pd.notna(t) else np.nan
        if row.strategy=='sp500':table.loc[i,['alpha_hac','alpha_hac_se','alpha_hac_t','alpha_hac_p']]=[0.,0.,np.nan,np.nan];continue
        scene='strict' if row.scenario=='strict' else row.scenario.replace('delist_-','').replace('pct','')
        tag=f'{row.strategy}_{int(round(row.carry*10000))}_{scene}';a,b=PERIODS[row.period]
        g=beta[(beta.strategy==tag)&(beta.date>=pd.Timestamp(a))&(beta.date<=pd.Timestamp(b))]
        if len(g):table.loc[i,'average_abs_daily_ex_ante_beta']=g.ex_ante_net_beta.abs().mean()
        dd=decisions[(decisions.strategy==tag)&(decisions.date>=pd.Timestamp(a))&(decisions.date<=pd.Timestamp(b))]
        if len(dd):table.loc[i,'execution_cap_count']=int(dd.execution_budget_capped.sum())
    table.to_csv(root/'subperiod_metrics.csv',index=False);table[table.period.eq('2010_2025')].to_csv(root/'portfolio_metrics.csv',index=False)
    nv=pd.read_csv(root/'derived_daily_nav.csv',parse_dates=['date'])
    for filename in ('nav_comparison.png','drawdown_comparison.png'):
        fig,ax=plt.subplots(figsize=(11,5));v=benchmark if filename.startswith('nav') else benchmark/benchmark.cummax().clip(lower=100)-1;v.plot(ax=ax,label='S&P 500')
        for freq in ('monthly','annual'):
            for mode,cost in [('long',0),('hedge',100)]:
                tag=f'{freq}_{mode}_{cost}_strict';g=nv[nv.strategy==tag].set_index('date').nav
                if len(g):
                    value=g if filename.startswith('nav') else g/g.cummax().clip(lower=100)-1;value.plot(ax=ax,label=f'{freq} {mode}'+(' incomplete' if g.index.max()<pd.Timestamp('2025-12-31') else ''))
        ax.set_ylabel('NAV (initial 100)' if filename.startswith('nav') else 'Drawdown');ax.legend(fontsize=8);fig.tight_layout();fig.savefig(root/filename,dpi=140);plt.close(fig)
    for col,filename in [('rolling_252_realized_beta','rolling_beta.png'),('gross_exposure','gross_exposure.png'),('hedge_ratio','hedge_ratio.png')]:
        fig,ax=plt.subplots(figsize=(11,5))
        for freq in ('monthly','annual'):
            g=beta[beta.strategy==f'{freq}_hedge_100_strict'].set_index('date')
            if len(g):g[col].plot(ax=ax,label=freq)
        ax.axhline(0,color='black',lw=.5);ax.set_ylabel(col);ax.legend();fig.tight_layout();fig.savefig(root/filename,dpi=140);plt.close(fig)
    stats=json.loads((root/'run_summary.json').read_text());stats.setdefault('annual_budget_history',[]).append(stats.get('annual_budget_rerun'));stats['annual_budget_rerun']=json.loads((annual/'run_summary.json').read_text());stats.setdefault('benchmark_requery_history',[]).append(stats.get('benchmark_requery'));stats['benchmark_requery']=db.query_stats;stats['note']='Annual paths replaced by gross-budget rerun; pre-budget files preserved.';(root/'run_summary.json').write_text(json.dumps(stats,indent=2,default=str))
    print('Annual paths merged; benchmark rebuilt from one continuous WRDS index series.')

if __name__=='__main__':main(sys.argv[1],sys.argv[2])
