"""News research orchestration over the unchanged CRSP engine and missing-return handler."""
import json,logging
from pathlib import Path
import numpy as np
import pandas as pd
from method.engine import PathIncomplete
from method.delisting_accounting import run_academic as run,AcademicMissingReturnHandler,DelistingAccountingPolicy
from method.missing_returns import MissingReturnHandler
from method.signals import formation_dates
from method.report import metrics
from method.news_directional import build_scores,coverage_matrices,directional_weights,news_formation_dates
from data.collect import build_crsp_flags
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

class NewsAuditHandler(AcademicMissingReturnHandler):
    require_action_audit=True
    record_positions=True


def forward_diagnostics(scores,returns,members,out,version,group_features=None):
    """Formation-date cross sections, execution-close forward returns; no labels in signals."""
    forms=formation_dates(scores.index,'monthly');rows=[];groups=[];strata=[];labels=[]
    for h in (5,21,63):
        # At formation t, execution is t+1 close. Label spans t+2,...,t+1+h.
        forward=(1+returns).rolling(h,min_periods=h).apply(np.prod,raw=True).shift(-(h+1))-1
        for date in forms:
            if date not in scores.index:continue
            eligible=set(members.loc[(members.mbrstartdt<=date)&(members.mbrenddt>=date),'permno'])
            candidates=scores.loc[date].dropna();candidates=candidates[candidates.index.isin(eligible)]
            labels.append(dict(date=date,horizon=h,scored=len(candidates),complete_forward=int(forward.loc[date].reindex(candidates.index).notna().sum()),missing_forward=int(forward.loc[date].reindex(candidates.index).isna().sum()),label_rule='complete observed single-session returns after execution; censoring/delisting bias remains'))
            pair=pd.concat([scores.loc[date].rename('score'),forward.loc[date].rename('forward')],axis=1).dropna()
            pair=pair[pair.index.isin(eligible)]
            if len(pair)<5:continue
            ic=pair.score.corr(pair.forward,method='spearman') if pair.score.nunique()>1 else np.nan
            rows.append(dict(date=date,horizon=h,n=len(pair),rank_ic=ic,version=version))
            if group_features is not None and len(group_features):
                attributes=group_features[group_features.date.eq(date)].set_index('permno')
                tagged=pair.join(attributes[['industry_group','size_group']],how='left')
                for group_col in ('industry_group','size_group'):
                    for group_name,part in tagged.groupby(group_col,observed=True):
                        for sign,name in ((1,'positive'),(-1,'negative')):
                            z=part[part.score*sign>0]
                            strata.append(dict(date=date,horizon=h,group_type=group_col,group=group_name,direction=name,n=len(z),mean_forward=z.forward.mean(),version=version))
            for sign,name in ((1,'positive'),(-1,'negative')):
                z=pair[pair.score*sign>0]
                groups.append(dict(date=date,horizon=h,group=name,n=len(z),mean_forward=z.forward.mean(),version=version))
    pd.DataFrame(labels).to_csv(out/'forward_label_coverage.csv',index=False)
    pd.DataFrame(strata,columns=['date','horizon','group_type','group','direction','n','mean_forward','version']).to_csv(out/'industry_size_forward_groups.csv',index=False)
    pd.DataFrame(rows,columns=['date','horizon','n','rank_ic','version']).to_csv(out/'rank_ic.csv',index=False);pd.DataFrame(groups,columns=['date','horizon','group','n','mean_forward','version']).to_csv(out/'forward_group_returns.csv',index=False)
    # Non-overlapping month-level moving-block bootstrap of the IC mean, not i.i.d. company rows.
    ci=[];rng=np.random.default_rng(417)
    f=pd.DataFrame(rows)
    for h in (5,21,63):
        a=f.loc[f.horizon.eq(h),'rank_ic'].dropna().to_numpy() if len(f) else np.array([])
        if len(a)<12:continue
        length=6;means=[]
        for _ in range(1000):
            starts=rng.integers(0,len(a),size=int(np.ceil(len(a)/length)))
            sample=np.concatenate([a[(np.arange(length)+s)%len(a)] for s in starts])[:len(a)]
            means.append(sample.mean())
        ci.append(dict(horizon=h,mean_ic=a.mean(),ci_low=np.quantile(means,.025),ci_high=np.quantile(means,.975),months=len(a),block_months=6,replications=1000,limitation='cross-sectional aggregation; overlapping horizons and few historical shocks remain'))
    pd.DataFrame(ci,columns=['horizon','mean_ic','ci_low','ci_high','months','block_months','replications','limitation']).to_csv(out/'rank_ic_block_bootstrap.csv',index=False)


