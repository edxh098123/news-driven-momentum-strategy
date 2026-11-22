"""News Impact v1.2 Stage B: event revisions (R1/R2), PIT features and labels.

All inputs are plain daily arrays (DailyPanel / NewsPanel) so the same code runs on
synthetic data in tests. Nothing here computes an association between a feature and
a label (spec v1.2 R7), fits a model or forms a portfolio.

Index conventions: `idx` is the XNYS session index of day0; tau = idx + 1 (close);
execution = idx + 2 (close); labels use sessions idx + 3 .. idx + 2 + h.
"""
from dataclasses import dataclass, field
import numpy as np
import pandas as pd
from data.news.features import numerical_surprise
from data.news.pit import next_open_after_day
from method.news_impact_events import ITEMS_FIXED, event_hash, sample_split

EST_WINDOW = (-252, -21)
MIN_EST_OBS = 120
HORIZONS = (5, 21, 63)
EMBARGO = 5
TRAIN_HORIZON = 63
PROFILE_K = 8
PROFILE_CONT = (2, 21)
MIN_MACRO_EVENTS = 12
ADJACENT_202 = 5
RECENT_MACRO_SESSIONS = 5
X_PRE = (-21, -1)
X_RXN = (0, 1)
X_BASE = (-273, -22)   # the 252 sessions immediately before the pre window


# ======================================================================= R1 / R2
def revise_events(master, sessions_index):
    """Apply v1.2 R1 (adjacent 2.02-only absorbed into C1) and R2 (day0 conflict).

    master: NI-A-002 corporate clusters. Returns (events, audit). Same-day 2.02 inside a
    C1 cluster means no conflict. Otherwise the nearest adjacent 2.02-only cluster within
    +-5 sessions decides: |offset| = 1 -> day0 = earlier of the two; |offset| >= 2 -> conflict.
    """
    m = master.copy()
    m['idx'] = sessions_index(m.day0)
    c1 = m[m.has_c1].copy()
    only = m[m.event_kind.eq('earnings') & ~m.has_c1 & m.has_202 & ~m.has_c3].copy()
    other = m[m.event_kind.eq('8k_other')].copy()
    pairs = only[['event_id', 'permno', 'idx', 'day0', 'items_fixed', 'accessions', 'timing', 'first_announce_ts_utc']].merge(
        c1[['event_id', 'permno', 'idx']].rename(columns={'event_id': 'c1_event_id', 'idx': 'c1_idx'}), on='permno')
    pairs['offset_sessions'] = pairs.idx - pairs.c1_idx
    pairs = pairs[pairs.offset_sessions.abs().le(ADJACENT_202)].copy()
    # Nearest C1 per 2.02-only cluster; ties resolved toward the C1 that precedes the filing.
    pairs['_tie'] = (pairs.offset_sessions < 0).astype(int)
    pairs = pairs.sort_values(['event_id', 'offset_sessions', '_tie'], key=lambda s: s.abs() if s.name == 'offset_sessions' else s)
    absorbed = pairs.drop_duplicates('event_id')
    near = absorbed.assign(abs_off=absorbed.offset_sessions.abs()).sort_values(['c1_event_id', 'abs_off', '_tie'])
    nearest = near.drop_duplicates('c1_event_id').set_index('c1_event_id')
    agg = absorbed.groupby('c1_event_id').agg(
        n_adjacent_202=('event_id', 'size'),
        adjacent_202_offsets=('offset_sessions', lambda v: ';'.join(str(int(x)) for x in sorted(v))),
        adjacent_202_items=('items_fixed', lambda v: ';'.join(sorted({i for s in v for i in str(s).split(';') if i}))),
        adjacent_202_accessions=('accessions', lambda v: ';'.join(v)))
    c1 = c1.join(agg, on='event_id')
    c1['has_adjacent_202'] = c1.n_adjacent_202.fillna(0).gt(0)
    c1['n_adjacent_202'] = c1.n_adjacent_202.fillna(0).astype(int)
    c1['offset_sessions'] = c1.event_id.map(nearest.offset_sessions)
    c1['day0_ibes'] = c1.day0
    c1['day0_rule'] = 'ibes'
    c1['day0_conflict'] = False
    decide = c1.has_adjacent_202 & ~c1.has_202
    one = decide & c1.offset_sessions.abs().eq(1)
    earlier = one & c1.offset_sessions.eq(-1)
    c1.loc[one & c1.offset_sessions.eq(1), 'day0_rule'] = 'ibes_earlier_than_item202_by_1'
    c1.loc[earlier, 'day0_rule'] = 'item202_earlier_by_1'
    c1.loc[earlier, 'idx'] = c1.loc[earlier, 'idx'] - 1
    c1.loc[earlier, 'timing'] = c1.loc[earlier, 'event_id'].map(nearest.event_id.map(only.set_index('event_id').timing))
    conflict = decide & c1.offset_sessions.abs().ge(2)
    c1.loc[conflict, 'day0_conflict'] = True
    c1.loc[conflict, 'day0_rule'] = 'conflict_ge2'
    c1['event_kind'] = 'earnings'
    kept = only[~only.event_id.isin(absorbed.event_id)].copy()
    kept['event_kind'] = 'earnings_202_only'
    for f in (kept, other):
        f['has_adjacent_202'] = False
        f['n_adjacent_202'] = 0
        f['day0_rule'] = 'sec_acceptance'
        f['day0_conflict'] = False
    events = pd.concat([c1, kept, other], ignore_index=True)
    events['profile_group'] = np.where(events.event_kind.eq('earnings'), 'C1', 'other')
    events['class'] = 'corporate'
    audit = dict(clusters_in=len(m), c1_events=int(len(c1)), item202_only_in=int(len(only)),
                 item202_only_absorbed=int(len(absorbed)), item202_only_kept=int(len(kept)), other_8k=int(len(other)),
                 absorbed_offsets={int(k): int(v) for k, v in absorbed.offset_sessions.value_counts().sort_index().items()},
                 c1_with_adjacent_202=int(c1.has_adjacent_202.sum()), c1_same_day_202=int(c1.has_202.sum()),
                 day0_moved_earlier=int(earlier.sum()), ibes_earlier_by_1=int((one & c1.offset_sessions.eq(1)).sum()),
                 day0_conflict=int(conflict.sum()), events_out=int(len(events)))
    return events.reset_index(drop=True), audit


def r8_after_close_audit(filings, clock):
    """8-K accepted at/after the session close (16:00 ET or early close) -> next session."""
    f = filings[filings.acceptance_ts_utc.notna()].copy()
    ts = pd.to_datetime(f.acceptance_ts_utc, utc=True)
    local = ts.dt.tz_convert('America/New_York')
    date = local.dt.tz_localize(None).dt.normalize()
    sessions = clock.sessions
    on_session = date.isin(sessions)
    pos = sessions.searchsorted(date.where(on_session, sessions[0]))
    close = pd.Series(clock.closes[np.clip(pos, 0, len(sessions) - 1)], index=f.index)
    after = on_session & (ts >= close)
    early = after & (close.dt.tz_convert('America/New_York').dt.hour < 16)
    exactly = after & (ts == close)
    nxt = pd.Series(sessions[np.clip(pos + 1, 0, len(sessions) - 1)], index=f.index)
    day0 = pd.to_datetime(f.day0)
    return dict(filings_with_acceptance=int(len(f)), accepted_at_or_after_close_on_session=int(after.sum()),
                of_which_early_close_days=int(early.sum()), of_which_exactly_at_close=int(exactly.sum()),
                of_which_8k_events=int((after & f.form.eq('8-K') & f.items_fixed.ne('')).sum()),
                after_close_day0_is_next_session_share=float((day0[after] == nxt[after]).mean()) if after.any() else None,
                after_close_day0_later_by_conservative_bound=int((day0[after] > nxt[after]).sum()),
                after_close_day0_earlier_than_next_session=int((day0[after] < nxt[after]).sum()),
                accepted_on_non_session_days=int((~on_session).sum()))


