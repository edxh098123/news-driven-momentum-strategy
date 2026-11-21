"""DATE precision repair and official mapping revalidation for new event-study caches.

Only this experiment's intermediate metadata tables change. Frozen/original News
results are read-only. Price labels are reused by exact PERMNO/reaction-day key.
"""
import hashlib,json,logging,re
from pathlib import Path
import numpy as np
import pandas as pd
import duckdb
from data.collect import DataAccess
from .event_diagnostics import canonicalize,sql_for_block
from .adapters import WRDSAdapter
from .history import source_profile,selected_columns,form4_counts
from .mapping import map_aggregate_intervals
from .timestamps import MarketClock

EVENT_COLUMNS={'event_id','event_type','direction_evidence','first_source','ravenpack_ess','ess_missing','relevance','novelty','pit_grade','metadata_pit_grade','event_type_pit_grade','year','split','reaction_timing','reaction_index','first_fully_observable_close','first_eligible_execution_day'}

def _path(p):return "'"+str(p).replace("'","''")+"'"


def repair_metadata_dates(out,cfg):
    out=Path(out);marker=out/'metadata_date_precision_validation.json'
    archive=out/'superseded_intermediate_metadata'
    for dataset,kind in (('event_master.parquet','master'),('event_return_panel.parquet','labels')):
        destination=archive/kind;destination.mkdir(parents=True,exist_ok=True)
        for retired in (out/dataset).glob('*.date_precision_superseded'):
            target=destination/retired.name
            if target.exists():target=destination/(hashlib.sha256(retired.read_bytes()).hexdigest()[:12]+'_'+retired.name)
            retired.rename(target)
    if marker.exists() and json.loads(marker.read_text()).get('complete') and json.loads(marker.read_text()).get('policy_version')==2:return
    smoke=json.loads((out/'config_snapshot.json').read_text()).get('smoke',False)
    original=Path(cfg['original_run']);links=pd.read_parquet(original/'metadata_mapping_validation/audit_identifier_links.parquet')
    for c in ('valid_from','valid_to','mbrstartdt','mbrenddt'):links[c]=pd.to_datetime(links[c])
    links.valid_from=links[['valid_from','mbrstartdt']].max(axis=1);links.valid_to=links[['valid_to','mbrenddt']].min(axis=1);links=links[links.valid_from.le(links.valid_to)]
    clock=MarketClock(cfg['price_warm_start'],'2026-01-10');cache=out/'derived_price_label_cache.parquet';cache.mkdir(exist_ok=True)
    con=duckdb.connect();con.execute("set memory_limit='1GB'");con.execute('set threads=2')
    allparts=list((out/'event_return_panel.parquet').glob('*.parquet'));sample=pd.read_parquet(allparts[0]);physical=[c for c in sample if c not in EVENT_COLUMNS and c not in ('permno','first_reaction_trading_day')]
    # Partitioned cache contains derived labels only, never source prices or article text.
    for year in range(2010,2027):
        file=cache/f'{year}.parquet'
        if file.exists():continue
        sources=[str(p) for p in allparts if any(f'_{y}_' in p.name for y in (year-1,year))]
        if not sources:continue
        con.register('files',pd.DataFrame({'p':sources}))
        spec='['+','.join(_path(p) for p in sources)+']';cols=','.join('"'+c+'"' for c in physical);hashargs=','.join('"'+c+'"' for c in physical)
        anycols=','.join(f'any_value("{c}") as "{c}"' for c in physical)
        sql=f'''select permno,first_reaction_trading_day,{anycols},count(distinct hash({hashargs})) as physical_versions
          from read_parquet({spec},union_by_name=true) where year(first_reaction_trading_day)={year}
          group by permno,first_reaction_trading_day having count(distinct hash({hashargs}))=1'''
        con.execute('copy ('+sql+') to '+_path(file)+" (format parquet,compression zstd)");con.unregister('files')
    con.close()
    from method.news_event_returns import align_events
    db=DataAccess('edxh');audit=[];query_start=len(db.query_stats)
    try:
      for year in range(2010,2026):
       for source in ('ibes','sec','sec_insiders'):
        checkpoint=out/'blocks'/f'date_precision_{source}_{year}.json'
        if checkpoint.exists() and json.loads(checkpoint.read_text()).get('complete') and (source!='sec_insiders' or json.loads(checkpoint.read_text()).get('purchase_action_evidence')):audit.append(json.loads(checkpoint.read_text()));continue
        oldfiles=list((out/'event_master.parquet').glob(f'{source}_{year}_*.parquet'))+list((out/'event_master.parquet').glob(f'datefix_{source}_{year}*.parquet'))
        if not oldfiles:continue
        old=pd.concat([pd.read_parquet(f) for f in oldfiles],ignore_index=True)
        active=links[links.source.eq(source)&links.valid_from.lt(pd.Timestamp(year+1,1,1))&links.valid_to.ge(pd.Timestamp(year,1,1))]
        oldcount=len(old);supplement_count=0
        adapter=WRDSAdapter(db,source_profile(source,year));adapter.inspect_schema()
        if source=='ibes':
            date=pd.to_datetime(old.first_seen_at,utc=True).dt.tz_localize(None).dt.normalize()
            if 'first_seen_date' in old:date=pd.to_datetime(old.first_seen_date).fillna(date)
            old['first_seen_date']=date;old['source_entity_id']=old.native_identity.str.split('|').str[0];old['identity_date']=date
            old['old_permno']=old.permno
            mapped=map_aggregate_intervals(old.drop(columns=['permno']),active,source,entity_column='source_entity_id')
            good=mapped.mapping_classification.eq('successful_unique_mapping');events=mapped[good].copy()
            events['first_seen_at']=pd.Series(pd.NaT,index=events.index,dtype='datetime64[ns, UTC]')
            events['event_id']=[hashlib.md5(f'{source}|{int(p)}|{n}'.encode()).hexdigest() for p,n in zip(events.permno,events.native_identity)];events['event_id_final']=events.event_id
            # Recover only start-boundary observations that the prior-day mapping could omit.
            boundaries=active.valid_from[(active.valid_from.dt.year==year)].dt.date.unique().tolist()
            if smoke:boundaries=[d for d in boundaries if pd.Timestamp('2023-01-01')<=pd.Timestamp(d)<pd.Timestamp('2023-02-01')]
            if year==2010:boundaries=list(set(boundaries+[pd.Timestamp('2010-01-01').date()]))
            if boundaries:
                sql,params=sql_for_block(adapter,source,pd.Timestamp(year,1,1),pd.Timestamp(year+1,1,1),active.source_entity_id.dropna().unique().tolist())
                sql=sql.replace(' order by ', ' and actdats=any(%(boundary_dates)s) order by ');params['boundary_dates']=boundaries
                raw=db.query(sql,params);new,_=canonicalize(raw,source,active,clock) if len(raw) else (pd.DataFrame(),None)
                supplement_count=len(new);events=pd.concat([events,new],ignore_index=True)
        else:
            # Missing issuer IDs were not persisted in the first intermediate schema.
            # Read only immutable header identity/time fields; no article/body is requested.
            if 'first_seen_date' in old and 'source_entity_id' in old and old.first_seen_date.notna().all() and old.source_entity_id.notna().all():
                events=old.copy()
            else:
                sp=adapter.spec;cols=['accession',sp.entity_column,'fdate',sp.fields['event_type'],'secadate','secatime']+(['secpdate'] if source=='sec' else [])
                selection=adapter._validate_columns(cols);filters=" and form in ('8-K','8-K/A')" if source=='sec' else " and documenttype in ('4','4/A')"
                raw=db.query(f'select distinct {selection} from {adapter.table_sql} where fdate>=%(start)s and fdate<%(stop)s and {sp.entity_column}=any(%(ids)s){filters}',dict(start='2023-01-01' if smoke else f'{year}-01-01',stop='2023-02-01' if smoke else f'{year+1}-01-01',ids=active.source_entity_id.dropna().unique().tolist()))
                events,excluded=canonicalize(raw,source,active,clock)
            if source=='sec_insiders' and len(events):
                actions=form4_counts(db,events.native_identity.unique().tolist()).set_index('accession')
                events['purchase_action_count']=events.native_identity.map(actions.purchases).fillna(0).astype(int)
                events['sale_action_count']=events.native_identity.map(actions.sales).fillna(0).astype(int)
                events['direction_evidence']=np.where(events.purchase_action_count>0,'Positive','Unknown')
                events['direction_source']='original_B_Form4_P_A_purchase_action_candidate; private_market_and_security_class_unverified; sales_not_bearish'
        if not len(events):raise RuntimeError(f'No mapped {source}/{year} after date-precision revalidation')
        events=events.sort_values('first_available_at',kind='stable').drop_duplicates('event_id')
        events=events[events.first_seen_date.between(cfg['start'],cfg['end'])].reset_index(drop=True)
        # Obtain the already computed mathematical label for the same stock/reaction day.
        align=align_events(events.first_available_at,clock);events['permno']=events.permno.astype(int)
        needed=sorted(set(pd.to_datetime(align.first_reaction_trading_day).dropna().dt.year.astype(int)))
        frames=[pd.read_parquet(cache/f'{y}.parquet') for y in needed if (cache/f'{y}.parquet').exists()]
        look=pd.concat(frames,ignore_index=True) if frames else pd.DataFrame(columns=['permno','first_reaction_trading_day']+physical)
        request=pd.DataFrame({'permno':events.permno,'first_reaction_trading_day':align.first_reaction_trading_day,'_ordinal':np.arange(len(events))})
        labels=request.merge(look,on=['permno','first_reaction_trading_day'],how='left',validate='many_to_one').sort_values('_ordinal').reset_index(drop=True)
        for c in EVENT_COLUMNS:
            if c in events:labels[c]=events[c].to_numpy()
        for c in align:labels[c]=align[c].to_numpy()
        labels['year']=pd.to_datetime(events.first_seen_date).dt.year;labels['split']=np.where(labels.year<=2021,'2010_2021','2022_2025_previously_observed')
        missing=labels.physical_versions.isna()
        for c in physical:
            if c.endswith('_status'):labels.loc[missing,c]='price_label_cache_missing_or_conflicting'
        labels=labels.drop(columns=['_ordinal','physical_versions'],errors='ignore')
        for c in ('permco','company_size','industry'):events[c]=labels.get(c,np.nan)
        # Atomic replacement of only this run's erroneous intermediate metadata blocks.
        # Their checksums and counts are retained; original News/Method A runs are untouched.
        before={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in oldfiles}
        import secrets
        name=f'datefix_{source}_{year}_{secrets.token_hex(4)}.parquet';events.to_parquet(out/'event_master.parquet'/name,index=False,compression='zstd');labels.to_parquet(out/'event_return_panel.parquet'/name,index=False,compression='zstd')
        for f in oldfiles:
            f.rename(archive/'master'/f.name)
            companion=out/'event_return_panel.parquet'/f.name
            if companion.exists():companion.rename(archive/'labels'/companion.name)
        record=dict(source=source,year=year,before_native_events=oldcount,after_native_events=len(events),boundary_supplement_candidates=supplement_count,unavailable_physical_label_rows=int(missing.sum()),old_file_sha256=before,purchase_action_evidence=source=='sec_insiders',complete=True)
        checkpoint.write_text(json.dumps(record,indent=2));audit.append(record);logging.info('Date precision corrected %s/%s native=%d missing_label=%d',source,year,len(events),missing.sum())
    finally:db.close()
    pd.DataFrame([{k:v for k,v in r.items() if k!='old_file_sha256'} for r in audit]).to_csv(out/'date_precision_mapping_revalidation.csv',index=False)
    pd.DataFrame(db.query_stats).to_csv(out/'date_precision_query_timings.csv',index=False)
    marker.write_text(json.dumps(dict(complete=True,policy_version=2,source_year_blocks=len(audit),queries=len(db.query_stats),new_raw_text_saved=False,price_queries=0,policy='DATE stays a date; unknown intraday time stays NaT; existing labels reused by exact PERMNO/reaction-day key'),indent=2))
    # Temporary lookup is reproducible from the retained event/label parts, not a unique dataset.
    import shutil
    shutil.rmtree(cache)


