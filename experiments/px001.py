"""PX-001 driver (research/PX_001_SPEC.md v1.0): index momentum tilt variants, called by experiments/run_px001.py.

Reuses the frozen benchmark's engine, strict missing-return handler, signal functions and data interfaces read only.
The tilt enters through the engine's target_transform hook; no protected file is changed.
"""
import json
import time
from pathlib import Path
import numpy as np
import pandas as pd
import exchange_calendars as xc
from data.collect import DataAccess, build_crsp_flags
from data.news import impact_sources as src
from method import index_tilt as it
from method.engine import run, PathIncomplete
from method.monthly_long_only import momentum_12_1
from method.price_variants import intermediate_signal
from experiments.intermediate_long_history import StrictObserved

ROOT = Path(__file__).resolve().parents[1]
SIGNALS = {'mom_12_1': momentum_12_1, 'intermediate_12_7': intermediate_signal}


class PXHandler(StrictObserved):
    record_positions = True      # same behavior as the frozen benchmark's AuditHandler


def load_data(card, cfg):
    p = card['period']
    warm, end = p['data_warm'], p['end']
    db = DataAccess(cfg['wrds_user'])
    reader = src.CatalogReader(db)
    try:
        members = db.membership(warm, end)
        prices = db.prices(warm, end, warm, audit_actions=True)
        permnos = members.permno.dropna().astype(int).unique().tolist()
        dl = db.delistings(warm, end, permnos)
        bench = db.benchmark(warm, end)
        caps = src.crsp_liquidity(reader, [int(x) for x in sorted(prices.permno.unique())], warm, end)
        table, sel = reader.table('ff', 'factors_daily', ['date', 'mktrf', 'smb', 'hml', 'umd', 'rf'])
        factors = reader.query(f'select {sel} from {table} where date between %(s)s and %(e)s order by date', dict(s=warm, e=end))
        mt = reader.query("select permno, ticker, issuernm, secinfostartdt, secinfoenddt from crsp.stksecurityinfohist where ticker='MTUM' order by secinfostartdt", {})
        mtum = None
        if len(mt):
            mp = [int(x) for x in sorted(mt.permno.astype(int).unique())]     # python ints for the DB driver
            mtum = reader.query('select permno, dlycaldt, dlyret from crsp.dsf_v2 where permno=any(%(p)s) and dlycaldt between %(s)s and %(e)s order by dlycaldt',
                                dict(p=mp, s='2013-01-01', e=end))
        stats = list(db.query_stats)
    finally:
        db.close()
    return dict(members=members, prices=prices, dl=dl, bench=bench, caps=caps, factors=factors, mtum_ids=mt, mtum=mtum, query_stats=stats,
                schema=pd.DataFrame(reader.audit).drop_duplicates())


