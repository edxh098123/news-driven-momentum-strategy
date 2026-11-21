"""Profiles use table/column names verified against WRDS catalogs on 2026-11-12.
Every use re-inspects its actual schema. Metadata visibility does not grant access.
"""
from .adapters import SourceSpec


def profiles(year=2023):
    if not 2010<=year<=2025:raise ValueError('Research years 2010..2025 only')
    rp=dict(source_record_id='rp_story_id',source_entity_id='rp_entity_id',event_type='category',
            headline='headline',body_or_summary='event_text',sentiment_raw='event_sentiment_score',
            relevance_raw='relevance',novelty_raw='nip',source_provenance='rp_source_id',
            source_event_index_raw='rp_story_event_index',event_similarity_days_raw='event_similarity_days',
            event_similarity_key_raw='event_similarity_key',related_entity_raw='related_entity',relationship_raw='relationship',
            news_type_raw='news_type',product_key_raw='product_key',provider_story_id_raw='provider_story_id',
            source_name_raw='source_name',entity_type_raw='entity_type')
    rp_time={'event_time_utc':('event_start_date_utc','UTC'), 'vendor_available_at_utc':('timestamp_utc','UTC')}
    return [
      SourceSpec('ravenpack','ravenpack_dj',f'rpa_djpr_equities_{year}','timestamp_utc','rp_story_id','rp_entity_id',rp,rp_time,
         notes='DJPR timestamp_utc documents original RavenPack server receipt; this does not certify historical analytics delivery or revision archive; headline/event_text readable only if actual query succeeds. NIP and similarity days retained raw, not conflated.'),
      SourceSpec('ravenpack_macro','ravenpack_dj',f'rpa_djpr_global_macro_{year}','timestamp_utc','rp_story_id','rp_entity_id',rp,rp_time,layer=('Macro',),
         notes='Macro entities need no PERMNO; same timestamp/revision limitations as equities.'),
      SourceSpec('ciq_keydev','ciq_keydev','wrds_keydev','entereddateutc','keydevid','companyid',
         dict(event_type='eventtype',headline='headline',body_or_summary='situation',source_type='sourcetypename',actor_role_raw='objectroletype',source_effective_from_raw='speffectivedate',source_effective_to_raw='sptodate'),
         {'event_time_utc':('announceddateutc','UTC'),
          'vendor_available_at_utc':('entereddateutc','UTC'),'updated_at_utc':('lastmodifieddateutc','UTC')},
         availability_verified=False,text_revision_verified=False,
         notes='Announcement, entry and modification UTC are distinct raw evidence; first-publication and archive semantics require external certification. No earlier content version is reconstructed. Official CIQ/GVKEY/CCM link knowledge dates still unverified.'),
      SourceSpec('ciq_transcripts','ciq_transcripts','wrds_transcript_detail','transcriptcreationdate_utc','transcriptid','companyid',
         dict(source_event_id='keydevid',headline='headline',transcript_time_raw='transcriptcreationtime_utc',
              collection_type_raw='transcriptcollectiontypename',presentation_type_raw='transcriptpresentationtypename',
              event_type='keydeveventtypename'),{'vendor_available_at_utc':('transcriptcreationdate_utc','UTC')},
         notes='UTC creation header metadata is independent of component text versions. Actual bounded component prefixes are analyzed only as EXPLORATORY until historical text versions are verified.'),
      SourceSpec('sec','wrdssec_all','wrds_forms','fdate','accession','cik',
         dict(event_type='form',report_date_raw='rdate',acceptance_date_raw='secadate',acceptance_time_raw='secatime',publication_date_raw='secpdate'),
         notes='SEC acceptance date/time uses the documented Eastern-clock convention under a CONSERVATIVE policy; exact dissemination latency and WRDS timezone preservation are not independently certified. Original accession text prefixes are analyzed separately. Report period is never release time.'),
      SourceSpec('sec_insiders','wrdssec_insiders','document_info','fdate','accession','issuercik',
         dict(event_type='documenttype',body_or_summary='remarks',acceptance_date_raw='secadate',acceptance_time_raw='secatime'),
         notes='Form4 header; transaction fields in nonderivatives require accession join. Actual disclosure-time timezone and revision evidence incomplete.'),
      SourceSpec('ibes','ibes','detu_epsus','actdats','ticker','ticker',
         dict(estimate_value='value',estimate_currency='curr',fiscal_period='fpedats',measure_raw='measure',
              analyst_raw='analys',estimator_raw='estimator',forecast_period_raw='fpi',share_basis_raw='pdf',
              activation_date_raw='actdats',activation_time_raw='acttims',announcement_date_raw='anndats',announcement_time_raw='anntims',
              review_date_raw='revdats',review_time_raw='revtims'),
         notes='Unadjusted detail avoids using future-adjusted EPS. Activation/announcement/REVIEW date+time retained; REVDATS/REVTIMS are review, not revision. Precise timezone, value version, units and historical consensus remain unverified; activation DATE metadata uses an explicit conservative bound. IBES ticker is historical vendor ID, not current exchange ticker.'),
      SourceSpec('supply_chain','factset_revere_supply_chain','wrds_relationship','start_','id','source_company_id',
         dict(source_company='source_company_id',target_company='target_company_id',relationship_type='rel_type',
              edge_valid_from='start_',edge_valid_to='end_',relation_weight_raw='revenue_percent'),
         notes='start/end effective dates do not prove disclosure time; edge_known_at absent. No current-network backfill or inferred direction.'),
      SourceSpec('macro_calendar','tr_ds_econ','ecodata','announceddate','ecoseriesid','ecoseriesid',
         dict(observed_value_raw='series_value',period_date_raw='perioddate',revision_sequence_raw='changeseq',message_sequence_raw='msgseq'),
         layer=('Macro',),notes='Announceddate is Datastream DATABASE ENTRY DATE per catalog, not economic public release time. No verified expectations/first-vintage archive; no macro surprise.'),
    ]