# ======================================================================= panels
def _prefix(a):
    a = np.asarray(a, dtype=float)
    return np.concatenate([np.zeros((1,) + a.shape[1:]), np.cumsum(a, axis=0)], axis=0)


@dataclass
class DailyPanel:
    calendar: pd.DatetimeIndex
    permnos: np.ndarray
    r: np.ndarray          # T x N single-session total return (any value where invalid)
    valid: np.ndarray      # T x N observed single-session return
    m: np.ndarray          # T market (S&P 500 TR) return, NaN if missing
    tradable: np.ndarray   # T x N executable at the close
    ind_ar: np.ndarray     # T x N stock minus PIT industry benchmark
    ind_valid: np.ndarray
    vol: np.ndarray        # T x N share volume
    dvol: np.ndarray       # T x N dollar volume
    cap: np.ndarray        # T x N same-day market cap (USD)
    size_lag: np.ndarray   # T x N previous-session market cap
    sic2: np.ndarray       # T x N previous-session SIC2
    member: np.ndarray     # T x N PIT S&P 500 member
    lookup: dict = field(init=False)

    def __post_init__(self):
        self.lookup = {int(p): j for j, p in enumerate(self.permnos)}
        mv = np.isfinite(self.m)
        self.v = self.valid & mv[:, None]
        r0 = np.where(self.v, self.r, 0.0)
        m0 = np.where(self.v, np.nan_to_num(self.m)[:, None], 0.0)
        self.P_v, self.P_r, self.P_m = _prefix(self.v), _prefix(r0), _prefix(m0)
        self.P_rr, self.P_mm, self.P_rm = _prefix(r0 * r0), _prefix(m0 * m0), _prefix(r0 * m0)
        self.P_inv = _prefix(~self.v)                       # stock or market invalid
        self.P_sinv = _prefix(~self.valid)                  # stock invalid only
        rs = np.where(self.valid, self.r, 0.0)
        self.P_log = _prefix(np.log1p(np.maximum(rs, -1 + 1e-15)))
        self.P_neg1 = _prefix(self.valid & (self.r <= -1))
        self.P_mkt = _prefix(np.nan_to_num(self.m))
        self.P_mres = _prefix((~mv).astype(float))
        iv = self.ind_valid & self.valid
        self.P_ind = _prefix(np.where(iv, self.ind_ar, 0.0))
        self.P_iinv = _prefix(~iv)
        self.P_rawm = _prefix(np.where(self.v, self.r - np.nan_to_num(self.m)[:, None], 0.0))
        self.P_member_out = _prefix(~self.member)
        self.T = len(self.calendar)

    def cols(self, permnos):
        return np.array([self.lookup.get(int(p), -1) for p in permnos])

    def wsum(self, P, lo, hi, c):
        """Sum of rows lo..hi (inclusive) of a prefix array for columns c (vectorized)."""
        ok = (lo >= 0) & (hi < self.T) & (lo <= hi) & (c >= 0)
        lo_, hi_, c_ = np.clip(lo, 0, self.T), np.clip(hi + 1, 0, self.T), np.clip(c, 0, len(self.permnos) - 1)
        if P.ndim == 1:
            return np.where(ok, P[hi_] - P[lo_], np.nan), ok
        return np.where(ok, P[hi_, c_] - P[lo_, c_], np.nan), ok


@dataclass
class NewsPanel:
    """Filtered RavenPack observations per (session, PERMNO); complete through `coverage_end_idx`."""
    n: np.ndarray
    n_ess: np.ndarray
    s_ess: np.ndarray
    ss_ess: np.ndarray
    coverage_end_idx: int

    def __post_init__(self):
        self.P_n, self.P_ne, self.P_s, self.P_ss = map(_prefix, (self.n, self.n_ess, self.s_ess, self.ss_ess))
        t = np.arange(self.n.shape[0])[:, None]
        self.last = np.maximum.accumulate(np.where(self.n > 0, t, -1), axis=0)


def aggregate_news(permno, ts_utc, ess, panel_calendar_closes_ns, lookup, shape):
    """Session = first session whose close is strictly after the vendor receipt time."""
    n = np.zeros(shape)
    ne, s, ss = np.zeros(shape), np.zeros(shape), np.zeros(shape)
    t = np.searchsorted(panel_calendar_closes_ns, np.asarray(ts_utc, dtype='int64'), side='right')
    c = np.array([lookup.get(int(p), -1) for p in permno])
    ok = (t < shape[0]) & (c >= 0)
    t, c, e = t[ok], c[ok], np.asarray(ess, dtype=float)[ok]
    np.add.at(n, (t, c), 1)
    has = np.isfinite(e)
    np.add.at(ne, (t[has], c[has]), 1)
    np.add.at(s, (t[has], c[has]), e[has])
    np.add.at(ss, (t[has], c[has]), e[has] ** 2)
    return n, ne, s, ss


# ======================================================================= market model
def market_model(p, idx, c):
    lo, hi = idx + EST_WINDOW[0], idx + EST_WINDOW[1]
    n, ok = p.wsum(p.P_v, lo, hi, c)
    sx, _ = p.wsum(p.P_m, lo, hi, c)
    sy, _ = p.wsum(p.P_r, lo, hi, c)
    sxx, _ = p.wsum(p.P_mm, lo, hi, c)
    syy, _ = p.wsum(p.P_rr, lo, hi, c)
    sxy, _ = p.wsum(p.P_rm, lo, hi, c)
    with np.errstate(divide='ignore', invalid='ignore'):
        den = n * sxx - sx * sx
        beta = (n * sxy - sx * sy) / den
        alpha = (sy - beta * sx) / n
        ssr = syy - 2 * alpha * sy - 2 * beta * sxy + n * alpha ** 2 + 2 * alpha * beta * sx + beta ** 2 * sxx
        sigma = np.sqrt(np.maximum(ssr, 0) / (n - 2))
    good = ok & (n >= MIN_EST_OBS) & (den > 0)
    return pd.DataFrame(dict(mm_alpha=np.where(good, alpha, np.nan), beta=np.where(good, beta, np.nan),
                             sigma_idio=np.where(good, sigma, np.nan), est_obs=np.where(ok, n, 0)))


def window_ar(p, idx, c, a, b, alpha, beta):
    """Market-model abnormal return summed over sessions idx+a..idx+b; NaN unless every day observed."""
    lo, hi = idx + a, idx + b
    bad, ok = p.wsum(p.P_inv, lo, hi, c)
    sr, _ = p.wsum(p.P_r, lo, hi, c)
    sm, _ = p.wsum(p.P_m, lo, hi, c)
    days = hi - lo + 1
    val = sr - alpha * days - beta * sm
    return np.where(ok & (bad == 0) & np.isfinite(alpha) & np.isfinite(beta), val, np.nan), ok


def alpha_for_residual(alpha, subtract_alpha=True):
    """v1.2 residual r - alpha - beta*m (subtract_alpha=True) or v1.3 V1/V2 residual r - beta*m (False).

    The v1.3 residual keeps the same missingness: it exists only where the market model was estimable.
    """
    alpha = np.asarray(alpha, dtype=float)
    return alpha if subtract_alpha else np.where(np.isfinite(alpha), 0.0, np.nan)


