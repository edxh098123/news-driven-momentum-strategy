"""Causal market-model short ablations; CRSP inputs remain in memory."""
import json,logging,os,sys,time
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
from method.signals import formation_dates,weights
from method.short_diagnostics import INDEX,estimate_betas,block_bootstrap
from method.asymmetric_short import residual_history,residual_intermediate,recent_six,recent_residual_six,risk_features,build_target,dynamic_beta
from method.engine import run,PathIncomplete
from method.report import metrics
from experiments.intermediate_long_history import StrictObserved

START='2010-01-01';END='2025-12-31';WARM='2005-01-01'
MODELS=('B0','B0_common','B1','B2','S1','S2','S3','S4','S5','S6','SCOV')
PARENTS={'B0_common':'B0','S1':'B0_common','S2':'B0','S3':'S1','S4':'S1','S5':'S1','S6':'S3','SCOV':'S1','B2':'B0','B0':'B1'}
class Handler(StrictObserved):record_positions=True

def main():
    began=time.monotonic();out=ROOT/'result/experiments/asymmetric_short_forecasting'
    if out.exists() and any(out.iterdir()):out=out/f'run_{time.time_ns()}'
    out.mkdir(parents=True,exist_ok=True);log=ROOT/'logs'/f'asymmetric_short_{time.strftime("%Y%m%d_%H%M%S")}.log'
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(message)s',handlers=[logging.StreamHandler(),logging.FileHandler(log)])
    cfg=json.loads((ROOT/'config/settings.json').read_text());os.environ.setdefault('PGOPTIONS','-c statement_timeout=300000')
    schedule=xc.get_calendar('XNYS',start=WARM,end=END).schedule;calendar=pd.DatetimeIndex(schedule.index).tz_localize(None);closes=pd.Series(pd.to_datetime(schedule.close,utc=True).values,index=calendar).dt.tz_localize('UTC')
    db=DataAccess(cfg['wrds_user'])
    try:
        logging.info('Loading historical universe and CRSP observations')
        members=db.membership(WARM,END);prices=db.prices(WARM,END,WARM,audit_actions=True);dl=db.delistings(WARM,END,members.permno.dropna().astype(int).unique().tolist());benchmark=db.benchmark(WARM,END);rf=db.riskfree(WARM,END)
    finally:db.close()
    prices['feature_ret']=prices.dlyret.mask(prices.dlyretdurflg.fillna('').str.startswith('P'))
    features=prices.pivot(index='dlycaldt',columns='permno',values='feature_ret').reindex(calendar).astype(float)
    ret=prices.pivot(index='dlycaldt',columns='permno',values='dlyret').reindex(calendar).astype(float);retx=prices.pivot(index='dlycaldt',columns='permno',values='dlyretx').reindex(calendar).astype(float)
    delisted=prices.assign(flag=prices.dlydelflg.eq('Y')).pivot(index='dlycaldt',columns='permno',values='flag').reindex(calendar).fillna(False).astype(bool)
    prices['can_trade']=prices.dlyprc.notna()&(prices.dlyprc.astype(float)>0)&prices.tradingstatusflg.eq('A')&prices.dlydelflg.ne('Y');trad=prices.pivot(index='dlycaldt',columns='permno',values='can_trade').reindex(calendar).fillna(False).astype(bool)
    flags=build_crsp_flags(prices,dl);del prices
    levels=benchmark.assign(datadate=pd.to_datetime(benchmark.datadate)).set_index('datadate').prccddiv.astype(float).sort_index();market=levels.pct_change(fill_method=None).reindex(calendar);risk=rf.assign(date=pd.to_datetime(rf.date)).set_index('date').rf.astype(float).reindex(calendar)
    required=calendar[(calendar>=pd.Timestamp(START)) & (calendar<=pd.Timestamp(END))]
    if market.reindex(required).isna().any() or risk.reindex(required).isna().any():raise ValueError('Missing market or risk-free observations during study period')
    first=calendar[calendar<pd.Timestamp(START)][-1];forms=formation_dates(calendar,'monthly');forms=forms[(forms>=first)&(forms<=pd.Timestamp(END))]
    logging.info('Computing rolling one-step market residuals and pre-2010 IVOL cutoff')
    residual=residual_history(features,market,calendar);training=[]
    for date in formation_dates(calendar,'monthly'):
        if not pd.Timestamp('2009-01-01')<=date<=first:continue
        _,vol=risk_features(features,market,date);elig=set(members.loc[(members.mbrstartdt<=date)&(members.mbrenddt>=date),'permno']);training.extend(vol[vol.index.isin(elig)].dropna().tolist())
    if len(training)<500:raise ValueError('Insufficient pre-2010 IVOL training sample')
    threshold=float(np.quantile(training,.8));logging.info('Pre-2010 IVOL threshold %.6f',threshold)
    targets={};beta_targets={};meta=[];forecast=[];riskchecks=[];selection={};raw_signals={}
    for d in forms:
        elig=set(members.loc[(members.mbrstartdt<=d)&(members.mbrenddt>=d),'permno']);valid=trad.loc[d];elig={p for p in elig if bool(valid.get(p,False))}
        raw=intermediate_signal(ret,calendar,d);raw_signals[d]=raw;res=residual_intermediate(residual,calendar,d);recent=recent_six(features,calendar,d);recent_residual=recent_residual_six(residual,calendar,d);beta,ivol=risk_features(features,market,d);_,up=estimate_betas(features,market,d)
        common_raw=raw.where(res.notna());common_res=res.where(raw.notna())
        window=features.loc[:d].tail(252);selected={}
        for model in MODELS:
            sig=common_res if model in ('S1','S3','S4','S5','S6','SCOV') else (common_raw if model=='B0_common' else raw)
            target,info=build_target(raw,sig,recent,ivol,elig,model,threshold,window,up)
            controlled,control=dynamic_beta(target,beta);targets[(d,model)]=target;beta_targets[(d,model)]=controlled
            shorts=target[(target<0)&(target.index!=INDEX)].index;selected[model]=set(shorts)
            meta.append(dict(date=d,model=model,**info,stock_short_gross=float(-target.drop(INDEX,errors='ignore').clip(upper=0).sum()),max_short=float(-target.drop(INDEX,errors='ignore').clip(upper=0).min()) if len(target) else 0.,short_hhi=float(((target.drop(INDEX,errors='ignore').clip(upper=0))**2).sum()),beta_control_reason=control.get('reason'),residual_exante_beta=control.get('residual_beta'),index_overlay=control.get('actual_overlay'),index_net=control.get('actual_hedge')))
        orig_order=raw[raw.index.isin(elig)&~raw.index.isin(targets[(d,'B0')][targets[(d,'B0')]>0].index)].dropna().sort_index().sort_values(kind='stable').index[:30]
        residual_order=common_res[common_res.index.isin(elig)&~common_res.index.isin(targets[(d,'B0')][targets[(d,'B0')]>0].index)].dropna().sort_index().sort_values(kind='stable').index[:30]
        for base,ids in [('original',orig_order),('residual',residual_order)]:
            selected['veto_'+base+'_rejected']={p for p in ids if pd.notna(recent.get(p)) and recent[p]>0}
            selected['veto_'+base+'_retained']={p for p in ids if pd.notna(recent.get(p)) and recent[p]<=0}
        baseline=selected['B0'];
        for model in selected:selection[(d,model)]=len(baseline&selected[model])/10.
        ix=calendar.get_loc(d)
        for h in (21,63,126):
            future=features.iloc[ix+2:ix+2+h];fm=market.iloc[ix+2:ix+2+h];fr=risk.iloc[ix+2:ix+2+h]
            if len(future)!=h or fm.isna().any() or fr.isna().any():continue
            universe=set().union(*selected.values());ids=[p for p in universe if p!=INDEX]
            if not ids:continue
            total=(1+future.reindex(columns=ids)).prod(min_count=h)-1;mr=(1+fm).prod()-1;rfr=(1+fr).prod()-1;eps=total-(rfr+beta.reindex(ids)*(mr-rfr))
            for model,chosen in selected.items():
                for p in chosen:
                    if pd.isna(total.get(p)) or pd.isna(eps.get(p)):continue
                    forecast.append(dict(date=d,model=model,permno=p,horizon=h,future_market=mr,future_return=total[p],future_residual=eps[p],ivol=ivol.get(p),recent_return=recent.get(p),recent_residual=recent_residual.get(p),residual_signal=res.get(p),market_beta=beta.get(p),upside_beta=up.get(p),overlap=selection[(d,model)]))
        future21=features.iloc[ix+2:ix+23];market21=market.iloc[ix+2:ix+23]
        if len(future21)==21 and market21.notna().all():
            for model in MODELS:
                target=targets[(d,model)];stocks=target.drop(INDEX,errors='ignore');ids=stocks.index;sample=future21.reindex(columns=ids)
                if len(ids)==0 or sample.isna().any().any() or beta.reindex(ids).isna().any():continue
                long=stocks.clip(lower=0);short=stocks.clip(upper=0);h=float(target.get(INDEX,0.));path=sample.mul(stocks,axis=1).sum(axis=1)+h*market21;den=market21.var(ddof=1)
                pred_long=float((long*beta.reindex(ids)).sum());pred_short=float((short*beta.reindex(ids)).sum());pred=pred_long+pred_short+h;real=path.cov(market21)/den if den>0 else np.nan
                riskchecks.append(dict(date=d,model=model,predicted_long_beta=pred_long,predicted_short_beta=pred_short,predicted_net_beta=pred,predicted_short_upside_beta=float((short*up.reindex(ids)).sum()) if up.reindex(short[short<0].index).notna().all() else np.nan,next_21d_realized_beta=real,absolute_error_dynamic=abs(pred-real),absolute_error_static_zero=abs(real),note='static formation weights diagnostic; not realized trading path'))
    pd.DataFrame(riskchecks).to_csv(out/'time_varying_beta_forecast.csv',index=False)
    metadata=pd.DataFrame(meta);metadata.to_csv(out/'feature_diagnostics.csv',index=False)
    forecasts=pd.DataFrame(forecast);forecasts.to_csv(out/'derived_forecast_observations.csv',index=False);forecast_summary(forecasts).to_csv(out/'forecasting_results.csv',index=False)
    ret[INDEX]=market;retx[INDEX]=market;trad[INDEX]=market.notna();delisted[INDEX]=False;ret=ret.copy();retx=retx.copy();trad=trad.copy();delisted=delisted.copy()
    panel={'base':pd.DataFrame.from_dict(raw_signals,orient='index').reindex(calendar)}
    paths={};rows=[];events=[];diagnostics=[];books={};daily=[]
    def execute(model,control,loss=None):
        handler=Handler(loss,max_stale_sessions=cfg['missing_returns']['max_stale_sessions']);track={};short_contrib=[];state={'prev_date':None};error='';label='strict' if loss is None else f'delist_-{int(-loss*100)}pct'
        def observer(d,before,after,pnl,nav,prev):
            longs=after[(after>0)&(after.index!=INDEX)];track[d]=(longs/longs.sum()).sort_index() if len(longs) else pd.Series(dtype=float)
            longidx=before[before>0].drop(INDEX,errors='ignore').index;shortidx=before[before<0].drop(INDEX,errors='ignore').index
            old=before.copy()
            if len(old):
                pr=retx.loc[d].reindex(old.index).fillna(0.);old=old*(1+pr);term=delisted.loc[d].reindex(old.index,fill_value=False);old=old[~term]
            ids=old.index.union(after.index);o=old.reindex(ids,fill_value=0.);a=after.reindex(ids,fill_value=0.)
            eqids=ids[ids!=INDEX];longtr=(a.reindex(eqids).clip(lower=0)-o.reindex(eqids).clip(lower=0)).abs().sum()*.001/prev
            shorttr=(a.reindex(eqids).clip(upper=0)-o.reindex(eqids).clip(upper=0)).abs().sum()*.001/prev
            hedgecost=abs(float(a.get(INDEX,0.)-o.get(INDEX,0.)))*.001/prev
            gap=(d-state['prev_date']).days if state['prev_date'] is not None else 0;borrow=float(-before.reindex(shortidx).sum()*.01*gap/365./prev);state['prev_date']=d
            short_contrib.append(dict(date=d,long_pnl=float(pnl.reindex(longidx,fill_value=0).sum()/prev),short_pnl=float(pnl.reindex(shortidx,fill_value=0).sum()/prev),hedge_pnl=float(pnl.get(INDEX,0.)/prev),long_trade=longtr,short_trade=shorttr,hedge_trade=hedgecost,short_borrow=borrow))
        def transform(d,target,prior):
            if handler.pending:raise PathIncomplete(f'{d.date()} pending valuation on formation; cannot safely trade',prior,[])
            return (beta_targets if control=='beta' else targets).get((d,model),pd.Series(dtype=float))
        try:
            frame,diag=run(ret,trad,members,panel,calendar,closes,str(first.date()),END,kind='base',frequency='monthly',cost=.001,borrow=.01,price_returns=retx,delisted=delisted,missing_handler=handler,crsp_flags=flags,formation_schedule=forms,target_transform=transform,observer=observer,borrow_exempt=[INDEX],allow_partial_orders=True);status='strict_complete' if loss is None else 'scenario_complete'
        except PathIncomplete as ex:frame,diag,status,error=ex.frame,ex.diagnostics,'strict_incomplete' if loss is None else 'scenario_incomplete',str(ex)
        frame=frame.loc[START:END] if len(frame) else frame;key=(model,control,label);paths[key]=frame
        if loss is None:books[(model,control)]=track
        entry=dict(model=model,control=control,scenario=label,status=status,error=error,sample_end=str(frame.index.max().date()) if len(frame) else None,borrow_rate=.01,borrow_availability='assumed',financing_cost='unknown_not_charged')
        if len(frame)>1:
            m=metrics(frame,market,risk);entry['partial_cumulative_return']=m['cumulative_return'];entry['pending_days']=int(frame.pending_valuation.sum()) if 'pending_valuation' in frame else 0
            if status.endswith('complete') and not status.endswith('incomplete'):
                entry.update(m);entry['cagr']=(1+m['cumulative_return'])**(365.2425/(pd.Timestamp(END)-pd.Timestamp(START)).days)-1;entry['tail_5pct']=frame.net.nsmallest(max(1,int(len(frame)*.05))).mean();entry['worst_day']=frame.net.min()
            sub=pd.DataFrame(short_contrib).set_index('date').reindex(frame.index);prior=(1+frame.net).cumprod().shift(1,fill_value=1.);prefix='' if status in ('strict_complete','scenario_complete') else 'partial_'
            entry[prefix+'long_gross_contribution']=float((prior*sub.long_pnl).sum());entry[prefix+'short_gross_contribution']=float((prior*sub.short_pnl).sum());entry[prefix+'hedge_gross_contribution']=float((prior*sub.hedge_pnl).sum())
            entry[prefix+'short_net_contribution']=float((prior*(sub.short_pnl-sub.short_trade-sub.short_borrow)).sum())
            for col in ('long_trade','short_trade','hedge_trade','short_borrow'):entry[prefix+col+'_cost']=float((prior*sub[col]).sum())
            entry['cost_reconciliation_error']=float((frame.trade_cost-(sub.long_trade+sub.short_trade+sub.hedge_trade)).abs().max())
            daily.append(pd.DataFrame(dict(date=frame.index,model=model,control=control,scenario=label,nav=100*(1+frame.net).cumprod().to_numpy(),net=frame.net.to_numpy(),short=sub.short_pnl.to_numpy(),hedge=sub.hedge_pnl.to_numpy(),gross=frame.gross_exposure.to_numpy(),net_exposure=frame.net_exposure.to_numpy())))
        rows.append(entry)
        for event in handler.events:events.append({**event,'model':model,'control':control,'scenario_name':label})
        if len(diag):diagnostics.extend(diag.assign(model=model,control=control,scenario_name=label).to_dict('records'))
        return status,error
    for control in ('fixed','beta'):
        for model in MODELS:
            logging.info('Running %s %s',model,control);state,error=execute(model,control)
            if state=='strict_incomplete' and 'missing delisting return' in error:
                for loss in (-.3,-.55,-1.):execute(model,control,loss)
    rows.extend([dict(model='S7',control=c,scenario='unavailable',status='unavailable',error='point-in-time crowding/borrow data unavailable',borrow_availability='unavailable',financing_cost='unknown_not_charged') for c in ('fixed','beta')])
    table=pd.DataFrame(rows);table.to_csv(out/'portfolio_metrics.csv',index=False);table.to_csv(out/'beta_control_comparison.csv',index=False);pd.DataFrame(events).to_csv(out/'missing_events.csv',index=False);pd.DataFrame(diagnostics).to_csv(out/'execution_diagnostics.csv',index=False)
    if daily:pd.concat(daily).to_csv(out/'derived_daily_portfolios.csv',index=False)
    finalize(out,paths,table,books,metadata,forecasts,market,risk,selection)
    stats=dict(start=START,end=END,elapsed_seconds=round(time.monotonic()-began,2),wrds_query_count=len(db.query_stats),queries=db.query_stats,log_file=str(log),ivol_training='2009 monthly historical-membership pooled 80th percentile',ivol_threshold=threshold,factor_model='causal market model; FF3 historical vintages unavailable',stock_borrow='assumed available at 1% annualized',financing='unknown; not charged',index='total-return proxy, 10bps execution, carry unavailable',crowding='publication-aware historical short-interest and stock-loan coverage not established; unavailable',attempts='B0/B1/B2 and S1–S6/SCOV; fixed and beta controls; no threshold or parameter search')
    (out/'run_summary.json').write_text(json.dumps(stats,indent=2,default=str));logging.info('Output %s, elapsed %.1f sec',out,stats['elapsed_seconds'])

