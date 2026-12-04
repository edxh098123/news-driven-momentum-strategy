"""PX-001 index momentum tilt (research/PX_001_SPEC.md v1.0): weights and descriptive statistics.

Weights: w_i = w_b,i * max(0, 1 + k * z_i), normalized, 10% single-name cap with proportional redistribution.
Nothing here selects parameters; k, cap, winsorization and schedule are fixed by the specification.
"""
import numpy as np
import pandas as pd

WINSOR_SD = 3.0
CAP = 0.10
BLOCK = 126
REPS = 1000
SEED = 417


def quarter_end_formations(calendar, start, end):
    """Last trading session of March, June, September and December within [start, end]."""
    s = pd.Series(calendar, index=calendar)
    last = pd.DatetimeIndex(s.groupby(calendar.to_period('M')).max().values)
    last = last[last.month.isin([3, 6, 9, 12])]
    return last[(last >= pd.Timestamp(start)) & (last <= pd.Timestamp(end))]


def zscores(scores, winsor_sd=WINSOR_SD):
    """Winsorize at mean +- winsor_sd * sd of the raw cross-section, then standardize the winsorized scores."""
    s = pd.Series(scores, dtype=float).dropna()
    if len(s) < 2:
        return pd.Series(0.0, index=s.index)
    mu, sd = s.mean(), s.std(ddof=1)
    w = s.clip(mu - winsor_sd * sd, mu + winsor_sd * sd) if sd > 0 else s
    sd2 = w.std(ddof=1)
    return (w - w.mean()) / sd2 if sd2 > 0 else pd.Series(0.0, index=s.index)


def benchmark_weights(prev_caps):
    """Market-cap weights from previous-session caps; non-positive or missing caps are excluded."""
    c = pd.Series(prev_caps, dtype=float)
    c = c[np.isfinite(c) & (c > 0)]
    return c / c.sum() if len(c) else c


def cap_weights(w, cap=CAP, tol=1e-12, max_iter=1000):
    """Cap single weights; redistribute the excess to uncapped names in proportion to their weights, repeatedly."""
    w = pd.Series(w, dtype=float).copy()
    if len(w) * cap < 1 - 1e-12:
        raise ValueError('cap infeasible for this number of names')
    capped = pd.Series(False, index=w.index)
    for _ in range(max_iter):
        over = (w > cap + tol) & ~capped
        if not over.any():
            break
        excess = float((w[over] - cap).sum())
        w[over] = cap
        capped |= over
        free = ~capped
        base = w[free].sum()
        if base <= 0:
            break
        w[free] += excess * w[free] / base
    return w


def tilt_weights(wb, z, k, cap=CAP):
    """w = wb * max(0, 1 + k z), normalized, capped. Missing z -> 0 (benchmark weight kept)."""
    z = pd.Series(z, dtype=float).reindex(wb.index).fillna(0.0)
    raw = wb * np.maximum(0.0, 1.0 + k * z)
    if raw.sum() <= 0:
        raise ValueError('all tilted weights are zero')
    w = raw / raw.sum()
    return cap_weights(w, cap)


# ======================================================================= statistics
def active_stats(r, b):
    """Annualized active return (mean x 252), tracking error and information ratio of daily returns."""
    d = (pd.Series(r) - pd.Series(b).reindex(pd.Series(r).index)).dropna()
    te = d.std(ddof=1) * np.sqrt(252)
    return dict(active_return=float(d.mean() * 252), tracking_error=float(te), information_ratio=float(d.mean() * 252 / te) if te > 0 else np.nan,
                sessions=int(len(d)))


def block_bootstrap_ir(r, b, block=BLOCK, reps=REPS, seed=SEED):
    """Moving-block bootstrap (block sessions) of the daily active-return IR; 95% percentile interval."""
    d = (pd.Series(r) - pd.Series(b).reindex(pd.Series(r).index)).dropna().to_numpy()
    n = len(d)
    if n < 2 * block:
        return dict(ir_ci_low=np.nan, ir_ci_high=np.nan)
    rng = np.random.default_rng(seed)
    starts = np.arange(n - block + 1)
    k = int(np.ceil(n / block))
    out = np.empty(reps)
    for i in range(reps):
        idx = (rng.choice(starts, k)[:, None] + np.arange(block)[None, :]).ravel()[:n]
        x = d[idx]
        sd = x.std(ddof=1)
        out[i] = x.mean() / sd * np.sqrt(252) if sd > 0 else np.nan
    return dict(ir_ci_low=float(np.nanquantile(out, .025)), ir_ci_high=float(np.nanquantile(out, .975)))


def annual_active(r, b):
    """Calendar-year compounded strategy minus benchmark return."""
    r = pd.Series(r).dropna()
    b = pd.Series(b).reindex(r.index)
    g = pd.DataFrame(dict(r=r, b=b)).groupby(r.index.year)
    t = g.apply(lambda x: pd.Series(dict(strategy=(1 + x.r).prod() - 1, benchmark=(1 + x.b).prod() - 1, sessions=len(x))))
    t['active'] = t.strategy - t.benchmark
    t.index.name = 'year'
    return t


