"""Historical interval links, explicit multi-security relations and disclosure times."""
import pandas as pd
from data.collect import link_entities
from .model import utc_evidence

LINK_COLUMNS = ['source', 'source_entity_id', 'permno', 'valid_from', 'valid_to', 'link_known_at', 'role', 'evidence']


def ravenpack_links(access, start, end):
    """Reuse existing historical CUSIP/name/member intersection, without inventing known-at."""
    # A UTC window's first hours can belong to the preceding New York date.
    link_start=str((pd.Timestamp(start)-pd.Timedelta(days=1)).date())
    members = access.membership(link_start, end)
    names = access.names(link_start, end)
    mappings = access.mappings(link_start, end, names.cusip.dropna().str[:8].unique().tolist())
    links = link_entities(names, mappings, members, link_start, end).rename(columns={'rp_entity_id':'source_entity_id', 'begin':'valid_from','end':'valid_to'})
    links['source'] = 'ravenpack'
    links['link_known_at'] = pd.NaT  # Range validity is not historical publication evidence.
    links['role'] = 'unresolved'
    links['evidence'] = 'official RP historical CUSIP + CRSP stocknames + historical membership; knowledge_date_unverified'
    links['official_historical_link']=True
    return links[LINK_COLUMNS+['official_historical_link']], members


def map_events(events, links):
    rows = []
    # Reuse interval indexes within a streamed batch instead of scanning every source link
    # for every news row. Identity and known-at decisions below remain unchanged.
    resolved={}
    indexed={key:g.copy() for key,g in links.assign(source_entity_id=links.source_entity_id.astype(str)).groupby(['source','source_entity_id'])} if len(links) else {}
    for event in events.to_dict('records'):
        time = event.get('available_at_utc')
        production=event['source'] in ('ravenpack','ravenpack_macro','ciq_keydev','ciq_transcripts','sec','sec_insiders','ibes','macro_calendar')
        is_macro='Macro' in (event.get('information_layers') or ()) and 'Firm-Specific' not in (event.get('information_layers') or ())
        if production and is_macro:
            row=dict(event);row.update(permno=None,mapping_status='macro_no_permno_required',mapping_classification='macro_no_permno_required',
               historical_mapping_evidence={'required':False,'reason':'macro_document_has_no_natural_single_security'})
            rows.append(row);continue
        interval_time=time
        basis='confirmed_availability'
        if pd.isna(interval_time):
            basis='candidate_vendor_or_event_date_for_interval_audit_only'
            interval_time=next((event.get(c) for c in ('vendor_available_at_utc','first_published_at_utc','event_time_utc','mapping_date_raw') if pd.notna(event.get(c))),pd.NaT)
        candidates = indexed.get((event['source'],str(event.get('source_entity_id'))),links.iloc[:0])
        stamp=pd.Timestamp(interval_time) if pd.notna(interval_time) else pd.NaT
        date=(stamp.tz_convert('America/New_York').tz_localize(None).normalize() if stamp.tzinfo else stamp.normalize()) if pd.notna(stamp) else pd.NaT
        cache_key=(event['source'],str(event.get('source_entity_id')),date)
        if cache_key in resolved:
            candidates,link_records,unique=resolved[cache_key]
        else:
            if len(candidates) and pd.notna(date):
                candidates=candidates[(pd.to_datetime(candidates.valid_from)<=date)&(pd.to_datetime(candidates.valid_to).fillna(pd.Timestamp('2262-01-01'))>=date)]
            else:candidates=candidates.iloc[:0]
            link_records=candidates.drop_duplicates(['permno','role']).to_dict('records')
            unique=candidates.permno.nunique()==1
            resolved[cache_key]=(candidates,link_records,unique)
        if candidates.empty:
            row = dict(event);row['permno']=None;row['mapping_status']='mapping_unresolved'
            row['mapping_classification']='mapping_unresolved';row['mapping_failure_reason']='no_official_link_effective_at_source_date'
            row['historical_mapping_evidence']={'unique':False,'known_at_proven':False}
            rows.append(row);continue
        for link in link_records:
            known = utc_evidence(link.get('link_known_at'))
            row = dict(event);row.update(permno=link['permno'], mapping_status='mapped_pit' if pd.notna(known) and pd.notna(time) and known<=time else 'historical_interval_only',
                                          mapping_evidence=link.get('evidence'), mapping_role=link['role'],mapping_temporal_basis=basis,
                                          link_known_at=known, affected_security=link['permno'])
            official=bool(link.get('official_historical_link',False)) or str(link.get('evidence','')).startswith('official')
            classification=('ambiguous_mapping' if not unique else ('successful_unique_mapping' if official else 'historical_interval_only'))
            row['mapping_classification']=classification
            row['historical_mapping_evidence']={'unique':bool(unique),'official_interval':official,'known_at_proven':pd.notna(known) and pd.notna(time) and known<=time,'evidence':link.get('evidence'),'link_quality_raw':link.get('score'),'ccm_linktype':link.get('linktype')}
            row['mapping_failure_reason']=None if unique else 'multiple_active_PERMNOs; no first-link selection'
            if production:row['mapping_status']=classification
            row['multi_security_event']=candidates.permno.nunique()>1
            rows.append(row)
    return pd.DataFrame(rows) if rows else events.assign(permno=pd.Series(dtype='Int64'),mapping_status=pd.Series(dtype=str))


