# PX-S4：1995–2009（PX-001 v1.1 / PX-002 v1.0）

Git commit `5192e7fac4f9`，工作区不干净（diff 已保存）。第四步，一次性确认；按 PX-001 第 7/9 节与 PX-002 第 4 节判断（主判断路径）；严格路径照常报告；冻结基准规则为授权重跑，独立目录。

## 1. 运行状态（严格路径与主判断路径）

| 变体 | 路径 | 状态 | 最后估值日 | 用过 500–599 规则 | 原因 |
|---|---|---|---|---|---|
| T-121-0.5 | strict | strict_incomplete | 2007-01-31 |  | 2007-02-01 unresolved missing return: 10942 (NT) |
| T-121-0.5 | judgment | judgment_undecidable | 2007-01-31 |  | 2007-02-01 unresolved missing return: 10942 (NT) |
| T-121-1.0 | strict | strict_complete | 2009-12-31 |  |  |
| T-121-1.0 | judgment | judgment_complete | 2009-12-31 |  |  |
| T-127-0.5 | strict | strict_incomplete | 2003-03-18 |  | 2003-03-19 unresolved missing return: 10693 (NT) |
| T-127-0.5 | judgment | judgment_undecidable | 2003-03-18 |  | 2003-03-19 unresolved missing return: 10693 (NT) |
| T-127-1.0 | strict | strict_incomplete | 2003-03-18 |  | 2003-03-19 unresolved missing return: 10693 (NT) |
| T-127-1.0 | judgment | judgment_undecidable | 2003-03-18 |  | 2003-03-19 unresolved missing return: 10693 (NT) |
| R-A-0.5 | strict | strict_incomplete | 2002-08-08 |  | 2002-08-09 multi-period return without tracked stale position: 86976 (P2) |
| R-A-0.5 | judgment | judgment_undecidable | 2003-03-18 |  | 2003-03-19 unresolved missing return: 10693 (NT) |
| R-A-1.0 | strict | strict_complete | 2009-12-31 |  |  |
| R-A-1.0 | judgment | judgment_complete | 2009-12-31 |  |  |
| R-B-0.5 | strict | strict_incomplete | 2003-03-18 |  | 2003-03-19 unresolved missing return: 10693 (NT) |
| R-B-0.5 | judgment | judgment_undecidable | 2003-03-18 |  | 2003-03-19 unresolved missing return: 10693 (NT) |
| R-B-1.0 | strict | strict_incomplete | 2007-01-31 |  | 2007-02-01 unresolved missing return: 10942 (NT) |
| R-B-1.0 | judgment | judgment_undecidable | 2007-01-31 |  | 2007-02-01 unresolved missing return: 10942 (NT) |
| FROZEN-RULE | strict | strict_complete | 2009-12-31 |  |  |
| FROZEN-RULE | judgment | judgment_complete | 2009-12-31 |  |  |

## 2. 主表

