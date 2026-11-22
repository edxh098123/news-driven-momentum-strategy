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


# ---------------------------------------------------------------- Stage B additions (v1.2)
def ibes_actuals_with_cusip(reader, tickers, start, end):
    """Same filter as ibes_actuals plus the I/B/E/S historical CUSIP (mapping-failure audit only)."""
    cols = ['ticker', 'cusip', 'pends', 'measure', 'pdicity', 'anndats', 'anntims', 'actdats', 'acttims', 'value', 'curr_act', 'usfirm']
    table, sel = reader.table('ibes', 'actu_epsus', cols)
    parts = [reader.query(f"select {sel} from {table} where measure='EPS' and pdicity='QTR' and anndats between %(s)s and %(e)s "
                          f"and ticker=any(%(t)s)", dict(s=start, e=end, t=chunk)) for chunk in _chunks(tickers)]
    x = pd.concat(parts, ignore_index=True)
    for c in ('pends', 'anndats', 'actdats'):
        x[c] = pd.to_datetime(x[c])
    return x


def ibes_link_history(reader, tickers):
    cols = ['ticker', 'permno', 'sdate', 'edate', 'score']
    table, sel = reader.table('wrdsapps_link_crsp_ibes', 'ibcrsphist', cols)
    x = pd.concat([reader.query(f'select {sel} from {table} where ticker=any(%(t)s)', dict(t=c)) for c in _chunks(tickers)],
                  ignore_index=True)
    x['sdate'] = pd.to_datetime(x.sdate)
    x['edate'] = pd.to_datetime(x.edate).fillna(pd.Timestamp('2262-01-01'))
    return x.dropna(subset=['permno']).astype({'permno': 'int64'})


def sec_cik_gvkey_history(reader, ciks):
    cols = ['cik', 'gvkey', 'link_start_date', 'link_end_date']
    table, sel = reader.table('wrdssec_common', 'wciklink_gvkey', cols)
    x = pd.concat([reader.query(f'select {sel} from {table} where cik=any(%(c)s)', dict(c=c)) for c in _chunks(ciks)],
                  ignore_index=True)
    x['link_start_date'] = pd.to_datetime(x.link_start_date)
    x['link_end_date'] = pd.to_datetime(x.link_end_date).fillna(pd.Timestamp('2262-01-01'))
    return x


def ccm_all_links(reader, gvkeys):
    """CCM LC/LU links in any interval (any linkprim), mirroring target_universe_links."""
    cols = ['gvkey', 'lpermno', 'linkdt', 'linkenddt', 'linktype', 'linkprim']
    table, sel = reader.table('crsp_a_ccm', 'ccmxpf_lnkhist', cols)
    x = reader.query(f"select {sel} from {table} where gvkey=any(%(g)s) and linktype in ('LC','LU')", dict(g=list(gvkeys)))
    x = x.dropna(subset=['lpermno']).astype({'lpermno': 'int64'})
    x['linkdt'] = pd.to_datetime(x.linkdt)
    x['linkenddt'] = pd.to_datetime(x.linkenddt).fillna(pd.Timestamp('2262-01-01'))
    return x.rename(columns={'lpermno': 'permno'})


def ibes_revenue_actuals(reader, tickers, start, end):
    """Quarterly SAL actuals (only in act_xepsus); revenue totals are not split-adjusted quantities."""
    cols = ['ticker', 'pends', 'measure', 'pdicity', 'anndats', 'anntims', 'actdats', 'acttims', 'value', 'curr_act', 'usfirm']
    table, sel = reader.table('ibes', 'act_xepsus', cols)
    parts = [reader.query(f"select {sel} from {table} where measure='SAL' and pdicity='QTR' and anndats between %(s)s and %(e)s "
                          f"and ticker=any(%(t)s)", dict(s=start, e=end, t=chunk)) for chunk in _chunks(tickers)]
    x = pd.concat(parts, ignore_index=True)
    for c in ('pends', 'anndats', 'actdats'):
        x[c] = pd.to_datetime(x[c])
    return x


