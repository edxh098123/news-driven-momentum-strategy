"""Causal Intermediate long book with monthly S&P total-return hedge proxy."""
import json,logging,os,sys,time,math
from pathlib import Path
import numpy as np
import pandas as pd
import exchange_calendars as xc
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from data.collect import DataAccess,build_crsp_flags
from method.price_variants import intermediate_signal
from method.signals import formation_dates
from method.monthly_long_only import long_weights
from method.short_diagnostics import INDEX
from method.beta_neutral import estimate_long_beta,hedge_target,hac_alpha
from method.engine import run,PathIncomplete
from method.report import metrics
from experiments.intermediate_long_history import StrictObserved

START='2010-01-01';END='2025-12-31';WARM='2007-01-01'
class AuditHandler(StrictObserved):record_positions=True

class HedgeLedger:
    def __init__(self,market,rf,retx,delisted,flags,handler,carry,hedged,frequency='monthly'):
        self.market=market;self.rf=rf;self.retx=retx;self.delisted=delisted;self.flags=flags;self.handler=handler;self.carry=carry;self.hedged=hedged;self.frequency=frequency
        self.returns={};self.daily=[];self.decisions={};self.current=pd.Series(dtype=float);self.nav=1.;self.prev=None
    def observe(self,date,before,after,pnl,nav,previous):
        long_before=before[before>0];long_pnl=pnl.reindex(long_before.index,fill_value=0).sum();index_pnl=float(pnl.get(INDEX,0.))
        bad=bool(self.handler.pending) or any(str(self.flags.get((date,p),{}).get('dlyretdurflg','')).startswith('P') for p in long_before.index)
        if len(long_before) and not bad:self.returns[date]=long_pnl/long_before.sum()
        else:self.returns[date]=np.nan
        gap=(date-self.prev).days if self.prev is not None else 0;carry=(-min(float(before.get(INDEX,0.)),0.))*self.carry*gap/365.
        old=before.copy()
        if len(old):
            pr=self.retx.loc[date].reindex(old.index);pr=pr.where(pr.notna(),0.)
            old=old*(1+pr);terminated=self.delisted.loc[date].reindex(old.index,fill_value=False);old=old[~terminated]
        idx=old.index.union(after.index);delta=after.reindex(idx,fill_value=0)-old.reindex(idx,fill_value=0)
        hedge_cost=abs(float(delta.get(INDEX,0.)))*.001;stock_cost=delta.drop(INDEX,errors='ignore').abs().sum()*.001
        longval=after[after>0].drop(INDEX,errors='ignore').sum();hedge=-min(float(after.get(INDEX,0.)),0.);cash=nav-after.sum();margin=.1*hedge
        self.daily.append(dict(date=date,nav=nav,cash=cash,restricted_margin=margin,available_cash=cash-margin,long_value=longval,hedge_liability=hedge,hedge_ratio=hedge/nav,gross_exposure=after.abs().sum()/nav,net_exposure=after.sum()/nav,long_contribution=long_pnl/previous,hedge_contribution=index_pnl/previous,long_trade_cost=stock_cost/previous,hedge_trade_cost=hedge_cost/previous,carry_cost=carry/previous,reconciliation_error=(nav-previous-long_pnl-index_pnl+stock_cost+hedge_cost+carry)/previous,pending_valuation=bool(self.handler.pending)))
        self.current=after.copy();self.nav=nav;self.prev=date
    def transform(self,date,target,rows):
        if not self.hedged:return target
        if date<pd.Timestamp('2009-12-31'):
            self.decisions[date]=dict(date=date,observations=0,long_weight=np.nan,beta=np.nan,existing_hedge=0.,theoretical=np.nan,executed=0.,unhedged_beta=np.nan,reason='warmup_long_only',freeze=False,capped=False)
            return target
        history=pd.Series(self.returns,dtype=float);beta,n=estimate_long_beta(history,self.market,self.rf,date)
        longval=self.current[self.current>0].drop(INDEX,errors='ignore').sum();w=longval/self.nav;current=-min(float(self.current.get(INDEX,0.)),0.)/self.nav
        planned_long=w if self.frequency=='annual' and date.month!=12 else min(1.,float(target[target>0].sum()))
        info=hedge_target(beta,w,current,planned_long_weight=planned_long);info.update(planned_long_weight=planned_long,date=date,observations=n,long_weight=w,beta=beta,existing_hedge=current)
        self.decisions[date]=info;target=target.copy();target.loc[INDEX]=-info['executed'];return target
    def freeze(self,date):return [INDEX] if self.hedged and self.decisions.get(date,{}).get('freeze',False) else []
    def freeze_long(self,date,frequency):return (frequency=='annual' and date.month!=12) or (self.hedged and self.decisions.get(date,{}).get('freeze',False))

