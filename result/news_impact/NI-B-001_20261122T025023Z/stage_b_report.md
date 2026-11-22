# News Impact v1.2 — 阶段 B 报告（NI-B-001）

规格 `research/NEWS_IMPACT_ML_SPEC.md` v1.2（SHA-256 `d81f2e7bef9a8e73…`）；Git commit `aff4dc45e28a`，工作区不干净（diff 已保存）。
本阶段未计算任何特征与标签之间的关联（R7），未训练模型，未构建组合。

## 1. 运行前补充审计

### 1.1 映射未解析记录分解

**I/B/E/S 财报（季度实际值）**：成员事件 22129；成员但链接失败 35，占比 0.001582（停止阈值 0.02）；成员但多证券歧义 0，占比 0.0。

```json
{"mapped": 22094, "nonmember_at_event": 5770, "member_link_failed": 35}
```

**8-K 事件文件（固定 Item 列表）**：成员事件 69315；成员但链接失败 397，占比 0.005727（停止阈值 0.02）；成员但多证券歧义 1536，占比 0.02216（超过 2%，列为待决定事项）。

```json
{"mapped": 67382, "nonmember_at_event": 17790, "member_ambiguous_link": 1536, "member_link_failed": 397}
```

**结论**：两类来源均未超过 2% 阈值，继续执行阶段 B。

### 1.2 非财报 8-K 事件按年份 × Item

| year | 1.01 | 1.02 | 1.03 | 2.01 | 2.05 | 2.06 | 3.01 | 4.01 | 4.02 | 5.02 | 7.01 | 8.01 | events |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2015 | 830 | 101 | 0 | 109 | 38 | 21 | 14 | 1 | 0 | 1238 | 1296 | 1811 | 4566 |
| 2016 | 710 | 89 | 0 | 88 | 29 | 20 | 7 | 7 | 1 | 1214 | 1242 | 1623 | 4312 |
| 2017 | 695 | 67 | 2 | 86 | 22 | 15 | 12 | 6 | 1 | 1205 | 1266 | 1562 | 4190 |
| 2018 | 638 | 96 | 1 | 84 | 21 | 13 | 19 | 5 | 2 | 1276 | 1259 | 1400 | 4050 |
| 2019 | 642 | 77 | 1 | 71 | 19 | 13 | 16 | 2 | 0 | 1159 | 1073 | 1397 | 3735 |
| 2020 | 794 | 81 | 0 | 58 | 28 | 16 | 10 | 6 | 0 | 1179 | 1351 | 1689 | 4343 |
| 2021 | 751 | 96 | 0 | 73 | 14 | 11 | 9 | 1 | 1 | 1162 | 1122 | 1451 | 3885 |
| 2022 | 548 | 69 | 0 | 48 | 4 | 9 | 4 | 1 | 0 | 1095 | 980 | 1051 | 3191 |
| 2023 | 558 | 62 | 1 | 34 | 19 | 9 | 7 | 3 | 0 | 1042 | 966 | 1092 | 3167 |
| 2024 | 572 | 61 | 0 | 35 | 16 | 9 | 15 | 5 | 3 | 1051 | 966 | 1166 | 3199 |
| 2025 | 606 | 86 | 0 | 35 | 16 | 14 | 9 | 5 | 1 | 1170 | 1004 | 1186 | 3373 |

支持性证据（按年份）：

