"""News Impact v1.2 Stage C: walk-forward models and pre-registered evaluation (run_news_impact.py --stage C).

Stops after the report. No portfolio (Stage D) is formed here.
"""
import json
import time
from pathlib import Path
import numpy as np
import pandas as pd
import yaml
from data.collect import DataAccess
from data.news.timestamps import MarketClock
from data.news import impact_sources as src
from method import news_impact_evaluation as evl
from method import news_impact_features as nf
from method import news_impact_governance as gov
from method import news_impact_models as nm

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / 'experiments/registry.jsonl'
LABEL_COLS = ['event_id'] + [f'y{h}' for h in nm.HORIZONS] + [f'y{h}_status' for h in nm.HORIZONS] + \
             [f'earnings_in_label_window_{h}' for h in nm.HORIZONS]


def verify(exp_id):
    m = [e for e in gov.read_registry(REGISTRY) if e.get('record_type') == 'artifact_manifest' and e.get('exp_id') == exp_id][-1]
    run = ROOT / m['output']
    bad = [n for n, meta in m['artifacts'].items() if gov.sha256_file(run / n) != meta['sha256']]
    if bad:
        raise SystemExit(f'{exp_id} artifacts changed since registration: {bad}')
    return run, {n: meta['sha256'] for n, meta in m['artifacts'].items()}


def attach(f, sessions):
    f = f.copy()
    f['month'] = pd.to_datetime(f.tau_date).dt.to_period('M').astype(str)
    return f


def pseudo_panel(card, f, sessions, closes, run_b):
    """Negative-control panel: same Stage B feature code on random same-quarter non-event dates."""
    from experiments.news_impact_stage_b import read_market_inputs, build_panels
    cb = yaml.safe_load((ROOT / card['inputs']['stage_b_card']).read_text())
    excl = yaml.safe_load((ROOT / cb['x_vector']['exclusions']).read_text())
    settings = json.loads((ROOT / 'config/settings.json').read_text())
    access = DataAccess(settings['wrds_user'])
    reader = src.CatalogReader(access)
    try:
        mkt = read_market_inputs(cb, access, reader)
    finally:
        access.close()
    panel, news, ninfo, _ = build_panels(cb, mkt, sessions, closes, excl)
    del mkt
    corp = f[f['class'].eq('corporate')]
    macro = f[f['class'].eq('macro')].drop_duplicates('macro_event_id')[['macro_event_id', 'event_code', 'idx', 'day0']].rename(
        columns={'macro_event_id': 'event_id'})
    off = int(sessions.searchsorted(panel.calendar[0]))
    dates, skipped = evl.pseudo_event_dates(corp, macro.idx, sessions, off + panel.T - 1)
    pc = dates.assign(event_id=[f'pseudo_{s}' for s in dates.source_event_id], event_kind='pseudo', profile_group='pseudo',
                      day0_conflict=False, items_fixed='', timing=None, sue_eps=np.nan, actual_available_at=pd.NaT,
                      consensus_std=np.nan, price_m5=np.nan, n_estimates=np.nan, anndats=pd.NaT)
    shocks = pd.read_csv(run_b / 'macro_shocks.csv', parse_dates=['release_date', 'day0'])
    c1 = f[f.event_kind.eq('earnings')][['permno', 'anndats', 'actual_available_at', 'idx']]
    fp, lab, _ = nf.assemble_panels(pc, macro, c1, panel, news, shocks, sessions, closes, revenue=None)
    keep = fp['class'].eq('corporate').to_numpy()
    fp, lab = fp[keep].copy(), lab[keep].copy()
    fp['class'] = 'pseudo'
    out = fp.merge(lab[LABEL_COLS], on='event_id')
    return out, dict(pseudo_events=int(len(out)), source_events=int(len(corp)), skipped_no_candidate=int(skipped))