def main():
    started=time.monotonic();annual_only=os.environ.get('BETA_ANNUAL_ONLY')=='1';out=ROOT/'result/experiments/intermediate_beta_neutral'
    if out.exists() and any(out.iterdir()):out=out/f'run_{time.time_ns()}'
    out.mkdir(parents=True,exist_ok=True);log=ROOT/'logs'/f'beta_neutral_{time.strftime("%Y%m%d_%H%M%S")}.log'
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(message)s',handlers=[logging.StreamHandler(),logging.FileHandler(log)])
    cfg=json.loads((ROOT/'config/settings.json').read_text());os.environ.setdefault('PGOPTIONS','-c statement_timeout=300000')
    sch=xc.get_calendar('XNYS',start=WARM,end=END).schedule;calendar=pd.DatetimeIndex(sch.index).tz_localize(None);closes=pd.Series(pd.to_datetime(sch.close,utc=True).values,index=calendar).dt.tz_localize('UTC')
    db=DataAccess(cfg['wrds_user'])
    try:
        members=db.membership(WARM,END);prices=db.prices(WARM,END,WARM,audit_actions=True);dl=db.delistings(WARM,END,members.permno.dropna().astype(int).unique().tolist());benchmark=db.benchmark(WARM,END);rf=db.riskfree(WARM,END)
    finally:db.close()
    ret=prices.pivot(index='dlycaldt',columns='permno',values='dlyret').reindex(calendar).astype(float);retx=prices.pivot(index='dlycaldt',columns='permno',values='dlyretx').reindex(calendar).astype(float)
    delisted=prices.assign(flag=prices.dlydelflg.eq('Y')).pivot(index='dlycaldt',columns='permno',values='flag').reindex(calendar).fillna(False).astype(bool)
    prices['can_trade']=prices.dlyprc.notna()&(prices.dlyprc.astype(float)>0)&prices.tradingstatusflg.eq('A')&prices.dlydelflg.ne('Y');trad=prices.pivot(index='dlycaldt',columns='permno',values='can_trade').reindex(calendar).fillna(False).astype(bool);flags=build_crsp_flags(prices,dl);del prices
    levels=benchmark.assign(datadate=pd.to_datetime(benchmark.datadate)).set_index('datadate').prccddiv.astype(float).sort_index();market=levels.pct_change(fill_method=None).reindex(calendar);risk=rf.assign(date=pd.to_datetime(rf.date)).set_index('date').rf.astype(float).reindex(calendar)
    required=calendar[(calendar>=pd.Timestamp(START))&(calendar<=pd.Timestamp(END))]
    if market.reindex(required).isna().any() or risk.reindex(required).isna().any():raise ValueError('Missing benchmark or risk-free returns')
    first=calendar[calendar<pd.Timestamp('2009-01-01')][-1];forms=formation_dates(calendar,'monthly');forms=forms[(forms>=first)&(forms<=pd.Timestamp(END))]
    logging.info('Preparing historical intermediate rankings')
    panels={'intermediate':pd.DataFrame.from_dict({d:intermediate_signal(ret,calendar,d) for d in forms},orient='index').reindex(calendar)}
    ret[INDEX]=market;retx[INDEX]=market;trad[INDEX]=market.notna();delisted[INDEX]=False
    ret=ret.copy();retx=retx.copy();trad=trad.copy();delisted=delisted.copy()
    paths={};records=[];daily=[];decisions=[];events=[];diags=[]
    def execute(freq,hedged,carry,scenario=None):
        tag=f'{freq}_{"hedge" if hedged else "long"}_{int(carry*10000)}_{"strict" if scenario is None else int(-scenario*100)}';logging.info('Running %s',tag)
        handler=AuditHandler(scenario,max_stale_sessions=cfg['missing_returns']['max_stale_sessions']);ledger=HedgeLedger(market,risk,retx,delisted,flags,handler,carry,hedged,freq);error=''
        schedule=forms if hedged or freq=='monthly' else forms[forms.month==12]
        try:
            frame,diag=run(ret,trad,members,panels,calendar,closes,str(first.date()),END,kind='intermediate',frequency='monthly',cost=.001,borrow=carry,price_returns=retx,delisted=delisted,missing_handler=handler,crsp_flags=flags,weight_selector=long_weights,fully_funded=not hedged,formation_schedule=schedule,target_transform=ledger.transform if hedged else None,observer=ledger.observe,freeze_long_when=(lambda d:ledger.freeze_long(d,freq)) if hedged else None,allow_partial_orders=True,post_fee_targets=hedged,freeze_indices_when=ledger.freeze if hedged else None,max_gross_target=2.5 if hedged else None,capped_hedge_id=INDEX,max_hedge_target=1.5 if hedged else None)
            status='strict_complete' if scenario is None else 'scenario_complete'
        except PathIncomplete as exc:frame,diag,status,error=exc.frame,exc.diagnostics,'strict_incomplete' if scenario is None else 'scenario_incomplete',str(exc)
        ledgerframe=pd.DataFrame(ledger.daily).set_index('date');frame=frame.loc[START:END] if len(frame) else frame;ledgerframe=ledgerframe.loc[START:END]
        shortfall=ledgerframe[ledgerframe.available_cash < -1e-9]
        if len(shortfall):
            day=shortfall.index[0];frame=frame.loc[frame.index<day];ledgerframe=ledgerframe.loc[ledgerframe.index<day];status='strict_incomplete' if scenario is None else 'scenario_incomplete';error=f'{day.date()} insufficient cash for 10% proxy margin; no borrowing modeled'
        key=(freq,hedged,carry,scenario);paths[key]=(frame,ledgerframe,status,error)
        records.append(dict(strategy=f'{freq}_{"hedge" if hedged else "long"}',carry=carry,scenario='strict' if scenario is None else f'delist_-{int(-100*scenario)}pct',status=status,error=error,sample_end=str(frame.index.max().date()) if len(frame) else None))
        for x in handler.events:events.append({**x,'strategy':tag,'scenario_name':'strict' if scenario is None else f'delist_-{int(-100*scenario)}pct'})
        if len(diag):diags.extend(diag.assign(strategy=tag).to_dict('records'))
        if len(ledgerframe):daily.extend(ledgerframe.reset_index().assign(strategy=tag).to_dict('records'))
        for x in ledger.decisions.values():
            item=dict(strategy=tag,**x);item['target_hedge_ratio']=item.pop('executed');loc=calendar.get_loc(item['date']);execution=calendar[loc+1] if loc+1<len(calendar) else pd.NaT
            item['execution_date']=execution
            item['actual_hedge_ratio']=float(ledgerframe.loc[execution,'hedge_ratio']) if pd.notna(execution) and execution in ledgerframe.index else np.nan
            item['actual_ex_ante_net_beta']=float(item['beta']*ledgerframe.loc[execution,'long_value']/ledgerframe.loc[execution,'nav']-item['actual_hedge_ratio']) if pd.notna(item['beta']) and pd.notna(item['actual_hedge_ratio']) else np.nan
            decisions.append(item)
        return status,error
    for freq in (('annual',) if annual_only else ('monthly','annual')):
        ls,le=execute(freq,False,0.)
        if ls=='strict_incomplete' and 'missing delisting return' in le:
            for loss in (-.3,-.55,-1.):execute(freq,False,0.,loss)
        for cost in (0.,.01,.02,.05):
            status,error=execute(freq,True,cost)
            if status=='strict_incomplete' and 'missing delisting return' in error:
                for loss in (-.3,-.55,-1.):execute(freq,True,cost,loss)
    pd.DataFrame(events).to_csv(out/'missing_events.csv',index=False);pd.DataFrame(diags).to_csv(out/'execution_diagnostics.csv',index=False)
    daily=pd.DataFrame(daily);decisions=pd.DataFrame(decisions)
    daily.to_csv(out/'return_attribution.csv',index=False);decisions.to_csv(out/'hedge_positions.csv',index=False)
    if len(daily):
        daily[['date','strategy','long_trade_cost','hedge_trade_cost','carry_cost','cash','restricted_margin','available_cash']].to_csv(out/'hedge_costs.csv',index=False)
        daily[['date','strategy','reconciliation_error','cash','restricted_margin','available_cash','pending_valuation']].to_csv(out/'reconciliation_checks.csv',index=False)
    decisions[decisions.capped].to_csv(out/'beta_cap_events.csv',index=False)
    report(out,paths,records,decisions,market,risk,required)
    stats=dict(start=START,end=END,queries=db.query_stats,elapsed_seconds=round(time.monotonic()-started,2),log_file=str(log),scope='annual-only rerun' if annual_only else 'full',implementation='nontradable S&P total-return short proxy, 10bps trade; carry assumptions 0/1/2/5%; 10% notional restricted cash, cash earns 0; not a futures/ETF backtest',beta='rolling 252 session actual long sleeve excess returns; minimum 126; no Pn or pending observations; 2009 long-only warmup',target_caps='long 100%, short 150%, target gross <=250%; post-trade price drift may exceed caps')
    (out/'run_summary.json').write_text(json.dumps(stats,indent=2,default=str));logging.info('Results %s elapsed %.1fs',out,stats['elapsed_seconds'])