def residual_features(p, idx, c, alpha, beta, sigma):
    """All features built on the market-model residual (spec 3.2 / 3.3 inputs), for the alpha actually subtracted."""
    ar01, _ = window_ar(p, idx, c, 0, 1, alpha, beta)
    ar0, _ = window_ar(p, idx, c, 0, 0, alpha, beta)
    run, _ = window_ar(p, idx, c, -10, -1, alpha, beta)
    cont, _ = window_ar(p, idx, c, PROFILE_CONT[0], PROFILE_CONT[1], alpha, beta)
    with np.errstate(divide='ignore', invalid='ignore'):
        return pd.DataFrame(dict(ar01=ar01, sar01=ar01 / (sigma * np.sqrt(2)), ar_day0=ar0, runup=run / sigma,
                                 _cont21=cont / sigma))   # _cont21: profile input only, never a feature of its own event


def window_hpr(p, idx, c, a, b):
    lo, hi = idx + a, idx + b
    bad, ok = p.wsum(p.P_sinv, lo, hi, c)
    lg, _ = p.wsum(p.P_log, lo, hi, c)
    neg, _ = p.wsum(p.P_neg1, lo, hi, c)
    val = np.where(neg > 0, -1.0, np.expm1(lg))
    return np.where(ok & (bad == 0), val, np.nan)


def _slice_stat(arr, idx, c, a, b, fn, min_obs):
    out = np.full(len(idx), np.nan)
    T = arr.shape[0]
    for k, (i, j) in enumerate(zip(idx, c)):
        lo, hi = i + a, i + b
        if j < 0 or lo < 0 or hi >= T:
            continue
        x = arr[lo:hi + 1, j]
        x = x[np.isfinite(x)]
        if len(x) >= min_obs:
            out[k] = fn(x)
    return out


def liquidity_features(p, idx, c):
    pos_vol = np.where(p.vol > 0, p.vol, np.nan)
    rxn = _slice_stat(pos_vol, idx, c, 0, 1, np.mean, 2)
    base = _slice_stat(pos_vol, idx, c, -60, -11, np.median, 30)
    with np.errstate(divide='ignore', invalid='ignore'):
        illiq = np.where(p.valid & (p.dvol > 0), np.abs(p.r) / p.dvol * 1e6, np.nan)
        turn = np.where((p.dvol > 0) & (p.cap > 0), p.dvol / p.cap, np.nan)
        abn_vol01 = np.log(rxn / base)
        amihud = _slice_stat(illiq, idx, c, -21, -1, np.mean, 15)
        dvol60 = _slice_stat(np.where(p.dvol > 0, p.dvol, np.nan), idx, c, -60, -1, np.median, 40)
        t21 = _slice_stat(turn, idx, c, -21, -1, np.mean, 15)
        t252 = _slice_stat(turn, idx, c, -252, -22, np.median, 120)
        abn_turn = np.log(t21 / t252)
    return pd.DataFrame(dict(abn_vol01=abn_vol01, amihud21=amihud, dollar_volume_median60=dvol60, abn_turnover21=abn_turn))


def size_terciles(p):
    """Daily tercile breakpoints of lagged cap among PIT members (used for profile groups)."""
    q = np.full((p.T, 2), np.nan)
    for t in range(p.T):
        x = p.size_lag[t][p.member[t] & np.isfinite(p.size_lag[t]) & (p.size_lag[t] > 0)]
        if len(x) >= 30:
            q[t] = np.quantile(x, [1 / 3, 2 / 3])
    return q


# ======================================================================= news X
def news_features(p, news, idx, c):
    out = {}
    member_bad_all, ok_all = p.wsum(p.P_member_out, idx + X_BASE[0], idx + X_RXN[1], c)
    base_n, okb = p.wsum(news.P_n, idx + X_BASE[0], idx + X_BASE[1], c)
    base_days = X_BASE[1] - X_BASE[0] + 1
    rate = base_n / base_days
    pre_member_ok = ok_all & (member_bad_all == 0)
    for name, (a, b) in (('pre', X_PRE), ('rxn', X_RXN)):
        n, ok = p.wsum(news.P_n, idx + a, idx + b, c)
        ne, _ = p.wsum(news.P_ne, idx + a, idx + b, c)
        s, _ = p.wsum(news.P_s, idx + a, idx + b, c)
        ss, _ = p.wsum(news.P_ss, idx + a, idx + b, c)
        covered = pre_member_ok & okb & ((idx + b) <= news.coverage_end_idx)
        days = b - a + 1
        with np.errstate(divide='ignore', invalid='ignore'):
            out[f'x_cnt_abn_{name}'] = np.where(covered, np.log1p(n) - np.log1p(rate * days), np.nan)
            out[f'x_n_{name}'] = np.where(covered, n, np.nan)
            out[f'x_ess_frac_{name}'] = np.where(covered & (n > 0), ne / n, np.nan)
            mean = s / ne
            out[f'x_ess_mean_{name}'] = np.where(covered & (ne > 0), mean, np.nan)
            out[f'x_ess_missing_{name}'] = np.where(covered, (ne == 0).astype(float), np.nan)
            var = (ss - ne * mean ** 2) / (ne - 1)
            out[f'x_ess_disp_{name}'] = np.where(covered & (ne >= 2), np.sqrt(np.maximum(var, 0)), np.nan)
        if name == 'rxn':
            out['x_overlap'] = np.where(covered, (n > 0).astype(float), np.nan)
    Tn = news.last.shape[0]
    inside = (idx - 1 >= 0) & (idx - 1 < Tn) & (c >= 0)
    prev = np.where(inside, news.last[np.clip(idx - 1, 0, Tn - 1), np.clip(c, 0, None)], -1)
    gap = idx - prev
    out['x_days_since'] = np.where(pre_member_ok & (prev >= 0) & (gap <= -X_BASE[0]), gap, np.nan)
    return pd.DataFrame(out)


# ======================================================================= macro (R4)
def macro_shocks(macro, yields, sessions):
    """R4: yield change from the close of the last session before release to the day0 close."""
    y = yields.set_index('date').sort_index()
    rel = pd.to_datetime(macro.release_date)
    pre = sessions[np.clip(sessions.searchsorted(rel, side='left') - 1, 0, len(sessions) - 1)]

    def asof(col, dates, max_gap=3):
        s = y[col].dropna()
        pos = s.index.searchsorted(dates, side='right') - 1
        vals = np.where(pos >= 0, s.to_numpy()[np.clip(pos, 0, None)], np.nan)
        gap = (pd.DatetimeIndex(dates) - s.index[np.clip(pos, 0, None)]).days
        return np.where((pos >= 0) & (gap <= max_gap), vals, np.nan)
    out = macro[['event_id', 'event_code', 'release_date', 'day0']].copy()
    out['shock_pre_date'] = pre
    for col, name in (('dgs2', '2y'), ('dgs10', '10y')):
        out[f'yield_change_{name}'] = asof(col, pd.DatetimeIndex(out.day0)) - asof(col, pd.DatetimeIndex(pre))
    out['policy_shock_2y'] = np.where(out.event_code.eq('M1'), out.yield_change_2y, np.nan)
    out['policy_shock_10y'] = np.where(out.event_code.eq('M1'), out.yield_change_10y, np.nan)
    out['nfp_shock_mkt'] = np.where(out.event_code.eq('M2'), out.yield_change_2y, np.nan)
    out['nfp_surprise_data'] = np.nan   # no verifiable consensus source (spec 1.3): kept missing
    return out


def recent_macro(idx_tau, macro_idx, macro_value, window=RECENT_MACRO_SESSIONS):
    """Sum of macro shocks whose day0 lies in the `window` sessions ending at tau, plus indicator."""
    order = np.argsort(macro_idx)
    mi, mv = np.asarray(macro_idx)[order], np.nan_to_num(np.asarray(macro_value, dtype=float)[order])
    P = np.r_[0, np.cumsum(mv)]
    lo = np.searchsorted(mi, idx_tau - window + 1, side='left')
    hi = np.searchsorted(mi, idx_tau, side='right')
    return P[hi] - P[lo], (hi - lo) > 0