def cross_firm_edges(events, edges, asof):
    columns=['event_uid','source_company','target_company','relationship_type','edge_valid_from','edge_valid_to',
             'edge_known_at','event_type','direction_sign','sign_basis','relation_weight_raw','edge_status']
    rows=[];cutoff=pd.Timestamp(asof)
    for event in events.to_dict('records'):
        t=event.get('available_at_utc')
        for edge in edges[edges.source_company.astype(str).eq(str(event.get('actor')))].to_dict('records') if len(edges) else []:
            row={k:edge.get(k) for k in columns};row.update(event_uid=event['event_uid'],event_type=event.get('event_type'))
            known=utc_evidence(edge.get('edge_known_at'));left=pd.to_datetime(edge.get('edge_valid_from'),utc=True,errors='coerce');right=pd.to_datetime(edge.get('edge_valid_to'),utc=True,errors='coerce')
            valid=pd.notna(t) and pd.notna(known) and known<=t<=cutoff and pd.notna(left) and left<=t and (pd.isna(right) or t<=right)
            row['edge_status']='usable' if valid else 'not_known_or_not_effective'
            # Direction requires event-specific evidence, never infer it from supplier/competitor alone.
            if edge.get('sign_event_type')!=event.get('event_type') or not edge.get('sign_basis'):
                row['direction_sign']='unknown';row['sign_basis']='no_event_specific_direction_evidence'
            elif edge.get('direction_sign') not in (-1,1):row['direction_sign']='unknown'
            rows.append(row)
    return pd.DataFrame(rows,columns=columns)


def get_entity_links_asof(links, cutoff, require_known=True):
    t=pd.Timestamp(cutoff)
    if t.tzinfo is None or t>pd.Timestamp('2025-12-31 23:59:59.999999',tz='UTC'):raise ValueError('Require explicit timezone and asof no later than 2025')
    day=t.tz_convert('America/New_York').tz_localize(None).normalize()
    eligible=(pd.to_datetime(links.valid_from)<=day)&(pd.to_datetime(links.valid_to).fillna(pd.Timestamp('2262-01-01'))>=day)
    if require_known:
        known=pd.to_datetime(links.link_known_at.map(utc_evidence),utc=True,errors='coerce');eligible&=known.notna()&(known<=t)
    return links[eligible].copy()


