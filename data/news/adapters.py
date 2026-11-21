"""Catalog-validated, bounded WRDS adapters using the existing DataAccess connection."""
from dataclasses import dataclass, field
import logging
import re
import time
import pandas as pd

IDENT = re.compile(r'^[a-z_][a-z_0-9]*$')
END = pd.Timestamp('2025-12-31 23:59:59.999999', tz='UTC')


def error_evidence(exc):
    original=getattr(exc,'orig',exc);diag=getattr(original,'diag',None)
    return {'error_type':type(exc).__name__,'sqlstate':getattr(original,'pgcode',None),
            'error_primary':getattr(diag,'message_primary',None) or str(original).split('\n')[0][:250]}


def quoted(name):
    if not IDENT.fullmatch(name):
        raise ValueError('Invalid SQL identifier')
    return '"' + name + '"'


@dataclass
class SourceSpec:
    source: str
    schema: str
    table: str
    date_column: str
    id_column: str
    entity_column: str | None = None
    fields: dict = field(default_factory=dict)
    time_fields: dict = field(default_factory=dict)
    time_zone: str | None = None
    availability_verified: bool = False
    text_revision_verified: bool = False
    layer: tuple = ('Firm-Specific',)
    notes: str = ''


class WRDSAdapter:
    """Fetch yields limited chunks. A visible catalog object is never assumed readable."""
    def __init__(self, access, spec, retries=1):
        self.access, self.spec, self.retries = access, spec, retries
        self.columns = None
        self.access_status = 'unchecked'

    def _query(self, sql, params):
        for attempt in range(self.retries + 1):
            try:
                return self.access.query(sql, params)
            except Exception as exc:
                original = getattr(exc, 'orig', exc)
                code = getattr(original, 'pgcode', None) or getattr(original, 'sqlstate', None)
                if not (code and str(code).startswith('08')) or attempt == self.retries:
                    raise
                logging.warning('news query transient connection failure source=%s attempt=%s', self.spec.source, attempt + 1)
                time.sleep(.2 * (attempt + 1))

    @property
    def table_sql(self):
        return quoted(self.spec.schema) + '.' + quoted(self.spec.table)

    def inspect_schema(self):
        x = self._query("""select a.attname as column_name, format_type(a.atttypid,a.atttypmod) as data_type,
          col_description(c.oid,a.attnum) as description from pg_attribute a
          join pg_class c on c.oid=a.attrelid join pg_namespace n on n.oid=c.relnamespace
          where n.nspname=%(schema)s and c.relname=%(table)s and a.attnum>0 and not a.attisdropped
          order by a.attnum""", {'schema': self.spec.schema, 'table': self.spec.table})
        self.columns = x
        return x

    def _validate_columns(self, columns):
        if self.columns is None:
            self.inspect_schema()
        actual = set(self.columns.column_name)
        if not columns or set(columns) - actual:
            raise ValueError(f'Fields absent from inspected schema: {sorted(set(columns)-actual)}')
        return ','.join(quoted(c) for c in columns)

    def check_access(self):
        try:
            self._query(f'select {self._validate_columns([self.spec.id_column])} from {self.table_sql} limit 0', {})
            self.access_status = 'readable'
        except Exception as exc:
            self.access_status = 'denied'
            return {'status': 'UNAVAILABLE', **error_evidence(exc)}
        return {'status': 'LIMITED', 'access': 'readable', 'reason': self.spec.notes}

    def fetch(self, start, end, identifiers=None, columns=None, limit=100, chunk_days=7, filters=None):
        if limit < 1 or limit > 10000 or chunk_days < 1:
            raise ValueError('Bounded fetch requires 1..10000 rows and positive chunk_days')
        a, b = pd.Timestamp(start), pd.Timestamp(end)
        if a.tzinfo is not None: a = a.tz_convert('UTC').tz_localize(None)
        if b.tzinfo is not None: b = b.tz_convert('UTC').tz_localize(None)
        if a > b or b >= pd.Timestamp('2026-01-01'):
            raise ValueError('Invalid range or post-2025 information requested')
        # Inclusive date inputs; timestamp inputs are exact inclusive upper bounds.
        stop = b + (pd.Timedelta(days=1) if b == b.normalize() else pd.Timedelta(microseconds=1))
        columns = columns or list(dict.fromkeys([self.spec.id_column, self.spec.date_column,
                    *([self.spec.entity_column] if self.spec.entity_column else []),
                    *self.spec.fields.values(), *[v[0] for v in self.spec.time_fields.values()]]))
        select = self._validate_columns(columns)
        self._validate_columns([self.spec.date_column, self.spec.id_column])
        if identifiers is not None and not len(identifiers): return
        if identifiers is not None and not self.spec.entity_column:
            raise ValueError('No verified entity filter for this source')
        remaining = limit
        while a < stop and remaining:
            e = min(a + pd.Timedelta(days=chunk_days), stop)
            params = {'start': a, 'end': e, 'limit': remaining}
            restriction = ''
            if identifiers is not None:
                self._validate_columns([self.spec.entity_column])
                restriction = f' and {quoted(self.spec.entity_column)}=any(%(ids)s)'
                params['ids'] = list(identifiers)
            for number,(column,values) in enumerate((filters or {}).items()):
                self._validate_columns([column])
                if not values:return
                name=f'filter_{number}';restriction+=f' and {quoted(column)}=any(%({name})s)'
                params[name]=list(values)
            sql = (f'select {select} from {self.table_sql} where {quoted(self.spec.date_column)}>=%(start)s '
                   f'and {quoted(self.spec.date_column)}<%(end)s{restriction} '
                   f'order by {quoted(self.spec.date_column)},{quoted(self.spec.id_column)} limit %(limit)s')
            frame = self._query(sql, params)
            logging.info('news fetch source=%s rows=%d (payload omitted)', self.spec.source, len(frame))
            remaining -= len(frame)
            yield frame
            a = e

    def normalize(self, frame):
        from .model import normalize
        return normalize(frame, self.spec)

    def fetch_history(self, start, stop, identifiers=None, columns=None, filters=None, chunksize=10000):
        """Uncapped half-open historical read; chunksize is memory size, never a sample limit.

        The caller must exhaust the iterator before marking the block complete. Exact duplicate
        selected rows are removed by SQL DISTINCT, not by deleting reprints or event updates.
        """
        if pd.Timestamp(stop) > pd.Timestamp('2026-01-01') or pd.Timestamp(start) >= pd.Timestamp(stop):
            raise ValueError('Invalid historical interval')
        columns = columns or list(dict.fromkeys([self.spec.id_column,self.spec.date_column,
            *([self.spec.entity_column] if self.spec.entity_column else []),*self.spec.fields.values(),
            *[v[0] for v in self.spec.time_fields.values()]]))
        selection=self._validate_columns(columns)
        restriction='';params={'start':pd.Timestamp(start),'stop':pd.Timestamp(stop)}
        if identifiers is not None:
            if not len(identifiers):return
            if not self.spec.entity_column:raise ValueError('No entity filter')
            self._validate_columns([self.spec.entity_column]);restriction=f' and {quoted(self.spec.entity_column)}=any(%(ids)s)'
            params['ids']=list(identifiers)
        for n,(column,values) in enumerate((filters or {}).items()):
            self._validate_columns([column]);restriction+=f' and {quoted(column)}=any(%(filter{n})s)';params[f'filter{n}']=list(values)
        sql=(f'select distinct {selection} from {self.table_sql} where {quoted(self.spec.date_column)}>=%(start)s '
             f'and {quoted(self.spec.date_column)}<%(stop)s{restriction}')
        started=time.monotonic()
        try:
            for frame in self.access.db.raw_sql(sql,params=params,chunksize=chunksize,return_iter=True):
                if len(frame):yield frame
        finally:
            self.access.query_stats.append({'seconds':time.monotonic()-started,'query':sql[:100],'scope':'uncapped_history'})

    def validate(self, frame):
        return {'rows': len(frame), 'missing_record_id': int(frame.source_record_id.isna().sum()),
                'available_time_missing': int(frame.available_at_utc.isna().sum()),
                'post_2025': int((frame.available_at_utc > END).sum())}

    def year_probe(self, year, max_rows=2):
        """Bounded existence/coverage evidence, NOT total population counts or exact min/max."""
        if not 2010<=year<=2025:raise ValueError('Year audit only covers 2010..2025')
        select = self._validate_columns([self.spec.date_column])
        x = self._query(f'select {select} from {self.table_sql} where {quoted(self.spec.date_column)}>=%(start)s '
                        f'and {quoted(self.spec.date_column)}<%(end)s limit %(limit)s',
                        {'start': f'{year}-01-01', 'end': f'{year+1}-01-01', 'limit': max_rows})
        t = pd.to_datetime(x[self.spec.date_column], errors='coerce')
        return {'source': self.spec.source, 'table': f'{self.spec.schema}.{self.spec.table}', 'year': year,
                'sample_rows': len(x), 'population_count': None, 'count_is_lower_bound': len(x) == max_rows,
                'observed_sample_min': str(t.min()), 'observed_sample_max': str(t.max()),
                'audit_type': 'bounded_date_presence_probe', 'coverage_status': 'observed_sample' if len(x) else 'no_rows_in_probe'}