| year | member_permnos | mapped_firms_with_8k | mapped_8k_filings | filings_per_mapped_firm | nonearnings_events | nonearnings_events_per_mapped_firm | member_event_link_failure_share |
|---|---|---|---|---|---|---|---|
| 2015 | 531 | 519 | 7714 | 14.8632 | 4566 | 8.7977 | 0.0161 |
| 2016 | 543 | 525 | 7463 | 14.2152 | 4312 | 8.2133 | 0.0184 |
| 2017 | 534 | 522 | 7214 | 13.8199 | 4190 | 8.0268 | 0.0148 |
| 2018 | 533 | 517 | 7062 | 13.6596 | 4050 | 7.8337 | 0.0182 |
| 2019 | 529 | 510 | 6546 | 12.8353 | 3735 | 7.3235 | 0.0202 |
| 2020 | 523 | 510 | 7291 | 14.2961 | 4343 | 8.5157 | 0.0178 |
| 2021 | 524 | 507 | 6673 | 13.1617 | 3885 | 7.6627 | 0.0206 |
| 2022 | 522 | 505 | 6034 | 11.9485 | 3191 | 6.3188 | 0.0442 |
| 2023 | 521 | 507 | 6026 | 11.8856 | 3167 | 6.2465 | 0.0467 |
| 2024 | 520 | 508 | 5961 | 11.7343 | 3199 | 6.2972 | 0.0502 |
| 2025 | 523 | 510 | 6119 | 11.9980 | 3373 | 6.6137 | 0.0501 |

EDGAR 全部申报人（不限 S&P 500）的 8-K 文件数（按 Item，见 `audit_edgar_all_filers_8k_year_item.csv`）：

| year | 1.01 | 1.02 | 1.03 | 2.01 | 2.02 | 2.05 | 2.06 | 3.01 | 4.01 | 4.02 | 5.02 | 7.01 | 8.01 | all_8k_filings |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2015 | 11882 | 1115 | 100 | 1923 | 18622 | 309 | 119 | 888 | 1146 | 201 | 13886 | 14824 | 18041 | 74396 |
| 2016 | 11016 | 1085 | 166 | 1659 | 18016 | 286 | 97 | 1054 | 924 | 166 | 12810 | 14431 | 17270 | 70504 |
| 2017 | 11104 | 1058 | 113 | 1603 | 17562 | 240 | 97 | 937 | 896 | 133 | 12443 | 14359 | 17201 | 68784 |
| 2018 | 10391 | 1072 | 82 | 1533 | 17316 | 199 | 72 | 878 | 817 | 130 | 12195 | 14121 | 16423 | 66441 |
| 2019 | 9814 | 906 | 109 | 1388 | 16588 | 225 | 88 | 1078 | 688 | 94 | 11779 | 13654 | 15447 | 63603 |
| 2020 | 10904 | 951 | 169 | 1122 | 17172 | 267 | 82 | 952 | 573 | 93 | 11745 | 16151 | 19476 | 69665 |
| 2021 | 12456 | 1125 | 69 | 1617 | 18228 | 112 | 51 | 736 | 717 | 829 | 12065 | 16861 | 19435 | 72874 |
| 2022 | 9919 | 1032 | 40 | 1231 | 18695 | 258 | 48 | 1153 | 767 | 277 | 11590 | 16279 | 15502 | 68227 |
| 2023 | 10553 | 1006 | 156 | 1059 | 18170 | 441 | 70 | 2040 | 796 | 229 | 11170 | 16873 | 17417 | 70588 |
| 2024 | 10596 | 923 | 153 | 1031 | 17089 | 335 | 62 | 2168 | 970 | 228 | 10691 | 16085 | 16303 | 66473 |
| 2025 | 10762 | 983 | 87 | 1107 | 16824 | 256 | 66 | 1600 | 760 | 132 | 11052 | 16486 | 17127 | 66110 |

## 2. 修订执行情况

```json
{
 "r1_r2": {
  "clusters_in": 66061,
  "c1_events": 22089,
  "item202_only_in": 1961,
  "item202_only_absorbed": 789,
  "item202_only_kept": 1172,
  "other_8k": 42011,
  "absorbed_offsets": {
   "-5": 46,
   "-4": 16,
   "-3": 25,
   "-2": 17,
   "-1": 68,
   "1": 456,
   "2": 59,
   "3": 57,
   "4": 32,
   "5": 13
  },
  "c1_with_adjacent_202": 771,
  "c1_same_day_202": 20720,
  "day0_moved_earlier": 52,
  "ibes_earlier_by_1": 418,
  "day0_conflict": 50,
  "events_out": 65272
 },
 "r8": {
  "filings_with_acceptance": 75734,
  "accepted_at_or_after_close_on_session": 42304,
  "of_which_early_close_days": 69,
  "of_which_exactly_at_close": 2,
  "of_which_8k_events": 36291,
  "after_close_day0_is_next_session_share": 0.9993617624810892,
  "after_close_day0_later_by_conservative_bound": 27,
  "after_close_day0_earlier_than_next_session": 0,
  "accepted_on_non_session_days": 644
 }
}
```

