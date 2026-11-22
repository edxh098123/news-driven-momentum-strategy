"""News Impact Stage D (spec section 7, v1.3.1): exploratory event-book portfolios from saved OOS predictions.

Independent ledger: method/engine.py rebalances a ranked portfolio back to targets on each formation date, which
is not the section 7 event book (fixed 2% notional at entry, drift, overlapping h-session holds). Returns are the
Method A single-session values of the existing EventReturnContext; nothing here fills, splits or invents returns.
"""
from dataclasses import dataclass, field
import numpy as np
import pandas as pd

NEW_POSITION = 0.02
STOCK_CAP = 0.05
GROSS_CAP = 1.0
BASE_COST = 0.001
TIER_COST = {2: 0.0005, 1: 0.001, 0: 0.002}      # liquidity tercile (2 = most liquid) -> cost per side
MIN_FILL = 1e-6
MIN_PRICE = 5.0
LIQ_WINDOW, LIQ_MIN_OBS = 60, 40


# ======================================================================= returns and flags
@dataclass
class BookReturns:
    """T x N session arrays on the panel calendar (Method A, from EventReturnContext)."""
    calendar: pd.DatetimeIndex
    permnos: np.ndarray
    r: np.ndarray            # value recognized at the session close (0 on stale sessions, full interval on resolution)
    stale: np.ndarray        # pending valuation (MP interval, not yet resolved)
    unresolved: np.ndarray   # unresolved return: a held lot cannot be valued -> strict_incomplete
    cash: np.ndarray         # after a verified terminal value (post-terminal, assumed zero-interest claim)
    tradable: np.ndarray     # executable at the close
    valid: np.ndarray        # observed ordinary single-session return
    lookup: dict = field(init=False)

    def __post_init__(self):
        self.lookup = {int(p): j for j, p in enumerate(self.permnos)}

    @classmethod
    def from_context(cls, ctx):
        r = np.diff(ctx.sum, axis=0)
        bad, delayed = np.diff(ctx.bad, axis=0), np.diff(ctx.delayed, axis=0)
        stale = (bad > 0) & (delayed > 0)
        unresolved = (bad > 0) & (delayed == 0) & ~ctx.cash
        valid = (bad == 0) & (delayed == 0) & ~ctx.cash & np.isfinite(r)
        return cls(calendar=pd.DatetimeIndex(ctx.calendar), permnos=np.asarray(ctx.permnos), r=np.where(np.isfinite(r), r, 0.0),
                   stale=stale, unresolved=unresolved, cash=np.asarray(ctx.cash, bool), tradable=np.asarray(ctx.tradable, bool), valid=valid)


# ======================================================================= liquidity
def rolling_median_dollar_volume(dvol, window=LIQ_WINDOW, min_obs=LIQ_MIN_OBS):
    """T x N median dollar volume over the `window` sessions ending at each session (inclusive)."""
    return pd.DataFrame(dvol).rolling(window, min_periods=min_obs).median().to_numpy()


def monthly_liquidity_table(calendar, member, dvol):
    """Per calendar month: 10th percentile and tercile cut points of the 60-session median dollar volume across PIT
    members at the last session of the previous month (known before any decision of the month)."""
    md = rolling_median_dollar_volume(dvol)
    months = pd.PeriodIndex(calendar, freq='M')
    last = pd.Series(np.arange(len(calendar)), index=months).groupby(level=0).max()
    rows = []
    for m, i in last.items():
        x = md[i][member[i] & np.isfinite(md[i])]
        nxt = str(m + 1)
        rows.append(dict(month=nxt, measured_at=calendar[i], members=int(len(x)),
                         p10=np.quantile(x, .10) if len(x) else np.nan,
                         t1=np.quantile(x, 1 / 3) if len(x) else np.nan, t2=np.quantile(x, 2 / 3) if len(x) else np.nan))
    return pd.DataFrame(rows).set_index('month')


# ======================================================================= orders
def build_orders(pred, attrs, thresholds, liq, price_tau, side):
    """Orders for one model x horizon book.

    pred: event_id, prediction, oos_year. attrs: event_id, permno, prow (panel row of day0), tau_date,
    dollar_volume_median60. thresholds: {oos_year: (p20, p80)}. liq: monthly_liquidity_table. price_tau: |price| at
    the tau close per event_id. side: +1 long (>= P80) or -1 short (<= P20).
    """
    d = pred.merge(attrs, on='event_id', how='left')
    p20 = d.oos_year.map(lambda y: thresholds[int(y)][0])
    p80 = d.oos_year.map(lambda y: thresholds[int(y)][1])
    d['selected'] = (d.prediction >= p80) if side > 0 else (d.prediction <= p20)
    month = pd.to_datetime(d.tau_date).dt.to_period('M').astype(str)
    p10 = month.map(liq.p10)
    d['price_tau'] = d.event_id.map(price_tau)
    d['pass_price'] = d.price_tau >= MIN_PRICE
    d['pass_dollar_volume'] = d.dollar_volume_median60 >= p10
    t1, t2 = month.map(liq.t1), month.map(liq.t2)
    dv = d.dollar_volume_median60
    d['liquidity_tercile'] = np.where(dv.isna() | t1.isna(), np.nan, (dv > t1).astype(int) + (dv > t2).astype(int))
    d['entry_row'] = d.prow + 2
    d['side'] = side
    d['order'] = d.selected & d.pass_price & d.pass_dollar_volume
    return d


