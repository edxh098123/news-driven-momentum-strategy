"""News Impact v1.1 Stage A: event definitions, timing, clusters and SUE coverage.

Pure in-memory transformations of catalog-validated WRDS reads. No return labels,
no model, no portfolio. Existing PIT helpers (MarketClock, sec_availability,
next_open_after_day, numerical_surprise, map_aggregate_intervals) are reused
without changing their behavior.
"""
import hashlib
import numpy as np
import pandas as pd
from data.news.features import numerical_surprise
from data.news.mapping import map_aggregate_intervals
from data.news.model import utc
from data.news.pit import next_open_after_day, sec_availability

ET = 'America/New_York'
ITEMS_FIXED = ('1.01', '1.02', '1.03', '2.01', '2.02', '2.05', '2.06', '3.01', '4.01', '4.02', '5.02', '7.01', '8.01')
EARNINGS_ITEM = '2.02'
TIMING = {'pre_market': 'BMO', 'intraday': 'intraday', 'after_hours': 'AMC', 'non_trading': 'non_trading_day'}


def event_hash(*parts):
    return hashlib.md5('|'.join(str(p) for p in parts).encode()).hexdigest()


class Sessions:
    """Integer session arithmetic on the XNYS calendar of an existing MarketClock."""

    def __init__(self, clock):
        self.clock = clock
        self.days = clock.sessions
        self.closes = clock.closes
        self.opens = clock.opens

    def index_on_or_after(self, dates):
        return self.days.searchsorted(pd.DatetimeIndex(pd.to_datetime(dates)).tz_localize(None).normalize(), side='left')

    def day(self, idx):
        idx = np.asarray(idx)
        ok = (idx >= 0) & (idx < len(self.days))
        out = pd.Series(pd.NaT, index=range(len(idx)), dtype='datetime64[ns]')
        out[ok] = self.days[idx[ok]]
        return out.to_numpy()

    def close(self, idx):
        idx = np.asarray(idx)
        ok = (idx >= 0) & (idx < len(self.closes))
        out = pd.Series(pd.NaT, index=range(len(idx)), dtype='datetime64[ns, UTC]')
        out[ok] = self.closes[idx[ok]]
        return out.to_numpy()


def is_unknown_time(value):
    """Null or exact midnight is treated as unknown announcement time (pre-registered)."""
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return True
    return str(value).strip() in ('', '00:00:00', '00:00')


def announcement_timing(dates, times, clock):
    """BMO / intraday -> same session; AMC -> next session; unknown -> date (rolled to a session)."""
    s = Sessions(clock)
    rows = []
    for d, t in zip(pd.to_datetime(dates), times):
        if pd.isna(d):
            rows.append(dict(timing='unknown_date', announce_ts_utc=pd.NaT, day0_idx=-1))
            continue
        if is_unknown_time(t):
            rows.append(dict(timing='unknown', announce_ts_utc=pd.NaT, day0_idx=int(s.index_on_or_after([d])[0])))
            continue
        stamp = utc(f'{d.date()} {t}', ET)
        if pd.isna(stamp):
            rows.append(dict(timing='unknown', announce_ts_utc=pd.NaT, day0_idx=int(s.index_on_or_after([d])[0])))
            continue
        a = clock.align(stamp)
        idx = int(s.days.searchsorted(a['signal_session'])) if pd.notna(a['signal_session']) else -1
        rows.append(dict(timing=TIMING.get(a['session_label'], a['session_label']), announce_ts_utc=stamp, day0_idx=idx))
    return pd.DataFrame(rows)


def attach_decision_times(frame, clock, idx_column='day0_idx'):
    """day0, tau = day0+1 close, execution = day0+2 close (spec section 2)."""
    s = Sessions(clock)
    idx = frame[idx_column].to_numpy()
    valid = idx >= 0
    f = frame.copy()
    f['day0'] = np.where(valid, s.day(idx), np.datetime64('NaT'))
    f['tau_date'] = np.where(valid, s.day(idx + 1), np.datetime64('NaT'))
    f['tau_close_utc'] = pd.Series(s.close(np.where(valid, idx + 1, -1)), index=f.index)
    f['exec_date'] = np.where(valid, s.day(idx + 2), np.datetime64('NaT'))
    for c in ('day0', 'tau_date', 'exec_date'):
        f[c] = pd.to_datetime(f[c])
    return f


