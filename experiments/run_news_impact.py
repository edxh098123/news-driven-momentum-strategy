"""News Impact Learning v1.1 entry (research/NEWS_IMPACT_ML_SPEC.md).

Stage A only: data and event tables, gate evaluation, audit report, then stop.
  python experiments/run_news_impact.py --build-macro-calendar   # official pages -> data/metadata
  python experiments/run_news_impact.py --stage A --card config/news_impact/NI-A-001.yaml
No return labels, features, models or portfolios are produced here.
"""
import argparse
import json
import logging
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
import duckdb
import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from data.collect import DataAccess  # noqa: E402
from data.news.timestamps import MarketClock  # noqa: E402
from data.news.mapping import target_universe_links  # noqa: E402
from data.news import impact_sources as src  # noqa: E402
from data.news import macro_calendar as mc  # noqa: E402
from method import news_impact_events as ev  # noqa: E402
from method import news_impact_governance as gov  # noqa: E402

CALENDAR = ROOT / 'data/metadata/macro_calendar.csv'
CALENDAR_PROVENANCE = ROOT / 'data/metadata/macro_calendar_provenance.json'
BLS_LINKS = ROOT / 'data/metadata/bls_empsit_archive_links.csv'
REGISTRY = ROOT / 'experiments/registry.jsonl'


def build_macro_calendar():
    started = time.monotonic()
    fomc, pages = mc.build_fomc(range(2015, 2026))
    employment = mc.build_employment(BLS_LINKS, '2015-01-01', '2025-12-31')
    calendar = mc.overlap_flags(mc.assemble(fomc, employment))
    digest = mc.write_calendar(calendar, CALENDAR)
    CALENDAR_PROVENANCE.write_text(json.dumps(dict(
        built_at=datetime.now(timezone.utc).isoformat(), csv_sha256=digest, rows=len(calendar),
        fomc_pages=pages, bls_links_file=str(BLS_LINKS.relative_to(ROOT)), bls_links_sha256=gov.sha256_file(BLS_LINKS),
        bls_note='BLS archive page refused automated HTTP requests (403); its links were transcribed with a web-reader tool '
                 'and every release date is independently verified against ALFRED PAYEMS vintages.',
        fomc_time_note='Release time is the time printed on the statement page; pages printing only "For immediate release" '
                       'use the spec default 14:00 ET and are labeled as such.',
        seconds=round(time.monotonic() - started, 1)), indent=2, default=str))
    print(calendar.groupby(['event_code', 'verification_status']).size())
    return calendar


# ------------------------------------------------------------------ audits
def archive_reuse_checks(archive):
    """Section 11 checklist against the existing event-diagnostics master (read only)."""
    con = duckdb.connect()
    con.execute(f"create view m as select * from read_parquet('{archive}/event_master.parquet/*.parquet', union_by_name=true)")
    cols = {r[0] for r in con.execute('describe m').fetchall()}
    rp = con.execute("""select year(first_seen_at) y, count(*) n, avg((relevance is not null)::int) rel,
        avg((not ess_missing)::int) ess, avg((event_subtype is not null and event_subtype<>'')::int) cat
        from m where first_source='ravenpack' and year(first_seen_at) between 2015 and 2025 group by 1 order by 1""").df()
    sec = con.execute("""select native_identity from m where first_source='sec'
        and coalesce(year(first_seen_at), year(first_seen_date)) between 2015 and 2025""").df()
    ibes_years = con.execute("""select year(first_seen_date) y, count(*) n from m where first_source='ibes'
        and year(first_seen_date) between 2014 and 2025 group by 1 order by 1""").df()
    con.close()
    return cols, rp, set(sec.native_identity), ibes_years


def timing_cross_check(c1, filings):
    """IBES anntims (assumed ET) vs SEC acceptance (ET) for same-day Item 2.02 filings."""
    f = filings[filings.items_all.str.split(';').map(lambda v: ev.EARNINGS_ITEM in v) & filings.acceptance_ts_utc.notna()].copy()
    f['acc_date'] = f.acceptance_ts_utc.dt.tz_convert(ev.ET).dt.tz_localize(None).dt.normalize()
    k = c1[c1.announce_ts_utc.notna()][['c1_id', 'permno', 'anndats', 'timing', 'announce_ts_utc', 'day0']].merge(
        f[['permno', 'acc_date', 'timing', 'acceptance_ts_utc', 'day0']], left_on=['permno', 'anndats'],
        right_on=['permno', 'acc_date'], suffixes=('_ibes', '_sec'))
    k = k.sort_values('acceptance_ts_utc').drop_duplicates('c1_id')
    k['minutes_sec_minus_ibes'] = (k.acceptance_ts_utc - pd.to_datetime(k.announce_ts_utc, utc=True)).dt.total_seconds() / 60
    k['label_agree'] = k.timing_ibes.eq(k.timing_sec)
    k['day0_agree'] = k.day0_ibes.eq(k.day0_sec)
    day_gap = c1[['permno', 'day0']].merge(f[['permno', 'day0']].rename(columns={'day0': 'day0_202'}), on='permno')
    return k, day_gap