def run_step(card, out, notes):
    t0 = time.monotonic()
    cfg = json.loads((ROOT / 'config/settings.json').read_text())
    p = card['period']
    START, END = p['start'], p['end']
    d = load_data(card, cfg)
    pd.DataFrame(d['query_stats']).to_csv(out / 'query_timings.csv', index=False)
    d['schema'].to_csv(out / 'schema_audit.csv', index=False)
    sch = xc.get_calendar('XNYS', start=p['data_warm'], end=END).schedule
    calendar = pd.DatetimeIndex(sch.index).tz_localize(None)
    closes = pd.Series(pd.to_datetime(sch.close, utc=True).values, index=calendar).dt.tz_localize('UTC')
    prices, members = d['prices'], d['members']
    ret = prices.pivot(index='dlycaldt', columns='permno', values='dlyret').reindex(calendar).astype(float)
    retx = prices.pivot(index='dlycaldt', columns='permno', values='dlyretx').reindex(calendar).astype(float)
    delisted = prices.assign(f=prices.dlydelflg.eq('Y')).pivot(index='dlycaldt', columns='permno', values='f').reindex(calendar).fillna(False).astype(bool)
    prices['can_trade'] = prices.dlyprc.notna() & (prices.dlyprc.astype(float) > 0) & prices.tradingstatusflg.eq('A') & prices.dlydelflg.ne('Y')
    trad = prices.pivot(index='dlycaldt', columns='permno', values='can_trade').reindex(calendar).fillna(False).astype(bool)
    flags = build_crsp_flags(prices, d['dl'])
    cap = d['caps'].pivot(index='dlycaldt', columns='permno', values='dlycap').reindex(index=calendar, columns=ret.columns).astype(float)
    prev_cap = cap.shift(1)                                        # previous trading session close
    levels = d['bench'].assign(datadate=pd.to_datetime(d['bench'].datadate)).set_index('datadate').prccddiv.astype(float).sort_index()
    market = levels.pct_change(fill_method=None).reindex(calendar)
    fac = d['factors'].assign(date=pd.to_datetime(d['factors'].date)).set_index('date').astype(float).reindex(calendar)
    rf = fac.rf
    required = calendar[(calendar >= pd.Timestamp(START)) & (calendar <= pd.Timestamp(END))]
    cov = dict(market_missing=int(market.reindex(required).isna().sum()), rf_missing=int(rf.reindex(required).isna().sum()),
               umd_missing=int(fac.umd.reindex(required).isna().sum()), sessions=int(len(required)),
               crsp_first=str(prices.dlycaldt.min().date()), crsp_last=str(prices.dlycaldt.max().date()),
               members_rows=int(len(members)), price_permnos=int(prices.permno.nunique()))
    notes['coverage'] = cov
    if cov['market_missing'] or cov['rf_missing']:
        raise SystemExit(f'benchmark or risk-free coverage incomplete: {cov}')
    del prices, d['caps']
    forms = it.quarter_end_formations(calendar, p['first_formation'], END)
    member_mask = {}
    for f in forms:
        member_mask[f] = set(members.loc[(members.mbrstartdt <= f) & (members.mbrenddt >= f), 'permno'].astype(int))
    panels = {}
    for name, fn in SIGNALS.items():
        panels[name] = pd.DataFrame.from_dict({f: fn(ret, calendar, f) for f in forms}, orient='index').reindex(calendar)
    paths, records, daily_hold, form_diag, events, exec_diag = {}, [], [], [], [], []

    def execute(variant, spec, scenario=None):
        k, signal = float(spec['k']), spec['signal']
        handler = PXHandler(scenario, max_stale_sessions=cfg['missing_returns']['max_stale_sessions'])
        tag = f"{variant}|{'strict' if scenario is None else f'delist_{int(-100 * scenario)}pct'}"

        def transform(date, target, rows):
            elig = [q for q in member_mask[date] if q in trad.columns and bool(trad.at[date, q])]
            pending = set(handler.pending)
            elig = [q for q in elig if q not in pending]
            pc = prev_cap.loc[date].reindex(elig)
            wb = it.benchmark_weights(pc)
            score = panels[signal].loc[date].reindex(wb.index)
            z = it.zscores(score)
            w = it.tilt_weights(wb, z, k)
            form_diag.append(dict(variant=tag, formation=date, members=len(member_mask[date]), tradable_members=len(elig),
                                  excluded_missing_cap=int(len(elig) - len(wb)), missing_score=int(score.isna().sum()), names=int((w > 0).sum()),
                                  zero_weight_names=int((w <= 0).sum()), capped_names=int((w >= it.CAP - 1e-9).sum()), max_weight=float(w.max()),
                                  active_share_target=float(0.5 * (w - wb).abs().sum()), top10_target=float(w.sort_values().tail(10).sum())))
            return w[w > 0]

        def selector(sig, eligible, count):
            return pd.Series(dtype=float), len(sig)

        def observe(date, before, after, pnl, nav, previous):
            if date < pd.Timestamp(START):
                return
            pos = after[after > 0]
            w = pos / nav
            mem = [q for q in members.loc[(members.mbrstartdt <= date) & (members.mbrenddt >= date), 'permno'].astype(int) if q in prev_cap.columns]
            wbd = it.benchmark_weights(prev_cap.loc[date].reindex(mem))
            idx = w.index.union(wbd.index)
            act = (w.reindex(idx, fill_value=0) - wbd.reindex(idx, fill_value=0)).abs().sum()
            daily_hold.append(dict(variant=tag, date=date, holdings=int(len(pos)), top10_weight=float(w.sort_values().tail(10).sum()),
                                   active_weight_sum=float(act), active_share=float(act / 2), cash_weight=float(1 - w.sum())))

        err = ''
        try:
            frame, diag = run(ret, trad, members, {signal: panels[signal]}, calendar, closes, str(forms[0].date()), END, kind=signal,
                              frequency='monthly', cost=.001, borrow=0., price_returns=retx, delisted=delisted, missing_handler=handler,
                              crsp_flags=flags, weight_selector=selector, fully_funded=True, formation_schedule=forms, target_transform=transform,
                              observer=observe, allow_partial_orders=True)
            status = 'strict_complete' if scenario is None else 'scenario_complete'
        except PathIncomplete as exc:
            frame, diag, err = exc.frame, exc.diagnostics, str(exc)
            status = 'strict_incomplete' if scenario is None else 'scenario_incomplete'
        frame = frame.loc[START:END] if len(frame) else frame
        paths[tag] = frame
        records.append(dict(variant=variant, scenario='strict' if scenario is None else f'delist_{int(-100 * scenario)}pct', status=status, error=err,
                            sample_end=str(frame.index.max().date()) if len(frame) else None))
        events.extend({**e, 'variant': tag} for e in handler.events)
        if len(diag):
            exec_diag.extend(diag.assign(variant=tag).to_dict('records'))
        return status, err

    for variant, spec in card['variants'].items():
        status, err = execute(variant, spec)
        if status == 'strict_incomplete' and 'missing delisting return' in err:
            for loss in (-.3, -.55, -1.):
                execute(variant, spec, loss)
    notes['runs'] = records
    pd.DataFrame(records).to_csv(out / 'run_status.csv', index=False)
    pd.DataFrame(form_diag).to_csv(out / 'formation_diagnostics.csv', index=False)
    pd.DataFrame(events).to_csv(out / 'missing_events.csv', index=False)
    pd.DataFrame(exec_diag).to_csv(out / 'execution_diagnostics.csv', index=False)
    hold = pd.DataFrame(daily_hold)
    hold.to_csv(out / 'holdings_daily.csv', index=False)

    # Frozen benchmark: saved daily NAV only (not rerun).
    frozen_ret, fzrow = frozen_reference(card)
    bench = market.reindex(required)
    series = {k_: v.net for k_, v in paths.items() if len(v)}
    series['frozen_benchmark'] = frozen_ret.reindex(required)
    series['sp500_tr'] = bench
    nav = pd.DataFrame({k_: (1 + v).cumprod() for k_, v in series.items()})
    nav.to_csv(out / 'daily_nav.csv')
    book = pd.concat([v[['net', 'turnover', 'trade_cost']].assign(series=k_) for k_, v in paths.items() if len(v)])
    book.to_csv(out / 'book_daily.csv')
    turnover = {k_: v[['turnover', 'trade_cost']] for k_, v in paths.items() if len(v)}
    statuses = {f"{x['variant']}|{x['scenario']}": x['status'] for x in records}
    met, annual = compute_metrics(series, statuses, market, rf, fac, card, required, turnover, hold, fzrow)
    met.to_csv(out / 'metrics.csv', index=False)
    annual.to_csv(out / 'annual_active.csv', index=False)
    mref = mtum_reference(d['mtum'], series, market, rf, required)
    if d['mtum'] is not None and len(d['mtum']):
        d['mtum_ids'].to_csv(out / 'mtum_identifier.csv', index=False)
    mref.to_csv(out / 'mtum_reference.csv', index=False)
    notes['seconds'] = round(time.monotonic() - t0, 1)
    return dict(metrics=met, records=records), notes


