"""Retry failed small metadata blocks, reusing saved price labels before focused reads."""
from pathlib import Path
import json,hashlib,secrets,logging
import numpy as np
import pandas as pd
import duckdb
from data.collect import DataAccess
from .history import source_profile
from .adapters import WRDSAdapter
from .event_diagnostics import canonicalize,sql_for_block
from .timestamps import MarketClock
from .event_date_repair import EVENT_COLUMNS


def _refresh_annual_coverage(out):
    rows=[]
    for f in (Path(out)/'blocks').glob('*.json'):
        r=json.loads(f.read_text())
        if 'month' in r and 'status' in r and r.get('period')=='annual':rows.append(r)
    pd.DataFrame(rows).sort_values(['month','source']).to_csv(Path(out)/'source_coverage.csv',index=False)


def certify_interrupted_extraction(out,log_file):
    """Certify completed quarterly streams from their preserved execution trace.

    No source records are queried here. Counters lost at process interruption
    remain unknown until aggregate-only recount; they are never filled with 0.
    """
    import re
    import pyarrow.parquet as pq
    from .event_diagnostics import NativeIdentityRegistry
    out=Path(out);log_file=Path(log_file);trace=log_file.read_text();state=None
    try:
      for manifest in sorted((out/'blocks').glob('ravenpack_20??.json')):
        report=json.loads(manifest.read_text())
        if report.get('status')=='complete' or report.get('certified_prefix_after_abort'):continue
        year=pd.Timestamp(report['month']).year;files=[p for p in (out/'event_master.parquet').glob(f'ravenpack_{year}_*.parquet') if '_recovery_' not in p.name]
        n=sum(pq.ParquetFile(p).metadata.num_rows for p in files)
        if n==int(report.get('new_native_events') or 0):continue
        records=re.findall(r'EVENT ravenpack_'+str(year)+r' batch=(\d+) candidates=(\d+)',trace)
        segment=0;logged={q:0 for q in range(1,5)};last_batch={q:-1 for q in range(1,5)}
        for batch,rows in records:
            if int(batch)==0:segment+=1
            if segment not in logged:raise RuntimeError('Multiple/ambiguous extraction attempts in supplied trace')
            logged[segment]+=int(rows)
            last_batch[segment]=int(batch)
        if not segment:raise RuntimeError('No usable quarterly trace for interrupted source')
        actual={q:0 for q in range(1,5)};parts=[];unlogged=[]
        for p in files:
            master=pd.read_parquet(p,columns=['event_id','first_seen_at']);paired=out/'event_return_panel.parquet'/p.name;ids=pd.read_parquet(paired,columns=['event_id']).event_id
            if not np.array_equal(master.event_id.to_numpy(),ids.to_numpy()):raise RuntimeError('Interrupted paired cache is inconsistent: '+p.name)
            quarters=pd.to_datetime(master.first_seen_at,utc=True).dt.quarter.value_counts()
            for q,count in quarters.items():actual[int(q)]+=int(count)
            if len(quarters)!=1:raise RuntimeError('Quarterly cache contains mixed UTC quarters')
            q=int(quarters.index[0]);batch=re.search(r'_20\d{2}_(\d{4})_',p.name)
            if batch is None:raise RuntimeError('Unrecognized original streaming part name')
            if q==segment and int(batch.group(1))>last_batch[q]:unlogged.extend(master.event_id.tolist())
            parts.append(dict(part=p.name,rows=len(master),paired_ids_equal=True,event_ids_sha256=hashlib.sha256('|'.join(master.event_id).encode()).hexdigest()))
        if any(actual[q]!=logged[q] for q in range(1,segment)) or actual[segment]<logged[segment] or any(actual[q] for q in range(segment+1,5)):
            raise RuntimeError('Published quarterly counts disagree with execution trace; cannot certify prefix')
        if unlogged:
            state=NativeIdentityRegistry(out/'resume_state.sqlite');state.publish(unlogged);state.close();state=None
        evidence=out/f'interrupted_prefix_{year}.json';evidence.write_text(json.dumps(dict(year=year,completed_quarters=segment-1,trace=str(log_file),trace_sha256=hashlib.sha256(log_file.read_bytes()).hexdigest(),logged_native_rows=logged,published_native_rows=actual,paired_parts=parts,raw_mapping_counters='not persisted at interruption; unknown'),indent=2))
        (out/f'interrupted_manifest_{year}.json').write_text(json.dumps(report,indent=2))
        report.update(status='failed',new_native_events=n,raw_or_grouped_rows=None,mapped_rows=None,archived_observations=None,mapping_unresolved=None,ambiguous_mapping=None,duplicate_native_observations=None,counter_scope='lost raw/mapping counters remain unknown; completed native prefix verified from trace and paired cache')
        report['certified_prefix_after_abort']=dict(quarters=segment-1,evidence_file=evidence.name,evidence_sha256=hashlib.sha256(evidence.read_bytes()).hexdigest());manifest.write_text(json.dumps(report,indent=2))
        logging.info('Certified interrupted RavenPack %d: completed quarters=%d, cached native=%d',year,segment-1,n)
      _refresh_annual_coverage(out)
    finally:
        if state is not None:state.close()