def evaluate(df, label, horizon):
    d = df.rename(columns={label: 'y'})
    ic = evl.monthly_pooled_ic(d)
    res = dict(primary=evl.block_bootstrap(ic.set_index('month').ic))
    yr = ic.month.str[:4].astype(int)
    res['2020_2021'] = evl.block_bootstrap(ic[yr.between(2020, 2021)].set_index('month').ic)
    res['2022_2025_previously_observed'] = evl.block_bootstrap(ic[yr.between(2022, 2025)].set_index('month').ic)
    covid = ic.month.between('2020-03', '2020-06')
    res['excl_2020_03_06'] = evl.block_bootstrap(ic[~covid].set_index('month').ic)
    res['daily_ic_secondary'] = evl.block_bootstrap(evl.daily_ic(d).set_index('month').ic)
    means, spread = evl.quintile_spread(d)
    res['quintile_means'] = {int(k): float(v) for k, v in means.items()}
    res['q5_minus_q1'] = evl.block_bootstrap(spread)
    return res, ic


def strata(df, label, horizon):
    d = df.rename(columns={label: 'y'})
    out = []
    size = d.groupby('month').log_size_lag.transform(
        lambda s: pd.qcut(s.rank(method='first'), 3, labels=False) if s.notna().sum() >= 3 else np.nan)
    groups = {'size_tercile': size.map(lambda v: f'tercile_{int(v)}' if np.isfinite(v) else 'missing'),
              'timing': d.get('timing', pd.Series(None, index=d.index)).fillna('none'),
              'event_type': d.event_kind}
    e = d.event_kind.eq('earnings') & d.n_analysts.notna()
    cov = pd.Series('no_consensus_or_not_earnings', index=d.index)
    if e.sum() >= 3:
        cov[e] = pd.qcut(d.loc[e, 'n_analysts'].rank(method='first'), 3, labels=['analysts_low', 'analysts_mid', 'analysts_high']).astype(str)
    groups['analyst_coverage'] = cov
    groups[f'earnings_in_label_window_{horizon}'] = d[f'earnings_in_label_window_{horizon}'].map({True: 'yes', False: 'no'})
    for name, g in groups.items():
        for level, sub in d.groupby(g):
            b = evl.block_bootstrap(evl.monthly_pooled_ic(sub).set_index('month').ic)
            out.append(dict(stratum=name, level=level, events=int(len(sub)), **b))
    other = d[d.event_kind.eq('8k_other')]
    for c in [c for c in d.columns if c.startswith('item_')]:
        sub = other[other[c].eq(1)]
        if len(sub) >= 200:
            b = evl.block_bootstrap(evl.monthly_pooled_ic(sub).set_index('month').ic)
            out.append(dict(stratum='8k_item', level=c, events=int(len(sub)), **b))
    return out


def paired(pred, base, f, label):
    a = pred.merge(base[['event_id', 'prediction']].rename(columns={'prediction': 'base'}), on='event_id')
    a = a.merge(f[['event_id', 'month', label]], on='event_id').rename(columns={label: 'y'})
    a = a[np.isfinite(a.prediction) & np.isfinite(a.base) & np.isfinite(a.y)]
    m1 = evl.monthly_pooled_ic(a, pred='prediction').set_index('month').ic
    m0 = evl.monthly_pooled_ic(a, pred='base').set_index('month').ic
    return dict(common_events=int(len(a)), **evl.block_bootstrap((m1 - m0).dropna()))