def frozen_reference(card):
    fz = pd.read_csv(ROOT / card['frozen_reference'].split(' ')[0] / 'derived_daily_nav.csv')
    fz = fz[fz.strategy.eq('annual_long_0_strict')].assign(date=lambda x: pd.to_datetime(x.date)).set_index('date').nav
    row = pd.read_csv(ROOT / 'result/experiments/intermediate_beta_neutral/portfolio_metrics.csv')
    row = row[(row.strategy == 'annual_long') & (row.carry == 0) & (row.scenario == 'strict') & (row.period == '2010_2025')].iloc[0]
    return fz / fz.shift(1).fillna(100.0) - 1, row


def _years(a, b):
    return (pd.Timestamp(b) - pd.Timestamp(a)).days / 365.2425


def compute_metrics(series, statuses, market, rf, fac, card, required, turnover, hold, fzrow):
    """Metrics per series x period. A slice that stops before its period end is reported only up to its own last
    valued session (status partial_to_<date>), never annualized over the full period; a fully observed slice of a
    path that stops later is labelled complete_slice_of_incomplete_path. turnover: {series: DataFrame(turnover,
    trade_cost)} or {series: {period: (total_turnover, total_cost)}} for totals carried from an earlier report."""
    p = card['period']
    bench = market.reindex(required)
    rows, annual = [], []
    periods = [('2010_2025' if p['start'].startswith('2010') else 'full', p['start'], p['end'])] + [tuple(x) for x in card['subperiods']]
    first_full = periods[0][0]
    for name, r in series.items():
        path_status = 'reference' if name in ('frozen_benchmark', 'sp500_tr') else statuses[name]
        for per, a, b in periods:
            x = r[(r.index >= a) & (r.index <= b)].dropna()
            if len(x) < 2:
                rows.append(dict(series=name, period=per, status='no_data', sessions=len(x)))
                continue
            expected = len(required[(required >= a) & (required <= b)])
            complete = len(x) == expected
            start_nav = pd.Timestamp(p['first_formation']) if per == first_full else pd.Timestamp(a) - pd.Timedelta(days=1)
            end = pd.Timestamp(b) if complete else x.index.max()
            if path_status == 'reference':
                status = 'reference'
            elif complete:
                status = path_status if path_status.endswith('_complete') else 'complete_slice_of_incomplete_path'
            else:
                status = f'partial_to_{end.date()}'
            row = dict(series=name, period=per, status=status, path_status=path_status, sessions=len(x), last_valued=str(x.index.max().date()))
            row.update(it.path_metrics(x, market, rf, start_nav, end))
            if name != 'sp500_tr':
                row.update(it.active_stats(x, bench))
                if per == first_full:
                    row.update(it.block_bootstrap_ir(x, bench))
                    aa = it.annual_active(x, bench)
                    if not complete:
                        aa = aa[aa.sessions >= 245]          # calendar years fully valued only
                    row.update(years=int(len(aa)), years_outperformed=int((aa.active > 0).sum()), outperform_share=float((aa.active > 0).mean()))
                    annual.append(aa.assign(series=name).reset_index())
            capm = it.factor_alpha(x, fac.assign(mkt=market - rf), ['mkt'])
            car = it.factor_alpha(x, fac, ['mktrf', 'smb', 'hml', 'umd'])
            row.update(capm_alpha=capm['alpha'], capm_alpha_t=capm['alpha_t'], carhart_alpha=car['alpha'], carhart_alpha_t=car['alpha_t'],
                       carhart_umd_loading=car.get('loading_umd'))
            yrs = _years(start_nav, end)
            t = turnover.get(name)
            if isinstance(t, pd.DataFrame):
                f = t[(t.index >= a) & (t.index <= b)]
                tot_t, tot_c = float(f.turnover.sum()), float(f.trade_cost.sum())
            elif isinstance(t, dict) and per in t:
                tot_t, tot_c = t[per]
            else:
                tot_t = tot_c = None
            if tot_t is not None:
                row.update(annual_turnover=tot_t / yrs, annual_turnover_half=tot_t / yrs / 2, cost_drag=tot_c / yrs)
            if hold is not None and len(hold):
                h = hold[hold.variant.eq(name) & (pd.to_datetime(hold.date) >= a) & (pd.to_datetime(hold.date) <= b)]
                if len(h):
                    row.update(avg_holdings=float(h.holdings.mean()), avg_top10_weight=float(h.top10_weight.mean()),
                               avg_active_weight_sum=float(h.active_weight_sum.mean()), avg_active_share=float(h.active_share.mean()))
            if name == 'frozen_benchmark' and per == first_full and fzrow is not None:
                row.update(annual_turnover=float(fzrow.annualized_turnover), annual_turnover_half=float(fzrow.annualized_turnover / 2),
                           cost_drag=float(fzrow.trade_cost / _years(p['start'], p['end'])), saved_cagr=float(fzrow.cagr), saved_sharpe=float(fzrow.sharpe))
            rows.append(row)
    return pd.DataFrame(rows), (pd.concat(annual, ignore_index=True) if annual else pd.DataFrame())


