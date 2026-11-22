"""News Impact v1.2 Stage B: pre-B audits, features and labels (called by run_news_impact.py --stage B).

Stops after writing outputs. No feature-label association (R7), no model, no portfolio.
"""
import json
import time
from pathlib import Path
import numpy as np
import pandas as pd
import yaml
from data.collect import DataAccess
from data.news.timestamps import MarketClock
from data.news.mapping import target_universe_links
from data.news.event_diagnostics import read_label_prices
from data.news import impact_sources as src
from method import news_impact_audits as aud
from method import news_impact_features as nf
from method import news_impact_governance as gov
from method.news_event_returns import EventReturnContext

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / 'experiments/registry.jsonl'
ID_COLS = {'event_id', 'event_id_final', 'class', 'event_kind', 'event_code', 'profile_group', 'permno', 'idx', 'prow', 'exec_idx',
           'day0', 'tau_date', 'tau_close_utc', 'exec_date', 'sample_split', 'model_eligible', 'day0_conflict', 'day0_rule',
           'macro_event_id', 'items_fixed', 'accessions', 'c1_ids', 'c3_ids', 'c1_id', 'ticker', 'pends', 'anndats', 'timing',
           'gvkey', 'rdq', 'rdq_status', 'sue_status', 'sue_rev_status', 'actual_available_at', 'sal_available_at', 'day0_ibes',
           'adjacent_202_offsets', 'adjacent_202_items', 'adjacent_202_accessions', 'timing_source', 'first_announce_ts_utc',
           'curr_act', 'actdats', 'majority_pdf', 'price_date', 'events_start', 'day0_idx', 'has_sep', 'has_press_conference'}
FEATURES = ['sue_eps_pit', 'sue_rev', 'guide_rev', 'surprise_agree', 'sue_lag1', 'n_consec_beat', 'n_analysts', 'forecast_disp',
            'ar01', 'sar01', 'abn_vol01', 'runup', 'agree_state', 'macro_resp', 'macro_resp_surprise',
            'prof_n', 'prof_abs_sar', 'prof_cont21', 'prof_rev_freq', 'beta_policy', 'beta_nfp',
            'mom_1m', 'mom_3m', 'mom_6m', 'mom_12_1', 'sigma_idio', 'beta', 'log_size_lag', 'amihud21', 'dollar_volume_median60',
            'abn_turnover21', 'days_since_last_same_group', 'sic2', 'x_cnt_abn_pre', 'x_ess_frac_pre', 'x_ess_mean_pre',
            'x_ess_disp_pre', 'x_ess_missing_pre', 'x_cnt_abn_rxn', 'x_ess_frac_rxn', 'x_ess_mean_rxn', 'x_ess_disp_rxn',
            'x_ess_missing_rxn', 'x_overlap', 'x_days_since', 'x_macro_overlap', 'policy_shock_2y', 'policy_shock_10y',
            'nfp_shock_mkt', 'nfp_surprise_data', 'mkt_day_ret', 'recent_policy_shock_2y', 'recent_nfp_shock_mkt', 'has_recent_fomc',
            'has_recent_nfp', 'days_to_next_expected_earnings']


def verify_stage_a(exp_id):
    manifest = [e for e in gov.read_registry(REGISTRY) if e.get('record_type') == 'artifact_manifest' and e.get('exp_id') == exp_id]
    if not manifest:
        raise SystemExit(f'No artifact manifest for {exp_id} in the registry')
    m = manifest[-1]
    run = ROOT / m['output']
    bad = [n for n, meta in m['artifacts'].items() if gov.sha256_file(run / n) != meta['sha256']]
    if bad:
        raise SystemExit(f'Stage A artifacts changed since registration: {bad}')
    return run, {n: meta['sha256'] for n, meta in m['artifacts'].items()}


def pct(x):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), 6)


def read_market_inputs(card, access, reader):
    """CRSP prices (Method A label fields), delistings, S&P 500 TR and liquidity; in memory only."""
    data_start, data_end = card['calendar']['clock_start'], card['sample']['crsp_end']
    allm = access.membership(data_start, card['sample']['events_end'])
    allm['mbrstartdt'] = pd.to_datetime(allm.mbrstartdt)
    allm['mbrenddt'] = pd.to_datetime(allm.mbrenddt)
    permnos = [int(p) for p in sorted(allm.permno.astype(int).unique())]
    parts = []
    for y in range(pd.Timestamp(data_start).year, pd.Timestamp(data_end).year + 1):
        lo = max(pd.Timestamp(data_start), pd.Timestamp(f'{y}-01-01'))
        hi = min(pd.Timestamp(data_end), pd.Timestamp(f'{y}-12-31'))
        parts.append(read_label_prices(access, lo, hi, permnos))
    prices = pd.concat(parts, ignore_index=True)
    dl = access.delistings(data_start, data_end, permnos)
    b = access.benchmark(str((pd.Timestamp(data_start) - pd.Timedelta(days=10)).date()), data_end)
    b['datadate'] = pd.to_datetime(b.datadate)
    market = b.set_index('datadate').prccddiv.astype(float).pct_change(fill_method=None)
    liq = src.crsp_liquidity(reader, permnos, data_start, data_end)
    return dict(allm=allm, prices=prices, dl=dl, market=market, liq=liq)