def pct(x):
    return None if x is None or pd.isna(x) else round(float(x), 6)


# ------------------------------------------------------------------ stage A
def stage_a(card, out, notes):
    w = card['sample']
    start, end = w['events_start'], w['events_end']
    clock = MarketClock(card['calendar']['clock_start'], card['calendar']['clock_end'])
    settings = json.loads((ROOT / 'config/settings.json').read_text())
    access = DataAccess(settings['wrds_user'])
    reader = src.CatalogReader(access)
    t0 = time.monotonic()
    try:
        members, links, link_diag = target_universe_links(access, start, end)
        notes['link_diagnostics'] = link_diag
        tickers = sorted(links.loc[links.source.eq('ibes'), 'source_entity_id'].dropna().unique())
        ciks = sorted(links.loc[links.source.eq('sec'), 'source_entity_id'].dropna().unique())
        actuals = src.ibes_actuals(reader, tickers, start, end)
        c1, c1_audit = ev.build_c1(actuals, links, clock, start, end)
        permnos = sorted(set(c1.permno) | set(members.permno.astype(int)))
        estimates = src.ibes_estimates(reader, tickers, w['estimate_fpedats_start'], end)
        factors = src.crsp_price_factors(reader, sorted(c1.permno.unique()), w['crsp_factor_start'], card['calendar']['clock_end'])
        ccm = src.ccm_links(reader, permnos)
        fundq = src.compustat_rdq(reader, sorted(ccm.gvkey.dropna().unique()), w['fundq_datadate_start'], end)
        items = src.items_8k(reader, ciks, start, end)
        item_list = src.items_8k_list(reader)
        guidance = src.ibes_guidance(reader, tickers, start, end)
        notes['query_count'] = len(access.query_stats)
        notes['query_seconds'] = round(sum(q['seconds'] for q in access.query_stats), 1)
        pd.DataFrame(access.query_stats).to_csv(out / 'query_timings.csv', index=False)
    finally:
        access.close()
    pd.DataFrame(reader.audit).drop_duplicates().to_csv(out / 'schema_audit.csv', index=False)

    rules = card['rules']
    rdq = ev.rdq_agreement(c1, ccm, fundq, clock, rules['rdq_match_window_days'])
    sue, sue_rows = ev.consensus_sue(c1, estimates, factors, clock, rules['consensus_max_age_days'], rules['consensus_min_estimates'])
    filings, f_audit = ev.build_8k_filings(items, links, item_list, clock, start, end)
    g_rule = rules['c3_reliability']
    g_summary, c3_ok, g_mapped = ev.guidance_audit(guidance, links, c1, g_rule['activation_lag_le1_min_share'],
                                                   g_rule['modal_anntims_max_share'], g_rule['unmodified_min_share'])
    c3 = ev.build_c3(g_mapped, clock, start, end) if c3_ok else None
    clusters = ev.cluster_corporate(c1, filings, c3)
    calendar = pd.read_csv(CALENDAR)
    macro = ev.macro_events(calendar, clock, start, end)

    # --- corporate event master
    c1x = c1.merge(sue, on='c1_id', how='left').merge(rdq[['c1_id', 'gvkey', 'rdq', 'rdq_session_distance', 'rdq_status']],
                                                      on='c1_id', how='left')
    c1_cols = ['c1_id', 'ticker', 'pends', 'anndats', 'value', 'curr_act', 'actdats', 'actual_available_at', 'gvkey', 'rdq',
               'rdq_status', 'rdq_session_distance', 'consensus_median', 'n_estimates', 'consensus_std', 'majority_pdf',
               'price_date', 'price_m5', 'sue_eps', 'sue_status', 'sue_available_by_tau', 'sue_eps_pit']
    clusters['c1_id'] = clusters.c1_ids.str.split(';').str[0].replace('', np.nan)
    master = clusters.merge(c1x[c1_cols].rename(columns={'value': 'eps_actual'}), on='c1_id', how='left')
    master['n_c1_same_day'] = clusters.c1_ids.str.split(';').map(lambda v: len([i for i in v if i]))
    master = ev.attach_decision_times(master, clock)
    master['sample_split'] = ev.sample_split(master.day0)
    master['events_start'] = start
    master.to_parquet(out / 'event_master_corporate.parquet', index=False)
    c1x.drop(columns=[c for c in ('anntims', 'acttims') if c in c1x]).to_parquet(out / 'c1_earnings_events.parquet', index=False)
    filings.drop(columns=['secatime']).assign(secadate=lambda d: d.secadate.astype(str)).to_parquet(
        out / 'c2_8k_filings.parquet', index=False)
    if c3 is not None:
        c3.to_parquet(out / 'c3_guidance_events.parquet', index=False)
    macro_out = macro.drop(columns=['notes'], errors='ignore')
    macro_out.to_parquet(out / 'event_master_macro.parquet', index=False)
    calendar.to_csv(out / 'macro_calendar.csv', index=False)

    # --- gate 1: rdq
    rdq_counts = rdq.rdq_status.value_counts()
    comparable = rdq.rdq_status.isin(['agree_within_1_session', 'disagree'])
    rdq_rate = rdq.rdq_status.eq('agree_within_1_session')[comparable].mean()
    rdq_by_year = rdq.assign(year=c1.set_index('c1_id').day0.reindex(rdq.c1_id).dt.year.to_numpy(), comparable=comparable,
                             agree=rdq.rdq_status.eq('agree_within_1_session')).groupby('year').agg(
        events=('c1_id', 'size'), comparable=('comparable', 'sum'), agree=('agree', 'sum'))
    rdq_by_year['agree_rate'] = rdq_by_year.agree / rdq_by_year.comparable
    rdq_by_year.to_csv(out / 'ibes_rdq_agreement_by_year.csv')
    rdq.rdq_session_distance.value_counts(dropna=False).sort_index().rename('events').to_csv(out / 'ibes_rdq_distance_distribution.csv')

    # --- gate 2: anntims coverage and timing distribution
    tim = c1.assign(year=c1.day0.dt.year).groupby(['year', 'timing']).size().unstack(fill_value=0)
    tim['anntims_known_share'] = 1 - tim.get('unknown', 0) / tim.sum(axis=1)
    tim.to_csv(out / 'c1_timing_distribution_by_year.csv')
    timing_total = c1.timing.value_counts().to_dict()
    cross, day_gap = timing_cross_check(c1, filings)
    cross_summary = dict(pairs=len(cross), label_agree_share=pct(cross.label_agree.mean()) if len(cross) else None,
                         day0_agree_share=pct(cross.day0_agree.mean()) if len(cross) else None,
                         median_minutes_sec_minus_ibes=pct(cross.minutes_sec_minus_ibes.median()) if len(cross) else None,
                         share_abs_minutes_le_60=pct(cross.minutes_sec_minus_ibes.abs().le(60).mean()) if len(cross) else None,
                         label_crosstab=pd.crosstab(cross.timing_ibes, cross.timing_sec).to_dict() if len(cross) else {})
    gap = (day_gap.day0_202 - day_gap.day0).dt.days
    near = day_gap[gap.abs().le(7)]
    s = ev.Sessions(clock)
    near_gap = pd.Series(s.index_on_or_after(near.day0_202) - s.index_on_or_after(near.day0)).value_counts().sort_index()
    cross_summary['item202_minus_c1_day0_sessions_within_7_calendar_days'] = {int(k): int(v) for k, v in near_gap.items()}

    # --- gate 3: SUE coverage
    sx = c1[['c1_id', 'day0']].merge(sue, on='c1_id')
    sue_rate_pit = sx.sue_available_by_tau.mean()
    sue_rate_raw = sx.sue_status.eq('computed').mean()
    sue_year = sx.assign(year=sx.day0.dt.year, computed=sx.sue_status.eq('computed')).groupby('year').agg(
        events=('c1_id', 'size'), computed=('computed', 'mean'), available_by_tau=('sue_available_by_tau', 'mean'))
    sue_year.to_csv(out / 'sue_coverage_by_year.csv')
    sue.sue_status.value_counts().rename('events').to_csv(out / 'sue_status_counts.csv')
    pd.Series(sue_rows, name='rows').to_csv(out / 'consensus_row_filters.csv')
    nest = sue.n_estimates.describe().to_dict()

    # --- gate 4: macro calendar
    fomc = calendar[calendar.event_code.eq('M1')]
    regular = fomc[fomc.scheduled.astype(bool) & ~fomc.cancelled.astype(bool)]
    fomc_year = regular.assign(year=pd.to_datetime(regular.release_date).dt.year).groupby('year').agg(
        regular_meetings=('meeting_label', 'nunique'), statements=('statement_url', 'count'),
        verified=('verification_status', lambda v: int((v == 'statement_page_date_matches_link').sum())),
        sep=('has_sep', 'sum'), press_conference=('has_press_conference', 'sum'))
    fomc_year.to_csv(out / 'fomc_calendar_check_by_year.csv')
    fomc_ok = bool(len(regular) and regular.verification_status.eq('statement_page_date_matches_link').all()
                   and regular.meeting_label.is_unique)
    emp = calendar[calendar.event_code.eq('M2')]
    expected_months = pd.period_range(w['employment_first_reference_month'], w['employment_last_reference_month'], freq='M').astype(str)
    present = set(emp.reference_period)
    emp_missing = sorted(set(expected_months) - present)
    published = emp[~emp.cancelled.astype(bool)]
    emp_ok = (not emp_missing) and published.verification_status.eq('verified_alfred_vintage').all()
    not_published = emp[emp.cancelled.astype(bool)].reference_period.tolist()

    # --- gate 5: 8-K parse and acceptance
    parsed = ev.parse_items(items, item_list)
    item_stats = dict(item_rows=len(parsed), parse_success_rate=pct(parsed.item_parse_ok.mean()),
                      filings=len(filings) and int(filings.accession.nunique()),
                      acceptance_coverage_mapped_filings=pct(filings.acceptance_present.mean()),
                      acceptance_coverage_all_item_rows=pct((items.secadate.notna() & items.secatime.notna()).mean()),
                      shifted_by_conservative_bound=int(filings.day0_shifted_by_conservative_bound.sum()),
                      bound_le_tau_share=pct(filings.bound_le_tau[filings.day0.notna()].mean()), build_audit=f_audit)
    yr = parsed.assign(year=parsed.fdate.dt.year).groupby('year').agg(rows=('accession', 'size'), parse_ok=('item_parse_ok', 'mean'),
                                                                       accession=('accession', 'nunique'))
    yr.to_csv(out / 'items8k_parse_by_year.csv')
    fixed = filings[filings.form.eq('8-K')].items_fixed.str.split(';').explode()
    fixed[fixed.ne('')].value_counts().rename('filings').to_csv(out / 'items8k_fixed_item_counts.csv')

    # --- section 11 checklist
    cols, rp_cov, sec_archive, ibes_years = archive_reuse_checks(ROOT / card['reuse']['event_diagnostics_run'])
    rp_cov.to_csv(out / 'reuse_ravenpack_field_coverage_by_year.csv', index=False)
    new_8k = set(filings.accession)
    overlap_new_in_archive = len(new_8k & sec_archive) / max(len(new_8k), 1)
    overlap_archive_in_new = len(new_8k & sec_archive) / max(len(sec_archive), 1)
    checklist = pd.DataFrame([
        ('event_master (RavenPack)', 'relevance, event_subtype (category), ravenpack_ess, ess_missing',
         all(c in cols for c in ('relevance', 'event_subtype', 'ravenpack_ess', 'ess_missing')),
         f'{rp_cov.y.min()}-{rp_cov.y.max()} ({len(rp_cov)} years)', 'reuse in Stage B for X',
         'Native story/entity/event-index rows; relevance/category kept only when unique within the native group; ESS missing kept as missing.'),
        ('event_master (SEC 8-K)', 'native_identity=accession, announcement_timestamp (acceptance)',
         'native_identity' in cols, f'archive 2015-2025 accessions={len(sec_archive)}', 'new extraction: wrdssec_all.items8k',
         f'Item numbers absent from archive. New mapped filings found in archive: {overlap_new_in_archive:.4f}; archive found in new: {overlap_archive_in_new:.4f}.'),
        ('event_master (I/B/E/S detail)', 'native_identity string of detu_epsus fields',
         True, f'{int(ibes_years.y.min())}-{int(ibes_years.y.max())}', 'new extraction: ibes.detu_epsus (EPS, fpi 6-9)',
         'Archive identity lacks report_curr, the only populated estimate currency field (curr is null); currency check impossible from archive.'),
        ('I/B/E/S actuals', 'ibes.actu_epsus', False, 'not in archive', 'new extraction', 'Archive has no actual EPS values or anntims of actuals.'),
        ('Compustat rdq', 'comp.fundq.rdq', False, 'not in archive', 'new extraction', 'Required for the rdq agreement gate.'),
        ('I/B/E/S guidance', 'ibes.det_guidance', False, 'not in archive', 'new extraction (audit)', 'C3 reliability audit.'),
        ('CIQ KeyDev guidance', 'event_subtype Corporate Guidance*', True, 'archive', 'not used for C3',
         'Archive CIQ mapping covers about 50 S&P firms per year (official CIQ link NULL boundaries); too narrow for C3.'),
        ('CRSP price/split factors', 'crsp.dsf_v2 dlyprc, dlycumfacpr, dlycumfacshr', False, 'not in archive (returns only)',
         'new in-memory read, not persisted', 'Price(day-5) and share-basis checks for SUE.'),
        ('data/news/features.numerical_surprise', 'function', True, 'n/a', 'reused unchanged', 'Used for every sue_eps.'),
        ('data/news/timestamps.MarketClock', 'function', True, 'n/a', 'reused unchanged', 'day0 / tau / execution.'),
        ('data/news/pit.sec_availability, next_open_after_day', 'function', True, 'n/a', 'reused unchanged',
         '8-K conservative bound; I/B/E/S activation-date availability.'),
        ('data/news/mapping.target_universe_links, map_aggregate_intervals', 'function', True, 'n/a', 'reused unchanged',
         'IBES ticker and SEC CIK historical interval links intersected with PIT S&P membership.'),
        ('event_return_panel', 'market/industry CAR, initial_reaction_z', True, '2010-2025', 'Stage B',
         'Market-adjusted only; Stage B adds market-model residual labels, original kept as sensitivity.'),
    ], columns=['item', 'fields', 'exists_in_existing_data', 'coverage', 'decision', 'reason'])
    checklist.to_csv(out / 'reuse_checklist.csv', index=False)

    gates = card['gates']
    results = {
        'G1_ibes_rdq_within_1_session': dict(value=pct(rdq_rate), threshold=gates['rdq_agreement_min'],
                                             passed=bool(rdq_rate >= gates['rdq_agreement_min']),
                                             denominator=int(comparable.sum()), status_counts=rdq_counts.to_dict()),
        'G2_anntims_reported': dict(passed=True, timing_counts=timing_total,
                                    anntims_known_share=pct(1 - timing_total.get('unknown', 0) / len(c1)),
                                    ibes_vs_8k_202_cross_check=cross_summary),
        'G3_sue_eps_computable': dict(value=pct(sue_rate_pit), value_without_tau_availability=pct(sue_rate_raw),
                                      threshold=gates['sue_coverage_min'], passed=bool(sue_rate_pit >= gates['sue_coverage_min']),
                                      denominator=len(sx), n_estimates=nest),
        'G4_macro_calendar': dict(fomc_regular_verified=fomc_ok, fomc_regular_meetings=int(len(regular)),
                                  fomc_unscheduled_or_notation=int((~fomc.scheduled.astype(bool)).sum()),
                                  fomc_cancelled=int(fomc.cancelled.astype(bool).sum()),
                                  employment_complete=bool(emp_ok), employment_missing_months=emp_missing,
                                  employment_not_published=not_published, employment_releases=int(len(published)),
                                  passed=bool(fomc_ok and emp_ok)),
        'G5_8k_reported': dict(passed=True, **item_stats),
        'G6_reuse_checklist': dict(passed=True, rows=len(checklist)),
        'C3_guidance': dict(included_in_v1=bool(c3_ok), **g_summary),
    }
    results['all_gates_passed'] = all(v.get('passed', True) for k, v in results.items() if k.startswith('G'))
    counts = dict(c1_events=len(c1), c1_audit=c1_audit, filings_mapped=len(filings),
                  corporate_events=len(master), corporate_by_kind=master.event_kind.value_counts().to_dict(),
                  corporate_by_split=master.sample_split.value_counts().to_dict(),
                  corporate_by_year=master.day0.dt.year.value_counts().sort_index().to_dict(),
                  earnings_with_c1=int(master.has_c1.sum()), earnings_202_only=int((master.has_202 & ~master.has_c1).sum()),
                  macro_rows=len(macro), macro_v1_included=macro.groupby('event_code').v1_included.sum().to_dict(),
                  macro_day0_not_release_date=macro[macro.v1_included & ~macro.day0_is_release_date][['event_code', 'release_date', 'day0']].astype(str).to_dict('records'),
                  members=int(members.permno.nunique()), ibes_tickers=len(tickers), sec_ciks=len(ciks),
                  estimate_rows=len(estimates), actual_rows=len(actuals), fundq_rows=len(fundq), item_rows=len(items),
                  guidance_rows=len(guidance), crsp_factor_rows=len(factors), seconds=round(time.monotonic() - t0, 1))
    return results, counts