# ======================================================================= R5
def days_to_next_expected_earnings(events, c1_hist, sessions):
    """Earliest C1 announcement in (tau-364d, tau] known by tau, plus 364 days, in sessions after tau."""
    out = np.full(len(events), np.nan)
    hist = c1_hist.dropna(subset=['anndats']).copy()
    hist['avail_ns'] = pd.to_datetime(hist.actual_available_at, utc=True).astype('int64')
    groups = {p: (g.anndats.to_numpy(dtype='datetime64[ns]'), g.avail_ns.to_numpy()) for p, g in hist.sort_values('anndats').groupby('permno')}
    tau_date = pd.to_datetime(events.tau_date).to_numpy(dtype='datetime64[ns]')
    tau_ns = pd.to_datetime(events.tau_close_utc, utc=True).astype('int64').to_numpy()
    year = np.timedelta64(364, 'D')
    for k, (p, td, tn, it) in enumerate(zip(events.permno.to_numpy(), tau_date, tau_ns, events.idx.to_numpy() + 1)):
        g = groups.get(p)
        if g is None or np.isnat(td):
            continue
        a, av = g
        recent = (av <= tn) & (a <= td) & (a > td - year)
        if recent.any():
            out[k] = sessions.searchsorted(a[recent].min() + year, side='left') - it
    return out


# ======================================================================= profiles
def _prefix_lookup(keys_events, idx_events, keys_hist, idx_hist, values, cutoff):
    """For each event, sums of `values` over history rows with the same key and idx <= event idx - cutoff."""
    res = np.zeros((len(idx_events), values.shape[1] + 1))
    hist = pd.DataFrame({'k': keys_hist, 'i': idx_hist})
    ev = pd.DataFrame({'k': keys_events, 'i': idx_events, 'row': np.arange(len(idx_events))})
    hist_groups = {k: g.index.to_numpy() for k, g in hist.groupby('k', sort=False)}
    for key, rows in ev.groupby('k', sort=False).groups.items():
        hr = hist_groups.get(key)
        if hr is None:
            continue
        order = hr[np.argsort(idx_hist[hr], kind='stable')]
        hi = idx_hist[order]
        P = np.vstack([np.zeros((1, values.shape[1] + 1)), np.cumsum(np.c_[np.ones(len(order)), values[order]], axis=0)])
        er = np.asarray(list(rows))
        k = np.searchsorted(hi, idx_events[er] - cutoff, side='right')
        res[er] = P[k]
    return res


def profiles(ev, size_q):
    """Stock response profiles with empirical-Bayes shrinkage (k=8) toward SIC2 x size-tercile groups.

    A past event f is usable for event e only if its CAR(+2,+21) window and a 5-session embargo end
    by tau_e: idx_f + 21 + 5 <= idx_e + 1.
    """
    cutoff = PROFILE_CONT[1] + EMBARGO - 1
    usable = np.isfinite(ev.sar01.to_numpy()) & np.isfinite(ev.cont21.to_numpy())
    h = ev[usable]
    sgn = np.sign(h.sar01.to_numpy())
    vals = np.c_[np.abs(h.sar01.to_numpy()), sgn * h.cont21.to_numpy(), (sgn * h.cont21.to_numpy() < 0).astype(float)]
    skey_e = ev.permno.astype(str) + '|' + ev.profile_group
    gkey_e = ev.sic2.astype(str) + '|' + ev.size_tercile.astype(str) + '|' + ev.profile_group
    s = _prefix_lookup(skey_e.to_numpy(), ev.idx.to_numpy(), skey_e[usable].to_numpy(), h.idx.to_numpy(), vals, cutoff)
    g = _prefix_lookup(gkey_e.to_numpy(), ev.idx.to_numpy(), gkey_e[usable].to_numpy(), h.idx.to_numpy(), vals, cutoff)
    gvalid = ev.sic2.notna().to_numpy() & ev.size_tercile.notna().to_numpy()
    n, gn = s[:, 0], np.where(gvalid, g[:, 0], 0)
    out = pd.DataFrame({'prof_n': n, 'prof_group_n': gn})
    with np.errstate(divide='ignore', invalid='ignore'):
        for j, name in enumerate(('prof_abs_sar', 'prof_cont21', 'prof_rev_freq'), start=1):
            gm = np.where(gn > 0, g[:, j] / gn, np.nan)
            sm = np.where(n > 0, s[:, j] / n, 0.0)
            out[name] = np.where(n > 0, np.where(np.isfinite(gm), (n * sm + PROFILE_K * gm) / (n + PROFILE_K),
                                                np.nan), gm)
    last_used = _last_used_idx(skey_e.to_numpy(), ev.idx.to_numpy(), skey_e[usable].to_numpy(), h.idx.to_numpy(), cutoff)
    out['prof_last_source_idx'] = last_used
    return out


def _last_used_idx(keys_e, idx_e, keys_h, idx_h, cutoff):
    out = np.full(len(idx_e), -1)
    hist = {}
    for k, i in zip(keys_h, idx_h):
        hist.setdefault(k, []).append(i)
    hist = {k: np.sort(v) for k, v in hist.items()}
    for r, (k, i) in enumerate(zip(keys_e, idx_e)):
        a = hist.get(k)
        if a is None:
            continue
        pos = np.searchsorted(a, i - cutoff, side='right')
        if pos > 0:
            out[r] = a[pos - 1]
    return out


def macro_betas(rows):
    """Slope of a stock's macro-day residual on the shock over past matured macro events (min 12),
    shrunk with k=8 toward the pooled SIC2 x size-tercile slope. Matured: idx_f + 5 <= idx_e + 1."""
    cutoff = EMBARGO - 1
    out = pd.DataFrame(index=rows.index, columns=['macro_beta', 'macro_beta_n', 'macro_beta_group_n'], dtype=float)
    for code, sub in rows.groupby('event_code'):
        x, y = sub.shock.to_numpy(), sub.macro_resp.to_numpy()
        ok = np.isfinite(x) & np.isfinite(y)
        vals = np.c_[x, y, x * y, x * x][ok]
        skey = sub.permno.astype(str).to_numpy()
        gkey = (sub.sic2.astype(str) + '|' + sub.size_tercile.astype(str)).to_numpy()
        s = _prefix_lookup(skey, sub.idx.to_numpy(), skey[ok], sub.idx.to_numpy()[ok], vals, cutoff)
        g = _prefix_lookup(gkey, sub.idx.to_numpy(), gkey[ok], sub.idx.to_numpy()[ok], vals, cutoff)

        def slope(a):
            n, sx, sy, sxy, sxx = a[:, 0], a[:, 1], a[:, 2], a[:, 3], a[:, 4]
            with np.errstate(divide='ignore', invalid='ignore'):
                return (n * sxy - sx * sy) / (n * sxx - sx * sx)
        n, gn = s[:, 0], g[:, 0]
        gvalid = sub.sic2.notna().to_numpy() & sub.size_tercile.notna().to_numpy()
        bs, bg = slope(s), np.where(gvalid & (gn >= MIN_MACRO_EVENTS), slope(g), np.nan)
        beta = np.where(n >= MIN_MACRO_EVENTS, np.where(np.isfinite(bg), (n * bs + PROFILE_K * bg) / (n + PROFILE_K), np.nan), bg)
        out.loc[sub.index, 'macro_beta'] = beta
        out.loc[sub.index, 'macro_beta_n'] = n
        out.loc[sub.index, 'macro_beta_group_n'] = np.where(gvalid, gn, 0)
    return out.astype(float)