def build_daily_panel(card, mkt, sessions, keep_context=False):
    """DailyPanel from the existing EventReturnContext (Method A returns, read only)."""
    calendar = sessions[sessions <= pd.Timestamp(card['sample']['crsp_end'])]
    ctx = EventReturnContext(mkt['prices'], mkt['dl'], mkt['allm'], calendar, mkt['market'])
    panel = nf.panel_from_context(ctx, mkt['liq'], mkt['allm'])
    rows = len(ctx.audit)
    if keep_context:
        return panel, rows, ctx
    del ctx
    return panel, rows


def build_panels(card, mkt, sessions, closes, excl):
    """DailyPanel from the existing EventReturnContext and NewsPanel from the RavenPack archive."""
    panel, rows = build_daily_panel(card, mkt, sessions)
    news, ninfo = nf.load_news(str(ROOT / card['x_vector']['archive_glob']), excl['excluded_categories'], panel, closes,
                               card['x_vector']['rp_coverage_end_utc'])
    return panel, news, ninfo, rows


def pre_b_audits(card, access, reader, out, master, filings):
    w = card['sample']
    start, end = w['events_start'], w['events_end']
    members, links, _ = target_universe_links(access, start, end)
    tickers = sorted(links.loc[links.source.eq('ibes'), 'source_entity_id'].dropna().unique())
    ciks = sorted(links.loc[links.source.eq('sec'), 'source_entity_id'].dropna().unique())
    act = src.ibes_actuals_with_cusip(reader, tickers, start, end)
    hist = src.ibes_link_history(reader, tickers)
    names = access.names(str((pd.Timestamp(start) - pd.Timedelta(days=1)).date()), end)
    f_ibes = aud.ibes_mapping_failures(act, links, hist, names, members)
    items = src.items_8k(reader, ciks, start, end)
    item_list = src.items_8k_list(reader)
    cikg = src.sec_cik_gvkey_history(reader, ciks)
    ccm = src.ccm_all_links(reader, sorted(cikg.gvkey.dropna().unique()))
    f_8k = aud.eightk_mapping_failures(items, item_list, links, cikg, ccm, members, start, end)
    thr = card['pre_b_audit']['member_link_failure_max_share']
    s_ibes, s_8k = aud.summarize(f_ibes, thr), aud.summarize(f_8k, thr)
    f_ibes.to_csv(out / 'audit_mapping_failures_ibes.csv', index=False)
    f_8k.to_csv(out / 'audit_mapping_failures_8k.csv', index=False)
    for name, f in (('ibes', f_ibes), ('8k', f_8k)):
        f.groupby(['year', 'failure_class']).size().unstack(fill_value=0).to_csv(out / f'audit_mapping_failures_{name}_by_year.csv')
    market = src.items_8k_market_counts(reader, start, end)
    table, evidence, mk = aud.nonearnings_year_item(master, filings, members, market, f_8k)
    table.to_csv(out / 'audit_nonearnings_8k_year_item.csv')
    evidence.to_csv(out / 'audit_nonearnings_8k_evidence_by_year.csv', index=False)
    mk.to_csv(out / 'audit_edgar_all_filers_8k_year_item.csv')
    return dict(ibes=s_ibes, eightk=s_8k, stop=s_ibes['stop'] or s_8k['stop']), members, links, tickers


