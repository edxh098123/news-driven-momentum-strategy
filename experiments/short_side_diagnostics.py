"""Controlled short-side diagnosis; raw WRDS observations stay in memory."""
import json,logging,os,sys,time
from pathlib import Path
import numpy as np
import pandas as pd
import exchange_calendars as xc
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from data.collect import DataAccess,build_crsp_flags
from method.price_variants import intermediate_signal
from method.signals import formation_dates,weights
from method.short_diagnostics import INDEX,estimate_betas,screened_signal,select_index,beta_policy,volatility_policy,block_bootstrap
from method.engine import run,PathIncomplete
from method.report import metrics
from experiments.intermediate_long_history import StrictObserved

START='2010-01-01';END='2025-12-31';WARM='2008-01-01'

def main():
    began=time.monotonic();only_vol=os.environ.get('SHORT_ONLY_VOL')=='1';out=ROOT/'result/experiments/short_side_diagnostics'
    if out.exists() and any(out.iterdir()):out=out/f'run_{time.time_ns()}'
    out.mkdir(parents=True,exist_ok=True);log=ROOT/'logs'/f'short_diagnostics_{time.strftime("%Y%m%d_%H%M%S")}.log'
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(message)s',handlers=[logging.StreamHandler(),logging.FileHandler(log)])
    cfg=json.loads((ROOT/'config/settings.json').read_text());os.environ.setdefault('PGOPTIONS','-c statement_timeout=300000')
    sched=xc.get_calendar('XNYS',start=WARM,end=END).schedule;calendar=pd.DatetimeIndex(sched.index).tz_localize(None);closes=pd.Series(pd.to_datetime(sched.close,utc=True).values,index=calendar).dt.tz_localize('UTC')
    db=DataAccess(cfg['wrds_user'])
    try:
        members=db.membership(WARM,END);prices=db.prices(WARM,END,WARM,audit_actions=True,include_liquidity=True);dl=db.delistings(WARM,END,members.permno.dropna().astype(int).unique().tolist());benchmark=db.benchmark(WARM,END);rf=db.riskfree(WARM,END)
        names=db.query('select permno,ticker,issuernm,namedt,nameenddt from crsp.stocknames_v2 where permno=any(%(ids)s) and namedt<=%(end)s and nameenddt >= %(start)s',dict(ids=members.permno.dropna().astype(int).unique().tolist(),start=START,end=END))
    finally:db.close()
    prices['feature_ret']=prices.dlyret.mask(prices.dlyretdurflg.fillna('').str.startswith('P'))
    feature_ret=prices.pivot(index='dlycaldt',columns='permno',values='feature_ret').reindex(calendar).astype(float)
    ret=prices.pivot(index='dlycaldt',columns='permno',values='dlyret').reindex(calendar).astype(float);retx=prices.pivot(index='dlycaldt',columns='permno',values='dlyretx').reindex(calendar).astype(float)
    delisted=prices.assign(flag=prices.dlydelflg.eq('Y')).pivot(index='dlycaldt',columns='permno',values='flag').reindex(calendar).fillna(False).astype(bool)
    prices['can_trade']=prices.dlyprc.notna()&(prices.dlyprc.astype(float)>0)&prices.tradingstatusflg.eq('A')&prices.dlydelflg.ne('Y');trad=prices.pivot(index='dlycaldt',columns='permno',values='can_trade').reindex(calendar).fillna(False).astype(bool)
    prices['dollar_volume']=pd.to_numeric(prices.dlyprc,errors='coerce').abs()*pd.to_numeric(prices.dlyvol,errors='coerce');liquidity=prices.pivot(index='dlycaldt',columns='permno',values='dollar_volume').reindex(calendar).astype(float)
    flags=build_crsp_flags(prices,dl);del prices
    levels=benchmark.assign(datadate=pd.to_datetime(benchmark.datadate)).set_index('datadate').prccddiv.astype(float).sort_index();market=levels.pct_change(fill_method=None).reindex(calendar)
    risk=rf.assign(date=pd.to_datetime(rf.date)).set_index('date').rf.astype(float).reindex(calendar);required=calendar[(calendar>=START)&(calendar<=END)]
    if market.reindex(required).isna().any() or risk.reindex(required).isna().any():raise ValueError('Benchmark/risk-free data unavailable')
    # Synthetic hedge is a total-return index proxy, not an observed tradable instrument.
    ret[INDEX]=market;retx[INDEX]=market;feature_ret[INDEX]=market;trad[INDEX]=market.notna();delisted[INDEX]=False
    ret=ret.copy();retx=retx.copy();trad=trad.copy();delisted=delisted.copy();feature_ret=feature_ret.copy()
    first=calendar[calendar<pd.Timestamp(START)][-1];forms=formation_dates(calendar,'monthly');forms=forms[(forms>=first)&(forms<=pd.Timestamp(END))]
    betas={};panels_a={};panels_c={};records=[];events=[];formation_checks=[]
    stockcols=ret.columns.drop(INDEX);stocks_ret=ret[stockcols].copy();features=feature_ret[stockcols].copy();logging.info('Preparing point-in-time selections and forecasting diagnostics')
    for d in forms:
        elig=set(members.loc[(members.mbrstartdt<=d)&(members.mbrenddt>=d),'permno']);signal=intermediate_signal(stocks_ret,calendar,d);signal=signal[signal.index.isin(elig)&trad.loc[d].reindex(signal.index,fill_value=False)]
        beta,up=estimate_betas(features,market,d);betas[d]=beta
        panels_a[d]=signal;panels_c[d]=screened_signal(signal,up)
        wa,na=weights(signal,elig,10);wc,nc=weights(panels_c[d],elig,10);wb,nb=select_index(signal,elig,10)
        formation_checks.append(dict(date=d,eligible=na,screened_eligible=nc,a_b_same_long=set(wa[wa>0].index)==set(wb[wb>0].index),a_c_same_long=set(wa[wa>0].index)==set(wc[wc>0].index) if len(wc) else False,c_formed=bool(len(wc))))
        if d>=pd.Timestamp(END):continue
        ix=calendar.get_loc(d);order=signal.sort_index().sort_values(kind='stable')
        if len(order)<60:continue
        formation_rank=pd.Series(np.arange(1,len(order)+1),index=order.index)
        picks=pd.concat([pd.Series('short_candidate',index=order.index[:30]),pd.Series('long_candidate',index=order.index[-30:])]);win=features.iloc[max(0,ix-62):ix+1];shortpast=features.iloc[max(0,ix-20):ix+1]
        vol=win.std()*np.sqrt(252);recent=(1+shortpast).prod(min_count=21)-1;liq=liquidity.iloc[max(0,ix-62):ix+1].mean()
        for horizon in (21,63,126):
            future=features.iloc[ix+2:ix+2+horizon];fm=market.iloc[ix+2:ix+2+horizon];fr=risk.iloc[ix+2:ix+2+horizon]
            if len(future)!=horizon or fm.isna().any() or fr.isna().any():continue
            f=(1+future.reindex(columns=picks.index)).prod(min_count=horizon)-1;mr=(1+fm).prod()-1;rfr=(1+fr).prod()-1;res=f-(rfr+beta.reindex(f.index)*(mr-rfr))
            for p,side in picks.items():
                if pd.isna(f.get(p)) or pd.isna(res.get(p)):continue
                row=dict(date=d,permno=int(p),side=side,formation_rank=int(formation_rank[p]),formation_universe=len(order),horizon_sessions=horizon,momentum=signal[p],recent_return=recent.get(p),upside_beta=up.get(p),beta=beta.get(p),historical_volatility=vol.get(p),dollar_volume=liq.get(p),future_return=f[p],future_residual=res[p],market_return=mr)
                records.append(row)
                if side=='short_candidate' and horizon==21 and res[p]>.20:events.append({**row,'event':'one-month positive residual >20%'})
    panels={'A':pd.DataFrame.from_dict(panels_a,orient='index').reindex(calendar),'B':pd.DataFrame.from_dict(panels_a,orient='index').reindex(calendar),'C':pd.DataFrame.from_dict(panels_c,orient='index').reindex(calendar)}
    pd.DataFrame(formation_checks).to_csv(out/'formation_reconciliation.csv',index=False)
    pd.DataFrame(events).to_csv(out/'short_rebound_events.csv',index=False);forecast=pd.DataFrame(records);forecast.to_csv(out/'derived_forecast_observations.csv',index=False);forecast_summary(forecast).to_csv(out/'short_forecasting_diagnostics.csv',index=False)
    paths={};summaries=[];missing=[];stocks=[];diagnostics=[];long_books={}
    for policy in (('vol',) if only_vol else ('fixed','beta','vol')):
      for name in ('A','B','C'):
       costs=(0.,.005,.01,.02,.05) if policy=='fixed' and name=='A' else (.01,)
       for borrow in costs:
        label=f'{name}_{policy}_{int(round(borrow*10000))}';logging.info('Running %s',label);handler=StrictObserved(max_stale_sessions=cfg['missing_returns']['max_stale_sessions']);stockpnl={};books={};error=''
        def observe(date,before,after,pnl,nav,previous):
            if borrow==.01:
                longs=after[(after>0)&(after.index!=INDEX)];books[date]=(longs/longs.sum()).sort_index() if len(longs) else pd.Series(dtype=float)
            for p,value in pnl.items():
                if p!=INDEX and before.get(p,0)<0:stockpnl[(int(p),date.year)]=stockpnl.get((int(p),date.year),0.)+value
        transform=beta_policy(betas) if policy=='beta' else (volatility_policy(feature_ret) if policy=='vol' else None)
        try:
            frame,diag=run(ret,trad,members,panels,calendar,closes,str(first.date()),END,kind=name,frequency='monthly',cost=.001,borrow=borrow,price_returns=retx,delisted=delisted,missing_handler=handler,crsp_flags=flags,weight_selector=select_index if name=='B' else None,formation_schedule=forms,target_transform=transform,observer=observe,borrow_exempt=[INDEX],allow_partial_orders=True);status='complete'
        except PathIncomplete as ex:frame,diag,status,error=ex.frame,ex.diagnostics,'incomplete',str(ex)
        frame=frame.loc[START:END] if len(frame) else frame;paths[(name,policy,borrow)]=frame
        if borrow==.01:long_books[(name,policy)]=books
        record=dict(portfolio=name,policy=policy,borrow=borrow,status=status,error=error,sample_end=str(frame.index.max().date()) if len(frame) else None,financing_cost='unavailable',index_implementation='total-return proxy; 10 bps trading, no independently observed carry')
        if len(frame)>1:
            stat=metrics(frame,market,risk);record.update(stat);record['partial_cumulative_return']=stat['cumulative_return']
            if status!='complete':
                for c in ('cumulative_return','annualized_return','volatility','sharpe','sortino','max_drawdown','alpha','beta','turnover','trade_cost','borrow_cost'):record[c]=np.nan
            else:
                record['cagr']=(1+stat['cumulative_return'])**(365.2425/(pd.Timestamp(END)-pd.Timestamp(START)).days)-1
                record['worst_day']=frame.net.min();record['worst_month']=frame.net.groupby(frame.index.to_period('M')).apply(lambda x:(1+x).prod()-1).min();record['tail_5pct']=frame.net.nsmallest(max(1,int(len(frame)*.05))).mean()
        summaries.append(record);missing.extend(dict(portfolio=name,policy=policy,borrow=borrow,**e) for e in handler.events)
        if len(diag):diagnostics.extend(diag.assign(portfolio=name,policy=policy,borrow=borrow).to_dict('records'))
        if name=='A' and policy=='fixed' and borrow==.01:
            stocks.extend(dict(permno=p,year=y,short_gross_pnl_initial_nav=v,status=status) for (p,y),v in stockpnl.items())
    summary=pd.DataFrame(summaries);summary.to_csv(out/'portfolio_comparison.csv',index=False);summary[summary.policy.eq('beta')].to_csv(out/'beta_exposure_comparison.csv',index=False);summary[summary.policy.eq('vol')].to_csv(out/'vol_matched_comparison.csv',index=False);summary[(summary.portfolio=='A')&(summary.policy=='fixed')].to_csv(out/'borrow_cost_sensitivity.csv',index=False)
    pd.DataFrame(missing).to_csv(out/'missing_events.csv',index=False);pd.DataFrame(diagnostics).to_csv(out/'execution_diagnostics.csv',index=False)
    names['namedt']=pd.to_datetime(names.namedt);stocks=pd.DataFrame(stocks)
    if len(stocks):
        n=names.sort_values('namedt').drop_duplicates('permno',keep='last');stocks=stocks.merge(n[['permno','ticker','issuernm']],on='permno',how='left')
    stocks.to_csv(out/'short_stock_contributions.csv',index=False)
    output_decomposition(out,paths,market,risk,summary,long_books)
    if not only_vol: annual_supplement(out,ret,retx,trad,delisted,members,panels,calendar,closes,first,forms,flags,cfg,market,risk)
    stats={'start':START,'end':END,'elapsed_seconds':round(time.monotonic()-began,2),'wrds_queries':db.query_stats,'query_count':len(db.query_stats),'log_file':str(log),'financing_cost':'unknown, not charged','index_proxy':'S&P 500 total return proxy; 10 bps per side, zero separately observed carry','borrow_availability':'assumed; historical data unavailable','annual_supplement':'not run in vol-only rerun' if only_vol else 'annual long, monthly short; non-December rebalance holds long shares fixed'}
    (out/'run_summary.json').write_text(json.dumps(stats,indent=2,default=str));logging.info('Outputs %s time %.1fs',out,stats['elapsed_seconds'])

