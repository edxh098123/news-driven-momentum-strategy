"""Latency Diagnostic LT-001 driver (called by experiments/run_latency.py). Descriptive only; stops after the report."""
import dataclasses
import json
import time
from pathlib import Path
import numpy as np
import pandas as pd
import yaml
from data.collect import DataAccess
from data.news.timestamps import MarketClock
from data.news import impact_sources as src
from method import latency_diagnostic as lt
from method import news_impact_features as nf
from method import news_impact_governance as gov

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / 'experiments/registry.jsonl'
ITEMS = ['1.01', '1.02', '1.03', '2.01', '2.05', '2.06', '3.01', '4.01', '4.02', '5.02', '7.01', '8.01']


def verify_manifest(exp_id):
    m = [e for e in gov.read_registry(REGISTRY) if e.get('record_type') == 'artifact_manifest' and e.get('exp_id') == exp_id][-1]
    run = ROOT / m['output']
    bad = [n for n, meta in m['artifacts'].items() if gov.sha256_file(run / n) != meta['sha256']]
    if bad:
        raise SystemExit(f'{exp_id} artifacts changed since registration: {bad}')
    return run, {n: meta['sha256'] for n, meta in m['artifacts'].items()}


def select_events(fp, card, clock, panel, off):
    """Analyzed C1 and 8-K rows with entry sessions, plus the sample-flow counts."""
    s = card['sample']
    yr = fp.day0.dt.year
    inwin = (fp.day0 >= s['events_start']) & (fp.day0 <= s['events_end'])
    flow = {}
    parts = {}
    for part, kind in (('C1', 'earnings'), ('8K', '8k_other')):
        f = fp[fp.event_kind.eq(kind) & inwin].copy()
        fl = dict(events_2016_2025=int(len(f)), by_timing={str(k): int(v) for k, v in f.timing.value_counts(dropna=False).items()})
        if part == 'C1':
            f = f[f.timing.isin(s['c1']['timing_analyzed'])]
            fl['analyzed_timing'] = int(len(f))
            fl['excluded_day0_conflict'] = int(f.day0_conflict.fillna(False).astype(bool).sum())
            f = f[~f.day0_conflict.fillna(False).astype(bool)]
        else:
            f = f[f.timing_source.eq(s['eightk']['timing_source'])]
            fl['sec_acceptance_timed'] = int(len(f))
        f['entry_offset'] = [lt.entry_offset(k, t) for k, t in zip(f.event_kind, f.timing)]
        fl['no_entry_rule'] = int(f.entry_offset.isna().sum())
        f = f[f.entry_offset.notna()].copy()
        f['entry_offset'] = f.entry_offset.astype(int)
        f['entry_idx'] = f.idx + f.entry_offset
        f['erow'] = f.entry_idx - off
        f['drow'] = f.idx - off
        c = panel.cols(f.permno)
        f['col'] = c
        okrow = (f.drow >= 0) & (f.drow < panel.T) & (c >= 0)
        member = np.zeros(len(f), bool)
        member[okrow.to_numpy()] = panel.member[f.drow[okrow].to_numpy(), c[okrow.to_numpy()]]
        fl['excluded_not_member_on_day0'] = int((~member).sum())
        f = f[member].copy()
        beyond = f.erow >= panel.T
        fl['excluded_entry_beyond_crsp'] = int(beyond.sum())
        f = f[~beyond].copy()
        f['entry_date'] = panel.calendar[f.erow.to_numpy()]
        f['entry_open_utc'] = clock.opens[f.entry_idx.to_numpy()]
        before = lt.announced_before_open(f.first_announce_ts_utc, f.entry_open_utc)
        fl['excluded_announcement_not_before_entry_open'] = int((~before).sum())
        f = f[before].copy()
        if part == 'C1':
            late = pd.to_datetime(f.actual_available_at, utc=True) > pd.to_datetime(f.entry_open_utc, utc=True)
            fl['ibes_activation_after_entry_open'] = int(late.sum())
        fl['entry_rows'] = int(len(f))
        flow[part] = fl
        parts[part] = f
    return parts, flow


