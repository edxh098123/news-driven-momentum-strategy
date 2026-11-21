"""Structured event-study extension of existing WRDS News adapters (no text export).

Native observation identity is not automatically an independent economic shock.
"""
import hashlib,json,logging,time
from pathlib import Path
import numpy as np
import pandas as pd
from .history import source_profile,selected_columns
from .adapters import WRDSAdapter,quoted
from .mapping import map_aggregate_intervals
from .pit import next_open_after_day,sec_availability
from .model import canonical_id

EVENT_SCHEMA_VERSION=2

CATEGORIES=['Earnings / Guidance','Operations / Demand / Customers','Financing / Capital Structure','M&A / Restructuring','Litigation / Regulatory','Management / Governance','Insider Transactions','Analyst Revisions','Other / Unclassified']
# Explicit classification of source taxonomy labels only, never a directional lexicon.
CATEGORY_RULES=[(r'earnings|guidance|profit.warning|financial.result|sales.result|revenue.forecast',0),(r'merger|acquisition|takeover|divest|restructur|spin.off',3),(r'litig|lawsuit|regulat|antitrust|investigat|court|legal|settlement|compliance',4),(r'insider|form.4',6),(r'analyst|recommendation|price.target|estimate.revision',7),(r'financ|capital|debt|bond|credit|dividend|buyback|repurchase|equity.offer|stock.offer|loan|bankrupt',2),(r'management|governance|executive|ceo|cfo|director|board|appointment|resign',5),(r'operat|demand|customer|contract|product|production|order|supplier|business|capacity|sales',1)]

def classify(labels):
    s=labels.fillna('').astype(str).str.lower();out=pd.Series(CATEGORIES[-1],index=s.index);assigned=pd.Series(False,index=s.index)
    for pattern,k in CATEGORY_RULES:
        good=s.str.contains(pattern,regex=True)&~assigned;out.loc[good]=CATEGORIES[k];assigned|=good
    return out


def sql_for_block(adapter,source,start,stop,ids):
    p=dict(start=start,stop=stop,ids=ids);sp=adapter.spec;table=adapter.table_sql
    if source=='ravenpack':
        fields=['rp_story_id','rp_story_event_index','rp_entity_id','timestamp_utc','category','type','sub_type','event_sentiment_score','relevance','event_similarity_days','event_similarity_key','rp_source_id']
        adapter._validate_columns(fields)
        # Group ONLY identical native story/entity/event-index identities. No same-day/category merge.
        sql=f'''select rp_entity_id as source_entity_id,rp_story_id as native_id,rp_story_event_index as native_index,
          min(timestamp_utc) as first_seen_at,max(timestamp_utc) as last_seen_at,count(*) as archived_observations,
          case when count(distinct category)=1 then min(category) end as subtype,
          case when count(distinct type)=1 then min(type) end as raw_type,
          min(event_sentiment_score) as ess_min,max(event_sentiment_score) as ess_max,
          count(event_sentiment_score) as ess_present_observations,
          min(relevance) as relevance_min,max(relevance) as relevance_max,
          min(event_similarity_days) as similarity_min,max(event_similarity_days) as similarity_max,
          count(distinct rp_source_id) as source_count_final,
          case when count(distinct event_similarity_key)=1 then min(event_similarity_key) end as similarity_key
          from {table} where timestamp_utc >= %(start)s and timestamp_utc < %(stop)s
          and rp_entity_id=any(%(ids)s) group by rp_entity_id,rp_story_id,rp_story_event_index'''
        return sql,p
    fields=selected_columns(sp)
    if source=='ibes':
        # Forecast observations, NOT automatically verified estimate revisions/surprises.
        fields=list(dict.fromkeys(fields+['value','curr','pdf','fpedats','analys','estimator','fpi','actdats','acttims','anndats','anntims','measure']))
    selection=adapter._validate_columns(fields)
    filters=" and form in ('8-K','8-K/A')" if source=='sec' else (" and documenttype in ('4','4/A')" if source=='sec_insiders' else '')
    return f'select distinct {selection} from {table} where {quoted(sp.date_column)}>=%(start)s and {quoted(sp.date_column)}<%(stop)s and {quoted(sp.entity_column)}=any(%(ids)s){filters} order by {quoted(sp.date_column)},{quoted(sp.id_column)}',p