# ======================================================================= ledger
class IncompletePath(RuntimeError):
    pass


def run_book(orders, R, h, start_row, end_row, cost_model='base'):
    """Event-book ledger over panel rows start_row (NAV = 1 at that close) .. end_row.

    Returns (daily frame, lots frame, audit dict). Raises nothing for unresolved returns: the book is marked
    strict_incomplete with its cutoff and the daily frame stops at the last fully valued close.
    """
    o = orders[orders.order & (orders.entry_row > start_row) & (orders.entry_row <= end_row)].copy()
    o['col'] = [R.lookup.get(int(p), -1) for p in o.permno]
    key = -o.prediction * o.side
    o = o.assign(_k=key).sort_values(['entry_row', '_k', 'event_id'])
    by_row = {r: g for r, g in o.groupby('entry_row')}
    cost_of = (lambda tier: BASE_COST) if cost_model == 'base' else (lambda tier: TIER_COST.get(int(tier), np.nan) if np.isfinite(tier) else TIER_COST[0])
    cash, lots, closed, rows = 1.0, [], [], []
    audit = dict(status='strict_complete', cutoff=None, unfilled_not_tradable=0, cut_by_stock_cap=0, cut_by_gross_cap=0, cut_by_cash=0,
                 not_filled_no_room=0, delayed_exits=0, stale_lot_sessions=0, locked_terminal_claims=0, filled=0, missing_column=0)
    prev_nav = 1.0
    for t in range(start_row + 1, end_row + 1):
        pnl = 0.0
        # 1. marks
        for L in lots:
            c = L['col']
            if R.unresolved[t, c]:
                audit.update(status='strict_incomplete', cutoff=str(R.calendar[t].date()),
                             reason=f"unresolved return for PERMNO {L['permno']} held by lot {L['event_id']}")
                return pd.DataFrame(rows), pd.DataFrame(closed + lots), audit
            if R.cash[t, c] and not L['locked']:
                L['locked'] = True
                audit['locked_terminal_claims'] += 1
            if R.stale[t, c]:
                audit['stale_lot_sessions'] += 1
            gain = L['value'] * R.r[t, c]
            L['value'] += gain
            pnl += gain
        # 2. exits
        buys = sells = costs = 0.0
        keep = []
        for L in lots:
            if t >= L['exit_due'] and not L['locked']:
                if R.tradable[t, L['col']]:
                    v = L['value']
                    fee = abs(v) * L['cost']
                    cash += v - fee
                    costs += fee
                    sells += abs(v)
                    L.update(exit_row=t, exit_date=R.calendar[t], exit_value=v, exit_cost=fee)
                    closed.append(L)
                    continue
                if t == L['exit_due']:
                    audit['delayed_exits'] += 1
            keep.append(L)
        lots = keep
        # 3. entries
        for e in (by_row[t].itertuples() if t in by_row else ()):
            c = e.col
            if c < 0:
                audit['missing_column'] += 1
                continue
            if not R.tradable[t, c]:
                audit['unfilled_not_tradable'] += 1
                continue
            nav = cash + sum(L['value'] for L in lots)
            same = sum(abs(L['value']) for L in lots if L['col'] == c and L['side'] == e.side)
            gross = sum(abs(L['value']) for L in lots if L['side'] == e.side)
            fee_rate = cost_of(e.liquidity_tercile)
            size = NEW_POSITION * nav
            room_stock, room_gross = STOCK_CAP * nav - same, GROSS_CAP * nav - gross
            room_cash = cash / (1 + fee_rate) if e.side > 0 else np.inf
            s = min(size, room_stock, room_gross, room_cash)
            if s < size - 1e-15:
                audit['cut_by_stock_cap' if s == room_stock else 'cut_by_gross_cap' if s == room_gross else 'cut_by_cash'] += 1
            if s <= MIN_FILL * nav:
                audit['not_filled_no_room'] += 1
                continue
            fee = s * fee_rate
            cash += (-s if e.side > 0 else s) - fee
            costs += fee
            buys += s
            audit['filled'] += 1
            lots.append(dict(event_id=e.event_id, permno=int(e.permno), col=c, side=int(e.side), entry_row=t, entry_date=R.calendar[t],
                             exit_due=t + h, entry_value=s, value=s * e.side, cost=fee_rate, entry_cost=fee, locked=False,
                             target=size, prediction=e.prediction))
        nav = cash + sum(L['value'] for L in lots)
        # 4. reconciliation: NAV change = marked P&L - costs (trades only swap cash and positions)
        if abs((nav - prev_nav) - (pnl - costs)) > 1e-10 * max(1.0, abs(prev_nav)):
            raise IncompletePath(f'ledger does not reconcile at {R.calendar[t].date()}')
        longv = sum(L['value'] for L in lots if L['side'] > 0)
        shortv = sum(L['value'] for L in lots if L['side'] < 0)
        rows.append(dict(date=R.calendar[t], nav=nav, cash=cash, long_value=longv, short_value=shortv, lots=len(lots),
                         stocks=len({L['col'] for L in lots}), locked=sum(L['locked'] for L in lots),
                         pending=int(sum(bool(R.stale[t, L['col']]) for L in lots)), buys=buys, sells=sells, costs=costs, pnl=pnl))
        prev_nav = nav
    return pd.DataFrame(rows), pd.DataFrame(closed + lots), audit