def official_entity_links(access,source,identifiers,start,end):
    """Catalog-check the actual official historical link chain; knowledge dates remain unknown.

    Supports CIQ company->GVKEY->CCM, SEC CIK->GVKEY->CCM and IBES historical identifier.
    Does not use current exchange tickers or assume effective date is disclosure date.
    """
    from .adapters import SourceSpec,WRDSAdapter,quoted
    from .model import canonical_id
    if not identifiers:return pd.DataFrame(columns=LINK_COLUMNS)
    def read(schema,table,cols,key,ids):
        spec=SourceSpec('official_link',schema,table,cols[0],key)
        adapter=WRDSAdapter(access,spec);selection=adapter._validate_columns(cols)
        return access.query(f'select {selection} from {adapter.table_sql} where {quoted(key)}=any(%(ids)s)',{'ids':list(ids)})
    if source=='ibes':
        x=read('wrdsapps_link_crsp_ibes','ibcrsphist',['ticker','permno','sdate','edate','score'],'ticker',identifiers)
        x=x.rename(columns={'ticker':'source_entity_id','sdate':'valid_from','edate':'valid_to'})
        x['evidence']='official ibcrsphist; original score retained in returned source metadata; known_at unverified'
    else:
        if source in ('ciq_keydev','ciq_transcripts'):
            a=read('ciq_common','wrds_gvkey',['companyid','gvkey','startdate','enddate'],'companyid',[int(float(k)) for k in identifiers])
            a=a.rename(columns={'companyid':'source_entity_id','startdate':'a_start','enddate':'a_end'})
        elif source in ('sec','sec_insiders'):
            a=read('wrdssec_common','wciklink_gvkey',['cik','gvkey','link_start_date','link_end_date'],'cik',identifiers)
            a=a.rename(columns={'cik':'source_entity_id','link_start_date':'a_start','link_end_date':'a_end'})
        else:raise ValueError('No verified official entity-link adapter for source')
        a=a[a.gvkey.notna()].copy()
        if a.empty:return pd.DataFrame(columns=LINK_COLUMNS)
        b=read('crsp_a_ccm','ccmxpf_lnkhist',['gvkey','lpermno','linkdt','linkenddt','linktype','linkprim'],'gvkey',a.gvkey.unique().tolist())
        # Unverified link types are retained as audit metadata, never promoted to known-at links.
        x=a.merge(b,on='gvkey');x=x.rename(columns={'lpermno':'permno'})
        x['valid_from']=pd.concat([pd.to_datetime(x.a_start),pd.to_datetime(x.linkdt)],axis=1).max(axis=1)
        x['valid_to']=pd.concat([pd.to_datetime(x.a_end).fillna(pd.Timestamp(end)),pd.to_datetime(x.linkenddt).fillna(pd.Timestamp(end))],axis=1).min(axis=1)
        x=x[x.permno.notna()];x['evidence']='official company/GVKEY + CCM interval intersection; knowledge dates unverified'
    x['valid_from']=pd.to_datetime(x.valid_from).clip(lower=pd.Timestamp(start)-pd.Timedelta(days=1));x['valid_to']=pd.to_datetime(x.valid_to).fillna(pd.Timestamp(end)).clip(upper=pd.Timestamp(end))
    x=x[x.valid_from<=x.valid_to];x['source']=source;x['source_entity_id']=x.source_entity_id.map(canonical_id)
    x['link_known_at']=pd.NaT;x['role']='unresolved'
    return x  # Preserve link score/type fields and all multiple-security relations.