| 组合 | 状态 | CAGR | Sharpe | 最大回撤 | Beta | 主动收益 | 跟踪误差 | IR [95%] | 跑赢年份 | 年换手 | 成本拖累 | 主动 1995_2002 | 主动 2003_2009 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| T-121-0.5|strict | partial_to_2007-01-31 | 12.04%* | 0.51 | -52.85% | 1.03 | 0.35% | 3.61% | 0.10 [-0.57, 0.81] | 6/12 | 0.98 | 0.10% | 0.61% | -0.17%（至 2007-01-31） |
| T-121-0.5|judgment | partial_to_2007-01-31 | 12.04%* | 0.51 | -52.85% | 1.03 | 0.35% | 3.61% | 0.10 [-0.57, 0.81] | 6/12 | 0.98 | 0.10% | 0.61% | -0.17%（至 2007-01-31） |
| T-121-1.0|strict | strict_complete | 8.26% | 0.32 | -57.44% | 0.98 | 0.31% | 5.98% | 0.05 [-0.56, 0.71] | 8/15 | 1.56 | 0.16% | 0.80% | -0.25% |
| T-121-1.0|judgment | judgment_complete | 8.26% | 0.32 | -57.44% | 0.98 | 0.31% | 5.98% | 0.05 [-0.56, 0.71] | 8/15 | 1.56 | 0.16% | 0.80% | -0.25% |
| T-127-0.5|strict | partial_to_2003-03-18 | 10.58%* | 0.38 | -53.60% | 1.03 | 0.82% | 3.63% | 0.23 [-0.69, 1.44] | 6/8 | 1.37 | 0.14% | 0.89% | -1.79%（至 2003-03-18） |
| T-127-0.5|judgment | partial_to_2003-03-18 | 10.58%* | 0.38 | -53.60% | 1.03 | 0.82% | 3.63% | 0.23 [-0.69, 1.44] | 6/8 | 1.37 | 0.14% | 0.89% | -1.79%（至 2003-03-18） |
| T-127-1.0|strict | partial_to_2003-03-18 | 10.84%* | 0.38 | -58.67% | 1.06 | 1.30% | 6.05% | 0.21 [-0.72, 1.47] | 6/8 | 2.19 | 0.22% | 1.39% | -2.36%（至 2003-03-18） |
| T-127-1.0|judgment | partial_to_2003-03-18 | 10.84%* | 0.38 | -58.67% | 1.06 | 1.30% | 6.05% | 0.21 [-0.72, 1.47] | 6/8 | 2.19 | 0.22% | 1.39% | -2.36%（至 2003-03-18） |
| R-A-0.5|strict | partial_to_2002-08-08 | 11.68%* | 0.43 | -50.04% | 1.02 | 0.60% | 3.82% | 0.16 [-0.65, 0.89] | 4/7 | 1.22 | 0.12% | 0.60%（至 2002-08-08） |  |
| R-A-0.5|judgment | partial_to_2003-03-18 | 10.30%* | 0.37 | -50.47% | 1.01 | 0.49% | 3.77% | 0.13 [-0.60, 0.82] | 5/8 | 1.22 | 0.12% | 0.43% | 2.54%（至 2003-03-18） |
| R-A-1.0|strict | strict_complete | 8.50% | 0.33 | -53.49% | 0.96 | 0.42% | 5.39% | 0.08 [-0.46, 0.62] | 10/15 | 1.97 | 0.20% | 0.40% | 0.44% |
| R-A-1.0|judgment | judgment_complete | 8.50% | 0.33 | -53.49% | 0.96 | 0.42% | 5.39% | 0.08 [-0.46, 0.62] | 10/15 | 1.97 | 0.20% | 0.40% | 0.44% |
| R-B-0.5|strict | partial_to_2003-03-18 | 10.21%* | 0.37 | -48.73% | 1.01 | 0.35% | 2.11% | 0.17 [-0.54, 0.87] | 4/8 | 1.31 | 0.13% | 0.27% | 3.46%（至 2003-03-18） |
| R-B-0.5|judgment | partial_to_2003-03-18 | 10.21%* | 0.37 | -48.73% | 1.01 | 0.35% | 2.11% | 0.17 [-0.54, 0.87] | 4/8 | 1.31 | 0.13% | 0.27% | 3.46%（至 2003-03-18） |
| R-B-1.0|strict | partial_to_2007-01-31 | 11.92%* | 0.51 | -49.81% | 1.01 | 0.17% | 2.95% | 0.06 [-0.48, 0.60] | 5/12 | 2.09 | 0.21% | 0.33% | -0.13%（至 2007-01-31） |
| R-B-1.0|judgment | partial_to_2007-01-31 | 11.92%* | 0.51 | -49.81% | 1.01 | 0.17% | 2.95% | 0.06 [-0.48, 0.60] | 5/12 | 2.09 | 0.21% | 0.33% | -0.13%（至 2007-01-31） |
| FROZEN-RULE|strict | strict_complete | 7.59% | 0.28 | -84.30% | 1.38 | 3.58% | 22.08% | 0.16 [-0.35, 0.62] | 8/15 | 1.85 | 0.19% | -2.59% | 10.63% |
| FROZEN-RULE|judgment | judgment_complete | 7.59% | 0.28 | -84.30% | 1.38 | 3.58% | 22.08% | 0.16 [-0.35, 0.62] | 8/15 | 1.85 | 0.19% | -2.59% | 10.63% |
| sp500_tr | reference | 8.04% | 0.31 | -55.25% | 1.00 |  |  | — | — |  |  |  |  |

\* 部分路径，只计到最后估值日，不与完整期间比较。

## 3. 严格路径与主判断路径对照（全期）