def repair_ravenpack_blocks(out,cfg,failed):
    """Resume failed quarters only after proving the saved prefix is complete.

    Existing event-return labels are reused. A single focused context supplies
    genuinely absent price-label keys; no complete-history price/news reread.
    """
    from .event_diagnostics import NativeIdentityRegistry
    from method.news_event_returns import align_events,focused_context
    out=Path(out);links=pd.read_parquet(Path(cfg['original_run'])/'metadata_mapping_validation/audit_identifier_links.parquet')
    for c in ('valid_from','valid_to','mbrstartdt','mbrenddt'):links[c]=pd.to_datetime(links[c])
    links.valid_from=links[['valid_from','mbrstartdt']].max(axis=1);links.valid_to=links[['valid_to','mbrenddt']].min(axis=1)
    clock=MarketClock(cfg['price_warm_start'],'2026-01-10');db=DataAccess('edxh');state=NativeIdentityRegistry(out/'resume_state.sqlite');audit=[]
    try:
      if not state.count():
        for p in (out/'event_master.parquet').glob('*.parquet'):state.publish(pd.read_parquet(p,columns=['event_id']).event_id.tolist())
      for failed_row in failed.itertuples():
        start=pd.Timestamp(failed_row.month);stop=pd.Timestamp(failed_row.stop_exclusive);year=start.year
        report=json.loads((out/'blocks'/f'ravenpack_{year}.json').read_text());original_report=dict(report)
        active=links[links.source.eq('ravenpack')&links.valid_from.lt(stop)&links.valid_to.ge(start)]
        adapter=WRDSAdapter(db,source_profile('ravenpack',year));adapter.inspect_schema();ids=active.source_entity_id.dropna().unique().tolist()
        boundaries=list(pd.date_range(start,stop,freq='3MS'));prefix_count=0;skip=0;prefix_evidence=[]
        # Old runs lacked quarter checkpoints. A bounded count, the saved row
        # counter and paired cache cardinality must agree before skipping data.
        certified=report.get('certified_prefix_after_abort')
        if certified:
          skip=int(certified['quarters']);old_count=0;physical_count=0
          if not 0<=skip<=4:raise ValueError('Invalid certified quarter prefix')
          evidence=out/certified['evidence_file']
          if hashlib.sha256(evidence.read_bytes()).hexdigest()!=certified['evidence_sha256']:raise RuntimeError('Abort-resume evidence changed')
          proof=json.loads(evidence.read_text())
          if hashlib.sha256(Path(proof['trace']).read_bytes()).hexdigest()!=proof['trace_sha256']:raise RuntimeError('Preserved execution trace changed')
          for lo,hi in zip(boundaries[:skip],boundaries[1:skip+1]):
            sql,params=sql_for_block(adapter,'ravenpack',lo,hi,ids)
            counts=db.query('select count(*) as n,coalesce(sum(archived_observations),0) as physical from ('+sql+') bounded_native_groups',params).iloc[0]
            old_count+=int(counts.n);physical_count+=int(counts.physical)
            prefix_evidence.append(dict(start=str(lo.date()),stop_exclusive=str(hi.date()),bounded_native_groups=int(counts.n),physical_observations=int(counts.physical),proof='preserved execution trace + paired-cache verification; aggregate-only recount'))
          original_report['archived_observations']=physical_count
        else:old_count=int(report['raw_or_grouped_rows'])
        if old_count and not certified:
          for q,(lo,hi) in enumerate(zip(boundaries[:-1],boundaries[1:])):
            sql,params=sql_for_block(adapter,'ravenpack',lo,hi,ids)
            n=int(db.query('select count(*) as n from ('+sql+') bounded_native_groups',params).n.iloc[0]);prefix_count+=n
            prefix_evidence.append(dict(start=str(lo.date()),stop_exclusive=str(hi.date()),bounded_native_groups=n,cumulative_groups=prefix_count,saved_attempt_groups=old_count))
            if prefix_count==old_count:skip=q+1;break
            if prefix_count>old_count:raise RuntimeError(f'Cannot certify complete quarter boundary for RavenPack {year}; preserve partial state and inspect stream counters')
          if not skip:raise RuntimeError('Saved RavenPack count does not match a complete quarter prefix')
        import pyarrow.parquet as pq
        old_files=[p for p in (out/'event_master.parquet').glob(f'ravenpack_{year}_*.parquet') if '_recovery_' not in p.name]
        old_cached=sum(pq.ParquetFile(p).metadata.num_rows for p in old_files)
        if old_cached!=int(report['new_native_events']):raise RuntimeError('Saved RavenPack native count and paired cache disagree')
        known_year=set()
        for p in (out/'event_master.parquet').glob(f'ravenpack_{year}_*.parquet'):known_year.update(pd.read_parquet(p,columns=['event_id']).event_id)
        label_files=[str(p) for p in (out/'event_return_panel.parquet').glob('*.parquet') if any(f'_{y}_' in p.name for y in (year-1,year,year+1))]
        schema=pd.read_parquet(label_files[0]);physical=[c for c in schema if c not in EVENT_COLUMNS and c not in ('permno','first_reaction_trading_day')]
        con=duckdb.connect();con.execute("set memory_limit='1GB'");con.execute('set threads=2');spec='['+','.join("'"+p.replace("'","''")+"'" for p in label_files)+']'
        anycols=','.join(f'any_value("{c}") as "{c}"' for c in physical);hashargs=','.join('"'+c+'"' for c in physical)
        cache=con.execute(f'''select permno,first_reaction_trading_day,{anycols} from read_parquet({spec},union_by_name=true)
          where first_reaction_trading_day>=? and first_reaction_trading_day<? group by permno,first_reaction_trading_day
          having count(distinct hash({hashargs}))=1''',[start,stop+pd.Timedelta(days=15)]).df();con.close()
        context=None;focus=None;focused_rows=0;reused=generated=0;quarters=[]
        for q in range(skip,len(boundaries)-1):
          lo,hi=boundaries[q:q+2];checkpoint=out/'blocks'/f'recovery_ravenpack_{year}_{lo.month:02d}.json'
          if checkpoint.exists() and json.loads(checkpoint.read_text()).get('status')=='complete':quarters.append(json.loads(checkpoint.read_text()));continue
          qr=dict(start=str(lo.date()),stop_exclusive=str(hi.date()),period='recovery_quarter',status='pending',raw_rows=0,mapped_rows=0,duplicate_native_observations=0,mapping_unresolved=0,ambiguous_mapping=0,archived_observations=0,new_native_events=0)
          sql,params=sql_for_block(adapter,'ravenpack',lo,hi,ids)
          import time
          then=time.monotonic()
          for k,raw in enumerate(db.db.raw_sql(sql,params=params,chunksize=cfg['chunksize'],return_iter=True)):
            qr['raw_rows']+=len(raw);qr['archived_observations']+=int(raw.archived_observations.sum())
            if raw.empty:continue
            events,excluded=canonicalize(raw,'ravenpack',active,clock);qr['mapping_unresolved']+=int(excluded.mapping_classification.eq('mapping_unresolved').sum());qr['ambiguous_mapping']+=int(excluded.mapping_classification.eq('ambiguous_mapping').sum())
            qr['mapped_rows']+=len(events);events=events.drop_duplicates('event_id').reset_index(drop=True);before=len(events)
            events=events[~events.event_id.isin(known_year)].reset_index(drop=True)
            fresh=sorted(state.fresh(events.event_id.tolist())) if len(events) else [];qr['duplicate_native_observations']+=before-len(fresh);events=events.iloc[fresh].reset_index(drop=True)
            if not len(events):continue
            alignment=align_events(events.first_available_at,clock);request=pd.DataFrame(dict(permno=events.permno,first_reaction_trading_day=alignment.first_reaction_trading_day,ordinal=np.arange(len(events))))
            labels=request.merge(cache,on=['permno','first_reaction_trading_day'],how='left',validate='many_to_one',indicator=True).sort_values('ordinal').reset_index(drop=True);missing=labels._merge.ne('both');reused+=int((~missing).sum())
            if missing.any():
              if context is None:
                begin=max(pd.Timestamp(cfg['price_warm_start']),start-pd.DateOffset(months=18));end=min(pd.Timestamp(cfg['end']),stop+pd.Timedelta(days=120))
                context,focus,focused_rows=focused_context(db,begin,end)
                pd.DataFrame(context.audit).to_csv(out/f'recovery_price_audit_{year}.csv',index=False)
                sample=np.flatnonzero((~missing).to_numpy())[:64];checks=[]
                if len(sample):
                  observed=context.windows(events.iloc[sample].reset_index(drop=True),focus)
                  for c in physical:
                    if not c.endswith(('_hpr','_market_car','_industry_car')):continue
                    a=pd.to_numeric(labels.iloc[sample][c],errors='coerce').to_numpy(float);b=pd.to_numeric(observed[c],errors='coerce').to_numpy(float);okay=np.allclose(a,b,equal_nan=True,atol=1e-11,rtol=1e-9)
                    checks.append(dict(column=c,observations=len(sample),consistent=bool(okay)))
                  pd.DataFrame(checks).to_csv(out/f'recovery_context_reconciliation_{year}.csv',index=False)
                  if not all(r['consistent'] for r in checks):raise RuntimeError('Focused recovery labels disagree with saved return physics; retain incomplete status')
              fill=context.windows(events.loc[missing].reset_index(drop=True),focus)
              for c in physical:labels.loc[missing,c]=fill[c].to_numpy()
              extra=labels.loc[missing,['permno','first_reaction_trading_day']+physical].drop_duplicates(['permno','first_reaction_trading_day']);cache=pd.concat([cache,extra],ignore_index=True);generated+=int(missing.sum())
            labels=labels.drop(columns=['ordinal','_merge']);labels['event_id']=events.event_id.to_numpy()
            for c in EVENT_COLUMNS:
              if c in events:labels[c]=events[c].to_numpy()
            for c in alignment:labels[c]=alignment[c].to_numpy()
            labels['year']=events.first_seen_date.dt.year;labels['split']=np.where(labels.year<=2021,'2010_2021','2022_2025_previously_observed')
            for c in ('permco','company_size','industry'):events[c]=labels[c].to_numpy()
            name=f'ravenpack_{year}_recovery_{lo.month:02d}_{k:04d}_{secrets.token_hex(4)}.parquet';events.to_parquet(out/'event_master.parquet'/name,index=False,compression='zstd');labels.to_parquet(out/'event_return_panel.parquet'/name,index=False,compression='zstd');state.publish(events.event_id.tolist());known_year.update(events.event_id);qr['new_native_events']+=len(events)
            logging.info('Recovered RavenPack %s/%02d batch=%d native=%d cached_labels=%d',year,lo.month,k,len(events),(~missing).sum())
          qr['status']='complete';qr['seconds']=time.monotonic()-then;checkpoint.write_text(json.dumps(qr,indent=2));quarters.append(qr);db.query_stats.append(dict(source='ravenpack',query=sql[:120],seconds=qr['seconds'],scope='failed quarter only'))
        report['status']='complete';report['raw_or_grouped_rows']=old_count+sum(q['raw_rows'] for q in quarters);report['archived_observations']=int(original_report['archived_observations'])+sum(q['archived_observations'] for q in quarters)
        report['new_native_events']=sum(pq.ParquetFile(p).metadata.num_rows for p in (out/'event_master.parquet').glob(f'ravenpack_{year}_*.parquet'))
        mapped=original_report.get('mapped_rows',old_count)
        report['mapped_rows']=None if mapped is None else int(mapped)+sum(q['mapped_rows'] for q in quarters)
        duplicate=original_report.get('duplicate_native_observations',0)
        report['duplicate_native_observations']=None if duplicate is None else int(duplicate)+sum(q['duplicate_native_observations'] for q in quarters)
        for field in ('mapping_unresolved','ambiguous_mapping'):
            value=original_report.get(field)
            report[field]=None if value is None else int(value)+sum(q[field] for q in quarters)
        report['recovery']=dict(certified_complete_prefix_quarters=skip,prefix_evidence=prefix_evidence,original_failed_attempt=original_report,labels_reused=reused,labels_generated_for_absent_keys=generated,focused_price_rows=focused_rows)
        if certified:report['counter_scope']='Raw group/physical counts restored by aggregate-only recount; original mapping failure/replay counters remain unknown after abort'
        report['recovery']['prior_manifest_error']={k:report.pop(k) for k in ('error_type','sqlstate','error_primary') if k in report}
        report['seconds']=None;report['recovery_stream_seconds']=sum(q.get('seconds',0) for q in quarters)
        report['runtime_scope']='Full source-year runtime unavailable across interrupted attempts; recovery streams measured separately'
        (out/'blocks'/f'ravenpack_{year}.json').write_text(json.dumps(report,indent=2));audit.append(report);del context,cache
      _refresh_annual_coverage(out)
    finally:
        state.close();db.close()
        pd.DataFrame(db.query_stats).to_csv(out/'ravenpack_repair_query_timings.csv',index=False)
    (out/'ravenpack_quarter_repair.json').write_text(json.dumps(dict(repaired=audit,raw_text_saved=False,full_history_rescan=False),indent=2))


