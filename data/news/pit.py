"""Source/field-specific evidence. Conservative bounds are NOT observed release timestamps."""
import pandas as pd
from pandas.tseries.holiday import USFederalHolidayCalendar
from pandas.tseries.offsets import CustomBusinessDay
from .model import utc, utc_evidence

SOURCES={'ravenpack','ravenpack_macro','ciq_keydev','ciq_transcripts','sec','sec_insiders','ibes','macro_calendar'}
RANK={'STRICT':0,'CONSERVATIVE':1,'EXPLORATORY':2}
EVIDENCE={
 'rp_receipt':'https://www.sec.gov/Archives/edgar/data/19617/000121390023029575/ea152745_424b2.htm',
 'ciq_pit':'https://www.marketplace.spglobal.com/en/datasets/key-developments-(15)',
 'sec_rules':'https://www.sec.gov/files/rules/final/33-8230.htm',
 'sec_operations':'https://www.sec.gov/submit-filings',
 'ibes_review':'WRDS pg_description ibes.detu_epsus: REVDATS=Review Date; REVTIMS=Review Time',
}
SEC_DAY=CustomBusinessDay(calendar=USFederalHolidayCalendar())


def combined(date,time,zone):
    if date is None or pd.isna(date) or time is None or pd.isna(time):return pd.NaT
    return utc(f'{pd.Timestamp(date).date()} {time}',zone)


def next_open_after_day(value,clock):
    if value is None or pd.isna(value):return pd.NaT
    t=pd.Timestamp(value)
    day=t.tz_convert('America/New_York').date() if t.tzinfo else t.date()
    i=clock.sessions.searchsorted(pd.Timestamp(day),side='right')
    return clock.opens[i] if i<len(clock.opens) else pd.NaT


def sec_availability(raw,clock):
    """SEC acceptance is Eastern; filing date != public dissemination instant.

    Scope: existing 3/4/5 late-night exception (effective since 2003); other forms
    conservatively follow regular next-business-day after 17:30. Publication DATE,
    if later, delays the bound. Wait until the next XNYS open AFTER that whole day.
    This overdelay is an explicitly labeled policy, never a fabricated release time.
    """
    accepted=combined(raw.get('secadate'),raw.get('secatime'),'America/New_York')
    if pd.isna(accepted):return accepted,pd.NaT,None,'acceptance_date_or_time_missing'
    local=accepted.tz_convert('America/New_York');form=str(raw.get('form') or raw.get('documenttype') or '')
    day=local.tz_localize(None).normalize();exception=form.removesuffix('/A') in ('3','4','5')
    late=local.time()>pd.Timestamp('17:30').time()
    reported=raw.get('secpdate')
    cache=getattr(clock,'_sec_bound_cache',None)
    if cache is None:cache={};clock._sec_bound_cache=cache
    key=(day,bool(late and not exception),str(reported))
    if key in cache:
        day,bound=cache[key]
    else:
        if not SEC_DAY.is_on_offset(day):day=SEC_DAY.rollforward(day)
        elif late and not exception:day=day+SEC_DAY
        if reported is not None and pd.notna(reported):day=max(day,pd.Timestamp(reported).normalize())
        bound=next_open_after_day(day,clock)
        cache[key]=(day,bound)
    return accepted,bound,str(day.date()),'SEC_disclosure_day_then_next_XNYS_open; conservative_not_observed_latency'


def _field(level,time,reason,evidence=None):
    return {'level':level,'usable_at':time,'reason':reason,'evidence':evidence}