## 3. 数据覆盖确认

```json
{
 "crsp_max_date": "2025-12-31",
 "panel": {
  "sessions": 3059,
  "permnos": 773,
  "first": "2013-11-01",
  "last": "2025-12-31",
  "observed_share": 0.840217,
  "context_audit_rows": 160
 },
 "ravenpack": {
  "archive_rows": 38249804,
  "archive_rows_relevance_ge90": 9603815,
  "archive_min": "2010-01-01 00:07:05.231000-05:00",
  "archive_max": "2025-12-31 18:49:32.422000-05:00",
  "x_records_after_filters": 5729700,
  "x_records_with_ess": 1903123,
  "coverage_end_utc": "2026-01-01T00:00:00Z",
  "coverage_end_session": "2025-12-31 00:00:00"
 },
 "yields": {
  "overlap_days": 2819,
  "wrds_last": "2025-02-11",
  "max_abs_diff_2y": 0.0,
  "max_abs_diff_10y": 0.0
 },
 "revenue_unit_check": {
  "matched": 21033,
  "median_ratio": 1.0,
  "share_within_5pct": 0.864404,
  "passed": true
 }
}
```

## 4. 产出与计数

```json
{
 "feature_rows": 175171,
 "by_class": {
  "macro": 109899,
  "corporate": 65272
 },
 "by_kind": {
  "M2": 66042,
  "M1": 43857,
  "8k_other": 42011,
  "earnings": 22089,
  "earnings_202_only": 1172
 },
 "model_eligible": 175121,
 "day0_conflict": 50,
 "sue_eps_pit_available": 21734,
 "c1_events": 22089,
 "sue_rev_available": 21635,
 "macro_exposure_stock_level_share": 0.844876,
 "macro_exposure_available_share": 0.963567,
 "seconds": 162.9
}
```

特征 available_at 审计违规行数：0（见 `feature_availability_audit.csv`）。

### 4.1 标签覆盖（全期，按状态）

| horizon | class | complete | entry_not_tradable | estimation_window_insufficient | return_interval_unobserved_or_unresolved | right_censored_beyond_crsp |
|---|---|---|---|---|---|---|
| 5 | corporate | 64890 | 72 | 208 | 52 | 50 |
| 5 | macro | 109481 | 35 | 345 | 38 | 0 |
| 21 | corporate | 64509 | 71 | 205 | 164 | 323 |
| 21 | macro | 108340 | 34 | 339 | 180 | 1006 |
| 63 | corporate | 63227 | 71 | 200 | 408 | 1366 |
| 63 | macro | 106957 | 34 | 335 | 561 | 2012 |

### 4.2 个股画像 prof_n 分布

| profile_group | 0 | 1 | 2-3 | 4-7 | 8-15 | 16-31 | 32+ |
|---|---|---|---|---|---|---|---|
| C1 | 783 | 708 | 1378 | 2604 | 4684 | 7571 | 4361 |
| macro | 2425 | 146 | 1964 | 2343 | 5585 | 10582 | 86854 |
| other | 1484 | 734 | 1394 | 2588 | 4880 | 8586 | 23517 |

### 4.3 宏观暴露可估计比例