def repair_failed_blocks(out,cfg):
    out=Path(out);coverage=pd.read_csv(out/'source_coverage.csv');failed=coverage[coverage.status.ne('complete')]
    if not len(failed):return
    if failed.source.eq('ravenpack').any():
        repair_ravenpack_blocks(out,cfg,failed[failed.source.eq('ravenpack')]);coverage=pd.read_csv(out/'source_coverage.csv');failed=coverage[coverage.status.ne('complete')]
        if not len(failed):return
    if not failed.source.isin(['ciq_keydev','ciq_transcripts','sec','sec_insiders','ibes']).all():raise RuntimeError('Unsupported unfinished source blocks: '+failed[['source','month']].to_json(orient='records'))
    links=pd.read_parquet(Path(cfg['original_run'])/'metadata_mapping_validation/audit_identifier_links.parquet')
    for c in ('valid_from','valid_to','mbrstartdt','mbrenddt'):links[c]=pd.to_datetime(links[c])
    links.valid_from=links[['valid_from','mbrstartdt']].max(axis=1);links.valid_to=links[['valid_to','mbrenddt']].min(axis=1)
    clock=MarketClock(cfg['price_warm_start'],'2026-01-10');db=DataAccess('edxh');audits=[];contexts={}
    try:
      for row in failed.itertuples():
        start=pd.Timestamp(row.month);stop=pd.Timestamp(row.stop_exclusive);source=row.source;active=links[links.source.eq(source)&links.valid_from.lt(stop)&links.valid_to.ge(start)]
        adapter=WRDSAdapter(db,source_profile(source,start.year));adapter.inspect_schema();ids=active.source_entity_id.dropna().unique().tolist()
        if source.startswith('ciq'):ids=[int(float(x)) for x in ids]
        sql,params=sql_for_block(adapter,source,start,stop,ids);raw=db.query(sql,params);events,excluded=canonicalize(raw,source,active,clock)
        events=events.sort_values('first_available_at',kind='stable').drop_duplicates('event_id').reset_index(drop=True)
        # Native IDs from previously published portions are reused, never overwritten.
        old=[]
        for f in (out/'event_master.parquet').glob(f'*{source}*.parquet'):old.extend(pd.read_parquet(f,columns=['event_id']).event_id.tolist())
        events=events[~events.event_id.isin(set(old))].reset_index(drop=True)
        if not len(events):
            if len(raw):raise RuntimeError('No new native records in failed metadata block; inspect partial state')
            report=dict(source=source,month=str(start.date()),stop_exclusive=str(stop.date()),period='annual',status='complete',raw_or_grouped_rows=0,new_native_events=0,scope='bounded target query returned zero rows; not proof of complete feed/No-News')
            (out/'blocks'/f'{source}_{start:%Y}.json').write_text(json.dumps(report,indent=2));audits.append(report);continue
        from method.news_event_returns import align_events,EventReturnContext
        align=align_events(events.first_available_at,clock);request=pd.DataFrame({'permno':events.permno,'first_reaction_trading_day':align.first_reaction_trading_day,'ordinal':np.arange(len(events))})
        years=set(pd.to_datetime(align.first_reaction_trading_day).dropna().dt.year.astype(int));files=[str(f) for f in (out/'event_return_panel.parquet').glob('*.parquet') if any(f'_{y}_' in f.name for yr in years for y in (yr-1,yr,yr+1))]
        sample=pd.read_parquet(files[0]);physical=[c for c in sample if c not in EVENT_COLUMNS and c not in ('permno','first_reaction_trading_day')]
        con=duckdb.connect();con.execute("set memory_limit='1GB'");con.register('request',request)
        spec='['+','.join("'"+f.replace("'","''")+"'" for f in files)+']';fields=','.join('p."'+c+'"' for c in physical);aggregates=','.join(f'any_value(p."{c}") as "{c}"' for c in physical)
        selected=','.join('a."'+c+'"' for c in physical)
        query=f'''with wanted as (select distinct permno,first_reaction_trading_day from request),
           available as (select p.permno,p.first_reaction_trading_day,{aggregates},count(*) as matched,count(distinct hash({fields})) as variants
           from read_parquet({spec},union_by_name=true) p join wanted w using(permno,first_reaction_trading_day)
           group by p.permno,p.first_reaction_trading_day)
           select q.ordinal,{selected},coalesce(a.matched,0) as matched,coalesce(a.variants,0) as variants from request q
           left join available a using(permno,first_reaction_trading_day) order by q.ordinal'''
        labels=con.execute(query).df();con.close();missing=labels.matched.eq(0)|labels.variants.ne(1)
        focused_price_rows=0
        if missing.any():
            subset=events.loc[missing].reset_index(drop=True);lo=max(pd.Timestamp(cfg['price_warm_start']),start-pd.DateOffset(months=18));hi=min(pd.Timestamp(cfg['end']),stop+pd.Timedelta(days=120))
            from method.news_event_returns import focused_context
            if start.year not in contexts:contexts[start.year]=focused_context(db,lo,hi)
            context,focused,focused_price_rows=contexts[start.year];fill=context.windows(subset,focused)
            for c in physical:labels.loc[missing,c]=fill[c].to_numpy()
            del context
        labels=labels.drop(columns=['ordinal','matched','variants']);labels['event_id']=events.event_id.to_numpy();labels['permno']=events.permno.to_numpy()
        for c in EVENT_COLUMNS:
            if c in events:labels[c]=events[c].to_numpy()
        for c in align:labels[c]=align[c].to_numpy()
        labels['year']=events.first_seen_date.dt.year;labels['split']=np.where(labels.year<=2021,'2010_2021','2022_2025_previously_observed')
        for c in ('permco','company_size','industry'):events[c]=labels[c].to_numpy()
        name=f'{source}_{start:%Y}_repaired_{secrets.token_hex(4)}.parquet';events.to_parquet(out/'event_master.parquet'/name,index=False,compression='zstd');labels.to_parquet(out/'event_return_panel.parquet'/name,index=False,compression='zstd')
        report=dict(source=source,month=str(start.date()),stop_exclusive=str(stop.date()),period='annual',status='complete',raw_or_grouped_rows=len(raw),mapped_rows=len(events),new_native_events=len(events),duplicate_native_observations=0,mapping_unresolved=int(excluded.mapping_classification.eq('mapping_unresolved').sum()),ambiguous_mapping=int(excluded.mapping_classification.eq('ambiguous_mapping').sum()),archived_observations=len(raw),repair='failed metadata block only; saved price labels reused',labels_reused=int((~missing).sum()),focused_price_rows=focused_price_rows)
        (out/'blocks'/f'{source}_{start:%Y}.json').write_text(json.dumps(report,indent=2));audits.append(report);logging.info('Repaired failed source block %s/%s native=%d cached_labels=%d',source,start.year,len(events),(~missing).sum())
      # The extraction driver has finished; merge authoritative block states.
      rows=[]
      for f in (out/'blocks').glob('*.json'):
        r=json.loads(f.read_text())
        if 'month' in r and 'status' in r and r.get('period')=='annual':rows.append(r)
      pd.DataFrame(rows).sort_values(['month','source']).to_csv(out/'source_coverage.csv',index=False)
    finally:db.close()
    (out/'failed_source_repair.json').write_text(json.dumps(dict(repaired=audits,queries=len(db.query_stats),raw_text_saved=False,portfolio_runs=0),indent=2));pd.DataFrame(db.query_stats).to_csv(out/'failed_source_repair_query_timings.csv',index=False)