def execute_research(db,members,links,daily,coverage,clock,cfg,out):
    out=Path(out);calendar=clock.sessions[clock.sessions<=pd.Timestamp(cfg['end'])]
    import hashlib,inspect
    executed={'evaluation_sha256':hashlib.sha256(inspect.getsource(execute_research).encode()).hexdigest(),
      'direction_module_sha256':hashlib.sha256(Path(__file__).with_name('news_directional.py').read_bytes()).hexdigest(),
      'source_rosters':{'A':['sec_insiders_verified_public_market_direction_only'],'B':['ravenpack_archived_ESS','sec_insiders_P_A_purchase_action_candidate']},
      'A_admission':'no inferred positive P/A without public-market and security-class evidence; none currently certified',
      'B_status':'RETROSPECTIVE_EXPLORATORY; revision/identity/transaction-context assumptions',
      'normalization':'source sign-preserving contemporaneous RMS; equal fixed source weights; every source needs archive-window coverage; unknown is never zero',
      'lookbacks':'21 sessions plus preceding non-overlapping 252 sessions; no price factor',
      'costs':{'transaction':cfg['transaction_cost'],'borrow_scenarios':cfg['borrow_rates'],'cash_interest':0.,'short_proceeds_interest':0.,'unverified_negative_cash_financing':'path incomplete'},
      'diagnostic_only':'SIC/size groups and future labels never enter signal or selector'}
    (out/'executed_signal_specification.json').write_text(json.dumps(executed,indent=2))

    evaluation=calendar[(calendar>=pd.Timestamp(cfg['start']))&(calendar<=pd.Timestamp(cfg['end']))]
    if hasattr(db,'query'):
        from data.news.diagnostics import directional_field_census
        logging.info('Auditing actual field nulls and physical duplicates for admitted directional sources')
        census=directional_field_census(db,links,pd.Timestamp(cfg['start']).year,pd.Timestamp(cfg['end']).year)
        census.to_csv(out/'directional_field_census.csv',index=False)
        # Event identity cannot be reconstructed by inventing IDs. Quarantine a source/year
        # with untraceable observations instead of silently letting them drive a score.
        invalid=census[(census.source.eq('ravenpack'))&(census.get('missing_rp_story_id',pd.Series(0,index=census.index)).fillna(0)>0)]
        for bad in invalid.itertuples():
            mask=coverage.source.eq(bad.source)&pd.to_datetime(coverage.start).dt.year.eq(bad.year)
            coverage.loc[mask,'status']='quarantined_untraceable_story_ids'
        coverage.to_csv(out/'effective_source_month_coverage.csv',index=False)
    logging.info('Reading disjoint annual CRSP batches once; all News paths reuse the same panels')
    dl=db.delistings(cfg['warm_start'],cfg['end'],members.permno.unique().astype(int).tolist())
    panels={key:[] for key in ('ret','retx','tradable','terminal','labels')};flags={};price_batches=[];terminal_records=[]
    boundaries=[pd.Timestamp(cfg['warm_start'])]+list(pd.date_range(pd.Timestamp(cfg['warm_start'])+pd.offsets.YearBegin(),cfg['end'],freq='YS'))+[pd.Timestamp(cfg['end'])+pd.Timedelta(days=1)]
    boundaries=sorted(set(boundaries))
    for left,right in zip(boundaries[:-1],boundaries[1:]):
        prices=db.prices(str(left.date()),str((right-pd.Timedelta(days=1)).date()),cfg['warm_start'],audit_actions=True)
        price_batches.append({'start':str(left.date()),'stop_exclusive':str(right.date()),'rows':len(prices)})
        flags.update(build_crsp_flags(prices,dl))
        terminal_records.extend(prices.loc[prices.dlydelflg.eq('Y')].to_dict('records'))
        def pivot(col):return prices.pivot(index='dlycaldt',columns='permno',values=col)
        r=pivot('dlyret').astype(float);rx=pivot('dlyretx').astype(float)
        multiple=pivot('dlyretdurflg').apply(lambda c:c.fillna('').astype(str).str.startswith('P'))
        panels['ret'].append(r);panels['retx'].append(rx);panels['labels'].append(r.mask(multiple))
        trad=prices.assign(can_trade=prices.dlyprc.notna()&(prices.dlyprc.astype(float)>0)&prices.tradingstatusflg.eq('A')&prices.dlydelflg.ne('Y')).pivot(index='dlycaldt',columns='permno',values='can_trade')
        panels['tradable'].append(trad);panels['terminal'].append(pivot('dlydelflg').eq('Y'))
        logging.info('CRSP batch %s..%s rows=%d',left.date(),(right-pd.Timedelta(days=1)).date(),len(prices))
        del prices,r,rx,trad,multiple
    ret=pd.concat(panels['ret']).reindex(calendar);retx=pd.concat(panels['retx']).reindex(index=calendar,columns=ret.columns)
    label_returns=pd.concat(panels['labels']).reindex(index=calendar,columns=ret.columns)
    trad=pd.concat(panels['tradable']).reindex(index=calendar,columns=ret.columns).fillna(False).astype(bool)
    terminal=pd.concat(panels['terminal']).reindex(index=calendar,columns=ret.columns).fillna(False).astype(bool)
    del panels
    policy=DelistingAccountingPolicy.from_ciz(pd.DataFrame(terminal_records),dl)
    pd.DataFrame([e.record() for e in policy.events.values()]).to_csv(out/'delisting_economic_events.csv',index=False)
    ret,retx,trad,terminal,flags=policy.prepare_panels(ret,retx,trad,terminal,flags,calendar)
    (out/'price_batch_audit.json').write_text(json.dumps({'disjoint_date_batches':price_batches,'queries':len(price_batches),'raw_saved':False,'all_strategies_reuse_same_in_memory_panels':True},indent=2))
    b=db.benchmark(cfg['warm_start'],cfg['end']);rf=db.riskfree(cfg['start'],cfg['end'])
    bench=b.assign(datadate=pd.to_datetime(b.datadate)).set_index('datadate').prccddiv.astype(float).sort_index().pct_change(fill_method=None).reindex(evaluation)
    risk=rf.assign(date=pd.to_datetime(rf.date)).set_index('date').rf.astype(float).reindex(evaluation)
    if bench.isna().any() or risk.isna().any():raise ValueError('Incomplete market/RF observations; no forward filling')
    bench.to_csv(out/'sp500_total_return.csv');risk.to_csv(out/'riskfree.csv')
    market_frame=pd.DataFrame({'net':bench,'gross':bench,'trade_cost':0.,'borrow_cost':0.,'turnover':0.,'gross_exposure':1.,'net_exposure':1.})
    market_metrics=metrics(market_frame,bench,risk)
    market_metrics['cagr']=(1+bench).prod()**(365.25/((evaluation[-1]-pd.Timestamp(cfg['start'])).days+1))-1
    pd.DataFrame([market_metrics]).to_csv(out/'benchmark_metrics.csv',index=False)

    from method.news_only_reporting import derived_data_audit
    derived_data_audit(daily,coverage,links,members,calendar,cfg,out)
    cov=coverage_matrices(coverage,links,calendar,ret.columns)
    group_features=None;name_history=pd.DataFrame();metadata_status={'status':'not_requested_offline_fixture'}
    if hasattr(db,'query'):
        try:
            from data.news.diagnostics import historical_evaluation_groups
            marks=formation_dates(calendar,'monthly');marks=marks[marks>=pd.Timestamp(cfg['start'])-pd.Timedelta(days=7)]
            group_features,name_history,metadata_status=historical_evaluation_groups(db,ret.columns,marks,cfg['start'],cfg['end'],members)
            group_features.to_parquet(out/'diagnostic_group_features.parquet',index=False)
        except Exception as exc:metadata_status={'status':'unavailable','error_type':type(exc).__name__,'error':str(exc).splitlines()[0]}
    (out/'diagnostic_metadata_status.json').write_text(json.dumps(metadata_status,indent=2))
    def company_label(permno,date):
        field=metadata_status.get('company_field')
        if field and len(name_history):
            z=name_history[(name_history.permno==permno)&(name_history.namedt<=date)&(name_history.nameenddt>=date)][field].dropna().unique()
            if len(z)==1:return str(z[0])
        return None

    all_metrics=[];events=[];annual=[];variants={};path_frames={};holdings=[];trades=[];reconciliations=[]
    cash_result_cache=None
    delay_variants={};first=calendar[calendar<pd.Timestamp(cfg['start'])][-1]
    for version in cfg['versions']:
        dest=out/('version_A_conservative' if version=='A' else 'version_B_retrospective');dest.mkdir(exist_ok=True)
        variants[version]=dest
        for ablation in cfg['ablations']+['delay1']:
            score,source_panels=build_scores(daily,cov,calendar,ret.columns,version,'directional' if ablation=='delay1' else ablation)
            if ablation=='delay1':score=score.shift(1);source_panels={k:p.shift(1) for k,p in source_panels.items()}
            # Point-in-time constituent restriction at each formation, not at extraction end.
            if ablation=='directional':
                score.loc[score.index>=first].stack().rename('score').to_frame().to_parquet(dest/'scores.parquet')
                for source,panel in source_panels.items():panel.loc[panel.index>=first].stack().rename('source_score').to_frame().to_parquet(dest/f'source_{source}_scores.parquet')
                forward_diagnostics(score,label_returns,members,dest,version,group_features)
                common=dest/'common_source_coverage';common.mkdir(exist_ok=True)
                common_score=score.where(cov['ravenpack']&cov['sec_insiders'])
                forward_diagnostics(common_score,label_returns,members,common,version,group_features)
                delay_variants[version]=(score.shift(1),source_panels)
            # A has no validated historical novelty. Do not pass attention-only events as directions.
            if ablation=='novelty' and version=='A':continue
            for freq in cfg['frequencies'] if ablation=='directional' else ['monthly']:
                forms=news_formation_dates(calendar,freq);forms=forms[forms>=first]
                for book in ('long_only','short_only','long_short'):
                    for borrow in ([0.] if book=='long_only' else cfg['borrow_rates']):
                        base=f'{version}_{ablation}_{freq}_{book}_borrow{borrow:g}'
                        logging.info('NEWS PATH %s',base)
                        strict_checkpoint=None;strict_trades=[];strict_holdings=[];strict_checks=[];targets={}
                        for scenario in cfg['delisting_scenarios']:
                            if scenario is not None and strict_checkpoint is None:continue
                            label=base+('_strict' if scenario is None else f'_delist{scenario:g}')
                            handler=NewsAuditHandler(scenario,max_stale_sessions=10,policy=policy)
                            path_trades=[{**r,'path':label} for r in strict_trades] if scenario is not None else []
                            path_holdings=[{**r,'path':label} for r in strict_holdings] if scenario is not None else []
                            checks=[{**r,'path':label} for r in strict_checks] if scenario is not None else []
                            lastdate=[strict_checkpoint['prev_date'] if scenario is not None else None]
                            cash=[strict_checks[-1]['cash'] if scenario is not None and strict_checks else 1.]
                            asset_cumulative={};asset_assumed={}
                            if scenario is not None:
                                for hrow in strict_holdings:
                                    if abs(hrow.get('weight',0))>1e-12:
                                        asset_cumulative[hrow['permno']]=1. if hrow.get('new_entry_at_close') else 1+hrow.get('cumulative_applied_asset_return',0.)
                                        asset_assumed[hrow['permno']]=False if hrow.get('new_entry_at_close') else bool(hrow.get('assumed_valuation',False))
                                    else:
                                        asset_cumulative.pop(hrow['permno'],None);asset_assumed.pop(hrow['permno'],None)

                            # Signal selector has no access to prices or future returns.
                            selector=lambda s,e,n:directional_weights(s,e,n,book)
                            def record_target(date,target,rows):
                                targets[date]=target.copy();return target
                            def observe(date,prior,position,pnl,nav,before):
                                prior=pd.Series(dtype=float) if prior is None else prior
                                old=prior*(1+retx.loc[date].reindex(prior.index).fillna(0.))
                                settled=terminal.loc[date].reindex(old.index,fill_value=False)
                                settlement=float(old[settled].sum())
                                price_pnl=float((old-prior).sum())
                                old=old[~settled]
                                idx=old.index.union(position.index);delta=position.reindex(idx,fill_value=0)-old.reindex(idx,fill_value=0)
                                fee=float(delta.abs().sum()*cfg['transaction_cost'])
                                gap=0 if lastdate[0] is None else (date-lastdate[0]).days
                                borrow_fee=float(-prior[prior<0].sum()*borrow*gap/365)
                                residual=nav-(before+pnl.sum()-fee-borrow_fee)
                                cash[0]+=float(pnl.sum())-price_pnl+settlement-float(delta.sum())-fee-borrow_fee
                                cash_residual=nav-(cash[0]+position.sum())
                                checks.append(dict(path=label,date=date,nav=nav,cash=cash[0],position_value=position.sum(),cash_identity_residual=cash_residual,pnl_reconciliation_residual=residual,pending=bool(handler.pending or handler.terminal_pending),net=nav/before-1,gross=(nav+fee+borrow_fee)/before-1,long=pnl.reindex(prior[prior>0].index).sum()/before,short=pnl.reindex(prior[prior<0].index).sum()/before,trade_cost=fee/before,borrow_cost=borrow_fee/before,turnover=delta.abs().sum()/before,gross_exposure=position.abs().sum()/nav,net_exposure=position.sum()/nav))
                                if abs(cash_residual)>1e-8*max(1.,abs(nav)) or abs(residual)>1e-8*max(1.,abs(nav)):
                                    raise PathIncomplete('Independent cash/P&L reconciliation failed',checks[:-1],[])
                                if cash[0]<-1e-10*max(1.,abs(nav)):
                                    raise PathIncomplete('Unfunded negative cash: no verified financing facility',checks[:-1],[])
                                previous_index=calendar.get_loc(date)-1;formation=calendar[previous_index] if previous_index>=0 else pd.NaT
                                assumed_today={int(e['permno']) for e in handler.events if pd.Timestamp(e.get('date'))==date and e.get('assumed')}
                                for permno,value in prior.items():
                                    applied=float(pnl.get(permno,0.)/value)
                                    asset_cumulative[permno]=asset_cumulative.get(permno,1.)*(1+applied)
                                    asset_assumed[permno]=asset_assumed.get(permno,False) or permno in assumed_today

                                for permno,trade in delta[delta.abs()>1e-10].items():
                                    path_trades.append(dict(path=label,date=date,formation=formation,permno=int(permno),company=company_label(permno,formation),side='buy' if trade>0 else 'sell',book=book,continuous_holding_asset_total_return=asset_cumulative.get(permno,1.)-1 if permno in prior.index and permno not in handler.pending and permno not in handler.terminal_pending and not asset_assumed.get(permno,False) else np.nan,assumed_asset_return=asset_cumulative.get(permno,1.)-1 if asset_assumed.get(permno,False) else np.nan,news_score=score.at[formation,permno] if formation in score.index else np.nan,target_weight=float(targets.get(formation,pd.Series(dtype=float)).get(permno,0.)),actual_position_weight=position.get(permno,0)/nav,traded_weight=trade/before,transaction_cost=abs(trade)*cfg['transaction_cost']/before,source_contributions=json.dumps({s:float(p.at[formation,permno]) for s,p in source_panels.items() if formation in p.index and pd.notna(p.at[formation,permno])})))
                                for permno in prior.index.union(position.index):
                                    value=position.get(permno,0.);path_holdings.append(dict(path=label,date=date,permno=int(permno),weight=value/nav,new_entry_at_close=bool(value and (not prior.get(permno,0.) or np.sign(value)!=np.sign(prior.get(permno,0.)))),prior_signed_position=float(prior.get(permno,0.)),applied_book_total_return=float(pnl.get(permno,0.)/prior.get(permno)) if prior.get(permno,0.) else np.nan,cumulative_applied_asset_return=asset_cumulative.get(permno,1.)-1,assumed_valuation=asset_assumed.get(permno,False),daily_pnl=float(pnl.get(permno,0)),held_at_open=bool(prior.get(permno,0.)),observed_security_return=ret.at[date,permno] if prior.get(permno,0.) else np.nan,pending_valuation=permno in handler.pending or permno in handler.terminal_pending))
                                for permno,value in position.items():
                                    if permno not in prior.index or np.sign(prior.get(permno,0.))!=np.sign(value):
                                        asset_cumulative[permno]=1.;asset_assumed[permno]=False
                                for permno in prior.index.difference(position.index):
                                    asset_cumulative.pop(permno,None);asset_assumed.pop(permno,None)
                                lastdate[0]=date
                            status='complete';error=''
                            try:
                                empty_direction=not (score.abs()>0).any().any()
                                if empty_direction and cash_result_cache is not None:
                                    frame=cash_result_cache[0].copy()
                                    checks=[{**r,'path':label} for r in cash_result_cache[1]]
                                    diag=pd.DataFrame([dict(formation=d,eligible=0,reason='no admitted direction; no trades; verified cash ledger reused') for d in forms])
                                else:
                                    frame,diag=run(ret,trad,members,{label:score},calendar,pd.Series(clock.closes[:len(calendar)],index=calendar),str(first.date()),cfg['end'],academic_leg_limits=((.5,.5) if book=='long_short' else ((1.,0.) if book=='long_only' else (0.,1.))),kind=label,count=10,frequency=freq,cost=cfg['transaction_cost'],borrow=borrow,price_returns=retx,delisted=terminal,missing_handler=handler,crsp_flags=flags,weight_selector=selector,formation_schedule=forms,allow_partial_orders=True,post_fee_targets=True,target_transform=record_target,observer=observe,checkpoint=strict_checkpoint if scenario is not None else None)
                                    if empty_direction:cash_result_cache=(frame.copy(),list(checks))
                            except PathIncomplete as exc:
                                frame,diag=exc.frame,exc.diagnostics;status='incomplete';error=str(exc)
                                if scenario is None and 'missing delisting return' in error:strict_checkpoint=exc.checkpoint
                            if scenario is None:
                                strict_trades=list(path_trades);strict_holdings=list(path_holdings);strict_checks=list(checks)
                            frame=frame.loc[frame.index>=pd.Timestamp(cfg['start'])] if len(frame) else frame
                            scenario_label='observed' if scenario is None else 'assumed_delisting'
                            pathstatus=('strict_' if scenario is None else 'scenario_')+status
                            if len(frame)>1:
                                m=metrics(frame,bench,risk);m['cagr']=(1+frame.net).prod()**(365.25/((frame.index[-1]-pd.Timestamp(cfg['start'])).days+1))-1
                                h=pd.DataFrame(path_holdings);m['average_holdings']=h[h.weight.abs()>1e-12].groupby('date').size().reindex(frame.index,fill_value=0).mean() if len(h) else 0.
                                m['average_long_exposure']=h[h.weight>0].groupby('date').weight.sum().reindex(frame.index,fill_value=0).mean() if len(h) else 0.
                                m['average_short_exposure']=-h[h.weight<0].groupby('date').weight.sum().reindex(frame.index,fill_value=0).mean() if len(h) else 0.
                                m['annualized_turnover']=m['turnover']*252/len(frame)
                                previous_nav=(1+frame.net).cumprod().shift(1,fill_value=1.)
                                m['transaction_cost_initial_nav_units']=(previous_nav*frame.trade_cost).sum()
                                m['borrow_cost_initial_nav_units']=(previous_nav*frame.borrow_cost).sum()
                                m['turnover_convention']='sum absolute executed notional / prior NAV; not divided by two'

                                m['pending_valuation_days']=int(frame.get('pending_valuation',pd.Series(False,index=frame.index)).sum())
                                m['risk_measurement_status']='contains_provisional_NAV_days' if m['pending_valuation_days'] else 'observed_close_valuations'
                                if status!='complete' or len(frame)!=len(evaluation):
                                    partial={f'partial_{k}':v for k,v in m.items() if k not in ('days','risk_measurement_status','turnover_convention')}
                                    m={k:(v if k in ('days','risk_measurement_status','turnover_convention') else np.nan) for k,v in m.items()};m.update(partial)
                                all_metrics.append(dict(path=label,version=version,frequency=freq,book=book,ablation=ablation,borrow=borrow,scenario=scenario_label,status=pathstatus,return_path_status=pathstatus,news_pit_grade='CONSERVATIVE_RESTRICTED' if version=='A' else 'RETROSPECTIVE_EXPLORATORY',historically_tradable_certified=False,error=error,first=str(frame.index.min().date()),last=str(frame.index.max().date()),sample_complete=len(frame)==len(evaluation),news_signal_status='no_admitted_direction' if not score.notna().any().any() else 'direction_available_partial_archive_coverage',directional_formation_dates=int(score.reindex(forms).notna().any(axis=1).sum()),financing_status='unverified_excluded',coverage_assumption=cfg['coverage_assumption'],**m))
                                frame.to_csv(dest/(label+'_daily.csv'))
                                for year,g in frame.groupby(frame.index.year):
                                    previous=(1+g.net).cumprod().shift(1,fill_value=1.)
                                    annual.append(dict(path=label,year=year,net_return=(1+g.net).prod()-1,long_contribution=(previous*g.long).sum(),short_contribution=(previous*g.short).sum(),trade_cost_contribution=(previous*g.trade_cost).sum(),borrow_cost_contribution=(previous*g.borrow_cost).sum(),days=len(g),status=pathstatus,partial_year=len(g)!=sum(evaluation.year==year)))
                                if ablation=='directional' and borrow in (0.,.01):path_frames[label]=frame
                            if len(frame)<=1:
                                all_metrics.append(dict(path=label,version=version,frequency=freq,book=book,ablation=ablation,borrow=borrow,scenario=scenario_label,status=pathstatus,return_path_status=pathstatus,news_pit_grade='CONSERVATIVE_RESTRICTED' if version=='A' else 'RETROSPECTIVE_EXPLORATORY',historically_tradable_certified=False,error=error,days=len(frame),sample_complete=False,cagr=np.nan,cumulative_return=np.nan,sharpe=np.nan,max_drawdown=np.nan))
                            target_rows=[]
                            last_valid=frame.index[-1] if len(frame) else first
                            for formation in forms[forms<=last_valid]:
                                target=targets.get(formation,pd.Series(dtype=float))
                                nlong=int((target>0).sum());nshort=int((target<0).sum())
                                filled=(nlong==10 if book=='long_only' else (nshort==10 if book=='short_only' else nlong==10 and nshort==10))
                                target_rows.append(dict(path=label,formation=formation,long_count=nlong,short_count=nshort,long_target=target[target>0].sum(),short_target=target[target<0].sum(),underfilled=not filled,execution_within_research=formation<calendar[-1]))
                            target_table=pd.DataFrame(target_rows)
                            target_table.to_csv(dest/(label+'_targets.csv'),index=False)
                            if len(target_table) and all_metrics and all_metrics[-1]['path']==label:
                                executed=target_table[target_table.execution_within_research]
                                all_metrics[-1]['underfilled_formation_fraction']=executed.underfilled.mean()
                            diag.assign(path=label).to_csv(dest/(label+'_execution.csv'),index=False)
                            events.extend([{**e,'path':label,'path_status':pathstatus} for e in handler.events])
                            for name,records in (('trades',path_trades),('holdings',path_holdings),('reconciliation_checks',checks)):
                                folder=dest/name;folder.mkdir(exist_ok=True)
                                pd.DataFrame(records).to_parquet(folder/(label+'.parquet'),index=False)
                            # Commit after each independent path; no loss of completed paths on later errors.
                            pd.DataFrame(all_metrics).to_csv(out/'portfolio_metrics.csv',index=False)
        # A one-trading-session information delay sensitivity uses the identical score, not a retuned model.
        # Delay-ready feature table is saved; trading sensitivity executed by the same loop on resumption.
        delay_variants[version][0].loc[lambda x:x.index>=first].stack().rename('score').to_frame().to_parquet(dest/'one_session_delay_scores.parquet')
    pd.DataFrame(annual).to_csv(out/'annual_returns.csv',index=False)
    pd.DataFrame(events).to_csv(out/'missing_events.csv',index=False)
    # Detailed ledgers are partitioned by path to bound peak memory; never raw inputs.
    pd.DataFrame([{'file':str(p.relative_to(out))} for p in out.glob('version_*/*/*.parquet')]).to_csv(out/'ledger_manifest.csv',index=False)
    for version,dest in variants.items():
        selected={k:v for k,v in path_frames.items() if k.startswith(version+'_directional_monthly') and ('borrow0.01_strict' in k or 'long_only_borrow0_strict' in k)}
        for kind in ('nav','drawdown'):
            fig,ax=plt.subplots(figsize=(11,5))
            for name,frame in selected.items():
                wealth=(1+frame.net).cumprod()*100;y=wealth if kind=='nav' else wealth/wealth.cummax().clip(lower=100)-1
                ax.plot(y,label=name.replace(version+'_directional_monthly_',''))
            if kind=='nav':ax.plot((1+bench).cumprod()*100,label='S&P 500 TR',color='black',ls='--')
            ax.legend(fontsize=7);ax.set_title(f'Version {version}: '+('CONSERVATIVE assumptions' if version=='A' else 'RETROSPECTIVE; NOT historical tradability')+'; partial paths stop at failure')
            ax.grid(alpha=.2);fig.tight_layout();fig.savefig(dest/(kind+'.png'));plt.close(fig)
    from method.news_only_reporting import create_report
    create_report(out,cfg,daily,coverage,all_metrics,annual)
    limitations={'surprise':'NOT TESTABLE: no verified prior consensus/units/version',
      'text_direction':'NOT TESTABLE: no certified semantic direction; headers/arrival do not imply positive or negative',
      'industry_size_groups':metadata_status,
      'feed_coverage':'archive query completion and effective-interval identity are explicit research assumptions; confirmed No-News remains UNKNOWN',
      'borrow':'0/1/3% assumed borrow, availability/recalls unknown; no claim of executable net alpha',
      'financing':'not verified or deducted; zero cash/proceeds interest; transaction and borrow costs separate',
      'delayed_valuation':'MP pending NAV is provisional; recovery not split into invented daily returns',
      'historical_splits':'all periods exploratory, including 2023-2025; prior project exploration prevents a clean OOS claim'}
    (out/'limitations.json').write_text(json.dumps(limitations,indent=2))