def forecast_summary(data):
    if data.empty:return pd.DataFrame()
    rows=[]
    for (model,h),g in data.groupby(['model','horizon']):
        row=dict(model=model,horizon_sessions=h,observations=len(g),formation_dates=g.date.nunique(),mean_return=g.future_return.mean(),mean_residual=g.future_residual.mean(),negative_return_rate=(g.future_return<0).mean(),negative_residual_rate=(g.future_residual<0).mean(),positive_residual_over_20pct_rate=(g.future_residual>.2).mean(),mean_extreme_residual=g.loc[g.future_residual>.2,'future_residual'].mean(),mean_overlap=g.overlap.mean())
        for feature in ('ivol','recent_return','recent_residual','residual_signal','market_beta','upside_beta'):row[feature+'_spearman_future_residual']=g[feature].corr(g.future_residual,method='spearman')
        rows.append(row)
    return pd.DataFrame(rows)

def finalize(out,paths,table,books,meta,forecasts,market,risk,selection):
    overlap=pd.DataFrame([dict(date=d,model=m,overlap=v) for (d,m),v in selection.items()]);overlap.to_csv(out/'short_selection_overlap.csv',index=False)
    paired=[];recon=[]
    for control in ('fixed','beta'):
        for model,parent in PARENTS.items():
            left=paths.get((model,control,'strict'));right=paths.get((parent,control,'strict'))
            if left is None or right is None or left.empty or right.empty:continue
            a=books.get((model,control),{});b=books.get((parent,control),{});dates=sorted(set(a)&set(b));mismatch=[]
            for d in dates:
                x,y=a[d],b[d]
                if not x.index.equals(y.index) or not np.allclose(x.to_numpy(),y.to_numpy(),rtol=1e-8,atol=1e-10):mismatch.append(d)
            joined=pd.concat([left.net.rename('a'),right.net.rename('b')],axis=1,join='inner').dropna();cut=mismatch[0] if mismatch else None
            if cut is not None:joined=joined.loc[joined.index<cut]
            dif=joined.a-joined.b;lo,hi=block_bootstrap(dif)
            paired.append(dict(model=model,parent=parent,control=control,start=str(joined.index.min().date()) if len(joined) else None,end=str(joined.index.max().date()) if len(joined) else None,days=len(joined),sample='full' if len(joined) and joined.index.max()==pd.Timestamp(END) else 'partial',annualized_mean_difference=dif.mean()*252,ci_low=lo,ci_high=hi,block_sessions=21,bootstrap_repetitions=2000,long_book_first_divergence=str(cut.date()) if cut is not None else None))
            recon.append(dict(check='long_book',model=model,parent=parent,control=control,compared_days=len(dates),mismatch_days=len(mismatch),first_divergence=str(cut.date()) if cut is not None else None))
    for key,frame in paths.items():
        if len(frame):recon.append(dict(check='nav_accounting',model=key[0],control=key[1],scenario=key[2],max_error=float((frame.net-(frame['long']+frame['short']-frame.trade_cost-frame.borrow_cost)).abs().max()),pending_days=int(frame.pending_valuation.sum()) if 'pending_valuation' in frame else 0))
    paired=pd.DataFrame(paired);paired.to_csv(out/'paired_bootstrap_results.csv',index=False);pd.DataFrame(recon).to_csv(out/'reconciliation_checks.csv',index=False)
    strict=table[table.scenario.eq('strict')].copy();strict['parent']=strict.model.map(PARENTS);abl=strict.merge(paired,on=['model','parent','control'],how='left');abl.to_csv(out/'ablation_comparison.csv',index=False)
    forecast_summary(forecasts).to_csv(out/'short_tail_risk.csv',index=False)
    pd.DataFrame([dict(data='stock_loan_fee',status='unavailable',detail='Cboe view denied by underlying cboe_eod schema; no historical executable loan fee used'),dict(data='borrow_availability_recall',status='unavailable',detail='not accessible with verified point-in-time history; assumed available'),dict(data='short_interest',status='unavailable_for_PIT',detail='comp.sec_shortint accessible 2010–2025 but has no release timestamp; FINRA schema usage denied'),dict(data='borrow_cost_assumption',status='scenario_assumption',detail='1% annualized stock borrow; no observed fee; index borrow 0; financing unknown')]).to_csv(out/'borrow_cost_analysis.csv',index=False)
    create_plots(out,paths,meta,forecasts,overlap,market)