def stage_c(card, out, notes, smoke_label_noise_seed=None, skip_pseudo=False):
    """smoke_label_noise_seed / skip_pseudo exist only for code checks: labels are replaced by noise before any fit."""
    t0 = time.monotonic()
    tests = json.loads((ROOT / card['prespecified_tests']).read_text())
    if gov.sha256_file(ROOT / card['prespecified_tests']) != card['prespecified_tests_sha256']:
        raise SystemExit('prespecified_tests.json differs from the experiment card')
    (out / 'prespecified_tests.json').write_text(json.dumps(tests, indent=1, ensure_ascii=False))
    run_b, b_hashes = verify(card['inputs']['stage_b_exp_id'])
    notes['stage_b_inputs'] = dict(run=str(run_b.relative_to(ROOT)), sha256=b_hashes)
    clock = MarketClock(card['calendar']['clock_start'], card['calendar']['clock_end'])
    sessions, closes = clock.sessions, clock.closes
    fp = pd.read_parquet(run_b / 'feature_panel.parquet')
    lab = pd.read_parquet(run_b / 'label_panel.parquet')
    f = attach(nm.prepare(fp.merge(lab[LABEL_COLS], on='event_id')), sessions)
    if smoke_label_noise_seed is not None:
        rng = np.random.default_rng(smoke_label_noise_seed)
        for h in nm.HORIZONS:
            f[f'y{h}'] = np.where(np.isfinite(f[f'y{h}']), rng.normal(size=len(f)), np.nan)
    preds, imps, audits, arts_dir = [], [], [], out / 'models'
    for model in nm.MODELS:
        for h in nm.HORIZONS:
            p, arts, imp, aud = nm.walk_forward(f, sessions, model, h)
            nm.save_artifacts(arts, arts_dir / f'{model}_h{h}.json')
            preds.append(p); imps.append(imp); audits.append(aud)
    preds = pd.concat(preds, ignore_index=True)
    preds.to_parquet(out / 'oos_predictions.parquet', index=False)
    pd.concat(imps).to_csv(out / 'feature_importance.csv', index=False)
    train_audit = pd.concat(audits)
    train_audit.to_csv(out / 'training_window_audit.csv', index=False)
    notes['maturity_violations'] = int((train_audit.max_train_exec_plus_63_plus_5 > train_audit.cutoff_idx).sum())

    # Negative control 1: pseudo events through the same feature code and model family.
    if skip_pseudo:
        pf, pinfo = f.iloc[:0].copy(), dict(skipped='smoke')
    else:
        pf, pinfo = pseudo_panel(card, f, sessions, closes, run_b)
        pf = attach(nm.prepare(pf), sessions)
        if smoke_label_noise_seed is not None:
            rng = np.random.default_rng(smoke_label_noise_seed + 1)
            for h in nm.HORIZONS:
                pf[f'y{h}'] = np.where(np.isfinite(pf[f'y{h}']), rng.normal(size=len(pf)), np.nan)
    notes['pseudo'] = pinfo
    ppreds = [pd.DataFrame(columns=['event_id', 'model', 'horizon', 'oos_year', 'prediction'])]
    for model in ([] if skip_pseudo else card['negative_controls']['pseudo_models']):
        for h in nm.HORIZONS:
            p, arts, imp, aud = nm.walk_forward(pf, sessions, model, h, sample='pseudo')
            ppreds.append(p)
    ppreds = pd.concat(ppreds, ignore_index=True)
    ppreds.to_parquet(out / 'pseudo_oos_predictions.parquet', index=False)

    # Evaluation.
    attrs = ['event_id', 'month', 'tau_date', 'event_kind', 'log_size_lag', 'n_analysts', 'timing'] + \
            [c for c in f.columns if c.startswith('item_')] + LABEL_COLS[1:]
    attrs = list(dict.fromkeys(attrs))
    results, monthly, strata_rows = {}, [], []
    for (model, h), p in preds.groupby(['model', 'horizon']):
        d = p.merge(f[attrs], on='event_id')
        r, ic = evaluate(d, f'y{h}', h)
        r['shuffle_control'] = evl.shuffle_within_date(d.rename(columns={f'y{h}': 'y'}))
        r['calibration'] = evl.calibration(d.rename(columns={f'y{h}': 'y'})).to_dict('records')
        results[f'{model}_h{h}'] = r
        monthly.append(ic.assign(model=model, horizon=h))
        strata_rows += [dict(model=model, horizon=h, **s) for s in strata(d, f'y{h}', h)]
    pd.concat(monthly).to_csv(out / 'monthly_ic.csv', index=False)
    pd.DataFrame(strata_rows).to_csv(out / 'strata_ic.csv', index=False)
    pseudo_res = {}
    pattrs = ['event_id', 'month', 'tau_date'] + [f'y{h}' for h in nm.HORIZONS]
    for (model, h), p in ppreds.groupby(['model', 'horizon']):
        d = p.merge(pf[pattrs], on='event_id').rename(columns={f'y{h}': 'y'})
        pseudo_res[f'{model}_h{h}'] = evl.block_bootstrap(evl.monthly_pooled_ic(d).set_index('month').ic)
    by_key = {k: g for k, g in preds.groupby(['model', 'horizon'])}
    rows = []
    for t in tests['tests']:
        h = t['horizon']
        if t['id'].startswith('IC_'):
            b = results[f"{t['model']}_h{h}"]['primary']
        else:
            b = paired(by_key[(t['model'], h)], by_key[(t['baseline'], h)], f, f'y{h}')
        rows.append(dict(id=t['id'], family=t['family'], model=t['model'], baseline=t.get('baseline'), horizon=h, **b))
    tt = pd.DataFrame(rows)
    for fam in tt.family.unique():
        m = tt.family.eq(fam)
        tt.loc[m, 'p_bh'] = evl.bh(tt.loc[m, 'p_value'])
        tt.loc[m, 'p_by'] = evl.by(tt.loc[m, 'p_value'])
    tt.to_csv(out / 'statistical_tests.csv', index=False)
    (out / 'evaluation_results.json').write_text(json.dumps(dict(models=results, pseudo=pseudo_res), indent=1, default=str))
    # M-L coefficients by training year.
    ml = []
    for h in nm.HORIZONS:
        arts = json.loads((arts_dir / f'M-L_h{h}.json').read_text())
        for y, a in arts.items():
            ml += [dict(horizon=h, oos_year=int(y), term=k, coef_standardized=v) for k, v in a['coef'].items()]
    pd.DataFrame(ml).to_csv(out / 'm_l_coefficients.csv', index=False)

    # Objective conclusions: promotion criteria 1-4 (5 needs Stage D).
    concl = {}
    for model in ('C-GX', 'C-GXP'):
        r = results[f'{model}_h21']
        inc = tt[tt.id.eq(f'PROMO_{model}_vs_C-R0_h21')].iloc[0]
        sh, ps = r['shuffle_control'], pseudo_res.get(f'{model}_h21', {})
        c = {'1_ic_ci_above_zero': bool(r['primary']['ci_low'] > 0),
             '2_both_subperiods_positive': bool(r['2020_2021']['mean'] > 0 and r['2022_2025_previously_observed']['mean'] > 0),
             '3_increment_vs_c_r0_ci_above_zero': bool(inc.ci_low > 0),
             '4_negative_controls': bool(sh['low'] <= 0 <= sh['high'] and ps.get('ci_low', 1) <= 0 <= ps.get('ci_high', -1))}
        concl[model] = dict(criteria=c, all_1_to_4=all(c.values()), primary_ic=r['primary'], subperiods={
            k: r[k]['mean'] for k in ('2020_2021', '2022_2025_previously_observed')}, increment_vs_c_r0=inc.to_dict(),
            shuffle=sh, pseudo=ps)
    eligible = [m for m, v in concl.items() if v['all_1_to_4']]
    objective = dict(exp_id=card['exp_id'], horizon_primary=21, promotion=concl, criterion_5='not assessable in Stage C (portfolio, Stage D)',
                     stage_d_allowed_by_criteria_1_to_4=bool(eligible), eligible_models=eligible,
                     primary_family_significant_bh=tt[(tt.family == 'primary') & (tt.p_bh < .05)].id.tolist(),
                     primary_family_significant_by=tt[(tt.family == 'primary') & (tt.p_by < .05)].id.tolist(),
                     power_note='72 monthly observations; with a monthly IC standard deviation near 0.10 the standard error of the mean is about 0.012. Non-significance is not evidence of no effect; significance also requires subperiod consistency.',
                     trials_in_run=card['trials_in_run'],
                     cumulative_trials=gov.cumulative_trials(REGISTRY) + int(card['trials_in_run']))
    (out / 'objective_conclusions.json').write_text(json.dumps(objective, indent=1, default=str))
    notes['seconds'] = round(time.monotonic() - t0, 1)
    return dict(objective=objective, tests=tt), notes