def validate_identifier_fields(out,cfg):
    """Recheck optional GVKEY fields using dated official links, no database query."""
    out=Path(out);marker=out/'identifier_field_revalidation.json'
    if marker.exists():return
    links=pd.read_parquet(Path(cfg['original_run'])/'metadata_mapping_validation/audit_identifier_links.parquet')
    links=links[links.gvkey.notna()].copy()
    for c in ('valid_from','valid_to','mbrstartdt','mbrenddt'):links[c]=pd.to_datetime(links[c])
    links.valid_from=links[['valid_from','mbrstartdt']].max(axis=1);links.valid_to=links[['valid_to','mbrenddt']].min(axis=1)
    reports=[];changes=[]
    for f in (out/'event_master.parquet').glob('*.parquet'):
        if not any(src in f.name for src in ('ciq_keydev','ciq_transcripts','sec_')):continue
        x=pd.read_parquet(f)
        if not len(x):continue
        source=x.first_source.iloc[0];subset=links[links.source.eq(source)];result=pd.Series(None,index=x.index,dtype=object)
        date=pd.to_datetime(x.first_seen_date) if 'first_seen_date' in x else pd.to_datetime(x.first_seen_at,utc=True).dt.tz_convert('America/New_York').dt.tz_localize(None).dt.normalize()
        for p,indices in x.groupby('permno').groups.items():
            g=subset[subset.permno.eq(p)];count=np.zeros(len(indices),dtype=int);value=np.full(len(indices),None,dtype=object);d=date.loc[indices]
            for gvkey,rows in g.groupby('gvkey'):
                match=np.zeros(len(indices),dtype=bool)
                for r in rows.itertuples():match|=d.between(r.valid_from,r.valid_to).to_numpy()
                count+=match;value[match]=str(gvkey)
            value[count!=1]=None;result.loc[indices]=value
        old=x.gvkey.fillna('').astype(str);new=result.fillna('').astype(str);changed=old.ne(new)
        for i in x.index[changed]:changes.append(dict(event_id=x.at[i,'event_id'],source=source,old_gvkey=old[i],new_gvkey=new[i],reason='unique dated official link or explicitly unresolved'))
        if changed.any():
            x['gvkey']=result;temp=f.with_suffix('.identifier_tmp');x.to_parquet(temp,index=False,compression='zstd');temp.replace(f)
        reports.append(dict(file=f.name,source=source,rows=len(x),verified_interval_gvkey=int(result.notna().sum()),corrected=int(changed.sum()),known_at_certified=False))
    pd.DataFrame(changes,columns=['event_id','source','old_gvkey','new_gvkey','reason']).to_csv(out/'identifier_field_changes.csv',index=False)
    pd.DataFrame(reports).to_csv(out/'identifier_field_revalidation.csv',index=False)
    marker.write_text(json.dumps(dict(files=len(reports),corrected_fields=len(changes),database_queries=0,rule='unique source/PERMNO/date official GVKEY only; effective interval is not known-at proof'),indent=2))