def split_at_entry(f, oc, panel, spy_split):
    """Stock and SPY overnight / intraday at the entry session."""
    k = f[['event_id', 'permno', 'entry_date', 'erow', 'col']].merge(oc, left_on=['permno', 'entry_date'], right_on=['permno', 'dlycaldt'], how='left')
    k['valid'] = panel.valid[k.erow.to_numpy(), k.col.to_numpy()]
    sp = lt.split_returns(k)
    sp.loc[k.dlycaldt.isna().to_numpy(), 'excluded'] = 'open_missing_or_nonpositive'     # no CRSP row on the entry session
    k = pd.concat([k[['event_id', 'entry_date']], sp], axis=1)
    m = spy_split.reindex(k.entry_date.to_numpy())
    k['m_intra'], k['m_ovn'], k['spy_ok'] = m.r_intra.to_numpy(), m.r_ovn.to_numpy(), m.excluded.eq('').to_numpy()
    return k


def segment_frame(f, panel_spy, k, abnormal):
    """Segment returns (abnormal = 'beta' or 'mkt_adj'), D2 and C(h) for one part."""
    beta = f.beta.to_numpy() if abnormal == 'beta' else np.where(np.isfinite(f.beta.to_numpy()), 1.0, np.nan)
    a0 = np.where(np.isfinite(beta), 0.0, np.nan)
    er, c = f.erow.to_numpy().astype(int), f.col.to_numpy().astype(int)
    seg = pd.DataFrame(index=f.index)
    for name, (a, b) in lt.CLOSE_WINDOWS.items():
        v, _ = nf.window_ar(panel_spy, er, c, a, b, a0, beta)
        seg[name] = v
        seg[name + '_censored'] = er + b >= panel_spy.T
    ok = k.excluded.eq('').to_numpy() & k.spy_ok.to_numpy()
    seg['S2'] = np.where(ok, k.r_ovn.to_numpy() - beta * k.m_ovn.to_numpy(), np.nan)
    seg['S3'] = np.where(ok, k.r_intra.to_numpy() - beta * k.m_intra.to_numpy(), np.nan)
    seg = seg.join(lt.capturable(seg))
    seg['D2'] = np.sign(seg.S2)
    return seg