def ibes_revenue_estimates(reader, tickers, fpe_start, fpe_end):
    """SAL detail estimates; the table's joined 'actual' columns are deliberately never selected."""
    cols = ['ticker', 'analys', 'estimator', 'fpi', 'measure', 'fpedats', 'anndats', 'actdats', 'acttims', 'value',
            'report_curr', 'usfirm']
    table, sel = reader.table('ibes', 'det_xepsus', cols)
    parts = []
    for year in range(pd.Timestamp(fpe_start).year, pd.Timestamp(fpe_end).year + 1):
        s = max(pd.Timestamp(fpe_start), pd.Timestamp(f'{year}-01-01')).date()
        e = min(pd.Timestamp(fpe_end), pd.Timestamp(f'{year}-12-31')).date()
        for chunk in _chunks(tickers):
            parts.append(reader.query(f"select {sel} from {table} where measure='SAL' and fpi=any(%(f)s) "
                                      f"and fpedats between %(s)s and %(e)s and ticker=any(%(t)s)",
                                      dict(f=list(QUARTERLY_FPI), s=str(s), e=str(e), t=chunk)))
    x = pd.concat(parts, ignore_index=True)
    for c in ('fpedats', 'anndats', 'actdats'):
        x[c] = pd.to_datetime(x[c])
    return x


def compustat_revenue(reader, gvkeys, start, end):
    cols = ['gvkey', 'datadate', 'revtq', 'indfmt', 'datafmt', 'popsrc', 'consol']
    table, sel = reader.table('comp', 'fundq', cols)
    x = reader.query(f"select {sel} from {table} where gvkey=any(%(g)s) and datadate between %(s)s and %(e)s "
                     f"and indfmt='INDL' and datafmt='STD' and popsrc='D' and consol='C'", dict(g=list(gvkeys), s=start, e=end))
    x['datadate'] = pd.to_datetime(x.datadate)
    return x


def crsp_liquidity(reader, permnos, start, end):
    cols = ['permno', 'dlycaldt', 'dlyvol', 'dlyprc', 'dlycap']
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
    return x


def crsp_open_close(reader, permnos, start, end):
    """Latency Diagnostic: CRSP dsf_v2 open / high / low / close, flags and factors (read only, in memory)."""
    cols = ['permno', 'dlycaldt', 'dlyopen', 'dlyhigh', 'dlylow', 'dlyprc', 'dlyprcflg', 'dlyret', 'dlyprevdt', 'dlyfacprc', 'dlycumfacpr']
    table, sel = reader.table('crsp', 'dsf_v2', cols)
    parts = []
    for year in range(pd.Timestamp(start).year, pd.Timestamp(end).year + 1):
        s = max(pd.Timestamp(start), pd.Timestamp(f'{year}-01-01')).date()
        e = min(pd.Timestamp(end), pd.Timestamp(f'{year}-12-31')).date()
        parts.append(reader.query(f'select {sel} from {table} where dlycaldt between %(s)s and %(e)s and permno=any(%(p)s)',
                                  dict(s=str(s), e=str(e), p=[int(p) for p in permnos])))
    x = pd.concat(parts, ignore_index=True)
    x['dlycaldt'] = pd.to_datetime(x.dlycaldt)
    x['dlyprevdt'] = pd.to_datetime(x.dlyprevdt)
    x['permno'] = x.permno.astype('int64')
    return x


def items_8k_market_counts(reader, start, end):
    """All EDGAR filers: distinct 8-K accessions per year and item (server-side aggregate)."""
    cols = ['fdate', 'accession', 'form', 'nitem']
    table, _ = reader.table('wrdssec_all', 'items8k', cols)
    return reader.query(f"""select extract(year from fdate)::int as year, nitem, count(distinct accession) as filings
        from {table} where form='8-K' and fdate between %(s)s and %(e)s group by 1, 2
        union all
        select extract(year from fdate)::int as year, 'ALL' as nitem, count(distinct accession) as filings
        from {table} where form='8-K' and fdate between %(s)s and %(e)s group by 1""", dict(s=start, e=end))


def frb_treasury_yields(reader, start, end):
    cols = ['date', 'dgs2', 'dgs10']
    table, sel = reader.table('frb', 'rates_daily', cols)
    x = reader.query(f'select {sel} from {table} where date between %(s)s and %(e)s', dict(s=start, e=end))
    x['date'] = pd.to_datetime(x.date)
    return x