def annotate_terminal_cash_assumptions(out):
    """Keep modeled continuation labels, explicitly separate from observed exits."""
    import pyarrow.parquet as pq
    out=Path(out);marker=out/'terminal_cash_annotation.json'
    if marker.exists():return
    reports=[]
    for f in (out/'event_return_panel.parquet').glob('*.parquet'):
        columns=pq.ParquetFile(f).schema.names;cash=[c for c in columns if c.endswith('_cash_days')]
        if not cash:continue
        small=pd.read_parquet(f,columns=cash);affected=small.fillna(0).gt(0).any(axis=1)
        if not affected.any():continue
        labels=pd.read_parquet(f)
        for c in cash:
            window=c[:-10];mask=labels[c].fillna(0).gt(0);confirmed=mask&labels[window+'_hpr'].notna()
            if confirmed.any():labels.loc[confirmed,window+'_status']='ASSUMED_POST_TERMINAL_CASH_CONTINUATION'
            if mask.any():reports.append(dict(part=f.name,window=window,affected=int(mask.sum()),modeled_hpr=int(confirmed.sum()),status='ASSUMPTION_NOT_VERIFIED_SETTLEMENT'))
        temp=f.parent/('.'+f.name+'.cash_annotation');labels.to_parquet(temp,index=False,compression='zstd');temp.replace(f)
    pd.DataFrame(reports,columns=['part','window','affected','modeled_hpr','status']).to_csv(out/'terminal_cash_annotation.csv',index=False)
    audit=out/'price_missing_events.csv'
    if audit.exists():
        x=pd.read_csv(audit);x['status']=x.status.replace({'verified_terminal_economic_settlement_then_zero_interest_cash':'verified_terminal_value_then_assumed_zero_interest_cash'});x.to_csv(audit,index=False)
    marker.write_text(json.dumps(dict(affected_part_windows=len(reports),observed_returns_changed=False,assumptions_not_strict=True),indent=2))