def assess_row(row,clock,cutoff):
    source=row['source'];raw=row.get('raw_fields') or {};publication=pd.NaT;vendor=pd.NaT;version=pd.NaT;bound=pd.NaT
    metadata_level='EXPLORATORY';metadata_reason='source_availability_unverified';assumptions=[];conditions={}
    content_reason='historical_content_version_not_proven';numeric_reason=content_reason;content_level='EXPLORATORY';numeric_level='EXPLORATORY'
    docday=None;accepted=pd.NaT
    if source.startswith('ravenpack'):
        vendor=utc(raw.get('timestamp_utc'),'UTC');bound=vendor
        metadata_level='CONSERVATIVE' if pd.notna(vendor) else 'EXPLORATORY'
        metadata_reason='receipt_clock_verified; historical_entity_and_archive_partition_membership_not_certified'
        reference=EVIDENCE['rp_receipt']
        conditions['analytics_version_unverified']=True
        conditions['archive_entity_partition_version_unverified']=True
    elif source=='ciq_keydev':
        publication=utc(raw.get('announceddateutc'),'UTC')  # Announcement, NOT asserted first public disclosure.
        vendor=utc(raw.get('entereddateutc'),'UTC');version=utc(raw.get('lastmodifieddateutc'),'UTC')
        # An old announced date can be BACKFILLED years later. Never align before entry.
        anchor=max([t for t in (vendor,publication) if pd.notna(t)],default=pd.NaT)
        bound=next_open_after_day(anchor,clock)
        metadata_level='CONSERVATIVE' if pd.notna(vendor) else 'EXPLORATORY'
        metadata_reason='entry_timestamp_metadata_only; announced date is not availability'
        assumptions.append('CIQ_entry_day_completed_before_next_XNYS_open')
        reference=EVIDENCE['ciq_pit']
        conditions['first_public_disclosure_instant_not_proven']=True
        conditions['sp_validity_semantics_unverified']=True
        conditions['sp_timezone_unverified']=True
        conditions['current_text_modified_after_cutoff']=pd.notna(version) and version>cutoff
    elif source in ('sec','sec_insiders'):
        accepted,bound,docday,rule=sec_availability(raw,clock)
        version=accepted  # For original-accession content ONLY; rendition remains a conservative assumption.
        metadata_level='CONSERVATIVE' if pd.notna(bound) else 'EXPLORATORY'
        metadata_reason=rule
        conditions['wrds_acceptance_timezone_preservation_not_independently_certified']=True
        assumptions.extend([rule,'original_accession_content_immutable; WRDS_rendition_not_certified'])
        reference=EVIDENCE['sec_rules']
        if row.get('text_original_accession')==row.get('source_record_id') or source=='sec_insiders':content_level='CONSERVATIVE'
        content_reason='original_accession_prefix_or_remarks; current_rendition_not_STRICT'
        if source=='sec_insiders' and pd.notna(row.get('transactions_complete')) and bool(row.get('transactions_complete')):
            numeric_level='CONSERVATIVE';numeric_reason='original_accession_transactions; no share/float denominator invented'
    elif source=='ibes':
        # The catalog proves ACTDATS/ACTTIMS activation and REVDATS/REVTIMS REVIEW.
        date=raw.get('actdats');bound=next_open_after_day(date,clock)
        metadata_level='CONSERVATIVE' if pd.notna(date) else 'EXPLORATORY'
        metadata_reason='US_detail_activation_DATE_only; no guess of precise activation timezone'
        assumptions.append('US_activation_calendar_date_completed_before_next_XNYS_open')
        reference=EVIDENCE['ibes_review']
        conditions.update(activation_timezone_unverified=True,estimate_units_unverified=True,estimate_version_unverified=True)
    elif source=='ciq_transcripts':
        vendor=combined(raw.get('transcriptcreationdate_utc'),raw.get('transcriptcreationtime_utc'),'UTC')
        if pd.isna(vendor):vendor=utc(raw.get('transcriptcreationdateutc'),'UTC')
        bound=next_open_after_day(vendor,clock)
        metadata_level='CONSERVATIVE' if pd.notna(vendor) else 'EXPLORATORY'
        metadata_reason='header_creation_metadata_only; not transcript text publication'
        assumptions.append('header_creation_day_completed_before_next_XNYS_open')
        reference='WRDS ciq_transcripts.wrds_transcript_detail catalog UTC creation fields'
        conditions['transcript_component_version_unverified']=True
    else:reference='source_catalog_only'
    if source=='sec' and row.get('sec_acceptance_clock_consistent') is False:
        conditions['sec_acceptance_clock_disagreement']=True
        bound=pd.NaT;metadata_level='EXPLORATORY';content_level='EXPLORATORY'
        metadata_reason='WRDS_acceptance_clocks_disagree; no historical alignment'
    macro=row.get('mapping_classification')=='macro_no_permno_required'
    mapping=row.get('mapping_classification',row.get('mapping_status'))
    mapping_evidence=row.get('historical_mapping_evidence') or {}
    mapping_level='STRICT' if macro or row.get('mapping_status')=='mapped_pit' else (
        'CONSERVATIVE' if mapping=='successful_unique_mapping' else 'EXPLORATORY')
    reasons=[]
    if pd.isna(bound):reasons.append('trading_usable_time_unknown')
    elif bound>cutoff:reasons.append('not_available_by_cutoff')
    if mapping_level=='EXPLORATORY':reasons.append('mapping_not_unique_or_unresolved')
    elif mapping_level=='CONSERVATIVE':reasons.append('mapping_known_at_unverified')
    if metadata_level!='STRICT':reasons.append('metadata_requires_conservative_policy' if metadata_level=='CONSERVATIVE' else 'metadata_time_unverified')
    conditions.update(publication_instant_unknown=pd.isna(publication),vendor_time_unknown=pd.isna(vendor),
                      content_version_unverified=content_level=='EXPLORATORY',
                      historical_mapping_not_strict=mapping_level!='STRICT',
                      trading_usable_time_unknown=pd.isna(bound),not_available_by_cutoff=pd.notna(bound) and bound>cutoff)
    level=max((metadata_level,mapping_level),key=lambda k:RANK[k])
    if pd.isna(bound) or bound>cutoff:level='EXPLORATORY'
    # Unknown content never downgrades independent, documented metadata into zero usable fields.
    fields={
      'vendor_receipt_clock':_field('STRICT' if source.startswith('ravenpack') and pd.notna(vendor) else 'EXPLORATORY',vendor if source.startswith('ravenpack') else pd.NaT,'original_receipt_clock_only_not_analytics_delivery',reference),
      'event_metadata':_field(metadata_level,bound,metadata_reason,reference),
      'historical_mapping':_field(mapping_level,bound,mapping,mapping_evidence),
      'sentiment_raw':_field('EXPLORATORY',pd.NaT,'historical_analytics_version_unverified',reference),
      'relevance_raw':_field('EXPLORATORY',pd.NaT,'historical_analytics_version_unverified',reference),
      'novelty_raw':_field('EXPLORATORY',pd.NaT,'historical_analytics_version_unverified',reference),
      'semantic_text':_field(content_level,bound if content_level!='EXPLORATORY' else pd.NaT,content_reason,reference),
      'structured_numeric':_field(numeric_level,bound if numeric_level!='EXPLORATORY' else pd.NaT,numeric_reason,reference),
      'event_type':_field('CONSERVATIVE' if source in ('sec','sec_insiders') else 'EXPLORATORY',
                        bound if source in ('sec','sec_insiders') else pd.NaT,'form_type_original_accession_only' if source in ('sec','sec_insiders') else 'classification_version_unverified',reference)}
    return dict(publication_time=publication,vendor_received_or_entered_time=vendor,content_version_time=version,
       acceptance_time=accepted,sec_disclosure_date_bound=docday,trading_usable_time=bound,
       pit_evidence_level=level,pit_exclusion_reason=tuple(reasons),field_pit=fields,
       pit_conditions=conditions,conservative_assumptions=tuple(assumptions),
       usable_field_groups=tuple(k for k,v in fields.items() if v['level']!='EXPLORATORY' and k!='historical_mapping'),
       pit_policy_version='field_v2',metadata_observation_key=row.get('source_record_id'))