| 变体 | 严格：状态 / CAGR / IR | 主判断：状态 / CAGR / IR | 主判断 −100% 敏感性：状态 / CAGR / IR |
|---|---|---|---|
| T-121-0.5 | partial_to_2007-01-31 / 12.04% / 0.10 | partial_to_2007-01-31 / 12.04% / 0.10 | — |
| T-121-1.0 | strict_complete / 8.26% / 0.05 | judgment_complete / 8.26% / 0.05 | — |
| T-127-0.5 | partial_to_2003-03-18 / 10.58% / 0.23 | partial_to_2003-03-18 / 10.58% / 0.23 | — |
| T-127-1.0 | partial_to_2003-03-18 / 10.84% / 0.21 | partial_to_2003-03-18 / 10.84% / 0.21 | — |
| R-A-0.5 | partial_to_2002-08-08 / 11.68% / 0.16 | partial_to_2003-03-18 / 10.30% / 0.13 | — |
| R-A-1.0 | strict_complete / 8.50% / 0.08 | judgment_complete / 8.50% / 0.08 | — |
| R-B-0.5 | partial_to_2003-03-18 / 10.21% / 0.17 | partial_to_2003-03-18 / 10.21% / 0.17 | — |
| R-B-1.0 | partial_to_2007-01-31 / 11.92% / 0.06 | partial_to_2007-01-31 / 11.92% / 0.06 | — |
| FROZEN-RULE | strict_complete / 7.59% / 0.16 | judgment_complete / 7.59% / 0.16 | — |

## 4. 主判断路径的退市与缺失收益处理清单（汇总）

| 类型 | 规则 | 事件数 | 股票数 |
|---|---|---|---|
| judgment_spread_multiperiod | 4.0 | 1 | 1 |

逐条（每只股票每条路径一行，取第一个变体出现的记录）：

| PERMNO | 日期 | 规则 | 代码 | 交易所 | dlret | 采用的值 | 持仓权重 | 首个出现的路径 |
|---|---|---|---|---|---|---|---|---|
| 86976 | 2002-08-09 | judgment_spread_multiperiod / 4 |  |  |  | -79.71% | 0.00% | R-A-0.5|judgment |

## 5. 按预先登记规则的判断（主判断路径）

**PX-001**（T-121-0.5 or T-121-1.0: IR > 0 and active return same sign in both subperiods (judgment path)）：总体 **不可判定**

- T-121-0.5：不可判定（judgment path judgment_undecidable）
- T-121-1.0：未通过；IR 0.05，两段主动收益 0.80% / -0.25%

**PX-002**（IR(PX-002) - IR(same-k T-121) > 0 and same sign in both subperiods (judgment path)）：

- R-A-0.5：不可判定（R-A-0.5: judgment_undecidable; T-121-0.5: judgment_undecidable）
- R-B-0.5：不可判定（R-B-0.5: judgment_undecidable; T-121-0.5: judgment_undecidable）
- R-A-1.0：未通过；IR 差 0.02，两段 -0.05 / 0.16（对 T-121-1.0）
- R-B-1.0：不可判定（R-B-1.0: judgment_undecidable; T-121-1.0: judgment_complete）

## 6. 数据覆盖

```json
{
 "window": [
  "1993-01-01",
  "2009-12-31"
 ],
 "sessions": 4283,
 "gaps": [],
 "sp500_tr": {
  "first": "1991-06-03",
  "missing_sessions": 0
 },
 "membership": {
  "rows": 992,
  "first_start": "1925-12-31",
  "members_on_window_start": 500
 },
 "crsp_daily": {
  "rows": 3103170,
  "permnos": 979,
  "first": "1991-06-03",
  "last": "2009-12-31",
  "missing_dlyret_share": 0.0019225501664427022,
  "p_duration_rows": 38,
  "mp_rows": 49
 },
 "ciz_delistings": {
  "rows": 385,
  "with_delret": 384
 },
 "legacy_dsedelist": {
  "rows": 986,
  "with_code": 986,
  "with_dlret": 581
 },
 "ff_factors_daily": {
  "first": "1991-06-03",
  "missing_sessions": {
   "mktrf": 0,
   "smb": 0,
   "hml": 0,
   "umd": 0,
   "rf": 0
  }
 },
 "siccd": {
  "rows": 8861,
  "with_sic": 8861
 },
 "gics": {
  "rows": 1457,
  "first_indfrom": "1999-06-30"
 }
}
```

## 7. 运行审计

受保护文件：核对 5419 个，全部未变。用时 2269.9 秒。

明细：`metrics.csv`、`annual_active.csv`、`daily_nav.csv`、`book_daily.csv`、`holdings_daily.csv`、`formation_diagnostics.csv`、`industry_scheme_by_formation.csv`、`missing_events.csv`、`judgment_events.csv`、`run_status.csv`、`coverage.json`、`decisions.json`。