def stage_b(card, out, notes):
    t0 = time.monotonic()
    w = card['sample']
    start, end = w['events_start'], w['events_end']
    clock = MarketClock(card['calendar']['clock_start'], card['calendar']['clock_end'])
    sessions, closes = clock.sessions, clock.closes
    run_a, a_hashes = verify_stage_a(card['inputs']['stage_a_exp_id'])
    notes['stage_a_inputs'] = dict(run=str(run_a.relative_to(ROOT)), sha256=a_hashes)
    master = pd.read_parquet(run_a / 'event_master_corporate.parquet')
    filings = pd.read_parquet(run_a / 'c2_8k_filings.parquet')
    macro = pd.read_parquet(run_a / 'event_master_macro.parquet')
    excl = yaml.safe_load((ROOT / card['x_vector']['exclusions']).read_text())
    if gov.sha256_file(ROOT / card['x_vector']['exclusions']) != card['x_vector']['exclusions_sha256']:
        raise SystemExit('X exclusion list differs from the experiment card')
    settings = json.loads((ROOT / 'config/settings.json').read_text())
    access = DataAccess(settings['wrds_user'])
    reader = src.CatalogReader(access)
    try:
        audit, members, links, tickers = pre_b_audits(card, access, reader, out, master, filings)
        notes['pre_b_audit'] = audit
        if audit['stop']:
            notes['stopped'] = 'member link failures exceed the registered threshold; Stage B not executed'
            return dict(stopped=True, audit=audit), {}
        data_start, data_end = card['calendar']['clock_start'], w['crsp_end']
        mkt = read_market_inputs(card, access, reader)
        allm, prices, dl, market, liq = mkt['allm'], mkt['prices'], mkt['dl'], mkt['market'], mkt['liq']
        notes['crsp_max_date'] = str(prices.dlycaldt.max().date())
        frb = src.frb_treasury_yields(reader, data_start, data_end)
        sal_act = src.ibes_revenue_actuals(reader, tickers, start, end)
        sal_est = src.ibes_revenue_estimates(reader, tickers, w['estimate_fpedats_start'], end)
        gv = sorted(master.gvkey.dropna().astype(str).unique())
        revtq = src.compustat_revenue(reader, gv, w['fundq_datadate_start'], end)
        notes['query_count'] = len(access.query_stats)
        notes['query_seconds'] = round(sum(q['seconds'] for q in access.query_stats), 1)
        pd.DataFrame(access.query_stats).to_csv(out / 'query_timings.csv', index=False)
    finally:
        access.close()
        pd.DataFrame(reader.audit).drop_duplicates().to_csv(out / 'schema_audit.csv', index=False)

    panel, news, ninfo, ctx_rows = build_panels(card, mkt, sessions, closes, excl)
    del prices, mkt
    notes['panel'] = dict(sessions=int(panel.T), permnos=int(len(panel.permnos)), first=str(panel.calendar[0].date()),
                          last=str(panel.calendar[-1].date()), observed_share=pct(panel.valid.mean()), context_audit_rows=ctx_rows)
    notes['ravenpack'] = ninfo

    # Treasury yields: FRED static file, cross-checked with WRDS where both exist.
    fred = pd.read_csv(ROOT / card['macro']['yields_file'], parse_dates=['date'])
    if gov.sha256_file(ROOT / card['macro']['yields_file']) != card['macro']['yields_sha256']:
        raise SystemExit('Yield file differs from the experiment card')
    cmp_ = fred.merge(frb, on='date', suffixes=('_fred', '_wrds')).dropna()
    notes['yield_cross_check'] = dict(overlap_days=len(cmp_), wrds_last=str(frb.dropna(subset=['dgs2']).date.max().date()),
                                      max_abs_diff_2y=pct((cmp_.dgs2_fred - cmp_.dgs2_wrds).abs().max()),
                                      max_abs_diff_10y=pct((cmp_.dgs10_fred - cmp_.dgs10_wrds).abs().max()))

    # R1 / R2 event revisions and macro events.
    if (master.day0 < sessions[0]).any() or (pd.to_datetime(macro.day0) < sessions[0]).any():
        raise SystemExit('Event day0 precedes the clock start; extend calendar.clock_start')
    events, r_audit = nf.revise_events(master, lambda d: sessions.searchsorted(pd.to_datetime(d)))
    if not (sessions[events.idx + (events.day0_rule == 'item202_earlier_by_1')] == pd.to_datetime(events.day0)).all():
        raise SystemExit('Session index does not reproduce the Stage A day0')
    notes['r1_r2'] = r_audit
    notes['r8'] = nf.r8_after_close_audit(filings, clock)
    mv = macro[macro.v1_included].copy()
    mv['idx'] = sessions.searchsorted(pd.to_datetime(mv.day0))
    shocks = nf.macro_shocks(mv, fred, sessions)
    shocks.to_csv(out / 'macro_shocks.csv', index=False)
    c1 = events[events.event_kind.eq('earnings')]
    c1_hist = c1[['permno', 'anndats', 'actual_available_at', 'idx']].copy()

    # Revenue surprise: unit check against Compustat revtq before any use.
    rq = c1[['event_id', 'gvkey', 'pends', 'ticker']].dropna().merge(
        sal_act.drop_duplicates(['ticker', 'pends'], keep=False)[['ticker', 'pends', 'value']], on=['ticker', 'pends'])
    rq = rq.merge(revtq.dropna(subset=['revtq']), on='gvkey')
    rq = rq[(rq.datadate - rq.pends).abs().dt.days.le(15)].drop_duplicates('event_id')
    ratio = (rq.value / rq.revtq).replace([np.inf, -np.inf], np.nan).dropna()
    rule = card['revenue']['unit_check_median_ratio']
    unit_ok = bool(len(ratio) >= 1000 and rule[0] <= ratio.median() <= rule[1])
    notes['revenue_unit_check'] = dict(matched=len(ratio), median_ratio=pct(ratio.median()),
                                       share_within_5pct=pct(((ratio - 1).abs() <= .05).mean()), passed=unit_ok)
    tmp = c1.assign(tau_close_utc=pd.to_datetime(closes[np.clip(c1.idx + 1, 0, len(closes) - 1)]))
    cols = panel.cols(tmp.permno)
    rows = (tmp.idx - int(sessions.searchsorted(panel.calendar[0])) - 5).to_numpy()
    okr = (rows >= 0) & (rows < panel.T) & (cols >= 0)
    cap = np.where(okr, panel.cap[np.clip(rows, 0, panel.T - 1), np.clip(cols, 0, None)], np.nan)
    revenue = nf.revenue_surprise(tmp, sal_act, sal_est, dict(zip(tmp.event_id, cap)), clock, card['rules']['consensus_max_age_days'])
    if not unit_ok:
        revenue['sue_rev'] = np.nan
        revenue['sue_rev_status'] = 'unit_check_failed'

    fp, lab, extra = nf.assemble_panels(events, mv, c1_hist, panel, news, shocks, sessions, closes, revenue=revenue)
    return finalize(card, out, notes, fp, lab, t0)