# ======================================================================= fundamentals
def revenue_surprise(c1, actuals, estimates, cap_at, clock, max_age_days=90):
    """sue_rev = (SAL actual - consensus) [USD millions] x 1e6 / market cap(day0-5) [USD].

    Same consensus rules as EPS (prior announce and activation dates, age <= 90, latest per analyst,
    currency equal to the actual); revenue totals are not split-affected, so no share-basis step.
    """
    a = actuals.drop_duplicates(['ticker', 'pends', 'anndats', 'value', 'curr_act'])
    a = a[~a.duplicated(['ticker', 'pends'], keep=False)]
    ev = c1[['event_id', 'ticker', 'pends', 'anndats', 'tau_close_utc']].merge(
        a[['ticker', 'pends', 'value', 'curr_act', 'actdats', 'anndats']].rename(columns={'anndats': 'sal_anndats'}),
        on=['ticker', 'pends'], how='left')
    ev['sal_available_at'] = ev.actdats.map(lambda d: next_open_after_day(d, clock))
    e = estimates.rename(columns={c: c + '_est' for c in estimates.columns if c != 'ticker'})
    m = ev.dropna(subset=['value']).merge(e, left_on=['ticker', 'pends'], right_on=['ticker', 'fpedats_est'])
    prior = m.anndats_est.lt(m.anndats) & m.actdats_est.lt(m.anndats) & (m.anndats - m.anndats_est).dt.days.le(max_age_days)
    m = m[prior & m.value_est.notna() & m.report_curr_est.eq(m.curr_act)].copy()
    m['acttims_s'] = m.acttims_est.astype(str)
    m = m.sort_values(['event_id', 'analys_est', 'estimator_est', 'anndats_est', 'actdats_est', 'acttims_s'])
    m = m.drop_duplicates(['event_id', 'analys_est', 'estimator_est'], keep='last')
    m['est_bound'] = m.actdats_est.map(lambda d: next_open_after_day(d, clock))
    g = m.groupby('event_id').agg(rev_consensus=('value_est', 'median'), rev_n=('value_est', 'size'),
                                  rev_est_available=('est_bound', 'max'))
    ev = ev.join(g, on='event_id')
    ev['cap_m5'] = ev.event_id.map(cap_at)
    sue, status = [], []
    for r in ev.itertuples(index=False):
        if pd.isna(r.value):
            status.append('no_sal_actual'); sue.append(np.nan); continue
        if pd.isna(r.rev_consensus):
            status.append('no_comparable_prior_estimate'); sue.append(np.nan); continue
        res = numerical_surprise(
            dict(currency=r.curr_act, unit='USD_millions_total', measure='SAL', period=str(r.pends.date()), share_basis='total',
                 value=r.value, available_at=r.sal_available_at),
            dict(currency=r.curr_act, unit='USD_millions_total', measure='SAL', period=str(r.pends.date()), share_basis='total',
                 value=r.rev_consensus, available_at=r.rev_est_available))
        if pd.isna(res['surprise']):
            status.append(res['status']); sue.append(np.nan); continue
        if r.curr_act != 'USD':
            status.append('actual_not_usd'); sue.append(np.nan); continue
        if not np.isfinite(r.cap_m5) or r.cap_m5 <= 0:
            status.append('market_cap_missing'); sue.append(np.nan); continue
        status.append('computed'); sue.append(res['surprise'] * 1e6 / r.cap_m5)
    ev['sue_rev_raw'] = sue
    ev['sue_rev_status'] = status
    ev['sue_rev_available_by_tau'] = ev.sue_rev_status.eq('computed') & (
        pd.to_datetime(ev.sal_available_at, utc=True) <= pd.to_datetime(ev.tau_close_utc, utc=True))
    ev['sue_rev'] = ev.sue_rev_raw.where(ev.sue_rev_available_by_tau)
    return ev[['event_id', 'sue_rev', 'sue_rev_raw', 'sue_rev_status', 'sue_rev_available_by_tau', 'rev_n', 'value',
               'sal_available_at']].rename(columns={'value': 'sal_actual'})


def sue_history(c1):
    """sue_lag1 and n_consec_beat from strictly earlier announcements of the same stock."""
    x = c1.sort_values(['permno', 'anndats']).copy()
    x['sue_lag1'] = x.groupby('permno').sue_eps_pit.shift(1)
    streak = []
    for _, g in x.groupby('permno', sort=False):
        run = 0
        for v in g.sue_eps_pit:
            streak.append(run)
            run = run + 1 if (np.isfinite(v) and v > 0) else 0
    x['n_consec_beat'] = streak
    return x.set_index('event_id')[['sue_lag1', 'n_consec_beat']]


# ======================================================================= labels
def labels(p, idx, c, alpha, beta, sigma, c1_idx_by_permno, permnos):
    out = {}
    T = p.T
    entry = idx + 2
    entry_ok = (entry < T) & (c >= 0)
    tradable = np.where(entry_ok, p.tradable[np.clip(entry, 0, T - 1), np.clip(c, 0, None)], False)
    for h in HORIZONS:
        lo, hi = idx + 3, idx + 2 + h
        ar, inrange = window_ar(p, idx, c, 3, 2 + h, alpha, beta)
        bad, _ = p.wsum(p.P_inv, lo, hi, c)
        mres, _ = p.wsum(p.P_mres, lo, hi, c)
        ind, _ = p.wsum(p.P_ind, lo, hi, c)
        ibad, _ = p.wsum(p.P_iinv, lo, hi, c)
        raw, _ = p.wsum(p.P_rawm, lo, hi, c)
        scale = sigma * np.sqrt(h)
        status = np.select(
            [c < 0, hi >= T, ~tradable, ~np.isfinite(sigma), mres > 0, bad > 0],
            ['permno_not_in_panel', 'right_censored_beyond_crsp', 'entry_not_tradable', 'estimation_window_insufficient',
             'market_return_missing', 'return_interval_unobserved_or_unresolved'], 'complete')
        ok = status == 'complete'
        with np.errstate(divide='ignore', invalid='ignore'):
            out[f'y{h}'] = np.where(ok, ar / scale, np.nan)
            out[f'y{h}_mkt_adj'] = np.where(ok, raw / scale, np.nan)
            out[f'y{h}_industry'] = np.where(ok & (ibad == 0), ind / scale, np.nan)
        out[f'y{h}_status'] = status
        out[f'y{h}_end_idx'] = hi
        flags = np.zeros(len(idx), dtype=bool)
        for k, (pp, l, u) in enumerate(zip(permnos, lo, hi)):
            a = c1_idx_by_permno.get(pp)
            if a is not None:
                j = np.searchsorted(a, l, side='left')
                flags[k] = j < len(a) and a[j] <= u
        out[f'earnings_in_label_window_{h}'] = flags
    return pd.DataFrame(out)


def training_mask(exec_idx, train_end_idx, horizon=TRAIN_HORIZON, embargo=EMBARGO):
    """Spec section 2: an event may train at T only if exec + 63 sessions + 5 embargo <= T."""
    return np.asarray(exec_idx) + horizon + embargo <= train_end_idx


# ======================================================================= assembly
def size_tercile_column(p, idx, c, size_q):
    """Lagged-cap tercile among PIT members on the day0 panel row (profile / exposure shrinkage group)."""
    ok = (c >= 0) & (idx < p.T)
    ii, cc = np.clip(idx, 0, p.T - 1), np.clip(c, 0, None)
    q = size_q[ii]
    sz = np.where(ok, p.size_lag[ii, cc], np.nan)
    return np.where(np.isfinite(sz) & np.isfinite(q[:, 0]), (sz > q[:, 0]).astype(int) + (sz > q[:, 1]).astype(int), np.nan)


