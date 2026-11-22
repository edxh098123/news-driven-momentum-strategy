"""Catalog-validated WRDS reads for News Impact v1.1 Stage A (in memory only).

Each table/field is checked against the live catalog through the existing
WRDSAdapter before the query is issued. Results stay in memory; only derived
event-level fields and audit counts are written by the caller.
"""
import pandas as pd
from .adapters import SourceSpec, WRDSAdapter

QUARTERLY_FPI = ('6', '7', '8', '9')


def plain(frame):
    """Nullable WRDS dtypes -> plain NumPy/object columns (NA -> NaN/None); values unchanged."""
    x = frame.copy()
    for c in x.columns:
        d = x[c].dtype
        if isinstance(d, pd.StringDtype):
            x[c] = x[c].astype(object).where(x[c].notna(), None)
        elif isinstance(d, pd.Float64Dtype):
            x[c] = x[c].astype('float64')
        elif isinstance(d, pd.Int64Dtype):
            x[c] = x[c].astype('float64') if x[c].isna().any() else x[c].astype('int64')
    return x


class CatalogReader:
    """Thin wrapper: one validated adapter per table plus a schema audit log."""

    def __init__(self, access):
        self.access = access
        self.adapters = {}
        self.audit = []

    def table(self, schema, table, columns):
        key = (schema, table)
        if key not in self.adapters:
            adapter = WRDSAdapter(self.access, SourceSpec('news_impact', schema, table, columns[0], columns[0]))
            adapter.inspect_schema()
            self.adapters[key] = adapter
        adapter = self.adapters[key]
        actual = set(adapter.columns.column_name)
        missing = sorted(set(columns) - actual)
        self.audit.append(dict(schema=schema, table=table, requested=','.join(columns),
                               missing=','.join(missing), status='verified' if not missing else 'FIELDS_ABSENT'))
        if missing:
            raise ValueError(f'{schema}.{table}: fields absent from information schema: {missing}')
        return adapter.table_sql, adapter._validate_columns(columns)

    def query(self, sql, params):
        return plain(self.access.query(sql, params))


def _chunks(values, size=2000):
    values = list(values)
    for i in range(0, len(values), size):
        yield values[i:i + size]


def ibes_actuals(reader, tickers, start, end):
    cols = ['ticker', 'pends', 'measure', 'pdicity', 'anndats', 'anntims', 'actdats', 'acttims', 'value', 'curr_act', 'usfirm']
    table, sel = reader.table('ibes', 'actu_epsus', cols)
    parts = [reader.query(f"select {sel} from {table} where measure='EPS' and pdicity='QTR' and anndats between %(s)s and %(e)s "
                          f"and ticker=any(%(t)s)", dict(s=start, e=end, t=chunk)) for chunk in _chunks(tickers)]
    x = pd.concat(parts, ignore_index=True)
    for c in ('pends', 'anndats', 'actdats'):
        x[c] = pd.to_datetime(x[c])
    return x


def ibes_estimates(reader, tickers, fpe_start, fpe_end):
    """Unadjusted EPS detail for quarterly forecast periods. Currency lives in report_curr."""
    cols = ['ticker', 'analys', 'estimator', 'fpi', 'measure', 'fpedats', 'anndats', 'anntims', 'actdats', 'acttims',
            'value', 'pdf', 'report_curr', 'curr', 'usfirm']
    table, sel = reader.table('ibes', 'detu_epsus', cols)
    parts = []
    for year in range(pd.Timestamp(fpe_start).year, pd.Timestamp(fpe_end).year + 1):
        s = max(pd.Timestamp(fpe_start), pd.Timestamp(f'{year}-01-01')).date()
        e = min(pd.Timestamp(fpe_end), pd.Timestamp(f'{year}-12-31')).date()
        for chunk in _chunks(tickers):
            parts.append(reader.query(f"select {sel} from {table} where measure='EPS' and fpi=any(%(f)s) "
                                      f"and fpedats between %(s)s and %(e)s and ticker=any(%(t)s)",
                                      dict(f=list(QUARTERLY_FPI), s=str(s), e=str(e), t=chunk)))
    x = pd.concat(parts, ignore_index=True)
    for c in ('fpedats', 'anndats', 'actdats'):
        x[c] = pd.to_datetime(x[c])
    return x


