"""Orchestrate existing data/news adapters and audited event labels, never trade."""
from pathlib import Path
import json,time,logging,hashlib,shutil
import numpy as np
import pandas as pd
import duckdb
from data.collect import DataAccess
from data.news.timestamps import MarketClock
from data.news.history import source_profile
from data.news.adapters import WRDSAdapter,error_evidence
from data.news.event_diagnostics import sql_for_block,canonicalize,CATEGORIES,NativeIdentityRegistry,read_label_prices
from method.news_event_returns import EventReturnContext


def preserve_assets(cfg,out):
    original=Path(cfg['original_run']);baseline=json.loads((Path(cfg['method_a_run'])/'baseline_manifest.json').read_text())
    protected={str(original/f):h for f,h in baseline['original_files'].items()};protected.update(baseline['frozen_price_files'])
    # Method A result is also read-only for this experiment.
    for p in Path(cfg['method_a_run']).rglob('*'):
        if p.is_file():protected[str(p)]=hashlib.sha256(p.read_bytes()).hexdigest()
    (out/'protected_assets.json').write_text(json.dumps(protected,indent=2));return protected


def execute(cfg,out,smoke=False):
    out=Path(out);out.mkdir(parents=True,exist_ok=True);begun=time.monotonic()
    for d in ('event_master.parquet','event_return_panel.parquet','blocks'):(out/d).mkdir(exist_ok=True)
    protected=preserve_assets(cfg,out) if not (out/'protected_assets.json').exists() else json.loads((out/'protected_assets.json').read_text())
    snapshot=out/'config_snapshot.json';desired={**cfg,'smoke':smoke}
    if snapshot.exists() and json.loads(snapshot.read_text())!=desired:raise ValueError('Existing run uses a different configuration; select a new output directory')
    snapshot.write_text(json.dumps(desired,indent=2))
    original=Path(cfg['original_run']);links=pd.read_parquet(original/'metadata_mapping_validation/audit_identifier_links.parquet')
    for c in ('valid_from','valid_to','mbrstartdt','mbrenddt'):links[c]=pd.to_datetime(links[c])
    # Membership intersection is required even when a vendor link predates index entry.
    links.valid_from=links[['valid_from','mbrstartdt']].max(axis=1);links.valid_to=links[['valid_to','mbrenddt']].min(axis=1);links=links[links.valid_from.le(links.valid_to)]
    assets=[]
    for f in ('directional_daily_features.parquet','observed_news_states.parquet','diagnostic_group_features.parquet'):
        import pyarrow.parquet as pq
        pf=pq.ParquetFile(original/f);assets.append(dict(path=str(original/f),rows=pf.metadata.num_rows,fields=pf.schema.names,reusable_for='aggregate/coverage validation only; native event identities absent'))
    (out/'asset_inventory.json').write_text(json.dumps({'assets':assets,'event_identity_cache_available':False,'necessary_new_reads':'native company event IDs/timestamps/taxonomy/ESS, not macro or raw text','method_a_verified_summary':json.loads((Path(cfg['method_a_run'])/'run_summary.json').read_text())},indent=2))
    census=pd.read_csv(original/'directional_field_census.csv');census[census.source.eq('ravenpack')].to_csv(out/'original_ess_census.csv',index=False)
    specification={'categories':CATEGORIES,'directions':['Positive','Negative','Neutral','Unknown'],'windows':cfg['windows'],'versions':['A metadata/field-admitted','B retrospective'],'split':cfg['split'],'inference':'two-way company/calendar-month clustered intercept, finite cluster correction; month-boundary overlap remains a limitation','minimum_events':cfg['minimum_group_events'],'minimum_companies':cfg['minimum_group_companies'],'minimum_date_blocks':cfg['minimum_group_date_blocks'],'multiple_tests':'Benjamini-Hochberg over all reported non-null p-values, all groups/versions/benchmarks/windows/splits','clustering':'native event identity only; economic cluster uncertainty retained','risk':'2022-25 already observed; not pristine holdout'}
    (out/'prespecified_tests.json').write_text(json.dumps(specification,indent=2))
    clock=MarketClock(cfg['price_warm_start'],'2026-01-10');cal=clock.sessions[clock.sessions<=cfg['end']]
    db=DataAccess('edxh');reports=[];adapters={};part=0
    state=NativeIdentityRegistry(out/'resume_state.sqlite')
    for published in (out/'event_master.parquet').glob('*.parquet'):
        if (out/'event_return_panel.parquet'/published.name).exists():
            state.publish(pd.read_parquet(published,columns=['event_id']).event_id.tolist())
        else:published.rename(published.with_suffix('.unpublished'))
    # This task's redundant native-ID cache contains no unique input/output evidence.
    # Remove it only after its published Parquet IDs have rebuilt the compact index.
    obsolete=out/'resume_state.duckdb'
    if obsolete.exists() and state.count()>0:
        obsolete.unlink()
        if Path(str(obsolete)+'.wal').exists():Path(str(obsolete)+'.wal').unlink()
    try:
        members=db.membership(cfg['price_warm_start'],cfg['end']);members.permno=members.permno.astype(int)
        ids=members.permno.unique().astype(int).tolist();parts=[]
        # CRSP is not persisted. Nonoverlapping annual chunks limit peak server payload.
        years=[2022,2023] if smoke else list(range(2009,2026))
        for year in years:
            lo=f'{year}-01-01';hi=f'{year}-12-31'
            x=read_label_prices(db,lo,hi,ids);parts.append(x);logging.info('CRSP year=%s rows=%d',year,len(x))
        prices=pd.concat(parts,ignore_index=True);del parts
        assert not prices.duplicated(['permno','dlycaldt']).any()
        dl=db.delistings(f'{min(years)}-01-01',cfg['end'],ids)
        b=db.benchmark(f'{min(years)-1}-12-20',cfg['end']);b.datadate=pd.to_datetime(b.datadate);market=b.set_index('datadate').prccddiv.astype(float).pct_change(fill_method=None)
        logging.info('Building shared Method A label context; CRSP remains in memory')
        if smoke:
            contextcal=cal[cal>='2022-01-01']
        else:contextcal=cal
        context=EventReturnContext(prices,dl,members,contextcal,market);del prices
        pd.DataFrame(context.audit).to_csv(out/'price_missing_events.csv',index=False)
        pd.DataFrame([e.record() for e in context.policy.events.values()]).to_csv(out/'delisting_economic_events.csv',index=False)
        # Price calendar and reaction calendar must have the same index origin.
        labelclock=clock
        if smoke:labelclock=MarketClock('2022-01-01','2026-01-10')
        months=pd.date_range('2023-01-01','2023-01-01',freq='MS') if smoke else pd.date_range(cfg['start'],cfg['end'],freq='YS')
        for number,start in enumerate(months,1):
            stop=start+(pd.offsets.MonthBegin() if smoke else pd.offsets.YearBegin())
            names=[f'{src}_{start:%Y_%m}' if smoke else f'{src}_{start:%Y}' for src in cfg['sources']]
            if all((out/'blocks'/f'{name}.json').exists() and json.loads((out/'blocks'/f'{name}.json').read_text()).get('status')=='complete' for name in names):
                reports.extend(json.loads((out/'blocks'/f'{name}.json').read_text()) for name in names);continue
            try:db.db.connection.rollback()
            except Exception:pass
            db.db.close();db.db.connect()
            db.db.connection.exec_driver_sql("set statement_timeout='180s'")
            for source in cfg['sources']:
                name=f'{source}_{start:%Y_%m}' if smoke else f'{source}_{start:%Y}';meta=out/'blocks'/f'{name}.json'
                if meta.exists() and json.loads(meta.read_text()).get('status')=='complete':reports.append(json.loads(meta.read_text()));continue
                if shutil.disk_usage(out).free<2*1024**3:raise RuntimeError('Less than 2 GiB free: refusing to exhaust disk; resume after adding space')
                then=time.monotonic();report=dict(source=source,month=str(start.date()),stop_exclusive=str(stop.date()),period='monthly_smoke' if smoke else 'annual',status='pending',raw_or_grouped_rows=0,mapped_rows=0,new_native_events=0,duplicate_native_observations=0,mapping_unresolved=0,ambiguous_mapping=0,archived_observations=0)
                try:
                    spec=source_profile(source,start.year);key=(spec.schema,spec.table)
                    if key not in adapters:adapters[key]=WRDSAdapter(db,spec);adapters[key].inspect_schema()
                    adapter=adapters[key];active=links[links.source.eq(source)&links.valid_from.lt(stop)&links.valid_to.ge(start)]
                    target=active.source_entity_id.dropna().unique().tolist()
                    if source.startswith('ciq'):target=[int(float(x)) for x in target]
                    if not target:report.update(status='complete',scope='no historical linked target IDs; not evidence of no news')
                    else:
                        boundaries=list(pd.date_range(start,stop,freq='3MS')) if source=='ravenpack' and not smoke else [start,stop]
                        if boundaries[-1]!=stop:boundaries.append(stop)
                        for segment_start,segment_stop in zip(boundaries[:-1],boundaries[1:]):
                            sql,params=sql_for_block(adapter,source,segment_start,segment_stop,target)
                            for k,raw in enumerate(db.db.raw_sql(sql,params=params,chunksize=cfg['chunksize'],return_iter=True)):
                                report['raw_or_grouped_rows']+=len(raw)
                                if raw.empty:continue
                                events,excluded=canonicalize(raw,source,active,labelclock)
                                report['mapped_rows']+=len(events);report['mapping_unresolved']+=int(excluded.mapping_classification.eq('mapping_unresolved').sum());report['ambiguous_mapping']+=int(excluded.mapping_classification.eq('ambiguous_mapping').sum())
                                report['archived_observations']+=int(raw.archived_observations.sum()) if source=='ravenpack' else len(raw)
                                if not len(events):continue
                                events=events.sort_values('first_available_at',kind='stable').drop_duplicates('event_id')
                                fresh=state.fresh(events.event_id.tolist())
                                report['duplicate_native_observations']+=len(events)-len(fresh);events=events.iloc[sorted(fresh)].copy().reset_index(drop=True)
                                if not len(events):continue
                                labels=context.windows(events,labelclock)
                                for c in ('permco','company_size','industry'):events[c]=labels[c].to_numpy()
                                # Keep only research-period observations; end-window censoring remains explicit.
                                d=pd.to_datetime(events.first_seen_date);keep=d.between(cfg['start'],cfg['end'])
                                events=events.loc[keep].reset_index(drop=True);labels=labels.loc[keep].reset_index(drop=True)
                                chunk_hash=hashlib.sha256(events.event_id.str.cat(sep='|').encode()).hexdigest()[:16]
                                stem=f'{name}_{k:04d}_{chunk_hash}.parquet';events.to_parquet(out/'event_master.parquet'/stem,index=False,compression='zstd');labels.to_parquet(out/'event_return_panel.parquet'/stem,index=False,compression='zstd')
                                state.publish(events.event_id.tolist())
                                report['new_native_events']+=len(events);logging.info('EVENT %s batch=%d candidates=%d',name,k,len(events))
                            db.query_stats.append(dict(query=sql[:120],seconds=time.monotonic()-then,source=source,scope='targeted structured native observations; no macro/text'))
                        report['status']='complete'
                except Exception as exc:
                    report.update(status='failed',**error_evidence(exc));logging.exception('Event block failed %s',name)
                    try:
                        try:db.db.connection.rollback()
                        except Exception:pass
                        db.db.close();db.db.connect();db.db.connection.exec_driver_sql("set statement_timeout='180s'")
                    except Exception:logging.exception('WRDS reconnect failed; remaining blocks will be reported incomplete')
                report['seconds']=time.monotonic()-then;meta.write_text(json.dumps(report,indent=2,default=str));reports.append(report)
                pd.DataFrame(reports).to_csv(out/'source_coverage.csv',index=False)
            logging.info('EVENT MONTH %d/%d FINISHED %s',number,len(months),start.date())
        pd.DataFrame(db.query_stats).to_csv(out/'query_timings.csv',index=False)
    finally:db.close();state.close()
    del context
    import gc;gc.collect()
    from method.news_event_statistics import analyze
    analyze(out,cfg)
    reports=pd.read_csv(out/'source_coverage.csv').to_dict(orient='records')
    changes=[p for p,h in protected.items() if not Path(p).exists() or hashlib.sha256(Path(p).read_bytes()).hexdigest()!=h]
    summary=dict(output=str(out),seconds=time.monotonic()-begun,smoke=smoke,blocks=len(reports),failed_blocks=[r for r in reports if r['status']!='complete'],protected_changes=changes,queries=len(db.query_stats),raw_text_saved=False,portfolio_backtests=0,method_a='existing verified policy; unresolved windows excluded, no haircut scenarios')
    (out/'run_summary.json').write_text(json.dumps(summary,indent=2,default=str));assert not changes,changes