def factor_alpha(r, factors, cols, lags=21):
    """OLS of daily excess returns on the given factors; annualized intercept (x252) with Newey-West HAC SE."""
    x = pd.concat([pd.Series(r).rename('r'), factors[cols + ['rf']]], axis=1).dropna()
    if len(x) < max(30, lags + 3):
        return dict(alpha=np.nan, alpha_se=np.nan, alpha_t=np.nan)
    X = np.column_stack([np.ones(len(x))] + [x[c].to_numpy() for c in cols])
    y = (x.r - x.rf).to_numpy()
    inv = np.linalg.pinv(X.T @ X)
    coef = inv @ X.T @ y
    e = y - X @ coef
    z = X * e[:, None]
    S = z.T @ z
    for L in range(1, lags + 1):
        g = z[L:].T @ z[:-L]
        S += (1 - L / (lags + 1)) * (g + g.T)
    se = float(np.sqrt(max((inv @ S @ inv)[0, 0], 0.0)))
    return dict(alpha=float(coef[0] * 252), alpha_se=se * 252, alpha_t=float(coef[0] / se) if se > 0 else np.nan,
                **{f'loading_{c}': float(v) for c, v in zip(cols, coef[1:])})


def path_metrics(r, market, rf, start, end):
    """CAGR (calendar), Sharpe (excess, sqrt 252), volatility, max drawdown, beta (excess) from daily net returns."""
    x = pd.concat([pd.Series(r).rename('r'), pd.Series(market).rename('m'), pd.Series(rf).rename('rf')], axis=1).dropna()
    if len(x) < 2:
        return {}
    wealth = (1 + x.r).cumprod()
    days = (pd.Timestamp(end) - pd.Timestamp(start)).days / 365.2425
    ex, mx = x.r - x.rf, x.m - x.rf
    return dict(cumulative_return=float(wealth.iloc[-1] - 1), cagr=float(wealth.iloc[-1] ** (1 / days) - 1), volatility=float(x.r.std(ddof=1) * np.sqrt(252)),
                sharpe=float(ex.mean() / ex.std(ddof=1) * np.sqrt(252)), max_drawdown=float((wealth / wealth.cummax().clip(lower=1.0) - 1).min()),
                beta=float(ex.cov(mx) / mx.var(ddof=1)))


# ======================================================================= PX-002 risk-adjusted momentum (research/PX_002_SPEC.md)
MIN_WEEKS, LOOKBACK_WEEKS, MIN_GROUP = 104, 156, 5


def weekly_returns(ret, calendar):
    """Weekly (week ending Friday) compounded total returns; a week with any missing daily return is missing."""
    r = ret.reindex(calendar)
    week = calendar.to_period('W-FRI')
    wk = (1 + r).groupby(week).prod(min_count=1) - 1
    complete = r.notna().groupby(week).all()
    return wk.where(complete)


def weekly_vol(weekly, date, lookback=LOOKBACK_WEEKS, min_weeks=MIN_WEEKS):
    """Annualized std (x sqrt 52) over the last `lookback` complete weeks ending on or before `date`."""
    end = pd.Timestamp(date).to_period('W-FRI')
    if pd.Timestamp(date) < end.end_time.normalize():          # week containing `date` is not complete
        end = end - 1
    w = weekly.loc[:end].tail(lookback)
    n = w.notna().sum()
    return (w.std(ddof=1) * np.sqrt(52)).where(n >= min_weeks)


def excess_momentum(ret, calendar, date, rf, months):
    """Compounded total return between completed month-end marks -(months+2) (excl.) and -2 (incl.), minus compounded rf."""
    marks = pd.Series(calendar, index=calendar).groupby(calendar.to_period('M')).max()
    marks = marks[marks <= date]
    if len(marks) < months + 2:
        return pd.Series(dtype=float)
    left, right = marks.iloc[-(months + 2)], marks.iloc[-2]
    x = ret.loc[(ret.index > left) & (ret.index <= right)]
    f = pd.Series(rf).reindex(x.index)
    if f.isna().any():
        return pd.Series(dtype=float)
    return (1 + x.loc[:, x.notna().all()]).prod() - 1 - ((1 + f).prod() - 1)


def plain_z(s):
    s = pd.Series(s, dtype=float).dropna()
    sd = s.std(ddof=1)
    return (s - s.mean()) / sd if len(s) > 1 and sd > 0 else pd.Series(0.0, index=s.index)


def risk_adjusted_score(r12, r6, sigma):
    """0.5 z(r12/sigma) + 0.5 z(r6/sigma), each a plain cross-sectional z; both required."""
    a = plain_z(r12 / sigma)
    b = plain_z(r6 / sigma)
    idx = a.index.intersection(b.index)
    return 0.5 * a.reindex(idx) + 0.5 * b.reindex(idx)


def industry_groups(codes, scored, min_size=MIN_GROUP):
    """codes: DataFrame (index permno) of hierarchical labels, finest first. Each scored stock gets the finest
    level whose group has >= min_size scored members; otherwise 'ALL'."""
    out = pd.Series('ALL', index=scored, dtype=object)
    remaining = pd.Index(scored)
    for col in codes.columns:
        lab = codes[col].reindex(remaining)
        size = lab.map(lab.value_counts())
        ok = lab.notna() & (size >= min_size)
        out.loc[remaining[ok.to_numpy()]] = (col + ':' + lab[ok].astype(str)).to_numpy()
        remaining = remaining[~ok.to_numpy()]
    return out


def group_standardize(score, groups):
    """Standardize within groups (zero sd -> 0)."""
    s = pd.Series(score, dtype=float).dropna()
    g = pd.Series(groups).reindex(s.index)
    mu = s.groupby(g).transform('mean')
    sd = s.groupby(g).transform(lambda v: v.std(ddof=1) if len(v) > 1 else np.nan)
    return ((s - mu) / sd).where(sd > 0, 0.0).fillna(0.0)
