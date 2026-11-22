"""Latency Diagnostic (research/LATENCY_DIAGNOSTIC_SPEC.md v1.0): open/close return splits around disclosures.

Descriptive only: no model, no portfolio, no parameter selection. Every statistic is a pre-registered cell.
"""
import numpy as np
import pandas as pd

SPY_PERMNO = 84398
COST = 0.0020
METRICS = ['S1', 'S2', 'S3', 'S4', 'S5', 'S6', 'C0', 'C1', 'C5', 'C21']
CLOSE_WINDOWS = {'S1': (-5, -1), 'S4': (1, 1), 'S5': (2, 5), 'S6': (6, 21)}
EIGHTK_ENTRY = {'BMO': 0, 'intraday': 1, 'AMC': 0, 'non_trading_day': 0}
C1_ENTRY = {'BMO': 0, 'AMC': 0}
EXCLUSION_ORDER = ('open_missing_or_nonpositive', 'close_missing_or_nonpositive', 'close_not_trade_price', 'open_outside_high_low',
                   'return_not_single_session')


# ======================================================================= return split
def split_returns(d):
    """Intraday = close / open - 1; overnight = (1 + RET) / (1 + intraday) - 1, so (1+ovn)(1+intra) = 1 + RET.

    d: dlyopen, dlyhigh, dlylow, dlyprc, dlyprcflg, dlyret, valid (observed single-session return), dlyfacprc,
    dlycumfacpr, prev_cumfacpr. Returns r_intra, r_ovn, excluded (first failing rule or ''), split_flag.
    """
    o, c = d.dlyopen.astype(float), d.dlyprc.astype(float)
    hi, lo = d.dlyhigh.astype(float), d.dlylow.astype(float)
    rules = {
        'open_missing_or_nonpositive': ~(o > 0),
        'close_missing_or_nonpositive': ~(c > 0),
        'close_not_trade_price': d.dlyprcflg.fillna('').ne('TR'),
        'open_outside_high_low': ~((o >= lo) & (o <= hi)),
        'return_not_single_session': ~(d.valid.astype(bool) & np.isfinite(d.dlyret.astype(float))),
    }
    reason = pd.Series('', index=d.index, dtype=object)
    for k in reversed(EXCLUSION_ORDER):          # first rule in EXCLUSION_ORDER wins
        reason = reason.mask(rules[k], k)
    ok = reason.eq('')
    with np.errstate(divide='ignore', invalid='ignore'):
        intra = c / o - 1
        ovn = (1 + d.dlyret.astype(float)) / (1 + intra) - 1
    changed = d.prev_cumfacpr.notna() & (d.dlycumfacpr.astype(float) != d.prev_cumfacpr.astype(float))
    split = d.dlyfacprc.astype(float).ne(1) | changed
    return pd.DataFrame(dict(r_intra=intra.where(ok), r_ovn=ovn.where(ok), excluded=reason, split_flag=split.fillna(False)), index=d.index)


def previous_cumfacpr(prices):
    """dlycumfacpr of the previous CRSP row of the same PERMNO."""
    p = prices.sort_values(['permno', 'dlycaldt'])
    return p.groupby('permno').dlycumfacpr.shift(1).reindex(prices.index)


# ======================================================================= entry
def entry_offset(event_kind, timing):
    """Sessions from day0 to the entry open (None = not analyzed)."""
    if event_kind == 'earnings':
        return C1_ENTRY.get(timing)
    if event_kind == '8k_other':
        return EIGHTK_ENTRY.get(timing)
    return None


def announced_before_open(ts_utc, entry_open_utc):
    t, o = pd.to_datetime(ts_utc, utc=True), pd.to_datetime(entry_open_utc, utc=True)
    return (t < o).fillna(False).to_numpy() if hasattr(t, 'fillna') else bool(t < o)


# ======================================================================= groups and inference
def within_year_groups(values, years, k):
    """1..k quantile groups by rank within each calendar year (NaN stays NaN)."""
    v = pd.Series(values, dtype=float)
    y = pd.Series(np.asarray(years))
    out = pd.Series(np.nan, index=v.index)
    for yr in y.dropna().unique():
        m = y.eq(yr).to_numpy() & v.notna().to_numpy()
        if m.sum() >= k:
            out[m] = pd.qcut(v[m].rank(method='first'), k, labels=False) + 1
    return out