def sample_split(day0):
    year = pd.to_datetime(day0).dt.year
    return np.select([year.eq(2015), year.between(2016, 2019), year.between(2020, 2021), year.between(2022, 2025)],
                     ['warmup_2015', 'train_2016_2019', 'oos_2020_2021', 'oos_2022_2025_previously_observed'], 'outside')


# ---------------------------------------------------------------- C1 earnings
def build_c1(actuals, links, clock, start, end):
    """Quarterly I/B/E/S unadjusted EPS actuals mapped to historical S&P PERMNOs."""
    a = actuals.copy()
    audit = {'raw_rows': len(a)}
    key = ['ticker', 'pends']
    a['anntims_s'] = a.anntims.astype(str)
    a = a.drop_duplicates(key + ['anndats', 'anntims_s', 'value', 'curr_act'])
    audit['after_exact_duplicate_drop'] = len(a)
    conflict = a.duplicated(key, keep=False)
    audit['conflicting_duplicate_rows_excluded'] = int(conflict.sum())
    a = a[~conflict].copy()
    a['identity_date'] = a.anndats
    mapped = map_aggregate_intervals(a, links, 'ibes', entity_column='ticker')
    audit['mapping'] = mapped.mapping_classification.value_counts().to_dict()
    m = mapped[mapped.mapping_classification.eq('successful_unique_mapping')].copy()
    m['permno'] = m.permno.astype('int64')
    timing = announcement_timing(m.anndats, m.anntims_s.where(m.anntims.notna()), clock)
    m = pd.concat([m.reset_index(drop=True), timing], axis=1)
    m = attach_decision_times(m, clock)
    m = m[m.day0.between(pd.Timestamp(start), pd.Timestamp(end))].copy()
    audit['mapped_in_window'] = len(m)
    m['c1_id'] = [event_hash('C1', p, t, d.date()) for p, t, d in zip(m.permno, m.ticker, m.pends)]
    m['actual_available_at'] = m.actdats.map(lambda d: next_open_after_day(d, clock))
    m['actual_available_by_tau'] = pd.to_datetime(m.actual_available_at, utc=True) <= pd.to_datetime(m.tau_close_utc, utc=True)
    return m.reset_index(drop=True), audit


def rdq_agreement(c1, ccm, fundq, clock, window_days=15):
    """I/B/E/S anndats vs Compustat rdq, distance in XNYS sessions (dates rolled forward)."""
    s = Sessions(clock)
    x = c1[['c1_id', 'permno', 'pends', 'anndats']].merge(ccm[['permno', 'gvkey', 'linkdt', 'linkenddt']], on='permno', how='left')
    x = x[x.gvkey.isna() | x.anndats.between(x.linkdt, x.linkenddt)]
    ng = x.dropna(subset=['gvkey']).groupby('c1_id').gvkey.nunique()
    x = x.drop_duplicates(['c1_id', 'gvkey'])
    x['gvkey_status'] = x.c1_id.map(ng).map(lambda n: 'unique' if n == 1 else ('ambiguous' if pd.notna(n) and n > 1 else 'unlinked'))
    x = x[x.gvkey_status.ne('ambiguous') | x.gvkey.isna()].drop_duplicates('c1_id')
    f = fundq.dropna(subset=['gvkey']).copy()
    y = x.merge(f[['gvkey', 'datadate', 'rdq', 'fyearq', 'fqtr']], on='gvkey', how='left')
    y['gap'] = (y.datadate - y.pends).abs().dt.days
    y = y[y.gap.isna() | y.gap.le(window_days)].sort_values(['c1_id', 'gap']).drop_duplicates('c1_id')
    out = c1[['c1_id']].merge(y[['c1_id', 'gvkey', 'gvkey_status', 'datadate', 'rdq', 'gap']], on='c1_id', how='left')
    out['gvkey_status'] = out.gvkey_status.fillna('ambiguous_or_unlinked')
    ann = c1.set_index('c1_id').anndats.reindex(out.c1_id)
    have = out.rdq.notna().to_numpy()
    dist = np.full(len(out), np.nan)
    if have.any():
        dist[have] = s.index_on_or_after(out.rdq[have]) - s.index_on_or_after(ann[have])
    out['rdq_session_distance'] = dist
    out['rdq_status'] = np.select([out.gvkey.isna(), out.datadate.isna(), out.rdq.isna(), np.abs(dist) <= 1],
                                  ['no_gvkey_link', 'no_fundq_quarter_match', 'rdq_missing', 'agree_within_1_session'],
                                  'disagree')
    return out


