# News Impact v1.1 — 阶段 A 审计报告（NI-A-002）

规格：`research/NEWS_IMPACT_ML_SPEC.md`（SHA-256 `be554a95d20a6b9a…`）。Git commit `7b5d66aec69c`，工作区不干净（diff 已保存）。
本阶段只生成事件表与数据审计；未计算任何收益标签、特征面板、模型或组合。

## 闸门结果

| 闸门 | 结果 | 数值 | 阈值 |
|---|---|---|---|
| G1 I/B/E/S anndats 与 Compustat rdq ±1 交易日一致 | 通过 | 0.998129 | ≥ 0.9 |
| G2 anntims 覆盖与 BMO/AMC 分布已报告 | 已报告 | 已知时间比例 1.0 | — |
| G3 可计算且 τ 前可得的 sue_eps 比例 | 通过 | 0.983932（不考虑 τ 可得性：0.987236） | ≥ 0.7 |
| G4 FOMC 例行会议逐条核实、就业报告完整 | 通过 | FOMC 87 次；就业报告 131 次 | 全部核实 |
| G5 8-K Item 解析与 acceptance 覆盖已报告 | 已报告 | 解析 0.945676；acceptance 0.998497 | — |
| G6 第 11 节复用清单 | 已核对 | 13 项 | — |

**总体：全部闸门通过。** 无论结果如何，阶段 A 结束后均停止，等待人工确认。

## 计数

```json
{
 "c1_events": 22094,
 "c1_audit": {
  "raw_rows": 27899,
  "after_exact_duplicate_drop": 27899,
  "conflicting_duplicate_rows_excluded": 0,
  "mapping": {
   "successful_unique_mapping": 22094,
   "mapping_unresolved": 5805
  },
  "mapped_in_window": 22094
 },
 "filings_mapped": 75848,
 "corporate_events": 66061,
 "corporate_by_kind": {
  "8k_other": 42011,
  "earnings": 24050
 },
 "corporate_by_split": {
  "train_2016_2019": 25199,
  "oos_2022_2025_previously_observed": 21420,
  "oos_2020_2021": 12562,
  "warmup_2015": 6880
 },
 "corporate_by_year": {
  "2015": 6880,
  "2016": 6589,
  "2017": 6437,
  "2018": 6295,
  "2019": 5878,
  "2020": 6543,
  "2021": 6019,
  "2022": 5316,
  "2023": 5289,
  "2024": 5323,
  "2025": 5492
 },
 "earnings_with_c1": 22089,
 "earnings_202_only": 1961,
 "macro_rows": 228,
 "macro_v1_included": {
  "M1": 87,
  "M2": 131
 },
 "macro_day0_not_release_date": [
  {
   "event_code": "M2",
   "release_date": "2015-04-03",
   "day0": "2015-04-06"
  },
  {
   "event_code": "M2",
   "release_date": "2021-04-02",
   "day0": "2021-04-05"
  },
  {
   "event_code": "M2",
   "release_date": "2023-04-07",
   "day0": "2023-04-10"
  }
 ],
 "members": 756,
 "ibes_tickers": 730,
 "sec_ciks": 812,
 "estimate_rows": 2108018,
 "actual_rows": 27899,
 "fundq_rows": 30834,
 "item_rows": 218027,
 "guidance_rows": 76896,
 "crsp_factor_rows": 1808298,
 "seconds": 116.0,
 "link_diagnostics": [],
 "query_count": 50,
 "query_seconds": 65.3
}
```

## 闸门明细