def event_features(ev, p, news, size_q, macro_tbl, subtract_alpha=True):
    """Features for any event rows with columns permno, idx, profile_group, class (plus optional fields)."""
    idx = ev.prow.to_numpy().astype(int)      # panel row of day0
    c = p.cols(ev.permno)
    f = pd.DataFrame(index=ev.index)
    mm = market_model(p, idx, c)
    mm.index = ev.index
    f = f.join(mm)
    a = alpha_for_residual(mm.mm_alpha.to_numpy(), subtract_alpha)
    rf = residual_features(p, idx, c, a, mm.beta.to_numpy(), mm.sigma_idio.to_numpy())
    for col in ('ar01', 'sar01', 'ar_day0', 'runup', '_cont21'):
        f[col] = rf[col].to_numpy()
    f['mkt_day_ret'] = np.where(idx < p.T, p.m[np.clip(idx, 0, p.T - 1)], np.nan)
    for name, (lo, hi) in (('mom_1m', (-21, -1)), ('mom_3m', (-63, -1)), ('mom_6m', (-126, -1)), ('mom_12_1', (-252, -22))):
        f[name] = window_hpr(p, idx, c, lo, hi)
    ok = (c >= 0) & (idx < p.T)
    ii, cc = np.clip(idx, 0, p.T - 1), np.clip(c, 0, None)
    f['log_size_lag'] = np.where(ok, np.log(np.where(p.size_lag[ii, cc] > 0, p.size_lag[ii, cc], np.nan)), np.nan)
    f['sic2'] = np.where(ok, p.sic2[ii, cc], np.nan)
    f['size_tercile'] = size_tercile_column(p, idx, c, size_q)
    liq = liquidity_features(p, idx, c)
    liq.index = ev.index
    f = f.join(liq)
    x = news_features(p, news, idx, c)
    x.index = ev.index
    f = f.join(x)
    return f


def availability_audit(fp, clock_closes):
    """Per feature: the latest information time it uses must be <= tau close (all rows)."""
    T = len(clock_closes)
    tau_ns = pd.to_datetime(fp.tau_close_utc, utc=True).astype('int64').to_numpy()

    def close_of(i):
        i = np.asarray(i)
        return np.where((i >= 0) & (i < T), clock_closes.asi8[np.clip(i, 0, T - 1)], np.iinfo('int64').max)
    idx = fp.idx.to_numpy()
    rules = {
        'pre_event_close_idx-1': (['mm_alpha', 'beta', 'sigma_idio', 'mom_1m', 'mom_3m', 'mom_6m', 'mom_12_1', 'log_size_lag',
                                   'sic2', 'size_tercile', 'amihud21', 'dollar_volume_median60', 'abn_turnover21', 'runup',
                                   'x_cnt_abn_pre', 'x_ess_frac_pre', 'x_ess_mean_pre', 'x_ess_disp_pre', 'x_ess_missing_pre',
                                   'x_days_since', 'days_since_last_same_group'], close_of(idx - 1)),
        'reaction_close_tau': (['ar01', 'sar01', 'abn_vol01', 'x_cnt_abn_rxn', 'x_ess_frac_rxn', 'x_ess_mean_rxn',
                                'x_ess_disp_rxn', 'x_ess_missing_rxn', 'x_overlap', 'agree_state'], close_of(idx + 1)),
        'day0_close': (['ar_day0', 'mkt_day_ret', 'macro_resp', 'policy_shock_2y', 'policy_shock_10y', 'nfp_shock_mkt',
                        'x_macro_overlap'], close_of(idx)),
        'recent_macro_window_end_tau': (['recent_policy_shock_2y', 'recent_nfp_shock_mkt', 'has_recent_fomc', 'has_recent_nfp'],
                                        close_of(idx + 1)),
        'profile_last_source_event_idx+21': (['prof_n', 'prof_abs_sar', 'prof_cont21', 'prof_rev_freq'],
                                             close_of(np.where(fp.prof_last_source_idx.to_numpy() >= 0,
                                                               fp.prof_last_source_idx.to_numpy() + PROFILE_CONT[1], -10 ** 9))),
        'macro_beta_last_source_<=idx-4': (['macro_beta', 'beta_policy', 'beta_nfp', 'macro_resp_surprise'], close_of(idx - (EMBARGO - 1))),
    }
    rows = []
    for rule, (cols, used) in rules.items():
        used = np.where(used == np.iinfo('int64').max, -2 ** 62, used)
        for col in cols:
            if col not in fp:
                continue
            has = fp[col].notna().to_numpy()
            lag = (used - tau_ns)[has]
            rows.append(dict(feature=col, rule=rule, rows_with_value=int(has.sum()),
                             max_seconds_after_tau=float(lag.max() / 1e9) if has.any() else None,
                             violations=int((lag > 0).sum())))
    for col, at in (('sue_eps_pit', 'actual_available_at'), ('sue_rev', 'sal_available_at'), ('n_analysts', 'actual_available_at'),
                    ('forecast_disp', 'actual_available_at'), ('days_to_next_expected_earnings', 'tau_close_utc')):
        if col in fp and at in fp:
            has = fp[col].notna().to_numpy()
            lag = (pd.to_datetime(fp[at], utc=True).astype('int64').to_numpy() - tau_ns)[has]
            rows.append(dict(feature=col, rule=f'{at}<=tau', rows_with_value=int(has.sum()),
                             max_seconds_after_tau=float(lag.max() / 1e9) if has.any() else None, violations=int((lag > 0).sum())))
    return pd.DataFrame(rows)


def _days_since_previous(keys, idx):
    order = np.lexsort((idx, keys))
    k, i = np.asarray(keys)[order], np.asarray(idx)[order]
    prev = np.r_[np.nan, i[:-1].astype(float)]
    prev[np.r_[True, k[1:] != k[:-1]]] = np.nan
    out = np.empty(len(idx))
    out[order] = i - prev
    return out


def macro_exposure_columns(fp):
    """In place: matured, shrunk macro exposures and the exposure-based surprise for macro x stock rows."""
    mrow = fp['class'].eq('macro')
    mr = fp.loc[mrow, ['permno', 'idx', 'event_code', 'sic2', 'size_tercile', 'macro_resp']].copy()
    mr['shock'] = np.where(mr.event_code.eq('M1'), fp.loc[mrow, 'policy_shock_2y'], fp.loc[mrow, 'nfp_shock_mkt'])
    if len(mr):
        betas = macro_betas(mr)
        fp.loc[mrow, 'macro_beta'] = betas.macro_beta.to_numpy()
        fp.loc[mrow, 'macro_beta_n'] = betas.macro_beta_n.to_numpy()
        fp.loc[mrow, 'macro_beta_group_n'] = betas.macro_beta_group_n.to_numpy()
        fp['beta_policy'] = np.where(fp.event_code.eq('M1'), fp.macro_beta, np.nan)
        fp['beta_nfp'] = np.where(fp.event_code.eq('M2'), fp.macro_beta, np.nan)
        fp['macro_resp_surprise'] = np.where(mrow, fp.macro_resp - fp.macro_beta * mr.reindex(fp.index).shock, np.nan)
    return fp


def agree_state_column(fp):
    """sign(SUE) x sign(SAR) state for C1 earnings rows with both signs nonzero (spec 3.2)."""
    is_c1 = fp.event_kind.eq('earnings').to_numpy()
    s1, s3 = np.sign(fp.sue_eps_pit.to_numpy(float)), np.sign(fp.sar01.to_numpy(float))
    ok = is_c1 & (s1 != 0) & (s3 != 0) & np.isfinite(s1) & np.isfinite(s3)
    txt = np.where(s1 > 0, 'sue_pos', 'sue_neg').astype(object) + np.where(s3 > 0, '_sar_pos', '_sar_neg').astype(object)
    return np.where(ok, txt, None)