def mtum_reference(mtum, series, market, rf, required):
    """MTUM total return (reference only) and every series over MTUM's window; a series stopping earlier is cut at its last valued session."""
    if mtum is None or not len(mtum):
        return pd.DataFrame()
    m = mtum.assign(dlycaldt=pd.to_datetime(mtum.dlycaldt)).set_index('dlycaldt').dlyret.astype(float).reindex(required).dropna()
    a = m.index.min()
    bench = market.reindex(required)
    rows = []
    for name, r in list(series.items()) + [('MTUM', m)]:
        x = r.reindex(m.index).dropna()
        if len(x) < 2:
            continue
        end = x.index.max()
        row = dict(series=name, start=str(a.date()), end=str(end.date()), partial=bool(end < m.index.max()))
        row.update({k_: v for k_, v in it.path_metrics(x, market, rf, a - pd.Timedelta(days=1), end).items() if k_ in ('cagr', 'sharpe', 'max_drawdown', 'beta')})
        if name != 'sp500_tr':
            row.update(it.active_stats(x, bench))
        row['sessions'] = len(x)
        rows.append(row)
    return pd.DataFrame(rows)


def correct_offline(out, card):
    """Correct an earlier (pre-fix) step report without any data query. In that report every per-day statistic
    (Sharpe, volatility, drawdown, beta, active return, tracking error, IR and its interval, CAPM/Carhart alpha) was
    already computed on the valued slice only; only CAGR, annualized turnover and cost drag of slices that stop early
    were annualized over the full period, the outperformance count included a partial final year, and status labels
    did not separate complete slices. Those items are recomputed exactly from daily_nav.csv and the earlier totals;
    every other column is carried unchanged. Originals are kept as *_original."""
    out = Path(out)
    nav = pd.read_csv(out / 'daily_nav.csv', index_col=0, parse_dates=True)
    for name in ('metrics.csv', 'annual_active.csv', 'mtum_reference.csv', 'px001_step2_report.md'):
        if (out / name).exists() and not (out / name.replace('.', '_original.', 1)).exists():
            (out / name).rename(out / name.replace('.', '_original.', 1))
    old = pd.read_csv(out / 'metrics_original.csv')
    status = pd.read_csv(out / 'run_status.csv')
    statuses = {f'{r.variant}|{r.scenario}': r.status for r in status.itertuples()}
    p = card['period']
    sch = xc.get_calendar('XNYS', start=p['data_warm'], end=p['end']).schedule
    cal = pd.DatetimeIndex(sch.index).tz_localize(None)
    required = cal[(cal >= pd.Timestamp(p['start'])) & (cal <= pd.Timestamp(p['end']))]
    periods = {'2010_2025' if p['start'].startswith('2010') else 'full': (p['start'], p['end'])}
    periods.update({x[0]: (x[1], x[2]) for x in card['subperiods']})
    first_full = list(periods)[0]
    ret = {c: ((nav[c] / nav[c].shift(1)).fillna(nav[c]) - 1).where(nav[c].notna()) for c in nav.columns}
    bench = ret['sp500_tr']
    rows, annual = [], []
    for r in old.to_dict('records'):
        name, per = r['series'], r['period']
        a, b = periods[per]
        x = ret[name][(ret[name].index >= a) & (ret[name].index <= b)].dropna()
        path_status = 'reference' if name in ('frozen_benchmark', 'sp500_tr') else statuses[name]
        complete = len(x) == len(required[(required >= a) & (required <= b)])
        end = pd.Timestamp(b) if complete else x.index.max()
        start_nav = pd.Timestamp(p['first_formation']) if per == first_full else pd.Timestamp(a) - pd.Timedelta(days=1)
        r['path_status'] = path_status
        r['last_valued'] = str(x.index.max().date())
        r['status'] = ('reference' if path_status == 'reference' else path_status if complete and path_status.endswith('_complete')
                       else 'complete_slice_of_incomplete_path' if complete else f'partial_to_{end.date()}')
        if not complete:
            r['cagr'] = float((1 + x).prod()) ** (1 / _years(start_nav, end)) - 1
        if pd.notna(r.get('annual_turnover')) and name in statuses:
            scale = _years(a, b) / _years(start_nav, end)             # earlier totals were divided by period years a..b
            r['annual_turnover'] *= scale
            r['annual_turnover_half'] *= scale
            r['cost_drag'] *= scale
        if per == first_full and name != 'sp500_tr':
            aa = it.annual_active(x, bench)
            if not complete:
                aa = aa[aa.sessions >= 245]
            r.update(years=int(len(aa)), years_outperformed=int((aa.active > 0).sum()), outperform_share=float((aa.active > 0).mean()))
            annual.append(aa.assign(series=name).reset_index())
        rows.append(r)
    met = pd.DataFrame(rows)
    met.to_csv(out / 'metrics.csv', index=False)
    pd.concat(annual, ignore_index=True).to_csv(out / 'annual_active.csv', index=False)
    mo = out / 'mtum_reference_original.csv'
    if mo.exists() and mo.stat().st_size > 1:
        m = pd.read_csv(mo)
        mt_end = pd.Timestamp(m.loc[m.series.eq('MTUM'), 'end'].iloc[0]) if m.series.eq('MTUM').any() else pd.Timestamp(m.end.max())
        start = pd.Timestamp(m.start.iloc[0])
        fixed = []
        for r in m.to_dict('records'):
            if r['series'] in ret:
                x = ret[r['series']][(ret[r['series']].index >= start) & (ret[r['series']].index <= mt_end)].dropna()
                end = x.index.max()
                r['end'] = str(end.date())
                r['partial'] = bool(end < mt_end)
                if r['partial']:
                    r['cagr'] = float((1 + x).prod()) ** (1 / _years(start - pd.Timedelta(days=1), end)) - 1
            else:
                r['partial'] = False
            fixed.append(r)
        pd.DataFrame(fixed).to_csv(out / 'mtum_reference.csv', index=False)
    return met