def create_plots(out,paths,meta,forecasts,overlap,market):
    fig,ax=plt.subplots(figsize=(11,5))
    for model in ('B0','B0_common','B1','B2','S1','S2','S3','S4','S5','S6','SCOV'):
        f=paths.get((model,'fixed','strict'))
        if f is not None and len(f):(100*(1+f.net).cumprod()).plot(ax=ax,label=model+(' incomplete' if f.index.max()<pd.Timestamp(END) else ''))
    ax.set_ylabel('NAV (initial 100)');ax.legend(ncol=2,fontsize=7);fig.tight_layout();fig.savefig(out/'strategy_nav_comparison.png',dpi=130);plt.close(fig)
    fig,ax=plt.subplots(figsize=(10,4));overlap[overlap.model.isin(MODELS)].groupby('model').overlap.mean().reindex(MODELS).plot.bar(ax=ax);ax.set_ylabel('Mean overlap with B0');fig.tight_layout();fig.savefig(out/'short_selection_overlap.png',dpi=130);plt.close(fig)
    f=forecast_summary(forecasts)
    for models,filename,col,title in [(('B0','S1'),'residual_momentum_performance.png','mean_residual','Forward residual return'),(('veto_original_rejected','veto_original_retained','veto_residual_rejected','veto_residual_retained'),'veto_effectiveness.png','mean_residual','Forward residual by veto outcome')]:
        fig,ax=plt.subplots(figsize=(10,4));g=f[(f.model.isin(models))&(f.horizon_sessions==63)].set_index('model').reindex(models);ax.bar(range(len(models)),g[col]*100);ax.set_xticks(range(len(models)),models,rotation=25,ha='right');ax.set_ylabel(title+' (%)');fig.tight_layout();fig.savefig(out/filename,dpi=130);plt.close(fig)
    fig,ax=plt.subplots(figsize=(8,4));g=forecasts[(forecasts.model=='S1')&(forecasts.horizon==21)].dropna(subset=['ivol']).copy()
    if len(g):g['ivol_group']=pd.qcut(g.ivol,5,duplicates='drop');g.groupby('ivol_group',observed=True).future_residual.apply(lambda x:(x>.2).mean()).plot.bar(ax=ax)
    ax.set_ylabel('Positive residual >20% rate');ax.set_title('Retrospective IVOL groups, not trading thresholds');fig.tight_layout();fig.savefig(out/'ivol_risk_analysis.png',dpi=130);plt.close(fig)
    fig,ax=plt.subplots(figsize=(10,4))
    for model in ('B0','S1','S6'):
        f=paths.get((model,'beta','strict'))
        if f is not None and len(f):
            m=market.reindex(f.index);b=f.net.rolling(252,min_periods=126).cov(m)/m.rolling(252,min_periods=126).var();b.plot(ax=ax,label=model)
    ax.axhline(0,color='black',lw=.5);ax.legend();ax.set_ylabel('Rolling net beta');fig.tight_layout();fig.savefig(out/'rolling_net_beta.png',dpi=130);plt.close(fig)
    fig,ax=plt.subplots(figsize=(10,4))
    for model in ('B0','B1','S1','S6'):
        f=paths.get((model,'fixed','strict'))
        if f is not None and len(f):
            v=(1+f.net).cumprod();(v/v.cummax().clip(lower=1)-1).plot(ax=ax,label=model)
    ax.legend();ax.set_ylabel('Drawdown');fig.tight_layout();fig.savefig(out/'drawdown_comparison.png',dpi=130);plt.close(fig)

if __name__=='__main__':main()
