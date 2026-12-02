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
    fz = pd.read_csv(ROOT / card['frozen_reference'].split(' ')[0] / 'derived_daily_nav.csv')
    fz = fz[fz.strategy.eq('annual_long_0_strict')].assign(date=lambda x: pd.to_datetime(x.date)).set_index('date').nav
    frozen_ret = fz / fz.shift(1).fillna(100.0) - 1
    fzrow = pd.read_csv(ROOT / 'result/experiments/intermediate_beta_neutral/portfolio_metrics.csv')
    fzrow = fzrow[(fzrow.strategy == 'annual_long') & (fzrow.carry == 0) & (fzrow.scenario == 'strict') & (fzrow.period == '2010_2025')].iloc[0]
    bench = market.reindex(required)
    series = {k_: v.net for k_, v in paths.items() if len(v)}
    series['frozen_benchmark'] = frozen_ret.reindex(required)
    series['sp500_tr'] = bench
    nav = pd.DataFrame({k_: (1 + v).cumprod() for k_, v in series.items()})
    nav.to_csv(out / 'daily_nav.csv')

    rows, annual = [], []
    periods = [('2010_2025', START, END)] + [tuple(x) for x in card['subperiods']]
    for name, r in series.items():
        status = 'reference' if name in ('frozen_benchmark', 'sp500_tr') else [x for x in records if f"{x['variant']}|{x['scenario']}" == name][0]['status']
        for per, a, b in periods:
            x = r[(r.index >= a) & (r.index <= b)].dropna()
            complete = len(x) == len(required[(required >= a) & (required <= b)])
            row = dict(series=name, period=per, status=status if complete or status == 'reference' else 'incomplete', sessions=len(x))
            if len(x) > 1:
                row.update(it.path_metrics(x, market, rf, (pd.Timestamp(a) - pd.Timedelta(days=1)) if per != '2010_2025' else pd.Timestamp('2009-12-31'), b))
                if name != 'sp500_tr':
                    row.update(it.active_stats(x, bench))
                    if per == '2010_2025':
                        row.update(it.block_bootstrap_ir(x, bench))
                        aa = it.annual_active(x, bench)
                        row.update(years=int(len(aa)), years_outperformed=int((aa.active > 0).sum()), outperform_share=float((aa.active > 0).mean()))
                        annual.append(aa.assign(series=name).reset_index())
                capm = it.factor_alpha(x, fac.assign(mkt=market - rf), ['mkt'])
                car = it.factor_alpha(x, fac, ['mktrf', 'smb', 'hml', 'umd'])
                row.update(capm_alpha=capm['alpha'], capm_alpha_t=capm['alpha_t'], carhart_alpha=car['alpha'], carhart_alpha_t=car['alpha_t'],
                           carhart_umd_loading=car.get('loading_umd'))
            if name in paths and len(x) > 1:
                f = paths[name].loc[a:b]
                yrs = (pd.Timestamp(b) - pd.Timestamp(a)).days / 365.2425
                row.update(annual_turnover=float(f.turnover.sum() / yrs), annual_turnover_half=float(f.turnover.sum() / yrs / 2),
                           cost_drag=float(f.trade_cost.sum() / yrs))
                h = hold[hold.variant.eq(name) & (pd.to_datetime(hold.date) >= a) & (pd.to_datetime(hold.date) <= b)]
                if len(h):
                    row.update(avg_holdings=float(h.holdings.mean()), avg_top10_weight=float(h.top10_weight.mean()),
                               avg_active_weight_sum=float(h.active_weight_sum.mean()), avg_active_share=float(h.active_share.mean()))
            if name == 'frozen_benchmark' and per == '2010_2025':
                row.update(annual_turnover=float(fzrow.annualized_turnover), annual_turnover_half=float(fzrow.annualized_turnover / 2),
                           cost_drag=float(fzrow.trade_cost / 16.0), saved_cagr=float(fzrow.cagr), saved_sharpe=float(fzrow.sharpe))
            rows.append(row)
    met = pd.DataFrame(rows)
    met.to_csv(out / 'metrics.csv', index=False)
    pd.concat(annual, ignore_index=True).to_csv(out / 'annual_active.csv', index=False)

    # MTUM reference (inception onward; reference only).
    mref = []
    if d['mtum'] is not None and len(d['mtum']):
        d['mtum_ids'].to_csv(out / 'mtum_identifier.csv', index=False)
        m = d['mtum'].assign(dlycaldt=pd.to_datetime(d['mtum'].dlycaldt)).set_index('dlycaldt').dlyret.astype(float)
        m = m.reindex(required).dropna()
        a, b = m.index.min(), m.index.max()
        for name, r in list(series.items()) + [('MTUM', m)]:
            x = r.reindex(m.index).dropna()
            row_ = dict(series=name, start=str(a.date()), end=str(b.date()))
            row_.update({k_: v for k_, v in it.path_metrics(x, market, rf, a - pd.Timedelta(days=1), b).items() if k_ in ('cagr', 'sharpe', 'max_drawdown', 'beta')})
            if name != 'sp500_tr':
                row_.update(it.active_stats(x, bench))
            row_['sessions'] = len(x)
            mref.append(row_)
    pd.DataFrame(mref).to_csv(out / 'mtum_reference.csv', index=False)
    notes['seconds'] = round(time.monotonic() - t0, 1)
    return dict(metrics=met, records=records), notes