def discover(access):
    """Actual catalog names/permissions; identifiers are selected from returned objects."""
    schemas = access.query("select nspname as schema,has_schema_privilege(oid,'USAGE') as usage from pg_namespace "
                           "where nspname ~* %(pattern)s order by nspname",
                           {'pattern': 'raven|ciq|wrdssec|sec_search|ibes|revere|ds_econ|crsp_a_ccm'})
    tables = access.query("select n.nspname as schema,c.relname as table_name,has_schema_privilege(n.oid,'USAGE') as usage,"
                          "has_table_privilege(c.oid,'SELECT') as select_privilege from pg_class c join pg_namespace n "
                          "on c.relnamespace=n.oid where n.nspname=any(%(schemas)s) and c.relkind in ('r','v','m','p') "
                          "order by n.nspname,c.relname", {'schemas': schemas['schema'].tolist()})
    return schemas, tables


class RelatedAdapter(WRDSAdapter):
    """Bounded ID joins for transcript speaker components / SEC transaction tables."""
    def fetch_for_ids(self, identifiers, columns, limit=20, text_prefix=None, prefix_chars=512,max_ids=10):
        if not identifiers:return pd.DataFrame(columns=columns)
        if not 1<=limit<=1000 or not 1<=prefix_chars<=16384 or not 1<=max_ids<=100:raise ValueError('Related-record sample exceeds resource limits')
        selection=self._validate_columns(columns)
        if text_prefix:
            self._validate_columns([text_prefix])
            selection+=f',left({quoted(text_prefix)},{int(prefix_chars)}) as text_sample,char_length({quoted(text_prefix)}) as text_length'
        return self._query(f'select {selection} from {self.table_sql} where {quoted(self.spec.id_column)}=any(%(ids)s) '
                           f'limit %(limit)s',{'ids':list(identifiers)[:max_ids],'limit':limit})