def attach_pit(events,clock,cutoff):
    out=events.copy()
    results={i:assess_row(r,clock,cutoff) for i,r in zip(out.index,out.to_dict('records')) if r['source'] in SOURCES}
    if not results:return out
    # Build evidence and alignment columns once per batch, retaining identical source policy.
    calculated=pd.DataFrame.from_dict(results,orient='index').reindex(out.index)
    for c in calculated:out[c]=calculated[c]
    out['trading_usable_time']=pd.to_datetime(out.trading_usable_time,utc=True,errors='coerce')
    out['quality_flags']=[tuple(results[i]['pit_exclusion_reason']) if i in results else () for i in out.index]
    out['availability_evidence']='field_level_v2_partial_evidence'
    out['quality_flag_scope']='STRICT_qualification_not_whole_event_deletion'
    aligned=pd.DataFrame([clock.align(t) for t in out.trading_usable_time],index=out.index)
    for c in aligned:out[c]=aligned[c]
    eligible=out.pit_evidence_level.ne('EXPLORATORY') & out.trading_usable_time.notna() & (out.trading_usable_time<=cutoff)
    out['pit_eligible']=eligible & out.pit_evidence_level.eq('STRICT')
    out['strict_eligible']=out.pit_eligible
    out['latest_version_asof']=eligible
    return out