def canonicalize(raw,source,links,clock):
    """Per-field existing PIT policies, vectorized where the evidence is identical."""
    x=raw.copy();sp=source_profile(source,2023)
    if source=='ravenpack':
        x['first_seen_at']=pd.to_datetime(x.first_seen_at,utc=True);announcement=x.first_seen_at
        available=announcement;precision='second_vendor_receipt_not_first_publication';sub=x.subtype.fillna(x.raw_type)
        ess=x.ess_min.where(x.ess_min.eq(x.ess_max));ess_conflict=x.ess_min.notna()&x.ess_max.notna()&x.ess_min.ne(x.ess_max)
        native=x.native_id.astype(str)+'|'+x.native_index.fillna(-1).astype(str)
        novelty=x.similarity_min.where(x.similarity_min.eq(x.similarity_max))
        relevance=x.relevance_min.where(x.relevance_min.eq(x.relevance_max))
    else:
        x['source_entity_id']=x[sp.entity_column].map(canonical_id)
        first=pd.to_datetime(x[sp.date_column],utc=True,errors='coerce');announcement=first
        if source in ('sec','sec_insiders'):
            pairs=[sec_availability(r,clock) for r in x.to_dict('records')]
            announcement=pd.Series([z[0] for z in pairs],index=x.index);available=pd.Series([z[1] for z in pairs],index=x.index)
            precision='second_acceptance_ET_assumption_conservative_delay'
        elif source=='ciq_keydev':
            announcement=pd.to_datetime(x.announceddateutc,utc=True,errors='coerce')
            anchor=pd.concat([first,announcement],axis=1).max(axis=1)
            available=anchor.map(lambda t:next_open_after_day(t,clock));precision='UTC_entry_day_bound_not_publication'
        elif source=='ciq_transcripts':
            if 'transcriptcreationtime_utc' in x:
                first=pd.to_datetime(x.transcriptcreationdate_utc.astype(str)+' '+x.transcriptcreationtime_utc.astype(str),utc=True,errors='coerce')
            announcement=first;available=first.map(lambda t:next_open_after_day(t,clock));precision='UTC_header_creation_not_text_publication'
        else:
            available=x.actdats.map(lambda d:next_open_after_day(d,clock));precision='activation_date_only_timezone_unverified'
        x['first_seen_at']=first;x['last_seen_at']=first;x['archived_observations']=1;x['ess_present_observations']=0;x['source_count_final']=1
        if source=='ibes':
            identity_fields=['ticker','analys','estimator','fpi','measure','fpedats','anndats','anntims','actdats','acttims','value','curr','pdf']
            native=x[identity_fields].astype(str).agg('|'.join,axis=1);sub=pd.Series('estimate observation; revision direction unverified',index=x.index)
        else:native=x[sp.id_column].astype(str);sub=x.get(sp.fields.get('event_type'),pd.Series('',index=x.index)).astype(str)
        ess=pd.Series(np.nan,index=x.index);ess_conflict=pd.Series(False,index=x.index);novelty=pd.Series(np.nan,index=x.index);relevance=novelty.copy()
        x['native_id']=native;x['native_index']=None;x['similarity_key']=None
    x['first_seen_date']=pd.to_datetime(x.first_seen_at,utc=True).dt.tz_convert('America/New_York').dt.tz_localize(None).dt.normalize()
    if source=='ibes':
        x['first_seen_date']=pd.to_datetime(raw.actdats).dt.tz_localize(None).dt.normalize()
        x['first_seen_at']=pd.Series(pd.NaT,index=x.index,dtype='datetime64[ns, UTC]')
    elif source in ('sec','sec_insiders'):
        x['first_seen_at']=pd.to_datetime(announcement,utc=True)
        x['first_seen_date']=pd.to_datetime(raw.secadate,errors='coerce').dt.tz_localize(None).dt.normalize().fillna(pd.to_datetime(raw.fdate).dt.tz_localize(None).dt.normalize())
    x['identity_date']=x.first_seen_date
    mapped=map_aggregate_intervals(x,links,source,entity_column='source_entity_id')
    # Keep unresolved records in an audit; no current-ticker backfill or first-link selection.
    good=mapped.mapping_classification.eq('successful_unique_mapping')&mapped.permno.notna()
    excluded=mapped.loc[~good,['source_entity_id','identity_date','mapping_classification']].copy()
    selected_index=np.flatnonzero(good.to_numpy());x=mapped.loc[good].copy();original_index=raw.index[selected_index]
    # map_aggregate_intervals resets the index; arrays retain original positional correspondence.
    def picked(v):return np.asarray(v)[selected_index]
    x['source']=source;x['permno']=x.permno.astype('int64')
    x['native_identity']=picked(native);x['event_subtype']=picked(sub)
    x['event_type']=classify(x.event_subtype)
    if source=='sec_insiders':x['event_type']=CATEGORIES[6]
    if source=='ibes':x['event_type']=CATEGORIES[-1] # An estimate observation is not a verified revision.
    x['announcement_timestamp']=pd.to_datetime(picked(announcement),utc=True)
    if source in ('ravenpack','ciq_transcripts','ibes'):x['announcement_timestamp']=pd.Series(pd.NaT,index=x.index,dtype='datetime64[ns, UTC]')
    x['first_available_at']=pd.to_datetime(picked(available),utc=True)
    x['timestamp_precision']=precision
    x['ravenpack_ess']=picked(ess);x['ess_missing']=x.ess_present_observations.eq(0) if source=='ravenpack' else True;x['ess_conflict']=picked(ess_conflict)
    x['relevance']=picked(relevance);x['novelty']=picked(novelty)
    x['direction_evidence']=np.select([x.ravenpack_ess.gt(0),x.ravenpack_ess.lt(0),x.ravenpack_ess.eq(0)],['Positive','Negative','Neutral'],default='Unknown')
    x['direction_source']='UNKNOWN' if source!='ravenpack' else 'archived_ESS_sign_retrospective'
    x['metadata_pit_grade']=np.where(x.first_available_at.notna(),'CONSERVATIVE','EXPLORATORY')
    x['event_type_pit_grade']='CONSERVATIVE' if source in ('sec','sec_insiders') else 'EXPLORATORY'
    x['pit_grade']='EXPLORATORY';x['historical_mapping_status']='historical_interval_only; unique match; known_at_unverified'
    x['coverage_status']='targeted_archive_observation; feed_coverage_unknown'
    x['event_id']=[hashlib.md5(f'{source}|{p}|{n}'.encode()).hexdigest() for p,n in zip(x.permno,x.native_identity)]
    x['event_id_final']=x.event_id;x['cluster_state_asof']='native_identity_only; cross_source_fact_cluster_uncertain'
    x['cluster_uncertain']=True;x['first_source']=source
    x['source_list_asof']=source;x['source_count_asof']=1;x['story_count_asof']=1;x['event_update_count_asof']=0
    # Aggregate future dissemination is explicitly final-only and never an as-of feature.
    x['propagation_state']='First Disclosure candidate; earlier independent disclosure unverified'
    x['material_update_state']='UNIDENTIFIABLE';x['economic_magnitude']=np.nan
    x['permco']=np.nan;x['gvkey']=None;x['company_size']=np.nan;x['industry']=None
    if 'gvkey' in links and links.gvkey.notna().any():
        gl=links.loc[links.source.eq(source)&links.gvkey.notna(),['source_entity_id','permno','valid_from','valid_to','gvkey']].copy()
        if len(gl):
            gl.source_entity_id=gl.source_entity_id.map(canonical_id)
            joined=x[['source_entity_id','permno','identity_date']].reset_index(names='_row').merge(gl,on=['source_entity_id','permno'])
            joined=joined[joined.identity_date.between(joined.valid_from,joined.valid_to)]
            unique=joined.groupby('_row').gvkey.agg(lambda g:str(g.iloc[0]) if g.nunique()==1 else None)
            x['gvkey']=pd.Series(x.index,index=x.index).map(unique)
    x['field_lineage']=json.dumps({'timing':'data.news.pit field_v2','identity':sp.id_column,'mapping':'official historical interval snapshot; no known_at proof','direction':'ESS sign B only; no category sign','type':sp.fields.get('event_type'),'novelty':'event_similarity_days, not NIP','magnitude':'not inferred','asof_counts':'initial native record only; final counts excluded'},sort_keys=True)
    # Do not persist raw text or arbitrary original payloads.
    keep=['event_id','event_id_final','source_entity_id','first_seen_date','permno','permco','gvkey','event_type','event_subtype','first_seen_at','first_available_at','announcement_timestamp','timestamp_precision','first_source','source_list_asof','source_count_asof','story_count_asof','event_update_count_asof','direction_evidence','direction_source','ravenpack_ess','ess_missing','ess_conflict','relevance','novelty','economic_magnitude','company_size','industry','historical_mapping_status','pit_grade','metadata_pit_grade','event_type_pit_grade','coverage_status','native_identity','archived_observations','ess_present_observations','source_count_final','similarity_key','cluster_state_asof','cluster_uncertain','propagation_state','material_update_state','field_lineage']
    return x[keep].reset_index(drop=True),excluded