def finalize(card, out, notes, fp, lab, t0):
    feats = [f for f in FEATURES if f in fp]
    keep = [c for c in fp.columns if c in ID_COLS or c in feats or c.startswith(('item_', 'timing_', 'n_adjacent', 'has_adjacent',
                                                                                   'offset_sessions', 'prof_', 'macro_beta', 'est_obs',
                                                                                   'mm_alpha', 'sue_'))]
    fp[keep].to_parquet(out / 'feature_panel.parquet', index=False)
    lab.to_parquet(out / 'label_panel.parquet', index=False)
    closes = MarketClock(card['calendar']['clock_start'], card['calendar']['clock_end']).closes
    nf.availability_audit(fp, closes).to_csv(out / 'feature_availability_audit.csv', index=False)
    fp['year'] = fp.day0.dt.year
    miss = []
    for f in feats:
        g = fp.groupby(['class', 'year'])[f].apply(lambda s: s.isna().mean()).rename('missing_rate').reset_index()
        g['feature'] = f
        miss.append(g)
    miss = pd.concat(miss)
    miss.pivot_table(index=['class', 'feature'], columns='year', values='missing_rate').to_csv(out / 'feature_missing_by_year.csv')
    dist = []
    for f in feats:
        for cl, g in fp.groupby('class'):
            s = pd.to_numeric(g[f], errors='coerce') if f != 'agree_state' else None
            if s is None:
                vc = g[f].value_counts(dropna=False)
                dist.append(dict(feature=f, **{'class': cl}, count=int(g[f].notna().sum()), levels=json.dumps({str(k): int(v) for k, v in vc.items()})))
                continue
            s = s.dropna()
            q = s.quantile([.01, .05, .25, .5, .75, .95, .99]).to_dict() if len(s) else {}
            dist.append(dict(feature=f, **{'class': cl}, count=int(len(s)), mean=s.mean() if len(s) else None, std=s.std() if len(s) else None,
                             **{f'p{int(k * 100)}': v for k, v in q.items()}))
    pd.DataFrame(dist).to_csv(out / 'feature_distribution.csv', index=False)
    # Labels: coverage, censoring, unconditional distribution only (R7).
    lab['year'] = pd.to_datetime(lab.day0).dt.year
    cov = []
    for h in nf.HORIZONS:
        c = lab.groupby(['class', 'year', f'y{h}_status']).size().rename('events').reset_index().rename(columns={f'y{h}_status': 'status'})
        c['horizon'] = h
        cov.append(c)
    cov = pd.concat(cov)
    cov.to_csv(out / 'label_coverage_by_year.csv', index=False)
    cov.groupby(['horizon', 'class', 'status']).events.sum().unstack(fill_value=0).to_csv(out / 'label_coverage_summary.csv')
    ld = []
    for h in nf.HORIZONS:
        for col in (f'y{h}', f'y{h}_industry', f'y{h}_mkt_adj'):
            s = lab[col].dropna()
            ld.append(dict(label=col, count=len(s), mean=s.mean(), std=s.std(), **{f'p{q}': s.quantile(q / 100) for q in (1, 5, 50, 95, 99)}))
    pd.DataFrame(ld).to_csv(out / 'label_distribution_unconditional.csv', index=False)
    bins = pd.cut(fp.prof_n, [-1, 0, 1, 3, 7, 15, 31, 1e9], labels=['0', '1', '2-3', '4-7', '8-15', '16-31', '32+'])
    fp.assign(prof_n_bin=bins).groupby(['profile_group', 'prof_n_bin'], observed=False).size().unstack(fill_value=0).to_csv(
        out / 'profile_prof_n_distribution.csv')
    m = fp[fp['class'].eq('macro')]
    me = m.groupby(['event_code', 'year']).agg(rows=('event_id', 'size'),
                                                stock_level_n_ge12=('macro_beta_n', lambda s: float((s >= nf.MIN_MACRO_EVENTS).mean())),
                                                exposure_available=('macro_beta', lambda s: float(s.notna().mean())))
    me.to_csv(out / 'macro_exposure_estimable.csv')
    notes['counts'] = dict(feature_rows=len(fp), by_class=fp['class'].value_counts().to_dict(),
                           by_kind=fp.event_kind.value_counts().to_dict(), model_eligible=int(fp.model_eligible.sum()),
                           day0_conflict=int(fp.day0_conflict.fillna(False).sum()),
                           sue_eps_pit_available=int(fp.sue_eps_pit.notna().sum()) if 'sue_eps_pit' in fp else 0,
                           c1_events=int(fp.event_kind.eq('earnings').sum()),
                           sue_rev_available=int(fp.sue_rev.notna().sum()) if 'sue_rev' in fp else 0,
                           macro_exposure_stock_level_share=pct((m.macro_beta_n >= nf.MIN_MACRO_EVENTS).mean()) if len(m) else None,
                           macro_exposure_available_share=pct(m.macro_beta.notna().mean()) if len(m) else None,
                           seconds=round(time.monotonic() - t0, 1))
    av = pd.read_csv(out / 'feature_availability_audit.csv')
    notes['availability_violations'] = int(av.violations.sum())
    return dict(stopped=False), notes['counts']