```json
{
 "G1_ibes_rdq_within_1_session": {
  "value": 0.998129,
  "threshold": 0.9,
  "passed": true,
  "denominator": 21912,
  "status_counts": {
   "agree_within_1_session": 21871,
   "no_gvkey_link": 179,
   "disagree": 41,
   "rdq_missing": 3
  }
 },
 "G2_anntims_reported": {
  "passed": true,
  "timing_counts": {
   "BMO": 12989,
   "AMC": 8955,
   "intraday": 100,
   "non_trading_day": 50
  },
  "anntims_known_share": 1.0,
  "ibes_vs_8k_202_cross_check": {
   "pairs": 20380,
   "label_agree_share": 0.948086,
   "day0_agree_share": 0.987831,
   "median_minutes_sec_minus_ibes": 6.233333,
   "share_abs_minutes_le_60": 0.856526,
   "label_crosstab": {
    "AMC": {
     "AMC": 8062,
     "BMO": 226,
     "intraday": 8
    },
    "BMO": {
     "AMC": 11,
     "BMO": 11239,
     "intraday": 50
    },
    "intraday": {
     "AMC": 2,
     "BMO": 761,
     "intraday": 21
    }
   },
   "item202_minus_c1_day0_sessions_within_7_calendar_days": {
    "-5": 44,
    "-4": 18,
    "-3": 25,
    "-2": 17,
    "-1": 68,
    "0": 20901,
    "1": 502,
    "2": 68,
    "3": 61,
    "4": 36,
    "5": 15
   }
  }
 },
 "G3_sue_eps_computable": {
  "value": 0.983932,
  "value_without_tau_availability": 0.987236,
  "threshold": 0.7,
  "passed": true,
  "denominator": 22094,
  "n_estimates": {
   "count": 21822.0,
   "mean": 10.988360370268536,
   "std": 6.212979976142967,
   "min": 1.0,
   "25%": 6.0,
   "50%": 10.0,
   "75%": 15.0,
   "max": 40.0
  }
 },
 "G4_macro_calendar": {
  "fomc_regular_verified": true,
  "fomc_regular_meetings": 87,
  "fomc_unscheduled_or_notation": 8,
  "fomc_cancelled": 1,
  "employment_complete": true,
  "employment_missing_months": [],
  "employment_not_published": [
   "2025-10"
  ],
  "employment_releases": 131,
  "passed": true
 },
 "G5_8k_reported": {
  "passed": true,
  "item_rows": 218027,
  "parse_success_rate": 0.945676,
  "filings": 75848,
  "acceptance_coverage_mapped_filings": 0.998497,
  "acceptance_coverage_all_item_rows": 0.998509,
  "shifted_by_conservative_bound": 127,
  "bound_le_tau_share": 1.0,
  "build_audit": {
   "item_rows": 218027,
   "item_parse_ok_rows": 206183,
   "filings": 97495,
   "filings_by_form": {
    "8-K": 95428,
    "8-K/A": 2067
   },
   "mapping": {
    "successful_unique_mapping": 75849,
    "mapping_unresolved": 20059,
    "ambiguous_mapping": 1587
   },
   "mapped_filings_in_window_or_undated": 75848
  }
 },
 "G6_reuse_checklist": {
  "passed": true,
  "rows": 13
 },
 "C3_guidance": {
  "included_in_v1": false,
  "mapped_rows": 61634,
  "firms": 669,
  "anntims_null_share": 0.0,
  "anntims_modal_value": "16:05:00",
  "anntims_modal_share": 0.07813868968426518,
  "activation_lag_le1_share": 0.7263523379952623,
  "activation_lag_median_days": 0.0,
  "modified_after_activation_gt1d_share": 0.08563455235746503,
  "on_c1_announcement_day_share": 0.8258428789304605,
  "rows_by_year": {
   "2015": 6155,
   "2016": 5920,
   "2017": 5991,
   "2018": 5941,
   "2019": 5686,
   "2020": 4246,
   "2021": 5301,
   "2022": 5564,
   "2023": 5659,
   "2024": 5602,
   "2025": 5569
  },
  "measures": {
   "EPS": 17861,
   "SAL": 14484,
   "CPX": 9877,
   "GPS": 7551,
   "GRM": 3202,
   "EBT": 3108,
   "NET": 1986,
   "FFO": 1516,
   "DPS": 1465,
   "PRE": 369
  },
  "checks": {
   "time_informative": true,
   "prompt_activation": false,
   "no_later_modification": true
  }
 },
 "all_gates_passed": true
}
```

## 口径与假设（运行前已写入实验卡）

- C2 day0 uses the SEC acceptance clock, capped below by the existing conservative SEC bound so that bound <= tau (rule c2_day0).
- One corporate event per PERMNO and day0; non-2.02 items filed on an earnings day are attributes of the earnings event, not separate events.
- I/B/E/S anntims are treated as US/Eastern; the SEC Item 2.02 acceptance cross-check is reported as evidence.
- The I/B/E/S actual has no primary/diluted flag; it is assumed to follow the majority estimate basis.
- Non-comparable estimates are dropped from the consensus rather than voiding the event; an event with no comparable estimate is missing.
- sue_eps counts toward the gate only if the I/B/E/S actual is available by tau under the existing activation-date policy.
- Other major macro releases (CPI, GDP) are not in the v1 calendar; overlap flags cover only FOMC and Employment Situation.
- FOMC statement pages that print only "For immediate release" receive the spec default 14:00 ET, labeled in release_time_evidence.
- The BLS archive page refused automated HTTP requests (403); its links were transcribed with a web-reader tool and every date is verified against ALFRED vintages.
- Daily data cannot separate the FOMC statement from the press conference.

## 受保护文件

运行前后共核对 5419 个文件的 SHA-256；全部未变。

## 输出文件

- `c1_earnings_events.parquet`
- `c1_timing_distribution_by_year.csv`
- `c2_8k_filings.parquet`
- `consensus_row_filters.csv`
- `event_master_corporate.parquet`
- `event_master_macro.parquet`
- `fomc_calendar_check_by_year.csv`
- `gate_results.json`
- `git_dirty.diff`
- `ibes_rdq_agreement_by_year.csv`
- `ibes_rdq_distance_distribution.csv`
- `items8k_fixed_item_counts.csv`
- `items8k_parse_by_year.csv`
- `macro_calendar.csv`
- `protected_after.json`
- `protected_before.json`
- `protected_integrity.json`
- `query_timings.csv`
- `reuse_checklist.csv`
- `reuse_ravenpack_field_coverage_by_year.csv`
- `run_counts.json`
- `schema_audit.csv`
- `sue_coverage_by_year.csv`
- `sue_status_counts.csv`