def run(card, out, notes):
    t0 = time.monotonic()
    tests = json.loads((ROOT / card['prespecified_tests']).read_text())
    if gov.sha256_file(ROOT / card['prespecified_tests']) != card['prespecified_tests_sha256']:
        raise SystemExit('prespecified tests differ from the card')
    (out / 'prespecified_tests.json').write_text(json.dumps(tests, indent=1, ensure_ascii=False))
    run_b, hashes = verify_manifest(card['inputs']['event_panel_exp_id'])
    notes['inputs'] = dict(event_panel=str(run_b.relative_to(ROOT)), sha256={k: v for k, v in hashes.items() if k == 'feature_panel.parquet'})
    fp = pd.read_parquet(run_b / 'feature_panel.parquet')
    dcard = yaml.safe_load((ROOT / card['inputs']['data_card']).read_text())
    clock = MarketClock(dcard['calendar']['clock_start'], dcard['calendar']['clock_end'])
    sessions = clock.sessions
    from experiments.news_impact_stage_b import read_market_inputs, build_daily_panel
    settings = json.loads((ROOT / 'config/settings.json').read_text())
    access = DataAccess(settings['wrds_user'])
    reader = src.CatalogReader(access)
    try:
        mkt = read_market_inputs(dcard, access, reader)
        need = sorted(set(fp.loc[fp.event_kind.isin(['earnings', '8k_other']), 'permno'].astype(int)))
        oc = src.crsp_open_close(reader, need + [lt.SPY_PERMNO], '2015-12-01', card['sample']['crsp_end'])
        pd.DataFrame(access.query_stats).to_csv(out / 'query_timings.csv', index=False)
    finally:
        access.close()
        pd.DataFrame(reader.audit).drop_duplicates().to_csv(out / 'schema_audit.csv', index=False)
    panel, _ = build_daily_panel(dcard, mkt, sessions)
    del mkt
    off = int(sessions.searchsorted(panel.calendar[0]))
    if not (fp.prow.to_numpy() == fp.idx.to_numpy() - off).all():
        raise SystemExit('event panel rows do not match the rebuilt calendar')
    oc['prev_cumfacpr'] = lt.previous_cumfacpr(oc)
    # SPY: same split rules; single-session check from dlyprevdt.
    spy = oc[oc.permno.eq(lt.SPY_PERMNO)].set_index('dlycaldt').sort_index()
    prev_session = pd.Series(panel.calendar[:-1], index=panel.calendar[1:])
    spy['valid'] = np.isfinite(spy.dlyret.astype(float)) & (spy.dlyprevdt == prev_session.reindex(spy.index))
    spy_split = lt.split_returns(spy)
    spy_ret = spy.dlyret.astype(float).where(spy.valid).reindex(panel.calendar)
    notes['spy'] = dict(rows=int(len(spy)), valid_close_to_close=int(spy.valid.sum()), split_excluded=int(spy_split.excluded.ne('').sum()),
                        first=str(spy.index.min().date()), last=str(spy.index.max().date()))
    panel_spy = dataclasses.replace(panel, m=spy_ret.to_numpy(float))     # market = SPY for beta and every segment
    oc = oc[oc.permno.ne(lt.SPY_PERMNO)]

    parts, flow = select_events(fp, card, clock, panel_spy, off)
    frames, excl_rows = {}, []
    for part, f in parts.items():
        mm = nf.market_model(panel_spy, f.drow.to_numpy().astype(int), f.col.to_numpy().astype(int))
        f['beta'] = mm.beta.to_numpy()
        flow[part]['beta_missing'] = int(f.beta.isna().sum())
        k = split_at_entry(f, oc, panel_spy, spy_split)
        flow[part]['open_split_excluded'] = int(k.excluded.ne('').sum())
        flow[part]['split_flagged'] = int(k.split_flag.sum())
        flow[part]['spy_split_unavailable'] = int((~k.spy_ok).sum())
        yrs = f.entry_date.dt.year.to_numpy()
        for y in sorted(set(yrs)):
            m = yrs == y
            row = dict(part=part, year=int(y), entry_observations=int(m.sum()), split_flagged=int(k.split_flag[m].sum()))
            for r in lt.EXCLUSION_ORDER:
                row[r] = int(k.excluded[m].eq(r).sum())
            row['excluded_share'] = float(k.excluded[m].ne('').mean())
            excl_rows.append(row)
        f = f.reset_index(drop=True)
        k = k.reset_index(drop=True)
        for abnormal in (('beta', 'mkt_adj') if part == 'C1' else ('beta',)):
            seg = segment_frame(f, panel_spy, k, abnormal)
            g = pd.concat([f[['event_id', 'permno', 'entry_date', 'timing', 'day0', 'log_size_lag', 'dollar_volume_median60', 'sue_eps'] +
                             [c for c in f.columns if c.startswith('item_')]], seg], axis=1)
            g['D1'] = np.sign(g.sue_eps) if part == 'C1' else np.nan
            frames[(part, abnormal)] = g
    # Strata on the analyzed C1 events (within the calendar year of day0); the beta gap defines |gap| for both C1 frames.
    base = frames[('C1', 'beta')]
    year = base.day0.dt.year.to_numpy()
    labels = dict(
        size_tercile=lt.within_year_groups(base.log_size_lag, year, 3).map(lambda v: f'T{int(v)}' if np.isfinite(v) else None),
        dollar_volume_tercile=lt.within_year_groups(base.dollar_volume_median60, year, 3).map(lambda v: f'T{int(v)}' if np.isfinite(v) else None),
        abs_sue_quintile=lt.within_year_groups(base.sue_eps.abs(), year, 5).map(lambda v: f'Q{int(v)}' if np.isfinite(v) else None),
        abs_gap_quintile=lt.within_year_groups(base.S2.abs(), year, 5).map(lambda v: f'Q{int(v)}' if np.isfinite(v) else None),
        subperiod=pd.Series(np.select([year <= 2019, year <= 2021], ['2016_2019', '2020_2021'], '2022_2025'), index=base.index))
    for key in (('C1', 'beta'), ('C1', 'mkt_adj')):
        for n, v in labels.items():
            frames[key][n] = v.to_numpy()
    pd.DataFrame(excl_rows).to_csv(out / 'open_exclusions_by_year.csv', index=False)
    cells = lt.evaluate_cells(frames, tests['cells'])
    if len(cells) != len(tests['cells']):
        raise SystemExit('cell count differs from the registration')
    cells.to_csv(out / 'cells.csv', index=False)
    dec = lt.decision(cells, tests['decision_rules'])
    (out / 'decision.json').write_text(json.dumps(dec, indent=1, ensure_ascii=False))
    pr = {}
    for name, (key, mask) in {'C1_all': (('C1', 'beta'), None), 'C1_BMO': (('C1', 'beta'), 'BMO'), 'C1_AMC': (('C1', 'beta'), 'AMC'),
                              '8K_all': (('8K', 'beta'), None)}.items():
        g = frames[key]
        g = g if mask is None else g[g.timing.eq(mask)]
        pr[name] = lt.pricing_ratio(g.S2, g.S3 + g.S4 + g.S5)
    (out / 'pricing_ratio.json').write_text(json.dumps(pr, indent=1))
    for key, g in frames.items():
        g.drop(columns=[c for c in g.columns if c.startswith('item_')]).to_parquet(out / f'event_segments_{key[0]}_{key[1]}.parquet', index=False)
    for part in flow:
        g = frames[(part, 'beta')]
        flow[part]['D1_available'] = int((g.D1.notna() & (g.D1 != 0)).sum()) if part == 'C1' else None
        flow[part]['D2_available'] = int((g.D2.notna() & (g.D2 != 0)).sum())
        flow[part]['C1_h1_available'] = int(g.C1.notna().sum())
        flow[part]['C21_available'] = int(g.C21.notna().sum())
        flow[part]['S6_right_censored'] = int(g.S6_censored.sum())
    notes['sample_flow'] = flow
    (out / 'sample_flow.json').write_text(json.dumps(flow, indent=1))
    notes['seconds'] = round(time.monotonic() - t0, 1)
    return dict(cells=cells, decision=dec), notes