def _asof(frame, factors, date_column, prefix):
    """Last CRSP factor on or before a date for the same PERMNO."""
    left = frame[['_row', 'permno', date_column]].dropna().astype({'permno': 'int64', date_column: 'datetime64[ns]'})
    left = left.sort_values(date_column)
    right = factors[['permno', 'dlycaldt', 'dlycumfacpr', 'dlycumfacshr']].astype(
        {'permno': 'int64', 'dlycaldt': 'datetime64[ns]', 'dlycumfacpr': 'float64', 'dlycumfacshr': 'float64'}).sort_values('dlycaldt')
    joined = pd.merge_asof(left, right, left_on=date_column, right_on='dlycaldt', by='permno', direction='backward')
    joined = joined.set_index('_row')
    return joined[['dlycumfacpr', 'dlycumfacshr']].add_prefix(prefix)


def _same(a, b):
    return np.isclose(a.astype(float), b.astype(float), rtol=1e-9, atol=0) & a.notna() & b.notna()


def consensus_sue(c1, estimates, factors, clock, max_age_days=90, min_estimates=1):
    """Median of each analyst's latest prior comparable forecast; SUE = surprise / |price(day0-5)|.

    An estimate counts only if its announce AND activation dates are strictly before the actual's
    anndats, it is at most max_age_days old, it is in the actual's currency, on the event's majority
    primary/diluted basis, and no CRSP share-factor change separates it from the announcement.
    """
    s = Sessions(clock)
    ev = c1[['c1_id', 'ticker', 'permno', 'pends', 'anndats', 'value', 'curr_act', 'actdats', 'actual_available_at',
             'day0_idx', 'tau_close_utc']].copy()
    e = estimates.rename(columns={c: c + '_est' for c in estimates.columns if c not in ('ticker',)})
    m = ev.merge(e, left_on=['ticker', 'pends'], right_on=['ticker', 'fpedats_est'], how='inner')
    reasons = {}
    reasons['matched_estimate_rows'] = len(m)
    prior = m.anndats_est.lt(m.anndats) & m.actdats_est.lt(m.anndats)
    age = (m.anndats - m.anndats_est).dt.days
    m = m[prior & age.le(max_age_days) & m.value_est.notna()].copy()
    reasons['prior_within_age_rows'] = len(m)
    m['acttims_s'] = m.acttims_est.astype(str)
    m = m.sort_values(['c1_id', 'analys_est', 'estimator_est', 'anndats_est', 'actdats_est', 'acttims_s'])
    m = m.drop_duplicates(['c1_id', 'analys_est', 'estimator_est'], keep='last').reset_index(drop=True)
    reasons['latest_per_analyst_rows'] = len(m)
    m['_row'] = range(len(m))
    m = m.join(_asof(m, factors, 'anndats_est', 'est_'), on='_row').join(_asof(m, factors, 'anndats', 'ann_'), on='_row')
    m['ccy_ok'] = m.report_curr_est.eq(m.curr_act)
    m['split_ok'] = _same(m.est_dlycumfacshr, m.ann_dlycumfacshr)
    good = m[m.ccy_ok & m.split_ok].copy()
    reasons['currency_mismatch_rows'] = int((~m.ccy_ok).sum())
    reasons['share_factor_change_or_missing_rows'] = int((m.ccy_ok & ~m.split_ok).sum())
    pdf_counts = good.groupby(['c1_id', 'pdf_est']).size().unstack(fill_value=0)
    majority = pdf_counts.idxmax(axis=1)
    tie = pdf_counts.apply(lambda r: (r == r.max()).sum() > 1, axis=1)
    good['majority_pdf'] = good.c1_id.map(majority)
    good = good[good.pdf_est.eq(good.majority_pdf) & ~good.c1_id.map(tie).fillna(False)]
    good['est_bound'] = good.actdats_est.map(lambda d: next_open_after_day(d, clock))
    g = good.groupby('c1_id').agg(consensus_median=('value_est', 'median'), n_estimates=('value_est', 'size'),
                                  consensus_std=('value_est', 'std'), majority_pdf=('majority_pdf', 'first'),
                                  est_available_max=('est_bound', 'max'), ann_facshr=('ann_dlycumfacshr', 'first'))
    out = ev.join(g, on='c1_id')
    out['pdf_tie'] = out.c1_id.map(tie).fillna(False).astype(bool)
    # Price at session day0-5 and CRSP price factor continuity to the announcement date.
    out['price_date'] = pd.to_datetime(s.day(np.where(out.day0_idx >= 5, out.day0_idx - 5, -1)))
    p = factors[['permno', 'dlycaldt', 'dlyprc', 'dlycumfacpr']].rename(columns={'dlycaldt': 'price_date', 'dlycumfacpr': 'price_facpr'})
    out = out.merge(p, on=['permno', 'price_date'], how='left')
    out['_row'] = range(len(out))
    out = out.join(_asof(out, factors, 'anndats', 'annp_'), on='_row')
    out['price_m5'] = out.dlyprc.abs().where(out.dlyprc.abs() > 0)
    out['price_basis_ok'] = _same(out.price_facpr, out.annp_dlycumfacpr)
    sue, status = [], []
    for r in out.itertuples(index=False):
        if pd.isna(r.consensus_median) or r.n_estimates < min_estimates:
            status.append('pdf_tie' if r.pdf_tie else 'no_comparable_prior_estimate'); sue.append(np.nan); continue
        if r.curr_act != 'USD':
            status.append('actual_not_usd_price_usd'); sue.append(np.nan); continue
        basis = f'{r.majority_pdf}|{r.ann_facshr}'
        actual = dict(currency=r.curr_act, unit='EPS_per_share', measure='EPS', period=str(pd.Timestamp(r.pends).date()),
                      share_basis=basis, value=r.value, available_at=r.actual_available_at)
        expected = dict(currency=r.curr_act, unit='EPS_per_share', measure='EPS', period=str(pd.Timestamp(r.pends).date()),
                        share_basis=basis, value=r.consensus_median, available_at=r.est_available_max)
        res = numerical_surprise(actual, expected)
        if pd.isna(res['surprise']):
            status.append(res['status']); sue.append(np.nan); continue
        if pd.isna(r.price_m5):
            status.append('price_day_minus5_missing'); sue.append(np.nan); continue
        if not r.price_basis_ok:
            status.append('price_factor_change_between_price_date_and_announcement'); sue.append(np.nan); continue
        status.append('computed'); sue.append(res['surprise'] / r.price_m5)
    out['sue_eps'] = sue
    out['sue_status'] = status
    out['sue_available_by_tau'] = out.sue_status.eq('computed') & pd.to_datetime(out.actual_available_at, utc=True).le(
        pd.to_datetime(out.tau_close_utc, utc=True))
    out['sue_eps_pit'] = out.sue_eps.where(out.sue_available_by_tau)
    keep = ['c1_id', 'consensus_median', 'n_estimates', 'consensus_std', 'majority_pdf', 'pdf_tie', 'price_date', 'price_m5',
            'sue_eps', 'sue_status', 'sue_available_by_tau', 'sue_eps_pit']
    return out[keep], reasons