def write_report(out, card, notes, integrity, git):
    met = pd.read_csv(out / 'metrics.csv')
    mref = pd.read_csv(out / 'mtum_reference.csv') if (out / 'mtum_reference.csv').stat().st_size > 1 else pd.DataFrame()
    pc = lambda v: '' if pd.isna(v) else f'{100 * v:.2f}%'
    f2 = lambda v: '' if pd.isna(v) else f'{v:.2f}'
    full = met[met.period.eq('2010_2025')].set_index('series')
    sub = met[met.period.ne('2010_2025')].set_index(['series', 'period'])
    L = [f"# PX-001 第二步：2010–2025 描述（{card['exp_id']}）", '',
         f"规格 v1.0（SHA-256 `{card['spec']['sha256'][:16]}…`），Git commit `{git['commit'][:12]}`，工作区{'不干净（diff 已保存）' if git['dirty'] else '干净'}。"
         '描述性结果，**不作为判断依据**（规格第 7 节）；每个变体只运行一次。冻结基准取已保存结果，不重跑。', '',
         '## 1. 运行状态与数据覆盖', '', '```json', json.dumps(dict(runs=notes.get('runs'), coverage=notes.get('coverage')), indent=1, ensure_ascii=False, default=str), '```', '',
         '## 2. 主表（2010–2025）', '',
         '| 组合 | CAGR | Sharpe | 最大回撤 | Beta | 主动收益 | 跟踪误差 | IR [95%] | 跑赢年份 | 年换手 | 成本拖累 | 主动收益 2010–20 | 主动收益 2021–25 |',
         '|---|---|---|---|---|---|---|---|---|---|---|---|---|']
    for s in full.index:
        r = full.loc[s]
        a1 = sub.loc[(s, '2010_2020')] if (s, '2010_2020') in sub.index else None
        a2 = sub.loc[(s, '2021_2025')] if (s, '2021_2025') in sub.index else None
        ir = f"{f2(r.get('information_ratio'))} [{f2(r.get('ir_ci_low'))}, {f2(r.get('ir_ci_high'))}]" if pd.notna(r.get('information_ratio')) else '—'
        hit = f"{int(r.years_outperformed)}/{int(r.years)}" if pd.notna(r.get('years')) else '—'
        L.append(f"| {s} | {pc(r.cagr)} | {f2(r.sharpe)} | {pc(r.max_drawdown)} | {f2(r.beta)} | {pc(r.get('active_return'))} | {pc(r.get('tracking_error'))} | {ir} | {hit} | "
                 f"{f2(r.get('annual_turnover'))} | {pc(r.get('cost_drag'))} | {pc(a1.get('active_return')) if a1 is not None else ''} | {pc(a2.get('active_return')) if a2 is not None else ''} |")
    L += ['', '## 3. Alpha 与持仓结构（2010–2025）', '', '| 组合 | CAPM alpha (t) | Carhart alpha (t) | UMD 载荷 | 平均持股数 | 前 10 大权重 | 主动权重总和 | 主动份额 |', '|---|---|---|---|---|---|---|---|']
    for s in full.index:
        r = full.loc[s]
        L.append(f"| {s} | {pc(r.get('capm_alpha'))} ({f2(r.get('capm_alpha_t'))}) | {pc(r.get('carhart_alpha'))} ({f2(r.get('carhart_alpha_t'))}) | {f2(r.get('carhart_umd_loading'))} | "
                 f"{f2(r.get('avg_holdings'))} | {pc(r.get('avg_top10_weight'))} | {pc(r.get('avg_active_weight_sum'))} | {pc(r.get('avg_active_share'))} |")
    L += ['', '冻结基准的持仓结构未保存，不报告；其换手与成本取自已保存行。', '', '## 4. 逐年主动收益', '']
    aa = pd.read_csv(out / 'annual_active.csv')
    piv = aa.pivot(index='year', columns='series', values='active')
    L += ['| 年 | ' + ' | '.join(piv.columns) + ' |', '|---|' + '---|' * len(piv.columns)]
    L += [f'| {y} | ' + ' | '.join(pc(v) for v in piv.loc[y]) + ' |' for y in piv.index]
    if len(mref):
        L += ['', f"## 5. MTUM 参照（{mref.start.iloc[0]} 至 {mref.end.iloc[0]}，只作参照）", '', '| 组合 | CAGR | Sharpe | 最大回撤 | Beta | 主动收益 | IR |', '|---|---|---|---|---|---|---|']
        for r in mref.itertuples():
            L.append(f"| {r.series} | {pc(r.cagr)} | {f2(r.sharpe)} | {pc(r.max_drawdown)} | {f2(r.beta)} | {pc(getattr(r, 'active_return', np.nan))} | {f2(getattr(r, 'information_ratio', np.nan))} |")
    L += ['', '## 6. 运行审计', '', f"受保护文件：核对 {integrity['files_checked']} 个，{'全部未变' if integrity['unchanged'] else '存在变化'}。用时 {notes.get('seconds')} 秒。", '',
          '明细：`metrics.csv`、`annual_active.csv`、`daily_nav.csv`、`holdings_daily.csv`、`formation_diagnostics.csv`、`missing_events.csv`、`execution_diagnostics.csv`、`mtum_reference.csv`。']
    (out / 'px001_step2_report.md').write_text('\n'.join(L) + '\n', encoding='utf-8')
