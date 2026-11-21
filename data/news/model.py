"""Lossless source normalization and explicit availability/version evidence."""
import hashlib
import json
import pandas as pd

TIME_COLUMNS = ('event_time_utc', 'first_published_at_utc', 'vendor_available_at_utc', 'updated_at_utc')
STANDARD_COLUMNS = ('source', 'source_record_id', 'source_event_id', 'source_entity_id', 'source_security_id',
 'permno', 'event_type', *TIME_COLUMNS, 'available_at_utc', 'record_version', 'session_label', 'headline',
 'body_or_summary', 'sentiment_raw', 'relevance_raw', 'novelty_raw', 'source_type', 'mapping_status',
 'coverage_status', 'quality_flags', 'provenance')


def stable_hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str, ensure_ascii=False).encode()).hexdigest()


def utc(value, timezone):
    if pd.isna(value) or not timezone: return pd.NaT
    stamp = pd.Timestamp(value)
    if stamp.tzinfo is None:
        stamp = stamp.tz_localize(timezone, ambiguous='NaT', nonexistent='NaT')
    return stamp.tz_convert('UTC') if pd.notna(stamp) else pd.NaT


def utc_evidence(value):
    if value is None or pd.isna(value): return pd.NaT
    t=pd.Timestamp(value)
    return t.tz_convert('UTC') if t.tzinfo is not None else pd.NaT


def canonical_id(value):
    if value is None or pd.isna(value): return None
    if isinstance(value, (float, int)) and float(value).is_integer(): return str(int(value))
    return str(value)


def normalize(frame, spec):
    rows = []
    for raw in frame.to_dict('records'):
        raw={k:None if pd.isna(v) else v for k,v in raw.items()}
        row = {k: None for k in STANDARD_COLUMNS}
        row.update(source=spec.source, source_record_id=canonical_id(raw.get(spec.id_column)),
                   source_event_id=canonical_id(raw.get(spec.id_column)),
                   source_entity_id=canonical_id(raw.get(spec.entity_column)) if spec.entity_column else None,
                   source_type='unresolved', mapping_status='mapping_unresolved', coverage_status='observed_record',
                   information_layers=spec.layer, mentioned_entities=(), actor=None, propagation='self', quality_flags=[])
        for target, column in spec.fields.items(): row[target] = raw.get(column)
        if 'rp_story_event_index' in raw:
            row['source_event_id'] = f"{raw.get('rp_story_id')}:{raw.get('rp_story_event_index')}"
        if spec.source=='ibes':
            row['source_event_id']=stable_hash([raw.get(k) for k in ('ticker','estimator','analys','fpedats','measure','fpi','anndats','anntims')])
            row['source_record_id']=stable_hash([row['source_event_id'],raw.get('actdats'),raw.get('acttims'),raw.get('revdats'),raw.get('revtims')])
        elif spec.source=='macro_calendar':
            row['source_event_id']=stable_hash([raw.get('ecoseriesid'),raw.get('perioddate')])
            row['source_record_id']=stable_hash([row['source_event_id'],raw.get('changeseq'),raw.get('msgseq')])
        for key in TIME_COLUMNS:
            value, zone = spec.time_fields.get(key, (None, None))
            row[key + '_raw'] = raw.get(value) if value else None
            row[key + '_original_timezone'] = zone
            row[key] = utc(raw.get(value), zone) if value else pd.NaT
        # Event time is never substituted for the first publicly/vendor available time.
        times = [row[c] for c in ('first_published_at_utc', 'vendor_available_at_utc', 'updated_at_utc') if pd.notna(row[c])]
        row['available_at_utc'] = max(times) if times and spec.availability_verified else pd.NaT
        row['availability_evidence'] = 'verified_source_fields' if spec.availability_verified else 'semantics_unverified'
        row['version_safe'] = bool(spec.text_revision_verified and (pd.notna(row['updated_at_utc']) or not (row.get('body_or_summary') or row.get('headline'))))
        row['record_version'] = str(row['updated_at_utc']) if pd.notna(row['updated_at_utc']) else None
        row['raw_text'] = {'headline': row.get('headline'), 'body_or_summary': row.get('body_or_summary')}
        row['text_available'] = bool(row.get('headline') or row.get('body_or_summary'))
        row['raw_fields'] = raw  # In-memory only: never written by the audit exporter.
        row['provenance'] = {'table': f'{spec.schema}.{spec.table}', 'field_map': spec.fields,
                             'time_map': spec.time_fields, 'notes': spec.notes}
        row['mentioned_entities'] = (row['source_entity_id'],) if row['source_entity_id'] else ()
        # Mentioned entity does not establish that the entity is the economic actor.
        row['actor'] = row.get('actor')
        row['mapping_date_raw'] = raw.get(spec.date_column)
        if spec.source=='ciq_transcripts' and raw.get('transcriptcreationtime_utc') is not None:
            row['vendor_available_at_utc']=utc(f"{pd.Timestamp(raw['transcriptcreationdate_utc']).date()} {raw['transcriptcreationtime_utc']}",'UTC')
        row['structured_numeric'] = ({'estimate_value_raw':row.get('estimate_value'), 'currency':row.get('estimate_currency'),
                                    'period':row.get('fiscal_period'),'share_basis':row.get('share_basis_raw'),'unit':None}
                                    if pd.notna(row.get('estimate_value')) else {})
        row['event_uid'] = stable_hash([spec.source, row['source_event_id'], row['source_entity_id'],
                                        row['record_version'], raw])
        rows.append(row)
    out = pd.DataFrame(rows)
    if out.empty:
        out = pd.DataFrame(columns=[*STANDARD_COLUMNS, 'event_uid', 'version_safe', 'information_layers'])
    for c in (*TIME_COLUMNS, 'available_at_utc'):
        out[c] = pd.to_datetime(out[c], utc=True, errors='coerce')
    return out


def get_history_asof(events, asof, evidence_level='STRICT', field_group='event_metadata'):
    """Only proven versions visible by cutoff; never backfill a newer revision."""
    if 'field_pit' in events:
        from .pit import fields_asof
        return fields_asof(events,asof,evidence_level,field_group)
    cutoff = pd.Timestamp(asof)
    if cutoff.tzinfo is None or cutoff>pd.Timestamp('2025-12-31 23:59:59.999999',tz='UTC'):
        raise ValueError('asof must be timezone-aware and no later than 2025')
    visible = events[events.available_at_utc.notna() & (events.available_at_utc <= cutoff)
                     & events.version_safe.fillna(False)].copy()
    if visible.empty: return visible
    key = ['source', 'source_event_id', 'source_entity_id', 'event_type']
    return visible.sort_values(['available_at_utc', 'event_uid'], kind='stable').drop_duplicates(key, keep='last')