# ---------------------------------------------------------------- C2 8-K items
def parse_items(items, item_list):
    x = items.copy()
    x['nitem_s'] = x.nitem.astype(str).str.strip()
    valid = set(item_list.nitem.astype(str).str.strip())
    x['item_parse_ok'] = x.nitem_s.str.fullmatch(r'\d\.\d{2}') & x.nitem_s.isin(valid)
    return x


def build_8k_filings(items, links, item_list, clock, start, end):
    """Accession-level 8-K filings, acceptance clock + existing conservative SEC bound."""
    s = Sessions(clock)
    x = parse_items(items, item_list)
    audit = dict(item_rows=len(x), item_parse_ok_rows=int(x.item_parse_ok.sum()))
    f = x.groupby('accession').agg(form=('form', 'first'), cik=('cik', 'first'), fdate=('fdate', 'first'),
                                   secadate=('secadate', 'first'), secatime=('secatime', 'first'),
                                   items_all=('nitem_s', lambda v: ';'.join(sorted(set(v)))),
                                   n_rows=('nitem_s', 'size'), parse_ok_all=('item_parse_ok', 'all'),
                                   items_fixed=('nitem_s', lambda v: ';'.join(sorted(set(v) & set(ITEMS_FIXED))))).reset_index()
    audit['filings'] = len(f)
    audit['filings_by_form'] = f.form.value_counts().to_dict()
    f['acceptance_present'] = f.secadate.notna() & f.secatime.notna()
    f['identity_date'] = pd.to_datetime(f.secadate).fillna(f.fdate)
    mapped = map_aggregate_intervals(f, links, 'sec', entity_column='cik')
    audit['mapping'] = mapped.mapping_classification.value_counts().to_dict()
    m = mapped[mapped.mapping_classification.eq('successful_unique_mapping')].copy()
    m['permno'] = m.permno.astype('int64')
    accepted, bound, idx_acc, idx_final, label = [], [], [], [], []
    for r in m[['secadate', 'secatime', 'form']].to_dict('records'):
        r['secpdate'] = None
        if pd.isna(r['secadate']) or pd.isna(r['secatime']):
            accepted.append(pd.NaT); bound.append(pd.NaT); idx_acc.append(-1); idx_final.append(-1); label.append('acceptance_missing')
            continue
        r['secatime'] = str(r['secatime'])
        acc, bnd, _, _ = sec_availability(r, clock)
        a = clock.align(acc)
        ia = int(s.days.searchsorted(a['signal_session'])) if pd.notna(a['signal_session']) else -1
        ib = int(s.opens.searchsorted(bnd)) if pd.notna(bnd) else -1
        accepted.append(acc); bound.append(bnd); idx_acc.append(ia)
        idx_final.append(max(ia, ib - 1) if ia >= 0 and ib >= 0 else -1)
        label.append(TIMING.get(a['session_label'], a['session_label']))
    m['acceptance_ts_utc'] = pd.to_datetime(pd.Series(accepted, index=m.index), utc=True)
    m['sec_conservative_bound_utc'] = pd.to_datetime(pd.Series(bound, index=m.index), utc=True)
    m['day0_acceptance_idx'] = idx_acc
    m['day0_idx'] = idx_final
    m['timing'] = label
    m['day0_shifted_by_conservative_bound'] = (m.day0_idx > m.day0_acceptance_idx) & (m.day0_acceptance_idx >= 0)
    m = attach_decision_times(m, clock)
    m['bound_le_tau'] = m.sec_conservative_bound_utc <= pd.to_datetime(m.tau_close_utc, utc=True)
    m = m[m.day0.between(pd.Timestamp(start), pd.Timestamp(end)) | m.day0.isna()].copy()
    audit['mapped_filings_in_window_or_undated'] = len(m)
    return m.reset_index(drop=True), audit