def target_universe_links(access,start,end):
    """Reverse official historical links from PIT S&P members, not arbitrary news rows."""
    from .adapters import SourceSpec,WRDSAdapter,quoted
    from .model import canonical_id
    members=access.membership(start,end);permnos=members.permno.dropna().astype(int).unique().tolist()
    def read(schema,table,cols,key,ids,left,right):
        if not ids:return pd.DataFrame(columns=cols)
        a=WRDSAdapter(access,SourceSpec('target_links',schema,table,left,key));selection=a._validate_columns(cols)
        return access.query(f'select {selection} from {a.table_sql} where {quoted(key)}=any(%(ids)s) '
             f'and {quoted(left)}<=%(end)s and ({quoted(right)} is null or {quoted(right)}>=%(start)s)',
             {'ids':ids,'start':str((pd.Timestamp(start)-pd.Timedelta(days=1)).date()),'end':end})
    ccm=read('crsp_a_ccm','ccmxpf_lnkhist',['gvkey','lpermno','linkdt','linkenddt','linktype','linkprim'],
              'lpermno',permnos,'linkdt','linkenddt').dropna(subset=['gvkey','lpermno'])
    ccm=ccm[ccm.linktype.isin(['LC','LU'])].copy()  # Verified/security-linked types only; retain class ambiguity.
    ccm=ccm.rename(columns={'lpermno':'permno','linkdt':'ccm_start','linkenddt':'ccm_end'})
    rows=[];diagnostics=[]
    def finish(frame,source,entity,left,right,extra='official historical intervals; knowledge timestamp not supplied'):
        x=frame.copy();x['source']=source;x['source_entity_id']=x[entity].map(canonical_id)
        x['valid_from']=pd.to_datetime(x[left]);x['valid_to']=pd.to_datetime(x[right]).fillna(pd.Timestamp('2262-01-01'))
        x['link_known_at']=pd.NaT;x['role']='unresolved';x['evidence']=extra
        x['official_historical_link']=True;x=x[x.valid_from<=x.valid_to]
        return x
    # Existing RP mapping wrapper retains historical stock names and member intersection.
    try:
        names=access.names(str((pd.Timestamp(start)-pd.Timedelta(days=1)).date()),end)
        rp=access.mappings(str((pd.Timestamp(start)-pd.Timedelta(days=1)).date()),end,names.cusip.dropna().str[:8].unique().tolist())
        r=link_entities(names,rp,members,str((pd.Timestamp(start)-pd.Timedelta(days=1)).date()),end)
        rows.append(finish(r,'ravenpack','rp_entity_id','begin','end','official RP historical CUSIP + CRSP historical stocknames + PIT membership'))
    except Exception as exc:diagnostics.append({'source':'ravenpack','error_type':type(exc).__name__})
    def chain(a,source,entity,left,right):
        x=a.merge(ccm,on='gvkey')
        x['joined_start']=pd.concat([pd.to_datetime(x[left]),pd.to_datetime(x.ccm_start)],axis=1).max(axis=1)
        x['joined_end']=pd.concat([pd.to_datetime(x[right]).fillna(pd.Timestamp('2262-01-01')),pd.to_datetime(x.ccm_end).fillna(pd.Timestamp('2262-01-01'))],axis=1).min(axis=1)
        return finish(x,source,entity,'joined_start','joined_end')
    gvkeys=ccm.gvkey.dropna().unique().tolist()
    try:
        a=read('ciq_common','wrds_gvkey',['companyid','gvkey','startdate','enddate','primaryflag'],'gvkey',gvkeys,'startdate','enddate')
        ciq=chain(a,'ciq_keydev','companyid','startdate','enddate');rows.append(ciq)
        transcript=ciq.copy();transcript['source']='ciq_transcripts';rows.append(transcript)
    except Exception as exc:diagnostics.append({'source':'ciq_keydev','error_type':type(exc).__name__})
    try:
        a=read('wrdssec_common','wciklink_gvkey',['cik','gvkey','link_start_date','link_end_date'],'gvkey',gvkeys,'link_start_date','link_end_date')
        sec=chain(a,'sec','cik','link_start_date','link_end_date');rows.append(sec)
        insiders=sec.copy();insiders['source']='sec_insiders';rows.append(insiders)
    except Exception as exc:diagnostics.append({'source':'sec','error_type':type(exc).__name__})
    try:
        a=read('wrdsapps_link_crsp_ibes','ibcrsphist',['ticker','permno','sdate','edate','score'],'permno',permnos,'sdate','edate')
        rows.append(finish(a,'ibes','ticker','sdate','edate'))
    except Exception as exc:diagnostics.append({'source':'ibes','error_type':type(exc).__name__})
    links=pd.concat(rows,ignore_index=True) if rows else pd.DataFrame(columns=LINK_COLUMNS)
    if len(links):
        links=links.merge(members[['permno','mbrstartdt','mbrenddt']],on='permno')
        links['valid_from']=pd.concat([pd.to_datetime(links.valid_from),pd.to_datetime(links.mbrstartdt)],axis=1).max(axis=1)
        links['valid_to']=pd.concat([pd.to_datetime(links.valid_to),pd.to_datetime(links.mbrenddt)],axis=1).min(axis=1)
        links=links[links.valid_from<=links.valid_to].drop_duplicates(['source','source_entity_id','permno','valid_from','valid_to'])
    return members,links,diagnostics


def map_aggregate_intervals(statistics,links,source,entity_column="rp_entity_id"):
    """Vectorized effective identity for source/session aggregate sufficient statistics.

    Excludes ambiguous groups in full, preserving their counts in the returned audit.
    This confers interval identity only, never historical known-at/PIT certification.
    """
    from .model import canonical_id
    g=statistics.copy().reset_index(drop=True);g['_group']=range(len(g))
    if source=='ravenpack_macro':
        g['permno']=-1;g['mapping_classification']='macro_no_permno_required';return g
    g['source_entity_id']=g[entity_column].map(canonical_id)
    subset=links[links.source.eq(source)][['source_entity_id','permno','valid_from','valid_to']].copy()
    subset['source_entity_id']=subset.source_entity_id.map(canonical_id)
    merged=g.merge(subset,on='source_entity_id',how='left')
    day=pd.to_datetime(merged.identity_date)
    valid=merged[(day>=pd.to_datetime(merged.valid_from))&(day<=pd.to_datetime(merged.valid_to))]
    n=valid.groupby('_group').permno.nunique();unique=valid[valid._group.isin(n[n==1].index)].drop_duplicates('_group')
    g['permno']=g._group.map(unique.set_index('_group').permno)
    g['mapping_classification']=g._group.map(n).map(lambda n:'successful_unique_mapping' if n==1 else ('ambiguous_mapping' if pd.notna(n) and n>1 else 'mapping_unresolved'))
    return g