def annual_supplement(out,ret,retx,trad,delisted,members,panels,calendar,closes,first,forms,flags,cfg,market,risk):
    """Keep long shares fixed between December formations while reselecting shorts."""
    state={'position':pd.Series(dtype=float),'nav':1.}
    def observe(date,before,after,pnl,nav,prev):state['position']=after.copy();state['nav']=nav
    def transform(date,target,rows):
        if date.month==12:return target
        long=state['position'][state['position']>0]/state['nav']
        s=panels['A'].loc[date].dropna();eligible=set(members.loc[(members.mbrstartdt<=date)&(members.mbrenddt>=date),'permno'])
        s=s[s.index.isin(eligible)&~s.index.isin(long.index)&trad.loc[date].reindex(s.index,fill_value=False)]
        s=s.sort_index().sort_values(kind='stable')
        if len(s)<10:return pd.concat([long,pd.Series(dtype=float)])
        return pd.concat([long,pd.Series(-.05,index=s.index[:10])])
    handler=StrictObserved(max_stale_sessions=cfg['missing_returns']['max_stale_sessions']);error=''
    try:
        frame,diag=run(ret,trad,members,panels,calendar,closes,str(first.date()),END,kind='A',frequency='monthly',cost=.001,borrow=.01,price_returns=retx,delisted=delisted,missing_handler=handler,crsp_flags=flags,formation_schedule=forms,target_transform=transform,observer=observe,borrow_exempt=[INDEX],freeze_long_when=lambda d:d.month!=12,allow_partial_orders=True);status='complete'
    except PathIncomplete as ex:frame,diag,status,error=ex.frame,ex.diagnostics,'incomplete',str(ex)
    frame=frame.loc[START:END] if len(frame) else frame
    row=dict(strategy='annual_long_monthly_short',status=status,error=error,sample_end=str(frame.index.max().date()) if len(frame) else None,note='Long shares held until next January-phase execution; short candidates exclude held long names.')
    if len(frame)>1:
        v=metrics(frame,market,risk);row['partial_cumulative_return']=v['cumulative_return']
        if status=='complete':row.update(v)
    pd.DataFrame([row]).to_csv(out/'annual_long_monthly_short.csv',index=False)
    pd.DataFrame(handler.events).to_csv(out/'annual_supplement_missing_events.csv',index=False)
    diag.to_csv(out/'annual_supplement_execution_diagnostics.csv',index=False)