| event_code | year | rows | stock_level_n_ge12 | exposure_available |
|---|---|---|---|---|
| M1 | 2015 | 4021 | 0.0000 | 0.6267 |
| M1 | 2016 | 4038 | 0.4559 | 0.9401 |
| M1 | 2017 | 4040 | 0.9079 | 0.9842 |
| M1 | 2018 | 4040 | 0.9262 | 0.9913 |
| M1 | 2019 | 4040 | 0.9337 | 0.9968 |
| M1 | 2020 | 3536 | 0.9327 | 0.9926 |
| M1 | 2021 | 4040 | 0.9349 | 0.9931 |
| M1 | 2022 | 4030 | 0.9484 | 0.9945 |
| M1 | 2023 | 4024 | 0.9583 | 0.9963 |
| M1 | 2024 | 4024 | 0.9555 | 0.9985 |
| M1 | 2025 | 4024 | 0.9491 | 0.9958 |
| M2 | 2015 | 6033 | 0.0000 | 0.7166 |
| M2 | 2016 | 6056 | 0.9353 | 0.9795 |
| M2 | 2017 | 6060 | 0.9416 | 0.9917 |
| M2 | 2018 | 6060 | 0.9545 | 0.9947 |
| M2 | 2019 | 6060 | 0.9523 | 0.9985 |
| M2 | 2020 | 6062 | 0.9535 | 0.9944 |
| M2 | 2021 | 6060 | 0.9622 | 0.9960 |
| M2 | 2022 | 6046 | 0.9658 | 0.9964 |
| M2 | 2023 | 6036 | 0.9728 | 0.9985 |
| M2 | 2024 | 6036 | 0.9665 | 0.9992 |
| M2 | 2025 | 5533 | 0.9633 | 0.9971 |

### 4.4 特征缺失率（全期，按类别）

