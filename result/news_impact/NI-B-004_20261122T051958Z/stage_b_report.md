# News Impact v1.3 — 阶段 B' 报告（NI-B-004）

规格 `research/NEWS_IMPACT_ML_SPEC.md` v1.3（SHA-256 `f8faf50061d57635…`）；Git commit `8bece2b8c51b`，工作区不干净（diff 已保存）。父运行 NI-B-001（`result/news_impact/NI-B-001_20261122T025023Z`），产出哈希与登记表一致。
本阶段只按 V1/V2 重算标签与残差类特征，其余列从父运行原样复制；未计算任何特征与标签之间的关联（R7），未训练模型，未构建组合。探索性运行，`results_seen_before_design=true`。

## 1. 复现检查（减 α，必须与 NI-B-001 一致）

| 列 | 有值行 | 缺失不一致 | 最大绝对差 | 通过 |
|---|---|---|---|---|
| mm_alpha | 174617 | 0 | 0.0 | 是 |
| beta | 174617 | 0 | 0.0 | 是 |
| sigma_idio | 174617 | 0 | 0.0 | 是 |
| ar01 | 174528 | 0 | 0.0 | 是 |
| sar01 | 174528 | 0 | 0.0 | 是 |
| runup | 174600 | 0 | 0.0 | 是 |
| agree_state |  | 0 |  | 是 |
| macro_resp | 109543 | 0 | 0.0 | 是 |
| macro_beta | 105820 | 0 | 0.0 | 是 |
| beta_policy | 41888 | 0 | 0.0 | 是 |
| beta_nfp | 63932 | 0 | 0.0 | 是 |
| macro_resp_surprise | 105473 | 0 | 0.0 | 是 |
| prof_abs_sar | 172407 | 0 | 0.0 | 是 |
| prof_cont21 | 172407 | 0 | 0.0 | 是 |
| prof_rev_freq | 172407 | 0 | 0.0 | 是 |
| prof_n | 175171 | 0 | 0.0 | 是 |
| prof_group_n | 175171 | 0 | 0.0 | 是 |
| prof_last_source_idx | 175171 | 0 | 0.0 | 是 |
| macro_beta_n | 109899 | 0 | 0.0 | 是 |
| macro_beta_group_n | 109899 | 0 | 0.0 | 是 |
| label:y5 | 174371 | 0 | 0.0 | 是 |
| label:cont5 | 174369 | 0 | 0.0 | 是 |
| label:y5_mkt_adj | 174371 | 0 | 0.0 | 是 |
| label:y5_industry | 147236 | 0 | 0.0 | 是 |
| label:y5_status |  | 0 |  | 是 |
| label:earnings_in_label_window_5 | 175171 | 0 | 0.0 | 是 |
| label:y21 | 172849 | 0 | 0.0 | 是 |
| label:cont21 | 172847 | 0 | 0.0 | 是 |
| label:y21_mkt_adj | 172849 | 0 | 0.0 | 是 |
| label:y21_industry | 145872 | 0 | 0.0 | 是 |
| label:y21_status |  | 0 |  | 是 |
| label:earnings_in_label_window_21 | 175171 | 0 | 0.0 | 是 |
| label:y63 | 170184 | 0 | 0.0 | 是 |
| label:cont63 | 170182 | 0 | 0.0 | 是 |
| label:y63_mkt_adj | 170184 | 0 | 0.0 | 是 |
| label:y63_industry | 143379 | 0 | 0.0 | 是 |
| label:y63_status |  | 0 |  | 是 |
| label:earnings_in_label_window_63 | 175171 | 0 | 0.0 | 是 |

复现检查：38 列全部通过（容差 1e-09）。

## 2. 不应改变的列（不减 α 重算后与父运行比较）