EVENT_CRSP_FIELDS='permno,permco,dlycaldt,dlyprc,dlyret,dlyretx,dlydelflg,tradingstatusflg,dlyretmissflg,dlyretdurflg,dlyprcflg,dlyprevdt,dlyorddivamt,dlynonorddivamt,dlyfacprc,dlydistretflg,siccd,dlycap'

def read_label_prices(db,start,end,permnos):
    """Only fields required by the shared return-label context, in memory."""
    x=db.query(f'select {EVENT_CRSP_FIELDS} from crsp.dsf_v2 where dlycaldt between %(start)s and %(end)s and permno=any(%(ids)s)',dict(start=str(pd.Timestamp(start).date()),end=str(pd.Timestamp(end).date()),ids=[int(p) for p in permnos]))
    x.dlycaldt=pd.to_datetime(x.dlycaldt)
    if x.duplicated(['permno','dlycaldt']).any():raise ValueError('Duplicate focused CRSP labels')
    return x


class NativeIdentityRegistry:
    """Compact, disk-backed native-ID index, not an event feature or raw-news cache."""
    def __init__(self,path):
        import sqlite3
        self.db=sqlite3.connect(str(path));self.db.execute('pragma journal_mode=WAL');self.db.execute('pragma synchronous=NORMAL');self.db.execute('pragma cache_size=-131072');self.db.execute('pragma mmap_size=2147483648')
        self.db.execute('create table if not exists seen(id blob primary key) without rowid')
        self.db.execute('create temp table if not exists batch(id blob primary key,ordinal integer) without rowid')
    def fresh(self,ids):
        self.db.execute('delete from batch');self.db.executemany('insert or ignore into batch values (?,?)',[(bytes.fromhex(x),i) for i,x in enumerate(ids)])
        return {int(x[0]) for x in self.db.execute('select b.ordinal from batch b left join seen s on b.id=s.id where s.id is null')}
    def publish(self,ids):
        self.db.executemany('insert or ignore into seen values (?)',sorted((bytes.fromhex(x),) for x in ids));self.db.commit()
    def count(self):return int(self.db.execute('select count(*) from seen').fetchone()[0])
    def close(self):self.db.close()