| class | feature | mean_missing_rate_across_years |
|---|---|---|
| corporate | abn_turnover21 | 0.0032 |
| corporate | abn_vol01 | 0.0026 |
| corporate | agree_state | 0.6785 |
| corporate | amihud21 | 0.0011 |
| corporate | ar01 | 0.0042 |
| corporate | beta | 0.0032 |
| corporate | beta_nfp | 1.0000 |
| corporate | beta_policy | 1.0000 |
| corporate | days_since_last_same_group | 0.0203 |
| corporate | days_to_next_expected_earnings | 0.0089 |
| corporate | dollar_volume_median60 | 0.0016 |
| corporate | forecast_disp | 0.6721 |
| corporate | guide_rev | 1.0000 |
| corporate | has_recent_fomc | 0.0000 |
| corporate | has_recent_nfp | 0.0000 |
| corporate | log_size_lag | 0.0005 |
| corporate | macro_resp | 1.0000 |
| corporate | macro_resp_surprise | 1.0000 |
| corporate | mkt_day_ret | 0.0000 |
| corporate | mom_12_1 | 0.0054 |
| corporate | mom_1m | 0.0015 |
| corporate | mom_3m | 0.0023 |
| corporate | mom_6m | 0.0034 |
| corporate | n_analysts | 0.6646 |
| corporate | n_consec_beat | 0.6591 |
| corporate | nfp_shock_mkt | 1.0000 |
| corporate | nfp_surprise_data | 1.0000 |
| corporate | policy_shock_10y | 1.0000 |
| corporate | policy_shock_2y | 1.0000 |
| corporate | prof_abs_sar | 0.0161 |
| corporate | prof_cont21 | 0.0161 |
| corporate | prof_n | 0.0000 |
| corporate | prof_rev_freq | 0.0161 |
| corporate | recent_nfp_shock_mkt | 0.0000 |
| corporate | recent_policy_shock_2y | 0.0000 |
| corporate | runup | 0.0034 |
| corporate | sar01 | 0.0042 |
| corporate | sic2 | 0.0004 |
| corporate | sigma_idio | 0.0032 |
| corporate | sue_eps_pit | 0.6646 |
| corporate | sue_lag1 | 0.6744 |
| corporate | sue_rev | 0.6661 |
| corporate | surprise_agree | 0.6813 |
| corporate | x_cnt_abn_pre | 0.0421 |
| corporate | x_cnt_abn_rxn | 0.0421 |
| corporate | x_days_since | 0.1265 |
| corporate | x_ess_disp_pre | 0.1705 |
| corporate | x_ess_disp_rxn | 0.5163 |
| corporate | x_ess_frac_pre | 0.1303 |
| corporate | x_ess_frac_rxn | 0.2129 |
| corporate | x_ess_mean_pre | 0.1440 |
| corporate | x_ess_mean_rxn | 0.4101 |
| corporate | x_ess_missing_pre | 0.0421 |
| corporate | x_ess_missing_rxn | 0.0421 |
| corporate | x_macro_overlap | 0.0000 |
| corporate | x_overlap | 0.0421 |
| macro | abn_turnover21 | 0.0031 |
| macro | abn_vol01 | 0.0012 |
| macro | agree_state | 1.0000 |
| macro | amihud21 | 0.0003 |
| macro | ar01 | 0.0034 |
| macro | beta | 0.0031 |
| macro | beta_nfp | 0.4174 |
| macro | beta_policy | 0.6188 |
| macro | days_since_last_same_group | 0.0132 |
| macro | days_to_next_expected_earnings | 0.0178 |
| macro | dollar_volume_median60 | 0.0009 |
| macro | forecast_disp | 1.0000 |
| macro | guide_rev | 1.0000 |
| macro | has_recent_fomc | 1.0000 |
| macro | has_recent_nfp | 1.0000 |
| macro | log_size_lag | 0.0001 |
| macro | macro_resp | 0.0032 |
| macro | macro_resp_surprise | 0.0394 |
| macro | mkt_day_ret | 0.0000 |
| macro | mom_12_1 | 0.0061 |
| macro | mom_1m | 0.0006 |
| macro | mom_3m | 0.0017 |
| macro | mom_6m | 0.0032 |
| macro | n_analysts | 1.0000 |
| macro | n_consec_beat | 1.0000 |
| macro | nfp_shock_mkt | 0.3990 |
| macro | nfp_surprise_data | 1.0000 |
| macro | policy_shock_10y | 0.6010 |
| macro | policy_shock_2y | 0.6010 |
| macro | prof_abs_sar | 0.0143 |
| macro | prof_cont21 | 0.0143 |
| macro | prof_n | 0.0000 |
| macro | prof_rev_freq | 0.0143 |
| macro | recent_nfp_shock_mkt | 1.0000 |
| macro | recent_policy_shock_2y | 1.0000 |
| macro | runup | 0.0032 |
| macro | sar01 | 0.0034 |
| macro | sic2 | 0.0001 |
| macro | sigma_idio | 0.0031 |
| macro | sue_eps_pit | 1.0000 |
| macro | sue_lag1 | 1.0000 |
| macro | sue_rev | 1.0000 |
| macro | surprise_agree | 1.0000 |
| macro | x_cnt_abn_pre | 0.0444 |
| macro | x_cnt_abn_rxn | 0.0444 |
| macro | x_days_since | 0.1273 |
| macro | x_ess_disp_pre | 0.1742 |
| macro | x_ess_disp_rxn | 0.7365 |
| macro | x_ess_frac_pre | 0.1319 |
| macro | x_ess_frac_rxn | 0.4673 |
| macro | x_ess_mean_pre | 0.1474 |
| macro | x_ess_mean_rxn | 0.6329 |
| macro | x_ess_missing_pre | 0.0444 |
| macro | x_ess_missing_rxn | 0.0444 |
| macro | x_macro_overlap | 0.0000 |
| macro | x_overlap | 0.0444 |

逐年缺失率见 `feature_missing_by_year.csv`；分布见 `feature_distribution.csv`；无条件标签分布见 `label_distribution_unconditional.csv`。

## 5. 受保护文件

运行前后核对 5419 个文件；全部未变。

## 6. 输出文件