def assemble_panels(corp, macro, c1_hist, p, news, shocks, sessions, closes, revenue=None, subtract_alpha=True):
    """Build (feature_panel, label_panel, extras) from revised corporate events and macro events.

    corp: revised corporate events with idx and (for C1) sue_eps, actual_available_at, consensus_std,
    price_m5, n_estimates. macro: verified v1 macro events with idx, event_code, day0. c1_hist: all C1
    announcements (permno, anndats, actual_available_at, idx). sessions/closes: XNYS calendar whose
    prefix is p.calendar.
    """
    S = len(sessions)
    off = int(sessions.searchsorted(p.calendar[0]))
    if not sessions[off:off + p.T].equals(p.calendar):
        raise ValueError('Panel calendar must be a contiguous slice of the XNYS session calendar')

    def at(i, arr):
        i = np.asarray(i)
        return np.where((i >= 0) & (i < S), np.asarray(arr)[np.clip(i, 0, S - 1)], np.datetime64('NaT'))
    corp = corp.copy()
    corp['class'] = 'corporate'
    corp['event_code'] = corp.event_kind
    # Macro event x PIT member stock rows.
    rows = []
    for r in macro.itertuples(index=False):
        if 0 <= r.idx - off < p.T:
            cols = np.flatnonzero(p.member[r.idx - off])
            rows.append(pd.DataFrame(dict(macro_event_id=r.event_id, event_code=r.event_code, idx=r.idx,
                                          permno=p.permnos[cols], has_sep=getattr(r, 'has_sep', np.nan),
                                          has_press_conference=getattr(r, 'has_press_conference', np.nan))))
    mrows = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(columns=['macro_event_id', 'event_code', 'idx', 'permno'])
    mrows['event_id'] = [event_hash('macro_stock', a, b) for a, b in zip(mrows.macro_event_id, mrows.permno)]
    mrows['class'] = 'macro'
    mrows['event_kind'] = mrows.event_code
    mrows['profile_group'] = 'macro'
    mrows['day0_conflict'] = False
    ev = pd.concat([corp, mrows], ignore_index=True)
    ev['idx'] = ev.idx.astype(int)
    ev['permno'] = ev.permno.astype(int)
    ev['day0'] = pd.to_datetime(at(ev.idx, sessions))
    ev['tau_date'] = pd.to_datetime(at(ev.idx + 1, sessions))
    ev['tau_close_utc'] = pd.to_datetime(at(ev.idx + 1, closes.tz_convert(None)), utc=True) if closes.tz is not None else pd.to_datetime(at(ev.idx + 1, closes), utc=True)
    ev['exec_date'] = pd.to_datetime(at(ev.idx + 2, sessions))
    ev['exec_idx'] = ev.idx + 2
    ev['prow'] = ev.idx - off
    size_q = size_terciles(p)
    f = event_features(ev, p, news, size_q, shocks, subtract_alpha=subtract_alpha)
    fp = pd.concat([ev.reset_index(drop=True), f.reset_index(drop=True)], axis=1)
    # Macro shocks, macro responses and same-day overlap flags.
    sh = shocks.set_index('event_id')
    for col in ('policy_shock_2y', 'policy_shock_10y', 'nfp_shock_mkt', 'nfp_surprise_data'):
        fp[col] = fp.macro_event_id.map(sh[col]) if 'macro_event_id' in fp else np.nan
    fp['macro_resp'] = np.where(fp['class'].eq('macro'), fp.ar_day0, np.nan)
    corp_days = set(zip(fp.loc[fp['class'].eq('corporate'), 'permno'], fp.loc[fp['class'].eq('corporate'), 'idx']))
    macro_idx = set(macro.idx)
    fp['x_macro_overlap'] = np.where(fp['class'].eq('corporate'), fp.idx.isin(macro_idx).astype(float),
                                     [float((pp, ii) in corp_days) for pp, ii in zip(fp.permno, fp.idx)])
    mi = shocks.merge(macro[['event_id', 'idx']], on='event_id')
    for name, code, col in (('fomc', 'M1', 'policy_shock_2y'), ('nfp', 'M2', 'nfp_shock_mkt')):
        sub = mi[mi.event_code.eq(code)]
        val, has = recent_macro(fp.idx.to_numpy() + 1, sub.idx.to_numpy(), sub[col].to_numpy())
        fp[f'recent_{"policy_shock_2y" if code == "M1" else "nfp_shock_mkt"}'] = np.where(fp['class'].eq('corporate'), val, np.nan)
        fp[f'has_recent_{name}'] = np.where(fp['class'].eq('corporate'), has.astype(float), np.nan)
    # Macro exposures (only matured past macro events), shrunk toward group slopes.
    fp = macro_exposure_columns(fp)
    # Fundamentals (earnings events with C1 only).
    is_c1 = fp.event_kind.eq('earnings')
    if 'actual_available_at' in fp:
        fp['sue_available_by_tau_v12'] = is_c1 & fp.sue_eps.notna() & (
            pd.to_datetime(fp.actual_available_at, utc=True) <= fp.tau_close_utc)
        fp['sue_eps_pit'] = fp.sue_eps.where(fp.sue_available_by_tau_v12)
        with np.errstate(divide='ignore', invalid='ignore'):
            fp['n_analysts'] = fp.n_estimates.where(fp.sue_available_by_tau_v12)
            fp['forecast_disp'] = (fp.consensus_std / fp.price_m5).where(fp.sue_available_by_tau_v12)
        hist = fp.loc[is_c1, ['event_id', 'permno', 'anndats', 'sue_eps_pit']]
        sh_ = sue_history(hist)
        fp['sue_lag1'] = fp.event_id.map(sh_.sue_lag1)
        fp['n_consec_beat'] = fp.event_id.map(sh_.n_consec_beat)
        if revenue is not None:
            fp = fp.merge(revenue, on='event_id', how='left')
        else:
            fp['sue_rev'] = np.nan
        s1, s2 = np.sign(fp.sue_eps_pit), np.sign(fp.sue_rev)
        fp['surprise_agree'] = np.where((s1 != 0) & (s2 != 0) & s1.notna() & s2.notna(), (s1 == s2).astype(float), np.nan)
        fp['agree_state'] = agree_state_column(fp)
        fp['guide_rev'] = np.nan   # C3 excluded in v1.x (R3)
    for item in ITEMS_FIXED:
        fp['item_' + item.replace('.', '_')] = fp.get('items_fixed', pd.Series('', index=fp.index)).fillna('').str.split(';').map(
            lambda v, i=item: float(i in v))
    timing = fp.get('timing', pd.Series(None, index=fp.index))
    for t in ('BMO', 'intraday', 'AMC', 'non_trading_day'):
        fp['timing_' + t] = np.where(fp['class'].eq('corporate'), timing.eq(t).astype(float), np.nan)
    fp['days_since_last_same_group'] = _days_since_previous((fp.permno.astype(str) + '|' + fp.profile_group + '|' +
                                                             np.where(fp['class'].eq('macro'), fp.event_code, '')).to_numpy(),
                                                            fp.idx.to_numpy())
    fp['days_to_next_expected_earnings'] = days_to_next_expected_earnings(fp, c1_hist, sessions)
    pr = profiles(fp.rename(columns={'_cont21': 'cont21'}), size_q)
    fp = pd.concat([fp, pr], axis=1)
    lab = labels(p, fp.prow.to_numpy(), p.cols(fp.permno), alpha_for_residual(fp.mm_alpha.to_numpy(), subtract_alpha),
                 fp.beta.to_numpy(), fp.sigma_idio.to_numpy(),
                 {k: np.sort(v.to_numpy() - off) for k, v in c1_hist.groupby('permno').idx}, fp.permno.to_numpy())
    lab.insert(0, 'event_id', fp.event_id.to_numpy())
    for h in HORIZONS:
        lab[f'y{h}_end_idx'] = lab[f'y{h}_end_idx'] + off      # global session index
    with np.errstate(invalid='ignore'):
        for h in HORIZONS:
            lab[f'cont{h}'] = np.sign(fp.sar01.to_numpy()) * lab[f'y{h}'].to_numpy()   # analysis only, not a training label
    lab['exec_idx'] = fp.exec_idx.to_numpy()
    lab['class'] = fp['class'].to_numpy()
    lab['event_kind'] = fp.event_kind.to_numpy()
    lab['day0'] = fp.day0.to_numpy()
    fp['sample_split'] = sample_split(fp.day0)
    fp['model_eligible'] = ~fp.day0_conflict.fillna(False).astype(bool) & fp.sample_split.ne('outside')
    lab['sample_split'] = fp.sample_split.to_numpy()
    lab['model_eligible'] = fp.model_eligible.to_numpy()
    fp = fp.drop(columns=['_cont21'])
    return fp, lab, dict(size_terciles=size_q)