def project_tier(events,level):
    """Expose only certified groups; raw unknown text is not carried into strict views."""
    result=events[events.pit_evidence_level.eq(level)].copy()
    for i,row in result.iterrows():
        for group,cols in {'semantic_text':['headline','body_or_summary','semantic_text','semantic_segments'],
           'structured_numeric':['structured_numeric'], 'sentiment_raw':['sentiment_raw'],
           'relevance_raw':['relevance_raw'],'novelty_raw':['novelty_raw'],'event_type':['event_type','economic_themes']}.items():
            evidence=row.field_pit[group]
            if RANK[evidence['level']]>RANK[level]:
                for c in cols:
                    if c in result:result.at[i,c]=None
    # A projection is a field whitelist, not a raw event with an overall STRICT sticker.
    keep=['source','source_record_id','source_entity_id','permno','event_uid','publication_time',
          'vendor_received_or_entered_time','content_version_time','trading_usable_time','signal_session',
          'session_label','earliest_execution_session','mapping_classification','historical_mapping_evidence',
          'pit_evidence_level','pit_exclusion_reason','field_pit','conservative_assumptions',
          'headline','body_or_summary','semantic_text','structured_numeric','sentiment_raw','relevance_raw','novelty_raw','event_type']
    return result[[c for c in keep if c in result]]


def fields_asof(events,asof,level='STRICT',field_group='event_metadata'):
    """Snapshot a specified field group, not an unsafe current-text whole-row snapshot."""
    cutoff=pd.Timestamp(asof)
    if cutoff.tzinfo is None or cutoff>pd.Timestamp('2025-12-31 23:59:59.999999',tz='UTC'):
        raise ValueError('Require aware cutoff no later than 2025')
    if level not in ('STRICT','CONSERVATIVE'):raise ValueError('EXPLORATORY has no historical snapshot guarantee')
    keep=[]
    for i,row in events.iterrows():
        proof=(row.get('field_pit') or {}).get(field_group)
        mapping=(row.get('field_pit') or {}).get('historical_mapping',{})
        if not proof or RANK.get(proof['level'],2)>RANK[level] or RANK.get(mapping.get('level'),2)>RANK[level]:continue
        t=proof['usable_at']
        if pd.notna(t) and t<=cutoff:keep.append(i)
    result=events.loc[keep].copy()
    if result.empty:return result
    result=result.sort_values(['trading_usable_time','event_uid']).drop_duplicates(['source','source_record_id','source_entity_id','permno'],keep='last')
    result['pit_evidence_level']=level
    return project_tier(result,level)