def write_report(out, card, notes, integrity, git):
    cells = pd.read_csv(out / 'cells.csv')
    dec = json.loads((out / 'decision.json').read_text())
    pr = json.loads((out / 'pricing_ratio.json').read_text())
    ex = pd.read_csv(out / 'open_exclusions_by_year.csv')
    flow = notes['sample_flow']
    bp = lambda v: '' if v is None or (isinstance(v, float) and not np.isfinite(v)) else f'{1e4 * v:.1f}'
    t = cells.set_index('id')
    L = [f"# Latency Diagnostic — {card['exp_id']} 报告", '',
         f"规格 v1.0（SHA-256 `{card['spec']['sha256'][:16]}…`），Git commit `{git['commit'][:12]}`，工作区{'不干净（diff 已保存）' if git['dirty'] else '干净'}。"
         f"描述性诊断，`results_seen_before_design=true`；预注册单元格 {len(cells)} 个（试验数 {card['trials_in_run']}）。单位：bp（1bp = 0.01%），异常收益 = 个股 − β × SPY，β 来自 [−252, −21]，不减 α。", '',
         '## 1. 样本与排除', '', '```json', json.dumps(flow, indent=1, ensure_ascii=False), '```', '',
         '入场日开盘 / 收盘拆分的逐年排除（事件观测）：', '',
         '| 部分 | 年 | 观测 | 开盘缺失/≤0 | 收盘缺失/≤0 | 收盘非成交价 | 开盘不在高低价间 | 非单日收益 | 排除比例 | 拆股标记 |', '|---|---|---|---|---|---|---|---|---|---|']
    for r in ex.itertuples():
        L.append(f'| {r.part} | {r.year} | {r.entry_observations} | {r.open_missing_or_nonpositive} | {r.close_missing_or_nonpositive} | {r.close_not_trade_price} | '
                 f'{r.open_outside_high_low} | {r.return_not_single_session} | {100 * r.excluded_share:.2f}% | {r.split_flagged} |')
    L += ['', f"SPY：{json.dumps(notes.get('spy'))}", '']

    def row(cid):
        r = t.loc[cid]
        return f"{bp(r['mean'])} [{bp(r.ci_low)}, {bp(r.ci_high)}]（中位 {bp(r['median'])}，n={int(r.n)}，BH {r.p_bh:.3f}）"
    L += ['## 2. 各区段方向调整异常收益（C1 财报，全部事件，β 异常）', '', '| 区段 | D1 = sign(SUE) | D2 = sign(跳空) |', '|---|---|---|']
    for m in lt.METRICS[:6]:
        L.append(f"| {m} | {row(f'C1|beta|D1|all=all|{m}')} | {row(f'C1|beta|D2|all=all|{m}')} |")
    L += ['', 'S1 [e−5, e−1]、S2 隔夜跳空、S3 day0 日内、S4 day+1、S5 day+2..+5、S6 day+6..+21。D2 下的 S2 = |S2|，机械为正。', '',
          '## 3. 可捕捉延续 C(h) 与 20bp 往返成本', '', '| 部分 / 方向 | C(day0 收盘) | C(day+1) | C(day+5) | C(day+21) |', '|---|---|---|---|---|']
    for lab, pre in (('C1 D1', 'C1|beta|D1|all=all'), ('C1 D2', 'C1|beta|D2|all=all'), ('C1 D1（β=1）', 'C1|mkt_adj|D1|all=all'),
                     ('C1 D2（β=1）', 'C1|mkt_adj|D2|all=all'), ('8-K D2', '8K|beta|D2|all=all')):
        L.append(f'| {lab} | ' + ' | '.join(row(f'{pre}|{m}') for m in ('C0', 'C1', 'C5', 'C21')) + ' |')
    L += ['', '扣除 20bp 往返成本后的均值（bp）：', '', '| 部分 / 方向 | C0 − 20 | C1 − 20 | C5 − 20 | C21 − 20 |', '|---|---|---|---|---|']
    for lab, pre in (('C1 D1', 'C1|beta|D1|all=all'), ('C1 D2', 'C1|beta|D2|all=all'), ('8-K D2', '8K|beta|D2|all=all')):
        L.append(f'| {lab} | ' + ' | '.join(bp(t.loc[f'{pre}|{m}']['mean'] - lt.COST) for m in ('C0', 'C1', 'C5', 'C21')) + ' |')
    L += ['', '按事件前 60 日中位美元成交额三分位（T1 最低）的 C(day+1) / C(day+5)：', '', '| 方向 | T1 | T2 | T3 |', '|---|---|---|---|']
    for d in ('D1', 'D2'):
        L.append(f'| {d} | ' + ' | '.join(f"{bp(t.loc[f'C1|beta|{d}|dollar_volume_tercile=T{k}|C1']['mean'])} / {bp(t.loc[f'C1|beta|{d}|dollar_volume_tercile=T{k}|C5']['mean'])}"
                                         for k in (1, 2, 3)) + ' |')
    L += ['', '## 4. 定价比例 |S2| / (|S2| + |S3+S4+S5|)', '', '| 样本 | n | P10 | P25 | 中位 | P75 | P90 | 均值 | >0.5 比例 |', '|---|---|---|---|---|---|---|---|---|']
    for k, v in pr.items():
        L.append(f"| {k} | {v.get('n')} | {v.get('p10', float('nan')):.3f} | {v.get('p25', float('nan')):.3f} | {v.get('median', float('nan')):.3f} | "
                 f"{v.get('p75', float('nan')):.3f} | {v.get('p90', float('nan')):.3f} | {v.get('mean', float('nan')):.3f} | {v.get('share_above_half', float('nan')):.3f} |")
    L += ['', '## 5. 分层结果（只报告各组数值，不做选择；β 异常，C1 财报）', '']
    strata = [('timing', ['BMO', 'AMC']), ('size_tercile', ['T1', 'T2', 'T3']), ('dollar_volume_tercile', ['T1', 'T2', 'T3']),
              ('abs_sue_quintile', [f'Q{k}' for k in range(1, 6)]), ('abs_gap_quintile', [f'Q{k}' for k in range(1, 6)]),
              ('subperiod', ['2016_2019', '2020_2021', '2022_2025'])]
    for d in ('D1', 'D2'):
        L += [f'**{d}**', '', '| 分层 | 组 | n | S2 | S3 | S4 | S5 | C(day+1) [95%] | C(day+5) [95%] | C(day+21) |', '|---|---|---|---|---|---|---|---|---|---|']
        for s, levels in strata:
            for lv in levels:
                pre = f'C1|beta|{d}|{s}={lv}'
                c1, c5 = t.loc[f'{pre}|C1'], t.loc[f'{pre}|C5']
                L.append(f"| {s} | {lv} | {int(c1.n)} | {bp(t.loc[f'{pre}|S2']['mean'])} | {bp(t.loc[f'{pre}|S3']['mean'])} | {bp(t.loc[f'{pre}|S4']['mean'])} | "
                         f"{bp(t.loc[f'{pre}|S5']['mean'])} | {bp(c1['mean'])} [{bp(c1.ci_low)}, {bp(c1.ci_high)}] | {bp(c5['mean'])} [{bp(c5.ci_low)}, {bp(c5.ci_high)}] | "
                         f"{bp(t.loc[f'{pre}|C21']['mean'])} |")
        L.append('')
    L += ['**8-K（D2），按 Item 的 C(h)**', '', '| Item | n | C(e 收盘) | C(e+1) [95%] | C(e+5) [95%] | C(e+21) |', '|---|---|---|---|---|---|']
    for it in ITEMS:
        pre = f'8K|beta|D2|item={it}'
        c1, c5 = t.loc[f'{pre}|C1'], t.loc[f'{pre}|C5']
        L.append(f"| {it} | {int(c1.n)} | {bp(t.loc[f'{pre}|C0']['mean'])} | {bp(c1['mean'])} [{bp(c1.ci_low)}, {bp(c1.ci_high)}] | "
                 f"{bp(c5['mean'])} [{bp(c5.ci_low)}, {bp(c5.ci_high)}] | {bp(t.loc[f'{pre}|C21']['mean'])} |")
    L += ['', f"全部 {len(cells)} 个单元格中，BH 修正后 q < 0.05 的有 {int((cells.p_bh < .05).sum())} 个（`cells.csv`）。", '',
          '## 6. 按预先写入的判断规则', '', '| 单元格 | 均值 | 95% 区间 | 子时期均值 | A 条件 | B 条件 | C 条件 |', '|---|---|---|---|---|---|---|']
    yn = lambda b: '是' if b else '否'
    for k, v in dec['cells'].items():
        L.append(f"| {k} | {bp(v['mean'])} | [{bp(v['ci_low'])}, {bp(v['ci_high'])}] | {' / '.join(bp(x) for x in v['subperiod_means'])} | "
                 f"{yn(v['A_condition'])} | {yn(v['B_condition'])} | {yn(v['C_condition'])} |")
    L += ['', '**结论**：' + '；'.join(dec['conclusions']), '',
          '## 7. 运行审计', '', f"受保护文件：核对 {integrity['files_checked']} 个，{'全部未变' if integrity['unchanged'] else '存在变化'}。用时 {notes.get('seconds')} 秒。", '',
          '明细：`cells.csv`、`decision.json`、`pricing_ratio.json`、`sample_flow.json`、`open_exclusions_by_year.csv`、`event_segments_*.parquet`。']
    (out / 'latency_report.md').write_text('\n'.join(L) + '\n', encoding='utf-8')