def write_report(out, card, results, counts, integrity, git):
    g = results
    lines = [f"# News Impact v1.1 — 阶段 A 审计报告（{card['exp_id']}）", '',
             f"规格：`{card['spec']['path']}`（SHA-256 `{card['spec']['sha256'][:16]}…`）。Git commit `{git['commit'][:12]}`，工作区{'不干净（diff 已保存）' if git['dirty'] else '干净'}。",
             '本阶段只生成事件表与数据审计；未计算任何收益标签、特征面板、模型或组合。', '',
             '## 闸门结果', '', '| 闸门 | 结果 | 数值 | 阈值 |', '|---|---|---|---|',
             f"| G1 I/B/E/S anndats 与 Compustat rdq ±1 交易日一致 | {'通过' if g['G1_ibes_rdq_within_1_session']['passed'] else '未通过'} | {g['G1_ibes_rdq_within_1_session']['value']} | ≥ {g['G1_ibes_rdq_within_1_session']['threshold']} |",
             f"| G2 anntims 覆盖与 BMO/AMC 分布已报告 | 已报告 | 已知时间比例 {g['G2_anntims_reported']['anntims_known_share']} | — |",
             f"| G3 可计算且 τ 前可得的 sue_eps 比例 | {'通过' if g['G3_sue_eps_computable']['passed'] else '未通过'} | {g['G3_sue_eps_computable']['value']}（不考虑 τ 可得性：{g['G3_sue_eps_computable']['value_without_tau_availability']}） | ≥ {g['G3_sue_eps_computable']['threshold']} |",
             f"| G4 FOMC 例行会议逐条核实、就业报告完整 | {'通过' if g['G4_macro_calendar']['passed'] else '未通过'} | FOMC {g['G4_macro_calendar']['fomc_regular_meetings']} 次；就业报告 {g['G4_macro_calendar']['employment_releases']} 次 | 全部核实 |",
             f"| G5 8-K Item 解析与 acceptance 覆盖已报告 | 已报告 | 解析 {g['G5_8k_reported']['parse_success_rate']}；acceptance {g['G5_8k_reported']['acceptance_coverage_mapped_filings']} | — |",
             f"| G6 第 11 节复用清单 | 已核对 | {g['G6_reuse_checklist']['rows']} 项 | — |", '',
             f"**总体：{'全部闸门通过' if g['all_gates_passed'] else '存在未通过的闸门，按规格停止，不进入阶段 B'}。** 无论结果如何，阶段 A 结束后均停止，等待人工确认。", '',
             '## 计数', '', '```json', json.dumps(counts, ensure_ascii=False, indent=1, default=str), '```', '',
             '## 闸门明细', '', '```json', json.dumps(results, ensure_ascii=False, indent=1, default=str), '```', '',
             '## 口径与假设（运行前已写入实验卡）', '']
    lines += [f'- {a}' for a in card['assumptions']]
    lines += ['', '## 受保护文件', '',
              f"运行前后共核对 {integrity['files_checked']} 个文件的 SHA-256；{'全部未变' if integrity['unchanged'] else '存在变化：' + json.dumps(integrity)}。", '',
              '## 输出文件', '']
    lines += [f'- `{p.name}`' for p in sorted(out.iterdir()) if p.is_file()]
    (out / 'audit_report.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage', choices=['A', 'B', 'C', 'D'])
    parser.add_argument('--card')
    parser.add_argument('--build-macro-calendar', action='store_true')
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    if args.build_macro_calendar:
        build_macro_calendar()
        return
    if args.stage not in ('A', 'B', 'C', 'D') or not args.card:
        parser.error('Use --stage A, B, C or D with --card (Stage D requires a registered explicit approval).')
    card_path = ROOT / args.card
    card = yaml.safe_load(card_path.read_text())
    if gov.sha256_file(ROOT / card['spec']['path']) != card['spec']['sha256']:
        raise SystemExit('Spec file hash differs from the experiment card; register a new spec version first.')
    if args.stage == 'D':
        if card.get('stage') != 'D' or not card.get('approval'):
            raise SystemExit('Stage D card must carry an approval reference')
        if not [e for e in gov.read_registry(REGISTRY) if e.get('record_type') == 'approval' and e.get('exp_id') == card['exp_id']]:
            raise SystemExit('No registered approval for this Stage D card')
    if args.stage == 'A' and tuple(card['rules']['items_fixed']) != ev.ITEMS_FIXED:
        raise SystemExit('Card 8-K item list differs from the fixed list in method/news_impact_events.py.')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    out = ROOT / 'result/news_impact' / f"{card['exp_id']}_{stamp}"
    out.mkdir(parents=True, exist_ok=False)
    git = gov.git_state(ROOT)
    if git['dirty']:
        (out / 'git_dirty.diff').write_text(git['status'] + '\n' + git['diff'])
    before = gov.protected_hashes(ROOT)
    (out / 'protected_before.json').write_text(json.dumps(before, indent=1))
    entry = dict(exp_id=card['exp_id'], parent=card.get('parent'), timestamp=stamp, git_commit=git['commit'],
                 git_dirty=git['dirty'], config_sha256=gov.sha256_file(card_path), stage=args.stage, variants=[],
                 sample=card.get('sample'), trials_in_run=int(card.get('trials_in_run', 0)),
                 cumulative_trials=gov.cumulative_trials(REGISTRY) + int(card.get('trials_in_run', 0)),
                 results_seen_before_design=bool(card.get('results_seen_before_design', False)), output=str(out.relative_to(ROOT)))
    if args.stage == 'D':
        entry.update(portfolio_trials_in_run=int(card.get('portfolio_trials_in_run', 0)),
                     cumulative_portfolio_trials=gov.cumulative_portfolio_trials(REGISTRY) + int(card.get('portfolio_trials_in_run', 0)),
                     nature=card.get('nature'), approval=card.get('approval'))
    notes, status = {}, 'failed'
    results = counts = None
    try:
        if args.stage == 'A':
            results, counts = stage_a(card, out, notes)
        elif args.stage == 'B' and card.get('mode') == 'residual_recompute':
            from experiments.news_impact_stage_b import stage_b_recompute
            results, counts = stage_b_recompute(card, out, notes)
        elif args.stage == 'B':
            from experiments.news_impact_stage_b import stage_b
            results, counts = stage_b(card, out, notes)
        elif args.stage == 'D':
            from experiments.news_impact_stage_d import stage_d
            results, counts = stage_d(card, out, notes)
        else:
            from experiments.news_impact_stage_c import stage_c
            results, counts = stage_c(card, out, notes)
        status = 'completed'
    except KeyboardInterrupt:
        status = 'interrupted'
        raise
    except Exception:
        (out / 'error.txt').write_text(traceback.format_exc())
        raise
    finally:
        after = gov.protected_hashes(ROOT)
        integrity = gov.compare_hashes(before, after)
        (out / 'protected_after.json').write_text(json.dumps(after, indent=1))
        (out / 'protected_integrity.json').write_text(json.dumps(integrity, indent=1))
        if results is not None and args.stage == 'D':
            try:
                from experiments.news_impact_stage_d import write_report_d
                (out / 'run_notes.json').write_text(json.dumps(notes, indent=1, default=str, ensure_ascii=False))
                write_report_d(out, card, results, notes, integrity, git)
            except Exception:
                status = 'failed_reporting'
                (out / 'error.txt').write_text(traceback.format_exc())
        elif results is not None and args.stage == 'C':
            try:
                from experiments.news_impact_stage_c import write_report_c
                (out / 'run_notes.json').write_text(json.dumps(notes, indent=1, default=str, ensure_ascii=False))
                write_report_c(out, card, results, notes, integrity, git)
            except Exception:
                status = 'failed_reporting'
                (out / 'error.txt').write_text(traceback.format_exc())
        elif results is not None and args.stage == 'B':
            try:
                from experiments.news_impact_stage_b import write_report_b, write_report_b2
                (out / 'run_notes.json').write_text(json.dumps(notes, indent=1, default=str, ensure_ascii=False))
                (write_report_b2 if card.get('mode') == 'residual_recompute' else write_report_b)(out, card, results, notes, integrity, git)
            except Exception:
                status = 'failed_reporting'
                (out / 'error.txt').write_text(traceback.format_exc())
        elif results is not None:
            try:
                (out / 'gate_results.json').write_text(json.dumps(results, indent=1, default=str, ensure_ascii=False))
                (out / 'run_counts.json').write_text(json.dumps({**counts, **notes}, indent=1, default=str))
                write_report(out, card, results, {**counts, **notes}, integrity, git)
            except Exception:
                status = 'failed_reporting'
                (out / 'error.txt').write_text(traceback.format_exc())
        if args.stage == 'D':
            met = results.get('metrics') if results else None
            metrics = {} if met is None else dict(
                long_only_base_2020_2025={r.book: dict(cagr=r.cagr, sharpe=r.sharpe, max_drawdown=r.max_drawdown, status=r.status)
                                          for r in met[met.period.eq('2020_2025') & met.book.str.endswith('|long_only|base')].itertuples()},
                benchmarks={r.book: dict(cagr=r.cagr, sharpe=r.sharpe) for r in met[met.period.eq('2020_2025') & met.status.eq('benchmark')].itertuples()},
                book_status=notes.get('book_status'), model_reload_ok=notes.get('model_reload_ok'))
            decision = ('stage_D_stopped_' + str(notes.get('stopped')) if results and results.get('stopped') else
                        'stage_D_exploratory_descriptive_complete_no_change_to_V5_V6' if results else f'run_{status}')
        elif args.stage == 'C':
            obj = results['objective'] if results else None
            metrics = {} if obj is None else dict(
                primary_ic_h21={m: obj['promotion'][m]['primary_ic']['mean'] for m in obj['promotion']},
                criteria_1_to_4={m: obj['promotion'][m]['criteria'] for m in obj['promotion']},
                significant_bh=obj['primary_family_significant_bh'], significant_by=obj['primary_family_significant_by'],
                maturity_violations=notes.get('maturity_violations'))
            decision = ('stage_C_stopped_shuffle_validity_check' if obj and obj.get('validity_stop') else
                        ('stage_C_complete_criteria_1_4_met_' + '_'.join(obj['eligible_models'])) if obj and obj['eligible_models'] else
                        'stage_C_complete_criteria_not_met_stop' if obj else f'run_{status}')
            if obj and obj.get('spec_version') == 'v1.3':
                metrics['v6_commitment'] = obj['v6_commitment']
                metrics['c_r1_ic'] = {h: b['mean'] for h, b in obj['c_r1_pead_replication'].items()}
            if obj and obj.get('validity_stop'):
                metrics['shuffle_failed'] = obj['shuffle_failed']
        elif args.stage == 'B' and card.get('mode') == 'residual_recompute':
            metrics = {} if results is None else dict(
                stopped=results.get('stopped'), counts=counts, availability_violations=notes.get('availability_violations'),
                reproduction_all_ok=all(v['ok'] for v in notes.get('reproduction_check', {}).values()) if notes.get('reproduction_check') else None,
                invariant_all_ok=all(v['ok'] for v in notes.get('invariant_check', {}).values()) if notes.get('invariant_check') else None,
                copied_identical=notes.get('copied_identical'),
                rows_changed={k: v['rows_different'] for k, v in notes.get('changed_values', {}).items()})
            decision = ('stage_B2_stopped_' + ('reproduction' if notes.get('reproduction_check') and not notes.get('invariant_check') else 'invariant')
                        if results and results.get('stopped') else 'stage_B2_complete_stop_for_review' if results else f'run_{status}')
        elif args.stage == 'B':
            metrics = {} if results is None else dict(stopped=results.get('stopped'), counts=counts,
                                                       pre_b_audit=notes.get('pre_b_audit'),
                                                       availability_violations=notes.get('availability_violations'))
            decision = ('stage_B_stopped_pre_b_mapping_audit' if results and results.get('stopped') else
                        'stage_B_complete_stop_for_review' if results else f'run_{status}')
        else:
            metrics = {} if results is None else dict(
                rdq_agreement=results['G1_ibes_rdq_within_1_session']['value'], sue_coverage=results['G3_sue_eps_computable']['value'],
                corporate_events=counts['corporate_events'], macro_passed=results['G4_macro_calendar']['passed'])
            decision = ('stage_A_gates_passed_stop_for_review' if results and results['all_gates_passed'] else
                        'stage_A_gate_failed_stop' if results else f'run_{status}')
        gov.append_registry(REGISTRY, {**entry, 'status': status, 'metrics': metrics, 'decision': decision,
                                       'protected_unchanged': integrity['unchanged']})
    summary = (dict(output=str(out), stopped=results.get('stopped')) if args.stage in ('B', 'D') else
               dict(output=str(out), eligible=results['objective']['eligible_models']) if args.stage == 'C' else
               dict(output=str(out), all_gates_passed=results['all_gates_passed']))
    print(json.dumps(summary, indent=1, default=str))

if __name__ == '__main__':
    main()
