"""Uncapped month/source extraction into safe, resumable directional sufficient statistics.

No licensed text or CRSP input is persisted. Archive-query completeness is a declared
research assumption, distinct from feed completeness and confirmed No-News.
"""
import hashlib
import json
import logging
import time
from dataclasses import replace
from pathlib import Path
import numpy as np
import pandas as pd
from .adapters import WRDSAdapter,SourceSpec,quoted,error_evidence
from .model import stable_hash
from .pipeline import NewsPipeline
from .sources import profiles

CORE=('ravenpack','ravenpack_macro','ciq_keydev','ciq_transcripts','sec','sec_insiders','ibes')
FIELDS=['source','permno','date','version','positive','negative','neutral','total','novel_net','purchase_count','sale_count']

def direction_rule(source, score=None, purchases=0, sales=0, version='A',public_market_verified=False):
    """Fixed before looking at returns. Trading action != bearish economic information."""
    if source=='ravenpack' and version=='B' and pd.notna(score):
        if not -1<=float(score)<=1:raise ValueError('DJPR ESS outside documented -1..1 scale')
        return int(np.sign(float(score))),'DJPR ESS sign; current archived annotation; retrospective'
    if source=='sec_insiders' and purchases>0 and (version=='B' or public_market_verified):
        return 1,'Form4 P/A purchase-action candidate; public/private and security class not certified; not proven alpha'
    return 0,('observed sale is not assumed bearish' if sales else 'no admitted directional field')


def source_profile(source,year):
    # Pre-2010 tables are probed, not presumed available. Existing profile definitions reused.
    spec=next(s for s in profiles(max(2010,year)) if s.source==source)
    return replace(spec,table=spec.table.replace('_2010',f'_{year}')) if year<2010 and source.startswith('ravenpack') else spec


def selected_columns(spec):
    # No unlicensed full text. Unknown-version text experiments stay NOT TESTABLE in this run.
    text={'headline','event_text','situation','remarks'}
    return list(dict.fromkeys(c for c in [spec.id_column,spec.date_column,spec.entity_column,
           *spec.fields.values(),*[v[0] for v in spec.time_fields.values()]] if c and c not in text))


def form4_counts(access,ids):
    # Every matching transaction is aggregated on server; no row-count cap or arbitrary share sums.
    return access.query('''select accession,
      sum(case when transactioncode='P' and transactionacquireddisposedcode='A' then 1 else 0 end) as purchases,
      sum(case when transactioncode='S' and transactionacquireddisposedcode='D' then 1 else 0 end) as sales
      from wrdssec_insiders.nonderivatives where accession=any(%(ids)s) group by accession''',{'ids':list(ids)})