def normalize_timestamp_semantics(out,through_year=None):
    """Vendor receipt/header creation/DATE encodings are not publication instants."""
    import pyarrow as pa
    import pyarrow.parquet as pq
    out=Path(out);marker=out/'announcement_timestamp_semantics.json'
    if through_year is None and marker.exists() and json.loads(marker.read_text()).get('policy_version')==4:return
    audit=[]
    for f in (out/'event_master.parquet').glob('*.parquet'):
        if not any(s in f.name for s in ('ravenpack','ciq_transcripts','ibes')):continue
        year=re.search(r'_(20\d{2})_',f.name)
        if through_year is not None and (year is None or int(year.group(1))>through_year):continue
        table=pq.read_table(f);column=table.column('announcement_timestamp');changed=table.num_rows-column.null_count
        flag_changed=False
        if 'ibes' in f.name:
            category=pa.chunked_array([pa.array(['Other / Unclassified']*table.num_rows)])
            flag_changed=not table.column('event_type').equals(category)
            table=table.set_column(table.schema.get_field_index('event_type'),'event_type',category)
            paired=out/'event_return_panel.parquet'/f.name
            if paired.exists():
                labels=pq.read_table(paired)
                if not labels.column('event_id').equals(table.column('event_id')):raise ValueError('Cannot repair unaligned estimate classification: '+f.name)
                if not labels.column('event_type').equals(category):
                    labels=labels.set_column(labels.schema.get_field_index('event_type'),'event_type',category)
                    temp_label=paired.parent/('.'+paired.name+'.taxonomy_fix');pq.write_table(labels,temp_label,compression='zstd');temp_label.replace(paired)
        if 'ravenpack' in f.name:
            import pyarrow.compute as pc
            missing=pc.equal(table.column('ess_present_observations'),0)
            flag_changed=not table.column('ess_missing').equals(missing)
            table=table.set_column(table.schema.get_field_index('ess_missing'),'ess_missing',missing)
            paired=out/'event_return_panel.parquet'/f.name
            if paired.exists():
                labels=pq.read_table(paired)
                if not labels.column('event_id').equals(table.column('event_id')):raise ValueError('Cannot repair unaligned ESS evidence flags: '+f.name)
                if not labels.column('ess_missing').equals(missing):
                    labels=labels.set_column(labels.schema.get_field_index('ess_missing'),'ess_missing',missing)
                    temp_label=paired.parent/('.'+paired.name+'.ess_fix');pq.write_table(labels,temp_label,compression='zstd');temp_label.replace(paired)
        if changed or flag_changed:
            idx=table.schema.get_field_index('announcement_timestamp');table=table.set_column(idx,'announcement_timestamp',pa.nulls(table.num_rows,type=pa.timestamp('ns',tz='UTC')))
            temp=f.parent/('.'+f.name+'.timestamp_fix');pq.write_table(table,temp,compression='zstd');temp.replace(f)
        audit.append(dict(file=f.name,rows=table.num_rows,publication_instants_correctly_unknown=table.num_rows,reclassified_proxy_values=changed))
    if through_year is not None:
        pd.DataFrame(audit).to_csv(out/f'announcement_timestamp_semantics_through_{through_year}.csv',index=False)
        return
    pd.DataFrame(audit).to_csv(out/'announcement_timestamp_semantics.csv',index=False)
    marker.write_text(json.dumps(dict(policy_version=4,files=len(audit),reclassified=sum(r['reclassified_proxy_values'] for r in audit),rule='receipt/header creation/activation DATE are not asserted first public announcement; missing ESS evidence repaired consistently in paired tables; estimate observations are not certified analyst revisions; first_available metadata clocks and physical price labels retained'),indent=2))
