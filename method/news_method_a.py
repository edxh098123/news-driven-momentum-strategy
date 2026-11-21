"""Resume archived News paths using unchanged cached scores and Method A accounting.

No source extraction, model fitting, Price benchmark or archived output mutation.
"""
from pathlib import Path
import json,time,hashlib,logging
import numpy as np
import pandas as pd
from data.collect import DataAccess,build_crsp_flags
from data.news.timestamps import MarketClock
from method.news_directional import build_scores,coverage_matrices,directional_weights,news_formation_dates
from method.delisting_accounting import DelistingAccountingPolicy,AcademicMissingReturnHandler,run_academic
from method.engine import PathIncomplete
from method.report import metrics


def recalculate(original,out):
    original=Path(original);out=Path(out);started=time.monotonic()
    config=json.loads((original/'config_snapshot.json').read_text());oldmetrics=pd.read_csv(original/'portfolio_metrics.csv')
    affected=oldmetrics[oldmetrics.status.ne('strict_complete')&oldmetrics.path.isin(pd.read_csv(original/'incomplete_paths.csv').path)]
    # Exact previously diagnosed terminal block only; insolvency is never revived.
    affected=affected[affected.path.map(lambda p: pd.read_csv(original/'version_B_retrospective'/f'{p}_daily.csv').date.max()=='2023-04-28')]
    assert len(affected)==27,len(affected)
    clock=MarketClock(config['warm_start'],'2026-01-10');calendar=clock.sessions[clock.sessions<=pd.Timestamp(config['end'])]
    closes=pd.Series(clock.closes[:len(calendar)],index=calendar)
    links=pd.read_parquet(original/'metadata_mapping_validation/audit_identifier_links.parquet')
    for c in ('valid_from','valid_to'):links[c]=pd.to_datetime(links[c])
    # Snapshot includes the membership intervals used by the original source targeting.
    members=links[['permno','mbrstartdt','mbrenddt']].dropna().drop_duplicates()
    members.permno=members.permno.astype(int)
    for c in ('mbrstartdt','mbrenddt'):members[c]=pd.to_datetime(members[c])
    saved=pd.read_parquet(original/'version_B_retrospective/scores.parquet').score.unstack('permno')
    permnos=sorted(set(saved.columns)|set(members.permno))
    reports=pd.read_csv(original/('effective_source_month_coverage.csv' if (original/'effective_source_month_coverage.csv').exists() else 'source_month_coverage.csv'))
    logging.info('Reconstructing four fixed score variants from archived derived counts, no news queries')
    daily=pd.read_parquet(original/'directional_daily_features.parquet');daily.date=pd.to_datetime(daily.date)
    cov=coverage_matrices(reports,links,calendar,permnos)
    scores={}
    for variant in ('directional','novelty','attention'):
        scores[variant],_=build_scores(daily,cov,calendar,permnos,'B',variant)
    scores['delay1']=scores['directional'].shift(1)
    actual=scores['directional'].reindex(index=saved.index,columns=saved.columns)
    np.testing.assert_allclose(actual,saved,rtol=0,atol=1e-14,equal_nan=True)
    comparison={'main_score_max_absolute_difference':float((actual-saved).abs().max().max()),'saved_score_values':int(saved.notna().sum().sum()),'signal_module_sha256':hashlib.sha256(Path('method/news_directional.py').read_bytes()).hexdigest()}
    assert comparison['signal_module_sha256']==json.loads((original/'executed_signal_specification.json').read_text())['direction_module_sha256']
    (out/'signal_regression.json').write_text(json.dumps(comparison,indent=2))
    # Use exact archived values after reconstruction verification, including tie breaks.
    scores['directional'].loc[saved.index,saved.columns]=saved
    scores['delay1']=scores['directional'].shift(1)
    del daily,cov
    cut=pd.Timestamp('2023-04-28');resume=pd.Timestamp('2023-05-01')
    forms=news_formation_dates(calendar,'monthly');forms=forms[forms>=cut]
    db=DataAccess('edxh')
    try:
        logging.info('Reading only formation-date execution evidence, then selected-security continuation returns')
        quotes=db.query('select permno,dlycaldt,dlyprc,tradingstatusflg,dlydelflg from crsp.dsf_v2 where dlycaldt=any(%(dates)s) and permno=any(%(permnos)s)',dict(dates=[d.date() for d in forms],permnos=list(map(int,permnos))))
        quotes.dlycaldt=pd.to_datetime(quotes.dlycaldt)
        quotes['can_trade']=quotes.dlyprc.notna()&quotes.dlyprc.gt(0)&quotes.tradingstatusflg.eq('A')&quotes.dlydelflg.ne('Y')
        q=quotes.pivot(index='dlycaldt',columns='permno',values='can_trade').reindex(index=calendar,columns=permnos).fillna(False).astype(bool)
        selected=set();holdings={};checks={};targets={}
        for row in affected.itertuples():
            h=pd.read_parquet(original/'version_B_retrospective/holdings'/f'{row.path}.parquet');last=h[h.date.eq(cut)&h.weight.abs().gt(1e-12)].copy()
            a=pd.read_parquet(original/'version_B_retrospective/reconciliation_checks'/f'{row.path}.parquet');lastcheck=a.iloc[-1]
            assert not lastcheck.pending and not last.pending_valuation.any()
            holdings[row.path]=last;checks[row.path]=lastcheck
            selected.update(last.permno.astype(int))
            pathforms=news_formation_dates(calendar,row.frequency);pathforms=pathforms[pathforms>=cut]
            for d in pathforms:
                eligible=set(members.loc[members.mbrstartdt.le(d)&members.mbrenddt.ge(d),'permno'])
                signal=scores[row.ablation].loc[d].dropna();signal=signal[q.loc[d].reindex(signal.index,fill_value=False)]
                target,_=directional_weights(signal,eligible,10,row.book);targets[(row.path,d)]=target;selected.update(target.index.astype(int))
            if cut in pathforms:
                t=targets[(row.path,cut)];arch=pd.read_csv(original/'version_B_retrospective'/f'{row.path}_targets.csv');ar=arch[arch.formation.eq(str(cut.date()))].iloc[0]
                assert int((t>0).sum())==ar.long_count and int((t<0).sum())==ar.short_count
                assert np.isclose(t[t>0].sum(),ar.long_target) and np.isclose(t[t<0].sum(),ar.short_target)
        params=dict(start=str(cut.date()),end=config['end'],permnos=sorted(selected))
        fields='permno,dlycaldt,dlyprc,dlyret,dlyretx,dlydelflg,tradingstatusflg,dlyretmissflg,dlyretdurflg,dlyprcflg,dlyprevdt,dlyorddivamt,dlynonorddivamt,dlyfacprc,dlydistretflg'
        prices=db.query(f'select {fields} from crsp.dsf_v2 where dlycaldt between %(start)s and %(end)s and permno=any(%(permnos)s)',params)
        prices.dlycaldt=pd.to_datetime(prices.dlycaldt);assert not prices.duplicated(['permno','dlycaldt']).any()
        dl=db.delistings(str(cut.date()),config['end'],sorted(selected))
        query_stats=db.query_stats.copy()
    finally:db.close()
    def pivot(c):return prices.pivot(index='dlycaldt',columns='permno',values=c).reindex(index=calendar,columns=permnos)
    ret=pivot('dlyret').astype(float);rx=pivot('dlyretx').astype(float)
    actual_trade=pivot('dlyprc').gt(0)&pivot('tradingstatusflg').eq('A')&pivot('dlydelflg').ne('Y')
    # Complete formation cross sections are preserved even for securities not held later.
    actual_trade.loc[forms]=q.loc[forms]
    terminal=pivot('dlydelflg').eq('Y');flags=build_crsp_flags(prices,dl)
    policy=DelistingAccountingPolicy.from_ciz(prices[prices.dlydelflg.eq('Y')],dl)
    pd.DataFrame([e.record() for e in policy.events.values()]).to_csv(out/'delisting_economic_events.csv',index=False)
    ret,rx,trade,terminal,flags=policy.prepare_panels(ret,rx,actual_trade,terminal,flags,calendar)
    # Original all-member signal eligibility is untouched; no unqueried selected security permitted.
    benchmark=pd.read_csv(original/'sp500_total_return.csv',index_col=0,parse_dates=True).iloc[:,0]
    rf=pd.read_csv(original/'riskfree.csv',index_col=0,parse_dates=True).iloc[:,0]
    results=[];all_events=[];all_checks=[];all_contrib=[];status=[]
    for i,row in enumerate(affected.itertuples(),1):
        logging.info('Method A continuation %d/27 %s',i,row.path)
        p=row.path;sub=out/p;sub.mkdir(exist_ok=True)
        prefix=pd.read_csv(original/'version_B_retrospective'/f'{p}_daily.csv',parse_dates=['date'])
        assert prefix.date.max()==cut
        last=checks[p];position=holdings[p].set_index('permno').weight*last.nav
        assert np.isclose(position.sum()+last.cash,last.nav,atol=1e-10)
        pathforms=news_formation_dates(calendar,row.frequency);pathforms=pathforms[pathforms>=cut]
        cp=dict(date=resume,nav=float(last.nav),position=position,pending=(targets[(p,cut)],cut) if cut in pathforms else None,prev_date=cut,rows=prefix.to_dict('records'),diagnostics=[],handler_pending={},handler_events=[])
        handler=AcademicMissingReturnHandler(policy=policy);cash=[float(last.cash)];prev=[cut];audit=[];contributions=[]
        def observe(d,prior,pos,pnl,nav,before):
            old=prior*(1+rx.loc[d].reindex(prior.index).fillna(0.));settled=terminal.loc[d].reindex(old.index,fill_value=False)
            settlement=float(old[settled].sum());pricepnl=float((old-prior).sum());old=old[~settled]
            ix=old.index.union(pos.index);delta=pos.reindex(ix,fill_value=0)-old.reindex(ix,fill_value=0)
            fees=float(delta.abs().sum()*.001);borrow=float(-prior[prior.lt(0)].sum()*row.borrow*(d-prev[0]).days/365)
            cash[0]+=float(pnl.sum())-pricepnl+settlement-float(delta.sum())-fees-borrow
            residual=nav-cash[0]-pos.sum();pnlres=nav-before-pnl.sum()+fees+borrow
            audit.append(dict(path=p,date=d,nav=nav,cash=cash[0],position_value=pos.sum(),cash_identity_residual=residual,pnl_reconciliation_residual=pnlres,trade_cost=fees,borrow_cost=borrow,pending_valuation=bool(handler.pending or handler.terminal_pending)))
            if abs(residual)>1e-8 or abs(pnlres)>1e-8:raise ValueError('Independent Method A cash reconciliation failed')
            if cash[0]<-1e-10:raise ValueError('Unfunded cash; no invented financing facility')
            for security,value in prior.items():
                e=policy.events.get(int(security))
                if e and d>=e.source_storage_date:
                    contributions.append(dict(path=p,date=d,permno=int(security),event_id=e.event_id,prior_position=value,prior_weight=value/before,economic_pnl=float(pnl.get(security,0.)),confirmed=d>=e.economic_recognition_date,executable_price=False,book=row.book,borrow=row.borrow))
            prev[0]=d
        reason='';complete=True
        try:
            frame,diag=run_academic(ret,trade,members,{p:scores[row.ablation]},calendar,closes,config['start'],config['end'],kind=p,count=10,frequency=row.frequency,cost=.001,borrow=row.borrow,price_returns=rx,delisted=terminal,missing_handler=handler,crsp_flags=flags,weight_selector=lambda s,e,n:directional_weights(s,e,n,row.book),formation_schedule=pathforms,allow_partial_orders=True,post_fee_targets=True,checkpoint=cp,observer=observe,academic_leg_limits=(.5,.5) if row.book=='long_short' else (0.,1.))
        except PathIncomplete as exc:complete=False;reason=str(exc);frame=exc.frame;diag=exc.diagnostics
        # Archived prefix is an exact invariant; continuation cannot revise past trades.
        common=prefix.set_index('date').select_dtypes('number').columns.intersection(frame.columns)
        np.testing.assert_allclose(frame.loc[prefix.date,common].astype(float),prefix.set_index('date')[common],rtol=0,atol=0,equal_nan=True)
        frame.to_csv(sub/'daily.csv');diag.to_csv(sub/'execution.csv',index=False)
        pd.DataFrame(audit).to_csv(sub/'reconciliation_checks.csv',index=False);pd.DataFrame(handler.events).to_csv(sub/'missing_events.csv',index=False)
        all_events.extend([dict(path=p,**e) for e in handler.events]);all_checks.extend(audit);all_contrib.extend(contributions)
        m=metrics(frame,benchmark.reindex(frame.index),rf.reindex(frame.index));m.update(path=p,book=row.book,frequency=row.frequency,ablation=row.ablation,borrow=row.borrow,status='strict_complete' if complete else 'strict_incomplete',reason=reason,start=str(frame.index.min().date()),end=str(frame.index.max().date()),method='Academic Return Ledger; execution feasibility unverified',pit_status='RETROSPECTIVE_EXPLORATORY')
        if not complete:m={('partial_'+k if isinstance(v,(float,int,np.floating)) else k):v for k,v in m.items()}
        results.append(m);status.append(dict(path=p,old_status=row.status,new_status=m['status'],end=m['end'],reason=reason,original_result=str(original/'version_B_retrospective'/f'{p}_daily.csv')))
        pd.DataFrame(results).to_csv(out/'recalculated_metrics.csv',index=False);pd.DataFrame(status).to_csv(out/'status_comparison.csv',index=False)
    pd.DataFrame(all_events).to_csv(out/'missing_events.csv',index=False);pd.DataFrame(all_checks).to_csv(out/'reconciliation_checks.csv',index=False);pd.DataFrame(all_contrib).to_csv(out/'delisting_position_contributions.csv',index=False)
    unchanged=oldmetrics[~oldmetrics.path.isin(affected.path)].copy();unchanged['reuse']='immutable original result reference; not rerun';unchanged.to_csv(out/'unchanged_path_references.csv',index=False)
    import matplotlib;matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,ax=plt.subplots(figsize=(11,6))
    for r in results:
        if r['ablation']=='directional' and r['borrow']==.01:
            z=pd.read_csv(out/r['path']/'daily.csv',index_col=0,parse_dates=True);ax.plot(z.index,100*(1+z.net).cumprod(),label=r['path'])
    ax.set_title('Method A economic NAV — retrospective News research');ax.legend(fontsize=7);fig.tight_layout();fig.savefig(out/'recalculated_nav.png');plt.close(fig)
    summary=dict(original=str(original),output=str(out),affected_paths=len(affected),restored_to_2025=sum(r['status']=='strict_complete' for r in results),remaining_incomplete=[r for r in status if r['new_status']!='strict_complete'],unchanged_original_paths=len(unchanged),preserved_equity_depletion_paths=unchanged[unchanged.status.ne('strict_complete')].path.tolist(),query_count=len(query_stats),queries=query_stats,queried_security_count=len(selected),price_rows=len(prices),news_queries=0,seconds=time.monotonic()-started,signal_regression=comparison,unique_terminal_market_events=len({x['event_id'] for x in all_contrib}),accounting_policy=policy.name,limitations=['source_record_available_at unknown','academic economic settlement is not verified OTC execution','News version B remains retrospective exploratory','stock-only consideration requires verified inventory-transfer terms; unsupported terms remain unresolved'])
    (out/'run_summary.json').write_text(json.dumps(summary,indent=2,default=str));return summary