RESIDUAL_FEATURES = ['ar01', 'sar01', 'ar_day0', 'runup', 'agree_state', 'macro_resp', 'macro_beta', 'beta_policy', 'beta_nfp',
                     'macro_resp_surprise', 'prof_abs_sar', 'prof_cont21', 'prof_rev_freq']
RESIDUAL_FEATURES_INVARIANT = ['prof_n', 'prof_group_n', 'prof_last_source_idx', 'macro_beta_n', 'macro_beta_group_n']
RESIDUAL_LABELS = [f'y{h}' for h in HORIZONS] + [f'cont{h}' for h in HORIZONS]


def recompute_residual_block(fp, lab, p, off, c1_idx_by_permno, subtract_alpha):
    """Recompute only the residual-dependent columns of a Stage B panel (v1.3 V1/V2); everything else is copied.

    Uses the same functions as assemble_panels, so subtract_alpha=True must reproduce the stored v1.2 panel.
    c1_idx_by_permno holds panel-row indices of C1 day0s. Returns (feature frame, label frame) aligned to fp rows.
    """
    f = fp.copy()
    if not (lab.event_id.to_numpy() == f.event_id.to_numpy()).all():
        raise ValueError('feature and label panels are not row-aligned')
    idx, c = f.prow.to_numpy().astype(int), p.cols(f.permno)
    size_q = size_terciles(p)
    f['size_tercile'] = size_tercile_column(p, idx, c, size_q)   # shrinkage group; not stored in the Stage B panel
    a = alpha_for_residual(f.mm_alpha.to_numpy(), subtract_alpha)
    rf = residual_features(p, idx, c, a, f.beta.to_numpy(), f.sigma_idio.to_numpy())
    for col in ('ar01', 'sar01', 'ar_day0', 'runup'):
        f[col] = rf[col].to_numpy()
    f['macro_resp'] = np.where(f['class'].eq('macro'), f.ar_day0, np.nan)
    f = macro_exposure_columns(f)
    f['agree_state'] = agree_state_column(f)
    pr = profiles(f.assign(cont21=rf._cont21.to_numpy()), size_q)
    for col in pr.columns:
        f[col] = pr[col].to_numpy()
    new = labels(p, idx, c, a, f.beta.to_numpy(), f.sigma_idio.to_numpy(), c1_idx_by_permno, f.permno.to_numpy())
    L = pd.DataFrame({'event_id': f.event_id.to_numpy()})
    with np.errstate(invalid='ignore'):
        for h in HORIZONS:
            L[f'y{h}'] = new[f'y{h}'].to_numpy()
            L[f'cont{h}'] = np.sign(f.sar01.to_numpy()) * L[f'y{h}'].to_numpy()
            for col in (f'y{h}_mkt_adj', f'y{h}_industry', f'y{h}_status', f'earnings_in_label_window_{h}'):
                L[col] = new[col].to_numpy()
    return f[['event_id'] + RESIDUAL_FEATURES + RESIDUAL_FEATURES_INVARIANT].reset_index(drop=True), L


# ======================================================================= adapters from existing infrastructure
def panel_from_context(ctx, liquidity, members):
    """DailyPanel from method.news_event_returns.EventReturnContext (Method A returns, reused unchanged).

    A session counts as an observed single-session return only if the context marks it neither invalid,
    delayed (MP/P-series interval) nor post-terminal cash; multi-period returns are never split.
    """
    cal, perm = ctx.calendar, ctx.permnos
    r = np.diff(ctx.sum, axis=0)
    valid = (np.diff(ctx.bad, axis=0) == 0) & (np.diff(ctx.delayed, axis=0) == 0) & ~ctx.cash & np.isfinite(r)
    ind = np.diff(ctx.industry_ar, axis=0)
    ind_valid = np.diff(ctx.industry_bad, axis=0) == 0
    def piv(col):
        return liquidity.pivot(index='dlycaldt', columns='permno', values=col).reindex(index=cal, columns=perm).to_numpy(dtype=float)
    vol, prc, cap = piv('dlyvol'), np.abs(piv('dlyprc')), piv('dlycap')
    member = np.zeros((len(cal), len(perm)), dtype=bool)
    look = {int(p): j for j, p in enumerate(perm)}
    for row in members.itertuples():
        j = look.get(int(row.permno))
        if j is not None:
            member[(cal >= row.mbrstartdt) & (cal <= row.mbrenddt), j] = True
    return DailyPanel(calendar=pd.DatetimeIndex(cal), permnos=np.asarray(perm), r=r, valid=valid, m=np.asarray(ctx.market, float),
                      tradable=ctx.tradable, ind_ar=ind, ind_valid=ind_valid, vol=vol, dvol=vol * prc, cap=cap,
                      size_lag=np.asarray(ctx.size, float), sic2=np.asarray(ctx.sic, float), member=member)


def load_news(archive_glob, excluded, panel, closes, coverage_end_utc, memory_limit='4GB'):
    """Filtered RavenPack records from the existing event-diagnostics archive (read-only, DuckDB)."""
    import duckdb
    con = duckdb.connect()
    con.execute(f"set memory_limit='{memory_limit}'")
    x = con.execute(f"""with r as (select permno, split_part(native_identity,'|',1) story, first_seen_at, ravenpack_ess,
            event_subtype cat, relevance from read_parquet('{archive_glob}', union_by_name=true)),
        bad as (select distinct permno, story from r where cat in (select unnest(?)))
        select r.permno, epoch_us(r.first_seen_at) ts_us, r.ravenpack_ess from r
        anti join bad on r.permno = bad.permno and r.story = bad.story where r.relevance >= 90""", [list(excluded)]).df()
    stats = con.execute(f"""select count(*) n, max(first_seen_at) mx, min(first_seen_at) mn,
        count(*) filter (where relevance >= 90) n90 from read_parquet('{archive_glob}', union_by_name=true)""").fetchone()
    con.close()
    T = panel.T
    panel_closes = closes[:T].asi8
    arrays = aggregate_news(x.permno.to_numpy(), x.ts_us.to_numpy() * 1000, x.ravenpack_ess.to_numpy(), panel_closes,
                            panel.lookup, (T, len(panel.permnos)))
    end_ns = pd.Timestamp(coverage_end_utc).value
    cov = int(np.searchsorted(panel_closes, end_ns, side='right') - 1)
    info = dict(archive_rows=int(stats[0]), archive_rows_relevance_ge90=int(stats[3]), archive_min=str(stats[2]),
                archive_max=str(stats[1]), x_records_after_filters=int(len(x)), x_records_with_ess=int(np.isfinite(x.ravenpack_ess).sum()),
                coverage_end_utc=str(coverage_end_utc), coverage_end_session=str(panel.calendar[cov]))
    return NewsPanel(*arrays, coverage_end_idx=cov), info