# ---------------------------------------------------------------- C3 guidance
def guidance_audit(guidance, links, c1, min_lag_share=0.90, modal_time_max=0.50, unmodified_share=0.90):
    """Pre-registered reliability rule; returns (summary, include_flag)."""
    g = guidance.copy()
    g['identity_date'] = g.anndats
    mapped = map_aggregate_intervals(g, links, 'ibes', entity_column='ticker')
    g = mapped[mapped.mapping_classification.eq('successful_unique_mapping')].copy()
    times = g.anntims.astype(str).where(g.anntims.notna())
    modal_share = float(times.value_counts(normalize=True).iloc[0]) if times.notna().any() else 1.0
    modal_value = str(times.value_counts().index[0]) if times.notna().any() else None
    lag = (g.actdats - g.anndats).dt.days
    modified_later = (g.mod_date - g.actdats).dt.days.gt(1)
    ann = c1[['ticker', 'anndats']].drop_duplicates().assign(on_earnings_day=True)
    g = g.merge(ann, on=['ticker', 'anndats'], how='left')
    summary = dict(mapped_rows=len(g), firms=int(g.permno.nunique()) if len(g) else 0,
                   anntims_null_share=float(g.anntims.isna().mean()) if len(g) else None,
                   anntims_modal_value=modal_value, anntims_modal_share=modal_share,
                   activation_lag_le1_share=float(lag.le(1).mean()) if len(g) else None,
                   activation_lag_median_days=float(lag.median()) if len(g) else None,
                   modified_after_activation_gt1d_share=float(modified_later.mean()) if len(g) else None,
                   on_c1_announcement_day_share=float(g.on_earnings_day.fillna(False).mean()) if len(g) else None,
                   rows_by_year={int(k): int(v) for k, v in g.anndats.dt.year.value_counts().sort_index().items()},
                   measures={str(k): int(v) for k, v in g.measure.value_counts().head(10).items()})
    checks = dict(time_informative=modal_share < modal_time_max,
                  prompt_activation=(summary['activation_lag_le1_share'] or 0) >= min_lag_share,
                  no_later_modification=(1 - (summary['modified_after_activation_gt1d_share'] or 1)) >= unmodified_share)
    summary['checks'] = checks
    return summary, all(checks.values()), g


