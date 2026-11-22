"""News Impact v1.3.1 Stage D (exploratory, descriptive): event-book portfolios from saved NI-C-003 predictions.

Called by run_news_impact.py --stage D. No model is retrained; loaded models must reproduce the saved predictions.
Results do not change the V5 verdict or the V6 archive decision (spec v1.3.1).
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
from method import news_impact_governance as gov
from method import news_impact_models as nm
from method import news_impact_portfolio as pf
from method.news_impact_features import training_mask
from experiments.news_impact_stage_c import verify, attach, LABEL_COLS

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / 'experiments/registry.jsonl'
PERIODS = {'2020_2025': ('2019-12-31', '2020-01-01', '2025-12-31'), '2020_2021': ('2019-12-31', '2020-01-01', '2021-12-31'),
           '2022_2025': ('2021-12-31', '2022-01-01', '2025-12-31')}


def approval_record(exp_id):
    rec = [e for e in gov.read_registry(REGISTRY) if e.get('record_type') == 'approval' and e.get('exp_id') == exp_id]
    if not rec:
        raise SystemExit(f'No approval record for {exp_id} in the registry; Stage D requires explicit approval')
    return rec[-1]


def thresholds_from_saved_models(card, f, sessions, preds, run_c, tol):
    """Training-window in-sample prediction percentiles from the saved LightGBM models (no refit)."""
    import lightgbm as lgb
    th, checks = {}, []
    for model in card['books']['models']:
        spec = nm.MODELS[model]
        if spec['kind'] != 'lgbm':
            raise SystemExit(f'{model} is not a LightGBM model')
        base = nm.sample_mask(f, spec['sample']) & f.model_eligible.astype(bool)
        for h in card['books']['horizons']:
            arts = json.loads((run_c / 'models' / f'{model}_h{h}.json').read_text())
            label = f'y{h}'
            for Y, art in arts.items():
                Y = int(Y)
                T = int(sessions.searchsorted(pd.Timestamp(f'{Y}-01-01')))
                tr = base & (f.day0 >= pd.Timestamp(nm.TRAIN_START)) & np.isfinite(f[label].astype(float)) & training_mask(f.exec_idx.to_numpy(), T)
                te = base & f.day0.dt.year.eq(Y)
                booster = lgb.Booster(model_str=art['model_text'])
                p_tr = booster.predict(nm._lgb_frame(f[tr], spec, art['categories']))
                p_te = pd.Series(booster.predict(nm._lgb_frame(f[te], spec, art['categories'])), index=f.event_id[te].to_numpy())
                saved = preds[(preds.model == model) & (preds.horizon == h) & (preds.oos_year == Y)].set_index('event_id').prediction
                diff = float(np.max(np.abs(p_te.reindex(saved.index).to_numpy() - saved.to_numpy()))) if len(saved) else 0.0
                same_rows = bool(set(saved.index) == set(p_te.index))
                checks.append(dict(model=model, horizon=h, oos_year=Y, train_rows=int(tr.sum()), oos_rows=int(len(saved)),
                                   max_abs_diff=diff, same_rows=same_rows, ok=bool(same_rows and diff <= tol)))
                th.setdefault((model, h), {})[Y] = (float(np.quantile(p_tr, .2)), float(np.quantile(p_tr, .8)))
    return th, pd.DataFrame(checks)


def stage_d(card, out, notes):
    t0 = time.monotonic()
    notes['approval'] = approval_record(card['exp_id'])
    run_c, c_hashes = verify(card['inputs']['stage_c_exp_id'])
    run_b, b_hashes = verify(card['inputs']['stage_b_exp_id'])
    notes['inputs'] = dict(stage_c=dict(run=str(run_c.relative_to(ROOT)), sha256=c_hashes), stage_b=dict(run=str(run_b.relative_to(ROOT)), sha256=b_hashes))
    dcard = yaml.safe_load((ROOT / card['inputs']['data_card']).read_text())
    clock = MarketClock(dcard['calendar']['clock_start'], dcard['calendar']['clock_end'])
    sessions = clock.sessions
    preds = pd.read_parquet(run_c / 'oos_predictions.parquet')
    fp = pd.read_parquet(run_b / 'feature_panel.parquet')
    lab = pd.read_parquet(run_b / 'label_panel.parquet')
    f = attach(nm.prepare(fp.merge(lab[LABEL_COLS], on='event_id')), sessions)

    # 1. Thresholds from the saved models; the reload must reproduce the saved OOS predictions.
    th, chk = thresholds_from_saved_models(card, f, sessions, preds, run_c, 1e-9)
    chk.to_csv(out / 'model_reload_check.csv', index=False)
    pd.DataFrame([dict(model=m, horizon=h, oos_year=y, p20=v[0], p80=v[1]) for (m, h), d in th.items() for y, v in d.items()]).to_csv(
        out / 'selection_thresholds.csv', index=False)
    notes['model_reload_ok'] = bool(chk.ok.all())
    if not chk.ok.all():
        notes['stopped'] = 'saved models do not reproduce the saved OOS predictions'
        return dict(stopped=True), {}

    # 2. Market data (read only) -> Method A returns, membership, dollar volume, prices.
    from experiments.news_impact_stage_b import read_market_inputs, build_daily_panel
    settings = json.loads((ROOT / 'config/settings.json').read_text())
    access = DataAccess(settings['wrds_user'])
    reader = src.CatalogReader(access)
    try:
        mkt = read_market_inputs(dcard, access, reader)
        pd.DataFrame(access.query_stats).to_csv(out / 'query_timings.csv', index=False)
    finally:
        access.close()
    panel, _, ctx = build_daily_panel(dcard, mkt, sessions, keep_context=True)
    R = pf.BookReturns.from_context(ctx)
    prc = mkt['liq'].pivot(index='dlycaldt', columns='permno', values='dlyprc').reindex(index=panel.calendar, columns=panel.permnos).abs().to_numpy(float)
    del mkt, ctx
    if not (R.calendar.equals(panel.calendar) and (R.permnos == panel.permnos).all()):
        raise SystemExit('Return flags and panel are not aligned')
    off = int(sessions.searchsorted(panel.calendar[0]))
    if not (fp.prow.to_numpy() == fp.idx.to_numpy() - off).all():
        raise SystemExit('Feature panel rows do not match the rebuilt calendar')
    start_row = int(panel.calendar.searchsorted(pd.Timestamp(card['books']['period']['start_nav_session'])))
    end_row = int(panel.calendar.searchsorted(pd.Timestamp(card['books']['period']['last']), side='right') - 1)
    if panel.calendar[start_row] != pd.Timestamp(card['books']['period']['start_nav_session']):
        raise SystemExit('Start NAV session is not a trading session')
    notes['period'] = dict(start=str(panel.calendar[start_row].date()), end=str(panel.calendar[end_row].date()), sessions=end_row - start_row)
    liq = pf.monthly_liquidity_table(panel.calendar, panel.member, panel.dvol)
    liq.to_csv(out / 'liquidity_thresholds_by_month.csv')
    attrs = f[['event_id', 'permno', 'prow', 'tau_date', 'dollar_volume_median60']].copy()
    cols = panel.cols(attrs.permno)
    rt = attrs.prow.to_numpy() + 1
    okp = (cols >= 0) & (rt < panel.T)
    price_tau = pd.Series(np.where(okp, prc[np.clip(rt, 0, panel.T - 1), np.clip(cols, 0, None)], np.nan), index=attrs.event_id.to_numpy())

    # 3. Books.
    daily_all, lots_all, audits, filt = [], [], {}, []
    for model in card['books']['models']:
        for h in card['books']['horizons']:
            pr = preds[(preds.model == model) & (preds.horizon == h)][['event_id', 'prediction', 'oos_year']]
            o = {s: pf.build_orders(pr, attrs, th[(model, h)], liq, price_tau, s) for s in (1, -1)}
            for s, d in o.items():
                filt.append(dict(model=model, horizon=h, side='long' if s > 0 else 'short', predictions=len(d), selected=int(d.selected.sum()),
                                 selected_fail_price=int((d.selected & ~d.pass_price).sum()),
                                 selected_fail_dollar_volume=int((d.selected & ~d.pass_dollar_volume).sum()), orders=int(d.order.sum())))
            for book in ('long_only', 'long_short'):
                orders = o[1] if book == 'long_only' else pd.concat([o[1], o[-1]], ignore_index=True)
                for cost in ('base', 'tiered'):
                    key = f'{model}|h{h}|{book}|{cost}'
                    daily, lots, audit = pf.run_book(orders, R, h, start_row, end_row, cost_model=cost)
                    audits[key] = audit
                    daily_all.append(daily.assign(book=key))
                    lots_all.append(lots.assign(book=key))
    pd.DataFrame(filt).to_csv(out / 'order_filter_audit.csv', index=False)
    daily = pd.concat(daily_all, ignore_index=True)
    daily['prev_nav'] = daily.groupby('book').nav.shift(1).fillna(1.0)     # NAV = 1 at the start close
    daily.to_parquet(out / 'book_daily.parquet', index=False)
    lots = pd.concat(lots_all, ignore_index=True)
    lots.drop(columns=[c for c in ('col',) if c in lots]).to_parquet(out / 'book_lots.parquet', index=False)
    (out / 'book_audit.json').write_text(json.dumps(audits, indent=1, default=str))

    # 4. Benchmarks and metrics.
    dates = panel.calendar[start_row + 1:end_row + 1]
    market = pd.Series(panel.m[start_row + 1:end_row + 1], index=dates)
    ew, ew_excl = pf.equal_weight_returns(R, panel.member, start_row, end_row)
    notes['equal_weight_excluded_member_day_share'] = ew_excl
    bench = {'SP500_TR': market, 'same_pool_EW': ew}
    rets = {}
    for key, g in daily.groupby('book'):
        nav = g.set_index('date').nav
        rets[key] = nav / nav.shift(1).fillna(1.0) - 1
    rows, ex = [], []
    for period, (s0, a, b) in PERIODS.items():
        for name, r in bench.items():
            x = r[(r.index >= a) & (r.index <= b)]
            rows.append(dict(book=name, period=period, status='benchmark', **pf.path_metrics(x, market, s0, b)))
        for key, r in rets.items():
            x = r[(r.index >= a) & (r.index <= b)]
            st = audits[key]['status']
            g = daily[daily.book.eq(key)]
            g = g[(g.date >= a) & (g.date <= b)]
            act = pf.book_activity(g) if len(g) else {}
            end = b if st == 'strict_complete' else audits[key]['cutoff']
            rows.append(dict(book=key, period=period, status=st, **pf.path_metrics(x, market, s0, end), **act))
            model, hh, book, cost = key.split('|')
            for name, br in bench.items():
                ex.append(dict(book=key, period=period, versus=name, **pf.excess_metrics(x, br, s0, end)))
            if model != 'C-S0':
                base_key = f'C-S0|{hh}|{book}|{cost}'
                y = rets[base_key]
                ex.append(dict(book=key, period=period, versus=base_key, **pf.excess_metrics(x, y[(y.index >= a) & (y.index <= b)], s0, end)))
    met = pd.DataFrame(rows)
    met.to_csv(out / 'book_metrics.csv', index=False)
    exc = pd.DataFrame(ex)
    exc.to_csv(out / 'book_excess.csv', index=False)
    notes['book_status'] = {k: v['status'] for k, v in audits.items()}
    notes['counts'] = dict(books=len(audits), lots=int(len(lots)), seconds=round(time.monotonic() - t0, 1))
    return dict(stopped=False, metrics=met, excess=exc), notes['counts']


def book_comparisons(daily, audits, bench_rows=None):
    """Book-vs-C-S0 comparisons from the saved daily paths on their common valued window (descriptive)."""
    rets = {}
    for key, g in daily.groupby('book'):
        nav = g.set_index('date').nav
        rets[key] = nav / nav.shift(1).fillna(1.0) - 1
    rows = []
    for period, (s0, a, b) in PERIODS.items():
        for key, r in rets.items():
            model, hh, book, cost = key.split('|')
            if model == 'C-S0':
                continue
            base_key = f'C-S0|{hh}|{book}|{cost}'
            x, y = r[(r.index >= a) & (r.index <= b)], rets[base_key][(rets[base_key].index >= a) & (rets[base_key].index <= b)]
            rows.append(dict(book=key, period=period, versus=base_key, **pf.excess_metrics(x, y, s0, b)))
    return pd.DataFrame(rows)


def regenerate_outputs(out, card):
    """Rebuild the C-S0 comparisons (common window) and the report from the saved outputs; originals kept as *_original."""
    out = Path(out)
    daily = pd.read_parquet(out / 'book_daily.parquet')
    audits = json.loads((out / 'book_audit.json').read_text())
    exc = pd.read_csv(out / 'book_excess.csv')
    if not (out / 'book_excess_original.csv').exists():
        (out / 'book_excess.csv').rename(out / 'book_excess_original.csv')
    if (out / 'stage_d_report.md').exists() and not (out / 'stage_d_report_original.md').exists():
        (out / 'stage_d_report.md').rename(out / 'stage_d_report_original.md')
    bench = exc[~exc.versus.str.startswith('C-S0')].copy()
    last = daily.groupby('book').date.max()
    def common_end(r):
        d = daily[daily.book.eq(r.book) & (daily.date >= PERIODS[r.period][1]) & (daily.date <= PERIODS[r.period][2])]
        return str(d.date.max().date()) if len(d) else None
    bench['common_end'] = [common_end(r) for r in bench.itertuples()]
    new = pd.concat([bench, book_comparisons(daily, audits)], ignore_index=True)
    new.to_csv(out / 'book_excess.csv', index=False)
    return new


def write_report_d(out, card, result, notes, integrity, git):
    f = lambda v, p=4: '' if v is None or (isinstance(v, float) and not np.isfinite(v)) else f'{v:.{p}f}'
    pct = lambda v: '' if v is None or (isinstance(v, float) and not np.isfinite(v)) else f'{100 * v:.2f}%'
    ap = notes.get('approval', {})
    L = [f"# News Impact v1.3.1 — 阶段 D 描述性组合报告（{card['exp_id']}，exploratory）", '',
         f"规格 v1.3.1（SHA-256 `{card['spec']['sha256'][:16]}…`），Git commit `{git['commit'][:12]}`，工作区{'不干净（diff 已保存）' if git['dirty'] else '干净'}。",
         f"批准：{ap.get('approver')}，{ap.get('approved_at_utc')}（登记表 `record_type=approval`）。",
         '本报告只描述 NI-C-003 已保存 OOS 预测的收益表现：不改变 V5 判定（未通过），不改变 V6 归档决定，不得用于修改任何模型、特征、阈值、持有期或组合规则。'
         f"组合层试验 {card['portfolio_trials_in_run']} 个（3 模型 × 3 持有期 × long-only/long-short），模型层累计试验仍为 45 个。", '']
    if result.get('stopped'):
        L += [f"**停止**：{notes.get('stopped')}"]
        (out / 'stage_d_report.md').write_text('\n'.join(L) + '\n', encoding='utf-8')
        return
    met = pd.read_csv(out / 'book_metrics.csv')
    exc = pd.read_csv(out / 'book_excess.csv')
    chk = pd.read_csv(out / 'model_reload_check.csv')
    filt = pd.read_csv(out / 'order_filter_audit.csv')
    audits = json.loads((out / 'book_audit.json').read_text())
    daily_last = pd.read_parquet(out / 'book_daily.parquet', columns=['book', 'date']).groupby('book').date.max()
    cover = {k: str(daily_last[k].date()) for k in audits}
    inc = {k: a for k, a in audits.items() if a['status'] != 'strict_complete'}
    L += ['## 0. 严格路径状态（先读）', '',
          f"{len(audits)} 本书中 {len(inc)} 本为 `strict_incomplete`。按实验卡预先登记的规则，持仓股票出现现有 Method A 策略判为未解析的收益区间时，严格路径在该日截止，只报告截止日之前的指标，不与完整期间指标比较，也不以假设收益补齐。", '',
          '| 截止日 | 触发 PERMNO | 书数 |', '|---|---|---|']
    import collections
    cnt = collections.Counter((a['cutoff'], a.get('reason', '').split('PERMNO ')[-1].split(' ')[0]) for a in inc.values())
    L += [f'| {c} | {p_} | {n} |' for (c, p_), n in sorted(cnt.items())]
    L += ['', '下表“覆盖至”为该书严格路径的最后估值日（截止日前一个交易日）；“同窗口”基准为同一窗口内的基准 CAGR。2022–2025 分段在所有截止早于 2022 年的书上无数据。', '']
    L += ['## 1. 输入核对', '', f"已保存模型重新加载后复现 OOS 预测：{len(chk)} 个模型-年全部一致（最大绝对差 {chk.max_abs_diff.max():.2e}）。选股阈值为各模型-年训练窗口内样本内预测的 20%/80% 分位（`selection_thresholds.csv`）。", '',
          '| 模型 | h | 方向 | OOS 预测 | 入选 | 价格<5 剔除 | 成交额剔除 | 下单 |', '|---|---|---|---|---|---|---|---|']
    L += [f'| {r.model} | {r.horizon} | {r.side} | {r.predictions} | {r.selected} | {r.selected_fail_price} | {r.selected_fail_dollar_volume} | {r.orders} |' for r in filt.itertuples()]
    full = met[met.period.eq('2020_2025')]
    def bench_cagr(book, period, name):
        q = exc[exc.book.eq(book) & exc.period.eq(period) & exc.versus.eq(name)]
        m = met[met.book.eq(book) & met.period.eq(period)]
        return m.cagr.iloc[0] - q.cagr_difference.iloc[0] if len(q) and len(m) else np.nan
    L += ['', '## 2. 主表：long-only，10bps 单边（自 2020-01-02 起，至各书“覆盖至”）', '',
          '| 书 | 覆盖至 | 窗口总收益 | 净 CAGR（年化） | Sharpe | 最大回撤 | 波动率 | Beta | 平均持仓（笔/股） | 平均资金使用率 | 年换手 | 成本拖累/年 | 同窗口 S&P500 TR CAGR | 同窗口等权 CAGR |',
          '|---|---|---|---|---|---|---|---|---|---|---|---|---|---|']
    for r in full[full.book.str.endswith('|long_only|base')].sort_values('book').itertuples():
        L.append(f"| {r.book.replace('|long_only|base', '')} | {cover[r.book]} | {pct(r.total_return)} | {pct(r.cagr)} | {f(r.sharpe, 2)} | {pct(r.max_drawdown)} | {pct(r.volatility)} | {f(r.beta, 2)} | "
                 f"{f(r.avg_lots, 1)} / {f(r.avg_stocks, 1)} | {pct(r.capital_usage_long)} | {f(r.annual_turnover, 2)} | {pct(r.cost_drag)} | "
                 f"{pct(bench_cagr(r.book, '2020_2025', 'SP500_TR'))} | {pct(bench_cagr(r.book, '2020_2025', 'same_pool_EW'))} |")
    L += ['', '基准完整期间（2020-01 至 2025-12，仅作背景，不与上表截断路径比较）：', '', '| 基准 | CAGR | Sharpe | 最大回撤 | 波动率 | Beta |', '|---|---|---|---|---|---|']
    for r in full[full.status.eq('benchmark')].itertuples():
        L.append(f'| {r.book} | {pct(r.cagr)} | {f(r.sharpe, 2)} | {pct(r.max_drawdown)} | {pct(r.volatility)} | {f(r.beta, 2)} |')
    L += ['', f"同股票池等权：PIT S&P 500 成员每日等权再平衡，无成本；剔除无单日可观测收益的成员-日 {pct(notes.get('equal_weight_excluded_member_day_share'))}。", '',
          '## 3. 超额收益（long-only，10bps，同窗口）', '', '| 书 | 对照 | 共同窗口至 | 年化超额（算术） | 跟踪误差 | 比值 | CAGR 差 |', '|---|---|---|---|---|---|---|']
    e = exc[exc.period.eq('2020_2025') & exc.book.str.endswith('|long_only|base')].sort_values(['book', 'versus'])
    for r in e.itertuples():
        L.append(f"| {r.book.replace('|long_only|base', '')} | {r.versus.replace('|long_only|base', '')} | {r.common_end} | {pct(r.ann_excess)} | {pct(r.tracking_error)} | {f(r.excess_ratio, 2)} | {pct(r.cagr_difference)} |")
    L += ['', 'C-GX、C-GXP 相对同持有期 C-S0 的差即“新闻信息的增量收益”（描述性，无推断），只在两本书都有严格估值的共同窗口内计算。', '',
          '## 4. 分段结果（同一连续路径的切片，long-only，10bps）', '',
          '| 书 | 2020–2021 覆盖至 | CAGR | Sharpe | 最大回撤 | 2022–2025 CAGR | 相对 C-S0 年化超额 2020–21 | 相对等权年化超额 2020–21 |', '|---|---|---|---|---|---|---|---|']
    for b in sorted(full.book[full.book.str.endswith('|long_only|base')]) + ['SP500_TR', 'same_pool_EW']:
        a1 = met[met.book.eq(b) & met.period.eq('2020_2021')].iloc[0]
        a2 = met[met.book.eq(b) & met.period.eq('2022_2025')].iloc[0]
        def exv(period, vs):
            q = exc[exc.book.eq(b) & exc.period.eq(period) & exc.versus.eq(vs)]
            return pct(q.ann_excess.iloc[0]) if len(q) else '—'
        s0 = b.replace(b.split('|')[0], 'C-S0') if '|' in b else ''
        c1 = min(cover.get(b, '2021-12-31'), '2021-12-31') if '|' in b else '2021-12-31'
        L.append(f"| {b.replace('|long_only|base', '')} | {c1} | {pct(a1.cagr)} | {f(a1.sharpe, 2)} | {pct(a1.max_drawdown)} | {pct(a2.cagr) if np.isfinite(a2.cagr) else '无数据'} | "
                 f"{exv('2020_2021', s0) if s0 and not b.startswith('C-S0') else '—'} | {exv('2020_2021', 'same_pool_EW') if '|' in b else '—'} |")
    L += ['', '## 5. 成本敏感性（按流动性三分位 5/10/20bps 单边，与 10bps 对比，同一截断窗口）', '',
          '| 书 | 方向 | 覆盖至 | 10bps CAGR | 分层 CAGR | 10bps Sharpe | 分层 Sharpe | 10bps 成本拖累 | 分层成本拖累 | 分层相对 C-S0 年化超额 |', '|---|---|---|---|---|---|---|---|---|---|']
    for b in sorted(full.book[full.book.str.endswith('|base') & ~full.status.eq('benchmark')]):
        t = b.replace('|base', '|tiered')
        x, y = full[full.book.eq(b)].iloc[0], full[full.book.eq(t)].iloc[0]
        q = exc[exc.book.eq(t) & exc.period.eq('2020_2025') & exc.versus.str.startswith('C-S0')]
        m, hh, side, _ = b.split('|')
        L.append(f"| {m}|{hh} | {side} | {cover[b]} | {pct(x.cagr)} | {pct(y.cagr)} | {f(x.sharpe, 2)} | {f(y.sharpe, 2)} | {pct(x.cost_drag)} | {pct(y.cost_drag)} | {pct(q.ann_excess.iloc[0]) if len(q) else '—'} |")
    L += ['', '## 6. long-short 敏感性（10bps；空头假设可借、借券费 0、按收盘结算）', '',
          '| 书 | 覆盖至 | 净 CAGR | Sharpe | 最大回撤 | 波动率 | Beta | 多头/空头资金使用率 | 相对 C-S0 年化超额 |', '|---|---|---|---|---|---|---|---|---|']
    for r in full[full.book.str.endswith('|long_short|base')].sort_values('book').itertuples():
        q = exc[exc.book.eq(r.book) & exc.period.eq('2020_2025') & exc.versus.str.startswith('C-S0')]
        L.append(f"| {r.book.replace('|long_short|base', '')} | {cover[r.book]} | {pct(r.cagr)} | {f(r.sharpe, 2)} | {pct(r.max_drawdown)} | {pct(r.volatility)} | {f(r.beta, 2)} | "
                 f"{pct(r.capital_usage_long)} / {pct(r.capital_usage_short)} | {pct(q.ann_excess.iloc[0]) if len(q) else '—'} |")
    keys = ('filled', 'unfilled_not_tradable', 'cut_by_stock_cap', 'cut_by_gross_cap', 'cut_by_cash', 'not_filled_no_room', 'delayed_exits',
            'stale_lot_sessions', 'locked_terminal_claims')
    L += ['', '## 7. 账本审计', '', '| 书 | 状态 | ' + ' | '.join(keys) + ' |', '|---|---|' + '---|' * len(keys)]
    for k, a in audits.items():
        if k.endswith('|base'):
            L.append(f"| {k} | {a['status']}{' 截止 ' + str(a['cutoff']) if a.get('cutoff') else ''} | " + ' | '.join(str(a.get(x, '')) for x in keys) + ' |')
    L += ['', '每个交易日核对 NAV 变化 = 已标记盈亏 − 成本（交易只在现金与持仓之间转移），截止日前全部通过；不一致会使运行停止。缺价日保持上次确认估值（pending），恢复日一次性计入核实的跨期收益；退市后的核实终值作为锁定的未结算权益保留，不作为可再投资现金。期末未平仓位按最后估值日收盘标记，未扣出场成本。', '',
          '## 8. 运行审计', '', '```json', json.dumps({k: notes.get(k) for k in ('period', 'model_reload_ok', 'counts')}, indent=1, default=str), '```', '',
          f"受保护文件：核对 {integrity['files_checked']} 个，{'全部未变' if integrity['unchanged'] else '存在变化'}。", '',
          '明细：`book_metrics.csv`（全部书 × 期间）、`book_excess.csv`、`book_daily.parquet`、`book_lots.parquet`、`book_audit.json`、`order_filter_audit.csv`、`liquidity_thresholds_by_month.csv`。']
    (out / 'stage_d_report.md').write_text('\n'.join(L) + '\n', encoding='utf-8')
