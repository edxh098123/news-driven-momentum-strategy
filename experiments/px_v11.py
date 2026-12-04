"""PX-001 v1.1 / PX-002 v1.0 driver: strict and judgment paths, 2010-2025 rerun and step 4 (1995-2009).

Called by experiments/run_px001.py with a v1.1 card. Reuses the frozen benchmark's engine, strict handler, signal
and weight functions read only; the judgment path uses the isolated adapter method/px_judgment.py.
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
from method import px_judgment as pj
from method.engine import run, PathIncomplete
from method.monthly_long_only import momentum_12_1, long_weights
from method.price_variants import intermediate_signal
from experiments.px001 import PXHandler, compute_metrics, mtum_reference, frozen_reference

ROOT = Path(__file__).resolve().parents[1]


def _try(reader, label, fn, gaps):
    try:
        return fn()
    except Exception as exc:                                   # coverage gap: recorded, the rest still runs
        gaps.append(dict(item=label, error=f'{type(exc).__name__}: {str(exc)[:200]}'))
        return None


def load_data(card, cfg):
    p = card['period']
    warm, end = p['data_warm'], p['end']
    db = DataAccess(cfg['wrds_user'])
    reader = src.CatalogReader(db)
    gaps = []
    try:
        members = db.membership(warm, end)
        prices = db.prices(warm, end, warm, audit_actions=True)
        permnos = [int(x) for x in sorted(prices.permno.unique())]
        dl = db.delistings(warm, end, members.permno.dropna().astype(int).unique().tolist())
        bench = db.benchmark(warm, end)
        caps = src.crsp_liquidity(reader, permnos, warm, end)

        def q(schema, table, cols, where, params):
            t, sel = reader.table(schema, table, cols)
            return reader.query(f'select {sel} from {t} where {where}', params)
        factors = _try(reader, 'ff.factors_daily', lambda: q('ff', 'factors_daily', ['date', 'mktrf', 'smb', 'hml', 'umd', 'rf'],
                                                              'date between %(s)s and %(e)s order by date', dict(s=warm, e=end)), gaps)
        legacy = _try(reader, 'crsp.dsedelist', lambda: q('crsp', 'dsedelist', ['permno', 'dlstdt', 'dlstcd', 'dlret'], 'permno=any(%(p)s)', dict(p=permnos)), gaps)
        secinfo = _try(reader, 'crsp.stksecurityinfohist', lambda: q('crsp', 'stksecurityinfohist', ['permno', 'secinfostartdt', 'secinfoenddt', 'primaryexch', 'siccd'],
                                                                    'permno=any(%(p)s)', dict(p=permnos)), gaps)
        ccm = _try(reader, 'crsp_a_ccm.ccmxpf_lnkhist', lambda: q('crsp_a_ccm', 'ccmxpf_lnkhist', ['gvkey', 'lpermno', 'linkdt', 'linkenddt', 'linktype', 'linkprim'],
                                                                 "lpermno=any(%(p)s) and linktype in ('LC','LU') and linkprim in ('P','C')", dict(p=permnos)), gaps)
        gics = None
        if ccm is not None and len(ccm):
            gv = sorted(ccm.gvkey.dropna().astype(str).unique())
            gics = _try(reader, 'comp.co_hgic', lambda: q('comp', 'co_hgic', ['gvkey', 'indfrom', 'indthru', 'gsector', 'ggroup', 'gind'], 'gvkey=any(%(g)s)', dict(g=gv)), gaps)
        mtum = None
        if pd.Timestamp(end) >= pd.Timestamp('2013-01-01'):
            mt = _try(reader, 'MTUM id', lambda: q('crsp', 'stksecurityinfohist', ['permno', 'ticker'], "ticker='MTUM'", {}), gaps)
            if mt is not None and len(mt):
                mp = [int(x) for x in sorted(mt.permno.astype(int).unique())]
                mtum = _try(reader, 'MTUM returns', lambda: q('crsp', 'dsf_v2', ['permno', 'dlycaldt', 'dlyret'], 'permno=any(%(p)s) and dlycaldt between %(s)s and %(e)s order by dlycaldt',
                                                             dict(p=mp, s='2013-01-01', e=end)), gaps)
        stats = list(db.query_stats)
    finally:
        db.close()
    return dict(members=members, prices=prices, dl=dl, bench=bench, caps=caps, factors=factors, legacy=legacy, secinfo=secinfo, ccm=ccm, gics=gics,
                mtum=mtum, gaps=gaps, query_stats=stats, schema=pd.DataFrame(reader.audit).drop_duplicates())


def coverage(d, calendar, card):
    """Coverage of the check window (card coverage_window): first/last dates, counts and missing sessions."""
    a, b = card.get('coverage_window', [card['period']['start'], card['period']['end']])
    sess = calendar[(calendar >= a) & (calendar <= b)]
    out = dict(window=[a, b], sessions=int(len(sess)), gaps=d['gaps'])
    lv = d['bench'].assign(datadate=pd.to_datetime(d['bench'].datadate)).set_index('datadate').prccddiv.astype(float)
    out['sp500_tr'] = dict(first=str(lv.index.min().date()) if len(lv) else None, missing_sessions=int(lv.reindex(sess).isna().sum()))
    m = d['members']
    out['membership'] = dict(rows=int(len(m)), first_start=str(pd.to_datetime(m.mbrstartdt).min().date()),
                             members_on_window_start=int(((m.mbrstartdt <= a) & (m.mbrenddt >= a)).sum()))
    pr = d['prices']
    w = pr[(pr.dlycaldt >= a) & (pr.dlycaldt <= b)]
    out['crsp_daily'] = dict(rows=int(len(w)), permnos=int(w.permno.nunique()), first=str(pr.dlycaldt.min().date()), last=str(pr.dlycaldt.max().date()),
                             missing_dlyret_share=float(w.dlyret.isna().mean()) if len(w) else None, p_duration_rows=int(w.dlyretdurflg.fillna('').str.startswith('P').sum()),
                             mp_rows=int(w.dlyretmissflg.eq('MP').sum()))
    dl = d['dl']
    out['ciz_delistings'] = dict(rows=int(len(dl)), with_delret=int(dl.delret.notna().sum()) if len(dl) else 0)
    out['legacy_dsedelist'] = None if d['legacy'] is None else dict(rows=int(len(d['legacy'])), with_code=int(d['legacy'].dlstcd.notna().sum()),
                                                                     with_dlret=int(d['legacy'].dlret.notna().sum()))
    if d['factors'] is not None:
        f = d['factors'].assign(date=pd.to_datetime(d['factors'].date)).set_index('date')
        out['ff_factors_daily'] = dict(first=str(f.index.min().date()), missing_sessions={c: int(f[c].reindex(sess).isna().sum()) for c in ('mktrf', 'smb', 'hml', 'umd', 'rf')})
    else:
        out['ff_factors_daily'] = None
    out['siccd'] = None if d['secinfo'] is None else dict(rows=int(len(d['secinfo'])), with_sic=int(d['secinfo'].siccd.notna().sum()))
    out['gics'] = None if d['gics'] is None else dict(rows=int(len(d['gics'])), first_indfrom=str(pd.to_datetime(d['gics'].indfrom).min().date()))
    return out


def industry_codes(d, members_on_date, date):
    """Hierarchical industry labels on `date` and the scheme used (GICS if >= 95% coverage, else SIC)."""
    idx = pd.Index(members_on_date)
    if d['gics'] is not None and d['ccm'] is not None and len(d['gics']):
        c = d['ccm']
        c = c[(pd.to_datetime(c.linkdt) <= date) & (pd.to_datetime(c.linkenddt).fillna(pd.Timestamp('2262-01-01')) >= date)]
        c = c.sort_values('linkprim', key=lambda s: s.map({'P': 0, 'C': 1})).drop_duplicates('lpermno')
        g = d['gics']
        g = g[(pd.to_datetime(g.indfrom) <= date) & (pd.to_datetime(g.indthru).fillna(pd.Timestamp('2262-01-01')) >= date)].drop_duplicates('gvkey')
        m = c.merge(g, on='gvkey').set_index('lpermno')
        m.index = m.index.astype(int)
        cov = float(m.index.isin(idx).sum() / max(len(idx), 1))
        if cov >= 0.95:
            return m.reindex(idx)[['gind', 'ggroup', 'gsector']], 'GICS', cov
    else:
        cov = 0.0
    if d['secinfo'] is not None:
        s = d['secinfo']
        s = s[(pd.to_datetime(s.secinfostartdt) <= date) & (pd.to_datetime(s.secinfoenddt) >= date)].drop_duplicates('permno').set_index('permno')
        s.index = s.index.astype(int)
        sic = pd.to_numeric(s.siccd, errors='coerce').reindex(idx)
        sic = sic.where(sic > 0)
        return pd.DataFrame({'sic2': (sic // 100).astype('Int64').astype(str).where(sic.notna()),
                             'sic1': (sic // 1000).astype('Int64').astype(str).where(sic.notna())}, index=idx), 'SIC', cov
    return pd.DataFrame(index=idx), 'NONE', cov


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
    cov = coverage(d, calendar, card)
    (out / 'coverage.json').write_text(json.dumps(cov, indent=1, default=str))
    notes['coverage'] = cov
    prices, members = d['prices'], d['members']
    ret = prices.pivot(index='dlycaldt', columns='permno', values='dlyret').reindex(calendar).astype(float)
    retx = prices.pivot(index='dlycaldt', columns='permno', values='dlyretx').reindex(calendar).astype(float)
    delisted = prices.assign(f=prices.dlydelflg.eq('Y')).pivot(index='dlycaldt', columns='permno', values='f').reindex(calendar).fillna(False).astype(bool)
    prices['can_trade'] = prices.dlyprc.notna() & (prices.dlyprc.astype(float) > 0) & prices.tradingstatusflg.eq('A') & prices.dlydelflg.ne('Y')
    trad = prices.pivot(index='dlycaldt', columns='permno', values='can_trade').reindex(calendar).fillna(False).astype(bool)
    flags = build_crsp_flags(prices, d['dl'])
    spread = pj.spread_table(prices, calendar)
    delist = pj.delisting_table(d['dl'], d['legacy'], d['secinfo'])
    cap = d['caps'].pivot(index='dlycaldt', columns='permno', values='dlycap').reindex(index=calendar, columns=ret.columns).astype(float)
    prev_cap = cap.shift(1)
    levels = d['bench'].assign(datadate=pd.to_datetime(d['bench'].datadate)).set_index('datadate').prccddiv.astype(float).sort_index()
    market = levels.pct_change(fill_method=None).reindex(calendar)
    if d['factors'] is None:
        raise SystemExit('ff.factors_daily unavailable: rf needed for PX-002 excess returns and Sharpe')
    fac = d['factors'].assign(date=pd.to_datetime(d['factors'].date)).set_index('date').astype(float).reindex(calendar)
    rf = fac.rf
    required = calendar[(calendar >= pd.Timestamp(START)) & (calendar <= pd.Timestamp(END))]
    if market.reindex(required).isna().any() or rf.reindex(required).isna().any():
        raise SystemExit(f"benchmark or risk-free coverage incomplete in {START}..{END}")
    del prices, d['caps']
    forms = it.quarter_end_formations(calendar, p['first_formation'], END)
    member_sets = {f: set(members.loc[(members.mbrstartdt <= f) & (members.mbrenddt >= f), 'permno'].astype(int)) for f in forms}
    weekly = it.weekly_returns(ret, calendar)
    raw = {'mom_12_1': {}, 'intermediate_12_7': {}, 'r12x': {}, 'r6x': {}, 'sigma': {}}
    for f in forms:
        raw['mom_12_1'][f] = momentum_12_1(ret, calendar, f)
        raw['intermediate_12_7'][f] = intermediate_signal(ret, calendar, f)
        raw['r12x'][f] = it.excess_momentum(ret, calendar, f, rf, 12)
        raw['r6x'][f] = it.excess_momentum(ret, calendar, f, rf, 6)
        raw['sigma'][f] = it.weekly_vol(weekly, f)
    industry_log = []

    def scores(signal, date, universe):
        if signal in ('mom_12_1', 'intermediate_12_7'):
            return raw[signal][date].reindex(universe)
        sig = raw['sigma'][date].reindex(universe)
        a = it.risk_adjusted_score(raw['r12x'][date].reindex(universe), raw['r6x'][date].reindex(universe), sig)
        if signal == 'ram':
            return a.reindex(universe)
        za = it.zscores(a)                                         # A's final score, then within-industry standardization
        codes, scheme, gcov = industry_codes(d, universe, date)
        groups = it.industry_groups(codes, za.index) if len(codes.columns) else pd.Series('ALL', index=za.index)
        industry_log.append(dict(formation=date, scheme=scheme, gics_coverage=gcov, scored=int(len(za)), groups=int(groups.nunique()),
                                 pooled_all=int(groups.eq('ALL').sum())))
        return it.group_standardize(za, groups).reindex(universe)

    paths, records, daily_hold, form_diag, events = {}, [], [], [], []

    def execute(variant, spec, path):
        handler = (PXHandler(None, max_stale_sessions=cfg['missing_returns']['max_stale_sessions']) if path == 'strict' else
                   pj.JudgmentHandler(spread, delist, m100=(path == 'judgment_m100'), max_stale_sessions=cfg['missing_returns']['max_stale_sessions']))
        tag = f'{variant}|{path}'
        frozen = spec.get('rule') == 'frozen'

        def transform(date, target, rows):
            elig = [q for q in member_sets[date] if q in trad.columns and bool(trad.at[date, q]) and q not in handler.pending]
            wb = it.benchmark_weights(prev_cap.loc[date].reindex(elig))
            sc = scores(spec['signal'], date, wb.index)
            z = it.zscores(sc)
            w = it.tilt_weights(wb, z, float(spec['k']))
            form_diag.append(dict(variant=tag, formation=date, members=len(member_sets[date]), tradable_members=len(elig), excluded_missing_cap=int(len(elig) - len(wb)),
                                  missing_score=int(sc.isna().sum()), names=int((w > 0).sum()), capped_names=int((w >= it.CAP - 1e-9).sum()),
                                  max_weight=float(w.max()), active_share_target=float(0.5 * (w - wb).abs().sum())))
            return w[w > 0]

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
            if frozen:
                dec = it.quarter_end_formations(calendar, spec['first_formation'], END)
                dec = dec[dec.month == 12]
                panel = pd.DataFrame.from_dict({f: intermediate_signal(ret, calendar, f) for f in dec}, orient='index').reindex(calendar)
                frame, diag = run(ret, trad, members, {'intermediate': panel}, calendar, closes, str(dec[0].date()), END, kind='intermediate', frequency='monthly',
                                  cost=.001, borrow=0., price_returns=retx, delisted=delisted, missing_handler=handler, crsp_flags=flags, weight_selector=long_weights,
                                  fully_funded=True, formation_schedule=dec, observer=observe, allow_partial_orders=True)
            else:
                frame, diag = run(ret, trad, members, {spec['signal']: pd.DataFrame(index=calendar, columns=[0], dtype=float).fillna(1.0)}, calendar, closes,
                                  str(forms[0].date()), END, kind=spec['signal'], frequency='monthly', cost=.001, borrow=0., price_returns=retx, delisted=delisted,
                                  missing_handler=handler, crsp_flags=flags, weight_selector=lambda s, e, c: (pd.Series(dtype=float), len(s)), fully_funded=True,
                                  formation_schedule=forms, target_transform=transform, observer=observe, allow_partial_orders=True)
            status = 'strict_complete' if path == 'strict' else f'{path}_complete'
        except PathIncomplete as exc:
            frame, diag, err = exc.frame, exc.diagnostics, str(exc)
            status = 'strict_incomplete' if path == 'strict' else f'{path}_undecidable'
        frame = frame.loc[START:END] if len(frame) else frame
        paths[tag] = frame
        records.append(dict(variant=variant, scenario=path, status=status, error=err, sample_end=str(frame.index.max().date()) if len(frame) else None,
                            used_500_599=bool(getattr(handler, 'used_500_599', False))))
        events.extend({**e, 'variant': tag} for e in handler.events)
        return status, handler

    for variant, spec in card['variants'].items():
        execute(variant, spec, 'strict')
        _, h = execute(variant, spec, 'judgment')
        if h.used_500_599:
            execute(variant, spec, 'judgment_m100')
    notes['runs'] = records
    pd.DataFrame(records).to_csv(out / 'run_status.csv', index=False)
    pd.DataFrame(form_diag).to_csv(out / 'formation_diagnostics.csv', index=False)
    pd.DataFrame(industry_log).to_csv(out / 'industry_scheme_by_formation.csv', index=False)
    ev = pd.DataFrame(events)
    ev.to_csv(out / 'missing_events.csv', index=False)
    jk = ev[ev.get('kind', pd.Series(dtype=object)).astype(str).str.startswith('judgment')] if len(ev) else ev
    jk.to_csv(out / 'judgment_events.csv', index=False)
    hold = pd.DataFrame(daily_hold)
    hold.to_csv(out / 'holdings_daily.csv', index=False)

    bench = market.reindex(required)
    series = {k_: v.net for k_, v in paths.items() if len(v)}
    fzrow = None
    if card.get('frozen_reference'):
        fr, fzrow = frozen_reference(card)
        series['frozen_benchmark'] = fr.reindex(required)
    series['sp500_tr'] = bench
    pd.DataFrame({k_: (1 + v).cumprod() for k_, v in series.items()}).to_csv(out / 'daily_nav.csv')
    pd.concat([v[['net', 'turnover', 'trade_cost']].assign(series=k_) for k_, v in paths.items() if len(v)]).to_csv(out / 'book_daily.csv')
    statuses = {f"{x['variant']}|{x['scenario']}": x['status'] for x in records}
    met, annual = compute_metrics(series, statuses, market, rf, fac, card, required, {k_: v[['turnover', 'trade_cost']] for k_, v in paths.items() if len(v)}, hold, fzrow)
    met.to_csv(out / 'metrics.csv', index=False)
    annual.to_csv(out / 'annual_active.csv', index=False)
    if d['mtum'] is not None and len(d['mtum']):
        mtum_reference(d['mtum'], series, market, rf, required).to_csv(out / 'mtum_reference.csv', index=False)
    decisions = decide(card, met, statuses) if card.get('decision') else None
    if decisions is not None:
        (out / 'decisions.json').write_text(json.dumps(decisions, indent=1, ensure_ascii=False, default=str))
    notes['seconds'] = round(time.monotonic() - t0, 1)
    return dict(metrics=met, records=records, decisions=decisions), notes


def decide(card, met, statuses):
    """PX-001 section 7 (judgment path) and PX-002 section 4 decisions; undecidable when a needed path stopped."""
    full = met.period.iloc[0]
    s1, s2 = [x[0] for x in card['subperiods']]
    def row(series, period):
        q = met[(met.series == series) & (met.period == period)]
        return q.iloc[0] if len(q) else None
    def ok(variant):
        return statuses.get(f'{variant}|judgment', '').endswith('_complete')
    px1 = {}
    for v in ('T-121-0.5', 'T-121-1.0'):
        if not ok(v):
            px1[v] = dict(result='不可判定', reason=f"judgment path {statuses.get(f'{v}|judgment')}")
            continue
        f, a, b = row(f'{v}|judgment', full), row(f'{v}|judgment', s1), row(f'{v}|judgment', s2)
        c1 = bool(f.information_ratio > 0)
        c2 = bool(np.sign(a.active_return) == np.sign(b.active_return) and a.active_return != 0)
        px1[v] = dict(result='通过' if c1 and c2 else '未通过', ir=float(f.information_ratio), active_sub=[float(a.active_return), float(b.active_return)],
                      ir_positive=c1, subperiods_same_sign=c2)
    passed = [v for v, r in px1.items() if r['result'] == '通过']
    undecidable = [v for v, r in px1.items() if r['result'] == '不可判定']
    px1_overall = '通过' if passed else ('不可判定' if undecidable else '未通过')
    px2 = {}
    for v, base in (('R-A-0.5', 'T-121-0.5'), ('R-B-0.5', 'T-121-0.5'), ('R-A-1.0', 'T-121-1.0'), ('R-B-1.0', 'T-121-1.0')):
        if not (ok(v) and ok(base)):
            px2[v] = dict(result='不可判定', reason=f"{v}: {statuses.get(f'{v}|judgment')}; {base}: {statuses.get(f'{base}|judgment')}")
            continue
        dfull = row(f'{v}|judgment', full).information_ratio - row(f'{base}|judgment', full).information_ratio
        d1 = row(f'{v}|judgment', s1).information_ratio - row(f'{base}|judgment', s1).information_ratio
        d2 = row(f'{v}|judgment', s2).information_ratio - row(f'{base}|judgment', s2).information_ratio
        c1, c2 = bool(dfull > 0), bool(np.sign(d1) == np.sign(d2) and d1 != 0)
        px2[v] = dict(result='通过' if c1 and c2 else '未通过', baseline=base, ir_difference=float(dfull), ir_difference_sub=[float(d1), float(d2)],
                      positive=c1, subperiods_same_sign=c2)
    return dict(px001=dict(overall=px1_overall, variants=px1, rule='T-121-0.5 or T-121-1.0: IR > 0 and active return same sign in both subperiods (judgment path)'),
                px002=dict(variants=px2, rule='IR(PX-002) - IR(same-k T-121) > 0 and same sign in both subperiods (judgment path)'))


def write_report(out, card, notes, integrity, git):
    met = pd.read_csv(out / 'metrics.csv')
    status = pd.read_csv(out / 'run_status.csv')
    ev = pd.read_csv(out / 'judgment_events.csv') if (out / 'judgment_events.csv').stat().st_size > 1 else pd.DataFrame()
    pc = lambda v: '' if v is None or pd.isna(v) else f'{100 * v:.2f}%'
    f2 = lambda v: '' if v is None or pd.isna(v) else f'{v:.2f}'
    full = met.period.iloc[0]
    s1, s2 = [x[0] for x in card['subperiods']]
    L = [f"# {card['exp_id']}：{card['period']['start'][:4]}–{card['period']['end'][:4]}（PX-001 v1.1 / PX-002 v1.0）", '',
         f"Git commit `{git['commit'][:12]}`，工作区{'不干净（diff 已保存）' if git['dirty'] else '干净'}。{card.get('scope', '')}", '',
         '## 1. 运行状态（严格路径与主判断路径）', '', '| 变体 | 路径 | 状态 | 最后估值日 | 用过 500–599 规则 | 原因 |', '|---|---|---|---|---|---|']
    L += [f"| {r.variant} | {r.scenario} | {r.status} | {r.sample_end} | {'是' if r.used_500_599 else ''} | {'' if pd.isna(r.error) else r.error} |" for r in status.itertuples()]
    L += ['', '## 2. 主表', '', '| 组合 | 状态 | CAGR | Sharpe | 最大回撤 | Beta | 主动收益 | 跟踪误差 | IR [95%] | 跑赢年份 | 年换手 | 成本拖累 | '
          f'主动 {s1} | 主动 {s2} |', '|---|---|---|---|---|---|---|---|---|---|---|---|---|---|']
    order = [s for s in met.series.unique() if not s.endswith('|judgment_m100')]
    def sub(name, per):
        q = met[(met.series == name) & (met.period == per)]
        if not len(q):
            return ''
        q = q.iloc[0]
        return pc(q.get('active_return')) + ('' if not str(q.status).startswith('partial') else f'（至 {q.last_valued}）')
    for s in order:
        r = met[(met.series == s) & (met.period == full)].iloc[0]
        ir = f"{f2(r.get('information_ratio'))} [{f2(r.get('ir_ci_low'))}, {f2(r.get('ir_ci_high'))}]" if pd.notna(r.get('information_ratio')) else '—'
        hit = f"{int(r.years_outperformed)}/{int(r.years)}" if pd.notna(r.get('years')) else '—'
        partial = str(r.status).startswith('partial')
        L.append(f"| {s} | {r.status} | {pc(r.cagr)}{'*' if partial else ''} | {f2(r.sharpe)} | {pc(r.max_drawdown)} | {f2(r.beta)} | {pc(r.get('active_return'))} | "
                 f"{pc(r.get('tracking_error'))} | {ir} | {hit} | {f2(r.get('annual_turnover'))} | {pc(r.get('cost_drag'))} | {sub(s, s1)} | {sub(s, s2)} |")
    L += ['', '\\* 部分路径，只计到最后估值日，不与完整期间比较。', '', '## 3. 严格路径与主判断路径对照（全期）', '',
          '| 变体 | 严格：状态 / CAGR / IR | 主判断：状态 / CAGR / IR | 主判断 −100% 敏感性：状态 / CAGR / IR |', '|---|---|---|---|']
    for v in card['variants']:
        cells = []
        for pth in ('strict', 'judgment', 'judgment_m100'):
            q = met[(met.series == f'{v}|{pth}') & (met.period == full)]
            cells.append('—' if not len(q) else f"{q.iloc[0].status} / {pc(q.iloc[0].cagr)} / {f2(q.iloc[0].get('information_ratio'))}")
        L.append(f'| {v} | ' + ' | '.join(cells) + ' |')
    L += ['', '## 4. 主判断路径的退市与缺失收益处理清单（汇总）', '']
    if len(ev):
        e = ev.copy()
        e['rule'] = e.get('rule', pd.Series(dtype=float))
        g = e.groupby(['kind', 'rule'], dropna=False).agg(events=('permno', 'size'), permnos=('permno', 'nunique')).reset_index()
        L += ['| 类型 | 规则 | 事件数 | 股票数 |', '|---|---|---|---|'] + [f'| {r.kind} | {r.rule} | {r.events} | {r.permnos} |' for r in g.itertuples()]
        L += ['', '逐条（每只股票每条路径一行，取第一个变体出现的记录）：', '', '| PERMNO | 日期 | 规则 | 代码 | 交易所 | dlret | 采用的值 | 持仓权重 | 首个出现的路径 |', '|---|---|---|---|---|---|---|---|---|']
        first = e.sort_values('date').drop_duplicates(['permno', 'kind', 'path_rule'])
        for r in first.itertuples():
            L.append(f"| {r.permno} | {str(r.date)[:10]} | {getattr(r, 'kind')}{'' if pd.isna(getattr(r, 'rule', np.nan)) else ' / ' + str(int(r.rule))} | {getattr(r, 'code', '')} | "
                     f"{getattr(r, 'primaryexch', '')} | {f2(getattr(r, 'dlret', np.nan))} | {pc(getattr(r, 'value_used', np.nan))} | {pc(getattr(r, 'weight', np.nan))} | {r.variant} |")
    else:
        L.append('无（严格规则已能处理全部情况）。')
    dec_path = out / 'decisions.json'
    if dec_path.exists():
        dec = json.loads(dec_path.read_text())
        L += ['', '## 5. 按预先登记规则的判断（主判断路径）', '', f"**PX-001**（{dec['px001']['rule']}）：总体 **{dec['px001']['overall']}**", '']
        for v, r in dec['px001']['variants'].items():
            L.append(f"- {v}：{r['result']}" + (f"；IR {f2(r['ir'])}，两段主动收益 {pc(r['active_sub'][0])} / {pc(r['active_sub'][1])}" if 'ir' in r else f"（{r.get('reason')}）"))
        L += ['', f"**PX-002**（{dec['px002']['rule']}）：", '']
        for v, r in dec['px002']['variants'].items():
            L.append(f"- {v}：{r['result']}" + (f"；IR 差 {f2(r['ir_difference'])}，两段 {f2(r['ir_difference_sub'][0])} / {f2(r['ir_difference_sub'][1])}（对 {r['baseline']}）" if 'ir_difference' in r else f"（{r.get('reason')}）"))
    L += ['', '## 6. 数据覆盖', '', '```json', json.dumps(notes.get('coverage'), indent=1, ensure_ascii=False, default=str), '```', '',
          '## 7. 运行审计', '', f"受保护文件：核对 {integrity['files_checked']} 个，{'全部未变' if integrity['unchanged'] else '存在变化'}。用时 {notes.get('seconds')} 秒。", '',
          '明细：`metrics.csv`、`annual_active.csv`、`daily_nav.csv`、`book_daily.csv`、`holdings_daily.csv`、`formation_diagnostics.csv`、`industry_scheme_by_formation.csv`、'
          '`missing_events.csv`、`judgment_events.csv`、`run_status.csv`、`coverage.json`、`decisions.json`。']
    (out / 'px_v11_report.md').write_text('\n'.join(L) + '\n', encoding='utf-8')