def _md_table(df, index=True, floatfmt='{:.4f}'):
    d = df.reset_index() if index else df
    head = '| ' + ' | '.join(map(str, d.columns)) + ' |\n|' + '---|' * len(d.columns) + '\n'
    fmt = lambda v: floatfmt.format(v) if isinstance(v, (float, np.floating)) and np.isfinite(v) else ('' if v is None or (isinstance(v, float) and np.isnan(v)) else str(v))
    return head + '\n'.join('| ' + ' | '.join(fmt(v) for v in row) + ' |' for row in d.itertuples(index=False))


def write_report_b(out, card, result, notes, integrity, git):
    a = notes.get('pre_b_audit', {})
    L = [f"# News Impact v1.2 — 阶段 B 报告（{card['exp_id']}）", '',
         f"规格 `{card['spec']['path']}` v1.2（SHA-256 `{card['spec']['sha256'][:16]}…`）；Git commit `{git['commit'][:12]}`，工作区{'不干净（diff 已保存）' if git['dirty'] else '干净'}。",
         '本阶段未计算任何特征与标签之间的关联（R7），未训练模型，未构建组合。', '',
         '## 1. 运行前补充审计', '', '### 1.1 映射未解析记录分解', '']
    for key, label in (('ibes', 'I/B/E/S 财报（季度实际值）'), ('eightk', '8-K 事件文件（固定 Item 列表）')):
        s = a.get(key, {})
        L += [f"**{label}**：成员事件 {s.get('member_events')}；成员但链接失败 {s.get('member_link_failures')}，占比 {pct(s.get('member_failure_share'))}（停止阈值 {s.get('threshold')}）；成员但多证券歧义 {s.get('member_ambiguous')}，占比 {pct(s.get('member_ambiguous_share'))}{'（超过 2%，列为待决定事项）' if s.get('ambiguous_decision_flag') else ''}。", '',
              '```json', json.dumps(s.get('counts', {}), ensure_ascii=False), '```', '']
    L += [f"**结论**：{'超过阈值，按修订要求停止，阶段 B 未执行。' if a.get('stop') else '两类来源均未超过 2% 阈值，继续执行阶段 B。'}", '',
          '### 1.2 非财报 8-K 事件按年份 × Item', '']
    t = out / 'audit_nonearnings_8k_year_item.csv'
    if t.exists():
        L += [_md_table(pd.read_csv(t).set_index('year'), floatfmt='{:.0f}'), '', '支持性证据（按年份）：', '',
              _md_table(pd.read_csv(out / 'audit_nonearnings_8k_evidence_by_year.csv'), index=False), '',
              'EDGAR 全部申报人（不限 S&P 500）的 8-K 文件数（按 Item，见 `audit_edgar_all_filers_8k_year_item.csv`）：', '',
              _md_table(pd.read_csv(out / 'audit_edgar_all_filers_8k_year_item.csv').set_index('year'), floatfmt='{:.0f}'), '']
    if result.get('stopped'):
        L += ['阶段 B 未执行。']
    else:
        c = notes['counts']
        L += ['## 2. 修订执行情况', '', '```json', json.dumps(dict(r1_r2=notes['r1_r2'], r8=notes['r8']), ensure_ascii=False, indent=1, default=str), '```', '',
              '## 3. 数据覆盖确认', '', '```json', json.dumps(dict(crsp_max_date=notes.get('crsp_max_date'), panel=notes.get('panel'),
              ravenpack=notes.get('ravenpack'), yields=notes.get('yield_cross_check'), revenue_unit_check=notes.get('revenue_unit_check')),
              ensure_ascii=False, indent=1, default=str), '```', '',
              '## 4. 产出与计数', '', '```json', json.dumps(c, ensure_ascii=False, indent=1, default=str), '```', '',
              f"特征 available_at 审计违规行数：{notes.get('availability_violations')}（见 `feature_availability_audit.csv`）。", '',
              '### 4.1 标签覆盖（全期，按状态）', '', _md_table(pd.read_csv(out / 'label_coverage_summary.csv').set_index(['horizon', 'class']), floatfmt='{:.0f}'), '',
              '### 4.2 个股画像 prof_n 分布', '', _md_table(pd.read_csv(out / 'profile_prof_n_distribution.csv').set_index('profile_group'), floatfmt='{:.0f}'), '',
              '### 4.3 宏观暴露可估计比例', '', _md_table(pd.read_csv(out / 'macro_exposure_estimable.csv').set_index(['event_code', 'year'])), '',
              '### 4.4 特征缺失率（全期，按类别）', '']
        miss = pd.read_csv(out / 'feature_missing_by_year.csv').set_index(['class', 'feature'])
        L += [_md_table(miss.mean(axis=1).rename('mean_missing_rate_across_years').to_frame()), '',
              '逐年缺失率见 `feature_missing_by_year.csv`；分布见 `feature_distribution.csv`；无条件标签分布见 `label_distribution_unconditional.csv`。', '']
    L += ['## 5. 受保护文件', '', f"运行前后核对 {integrity['files_checked']} 个文件；{'全部未变' if integrity['unchanged'] else '存在变化：' + json.dumps(integrity)}。", '',
          '## 6. 输出文件', ''] + [f'- `{p.name}`' for p in sorted(out.iterdir()) if p.is_file()]
    (out / 'stage_b_report.md').write_text('\n'.join(L) + '\n', encoding='utf-8')