- `audit_edgar_all_filers_8k_year_item.csv`
- `audit_mapping_failures_8k.csv`
- `audit_mapping_failures_8k_by_year.csv`
- `audit_mapping_failures_ibes.csv`
- `audit_mapping_failures_ibes_by_year.csv`
- `audit_nonearnings_8k_evidence_by_year.csv`
- `audit_nonearnings_8k_year_item.csv`
- `feature_availability_audit.csv`
- `feature_distribution.csv`
- `feature_missing_by_year.csv`
- `feature_panel.parquet`
- `git_dirty.diff`
- `label_coverage_by_year.csv`
- `label_coverage_summary.csv`
- `label_distribution_unconditional.csv`
- `label_panel.parquet`
- `macro_exposure_estimable.csv`
- `macro_shocks.csv`
- `profile_prof_n_distribution.csv`
- `protected_after.json`
- `protected_before.json`
- `protected_integrity.json`
- `query_timings.csv`
- `run_notes.json`
- `schema_audit.csv`

---

## 7. 运行后人工复核补充（只读核对，未改变任何输出）

### 7.1 映射审计结论
- I/B/E/S：成员事件 22,129 个，真正的链接失败 35 个（0.16%），无多证券歧义。
- 8-K 事件文件：成员事件 69,315 个，真正的链接失败 397 个（0.57%），各年 0.31%–0.98%。均低于 2% 的停止阈值。
- 另有 1,536 个成员事件（2.22%）因同一 CIK 对应两个同为 S&P 500 成员的股票类别而歧义（News Corp、Alphabet、Fox、Discovery/Warner Bros. Discovery、Under Armour 等）。阶段 A 按“不任意选择第一条链接”的规则整体排除这些文件。该类在运行前已登记为单列报告、不计入停止规则（判定依据为在临时目录对 2023Q1 的代码冒烟检查：31/1,501 = 2.07%，0 个真正的链接失败）。2022 年起该比例从约 1.1% 升至约 4.5%，几乎全部来自 News Corp（每年 187–255 份 8-K）。

### 7.2 非财报 8-K 事件 2015 年后下降的解释
非财报 8-K 事件从 2015 年 4,566 个降到 2022–2024 年约 3,200 个（−30%）。数据显示：
1. 覆盖面不是原因：PIT 成员股约 520–543 只，有映射 8-K 的公司每年 505–525 家，基本不变。
2. 主要是每家公司提交的独立非财报 8-K 变少：每家映射公司的非财报事件从 8.8 个降到 6.2–6.6 个，每家公司 8-K 总数从 14.9 份降到约 11.9 份。下降集中在 Item 8.01（1,811→1,051，−42%）、1.01（830→548，−34%）和 7.01（1,296→980，−24%）；5.02 基本稳定。
3. 这一下降比全部 EDGAR 申报人更陡：全市场 8.01 同期约 −5%，1.01 约 −9%，7.01 反而上升约 11%，8-K 总数约 −11%。因此不是 EDGAR 整体口径变化。
4. 并入财报事件的非 2.02 Item 比例从 12.6% 升到 16–17%，但绝对数量稳定（每年约 700–800 个），不能解释下降。
5. 2022 年起 News Corp 歧义排除每年多出约 150–200 个成员事件，只解释下降的一小部分。真正的链接失败率各年稳定，不是原因。
6. 2020 年的回升与疫情期间 8.01/7.01 披露增加一致。
本数据无法验证 S&P 500 公司独立 8.01/1.01 文件减少的经济原因（例如改用新闻稿或并入其他文件披露），这里只报告数量事实。

### 7.3 按适用子集的缺失率（2016–2025，model_eligible）
`feature_missing_by_year.csv` 以全部行为分母，SUE 类在非财报事件上结构性缺失。按适用子集计算的缺失率见 `feature_missing_applicable_2016_2025.csv`：sue_eps_pit 1.6%、sue_rev 2.0%、surprise_agree 6.2%、sue_lag1 2.5%、forecast_disp 3.8%（需要 ≥2 位分析师）；反应与事前状态特征均 <1%；画像 0.1%；宏观冲击在对应事件上 0%，beta_policy 1.2%、beta_nfp 0.5%；X 计数类 4.4%（主要是事件前 273 个交易日内非全程成员），ESS 均值 pre 14.2% / rxn 54.6%，ESS 离散度 rxn 64.9%（窗口内少于 2 条带 ESS 的记录）。nfp_surprise_data 与 guide_rev 按规格全部缺失。