def enrich_related(access,source,normalized,prefix_chars=8192,row_limit=600):
    """Attach actual SEC/transcript/Form4 payloads, not permission-count placeholders.

    Prefix scope and row truncation remain explicit; no raw text is persisted.
    """
    from .model import stable_hash
    events=normalized.copy();report={'source':source,'related_rows':0,'prefix_only':True}
    if events.empty or source not in ('sec','sec_insiders','ciq_transcripts'):return events,report
    if source=='ciq_transcripts':
        schema,table,key='ciq_transcripts','ciqtranscriptcomponent','transcriptid'
        cols=['transcriptcomponentid','transcriptid','componentorder','transcriptpersonid','transcriptcomponenttypeid'];text='componenttext'
        ids=list(dict.fromkeys(int(float(r['transcriptid'])) for r in events.raw_fields))
    elif source=='sec':
        schema,table,key='wrds_sec_search','filing','accession';cols=['accession','form','acceptance'];text='filing'
        ids=events.source_record_id.dropna().unique().tolist()
    else:
        schema,table,key='wrdssec_insiders','nonderivatives','accession'
        cols=['accession','order','index','transactiondate','transactioncode','transactionacquireddisposedcode','transactionshares','transactionpricepershare'];text=None
        ids=events.source_record_id.dropna().unique().tolist()
    a=RelatedAdapter(access,SourceSpec(source+'_related',schema,table,key,key))
    frame=a.fetch_for_ids(ids,cols,limit=row_limit,text_prefix=text,prefix_chars=prefix_chars,max_ids=100)
    report.update(related_rows=len(frame),ids_requested=len(ids),rows_truncated=len(frame)>=row_limit,columns=a.columns.to_dict('records'))
    report['complete_parent_payloads']=len(frame)<row_limit
    report['sec_acceptance_clock_matches']=0
    report['sec_acceptance_clock_mismatches']=0
    enriched_parents=0
    for i,row in events.iterrows():
        identifier=int(float(row.raw_fields['transcriptid'])) if source=='ciq_transcripts' else row.source_record_id
        g=frame[frame[key]==identifier].copy()
        if g.empty:continue
        enriched_parents+=1
        if source=='ciq_transcripts':
            g=g.sort_values(['componentorder','transcriptcomponentid'])
            text_value='\n'.join(g.text_sample.fillna('').astype(str))
            events.at[i,'body_or_summary']=text_value
            segments=g.rename(columns={'text_sample':'text','transcriptpersonid':'speaker','transcriptcomponenttypeid':'section'}).to_dict('records')
            if 'component_segments' not in events:events['component_segments']=pd.Series([None]*len(events),index=events.index,dtype=object)
            events.at[i,'component_segments']=segments
        elif source=='sec':
            events.at[i,'body_or_summary']=str(g.iloc[0].text_sample or '')
            events.at[i,'text_original_accession']=identifier
            from .pit import combined
            declared=combined(row.raw_fields.get('secadate'),row.raw_fields.get('secatime'),'America/New_York')
            other=pd.to_datetime(g.iloc[0].acceptance,errors='coerce')
            if pd.notna(declared) and pd.notna(other):
                naive=declared.tz_convert('America/New_York').tz_localize(None)
                same=(naive==pd.Timestamp(other).tz_localize(None))
                events.at[i,'sec_acceptance_clock_consistent']=bool(same)
                report['sec_acceptance_clock_matches' if same else 'sec_acceptance_clock_mismatches']+=1
        else:
            # P/S denote market purchase/sale; A/D denotes acquisition/disposition. Do not double-count owners.
            g=g.drop_duplicates(['accession','order','index'])
            valid=g.transactioncode.isin(['P','S']) & g.transactionacquireddisposedcode.isin(['A','D'])
            payload={'net_market_acquired_shares':None,
                     'share_sum_missing_reason':'reported_security_class_and_share_basis_not_matched_to_trading_security',
                     'market_transaction_count':int(valid.sum())}
            events.at[i,'structured_numeric']=payload
            events.at[i,'raw_fields']={**row.raw_fields,'nonderivative_records':g.to_dict('records')}
            events.at[i,'transactions_complete']=len(frame)<row_limit
        events.at[i,'text_sample_scope']='original_accession_prefix' if source=='sec' else ('component_prefixes' if source=='ciq_transcripts' else 'original_accession_structured_transactions')
        events.at[i,'text_available']=bool(events.at[i,'body_or_summary'])
        events.at[i,'supplemental_payload_hash']=stable_hash(g.to_dict('records'))
    report['parents_with_related_records']=enriched_parents
    return events,report
