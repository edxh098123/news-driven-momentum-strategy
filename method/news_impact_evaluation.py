"""News Impact Stage C evaluation (spec section 6 with R6; v1.3 V4 ISO-week demeaning). All statistics are pre-registered."""
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

BLOCK_MONTHS = 3
BOOT_REPS = 1000
SEED = 417
MIN_MONTH_EVENTS = 20
MIN_DAY_EVENTS = 10


def _spearman(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    ok = np.isfinite(a) & np.isfinite(b)
    if ok.sum() < 3 or np.nanstd(a[ok]) == 0 or np.nanstd(b[ok]) == 0:
        return np.nan
    return float(spearmanr(a[ok], b[ok]).statistic)


def iso_week_demean(df, cols, day='tau_date'):
    """v1.3 V4: subtract the ISO-week (of the decision date) mean from each column; rows must already be complete."""
    iso = pd.to_datetime(df[day]).dt.isocalendar()
    key = iso.year.astype(int) * 100 + iso.week.astype(int)
    out = df.copy()
    for c in cols:
        out[c] = df[c].astype(float) - df[c].astype(float).groupby(key.to_numpy()).transform('mean').to_numpy()
    return out


def monthly_pooled_ic(df, pred='prediction', label='y', month='month', min_events=MIN_MONTH_EVENTS, demean=None, day='tau_date'):
    """R6 primary: all OOS events of a decision month ranked together.

    demean='iso_week' (v1.3 V4): restrict to rows with both values, demean prediction and label within the ISO
    week of the decision date, then rank within the month.
    """
    if demean == 'iso_week':
        ok = np.isfinite(df[pred].astype(float)) & np.isfinite(df[label].astype(float))
        df = iso_week_demean(df[ok], [pred, label], day)
    elif demean is not None:
        raise ValueError(demean)
    rows = []
    for m, g in df.groupby(month, sort=True):
        ok = np.isfinite(g[pred]) & np.isfinite(g[label])
        rows.append(dict(month=m, n=int(ok.sum()), ic=_spearman(g.loc[ok, pred], g.loc[ok, label]) if ok.sum() >= min_events else np.nan))
    return pd.DataFrame(rows, columns=['month', 'n', 'ic'])


def daily_ic(df, pred='prediction', label='y', day='tau_date', month='month', min_events=MIN_DAY_EVENTS):
    """R6 secondary: per decision date with >= 10 events, averaged within month."""
    rows = []
    for d, g in df.groupby(day, sort=True):
        ok = np.isfinite(g[pred]) & np.isfinite(g[label])
        if ok.sum() >= min_events:
            rows.append(dict(day=d, month=g[month].iloc[0], n=int(ok.sum()), ic=_spearman(g.loc[ok, pred], g.loc[ok, label])))
    d = pd.DataFrame(rows, columns=['day', 'month', 'n', 'ic'])
    return d.groupby('month').agg(ic=('ic', 'mean'), n=('n', 'sum'), days=('ic', 'size')).reset_index()


def block_bootstrap(series, block=BLOCK_MONTHS, reps=BOOT_REPS, seed=SEED):
    """Moving-block bootstrap of the mean of a monthly series (time order, NaN months dropped)."""
    x = np.asarray(pd.Series(series).dropna(), float)
    n = len(x)
    if n < block + 1:
        return dict(n_months=n, mean=float(x.mean()) if n else np.nan, ci_low=np.nan, ci_high=np.nan, p_value=np.nan, se=np.nan)
    rng = np.random.default_rng(seed)
    starts = np.arange(n - block + 1)
    k = int(np.ceil(n / block))
    means = np.empty(reps)
    for r in range(reps):
        idx = (rng.choice(starts, k)[:, None] + np.arange(block)[None, :]).ravel()[:n]
        means[r] = x[idx].mean()
    p = 2 * min((means <= 0).mean(), (means >= 0).mean())
    return dict(n_months=n, mean=float(x.mean()), ci_low=float(np.quantile(means, .025)), ci_high=float(np.quantile(means, .975)),
                p_value=float(max(p, 1 / reps)), se=float(means.std(ddof=1)))


def bh(p):
    p = np.asarray(p, float)
    n = np.isfinite(p).sum()
    out = np.full(len(p), np.nan)
    ok = np.flatnonzero(np.isfinite(p))
    order = ok[np.argsort(p[ok])]
    q = p[order] * n / np.arange(1, n + 1)
    q = np.minimum.accumulate(q[::-1])[::-1]
    out[order] = np.minimum(q, 1)
    return out


def by(p):
    n = np.isfinite(np.asarray(p, float)).sum()
    c = np.sum(1.0 / np.arange(1, n + 1)) if n else 1.0
    return np.minimum(bh(p) * c, 1)


def quintile_spread(df, pred='prediction', label='y', month='month'):
    d = df[np.isfinite(df[pred]) & np.isfinite(df[label])].copy()
    d['q'] = d.groupby(month)[pred].transform(lambda s: pd.qcut(s.rank(method='first'), 5, labels=False) + 1 if len(s) >= 5 else np.nan)
    means = d.groupby('q')[label].mean()
    monthly = d.pivot_table(index=month, columns='q', values=label, aggfunc='mean')
    spread = (monthly.get(5) - monthly.get(1)) if 5 in monthly and 1 in monthly else pd.Series(dtype=float)
    return means, spread


def calibration(df, pred='prediction', label='y', month='month', bins=10):
    d = df[np.isfinite(df[pred]) & np.isfinite(df[label])].copy()
    d['bin'] = d.groupby(month)[pred].transform(lambda s: pd.qcut(s.rank(method='first'), bins, labels=False) + 1 if len(s) >= bins else np.nan)
    return d.groupby('bin').agg(n=(label, 'size'), mean_prediction=(pred, 'mean'), mean_label=(label, 'mean')).reset_index()


def shuffle_within_date(df, pred='prediction', day='tau_date', reps=200, seed=SEED, label='y', month='month', demean=None):
    """Negative control 2: permute predictions within each decision date (= shuffling feature rows within date),
    then the same IC function as the primary test (including any v1.3 week demeaning)."""
    rng = np.random.default_rng(seed)
    d = df[np.isfinite(df[pred]) & np.isfinite(df[label])].reset_index(drop=True)
    groups = [g.to_numpy() for _, g in d.groupby(day).groups.items()]
    means = []
    for _ in range(reps):
        p = d[pred].to_numpy().copy()
        for g in groups:
            if len(g) > 1:
                p[g] = p[rng.permutation(g)]
        means.append(monthly_pooled_ic(d.assign(_p=p), pred='_p', label=label, month=month, demean=demean, day=day).ic.mean())
    means = np.asarray(means)
    return dict(reps=reps, mean=float(np.nanmean(means)), low=float(np.nanquantile(means, .025)), high=float(np.nanquantile(means, .975)))


def shuffle_contains_zero(r):
    """v1.3 V4 validity check on a shuffle_within_date result."""
    return bool(np.isfinite(r['low']) and np.isfinite(r['high']) and r['low'] <= 0 <= r['high'])


def monthly_difference(a, b):
    """Monthly IC difference a - b over months present (finite) in both series, in time order."""
    a, b = pd.Series(a, dtype=float), pd.Series(b, dtype=float)
    d = (a - b.reindex(a.index)).dropna()
    return d.sort_index()


def pseudo_event_dates(events, macro_idx, sessions, panel_last_idx, seed=SEED, exclusion=5):
    """Negative control 1: one random session per real corporate event, same stock and calendar quarter,
    with no corporate event of that stock within +-5 sessions and not a macro day0."""
    rng = np.random.default_rng(seed)
    q = pd.PeriodIndex(sessions, freq='Q')
    by_quarter = {k: np.flatnonzero(q == k) for k in q.unique()}
    focal = {p: np.sort(g.idx.to_numpy()) for p, g in events.groupby('permno')}
    macro = np.array(sorted(int(i) for i in macro_idx))
    rows, skipped, used = [], 0, {}
    ev = events.sort_values(['permno', 'idx', 'event_id'])
    for r in ev.itertuples(index=False):
        cand = by_quarter[q[r.idx]]
        cand = cand[cand <= panel_last_idx - 2]
        f = focal[r.permno]
        if len(cand):
            pos = np.searchsorted(f, cand)
            left = np.abs(cand - f[np.clip(pos - 1, 0, len(f) - 1)])
            right = np.abs(f[np.clip(pos, 0, len(f) - 1)] - cand)
            near = np.minimum(left, right) <= exclusion
            cand = cand[~near & ~np.isin(cand, macro) & ~np.isin(cand, list(used.get(r.permno, ())))]
        if len(cand) == 0:
            skipped += 1
            continue
        pick = int(rng.choice(cand))
        used.setdefault(r.permno, set()).add(pick)
        rows.append(dict(source_event_id=r.event_id, permno=r.permno, idx=pick, source_kind=r.event_kind))
    return pd.DataFrame(rows), skipped