| 列 | 缺失不一致 | 最大绝对差 | 通过 |
|---|---|---|---|
| prof_n | 0 | 0.0 | 是 |
| prof_group_n | 0 | 0.0 | 是 |
| prof_last_source_idx | 0 | 0.0 | 是 |
| macro_beta_n | 0 | 0.0 | 是 |
| macro_beta_group_n | 0 | 0.0 | 是 |
| label:y5_mkt_adj | 0 | 0.0 | 是 |
| label:y21_mkt_adj | 0 | 0.0 | 是 |
| label:y63_mkt_adj | 0 | 0.0 | 是 |
| label:y5_industry | 0 | 0.0 | 是 |
| label:y21_industry | 0 | 0.0 | 是 |
| label:y63_industry | 0 | 0.0 | 是 |
| label:y5_status | 0 |  | 是 |
| label:y21_status | 0 |  | 是 |
| label:y63_status | 0 |  | 是 |
| label:earnings_in_label_window_5 | 0 | 0.0 | 是 |
| label:earnings_in_label_window_21 | 0 | 0.0 | 是 |
| label:earnings_in_label_window_63 | 0 | 0.0 | 是 |

## 3. 重算范围与变化行数

| 列 | 新值有值行 | 与父运行不同的行 |
|---|---|---|
| ar01 | 174528 | 174528 |
| sar01 | 174528 | 174528 |
| runup | 174600 | 174600 |
| agree_state | 20811 | 281 |
| macro_resp | 109543 | 109543 |
| macro_beta | 105897 | 105856 |
| beta_policy | 41888 | 41860 |
| beta_nfp | 64009 | 63996 |
| macro_resp_surprise | 105550 | 105539 |
| prof_abs_sar | 172407 | 172407 |
| prof_cont21 | 172407 | 172407 |
| prof_rev_freq | 172407 | 166078 |
| label:y5 | 174371 | 174371 |
| label:y21 | 172849 | 172849 |
| label:y63 | 170184 | 170184 |
| label:cont5 | 174369 | 174369 |
| label:cont21 | 172847 | 172847 |
| label:cont63 | 170182 | 170182 |

父面板未存储、因而不写出的列：ar_day0（`ar_day0` 只是宏观行 `macro_resp` 的来源，已通过 `macro_resp` 复现与重算）。

其余 124 个特征面板列与全部其他标签列逐值复制，核对一致。`macro_shocks.csv` 原样复制（SHA-256 相同）。

特征 available_at 审计违规行数：0（`feature_availability_audit.csv`）。

## 4. 新列的缺失率（全期均值，按类别）

| class | feature | mean_missing_rate_across_years |
|---|---|---|
| corporate | agree_state | 0.6785 |
| corporate | ar01 | 0.0042 |
| corporate | beta_nfp | 1.0000 |
| corporate | beta_policy | 1.0000 |
| corporate | macro_beta | 1.0000 |
| corporate | macro_resp | 1.0000 |
| corporate | macro_resp_surprise | 1.0000 |
| corporate | prof_abs_sar | 0.0161 |
| corporate | prof_cont21 | 0.0161 |
| corporate | prof_rev_freq | 0.0161 |
| corporate | runup | 0.0034 |
| corporate | sar01 | 0.0042 |
| macro | agree_state | 1.0000 |
| macro | ar01 | 0.0034 |
| macro | beta_nfp | 0.4174 |
| macro | beta_policy | 0.6188 |
| macro | macro_beta | 0.0362 |
| macro | macro_resp | 0.0032 |
| macro | macro_resp_surprise | 0.0394 |
| macro | prof_abs_sar | 0.0143 |
| macro | prof_cont21 | 0.0143 |
| macro | prof_rev_freq | 0.0143 |
| macro | runup | 0.0032 |
| macro | sar01 | 0.0034 |

## 5. 标签覆盖与无条件分布

| horizon | class | complete | entry_not_tradable | estimation_window_insufficient | return_interval_unobserved_or_unresolved | right_censored_beyond_crsp |
|---|---|---|---|---|---|---|
| 5 | corporate | 64890 | 72 | 208 | 52 | 50 |
| 5 | macro | 109481 | 35 | 345 | 38 | 0 |
| 21 | corporate | 64509 | 71 | 205 | 164 | 323 |
| 21 | macro | 108340 | 34 | 339 | 180 | 1006 |
| 63 | corporate | 63227 | 71 | 200 | 408 | 1366 |
| 63 | macro | 106957 | 34 | 335 | 561 | 2012 |