def ccm_links(reader, permnos):
    cols = ['gvkey', 'lpermno', 'linkdt', 'linkenddt', 'linktype', 'linkprim']
    table, sel = reader.table('crsp_a_ccm', 'ccmxpf_lnkhist', cols)
    x = reader.query(f"select {sel} from {table} where lpermno=any(%(p)s) and linktype in ('LC','LU') and linkprim in ('P','C')",
                     dict(p=[int(p) for p in permnos]))
    x['linkdt'] = pd.to_datetime(x.linkdt)
    x['linkenddt'] = pd.to_datetime(x.linkenddt).fillna(pd.Timestamp('2262-01-01'))
    x = x.dropna(subset=['lpermno', 'gvkey'])
    x['lpermno'] = x.lpermno.astype('int64')
    return x.rename(columns={'lpermno': 'permno'})


def compustat_rdq(reader, gvkeys, start, end):
    cols = ['gvkey', 'datadate', 'fyearq', 'fqtr', 'rdq', 'indfmt', 'datafmt', 'popsrc', 'consol']
    table, sel = reader.table('comp', 'fundq', cols)
    x = reader.query(f"select {sel} from {table} where gvkey=any(%(g)s) and datadate between %(s)s and %(e)s "
                     f"and indfmt='INDL' and datafmt='STD' and popsrc='D' and consol='C'",
                     dict(g=list(gvkeys), s=start, e=end))
    for c in ('datadate', 'rdq'):
        x[c] = pd.to_datetime(x[c])
    return x


def items_8k(reader, ciks, start, end):
    cols = ['fdate', 'accession', 'form', 'rdate', 'secadate', 'secatime', 'cik', 'nitem', 'item']
    table, sel = reader.table('wrdssec_all', 'items8k', cols)
    parts = [reader.query(f"select {sel} from {table} where form in ('8-K','8-K/A') and fdate between %(s)s and %(e)s "
                          f"and cik=any(%(c)s)", dict(s=start, e=end, c=chunk)) for chunk in _chunks(ciks)]
    x = pd.concat(parts, ignore_index=True)
    x['fdate'] = pd.to_datetime(x.fdate)
    return x


def items_8k_list(reader):
    cols = ['nitem', 'item']
    table, sel = reader.table('wrdssec_all', 'items8k_list', cols)
    return reader.query(f'select {sel} from {table}', {})


def ibes_guidance(reader, tickers, start, end):
    cols = ['ticker', 'pdicity', 'measure', 'curr', 'units', 'actdats', 'acttims', 'anndats', 'anntims', 'mod_date',
            'prd_yr', 'prd_mon', 'val_1', 'val_2', 'mean_at_date', 'range_desc', 'action', 'guidance_code', 'usfirm']
    table, sel = reader.table('ibes', 'det_guidance', cols)
    parts = [reader.query(f"select {sel} from {table} where anndats between %(s)s and %(e)s and ticker=any(%(t)s)",
                          dict(s=start, e=end, t=chunk)) for chunk in _chunks(tickers)]
    x = pd.concat(parts, ignore_index=True)
    for c in ('anndats', 'actdats', 'mod_date'):
        x[c] = pd.to_datetime(x[c])
    for c in ('prd_yr', 'prd_mon', 'val_1', 'val_2', 'mean_at_date', 'usfirm'):
        x[c] = pd.to_numeric(x[c], errors='coerce')
    return x


def crsp_price_factors(reader, permnos, start, end):
    """Unadjusted price and cumulative split factors only, for SUE scaling and share-basis checks."""
    cols = ['permno', 'dlycaldt', 'dlyprc', 'dlycumfacpr', 'dlycumfacshr']
    table, sel = reader.table('crsp', 'dsf_v2', cols)
    parts = []
    for year in range(pd.Timestamp(start).year, pd.Timestamp(end).year + 1):
        s = max(pd.Timestamp(start), pd.Timestamp(f'{year}-01-01')).date()
        e = min(pd.Timestamp(end), pd.Timestamp(f'{year}-12-31')).date()
        parts.append(reader.query(f'select {sel} from {table} where dlycaldt between %(s)s and %(e)s and permno=any(%(p)s)',
                                  dict(s=str(s), e=str(e), p=[int(p) for p in permnos])))
    x = pd.concat(parts, ignore_index=True)
    x['dlycaldt'] = pd.to_datetime(x.dlycaldt)
    x['permno'] = x.permno.astype('int64')
    if x.duplicated(['permno', 'dlycaldt']).any():
        raise ValueError('Duplicate CRSP PERMNO/date in price-factor read')
    return x