# ======================================================================= Stage B' (spec v1.3 V1/V2)
def _compare(a, b, tol):
    """Max abs difference and missingness agreement of two aligned columns (numeric or categorical)."""
    a, b = pd.Series(a).reset_index(drop=True), pd.Series(b).reset_index(drop=True)
    num = pd.api.types.is_numeric_dtype(a) and pd.api.types.is_numeric_dtype(b)
    if not num:
        x, y = a.astype(object).where(a.notna(), None), b.astype(object).where(b.notna(), None)
        diff = int((x.astype(str) != y.astype(str)).sum())
        return dict(kind='categorical', rows_different=diff, ok=diff == 0)
    x, y = a.astype(float).to_numpy(), b.astype(float).to_numpy()
    na_x, na_y = ~np.isfinite(x), ~np.isfinite(y)
    both = ~na_x & ~na_y
    mx = float(np.max(np.abs(x[both] - y[both]))) if both.any() else 0.0
    return dict(kind='numeric', rows_with_value=int(both.sum()), missing_mismatch=int((na_x != na_y).sum()), max_abs_diff=mx,
                ok=bool((na_x == na_y).all() and mx <= tol))


def stage_b_recompute(card, out, notes):
    """NI-B-002: recompute only the residual-dependent labels/features without alpha; copy the rest of the parent panel."""
    import shutil
    t0 = time.monotonic()
    tol = float(card['reproduction_tolerance'])
    run_p, p_hashes = verify_stage_a(card['inputs']['stage_b_exp_id'])
    notes['parent_inputs'] = dict(run=str(run_p.relative_to(ROOT)), sha256=p_hashes)
    dcard = yaml.safe_load((ROOT / card['inputs']['data_card']).read_text())
    clock = MarketClock(dcard['calendar']['clock_start'], dcard['calendar']['clock_end'])
    sessions = clock.sessions
    fp = pd.read_parquet(run_p / 'feature_panel.parquet')
    lab = pd.read_parquet(run_p / 'label_panel.parquet')
    settings = json.loads((ROOT / 'config/settings.json').read_text())
    access = DataAccess(settings['wrds_user'])
    reader = src.CatalogReader(access)
    try:
        mkt = read_market_inputs(dcard, access, reader)
        pd.DataFrame(access.query_stats).to_csv(out / 'query_timings.csv', index=False)
    finally:
        access.close()
    panel, _ = build_daily_panel(dcard, mkt, sessions)
    del mkt
    off = int(sessions.searchsorted(panel.calendar[0]))
    if not (fp.prow.to_numpy() == fp.idx.to_numpy() - off).all():
        raise SystemExit('Rebuilt panel calendar does not match the parent panel rows')
    earn = fp[fp.event_kind.eq('earnings')]
    c1_map = {k: np.sort(v.to_numpy() - off) for k, v in earn.groupby('permno').idx}
    c = panel.cols(fp.permno)

    # 1. Reproduction of the parent (alpha subtracted) before anything new is computed.
    mm = nf.market_model(panel, fp.prow.to_numpy().astype(int), c)
    rep = {col: _compare(mm[col], fp[col], tol) for col in ('mm_alpha', 'beta', 'sigma_idio')}
    f_old, l_old = nf.recompute_residual_block(fp, lab, panel, off, c1_map, subtract_alpha=True)
    stored = [col for col in nf.RESIDUAL_FEATURES if col in fp]
    notes['not_stored_in_parent'] = [col for col in nf.RESIDUAL_FEATURES + nf.RESIDUAL_FEATURES_INVARIANT if col not in fp]
    for col in nf.RESIDUAL_FEATURES + nf.RESIDUAL_FEATURES_INVARIANT:
        if col in fp:
            rep[col] = _compare(f_old[col], fp[col], tol)
    for col in l_old.columns.drop('event_id'):
        rep['label:' + col] = _compare(l_old[col], lab[col], tol)
    notes['reproduction_check'] = rep
    failed = [k for k, v in rep.items() if not v['ok']]
    if failed:
        notes['stopped'] = f'parent panel not reproduced: {failed}'
        (out / 'recompute_audit.json').write_text(json.dumps(dict(reproduction_check=rep, stopped=notes['stopped']), indent=1, default=str))
        return dict(stopped=True), {}

    # 2. V1/V2 recomputation without alpha.
    f_new, l_new = nf.recompute_residual_block(fp, lab, panel, off, c1_map, subtract_alpha=False)
    inv = {col: _compare(f_new[col], fp[col], tol) for col in nf.RESIDUAL_FEATURES_INVARIANT if col in fp}
    inv.update({'label:' + col: _compare(l_new[col], lab[col], tol) for col in card['recompute']['labels_check_equal_to_parent']})
    notes['invariant_check'] = inv
    bad = [k for k, v in inv.items() if not v['ok']]
    if bad:
        notes['stopped'] = f'columns expected to be unchanged differ: {bad}'
        (out / 'recompute_audit.json').write_text(json.dumps(dict(reproduction_check=rep, invariant_check=inv,
                                                                   stopped=notes['stopped']), indent=1, default=str))
        return dict(stopped=True), {}
    if list(card['recompute']['features']) != nf.RESIDUAL_FEATURES or list(card['recompute']['labels']) != nf.RESIDUAL_LABELS:
        raise SystemExit('Card recompute scope differs from method/news_impact_features.py')
    fp2, lab2 = fp.copy(), lab.copy()
    changed = {}
    for col in stored:      # parent layout kept: columns the parent never stored (ar_day0) are not added
        fp2[col] = f_new[col].to_numpy() if col != 'agree_state' else f_new[col].astype(object).to_numpy()
        d = _compare(f_new[col], fp[col], 0.0)
        changed[col] = dict(rows_with_value_new=int(pd.Series(f_new[col]).notna().sum()),
                            rows_different=d.get('rows_different', None) if d['kind'] == 'categorical' else int(
                                (pd.Series(f_new[col]).astype(float).fillna(np.inf) != fp[col].astype(float).fillna(np.inf)).sum()))
    for col in nf.RESIDUAL_LABELS:
        lab2[col] = l_new[col].to_numpy()
        changed['label:' + col] = dict(rows_with_value_new=int(np.isfinite(l_new[col]).sum()),
                                       rows_different=int((l_new[col].fillna(np.inf) != lab[col].fillna(np.inf)).sum()))
    notes['changed_values'] = changed
    copied = [c_ for c_ in fp.columns if c_ not in stored]
    notes['copied_feature_columns'] = len(copied)
    notes['copied_identical'] = bool(all(fp2[c_].equals(fp[c_]) for c_ in copied) and
                                     all(lab2[c_].equals(lab[c_]) for c_ in lab.columns if c_ not in nf.RESIDUAL_LABELS))
    fp2.to_parquet(out / 'feature_panel.parquet', index=False)
    lab2.to_parquet(out / 'label_panel.parquet', index=False)
    shutil.copyfile(run_p / 'macro_shocks.csv', out / 'macro_shocks.csv')
    if gov.sha256_file(out / 'macro_shocks.csv') != gov.sha256_file(run_p / 'macro_shocks.csv'):
        raise SystemExit('macro_shocks.csv copy differs')

    # 3. Audits of the new columns only (no feature-label association, R7).
    nf.availability_audit(fp2, clock.closes).to_csv(out / 'feature_availability_audit.csv', index=False)
    av = pd.read_csv(out / 'feature_availability_audit.csv')
    notes['availability_violations'] = int(av.violations.sum())
    fp2['year'] = fp2.day0.dt.year
    miss = []
    for col in stored:
        g = fp2.groupby(['class', 'year'])[col].apply(lambda s_: s_.isna().mean()).rename('missing_rate').reset_index()
        g['feature'] = col
        miss.append(g)
    pd.concat(miss).pivot_table(index=['class', 'feature'], columns='year', values='missing_rate').to_csv(out / 'feature_missing_by_year.csv')
    dist = []
    for col in stored:
        for cl, g in fp2.groupby('class'):
            if col == 'agree_state':
                vc = g[col].value_counts(dropna=False)
                dist.append(dict(feature=col, **{'class': cl}, count=int(g[col].notna().sum()), levels=json.dumps({str(k): int(v) for k, v in vc.items()})))
                continue
            x = pd.to_numeric(g[col], errors='coerce').dropna()
            q = x.quantile([.01, .05, .25, .5, .75, .95, .99]).to_dict() if len(x) else {}
            dist.append(dict(feature=col, **{'class': cl}, count=int(len(x)), mean=x.mean() if len(x) else None,
                             std=x.std() if len(x) else None, **{f'p{int(k * 100)}': v for k, v in q.items()}))
    pd.DataFrame(dist).to_csv(out / 'feature_distribution.csv', index=False)
    lab2['year'] = pd.to_datetime(lab2.day0).dt.year
    cov = []
    for h in nf.HORIZONS:
        c_ = lab2.groupby(['class', f'y{h}_status']).size().rename('events').reset_index().rename(columns={f'y{h}_status': 'status'})
        c_['horizon'] = h
        cov.append(c_)
    pd.concat(cov).pivot_table(index=['horizon', 'class'], columns='status', values='events', fill_value=0).to_csv(out / 'label_coverage_summary.csv')
    ld = []
    for h in nf.HORIZONS:
        for col, frame in ((f'y{h}', lab2), (f'y{h}_industry', lab2), (f'y{h}_mkt_adj', lab2), (f'y{h}_v12_parent', lab)):
            x = (frame[col] if not col.endswith('_v12_parent') else lab[f'y{h}']).dropna()
            ld.append(dict(label=col, count=len(x), mean=x.mean(), std=x.std(), **{f'p{q}': x.quantile(q / 100) for q in (1, 5, 50, 95, 99)}))
    pd.DataFrame(ld).to_csv(out / 'label_distribution_unconditional.csv', index=False)
    audit = dict(scope=dict(features=stored, not_stored_in_parent=notes['not_stored_in_parent'], invariant_features=nf.RESIDUAL_FEATURES_INVARIANT, labels=nf.RESIDUAL_LABELS,
                            copied_feature_columns=len(copied)), reproduction_check=rep, invariant_check=inv, changed_values=changed,
                 copied_identical=notes['copied_identical'], panel=dict(sessions=int(panel.T), permnos=int(len(panel.permnos))))
    (out / 'recompute_audit.json').write_text(json.dumps(audit, indent=1, default=str))
    notes['counts'] = dict(feature_rows=len(fp2), label_rows=len(lab2), seconds=round(time.monotonic() - t0, 1))
    return dict(stopped=False), notes['counts']