# ======================================================================= benchmarks and metrics
def equal_weight_returns(R, member, start_row, end_row):
    rows = range(start_row + 1, end_row + 1)
    out, excluded = [], []
    for t in rows:
        m = member[t]
        ok = m & R.valid[t]
        out.append(R.r[t][ok].mean() if ok.any() else np.nan)
        excluded.append(1 - ok.sum() / max(m.sum(), 1))
    return pd.Series(out, index=R.calendar[list(rows)]), float(np.mean(excluded))


def path_metrics(ret, market, start_date, end_date):
    """Descriptive metrics of a daily return path (index = session dates)."""
    r = ret.dropna()
    if len(r) == 0:
        return {}
    nav = (1 + r).cumprod()
    days = (pd.Timestamp(end_date) - pd.Timestamp(start_date)).days
    cagr = nav.iloc[-1] ** (365.25 / days) - 1 if nav.iloc[-1] > 0 else -1.0
    vol = r.std(ddof=1) * np.sqrt(252)
    m = market.reindex(r.index)
    ok = m.notna()
    beta = float(np.polyfit(m[ok], r[ok], 1)[0]) if ok.sum() > 2 else np.nan
    dd = nav / np.maximum.accumulate(np.r_[1.0, nav.to_numpy()])[1:] - 1
    return dict(cagr=float(cagr), sharpe=float(r.mean() / r.std(ddof=1) * np.sqrt(252)) if r.std(ddof=1) > 0 else np.nan,
                max_drawdown=float(dd.min()), volatility=float(vol), beta=beta, total_return=float(nav.iloc[-1] - 1), sessions=int(len(r)))


def excess_metrics(a, b, start_date, end_date):
    """Descriptive comparison on the sessions where both paths are valued (common window; ends at the earlier cutoff)."""
    common = a.dropna().index.intersection(b.dropna().index)
    common = common[common <= pd.Timestamp(end_date)]
    if len(common) < 2:
        return dict(ann_excess=np.nan, tracking_error=np.nan, excess_ratio=np.nan, cagr_difference=np.nan, common_end=None, common_sessions=int(len(common)))
    a, b = a.reindex(common), b.reindex(common)
    end = common.max()
    d = a - b
    ma, mb = path_metrics(a, b, start_date, end), path_metrics(b, b, start_date, end)
    te = d.std(ddof=1) * np.sqrt(252)
    return dict(ann_excess=float(d.mean() * 252), tracking_error=float(te), excess_ratio=float(d.mean() * 252 / te) if te > 0 else np.nan,
                cagr_difference=float(ma.get('cagr', np.nan) - mb.get('cagr', np.nan)), common_end=str(end.date()), common_sessions=int(len(common)))


def book_activity(daily):
    d = daily.set_index('date')
    yrs = len(d) / 252
    prev_nav = d.prev_nav if 'prev_nav' in d else d.nav.shift(1).fillna(1.0)
    return dict(avg_lots=float(d.lots.mean()), avg_stocks=float(d.stocks.mean()),
                capital_usage_long=float((d.long_value / d.nav).mean()), capital_usage_short=float((-d.short_value / d.nav).mean()),
                annual_turnover=float(((d.buys + d.sells) / prev_nav).sum() / 2 / yrs), cost_drag=float((d.costs / prev_nav).sum() / yrs),
                max_locked_claims=int(d.locked.max()), pending_lot_sessions=int(d.pending.sum()))