def report(out,paths,records,decisions,market,risk,required):
    periods=[('2010_2020','2010-01-01','2020-12-31'),('2021_2025','2021-01-01','2025-12-31'),('2010_2025',START,END)]
    rows=[];allnav=[];beta_series=[]
    for key,(frame,ledger,status,error) in paths.items():
        freq,hedged,carry,scenario=key;name=f'{freq}_{"hedge" if hedged else "long"}';scenario_label='strict' if scenario is None else f'delist_-{int(-100*scenario)}pct'
        tag=f'{freq}_{"hedge" if hedged else "long"}_{int(carry*10000)}_{"strict" if scenario is None else int(-scenario*100)}'
        if len(frame):allnav.append(pd.DataFrame(dict(date=frame.index,strategy=tag,nav=100*(1+frame.net).cumprod().to_numpy())))
        if len(ledger):
            ledger=ledger.copy();dec=decisions[decisions.strategy==tag].sort_values('date') if len(decisions) else pd.DataFrame()
            if len(dec):
                right=dec[['date','beta','unhedged_beta','reason']].copy();right['date']=pd.to_datetime(right.date)
                joined=pd.merge_asof(ledger.reset_index().sort_values('date'),right,on='date',direction='backward').set_index('date')
                joined['ex_ante_net_beta']=joined.beta*joined.long_value/joined.nav-joined.hedge_ratio
            else:
                joined=ledger.copy();joined['beta']=np.nan;joined['ex_ante_net_beta']=np.nan
            excess=frame.net-market.reindex(frame.index)*0-risk.reindex(frame.index);mx=market.reindex(frame.index)-risk.reindex(frame.index)
            joined['rolling_252_realized_beta']=excess.rolling(252,min_periods=126).cov(mx)/mx.rolling(252,min_periods=126).var();joined['strategy']=tag
            beta_series.append(joined.reset_index()[['date','strategy','beta','ex_ante_net_beta','rolling_252_realized_beta','hedge_ratio','gross_exposure','net_exposure']])
        for label,a,b in periods:
            expected=required[(required>=pd.Timestamp(a))&(required<=pd.Timestamp(b))];g=frame.loc[a:b] if len(frame) else frame;l=ledger.reindex(g.index) if len(ledger) else ledger
            complete=len(g)>0 and g.index.equals(expected);row=dict(strategy=name,carry=carry,scenario=scenario_label,period=label,status=('strict_complete' if scenario is None else 'scenario_complete') if complete else ('strict_incomplete' if scenario is None else 'scenario_incomplete'),sample_end=str(g.index.max().date()) if len(g) else None,error=error)
            if len(g)>1:
                z=metrics(g,market,risk);row['partial_cumulative_return']=z['cumulative_return']
                if complete:
                    years=(pd.Timestamp(b)-pd.Timestamp(a)).days/365.2425;cagr=(1+z['cumulative_return'])**(1/years)-1;alpha,se,tstat=hac_alpha(g,market,risk)
                    prior=(1+g.net).cumprod().shift(1,fill_value=1.);ds=decisions[(decisions.strategy==tag)&(pd.to_datetime(decisions.date)>=pd.Timestamp(a))&(pd.to_datetime(decisions.date)<=pd.Timestamp(b))] if len(decisions) else pd.DataFrame()
                    row.update(z);row.update(cagr=cagr,calmar=cagr/abs(z['max_drawdown']) if z['max_drawdown']<0 else np.nan,alpha_hac=alpha,alpha_hac_se=se,alpha_hac_t=tstat,alpha_hac_p=math.erfc(abs(tstat)/math.sqrt(2)) if np.isfinite(tstat) else np.nan,annualized_turnover=z['turnover']/years,long_trade_cost_linked=(prior*l.long_trade_cost).sum(),hedge_trade_cost_linked=(prior*l.hedge_trade_cost).sum(),carry_cost_linked=(prior*l.carry_cost).sum(),long_contribution=(prior*l.long_contribution).sum(),hedge_contribution=(prior*l.hedge_contribution).sum(),average_hedge=l.hedge_ratio.mean(),max_hedge=l.hedge_ratio.max(),pending_days=int(l.pending_valuation.sum()),gross_limit_breach_days=int((l.gross_exposure>2.5+1e-10).sum()),max_reconciliation_error=l.reconciliation_error.abs().max())
                    if len(ds):row.update(mean_formation_beta=ds.beta.mean(),mean_abs_formation_deviation=ds.unhedged_beta.abs().mean(),cap_count=int(ds.capped.sum()),formation_count=len(ds),invalid_count=int(ds.reason.eq('invalid_beta_hold').sum()))
            rows.append(row)
    # Index benchmark is generated from the same continuous WRDS series.
    benchmark=market.reindex(required);bf=pd.DataFrame({'net':benchmark,'gross':benchmark,'turnover':0.,'trade_cost':0.,'borrow_cost':0.,'gross_exposure':1.,'net_exposure':1.})
    for label,a,b in periods:
        g=bf.loc[a:b];z=metrics(g,market,risk);years=(pd.Timestamp(b)-pd.Timestamp(a)).days/365.2425;ca=(1+z['cumulative_return'])**(1/years)-1;alpha,se,tstat=hac_alpha(g,market,risk)
        rows.append(dict(strategy='sp500',carry=0.,scenario='observed',period=label,status='strict_complete',sample_end=str(g.index.max().date()),**z,cagr=ca,calmar=ca/abs(z['max_drawdown']),alpha_hac=alpha,alpha_hac_se=se,alpha_hac_t=tstat,alpha_hac_p=math.erfc(abs(tstat)/math.sqrt(2)) if np.isfinite(tstat) else np.nan,annualized_turnover=0.))
    table=pd.DataFrame(rows);table.to_csv(out/'subperiod_metrics.csv',index=False);table[table.period.eq('2010_2025')].to_csv(out/'portfolio_metrics.csv',index=False)
    bd=pd.concat(beta_series,ignore_index=True) if beta_series else pd.DataFrame();bd.to_csv(out/'daily_beta_exposure.csv',index=False)
    nv=pd.concat(allnav,ignore_index=True) if allnav else pd.DataFrame();nv.to_csv(out/'derived_daily_nav.csv',index=False)
    selections=[('monthly',False,0.,None),('annual',False,0.,None),('monthly',True,.01,None),('annual',True,.01,None)]
    for filename,ylabel in [('nav_comparison.png','NAV (initial 100)'),('drawdown_comparison.png','Drawdown')]:
        fig,ax=plt.subplots(figsize=(11,5));bnav=100*(1+benchmark).cumprod();series=bnav if filename.startswith('nav') else bnav/bnav.cummax().clip(lower=100)-1;series.plot(ax=ax,label='S&P 500')
        for key in selections:
            if key not in paths:continue
            g,_,status,_=paths[key]
            if not len(g):continue
            v=100*(1+g.net).cumprod();v=v if filename.startswith('nav') else v/v.cummax().clip(lower=100)-1
            v.plot(ax=ax,label=f'{key[0]} {"hedge" if key[1] else "long"}'+(' incomplete' if status!='strict_complete' else ''))
        ax.set_ylabel(ylabel);ax.legend(fontsize=8);fig.tight_layout();fig.savefig(out/filename,dpi=140);plt.close(fig)
    for col,filename in [('rolling_252_realized_beta','rolling_beta.png'),('gross_exposure','gross_exposure.png'),('hedge_ratio','hedge_ratio.png')]:
        fig,ax=plt.subplots(figsize=(11,5))
        for freq in ('monthly','annual'):
            tag=f'{freq}_hedge_100_strict';g=bd[bd.strategy==tag].set_index('date') if len(bd) else pd.DataFrame()
            if len(g):g[col].plot(ax=ax,label=freq)
        ax.set_ylabel(col);ax.axhline(0,color='black',lw=.5);ax.legend();fig.tight_layout();fig.savefig(out/filename,dpi=140);plt.close(fig)

if __name__=='__main__':main()