| label | count | mean | std | p1 | p5 | p50 | p95 | p99 |
|---|---|---|---|---|---|---|---|---|
| y5 | 174371 | -0.0140 | 1.1012 | -2.8704 | -1.6076 | -0.0113 | 1.5930 | 2.7886 |
| y5_industry | 147236 | -0.0019 | 1.0378 | -2.7475 | -1.4877 | -0.0041 | 1.5030 | 2.7489 |
| y5_mkt_adj | 174371 | -0.0319 | 1.1223 | -2.9663 | -1.6780 | -0.0272 | 1.6230 | 2.8521 |
| y5_v12_parent | 174371 | -0.0212 | 1.1076 | -2.8984 | -1.6242 | -0.0225 | 1.6001 | 2.8054 |
| y21 | 172849 | -0.0184 | 1.0494 | -2.7982 | -1.6550 | 0.0002 | 1.5798 | 2.5224 |
| y21_industry | 145872 | -0.0004 | 0.9877 | -2.6109 | -1.5328 | 0.0044 | 1.5089 | 2.5132 |
| y21_mkt_adj | 172849 | -0.0324 | 1.0754 | -2.8552 | -1.7102 | -0.0202 | 1.6217 | 2.6234 |
| y21_v12_parent | 172849 | -0.0335 | 1.0831 | -2.8565 | -1.7192 | -0.0196 | 1.6356 | 2.6020 |
| y63 | 170184 | -0.0439 | 1.0495 | -2.8551 | -1.7416 | -0.0046 | 1.5598 | 2.3527 |
| y63_industry | 143379 | -0.0025 | 1.0011 | -2.6339 | -1.6100 | 0.0123 | 1.5552 | 2.5011 |
| y63_mkt_adj | 170184 | -0.0669 | 1.0830 | -2.9363 | -1.8093 | -0.0312 | 1.5955 | 2.4749 |
| y63_v12_parent | 170184 | -0.0707 | 1.1464 | -3.0087 | -1.9342 | -0.0462 | 1.7228 | 2.5969 |

`y{h}_v12_parent` 为 NI-B-001 的减 α 标签，仅供对照分布；不作为任何分组依据。

## 6. 受保护文件

运行前后核对 5419 个文件；全部未变。

## 7. 输出文件

- `feature_availability_audit.csv`
- `feature_distribution.csv`
- `feature_missing_by_year.csv`
- `feature_panel.parquet`
- `git_dirty.diff`
- `label_coverage_summary.csv`
- `label_distribution_unconditional.csv`
- `label_panel.parquet`
- `macro_shocks.csv`
- `protected_after.json`
- `protected_before.json`
- `protected_integrity.json`
- `query_timings.csv`
- `recompute_audit.json`
- `run_notes.json`

---

## 8. 运行后人工复核补充（只读核对，未改变任何输出）

- `macro_beta` / `beta_nfp` 的“新值有值行”比复现表多 77 行，差别全部是 ±inf，不是有限值：两版有限值都是 105,820 行；NI-B-001 本身有 75 个 inf，新值有 77 个。涉及的 104 行全部是 2015-02-06 就业报告（预热期第二次 M2）：个股过去事件数为 1，按规则取组斜率；组内 13–14 行都来自 2015-01-09 同一次事件，冲击只有一个取值，斜率分母为 0，得到 ±inf 或 NaN（取决于分子是否为 0，分子随残差定义变化）。这是 NI-B-001 已有的退化情形，只在 2015 年预热期出现，不进入 2016 年起的训练窗口或 2020–2025 评估；`method/news_impact_models.py::prepare` 也会把非有限暴露设为缺失。未修改。
