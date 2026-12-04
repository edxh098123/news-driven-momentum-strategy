# PX-S2V11：2010–2025（PX-001 v1.1 / PX-002 v1.0）

Git commit `5192e7fac4f9`，工作区不干净（diff 已保存）。只作描述，不作判断依据；每个变体只运行一次；严格路径与主判断路径（PX-001 第 9 节）。

## 1. 运行状态（严格路径与主判断路径）

| 变体 | 路径 | 状态 | 最后估值日 | 用过 500–599 规则 | 原因 |
|---|---|---|---|---|---|
| T-121-0.5 | strict | strict_incomplete | 2023-03-10 |  | 2023-03-13 missing delisting return: 90090 (DG) |
| T-121-0.5 | judgment | judgment_complete | 2025-12-31 | 是 |  |
| T-121-0.5 | judgment_m100 | judgment_m100_complete | 2025-12-31 | 是 |  |
| T-121-1.0 | strict | strict_complete | 2025-12-31 |  |  |
| T-121-1.0 | judgment | judgment_complete | 2025-12-31 |  |  |
| T-127-0.5 | strict | strict_incomplete | 2023-03-10 |  | 2023-03-13 missing delisting return: 11786 (DG) |
| T-127-0.5 | judgment | judgment_complete | 2025-12-31 | 是 |  |
| T-127-0.5 | judgment_m100 | judgment_m100_complete | 2025-12-31 | 是 |  |
| T-127-1.0 | strict | strict_incomplete | 2023-04-28 |  | 2023-05-01 multi-period return without tracked stale position: 12448 (P2) |
| T-127-1.0 | judgment | judgment_complete | 2025-12-31 |  |  |
| R-A-0.5 | strict | strict_incomplete | 2023-03-10 |  | 2023-03-13 missing delisting return: 90090 (DG) |
| R-A-0.5 | judgment | judgment_complete | 2025-12-31 | 是 |  |
| R-A-0.5 | judgment_m100 | judgment_m100_complete | 2025-12-31 | 是 |  |
| R-A-1.0 | strict | strict_incomplete | 2023-04-28 |  | 2023-05-01 multi-period return without tracked stale position: 12448 (P2) |
| R-A-1.0 | judgment | judgment_complete | 2025-12-31 |  |  |
| R-B-0.5 | strict | strict_incomplete | 2023-03-10 |  | 2023-03-13 missing delisting return: 90090 (DG) |
| R-B-0.5 | judgment | judgment_complete | 2025-12-31 | 是 |  |
| R-B-0.5 | judgment_m100 | judgment_m100_complete | 2025-12-31 | 是 |  |
| R-B-1.0 | strict | strict_complete | 2025-12-31 |  |  |
| R-B-1.0 | judgment | judgment_complete | 2025-12-31 |  |  |

## 2. 主表