def load_factors_and_mtum(card, cfg):
    """Only the two inputs an earlier step run did not save: ff.factors_daily and MTUM daily returns (read only)."""
    p = card['period']
    db = DataAccess(cfg['wrds_user'])
    reader = src.CatalogReader(db)
    try:
        table, sel = reader.table('ff', 'factors_daily', ['date', 'mktrf', 'smb', 'hml', 'umd', 'rf'])
        fac = reader.query(f'select {sel} from {table} where date between %(s)s and %(e)s order by date', dict(s=p['data_warm'], e=p['end']))
        mt = reader.query("select permno from crsp.stksecurityinfohist where ticker='MTUM'", {})
        mp = [int(x) for x in sorted(mt.permno.astype(int).unique())]
        mtum = reader.query('select permno, dlycaldt, dlyret from crsp.dsf_v2 where permno=any(%(p)s) and dlycaldt between %(s)s and %(e)s order by dlycaldt',
                            dict(p=mp, s='2013-01-01', e=p['end'])) if mp else None
    finally:
        db.close()
    return fac, mtum


def regenerate(out, card, fac_raw, mtum, old_turnover_years='period'):
    """Rebuild metrics.csv, annual_active.csv and mtum_reference.csv of an earlier step run from its saved daily NAV,
    holdings and run status (no portfolio rerun). Factor data and MTUM returns are re-read because that run did not
    save them; turnover/cost totals are recovered exactly from the earlier report, whose figures were sum / full-period
    years. Originals are kept as *_original."""
    out = Path(out)
    nav = pd.read_csv(out / 'daily_nav.csv', index_col=0, parse_dates=True)
    series = {c: (nav[c] / nav[c].shift(1)).fillna(nav[c]) - 1 for c in nav.columns}
    series = {c: v.where(nav[c].notna()) for c, v in series.items()}
    p = card['period']
    sch = xc.get_calendar('XNYS', start=p['data_warm'], end=p['end']).schedule
    calendar = pd.DatetimeIndex(sch.index).tz_localize(None)
    required = calendar[(calendar >= pd.Timestamp(p['start'])) & (calendar <= pd.Timestamp(p['end']))]
    market = series['sp500_tr'].reindex(calendar)
    fac = fac_raw.assign(date=pd.to_datetime(fac_raw.date)).set_index('date').astype(float).reindex(calendar)
    rf = fac.rf
    status = pd.read_csv(out / 'run_status.csv')
    statuses = {f'{r.variant}|{r.scenario}': r.status for r in status.itertuples()}
    hold = pd.read_csv(out / 'holdings_daily.csv')
    old = pd.read_csv(out / ('metrics_original.csv' if (out / 'metrics_original.csv').exists() else 'metrics.csv'))
    periods = {'2010_2025' if p['start'].startswith('2010') else 'full': (p['start'], p['end'])}
    periods.update({x[0]: (x[1], x[2]) for x in card['subperiods']})
    turnover = {}
    for r in old.itertuples():
        if r.series in statuses and pd.notna(getattr(r, 'annual_turnover', np.nan)):
            a, b = periods[r.period]
            if old_turnover_years == 'period':     # the earlier (pre-fix) report divided totals by period years a..b
                y = _years(a, b)
            else:                                  # 'nav': divided by years from the start NAV to the last valued session
                first = r.period == list(periods)[0]
                y = _years(card['period']['first_formation'] if first else pd.Timestamp(a) - pd.Timedelta(days=1),
                           b if str(r.status).find('partial') < 0 else r.last_valued)
            turnover.setdefault(r.series, {})[r.period] = (float(r.annual_turnover) * y, float(r.cost_drag) * y)
    _, fzrow = frozen_reference(card)
    for name in ('metrics.csv', 'annual_active.csv', 'mtum_reference.csv', 'px001_step2_report.md'):
        if (out / name).exists() and not (out / name.replace('.', '_original.', 1)).exists():
            (out / name).rename(out / name.replace('.', '_original.', 1))
    met, annual = compute_metrics(series, statuses, market, rf, fac, card, required, turnover, hold, fzrow)
    met.to_csv(out / 'metrics.csv', index=False)
    annual.to_csv(out / 'annual_active.csv', index=False)
    mtum_reference(mtum, series, market, rf, required).to_csv(out / 'mtum_reference.csv', index=False)
    return met


