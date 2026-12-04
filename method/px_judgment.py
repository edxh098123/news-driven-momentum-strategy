"""PX-001 v1.1 section 9: judgment-path handling of missing returns (isolated adapter over the strict handler).

The strict handler (`StrictObserved`, protected) is applied first. Only where it would stop the path does this
adapter apply the registered judgment rules: CRSP dlret; code 500-599 haircut by exchange; code 200-399 cash at the
last valid price; spreading of unhandled multi-period (Pn) returns over their gap sessions. Every intervention is
recorded. Anything else re-raises and the path is "undecidable". This path is labelled `judgment`, never strict.
"""
import math
import numpy as np
import pandas as pd
from method.missing_returns import Observation, UnresolvedReturn
from experiments.intermediate_long_history import StrictObserved

HAIRCUT = {'NYSE_AMEX': -0.30, 'NASDAQ': -0.55}
EXCHANGE = {'N': 'NYSE_AMEX', 'A': 'NYSE_AMEX', 'Q': 'NASDAQ'}


def spread_table(prices, calendar):
    """(session, permno) -> (value, ex_dividend value, meta) for Pn returns the strict handler cannot track.

    A Pn row at t covers sessions in (dlyprevdt, t]; each gets (1+R)^(1/k)-1. Rows whose gap holds an MP row are
    left to the strict handler (stale marks then one-time recovery)."""
    p = prices[prices.dlyretdurflg.fillna('').str.match(r'^P\d+$')]
    mp = set(zip(prices.loc[prices.dlyretmissflg.eq('MP'), 'permno'].astype(int), pd.to_datetime(prices.loc[prices.dlyretmissflg.eq('MP'), 'dlycaldt'])))
    out = {}
    for r in p.itertuples():
        t, prev = pd.Timestamp(r.dlycaldt), pd.to_datetime(r.dlyprevdt, errors='coerce')
        R, Rx = float(r.dlyret) if pd.notna(r.dlyret) else np.nan, float(r.dlyretx) if pd.notna(r.dlyretx) else np.nan
        if pd.isna(prev) or not (math.isfinite(R) and math.isfinite(Rx)) or R <= -1 or Rx <= -1:
            continue
        gap = calendar[(calendar > prev) & (calendar <= t)]
        if len(gap) == 0 or any((int(r.permno), s) in mp for s in gap[:-1]):
            continue
        k = len(gap)
        v, vx = (1 + R) ** (1 / k) - 1, (1 + Rx) ** (1 / k) - 1
        for s in gap:
            out[(s, int(r.permno))] = (v, vx, dict(rule=4, flag=r.dlyretdurflg, recovery_date=t, prev_date=prev, gap_sessions=k, reported_return=R))
    return out


def delisting_table(ciz, legacy, exchange_hist):
    """permno -> dict(dlret, code, exchange) from CIZ stkdelists.delret, legacy dsedelist.dlret/dlstcd and the
    exchange in effect on the delisting date."""
    out = {}
    leg = legacy.copy() if legacy is not None else pd.DataFrame(columns=['permno', 'dlstdt', 'dlstcd', 'dlret'])
    for r in ciz.itertuples():
        p = int(r.permno)
        out.setdefault(p, {})
        out[p].update(ciz_delret=float(r.delret) if pd.notna(r.delret) else np.nan, delisting_date=pd.to_datetime(r.delistingdt, errors='coerce'))
    for r in leg.itertuples():
        p = int(r.permno)
        out.setdefault(p, {})
        out[p].update(legacy_dlret=float(r.dlret) if pd.notna(r.dlret) else np.nan, code=int(r.dlstcd) if pd.notna(r.dlstcd) else None,
                      legacy_date=pd.to_datetime(r.dlstdt, errors='coerce'))
    if exchange_hist is not None and len(exchange_hist):
        eh = exchange_hist.assign(secinfostartdt=pd.to_datetime(exchange_hist.secinfostartdt), secinfoenddt=pd.to_datetime(exchange_hist.secinfoenddt))
        for p, d in out.items():
            day = d.get('delisting_date') if pd.notna(d.get('delisting_date', pd.NaT)) else d.get('legacy_date')
            x = eh[eh.permno.eq(p)]
            if pd.notna(day):
                x = x[(x.secinfostartdt <= day) & (x.secinfoenddt >= day - pd.Timedelta(days=7))]
            d['primaryexch'] = x.sort_values('secinfoenddt').primaryexch.iloc[-1] if len(x) else None
    return out


class JudgmentHandler(StrictObserved):
    record_positions = True

    def __init__(self, spread, delist, m100=False, max_stale_sessions=10):
        super().__init__(None, max_stale_sessions=max_stale_sessions)
        self.spread, self.delist, self.m100 = spread, delist, m100
        self.used_500_599 = False

    def _event(self, item, **kw):
        self.events.append({**item, **kw, 'assumed': True, 'path_rule': 'judgment_m100' if self.m100 else 'judgment'})

    def process(self, permno, date, previous_date, total, ex_dividend, missing_flag, duration, delisted, previous_price_date=None,
                settlement_return=None, settlement_known_at=None):
        date = pd.Timestamp(date)
        item = {'date': date, 'permno': int(permno), 'flag': '' if pd.isna(missing_flag) else str(missing_flag), 'duration': '' if pd.isna(duration) else str(duration),
                'scenario': 'judgment'}
        key = (date, int(permno))
        if key in self.spread and permno not in self.pending:
            v, vx, meta = self.spread[key]
            self._event(item, kind='judgment_spread_multiperiod', value_used=v, **meta)
            return Observation(v, vx, 'judgment_spread_multiperiod', bool(delisted) if not pd.isna(delisted) else False, True)
        n0 = len(self.events)
        try:
            return super().process(permno, date, previous_date, total, ex_dividend, missing_flag, duration, delisted, previous_price_date,
                                   settlement_return, settlement_known_at)
        except UnresolvedReturn as exc:
            if 'missing delisting return' not in str(exc):
                raise
            del self.events[n0:]                                   # replace the strict 'unresolved_delisting' record
            d = self.delist.get(int(permno), {})
            code, exch = d.get('code'), EXCHANGE.get(d.get('primaryexch'))
            dl = d.get('ciz_delret') if pd.notna(d.get('ciz_delret', np.nan)) else d.get('legacy_dlret', np.nan)
            base = dict(item, code=code, primaryexch=d.get('primaryexch'), dlret=dl)
            if pd.notna(dl) and math.isfinite(dl) and dl >= -1:
                value, rule = float(dl), 1
            elif code is not None and 500 <= code <= 599 and exch is not None:
                value, rule = (-1.0 if self.m100 else HAIRCUT[exch]), 2
                self.used_500_599 = True
            elif code is not None and 200 <= code <= 399:
                value, rule = 0.0, 3
            else:
                self.events.append({**base, 'kind': 'judgment_unresolved', 'assumed': False, 'reason': f'no dlret; code {code}; exchange {d.get("primaryexch")}'})
                raise UnresolvedReturn(f'{date.date()} judgment path: missing delisting return without an applicable rule: {permno} (code {code}, exchange {d.get("primaryexch")})')
            self.pending.pop(permno, None)
            self._event(base, kind='judgment_delisting', rule=rule, value_used=value)
            return Observation(value, value, 'judgment_delisting', True, True)