| 组合 | 状态 | CAGR | Sharpe | 最大回撤 | Beta | 主动收益 | 跟踪误差 | IR [95%] | 跑赢年份 | 年换手 | 成本拖累 | 主动 2010_2020 | 主动 2021_2025 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| T-121-0.5|strict | partial_to_2023-03-10 | 11.61%* | 0.66 | -33.08% | 1.01 | -0.35% | 2.50% | -0.14 [-0.44, 0.45] | 5/13 | 1.00 | 0.10% | 0.02% | -2.18%（至 2023-03-10） |
| T-121-0.5|judgment | judgment_complete | 14.09% | 0.75 | -33.08% | 1.02 | 0.06% | 2.71% | 0.02 [-0.41, 0.58] | 7/16 | 0.99 | 0.10% | 0.02% | 0.17% |
| T-121-1.0|strict | strict_complete | 14.00% | 0.73 | -33.09% | 1.04 | 0.11% | 4.32% | 0.03 [-0.39, 0.55] | 8/16 | 1.62 | 0.16% | 0.01% | 0.33% |
| T-121-1.0|judgment | judgment_complete | 14.00% | 0.73 | -33.09% | 1.04 | 0.11% | 4.32% | 0.03 [-0.39, 0.55] | 8/16 | 1.62 | 0.16% | 0.01% | 0.33% |
| T-127-0.5|strict | partial_to_2023-03-10 | 11.20%* | 0.64 | -33.48% | 1.02 | -0.68% | 2.16% | -0.32 [-0.61, 0.32] | 5/13 | 1.39 | 0.14% | -0.18% | -3.24%（至 2023-03-10） |
| T-127-0.5|judgment | judgment_complete | 13.67% | 0.73 | -33.48% | 1.02 | -0.30% | 2.38% | -0.12 [-0.58, 0.45] | 7/16 | 1.38 | 0.14% | -0.18% | -0.56% |
| T-127-1.0|strict | partial_to_2023-04-28 | 11.13%* | 0.62 | -33.50% | 1.04 | -1.11% | 3.66% | -0.30 [-0.64, 0.28] | 5/13 | 2.36 | 0.24% | -0.20% | -5.43%（至 2023-04-28） |
| T-127-1.0|judgment | judgment_complete | 13.42% | 0.70 | -33.50% | 1.05 | -0.39% | 3.89% | -0.10 [-0.57, 0.45] | 7/16 | 2.31 | 0.23% | -0.20% | -0.83% |
| R-A-0.5|strict | partial_to_2023-03-10 | 11.77%* | 0.68 | -33.14% | 0.99 | -0.26% | 2.58% | -0.10 [-0.39, 0.40] | 7/13 | 1.21 | 0.12% | -0.01% | -1.49%（至 2023-03-10） |
| R-A-0.5|judgment | judgment_complete | 14.13% | 0.76 | -33.14% | 1.00 | 0.04% | 2.68% | 0.02 [-0.35, 0.50] | 8/16 | 1.19 | 0.12% | -0.01% | 0.16% |
| R-A-1.0|strict | partial_to_2023-04-28 | 11.90%* | 0.68 | -33.25% | 0.99 | -0.58% | 4.04% | -0.14 [-0.44, 0.37] | 7/13 | 1.93 | 0.19% | -0.12% | -2.78%（至 2023-04-28） |
| R-A-1.0|judgment | judgment_complete | 14.05% | 0.75 | -33.25% | 1.00 | 0.02% | 4.12% | 0.00 [-0.36, 0.47] | 9/16 | 1.87 | 0.19% | -0.12% | 0.32% |
| R-B-0.5|strict | partial_to_2023-03-10 | 11.57%* | 0.67 | -33.47% | 1.00 | -0.44% | 1.71% | -0.26 [-0.63, 0.36] | 6/13 | 1.23 | 0.12% | -0.15% | -1.86%（至 2023-03-10） |
| R-B-0.5|judgment | judgment_complete | 14.01% | 0.76 | -33.47% | 1.01 | -0.07% | 1.92% | -0.03 [-0.46, 0.52] | 8/16 | 1.21 | 0.12% | -0.15% | 0.13% |
| R-B-1.0|strict | strict_complete | 13.99% | 0.75 | -33.61% | 1.01 | -0.04% | 2.94% | -0.01 [-0.44, 0.52] | 8/16 | 1.89 | 0.19% | -0.24% | 0.41% |
| R-B-1.0|judgment | judgment_complete | 13.99% | 0.75 | -33.61% | 1.01 | -0.04% | 2.94% | -0.01 [-0.44, 0.52] | 8/16 | 1.89 | 0.19% | -0.24% | 0.41% |
| frozen_benchmark | reference | 16.65% | 0.66 | -43.16% | 1.21 | 4.26% | 16.86% | 0.25 [-0.22, 0.63] | 10/16 | 1.82 | 0.18% | -0.83% | 15.48% |
| sp500_tr | reference | 14.13% | 0.77 | -33.79% | 1.00 |  |  | — | — |  |  |  |  |

\* 部分路径，只计到最后估值日，不与完整期间比较。

## 3. 严格路径与主判断路径对照（全期）