def write_report_c(out, card, result, notes, integrity, git):
    tt = pd.read_csv(out / 'statistical_tests.csv')
    ev = json.loads((out / 'evaluation_results.json').read_text())
    obj = json.loads((out / 'objective_conclusions.json').read_text())
    f = lambda v: '' if v is None or (isinstance(v, float) and not np.isfinite(v)) else f'{v:.4f}'
    L = [f"# News Impact v1.2 — 阶段 C 报告（{card['exp_id']}）", '',
         f"规格 v1.2（SHA-256 `{card['spec']['sha256'][:16]}…`），Git commit `{git['commit'][:12]}`，工作区{'不干净（diff 已保存）' if git['dirty'] else '干净'}。本次新增试验 {card['trials_in_run']}，累计试验 {obj['cumulative_trials']}。未构建任何组合。", '',
         '## 1. 主检验（月度合并 Spearman IC，OOS 2020–2025）', '',
         '| 检验 | 均值 | 95% 区间 | p | BH | BY | 月数 |', '|---|---|---|---|---|---|---|']
    for r in tt.itertuples():
        L.append(f'| {r.id} | {f(r.mean)} | [{f(r.ci_low)}, {f(r.ci_high)}] | {f(r.p_value)} | {f(r.p_bh)} | {f(r.p_by)} | {r.n_months} |')
    L += ['', '## 2. 子时期、次要指标与负对照', '', '| 模型 | 2020–2021 | 2022–2025（previously_observed） | 剔除 2020-03..06 | 按日 IC（≥10） | Q5−Q1 | 打乱（均值 [范围]） | 伪事件 IC [95%] |',
          '|---|---|---|---|---|---|---|---|']
    for k, r in ev['models'].items():
        ps = ev['pseudo'].get(k)
        pss = f"{f(ps['mean'])} [{f(ps['ci_low'])}, {f(ps['ci_high'])}]" if ps else '—'
        sh = r['shuffle_control']
        L.append(f"| {k} | {f(r['2020_2021']['mean'])} | {f(r['2022_2025_previously_observed']['mean'])} | {f(r['excl_2020_03_06']['mean'])} | "
                 f"{f(r['daily_ic_secondary']['mean'])} | {f(r['q5_minus_q1']['mean'])} | {f(sh['mean'])} [{f(sh['low'])}, {f(sh['high'])}] | {pss} |")
    L += ['', '## 3. 晋级标准（主 horizon 21 日）', '', '```json', json.dumps(obj['promotion'], indent=1, default=str, ensure_ascii=False)[:6000], '```', '',
          f"按标准 1–4，阶段 D {'可以' if obj['stage_d_allowed_by_criteria_1_to_4'] else '不可以'}运行（标准 5 只能在阶段 D 评估）。无论结果如何，阶段 C 结束后停止。", '',
          f"功效说明：{obj['power_note']}", '',
          '## 4. 运行审计', '', '```json', json.dumps({k: notes.get(k) for k in ('maturity_violations', 'pseudo', 'seconds')}, indent=1, default=str), '```', '',
          f"受保护文件：核对 {integrity['files_checked']} 个，{'全部未变' if integrity['unchanged'] else '存在变化'}。", '',
          '分层 IC 见 `strata_ic.csv`，月度 IC 见 `monthly_ic.csv`，校准见 `evaluation_results.json`，M-L 系数见 `m_l_coefficients.csv`，模型与特征重要性见 `models/` 和 `feature_importance.csv`。']
    (out / 'stage_c_report.md').write_text('\n'.join(L) + '\n', encoding='utf-8')