def clustered_mean(x, clusters):
    """Mean with a cluster-robust SE: G/(G-1) * sum_g (sum_i (x_i - mean))^2 / n^2; 95% interval mean +- 1.96 SE."""
    from scipy.stats import norm
    x = np.asarray(x, float)
    g = np.asarray(clusters)
    ok = np.isfinite(x)
    x, g = x[ok], g[ok]
    n = len(x)
    if n < 2:
        return dict(n=n, clusters=int(len(set(g))), mean=float(x.mean()) if n else np.nan, median=float(np.median(x)) if n else np.nan,
                    se=np.nan, ci_low=np.nan, ci_high=np.nan, p_value=np.nan)
    m = x.mean()
    s = pd.Series(x - m).groupby(g).sum().to_numpy()
    G = len(s)
    se = np.sqrt(G / (G - 1) * np.sum(s ** 2)) / n if G > 1 else np.nan
    z = m / se if se and np.isfinite(se) and se > 0 else np.nan
    return dict(n=int(n), clusters=int(G), mean=float(m), median=float(np.median(x)), se=float(se),
                ci_low=float(m - 1.96 * se), ci_high=float(m + 1.96 * se), p_value=float(2 * norm.sf(abs(z))) if np.isfinite(z) else np.nan)


def bh(p):
    p = np.asarray(p, float)
    out = np.full(len(p), np.nan)
    ok = np.flatnonzero(np.isfinite(p))
    order = ok[np.argsort(p[ok])]
    q = p[order] * len(ok) / np.arange(1, len(ok) + 1)
    out[order] = np.minimum(np.minimum.accumulate(q[::-1])[::-1], 1)
    return out


# ======================================================================= segments and cells
def capturable(seg):
    """C(h) from segment columns (any missing component -> missing)."""
    return pd.DataFrame({'C0': seg.S3, 'C1': seg.S3 + seg.S4, 'C5': seg.S3 + seg.S4 + seg.S5, 'C21': seg.S3 + seg.S4 + seg.S5 + seg.S6})


def cell_mask(frame, cell):
    if cell['stratum'] == 'all':
        return pd.Series(True, index=frame.index)
    if cell['stratum'] == 'item':
        return frame['item_' + cell['level'].replace('.', '_')].eq(1)
    return frame[cell['stratum']].astype(object).eq(cell['level'])


def evaluate_cells(frames, cells):
    """frames: {(part, abnormal): DataFrame with sign columns D1/D2, metric columns, stratum labels, entry_date}."""
    rows = []
    for c in cells:
        f = frames[(c['part'], c['abnormal'])]
        m = cell_mask(f, c)
        s = f.loc[m, c['direction']]
        v = f.loc[m, c['metric']]
        ok = s.notna() & (s != 0) & v.notna()
        rows.append(dict(id=c['id'], part=c['part'], abnormal=c['abnormal'], direction=c['direction'], stratum=c['stratum'], level=c['level'],
                         metric=c['metric'], **clustered_mean((s * v)[ok], f.loc[m, 'entry_date'][ok])))
    out = pd.DataFrame(rows)
    out['p_bh'] = bh(out.p_value)
    return out


def pricing_ratio(s2, s345):
    a, b = np.abs(np.asarray(s2, float)), np.abs(np.asarray(s345, float))
    ok = np.isfinite(a) & np.isfinite(b) & ((a + b) > 0)
    r = a[ok] / (a[ok] + b[ok])
    if not len(r):
        return dict(n=0)
    q = np.quantile(r, [.1, .25, .5, .75, .9])
    return dict(n=int(len(r)), p10=float(q[0]), p25=float(q[1]), median=float(q[2]), p75=float(q[3]), p90=float(q[4]),
                mean=float(r.mean()), share_above_half=float((r > 0.5).mean()))


def decision(cells, rules):
    """Registered rules A / B / C on the four C1 beta all-event cells."""
    t = cells.set_index('id')
    out = {}
    for cid in rules['cells']:
        r = t.loc[cid]
        spans = not (r.ci_low > 0 or r.ci_high < 0)
        sub = [t.loc[cid.replace('all=all', f'subperiod={p}')]['mean'] for p in ('2016_2019', '2020_2021', '2022_2025')]
        out[cid] = dict(mean=float(r['mean']), ci_low=float(r.ci_low), ci_high=float(r.ci_high), p_bh=float(r.p_bh), subperiod_means=[float(x) for x in sub],
                        A_condition=bool(r['mean'] < rules['cost'] or spans),
                        B_condition=bool(r['mean'] >= rules['cost'] and not spans and all(x > 0 for x in sub)),
                        C_condition=bool(r.ci_high < 0))
    A = all(v['A_condition'] for v in out.values())
    B = [k for k, v in out.items() if v['B_condition']]
    C = [k for k, v in out.items() if v['C_condition']]
    concl = []
    if A:
        concl.append('A: S&P500 中开盘入场无可捕捉延续；建议转向中盘股，用同一诊断')
    if B:
        concl.append('B: 建议在新样本（时间外或中盘股池）上登记开盘入场策略：' + ', '.join(B))
    if C:
        concl.append('C: 开盘反应过度候选，作为反转假说另行登记：' + ', '.join(C))
    if not A and not B:
        concl.append('不确定：不满足 A，且没有单元格满足 B')
    return dict(cells=out, rule_A=A, rule_B_cells=B, rule_C_cells=C, conclusions=concl)