| 变体 | 严格：状态 / CAGR / IR | 主判断：状态 / CAGR / IR | 主判断 −100% 敏感性：状态 / CAGR / IR |
|---|---|---|---|
| T-121-0.5 | partial_to_2023-03-10 / 11.61% / -0.14 | judgment_complete / 14.09% / 0.02 | judgment_m100_complete / 14.09% / 0.02 |
| T-121-1.0 | strict_complete / 14.00% / 0.03 | judgment_complete / 14.00% / 0.03 | — |
| T-127-0.5 | partial_to_2023-03-10 / 11.20% / -0.32 | judgment_complete / 13.67% / -0.12 | judgment_m100_complete / 13.67% / -0.12 |
| T-127-1.0 | partial_to_2023-04-28 / 11.13% / -0.30 | judgment_complete / 13.42% / -0.10 | — |
| R-A-0.5 | partial_to_2023-03-10 / 11.77% / -0.10 | judgment_complete / 14.13% / 0.02 | judgment_m100_complete / 14.13% / 0.02 |
| R-A-1.0 | partial_to_2023-04-28 / 11.90% / -0.14 | judgment_complete / 14.05% / 0.00 | — |
| R-B-0.5 | partial_to_2023-03-10 / 11.57% / -0.26 | judgment_complete / 14.01% / -0.03 | judgment_m100_complete / 14.01% / -0.03 |
| R-B-1.0 | strict_complete / 13.99% / -0.01 | judgment_complete / 13.99% / -0.01 | — |

## 4. 主判断路径的退市与缺失收益处理清单（汇总）

| 类型 | 规则 | 事件数 | 股票数 |
|---|---|---|---|
| judgment_delisting | 2.0 | 10 | 2 |
| judgment_spread_multiperiod | 4.0 | 10 | 1 |

逐条（每只股票每条路径一行，取第一个变体出现的记录）：

| PERMNO | 日期 | 规则 | 代码 | 交易所 | dlret | 采用的值 | 持仓权重 | 首个出现的路径 |
|---|---|---|---|---|---|---|---|---|
| 90090 | 2023-03-13 | judgment_delisting / 2 | 584.0 | Q |  | -55.00% | 0.00% | T-121-0.5|judgment |
| 90090 | 2023-03-13 | judgment_delisting / 2 | 584.0 | Q |  | -100.00% | 0.00% | T-121-0.5|judgment_m100 |
| 11786 | 2023-03-13 | judgment_delisting / 2 | 584.0 | Q |  | -55.00% | 0.00% | T-127-0.5|judgment |
| 11786 | 2023-03-13 | judgment_delisting / 2 | 584.0 | Q |  | -100.00% | 0.00% | T-127-0.5|judgment_m100 |
| 12448 | 2023-05-01 | judgment_spread_multiperiod / 4 | nan | nan |  | -90.48% | 0.00% | R-B-0.5|judgment |
| 12448 | 2023-05-01 | judgment_spread_multiperiod / 4 | nan | nan |  | -90.48% | 0.00% | R-A-0.5|judgment_m100 |

## 6. 数据覆盖

```json
{
 "window": [
  "2010-01-01",
  "2025-12-31"
 ],
 "sessions": 4024,
 "gaps": [],
 "sp500_tr": {
  "first": "2006-06-01",
  "missing_sessions": 0
 },
 "membership": {
  "rows": 968,
  "first_start": "1925-12-31",
  "members_on_window_start": 500
 },
 "crsp_daily": {
  "rows": 2796103,
  "permnos": 874,
  "first": "2006-06-01",
  "last": "2025-12-31",
  "missing_dlyret_share": 0.0016648170686129945,
  "p_duration_rows": 16,
  "mp_rows": 8
 },
 "ciz_delistings": {
  "rows": 309,
  "with_delret": 307
 },
 "legacy_dsedelist": {
  "rows": 942,
  "with_code": 942,
  "with_dlret": 288
 },
 "ff_factors_daily": {
  "first": "2006-06-01",
  "missing_sessions": {
   "mktrf": 0,
   "smb": 0,
   "hml": 0,
   "umd": 0,
   "rf": 0
  }
 },
 "siccd": {
  "rows": 9111,
  "with_sic": 9111
 },
 "gics": {
  "rows": 1648,
  "first_indfrom": "1999-06-30"
 }
}
```

## 7. 运行审计

受保护文件：核对 5419 个，全部未变。用时 3480.0 秒。

明细：`metrics.csv`、`annual_active.csv`、`daily_nav.csv`、`book_daily.csv`、`holdings_daily.csv`、`formation_diagnostics.csv`、`industry_scheme_by_formation.csv`、`missing_events.csv`、`judgment_events.csv`、`run_status.csv`、`coverage.json`、`decisions.json`。