def write_report_b2(out, card, result, notes, integrity, git):
    L = [f"# News Impact v1.3 — 阶段 B' 报告（{card['exp_id']}）", '',
         f"规格 `{card['spec']['path']}` v1.3（SHA-256 `{card['spec']['sha256'][:16]}…`）；Git commit `{git['commit'][:12]}`，工作区{'不干净（diff 已保存）' if git['dirty'] else '干净'}。"
         f"父运行 {card['inputs']['stage_b_exp_id']}（`{notes.get('parent_inputs', {}).get('run')}`），产出哈希与登记表一致。",
         '本阶段只按 V1/V2 重算标签与残差类特征，其余列从父运行原样复制；未计算任何特征与标签之间的关联（R7），未训练模型，未构建组合。'
         '探索性运行，`results_seen_before_design=true`。', '']
    rep = notes.get('reproduction_check', {})
    L += ['## 1. 复现检查（减 α，必须与 NI-B-001 一致）', '', '| 列 | 有值行 | 缺失不一致 | 最大绝对差 | 通过 |', '|---|---|---|---|---|']
    for k, v in rep.items():
        L.append(f"| {k} | {v.get('rows_with_value', '')} | {v.get('missing_mismatch', v.get('rows_different', ''))} | {v.get('max_abs_diff', '')} | {'是' if v['ok'] else '否'} |")
    if result.get('stopped'):
        L += ['', f"**停止**：{notes.get('stopped')}"]
    else:
        inv = notes['invariant_check']
        L += ['', f"复现检查：{len(rep)} 列全部通过（容差 {card['reproduction_tolerance']}）。", '',
              '## 2. 不应改变的列（不减 α 重算后与父运行比较）', '',
              '| 列 | 缺失不一致 | 最大绝对差 | 通过 |', '|---|---|---|---|']
        for k, v in inv.items():
            L.append(f"| {k} | {v.get('missing_mismatch', v.get('rows_different', ''))} | {v.get('max_abs_diff', '')} | {'是' if v['ok'] else '否'} |")
        L += ['', '## 3. 重算范围与变化行数', '', '| 列 | 新值有值行 | 与父运行不同的行 |', '|---|---|---|']
        for k, v in notes['changed_values'].items():
            L.append(f"| {k} | {v['rows_with_value_new']} | {v['rows_different']} |")
        L += ['', f"父面板未存储、因而不写出的列：{', '.join(notes.get('not_stored_in_parent', [])) or '无'}（`ar_day0` 只是宏观行 `macro_resp` 的来源，已通过 `macro_resp` 复现与重算）。", '',
              f"其余 {notes['copied_feature_columns']} 个特征面板列与全部其他标签列逐值复制，核对{'一致' if notes['copied_identical'] else '不一致'}。"
              f"`macro_shocks.csv` 原样复制（SHA-256 相同）。", '',
              f"特征 available_at 审计违规行数：{notes.get('availability_violations')}（`feature_availability_audit.csv`）。", '',
              '## 4. 新列的缺失率（全期均值，按类别）', '']
        miss = pd.read_csv(out / 'feature_missing_by_year.csv').set_index(['class', 'feature'])
        L += [_md_table(miss.mean(axis=1).rename('mean_missing_rate_across_years').to_frame()), '',
              '## 5. 标签覆盖与无条件分布', '', _md_table(pd.read_csv(out / 'label_coverage_summary.csv').set_index(['horizon', 'class']), floatfmt='{:.0f}'), '',
              _md_table(pd.read_csv(out / 'label_distribution_unconditional.csv'), index=False), '',
              '`y{h}_v12_parent` 为 NI-B-001 的减 α 标签，仅供对照分布；不作为任何分组依据。']
    L += ['', '## 6. 受保护文件', '', f"运行前后核对 {integrity['files_checked']} 个文件；{'全部未变' if integrity['unchanged'] else '存在变化：' + json.dumps(integrity)}。", '',
          '## 7. 输出文件', ''] + [f'- `{q.name}`' for q in sorted(out.iterdir()) if q.is_file()]
    (out / 'stage_b_report.md').write_text('\n'.join(L) + '\n', encoding='utf-8')