def write_report(out, card, notes, integrity, git, regenerated_by=None):
    met = pd.read_csv(out / 'metrics.csv')
    mref = pd.read_csv(out / 'mtum_reference.csv') if (out / 'mtum_reference.csv').exists() and (out / 'mtum_reference.csv').stat().st_size > 1 else pd.DataFrame()
    status = pd.read_csv(out / 'run_status.csv')
    pc = lambda v: '' if v is None or pd.isna(v) else f'{100 * v:.2f}%'
    f2 = lambda v: '' if v is None or pd.isna(v) else f'{v:.2f}'
    full_name = met.period.iloc[0]
    subs = [x[0] for x in card['subperiods']]
    def ir(r):
        return f"{f2(r.get('information_ratio'))} [{f2(r.get('ir_ci_low'))}, {f2(r.get('ir_ci_high'))}]" if pd.notna(r.get('information_ratio')) else '—'
    def hit(r):
        return f"{int(r.years_outperformed)}/{int(r.years)}" if pd.notna(r.get('years')) else '—'
    def sub_active(name, per):
        q = met[(met.series == name) & (met.period == per)]
        if not len(q):
            return ''
        q = q.iloc[0]
        tag = '' if not str(q.status).startswith('partial') else f"（至 {q.last_valued}）"
        return pc(q.get('active_return')) + tag
    L = [f"# PX-001 第二步：2010–2025 描述（{card['exp_id']}）", '',
         f"规格 v1.0（SHA-256 `{card['spec']['sha256'][:16]}…`），Git commit `{git['commit'][:12]}`，工作区{'不干净（diff 已保存）' if git['dirty'] else '干净'}。"
         '描述性结果，**不作为判断依据**（规格第 7 节）；每个变体只运行一次。冻结基准取已保存结果，不重跑。', '']
    if regenerated_by:
        L += [f"> 本报告由 commit `{regenerated_by[:12]}` 从本运行已保存的日 NAV、持仓与运行状态重新生成，未重跑任何组合；原版保留为 `*_original`。原版对中断路径按全期年数年化，现改为只计到各自最后估值日。", '']
    L += ['## 1. 运行状态', '', '| 变体 | 路径 | 状态 | 最后估值日 | 原因 |', '|---|---|---|---|---|']
    L += [f"| {r.variant} | {r.scenario} | {r.status} | {r.sample_end} | {'' if pd.isna(r.error) else r.error} |" for r in status.itertuples()]
    L += ['', '严格路径中断时按项目规则分叉 −30%/−55%/−100% 退市情景；情景是假设，不是 CRSP 实际值，且与严格结果分开报告。', '',
          '数据覆盖：', '', '```json', json.dumps(notes.get('coverage'), indent=1, ensure_ascii=False, default=str), '```', '']
    fullrows = met[met.period.eq(full_name)].set_index('series')
    complete = [s_ for s_ in fullrows.index if fullrows.loc[s_, 'status'] in ('reference',) or str(fullrows.loc[s_, 'status']).endswith('_complete')]
    L += ['## 2. 主表：完整路径（2010–2025）', '',
          '| 组合 | 状态 | CAGR | Sharpe | 最大回撤 | Beta | 主动收益 | 跟踪误差 | IR [95%] | 跑赢年份 | 年换手 | 成本拖累 | 主动收益 2010–20 | 主动收益 2021–25 |',
          '|---|---|---|---|---|---|---|---|---|---|---|---|---|---|']
    for s_ in complete:
        r = fullrows.loc[s_]
        L.append(f"| {s_} | {r.status} | {pc(r.cagr)} | {f2(r.sharpe)} | {pc(r.max_drawdown)} | {f2(r.beta)} | {pc(r.get('active_return'))} | {pc(r.get('tracking_error'))} | {ir(r)} | {hit(r)} | "
                 f"{f2(r.get('annual_turnover'))} | {pc(r.get('cost_drag'))} | {sub_active(s_, subs[0])} | {sub_active(s_, subs[1])} |")
    partial = [s_ for s_ in fullrows.index if s_ not in complete]
    if partial:
        L += ['', '## 3. 中断路径：只报告到最后估值日的部分指标（不与完整期间比较）', '',
              '| 组合 | 状态 | 最后估值日 | CAGR（至截止） | Sharpe | 最大回撤 | Beta | 主动收益 | 跟踪误差 | IR [95%] | 完整年份跑赢 | 年换手 | 成本拖累 |', '|---|---|---|---|---|---|---|---|---|---|---|---|---|']
        for s_ in partial:
            r = fullrows.loc[s_]
            L.append(f"| {s_} | {r.status} | {r.last_valued} | {pc(r.cagr)} | {f2(r.sharpe)} | {pc(r.max_drawdown)} | {f2(r.beta)} | {pc(r.get('active_return'))} | {pc(r.get('tracking_error'))} | {ir(r)} | {hit(r)} | "
                     f"{f2(r.get('annual_turnover'))} | {pc(r.get('cost_drag'))} |")
        L += ['', f'### 中断路径在 {subs[0]} 的完整切片', '', '| 组合 | 状态 | CAGR | Sharpe | 最大回撤 | Beta | 主动收益 | 跟踪误差 | IR | 年换手 |', '|---|---|---|---|---|---|---|---|---|---|']
        for s_ in partial:
            q = met[(met.series == s_) & (met.period == subs[0])]
            if len(q):
                r = q.iloc[0]
                L.append(f"| {s_} | {r.status} | {pc(r.cagr)} | {f2(r.sharpe)} | {pc(r.max_drawdown)} | {f2(r.beta)} | {pc(r.get('active_return'))} | {pc(r.get('tracking_error'))} | {f2(r.get('information_ratio'))} | {f2(r.get('annual_turnover'))} |")
    L += ['', '## 4. Alpha 与持仓结构（全期行；中断路径为至截止日）', '', '| 组合 | 状态 | CAPM alpha (t) | Carhart alpha (t) | UMD 载荷 | 平均持股数 | 前 10 大权重 | 主动权重总和 | 主动份额 |', '|---|---|---|---|---|---|---|---|---|']
    for s_ in fullrows.index:
        r = fullrows.loc[s_]
        L.append(f"| {s_} | {r.status} | {pc(r.get('capm_alpha'))} ({f2(r.get('capm_alpha_t'))}) | {pc(r.get('carhart_alpha'))} ({f2(r.get('carhart_alpha_t'))}) | {f2(r.get('carhart_umd_loading'))} | "
                 f"{f2(r.get('avg_holdings'))} | {pc(r.get('avg_top10_weight'))} | {pc(r.get('avg_active_weight_sum'))} | {pc(r.get('avg_active_share'))} |")
    L += ['', '冻结基准的持仓结构未保存，不报告；其换手与成本取自已保存行。', '', '## 5. 逐年主动收益（中断路径只列完整估值的年份）', '']
    aa = pd.read_csv(out / 'annual_active.csv')
    if len(aa):
        piv = aa.pivot(index='year', columns='series', values='active')
        L += ['| 年 | ' + ' | '.join(piv.columns) + ' |', '|---|' + '---|' * len(piv.columns)]
        L += [f'| {y} | ' + ' | '.join(pc(v) for v in piv.loc[y]) + ' |' for y in piv.index]
    if len(mref):
        L += ['', f"## 6. MTUM 参照（{mref.start.iloc[0]} 起，只作参照；partial = 该组合在窗口内中断）", '', '| 组合 | 截止 | CAGR | Sharpe | 最大回撤 | Beta | 主动收益 | IR |', '|---|---|---|---|---|---|---|---|']
        for r in mref.itertuples():
            L.append(f"| {r.series} | {r.end}{'（partial）' if getattr(r, 'partial', False) else ''} | {pc(r.cagr)} | {f2(r.sharpe)} | {pc(r.max_drawdown)} | {f2(r.beta)} | {pc(getattr(r, 'active_return', np.nan))} | {f2(getattr(r, 'information_ratio', np.nan))} |")
    L += ['', '## 7. 运行审计', '', f"受保护文件：核对 {integrity['files_checked']} 个，{'全部未变' if integrity['unchanged'] else '存在变化'}。用时 {notes.get('seconds')} 秒。", '',
          '明细：`metrics.csv`、`annual_active.csv`、`daily_nav.csv`、`holdings_daily.csv`、`formation_diagnostics.csv`、`missing_events.csv`、`execution_diagnostics.csv`、`mtum_reference.csv`、`run_status.csv`。']
    (out / 'px001_step2_report.md').write_text('\n'.join(L) + '\n', encoding='utf-8')