def extract_history(access,members,links,clock,cfg,cache):
    cache=Path(cache);cache.mkdir(parents=True,exist_ok=True);pipeline=NewsPipeline(clock)
    fingerprint=stable_hash({'config':cfg,'links':links.to_json(date_format='iso'),
       'code':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in Path(__file__).parent.glob('*.py')}})
    compatibility_file=cache.parent/'cache_compatibility.json'
    compatibility=json.loads(compatibility_file.read_text()) if compatibility_file.exists() else {}
    approved=compatibility.get('accepted_prior_fingerprints',[]) if compatibility.get('current_history_sha256')==hashlib.sha256(Path(__file__).read_bytes()).hexdigest() else []
    reports=[];aggregates=[];adapters={} 
    starts=pd.date_range(cfg['warm_start'],cfg['end'],freq='MS')
    for k,start in enumerate(starts):
        stop=min(start+pd.offsets.MonthBegin(),pd.Timestamp(cfg['end'])+pd.Timedelta(days=1))
        for source in CORE:
            name=f'{source}_{start:%Y_%m}';path=cache/(name+'.parquet');meta=cache/(name+'.json')
            if meta.exists():
                saved=json.loads(meta.read_text())
                if (saved.get('fingerprint')==fingerprint or saved.get('fingerprint') in approved) and saved.get('status')=='archive_query_complete' and path.exists():
                    if hashlib.sha256(path.read_bytes()).hexdigest()!=saved['sha256']:raise ValueError('Cache checksum mismatch: '+name)
                    aggregates.append(pd.read_parquet(path));reports.append({**saved,'cache_reused':True});continue
            report=dict(source=source,start=str(start.date()),stop=str(stop.date()),fingerprint=fingerprint,
                        status='pending',raw_rows=0,mapped_rows=0,ambiguous=0,unresolved=0,directional_A=0,directional_B=0,
                        technical_duplicate_policy='SQL DISTINCT complete selected observation; reprints retained',
                        feed_coverage='UNKNOWN',no_news_certified=False)
            then=time.monotonic();parts=[]
            try:
                spec=source_profile(source,start.year);key=(spec.schema,spec.table)
                if key not in adapters:
                    adapter=WRDSAdapter(access,spec);adapter.inspect_schema();adapters[key]=adapter
                adapter=adapters[key]
                active=links[(links.source==source)&(links.valid_from<stop)&(links.valid_to>=start)]
                ids=active.source_entity_id.dropna().unique().tolist() if source!='ravenpack_macro' else None
                if source in ('ciq_keydev','ciq_transcripts'):ids=[int(float(i)) for i in ids]
                filters={'form':['8-K','8-K/A']} if source=='sec' else ({'documenttype':['4','4/A']} if source=='sec_insiders' else {})
                report['target_entities']=None if ids is None else len(ids)
                if source in ('ciq_keydev','ciq_transcripts','sec','ibes'):
                    columns=selected_columns(spec); selection=adapter._validate_columns(columns)
                    restriction='';parameters={'start':start,'stop':stop}
                    if ids is not None:
                        restriction=f' and {quoted(spec.entity_column)}=any(%(ids)s)';parameters['ids']=ids
                    for column,vals in filters.items():
                        restriction+=f' and {quoted(column)}=any(%(forms)s)';parameters['forms']=vals
                    # No admitted direction for these fields: audit the entire targeted archive,
                    # rather than pretending header counts supply a semantic or revision signal.
                    q=f'''select count(*) as n,min({quoted(spec.date_column)}) as first_observed,
                         max({quoted(spec.date_column)}) as last_observed from
                         (select distinct {selection} from {adapter.table_sql}
                         where {quoted(spec.date_column)}>=%(start)s and {quoted(spec.date_column)}<%(stop)s{restriction}) observations'''
                    metadata=access.query(q,parameters).iloc[0]
                    report.update(raw_rows=int(metadata['n']),first_observed=str(metadata.first_observed),last_observed=str(metadata.last_observed),
                       feature_scope='complete targeted metadata audit only; direction UNKNOWN; not counted as generated directional features',
                       mapped_rows=None,mapping_rate_reason='event-level mapping not evaluated for metadata-only source; interval-link coverage reported separately')
                if source.startswith('ravenpack'):
                    result,counts=aggregate_ravenpack(access,spec,start,stop,ids,clock,active,pipeline)
                    report.update(counts,aggregation='exact SQL sufficient statistics; no raw news persisted')
                    if len(result):parts.append(result)
                batches=() if source!='sec_insiders' else adapter.fetch_history(start,stop,ids,selected_columns(spec),filters,chunksize=cfg['chunksize'])
                for raw in batches:
                    report['raw_rows']+=len(raw)
                    normalized=adapter.normalize(raw)
                    if source=='sec_insiders':
                        extra=form4_counts(access,normalized.source_record_id.dropna().unique())
                        lookup=extra.set_index('accession').to_dict('index') if len(extra) else {}
                        normalized['purchase_count']=[int(lookup.get(v,{}).get('purchases',0)) for v in normalized.source_record_id]
                        normalized['sale_count']=[int(lookup.get(v,{}).get('sales',0)) for v in normalized.source_record_id]
                        normalized['transactions_complete']=True
                    x=pipeline.prepare_research_batch(normalized,active,pd.Timestamp('2025-12-31 23:59:59.999999',tz='UTC'))
                    classes=x.mapping_classification
                    report['ambiguous']+=int(classes.eq('ambiguous_mapping').sum());report['unresolved']+=int(classes.eq('mapping_unresolved').sum())
                    good=x[classes.isin(['successful_unique_mapping','macro_no_permno_required'])]
                    report['mapped_rows']+=len(good)
                    records=[]
                    for r in good.to_dict('records'):
                        t=r.get('trading_usable_time')
                        if pd.isna(t):continue
                        session=clock.align(t)['signal_session']
                        if pd.isna(session):continue
                        p=r.get('purchase_count',0);s=r.get('sale_count',0)
                        for version in ('A','B'):
                            allowed=r['field_pit']['structured_numeric']['level'] in ('STRICT','CONSERVATIVE')
                            d,reason=direction_rule(source,r.get('sentiment_raw'),p if allowed else 0,s,version)
                            report['directional_'+version]+=int(d!=0)
                            similarity=r.get('event_similarity_days_raw');novel=d if source=='ravenpack' and pd.notna(similarity) and float(similarity)>=1 else 0
                            records.append(dict(source=source,permno=int(r['permno']) if pd.notna(r['permno']) else -1,
                              date=session,version=version,positive=int(d>0),negative=int(d<0),neutral=int(d==0),total=1,
                              novel_net=novel,purchase_count=p,sale_count=s))
                    if records:parts.append(pd.DataFrame(records).groupby(FIELDS[:4],as_index=False)[FIELDS[4:]].sum())
                    logging.info('history %s processed=%d elapsed=%.1fs',name,report['raw_rows'],time.monotonic()-then)
                result=pd.concat(parts,ignore_index=True).groupby(FIELDS[:4],as_index=False)[FIELDS[4:]].sum() if parts else pd.DataFrame(columns=FIELDS)
                result.to_parquet(path,index=False);report.update(status='archive_query_complete',sha256=hashlib.sha256(path.read_bytes()).hexdigest())
                aggregates.append(result)
            except Exception as exc:
                report.update(status='extraction_failed',**error_evidence(exc));logging.exception('Historical block failed: %s',name)
            report['elapsed_seconds']=round(time.monotonic()-then,3);meta.write_text(json.dumps(report,indent=2,default=str));reports.append(report)
        logging.info('HISTORICAL MONTH %d/%d COMPLETE %s',k+1,len(starts),start.date())
        pd.DataFrame(reports).to_csv(cache.parent/'extraction_progress.csv',index=False)
    daily=pd.concat(aggregates,ignore_index=True) if aggregates else pd.DataFrame(columns=FIELDS)
    if len(daily):daily=daily.groupby(FIELDS[:4],as_index=False)[FIELDS[4:]].sum()
    return daily,pd.DataFrame(reports)