def build_c3(guidance_mapped, clock, start, end):
    g = guidance_mapped.copy()
    g['anntims_s'] = g.anntims.astype(str).where(g.anntims.notna())
    g = g.groupby(['permno', 'ticker', 'anndats', 'anntims_s'], dropna=False).agg(
        actdats=('actdats', 'max'), n_guidance_rows=('measure', 'size'),
        measures=('measure', lambda v: ';'.join(sorted(set(map(str, v)))))).reset_index()
    timing = announcement_timing(g.anndats, g.anntims_s, clock)
    g = pd.concat([g.reset_index(drop=True), timing], axis=1)
    g = attach_decision_times(g, clock)
    g = g[g.day0.between(pd.Timestamp(start), pd.Timestamp(end))].copy()
    g['permno'] = g.permno.astype('int64')
    g['c3_id'] = [event_hash('C3', p, d.date(), t) for p, d, t in zip(g.permno, g.anndats, g.anntims_s)]
    g['guidance_available_at'] = g.actdats.map(lambda d: next_open_after_day(d, clock))
    g['guidance_available_by_tau'] = pd.to_datetime(g.guidance_available_at, utc=True) <= pd.to_datetime(g.tau_close_utc, utc=True)
    return g.reset_index(drop=True)


# ---------------------------------------------------------------- clusters
def cluster_corporate(c1, filings, c3=None):
    """One event per (PERMNO, day0); no cross-day merge (spec 1.1).

    Earnings cluster = any of C1, an 8-K with Item 2.02, or C3 on that day0. A day with only
    other fixed-list items is an '8k_other' cluster that keeps its item list.
    """
    parts = []
    if len(c1):
        parts.append(pd.DataFrame(dict(permno=c1.permno, day0=c1.day0, day0_idx=c1.day0_idx, kind='C1', member_id=c1.c1_id,
                                       items='', timing=c1.timing, announce_ts_utc=pd.to_datetime(c1.announce_ts_utc, utc=True))))
    f = filings[filings.form.eq('8-K') & filings.items_fixed.ne('') & filings.day0.notna()]
    if len(f):
        parts.append(pd.DataFrame(dict(permno=f.permno, day0=f.day0, day0_idx=f.day0_idx, kind='C2', member_id=f.accession,
                                       items=f.items_fixed, timing=f.timing, announce_ts_utc=f.acceptance_ts_utc)))
    if c3 is not None and len(c3):
        parts.append(pd.DataFrame(dict(permno=c3.permno, day0=c3.day0, day0_idx=c3.day0_idx, kind='C3', member_id=c3.c3_id,
                                       items='', timing=c3.timing, announce_ts_utc=pd.to_datetime(c3.announce_ts_utc, utc=True))))
    x = pd.concat(parts, ignore_index=True)
    x['kind_rank'] = x.kind.map({'C1': 0, 'C3': 1, 'C2': 2})

    def merge_items(v):
        return ';'.join(sorted({i for s in v for i in s.split(';') if i}))
    x = x.sort_values(['permno', 'day0', 'kind_rank', 'announce_ts_utc'])
    g = x.groupby(['permno', 'day0'], sort=False)
    out = g.agg(day0_idx=('day0_idx', 'first'), items_fixed=('items', merge_items),
                has_c1=('kind', lambda v: 'C1' in set(v)), has_c3=('kind', lambda v: 'C3' in set(v)),
                n_8k=('kind', lambda v: int((v == 'C2').sum())),
                c1_ids=('member_id', lambda v: ''), timing=('timing', 'first'),
                first_announce_ts_utc=('announce_ts_utc', 'min')).reset_index()
    members = x.groupby(['permno', 'day0']).apply(lambda d: pd.Series(dict(
        c1_ids=';'.join(d.member_id[d.kind.eq('C1')]), accessions=';'.join(d.member_id[d.kind.eq('C2')]),
        c3_ids=';'.join(d.member_id[d.kind.eq('C3')]))), include_groups=False).reset_index()
    out = out.drop(columns='c1_ids').merge(members, on=['permno', 'day0'])
    out['has_202'] = out['items_fixed'].str.split(';').map(lambda v: EARNINGS_ITEM in v)
    out['event_kind'] = np.where(out.has_c1 | out.has_202 | out.has_c3, 'earnings', '8k_other')
    out['profile_group'] = np.where(out.event_kind.eq('earnings'), 'C1', 'other')
    out['class'] = 'corporate'
    out['timing_source'] = np.where(out.has_c1, 'IBES_anntims', np.where(out.has_c3, 'IBES_guidance_anntims', 'SEC_acceptance'))
    out['event_id'] = [event_hash('corporate', p, d.date()) for p, d in zip(out.permno, out.day0)]
    return out


def macro_events(calendar, clock, start, end):
    c = calendar.copy()
    c['release_date'] = pd.to_datetime(c.release_date)
    usable = c.scheduled.astype(bool) & ~c.cancelled.astype(bool) & c.release_date.notna() & c.verification_status.isin(
        ['statement_page_date_matches_link', 'verified_alfred_vintage'])
    c['v1_included'] = usable & c.release_date.between(pd.Timestamp(start), pd.Timestamp(end))
    timing = announcement_timing(c.release_date, c.release_time_et.where(c.release_date.notna()).map(
        lambda t: f'{t}:00' if isinstance(t, str) and len(t) == 5 else t), clock)
    c = pd.concat([c.reset_index(drop=True), timing], axis=1)
    c = attach_decision_times(c, clock)
    c['class'] = 'macro'
    c['event_id'] = [event_hash('macro', k, d) for k, d in zip(c.event_code, c.release_date)]
    c['day0_is_release_date'] = c.day0.eq(c.release_date)
    return c