def forecast_summary(data):
    rows=[]
    if data.empty:return pd.DataFrame()
    subset=data.copy();subset['side']=np.where((subset.side=='short_candidate')&(subset.formation_rank<=10),'bottom10',np.where((subset.side=='long_candidate')&(subset.formation_rank>subset.formation_universe-10),'top10',subset.side));data=pd.concat([data,subset[subset.side.isin(['bottom10','top10'])]],ignore_index=True)
    for (side,h),g in data.groupby(['side','horizon_sessions']):
        row={'side':side,'horizon_sessions':h,'observations':len(g),'formation_dates':g.date.nunique(),'mean_future_return':g.future_return.mean(),'mean_future_residual':g.future_residual.mean(),'positive_residual_over_20pct_rate':(g.future_residual>.20).mean(),'mean_residual_conditional_over_20pct':g.loc[g.future_residual>.20,'future_residual'].mean()}
        for c in ('momentum','recent_return','upside_beta','historical_volatility','dollar_volume'):
            row[c+'_spearman_future_return']=g[c].corr(g.future_return,method='spearman');row[c+'_spearman_future_residual']=g[c].corr(g.future_residual,method='spearman')
        rows.append(row)
    return pd.DataFrame(rows)

def output_decomposition(out,paths,market,risk,summary,long_books):
    book_checks=[];first_divergence={}
    for policy in ('fixed','beta','vol'):
      for a,b in [('A','B'),('C','B'),('C','A')]:
        left=long_books.get((a,policy),{});right=long_books.get((b,policy),{});dates=sorted(set(left)&set(right));mismatch=[]
        for date in dates:
            x=left[date];y=right[date]
            if not x.index.equals(y.index) or not np.allclose(x.to_numpy(),y.to_numpy(),rtol=1e-8,atol=1e-10):mismatch.append(date)
        first_divergence[(policy,a,b)]=mismatch[0] if mismatch else None
        book_checks.append(dict(policy=policy,comparison=a+'-'+b,days=len(dates),mismatch_days=len(mismatch),first_divergence=str(mismatch[0].date()) if mismatch else None,definition='same security IDs and normalized within-long-sleeve weights'))
    pd.DataFrame(book_checks).to_csv(out/'long_book_reconciliation.csv',index=False)
    rows=[]
    for (name,policy,borrow),frame in paths.items():
      if policy!='fixed' or borrow!=.01:continue
      for year,g in frame.groupby(frame.index.year):
        prior=(1+g.net).cumprod().shift(1,fill_value=1.);rally=market.reindex(g.index)>0
        rows.append(dict(portfolio=name,year=year,days=len(g),long_gross_contribution=(prior*g['long']).sum(),short_gross_contribution=(prior*g['short']).sum(),short_pnl_on_market_up_days=(prior*g['short']).where(rally,0).sum(),long_beta=g['long'].cov(market.reindex(g.index))/market.reindex(g.index).var(),short_beta=g['short'].cov(market.reindex(g.index))/market.reindex(g.index).var(),net_beta=g.net.cov(market.reindex(g.index))/market.reindex(g.index).var(),average_gross=g.gross_exposure.mean(),average_net=g.net_exposure.mean(),trading_cost=(prior*g.trade_cost).sum(),borrowing_cost=(prior*g.borrow_cost).sum(),financing_cost=np.nan,net_return=(1+g.net).prod()-1,status='observed_or_provisional' if g.index.equals(market.index[market.index.year==year]) else 'partial_year'))
    pd.DataFrame(rows).to_csv(out/'short_loss_decomposition.csv',index=False)
    pair=[]
    for pol in ('fixed','beta','vol'):
      for a,b in [('A','B'),('C','B'),('C','A')]:
        fa=paths.get((a,pol,.01));fb=paths.get((b,pol,.01))
        if fa is None or fb is None:continue
        joined=pd.concat([fa.net.rename('a'),fb.net.rename('b')],axis=1,join='inner').dropna();cutoff=first_divergence[(pol,a,b)]
        if cutoff is not None:joined=joined.loc[joined.index<cutoff]
        delta=joined.a-joined.b;lo,hi=block_bootstrap(delta)
        pair.append(dict(policy=pol,comparison=a+'-'+b,start=str(joined.index.min().date()) if len(joined) else None,end=str(joined.index.max().date()) if len(joined) else None,days=len(joined),sample='full' if len(joined) and joined.index.max()==pd.Timestamp(END) else 'partial',long_book_first_divergence=str(cutoff.date()) if cutoff is not None else None,mean_daily=delta.mean(),annualized_mean=delta.mean()*252,ci_low=lo,ci_high=hi,block_sessions=21,replications=2000))
    pd.DataFrame(pair).to_csv(out/'paired_bootstrap_results.csv',index=False)
    checks=[]
    for key,f in paths.items():
        if len(f):checks.append(dict(portfolio=key[0],policy=key[1],borrow=key[2],max_accounting_error=float((f.net-(f['long']+f['short']-f.trade_cost-f.borrow_cost)).abs().max()),assumed_financing_cost_excluded=True,pending_days=int(f.pending_valuation.sum()) if 'pending_valuation' in f else 0))
    pd.DataFrame(checks).to_csv(out/'reconciliation_checks.csv',index=False)

if __name__=='__main__':main()
