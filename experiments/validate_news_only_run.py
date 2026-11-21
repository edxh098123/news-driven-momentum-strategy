"""Read-back validation and research-scope statistics; no WRDS query or strategy rerun."""
import argparse,json,hashlib,sys
from pathlib import Path
import numpy as np
import pandas as pd
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))


def validate_run(out):
    out=Path(out);dest=out/'validation';dest.mkdir(exist_ok=True)
    cfg=json.loads((out/'config_snapshot.json').read_text());cutoff=pd.Timestamp(cfg['start'])-pd.Timedelta(days=7)
    # Final reporting fixes only presentation/scope; never recalculate a trading path.
    from method.news_only_reporting import create_report
    original_metrics_hash=hashlib.sha256((out/'portfolio_metrics.csv').read_bytes()).hexdigest()
    daily=pd.read_parquet(out/'directional_daily_features.parquet')
    coverage_path=out/'effective_source_month_coverage.csv'
    coverage=pd.read_csv(coverage_path if coverage_path.exists() else out/'source_month_coverage.csv')
    create_report(out,cfg,daily,coverage,pd.read_csv(out/'portfolio_metrics.csv').to_dict('records'),pd.read_csv(out/'annual_returns.csv').to_dict('records'))
    assert hashlib.sha256((out/'portfolio_metrics.csv').read_bytes()).hexdigest()==original_metrics_hash

    # Only the final pre-start formation can initiate the strategy; older warm-up forecasts
    # must not enter study statistics. Actual calendar boundary comes from first ledger row.
    first=pd.Timestamp(cfg['start'])
    for p in out.glob('version_*/*_execution.csv'):
        try:
            f=pd.read_csv(p)
            if 'formation' in f and len(f):
                dates=pd.to_datetime(f.formation,errors='coerce');before=dates[dates<first]
                if len(before):cutoff=before.max();break
        except pd.errors.EmptyDataError:pass
    all_ci=[]
    for version in ('A','B'):
        parent=out/('version_A_conservative' if version=='A' else 'version_B_retrospective')
        for scope in ('','common_source_coverage'):
            source=parent/scope;target=dest/f'version_{version}'/(scope or 'all_qualified');target.mkdir(parents=True,exist_ok=True)
            for name in ('rank_ic.csv','forward_group_returns.csv','forward_label_coverage.csv','industry_size_forward_groups.csv'):
                p=source/name
                if not p.exists():continue
                try:table=pd.read_csv(p)
                except pd.errors.EmptyDataError:continue
                if 'date' in table:table=table[pd.to_datetime(table.date,errors='coerce')>=cutoff]
                table.to_csv(target/name,index=False)
            p=target/'rank_ic.csv'
            if not p.exists():continue
            table=pd.read_csv(p);rng=np.random.default_rng(417)
            for h in (5,21,63):
                values=table.loc[table.horizon.eq(h),'rank_ic'].dropna().to_numpy()
                if len(values)<12:continue
                means=[];length=6
                for _ in range(1000):
                    starts=rng.integers(0,len(values),size=int(np.ceil(len(values)/length)))
                    sample=np.concatenate([values[(np.arange(length)+s)%len(values)] for s in starts])[:len(values)]
                    means.append(sample.mean())
                all_ci.append(dict(version=version,scope=scope or 'all_qualified',horizon=h,months=len(values),mean_ic=values.mean(),ci_low=np.quantile(means,.025),ci_high=np.quantile(means,.975),block_months=6,replications=1000,first_formation=str(cutoff.date())))
    pd.DataFrame(all_ci).to_csv(dest/'study_rank_ic_block_bootstrap.csv',index=False)
    from method.report import metrics
    bench=pd.read_csv(out/'sp500_total_return.csv',index_col=0,parse_dates=True).iloc[:,0]
    risk=pd.read_csv(out/'riskfree.csv',index_col=0,parse_dates=True).iloc[:,0]
    all_metrics=pd.read_csv(out/'portfolio_metrics.csv');subperiod_rows=[]
    primary=all_metrics[all_metrics.ablation.eq('directional')&all_metrics.scenario.eq('observed')&((all_metrics.book.eq('long_only')&all_metrics.borrow.eq(0))|(~all_metrics.book.eq('long_only')&all_metrics.borrow.eq(.01)))]
    for record in primary.to_dict('records'):
        parent=out/('version_A_conservative' if record['version']=='A' else 'version_B_retrospective')
        f=pd.read_csv(parent/(record['path']+'_daily.csv'),index_col=0,parse_dates=True)
        for name,left,right in [('early','2010-01-01','2018-12-31'),('middle','2019-01-01','2022-12-31'),('late','2023-01-01','2025-12-31')]:
            z=f.loc[left:right]
            required=bench.loc[left:right].index
            if len(z)<2:continue
            result=metrics(z,bench,risk);complete=z.index.equals(required)
            if not complete:result={'partial_'+k:v for k,v in result.items()}
            subperiod_rows.append(dict(path=record['path'],period=name,first=str(z.index[0].date()),last=str(z.index[-1].date()),period_complete=complete,period_cagr=(1+z.net).prod()**(365.25/((pd.Timestamp(right)-pd.Timestamp(left)).days+1))-1 if complete else np.nan,**result))
    pd.DataFrame(subperiod_rows).to_csv(dest/'continuous_path_subperiod_metrics.csv',index=False)
    # Make actual equal-weight source contributions explicit without overwriting original ledgers.
    contribution_checks=[]
    for p in out.glob('version_*/trades/*.parquet'):
        t=pd.read_parquet(p)
        if t.empty:continue
        n=1 if p.parent.parent.name.startswith('version_A') else 2
        components=t.source_contributions.map(json.loads)
        weighted=components.map(lambda x:{k:v/n for k,v in x.items()})
        t['standardized_source_scores']=t.source_contributions
        t['weighted_source_contributions']=weighted.map(json.dumps)
        sums=weighted.map(lambda x:sum(x.values()))
        valid=t.news_score.notna()
        error=(sums[valid]-t.loc[valid,'news_score']).abs()
        contribution_checks.append(dict(path=t.path.iloc[0],trades=len(t),finite_signal_trades=int(valid.sum()),max_component_residual=float(error.max()) if len(error) else 0.))
        target=dest/'trades'/p.parent.parent.name;target.mkdir(parents=True,exist_ok=True)
        t.to_parquet(target/p.name,index=False)
    pd.DataFrame(contribution_checks).to_csv(dest/'source_contribution_reconciliation.csv',index=False)
    assert all(r['max_component_residual']<1e-10 for r in contribution_checks)
    # Loss scenarios are not invented when no unknown terminal-value event triggered them.
    sensitivity=[]
    strict=all_metrics[all_metrics.scenario.eq('observed')]
    for r in strict.to_dict('records'):
        for loss in (-.3,-.55,-1.):
            prefix=r['path'].removesuffix('_strict')+f'_delist{loss:g}'
            matches=all_metrics[all_metrics.path.eq(prefix)]
            sensitivity.append(dict(strict_path=r['path'],assumed_terminal_loss=loss,application='scenario_executed' if len(matches) else 'not_triggered',scenario_path=prefix if len(matches) else None,reason='Actual later terminal value found, but strict settlement timing unresolved; no arbitrary haircut substituted' if 'multi-period return without tracked' in str(r.get('error')) else ('No unresolved missing terminal value before path end; insolvency is not repaired by delisting assumptions' if not len(matches) else 'Explicit missing-terminal-value assumption')))
    pd.DataFrame(sensitivity).to_csv(out/'delisting_sensitivity_status.csv',index=False)
    # Identity audit for all six firm sources; macro does not need PERMNO.
    c=coverage.copy();c['year']=pd.to_datetime(c.start).dt.year
    c=c[c.year.between(2010,2025)&c.source.isin(['ravenpack','sec_insiders'])]
    native=c.groupby(['source','year'])[['raw_rows','mapped_rows','unresolved']].sum().reset_index().rename(columns={'raw_rows':'selected_archive_rows','mapped_rows':'successful_unique_mapping','unresolved':'mapping_unresolved'})
    native['ambiguous_mapping']=native.selected_archive_rows-native.successful_unique_mapping-native.mapping_unresolved
    native['unique_mapping_rate']=native.successful_unique_mapping/native.selected_archive_rows
    extra_path=out/'metadata_mapping_validation/source_year_mapping_rates.csv'
    if extra_path.exists():
        extra=pd.read_csv(extra_path)
        native=pd.concat([native,extra],ignore_index=True)
    native['known_at_certified']=False
    native.to_csv(dest/'all_firm_source_mapping_rates.csv',index=False)
    studied=daily[(pd.to_datetime(daily.date)>=pd.Timestamp(cfg['start']))&(pd.to_datetime(daily.date)<=pd.Timestamp(cfg['end']))]
    studied.groupby(['version','source'])[['positive','negative','neutral','total']].sum().reset_index().to_csv(dest/'study_direction_counts.csv',index=False)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    rates=pd.read_csv(out/'universe_link_coverage_by_year.csv')
    rates=rates[rates.source.ne('ravenpack_macro')]
    fig,ax=plt.subplots(figsize=(11,5))
    for source,g in rates.groupby('source'):ax.plot(g.year,100*g.interval_coverage,label=source)
    ax.set_ylabel('Target PERMNOs with a valid interval (%)');ax.set_ylim(0,105)
    ax.set_title('Historical link coverage: any valid interval in year; not full-year or known-at certification')
    ax.legend(fontsize=8);ax.grid(alpha=.2);fig.tight_layout();fig.savefig(out/'historical_link_coverage_rate.png');plt.close(fig)
    # Label every curve with its actual completion status; never extend a partial NAV.
    for version in ('A','B'):
        parent=out/('version_A_conservative' if version=='A' else 'version_B_retrospective')
        selected=primary[primary.version.eq(version)&primary.frequency.eq('monthly')]
        for kind in ('nav','drawdown'):
            fig,ax=plt.subplots(figsize=(11,5))
            for r in selected.to_dict('records'):
                frame=pd.read_csv(parent/(r['path']+'_daily.csv'),index_col=0,parse_dates=True)
                wealth=(1+frame.net).cumprod()*100
                values=wealth if kind=='nav' else wealth/wealth.cummax().clip(lower=100)-1
                label=r['book']+(' (cash; no admitted direction)' if version=='A' else (' (complete accounting)' if r['status']=='strict_complete' else f' (incomplete through {r["last"]})'))
                ax.plot(values,label=label)
                if r['status']!='strict_complete':ax.scatter(values.index[-1],values.iloc[-1],s=20)
            market=(1+bench).cumprod()*100
            ax.plot(market if kind=='nav' else market/market.cummax().clip(lower=100)-1,label='S&P 500 TR',color='black',ls='--',alpha=.7)
            ax.set_title(f'Monthly Version {version}: '+('restricted evidence; no directional portfolio' if version=='A' else 'RETROSPECTIVE, not certified historically tradable'))
            ax.legend(fontsize=7);ax.grid(alpha=.2);fig.tight_layout();fig.savefig(parent/(kind+'.png'));plt.close(fig)
    before=json.loads((out/'frozen_before.json').read_text())
    changed=[p for p,h in before.items() if not (ROOT/p).exists() or hashlib.sha256((ROOT/p).read_bytes()).hexdigest()!=h]
    files={};errors=[];ledger_errors=[]
    for p in out.rglob('*.csv'):
        try:files[str(p.relative_to(out))]=len(pd.read_csv(p))
        except pd.errors.EmptyDataError:files[str(p.relative_to(out))]=0
        except Exception as exc:errors.append({'file':str(p),'error':str(exc)})
    for p in out.glob('version_*/reconciliation_checks/*.parquet'):
        x=pd.read_parquet(p)
        if len(x):
            nav=x.nav.abs().clip(lower=1.)
            if ((x.cash_identity_residual.abs()/nav)>1e-8).any() or ((x.pnl_reconciliation_residual.abs()/nav)>1e-8).any():ledger_errors.append(str(p))
    m=pd.read_csv(out/'portfolio_metrics.csv')
    bad_full=m[~m.status.eq('strict_complete')&~m.status.eq('scenario_complete')&m.cagr.notna()]
    coverage=pd.read_csv(out/'source_month_coverage.csv')
    result={'csv_readable':len(files),'csv_errors':errors,'ledger_errors':ledger_errors,'invalid_full_period_metrics':bad_full.path.tolist(),
       'frozen_files_checked':len(before),'frozen_changed':changed,'actual_paths':len(m),'path_statuses':m.status.value_counts().to_dict(),
       'source_blocks':len(coverage),'source_block_statuses':coverage.status.value_counts().to_dict(),
       'study_formation_cutoff':str(cutoff.date()),'original_diagnostics_preserved':True,'scope_correction':'Exclude older warm-up forecasts only; no signal, position, cost, return path or strategy result modified',
       'validation_code_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'plots':len(list(out.rglob('*.png')))}
    (dest/'validation_summary.json').write_text(json.dumps(result,indent=2))
    assert not changed and not errors and not ledger_errors and bad_full.empty,result
    print(json.dumps(result,indent=2))
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('run',type=Path);validate_run(p.parse_args().run)