def aggregate_ravenpack(access,spec,start,stop,ids,clock,active,pipeline):
    """Exact archive-event sufficient statistics on WRDS; no raw news download.

    Group by both economic identity day and first usable exchange session, so weekend and
    after-close records cannot be moved before receipt. Native +/-1 ESS version is B-only.
    DISTINCT includes provider provenance, event index, category and analytics; reprints
    with distinct story IDs are retained. These rows are explicitly aggregates, not events.
    """
    a=WRDSAdapter(access,spec)
    cols=['timestamp_utc','rp_story_id','rp_story_event_index','rp_entity_id','event_sentiment_score',
          'event_similarity_days','rp_source_id','category','relevance','nip','provider_story_id']
    a._validate_columns(cols)
    dates=clock.sessions
    begin=max(0,clock.closes.searchsorted(pd.Timestamp(start,tz='UTC')))
    finish=min(len(dates),clock.closes.searchsorted(pd.Timestamp(stop,tz='UTC'))+2)
    values=[];params={'start':pd.Timestamp(start),'stop':pd.Timestamp(stop)}
    for i in range(begin,finish):
        previous=clock.closes[i-1].tz_localize(None) if i else pd.Timestamp(start)-pd.Timedelta(days=10)
        values.append(f'(%(d{i})s::date,%(p{i})s::timestamp,%(c{i})s::timestamp)')
        params.update({f'd{i}':dates[i].date(),f'p{i}':previous,f'c{i}':clock.closes[i].tz_localize(None)})
    restriction=''
    if ids is not None:restriction=' and rp_entity_id=any(%(ids)s)';params['ids']=list(ids)
    selection=','.join(quoted(c) for c in cols)
    sql=f'''with observations as (select distinct {selection} from {a.table_sql}
       where timestamp_utc >= %(start)s and timestamp_utc < %(stop)s {restriction}),
       sessions(day,previous_close,signal_close) as (values {','.join(values)})
       select {('0' if spec.source=='ravenpack_macro' else 'rp_entity_id')} as rp_entity_id, s.day as signal_date,
       (timestamp_utc at time zone 'UTC' at time zone 'America/New_York')::date as identity_date,
       max(timestamp_utc) as last_observed_receipt, count(*) as total,
       sum(case when event_sentiment_score>0 then 1 else 0 end) as positive,
       sum(case when event_sentiment_score<0 then 1 else 0 end) as negative,
       sum(case when event_sentiment_score is null or event_sentiment_score=0 then 1 else 0 end) as neutral,
       sum(case when event_similarity_days>=1 then sign(event_sentiment_score) else 0 end) as novel_net,
       min(event_sentiment_score) as min_score,max(event_sentiment_score) as max_score
       from observations o join sessions s on o.timestamp_utc>=s.previous_close and o.timestamp_utc<s.signal_close
       group by {('s.day,identity_date' if spec.source=='ravenpack_macro' else 'rp_entity_id,s.day,identity_date')}'''
    g=access.query(sql,params)
    if g.empty:return pd.DataFrame(columns=FIELDS),dict(raw_rows=0,mapped_rows=0,ambiguous=0,unresolved=0,directional_A=0,directional_B=0)
    if (g.min_score.dropna() < -1).any() or (g.max_score.dropna()>1).any():raise ValueError('RP actual scale violates -1..1 assumption')
    # These are derived aggregate identities, not fabricated event records. Source-level
    # admission is unchanged: A excludes all RP scores, B explicitly accepts retrospective
    # annotations. The canonical field policy is checked on an actual receipt observation.
    from .mapping import map_aggregate_intervals
    prepared=map_aggregate_intervals(g,active,spec.source)
    counts=dict(raw_rows=int(g.total.sum()),mapped_rows=0,ambiguous=0,unresolved=0,directional_A=0,directional_B=0)
    rows=[]
    for r in prepared.to_dict('records'):
        cls=r['mapping_classification']
        if cls not in ('successful_unique_mapping','macro_no_permno_required'):
            counts['ambiguous' if cls=='ambiguous_mapping' else 'unresolved']+=int(r['total']);continue
        counts['mapped_rows']+=int(r['total']);macro=spec.source=='ravenpack_macro'
        for version in ('A','B'):
            directional=version=='B' and not macro
            pos=int(r['positive']) if directional else 0;neg=int(r['negative']) if directional else 0
            counts['directional_'+version]+=pos+neg
            rows.append(dict(source=spec.source,permno=-1 if macro else int(r['permno']),date=pd.Timestamp(r['signal_date']),
                version=version,positive=pos,negative=neg,neutral=int(r['total'])-pos-neg,total=int(r['total']),
                novel_net=int(r['novel_net'] or 0) if directional else 0,purchase_count=0,sale_count=0))
    result=pd.DataFrame(rows,columns=FIELDS)
    if len(result):result=result.groupby(FIELDS[:4],as_index=False)[FIELDS[4:]].sum()
    return result,counts