def summarize_recalculation(out):
    """Offline summaries, preserving original rows as attributed immutable references."""
    out=Path(out);summary=json.loads((out/'run_summary.json').read_text());original=Path(summary['original'])
    new=pd.read_csv(out/'recalculated_metrics.csv');old=pd.read_csv(original/'portfolio_metrics.csv')
    new['calendar_cagr_2010_2025']=(1+new.cumulative_return)**(1/16)-1
    new.to_csv(out/'recalculated_metrics.csv',index=False)
    refs=old[~old.path.isin(new.path)].copy();refs['result_provenance']='original immutable saved result';new['result_provenance']='archived prefix plus Method A continuation'
    combined=pd.concat([refs,new],ignore_index=True);combined.to_csv(out/'portfolio_metrics.csv',index=False)
    events=pd.read_csv(out/'delisting_position_contributions.csv');confirmed=events[events.confirmed]
    confirmed=confirmed.assign(portfolio_return_contribution=confirmed.economic_pnl/confirmed.prior_position*confirmed.prior_weight)
    confirmed.to_csv(out/'confirmed_delisting_contributions.csv',index=False)
    prior_events=pd.read_csv(original/'missing_events.csv',low_memory=False)
    prior_events[prior_events.permno.isin([76744,76841])].to_csv(out/'unchanged_ordinary_missing_case_evidence.csv',index=False)
    checks=pd.read_csv(out/'reconciliation_checks.csv');comparison=[]
    for r in new.itertuples():
        prefix=pd.read_csv(original/'version_B_retrospective'/f'{r.path}_daily.csv',parse_dates=['date']).set_index('date');current=pd.read_csv(out/r.path/'daily.csv',parse_dates=['date']).set_index('date')
        comparison.append(dict(path=r.path,original_end=str(prefix.index.max().date()),new_end=r.end,common_period_net_difference=float((current.loc[prefix.index].net-prefix.net).abs().max()),original_partial_cumulative_return=float((1+prefix.net).prod()-1),new_full_period_cumulative_return=r.cumulative_return,comparison_warning='Different end dates: do not interpret full-minus-partial as accounting alpha'))
    pd.DataFrame(comparison).to_csv(out/'before_after_comparison.csv',index=False)
    summary.update(total_paths=len(combined),economic_strict_complete_paths=int(combined.status.eq('strict_complete').sum()),economic_strict_incomplete_paths=int(combined.status.ne('strict_complete').sum()),bounded_evidence_queries=int(json.loads((out/'verified_cases.json').read_text())['queries']),max_cash_residual=float(checks.cash_identity_residual.abs().max()),max_pnl_residual=float(checks.pnl_reconciliation_residual.abs().max()),valuation_pending_sessions=int(checks.pending_valuation.sum()))
    summary['total_wrds_queries_including_case_verification']=summary['query_count']+summary['bounded_evidence_queries']
    (out/'run_summary.json').write_text(json.dumps(summary,indent=2,default=str))
    proof=json.loads((out/'protection_validation.json').read_text());manifest={}
    for name in ('method/delisting_accounting.py','method/news_only_evaluation.py','method/news_method_a.py','experiments/recalculate_news_method_a.py','tests/test_delisting_accounting.py'):
        manifest[name]=hashlib.sha256(Path(name).read_bytes()).hexdigest()
    (out/'current_implementation_manifest.json').write_text(json.dumps(manifest,indent=2))
    lines=['# Method A News accounting repair — actual results','',f"Recovered **{summary['restored_to_2025']}/27** FRC-interrupted paths to 2025-12-31; 3 original equity-depletion paths remain incomplete. Original and frozen files unchanged: {proof['passed']}.",'','Economic completeness is distinct from News PIT certification and execution feasibility. Version B remains retrospective/exploratory.','',f"Runtime {summary['seconds']:.1f}s; continuation WRDS queries {summary['query_count']}; bounded case evidence queries {summary['bounded_evidence_queries']}; news extraction queries 0.",'','| Directional version | Borrow | Period | 2010–2025 net return | Calendar CAGR | MDD |','|---|---:|---|---:|---:|---:|']
    for r in new[new.ablation.eq('directional')].itertuples():lines.append(f'| {r.frequency} {r.book} | {r.borrow:.0%} | full 16 years | {r.cumulative_return:.2%} | {r.calendar_cagr_2010_2025:.2%} | {r.max_drawdown:.2%} |')
    lines.extend(['','FRC is one market event, posted separately in each affected portfolio. Its observed stock return is −90.4843%, confirmed once on May 3; the May 1–2 values are unconfirmed pending marks. No −30/−55/−100% assumption replaces this real outcome. VRTX/76841 ordinary MP/P1 evidence is retained separately from the original run.','',f"Maximum cash residual {summary['max_cash_residual']:.3g}; maximum P&L residual {summary['max_pnl_residual']:.3g}.",'','Known limitation: verified stock-exchange inventory is supported by the standalone journal; the continuing portfolio adapter requires explicit inventory-transfer support before such a new real event can continue. Unverified cash/stock terms, source availability, OTC execution and borrow realizability remain unresolved.','', 'See confirmed_delisting_contributions.csv, before_after_comparison.csv, protection_validation.json and run_summary.json for evidence.'])
    (out/'research_report.md').write_text('\n'.join(lines)+'\n')
