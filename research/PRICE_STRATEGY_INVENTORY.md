# Price 策略清单与冻结基准审计（只读）

> 审计日期 2026-12-02，审计时 HEAD 为 `0df3c22`。只读检查仓库：未重跑回测，未访问 WRDS，未修改已有文件。文中数值全部取自已保存的输出；“未找到”表示仓库内没有对应证据。行号对应审计时的文件版本。
>
> **证据边界**：Git 历史只有 3 个提交早于 News 项目，分别是 `a9e97bc` 和 `2f284d4`（2026-11-12）以及 `74ce896`（2026-11-21）。Price 实验大多运行于 2026-11-11 至 11-12，没有逐次运行的提交记录。下文的运行时间来自 `logs/` 中的日志文件名与日志内容。

## 1. 定位结果

### 1.1 受保护清单中与 Price 相关的文件

来源：`method/news_impact_governance.py:8-13`。

| 文件 | 角色 |
|---|---|
| `method/engine.py` | 回测引擎：次日收盘执行、仓位漂移、按实际成交计费 |
| `method/missing_returns.py` | `MissingReturnHandler`，处理缺失收益与退市 |
| `method/delisting_accounting.py` | Method A 退市账务（News 项目使用，冻结基准不使用） |
| `experiments/intermediate_beta_neutral.py` | **冻结基准的执行脚本** |
| `experiments/intermediate_long_history.py` | 提供 `StrictObserved`，同时是 2010–2020 实验脚本 |
| `experiments/merge_beta_budget.py` | 会改写冻结目录中的表格（AGENTS.md:70 禁止对冻结目录运行） |
| `method/price_variants.py` | `intermediate_signal` 等信号 |
| `method/monthly_long_only.py` | `long_weights`（Top 10 等权） |
| `method/signals.py` | `formation_dates`、`price_signal`（12–2） |
| `method/report.py` | `metrics` |
| `data/collect.py` | `DataAccess` 与 `build_crsp_flags` |
| `config/settings.json` | 缺失收益参数 |
| `result/experiments/intermediate_beta_neutral/**/*` | 冻结结果目录 |

`scripts/run_news_only_backtest.py:12-16` 另有一份冻结哈希清单，与上表大体重合。

**不在受保护清单中、但被冻结脚本导入的模块**：`method/short_diagnostics.py`（只用到常量 `INDEX=-999999`，见第 5 行）和 `method/beta_neutral.py`（只在对冲分支中使用）。见 `experiments/intermediate_beta_neutral.py:15-16`。

### 1.2 `frozen_price_reference.csv`

- 唯一位置：`result/news_only/run_1794547316521639000/frozen_price_reference.csv`，只有 1 行。
- 内容与 `result/experiments/intermediate_beta_neutral/portfolio_metrics.csv` 中冻结行（`annual_long / carry 0 / strict / 2010_2025`）的 51 列逐值一致。
- 在 `research/news_only_directional_results.md:32` 被引用为“冻结 Price-Only 16.66% CAGR”。
- **生成代码未找到**：当前 `method/`、`scripts/`、`experiments/`、`data/` 中都没有引用这个文件名的代码。

### 1.3 Price 相关的实现、配置、结果与文档

| 类别 | 路径 |
|---|---|
| 方法 | `method/engine.py`、`signals.py`、`price_variants.py`、`monthly_long_only.py`、`kalman_momentum.py`、`frequency_experiment.py`、`volatility_target.py`、`beta_neutral.py`、`short_diagnostics.py`、`asymmetric_short.py`、`report.py`、`missing_returns.py` |
| 实验脚本 | `experiments/local_runner.py`、`period_2015_2016.py`、`period_2021_2025.py`、`period_2023_2024.py`、`price_signal_comparison.py`、`kalman_price_momentum.py`、`monthly_long_only_comparison.py`、`rebalance_frequency_comparison.py`、`intermediate_long_history.py`、`intermediate_beta_neutral.py`、`merge_beta_budget.py`、`beta_neutral_audit.py`、`short_side_diagnostics.py`、`short_side_postprocess.py`、`merge_short_vol_rerun.py`、`asymmetric_short_forecasting.py`、`asymmetric_short_postprocess.py` |
| 配置 | `config/settings.json`（Price 实验没有独立的实验卡，参数是脚本常量） |
| 结果 | `result/experiments/{2021_2025, monthly_long_only_comparison, intermediate_long_history, intermediate_beta_neutral, short_side_diagnostics, asymmetric_short_forecasting}` |
| 文档 | `AGENTS.md:68-77`（冻结基准）；`method/strategy_design.md` 与 `research/strategy_design.md`（两者内容完全相同）；`research/price_signal_definitions.md`、`kalman_price_momentum.md`、`monthly_long_only_comparison.md`、`rebalance_frequency_comparison.md`、`intermediate_long_history.md`、`intermediate_beta_neutral.md`、`short_side_diagnostics.md`、`asymmetric_short_forecasting.md`；根目录 `notes1.md`、`notes2.md` |
| 日志 | `logs/experiment_{2015_2016,2021_2025,2023_2024}_*.log`、`price_signal_comparison_*`、`kalman_price_momentum_*`、`monthly_long_only_*`、`frequency_*`、`intermediate_history_*`、`beta_neutral_*`、`short_diagnostics_*`、`asymmetric_short_*` |

### 1.4 Git 中与 Price 相关的提交

| 提交 | 日期 | 说明 | Price 内容 |
|---|---|---|---|
| `a9e97bc` | 2026-11-12 | first commit | 无 Price 文件 |
| `2f284d4` | 2026-11-12 01:43 | Initial commit of the folder | engine、signals、price_variants、monthly_long_only、kalman_momentum 等方法；period/price_signal/kalman/monthly/frequency/long_history 等脚本；`result/experiments/{2021_2025, intermediate_long_history, monthly_long_only_comparison}` |
| `74ce896` | 2026-11-21 14:08 | Update strategy backtests and news features | `intermediate_beta_neutral.py`、`merge_beta_budget.py`、`short_side_*`、`asymmetric_short_*`、`beta_neutral.py`、`short_diagnostics.py`、`asymmetric_short.py`；`engine.py` 增加 44 行、删除 4 行；冻结结果目录及空头实验结果 |

`74ce896` 之后，`engine.py`、冻结脚本和信号/权重模块都没有再改动（`git diff 74ce896 HEAD` 为空）。

### 1.5 三类划分

- **(a) 冻结基准**：Intermediate 12–7、Annual（1 月相位）、Top 10、Long-Only，2010–2025 连续路径，CAGR 16.66%。依据：`AGENTS.md:70-77`、`frozen_price_reference.csv`、`research/news_only_directional_results.md:32`。
- **(b) 冻结之后的实验**：严格说，所有 Price 实验都运行在冻结基准（2026-11-12 17:43 运行）**之前或同时**。冻结是在 `74ce896`（11-21）写入 AGENTS.md 时才确立的，之后没有新的 Price 实验。因此 (b) 实际是“导致冻结的研究序列”，见第 3 节。
- **(c) 候选主策略**：`notes1.md:54` 称“以 S&P 500 Total Return 和未经优化的 Intermediate 12–7 Annual Top 10 作为比较基准”；`notes1.md:9` 称“主要保留 Monthly 和 Annual 两种调仓方式”。
- **不一致（只列出，不裁定）**：
  - `method/strategy_design.md:15-17`（及其副本 `research/strategy_design.md`）把 Price-Only 定义为“12–2 动量、每周、Top/Bottom 10 各 ±5% 多空”，注明为“初始约定”。
  - `AGENTS.md:70-72` 把官方 Price-Only 基准定义为 Intermediate 12–7 Annual Long-Only。
  - `notes1.md` 同时保留了 Monthly 和 Annual 两种调仓。
  - 仓库中“Intermediate 12–7 Annual Top 10”至少有三个不同的运行版本，见第 4 节第 1 题。

## 2. 冻结基准的逐项定义

| 项目 | 定义 | 来源 |
|---|---|---|
| 样本期 | 2010-01-01 至 2025-12-31，单一连续路径，共 4,024 个交易日 | `experiments/intermediate_beta_neutral.py:21`（`START`、`END`）；`AGENTS.md:72`；`portfolio_metrics.csv` 中 `days=4024` |
| 预热期 | 数据从 `WARM='2007-01-01'` 开始读取；首个调仓日是 2009 年 1 月 1 日前的最后一个交易日（2008-12-31）；2009 年的持仓带入 2010 年，不在 2010 年初重置为现金；指标只取 `START:END` 区间 | `:21`、`:73`、`:82`、`:87`；`AGENTS.md:72` |
| 股票池 | CRSP 历史 S&P 500 成员（`crsp_a_indexes.dsp500list_v2`），按调仓日判断成员资格；价格数据覆盖区间内曾经是成员的全部 PERMNO，包含其非成员期间 | `data/collect.py:20-23`、`:38`；`method/engine.py:139` |
| 可交易过滤 | 调仓日要求 `dlyprc>0`、`tradingstatusflg='A'`、非退市日 | `experiments/intermediate_beta_neutral.py:69`；`method/engine.py:148` |
| 信号 | `intermediate_signal`：已完成月末标记 −13（不含）到 −7（含）之间的日总收益（`dlyret`，含分红）复利累计，要求窗口内每天都有收益。12 月 31 日调仓时，窗口为当年 1 月第一个交易日至 6 月最后一个交易日，跳过最近 6 个月 | `method/price_variants.py:42-47`；只读复核：2019-12-31 调仓的窗口为 2018-12-31（不含）至 2019-06-28 |
| 平滑 | 无 Kalman、无残差化 | 同上 |
| 排名与选股 | 先按成员过滤、去缺失，再按 PERMNO 排序后稳定升序排序，取最后 10 只（并列时 PERMNO 较大者优先）；少于 10 只则不建仓 | `method/monthly_long_only.py:9-12` |
| 价格/流动性门槛 | 未找到（除上面的可交易过滤外没有其他门槛） | — |
| 权重 | 等权，每只目标 10%，100% 多头；按扣费后的权益求解目标金额（`fully_funded`）；无空头腿、无对冲、无 Beta 约束；无单股上限 | `:84`（`fully_funded=not hedged`）；`method/engine.py:103-113`；`AGENTS.md:72` |
| 调仓 | 只在 12 月最后一个交易日收盘后形成信号，下一交易日收盘执行；两次年度调仓之间仓位与现金随价格漂移，分红结算为现金；引擎的 `frequency='monthly'` 参数被 `formation_schedule` 覆盖 | `:82`（`forms[forms.month==12]`）；`method/engine.py:72`、`:78`、`:138-152` |
| 不可成交订单 | `allow_partial_orders=True`：不可成交部分保留原仓位或现金，其余订单照常执行（此时不做扣费后满仓求解） | `:84`；`method/engine.py:95-103` |
| 成本 | 单边 10 bps，按实际成交金额计（`cost=.001`）；借券费 `borrow=carry=0`；现金与空头所得都不计息（引擎中 NAV 只受盈亏、费用和借券费影响） | `:84`；`method/engine.py:67-70`、`:133` |
| 退市与缺失收益 | `AuditHandler(StrictObserved(MissingReturnHandler))`，`max_stale_sessions=10`；MP 缺价日允许暂定估值；P1 恢复需要公司行为审计；退市日持仓转为现金；只有严格路径因缺失退市收益中断时，才运行 −30%/−55%/−100% 情景。本路径为 `strict_complete`：5 次观测到的退市收益，无暂定估值日，无需情景 | `:22`、`:81`、`:105-106`；`config/settings.json:8-15`；`method/engine.py:73-77`；`missing_events.csv` |
| 基准 | `comp.idx_daily`，`gvkeyx='000003'`，字段 `prccddiv`（含股息的 S&P 500 指数水平）的日变化率；无风险利率取 `ff.factors_daily.rf` | `data/collect.py:44-47`；`:70` |
| 指标口径 | 波动率与 Sharpe 用 √252 年化，Sharpe 与 Beta 基于超额收益；最大回撤的峰值从 1 起算；CAGR 按日历年（`/365.2425`） | `method/report.py:5-13`；`:146` |

**已保存的冻结行**：`result/experiments/intermediate_beta_neutral/portfolio_metrics.csv`，`annual_long / 0 / strict / 2010_2025 / strict_complete`。

| 指标 | 数值 |
|---|---|
| 累计净收益 | 10.756949（+1,075.69%） |
| CAGR（日历年） | 16.655% |
| 252 日年化收益（不是 CAGR） | 16.688% |
| 波动率 | 26.676% |
| Sharpe | 0.661 |
| Sortino | 0.930 |
| 最大回撤 | −43.165% |
| Beta | 1.211 |
| CAPM Alpha | 1.43%（HAC t 0.37，p 0.709） |
| 换手（全期合计） | 29.18；年化 1.824（买卖金额 / NAV，未减半） |
| 交易成本 | 日费用率合计 2.92%；按期初 NAV 链接为 8.04% |
| 平均总敞口 | 0.969 |

同一条连续路径的分段（`subperiod_metrics.csv`）：
- 2010–2020：+230.79%，CAGR 11.49%，Beta 1.186，最大回撤 −43.16%；
- 2021–2025：+255.42%，CAGR 28.89%，Beta 1.272。

同期 S&P 500 TR：+728.32%，CAGR 14.13%，Sharpe 0.772，最大回撤 −33.79%。

冻结行在 `portfolio_metrics.csv`、两份 `*_pre_gross_budget*.csv`、`run_1794523945246581000/` 和 `run_1794523667022456000/` 中数值一致。`derived_daily_nav.csv`（`annual_long_0_strict`）共 4,024 行，末值 1175.69（以 100 为起点）。

## 3. Price 实验清单

| # | 实验 | 运行时间（日志） | 脚本 / 配置 | 相对冻结基准的改动 | 样本期 | 主要结果（已保存输出） | 文档结论 | 结果路径 |
|---|---|---|---|---|---|---|---|---|
| 1 | 原始 Price 多空（12–2，每周） | 11-11 23:06 | `period_2021_2025.py` → `local_runner.py:54`（`kind='price'`，引擎默认每周、±5%、借券 1%） | 信号 12–2；每周；Top/Bottom 10 多空；借券 1% | 2021–2025 | 严格路径 incomplete（SBNY）；−30% 情景累计 −18.51%；严格部分路径累计 −16.15%、Sharpe −0.34、Beta −0.14 | `notes1.md:11-15`：空头持续亏损，暂停做空 | `result/experiments/2021_2025/` |
| 2 | 同上，2015–2016 与 2023–2024 | 11-11 22:11 | `period_2015_2016.py`、`period_2023_2024.py` | 时期不同 | 2015–2016、2023–2024 | **未找到结果目录**（只有日志） | 未找到 | — |
| 3 | 信号对比：12–2 / 残差 / Intermediate / Continuous（每周多空） | 11-11 23:34 | `price_signal_comparison.py:18`；`research/price_signal_definitions.md` | 4 种信号 | 2021–2025 | **未找到结果目录**（日志第 25 行写出到 `result/experiments/price_signal_comparison`） | 未找到 | — |
| 4 | Kalman：12–2、12–7 及原始对照（每周多空） | 11-11 23:56 | `kalman_price_momentum.py:24`；`research/kalman_price_momentum.md` | Kalman（phi 0.95，Q/R 0.05） | 2021–2025 | **未找到结果目录**（日志第 24 行写出到 `result/experiments/kalman_price_momentum`） | `notes1.md:17-25`：对 12–7 有害，不采用 | — |
| 5 | 月度 Long-Only 10 种信号 | 11-12 00:16 | `monthly_long_only_comparison.py:18`；`research/monthly_long_only_comparison.md` | 每月调仓；10 种信号 | 2021–2025 | Intermediate +178.81%、Sharpe 0.711、MDD −30.64%、Beta 1.36；12–1 +147.82%；12–2 +117.49%；Kalman 12–7 +150.28%；残差 +71.87%（严格路径，`run_1794460543886121000/five_year_comparison.csv`）。顶层目录为 `PRELIMINARY_INVALID.txt` 标注的无效初版（初始信号晚了一个月） | `notes1.md:3-9`：Intermediate 最佳 | `result/experiments/monthly_long_only_comparison/run_1794460543886121000/` |
| 6 | 调仓频率与年度相位 | 11-12 00:30 | `rebalance_frequency_comparison.py:19`、`:88-96`；`research/rebalance_frequency_comparison.md` | 10 信号 × {每周、每月、每季、每年} = 40；年度相位 4/7/10 × 10 = 30；3 个信号 × 4 频率的风险匹配 = 12；共 82 个配置（日志确认全部跑完） | 2021–2025 | **未找到结果目录**（日志第 91 行写出到 `result/experiments/rebalance_frequency_comparison`；从未进入 Git） | `notes1.md:6-7`：年度调仓整体较好，对月份敏感 | — |
| 7 | Intermediate 2010–2020（月度/年度 × 满仓/15% 波动率目标） | 11-12 01:00–01:08 | `intermediate_long_history.py:20`、`:60-64` | 2010–2020；2009-12-31 起以现金建仓；15% 波动率目标 | 2010–2020 | 子运行 `run_1794463739488699000`：月度满仓 +147.14%、Sharpe 0.43；月度 vol15 +46.44%。顶层结果：年度满仓 +214.23%、CAGR 10.97%、Sharpe 0.53、MDD −43.16%、Beta 1.18；年度 vol15 +129.63%；月度两条在 2015-05-12 因 VRTX MP 中断 | `notes1.md:27-44`：跑输 S&P；波动率目标牺牲收益 | `result/experiments/intermediate_long_history/` |
| 8 | 指数对冲 / Beta 中性（冻结基准所在实验） | 11-12 17:40–17:52 | `intermediate_beta_neutral.py`；`research/intermediate_beta_neutral.md` | 增加 S&P TR 指数空头（按 252 日多头组合 Beta，每月）；carry 0/1/2/5% | 2010–2025 | 冻结 `annual_long` 见第 2 节；`monthly_long` +637.59%、CAGR 13.30%、Beta 1.25；1% carry 下对冲：月度 −51.89%、CAGR −4.47%；年度多头加月度对冲 −7.13%、CAGR −0.46% | `research/intermediate_beta_neutral.md:17`：对冲无正 CAGR，也无正 Alpha 的证据 | `result/experiments/intermediate_beta_neutral/` |
| 9 | 空头侧诊断 A/B/C × 固定/Beta/波动率 | 11-12 16:50–17:10 | `short_side_diagnostics.py:16`、`:83`；`research/short_side_diagnostics.md` | 月度；A = Bottom 10 个股空头；B = −50% 指数；C = 下 30 名中低上行 Beta 的 10 只；借券 0–5% | 2010–2025 | A 全部 incomplete（2023-03-10，DG 退市）；B 固定 +0.62%、Beta 0.124；C 固定 +23.17%、MDD −52.13%；B 加 Beta 控制 −35.81%；C 加 Beta 控制 −31.74%；C 加 vol15 +70.97%（最大 Gross 3.16） | 同文档第 27 行：Bottom 10 个股空头未证明优于指数 | `result/experiments/short_side_diagnostics/run_1794521079956077000/`（另有 `run_1794521374539840000` 波动率重跑；顶层有 `PRELIMINARY_INVALID.txt`） |
| 10 | 非对称空头预测 B0/B0_common/B1/B2/S1–S6/SCOV × 固定/动态 Beta | 11-12 18:36–18:58 | `asymmetric_short_forecasting.py:20`；`research/asymmetric_short_forecasting.md` | 残差动量空头、近 6 月否决、IVOL、协方差权重、动态 Beta 叠加 | 2010–2025 | B1 固定 +0.62%；B1 动态 Beta **−35.06%**（Beta 0.124 → 0.005）；B2 固定 +23.17%；B2 动态 −26.54%；其余严格路径在 2023-03-10 中断 | `notes2.md:3-12`、`:91-103`：KEEP 残差动量与上行 Beta；DROP Bottom 10、6 月否决、动态 Beta、协方差 | `result/experiments/asymmetric_short_forecasting/` |

**Rebound 与 Upside Beta** 包含在 #9（`short_rebound_events.csv`、`rebound_by_upside_beta.csv`）和 #10 中。**Covariance Allocation** 即 #10 的 SCOV。**Volatility Targeting** 见 #6（风险匹配）、#7（vol15）、#9（vol 政策）。**Top N** 只用过 Top 10：`strategy_design.md:43` 计划的 Top 20/50 未找到运行；`notes1.md:50` 列为下一步。

**试验数估计**（策略层配置，不含退市情景分支）：
- 2021–2025 窗口：#1 共 1，#3 新增 3，#4 新增 2，#5 共 10，#6 新增 72（其中每月 × 10 与 #5 重复），小计约 **88**。冻结基准的信号、频率和年度月份就是在这个空间里选出来的。
- 其他窗口：#2 共 2；#7 共 4。
- 2010–2025 窗口：#8 共 4 种结构；#9 共 9；#10 共 22；小计约 **35**。
- 合计下限约 **129**。若把成本与 carry 敏感性（#8 的 6 档、#9 借券 4 档）、作废或初版重跑（#5 初版 10、#7 早期顶层运行、#9 的 1x 上限初版 3）、#9 的年度多头/月度空头补充 1 也算进去，上限约 **160**。
- 因此估计区间为 **约 130–160**。依据是脚本循环结构加日志计数；#2、#3、#4、#6 只有日志，没有输出，无法核对每个配置是否都完成。

**只有文档或日志、没有结果的实验**：#2、#3、#4、#6。另外 `notes1.md:34` 的“Annual 2021–2025 净收益 262.76%”在任何已保存输出中都未找到（预计来自 #6）。

## 4. 需要特别核对的问题

### 4.1 冻结基准与“Intermediate 12–7 Annual Top 10”是否同一策略

信号、排名、Top 10 等权、1 月相位年度调仓、10 bps 成本、不做空——这些规则在三个版本中相同。但仓库里有**三个不同的运行版本**：

| 差异项 | 冻结（#8 `annual_long`） | #7 年度满仓（顶层） | #6 年度相位 1 |
|---|---|---|---|
| 区间 | 2010–2025 连续路径 | 2010–2020 | 2021–2025 |
| 起点 | 2008-12-31 调仓，持仓带入 2010 年 | 2009-12-31 调仓，2010 年首个交易日执行（之前为现金） | 2020-12-31 调仓，2021 年首个交易日执行 |
| 数据预热 | 2007-01-01 | 2008-01-01 | 2015-01-01 |
| 缺失收益处理 | `AuditHandler(StrictObserved)`，允许暂定估值 | 顶层运行记录为 “no stale valuation”；`intermediate_long_history.py:22` 现在的代码是 `StrictObserved`，即顶层结果来自更早的代码版本 | 普通 `MissingReturnHandler` 加三种情景（`experiments/rebalance_frequency_comparison.py:68`） |
| 不可成交订单 | `allow_partial_orders=True` | 未传参数，默认 False（整篮不可成交时按清仓规则处理） | 未传参数（同左） |
| 结果 | 2010–2020 切片 +230.79%；2021–2025 切片 +255.42% | +214.23% | 未找到；`notes1.md:34` 写 +262.76% |

结论（事实层面）：三者是同一规则在不同起点、不同缺失处理和不同成交选项下的运行。`notes1.md:33-34` 引用的 2010–2020 与 2021–2025 数字，来自后两个独立运行，**不是冻结路径的切片**。

### 4.2 年度调仓月份如何确定，是否测试过多个月份

- 冻结基准：12 月月末形成、1 月执行（`experiments/intermediate_beta_neutral.py:82`；`AGENTS.md:72`）。
- 选择依据：`research/rebalance_frequency_comparison.md:5` 写道 “January is the main annual path”，同时测试了 phase 4、7、10（3、6、9 月月末形成，次月执行），从同一个 2020-12-31 初始组合出发。
- 多月份测试即 #6（日志显示 30 个相位配置跑完），**结果文件未找到**。
- 只有 `notes1.md:7` 的文字结论：“Annual 对具体调仓月份存在敏感性，但不改变 Intermediate 12–7 的整体优势”。

### 4.3 多空版本的 Beta

**可以从已保存输出读出年度多头/空头 Beta。** 来源是 `result/experiments/short_side_diagnostics/run_1794521079956077000/short_loss_decomposition.csv`：组合 A、B、C，固定敞口，借券 1%，月度 Intermediate 多头。计算方法见 `experiments/short_side_diagnostics.py:162`：用每日腿贡献（占 NAV）的协方差除以市场方差，基于原始收益，不是超额收益。因此每条腿的 Beta 已按约 ±50% 的 NAV 权重缩放。

| 年 | A 多头 | A 空头 | A 净 | B 多头 | B 空头（指数） | B 净 | C 多头 | C 空头 | C 净 |
|---|---|---|---|---|---|---|---|---|---|
| 2010 | 0.823 | −0.576 | 0.243 | 0.818 | −0.495 | 0.321 | 0.816 | −0.382 | 0.431 |
| 2011 | 0.732 | −0.604 | 0.129 | 0.730 | −0.490 | 0.240 | 0.729 | −0.365 | 0.366 |
| 2012 | 0.537 | −0.866 | −0.331 | 0.536 | −0.498 | 0.036 | 0.535 | −0.619 | −0.087 |
| 2013 | 0.612 | −0.543 | 0.066 | 0.609 | −0.504 | 0.104 | 0.611 | −0.431 | 0.177 |
| 2014 | 0.733 | −0.433 | 0.304 | 0.735 | −0.500 | 0.237 | 0.736 | −0.377 | 0.363 |
| 2015 | 0.521 | −0.592 | −0.072 | 0.524 | −0.493 | 0.030 | 0.522 | −0.545 | −0.025 |
| 2016 | 0.522 | −0.874 | −0.352 | 0.522 | −0.495 | 0.027 | 0.522 | −0.582 | −0.060 |
| 2017 | 0.778 | −0.589 | 0.181 | 0.784 | −0.503 | 0.276 | 0.781 | −0.412 | 0.360 |
| 2018 | 0.637 | −0.458 | 0.179 | 0.640 | −0.486 | 0.154 | 0.646 | −0.378 | 0.267 |
| 2019 | 0.583 | −0.681 | −0.097 | 0.584 | −0.499 | 0.085 | 0.581 | −0.557 | 0.026 |
| 2020 | 0.417 | −0.566 | −0.149 | 0.435 | −0.456 | −0.021 | 0.435 | −0.524 | −0.089 |
| 2021 | 0.793 | −0.425 | 0.366 | 0.778 | −0.509 | 0.268 | 0.792 | −0.325 | 0.465 |
| 2022 | 0.643 | −0.624 | 0.018 | 0.645 | −0.489 | 0.156 | 0.649 | −0.403 | 0.245 |
| 2023 | 0.405* | −1.051* | −0.647* | 0.561 | −0.502 | 0.059 | 0.559 | −0.510 | 0.047 |
| 2024 | — | — | — | 0.783 | −0.502 | 0.282 | 0.779 | −0.232 | 0.549 |
| 2025 | — | — | — | 0.673 | −0.478 | 0.195 | 0.670 | −0.348 | 0.323 |

\* A 的 2023 年只有 47 天（`partial_year`），严格路径截止于 2023-03-10。

**其他来源与缺口**：
- `result/experiments/asymmetric_short_forecasting/time_varying_beta_forecast.csv` 按调仓日保存了各模型的**事前**多头、空头、净 Beta，以及之后 21 日的实现 Beta（共 1,945 行），可以按年聚合，本次没有计算。
- **权重漂移**：
  - 冻结目录的 `daily_beta_exposure.csv` 只有对冲书的总敞口与净敞口；
  - `derived_daily_portfolios.csv`（#10）只有 NAV、空头和对冲的汇总列；
  - 各实验都没有保存逐日的个股持仓或权重，因此无法从已保存输出读出个股层面的权重漂移。
  - 冻结 Long-Only 书没有单腿 Beta 文件（单腿即全组合，全期 Beta 1.211，分段 Beta 见第 2 节）。
- **原始每周多空（#1）**：只有年度多空贡献 `annual_leg_attribution.csv`，**没有单腿 Beta**。

### 4.4 Dynamic Beta Neutral（−35.06%）的实现方式

`notes2.md:9` 和 `:81-83` 引用的 −35.06%，来自 #10 的 B1 动态 Beta 控制（`asymmetric_short_forecasting/portfolio_metrics.csv`，B1/beta/strict）。

- **组合**：Top 10 多头各 +5%，−50% 指数空头（`method/asymmetric_short.py:68-87`）。
- **对冲工具**：S&P 500 TR 指数总收益代理（`INDEX`），不是个股（`method/asymmetric_short.py:90-99`）。
- **Beta 估计**：
  - 个股对 S&P TR 的单因子 OLS，取前 252 个交易日，至少 126 个观测（`risk_features`，`method/asymmetric_short.py:44-50`）；
  - 收益去掉 P 系列跨期收益（`experiments/asymmetric_short_forecasting.py:37`）；
  - 组合 Beta = Σ 目标权重 × 个股 Beta + 指数仓位。
- **频率**：每月月末调仓日重新估计并调整，次日收盘执行（`:46`、`:116`）。指数叠加限制在 ±50% NAV，总 Gross 不超过 150%。
- **现金与费用**：
  - 指数空头不收借券费（`borrow_exempt=[INDEX]`，`:116`）；
  - 个股空头借券费 1%；
  - 交易费单边 10 bps；
  - 现金不计息；
  - 融资成本未知，不计（`run_summary.json`）。
- **另一个“动态 Beta 中性”实现**：#9 的 B 加 Beta 政策，结果 −35.81%。它用的是同一类 252 日历史 Beta，但构建方式不同（`research/short_side_diagnostics.md:7`）。两个数字不应混用。
- 冻结目录中的指数对冲（#8）是第三种实现：
  - 用“实际持有多头组合”的 252 日超额收益估计 Beta，至少 126 个观测；
  - 每月调整；对冲上限 150%、总 Gross 上限 250%；
  - carry 0–5%，10% 名义金额作为不计息的保证金。
  - 见 `research/intermediate_beta_neutral.md:5-7`。

### 4.5 现金、保证金与空头所得是否计息

- **所有 Price 实验的现金都不计息**。引擎中 NAV 只因盈亏、交易费和借券费变化，没有任何利息项（`method/engine.py:67-70`、`:133`）。
- 空头所得进入现金，同样不计息。
- 不一致之处在于借券费和指数代理的成本假设：

| 实验 | 个股借券 | 指数空头成本 | 保证金 |
|---|---|---|---|
| #1 每周多空 | 1%（引擎默认 `borrow=.01`） | — | 无 |
| #5、#6、#7、冻结 Long-Only | 0 | — | 无 |
| #8 对冲 | — | carry 0/1/2/5%（`HedgeLedger`，`intermediate_beta_neutral.py:33`） | 10% 名义金额不计息（`:40`） |
| #9 | 1%（A 为 0–5% 敏感性） | 不收（`borrow_exempt=[INDEX]`，`short_side_diagnostics.py:83`） | 无；融资“unavailable” |
| #10 | 1% | 不收（`asymmetric_short_forecasting.py:116`） | 无；融资“unknown_not_charged” |

无风险利率（`ff.factors_daily`）只用于 Sharpe、Alpha、Beta 的事后计算。

### 4.6 2010 年以前的数据与运行

- **评估期运行**：未找到任何以 2010 年以前作为评估期的运行。2010 年以前只作为预热：冻结 2007 起、#10 为 2005 起、#7 和 #9 为 2008 起。冻结基准实际从 2008-12-31 开始模拟，但只报告 2010–2025。
- **本地数据**：`data/raw/crsp/daily_2010.parquet` 与 `data/processed/crsp/daily_2010.parquet` 只有 2010 年，属于 AGENTS 规定不再使用的旧数据。没有 1995–2009 的本地数据集。
- **技术可行性**（只看代码与配置，没有运行）：
  - `DataAccess` 的查询（`dsp500list_v2`、`dsf_v2`、`comp.idx_daily`、`ff.factors_daily`）都把起止日期作为参数传入，代码中没有写死年份下限（`data/collect.py:20-47`）；
  - 各脚本的区间是常量 `START`/`END`/`WARM`；
  - `exchange_calendars` 在本地可以生成 1995 年起的 XNYS 日历（本地计算，不访问 WRDS）。
- **未确认**：`comp.idx_daily` 中 `gvkeyx='000003'` 的 `prccddiv` 序列、CIZ `dsf_v2` 和 `dsp500list_v2` 在 1995–2009 年的实际覆盖情况，需要访问 WRDS 才能确认，本次没有访问。

## 5. 不一致、缺失与风险点

1. **结果缺失**：#2、#3、#4、#6 的输出目录从未进入 Git，现在也不在磁盘上，只有日志与文档。冻结基准的信号、频率和月份选择所依据的主要比较（#6 的 82 个配置）无法从保存的输出复核。
2. **`notes1.md:33-34` 的时期表**混合了独立运行（#7 顶层、#7 子运行、#5、未找到的 #6），与冻结连续路径的切片数字不同（+230.79% / +255.42%，而不是 +214.23% / +262.76%）。其中 262.76% 未找到出处。
3. **同名结果存在多个版本**：
   - #7 顶层结果来自更早的缺失处理代码，`run_summary.json` 写的是 “no stale valuation”，与现在脚本使用的 `StrictObserved` 不同；顶层没有标记作废。
   - #5 和 #9 的顶层都有 `PRELIMINARY_INVALID.txt`。
4. **代码来源**：
   - 冻结运行（11-12 17:43）用的引擎含有 `allow_partial_orders`、`borrow_exempt` 等参数，而 11-12 01:43 的提交 `2f284d4` 里还没有这些参数；
   - 这些代码到 11-21 才随 `74ce896` 提交；
   - 因此“运行所用代码等于当前代码”只能推定，无法验证。这与 `AGENTS.md:77` 自述的来源限制一致。
5. **受保护范围**：冻结脚本导入的 `method/short_diagnostics.py` 与 `method/beta_neutral.py` 不在受保护清单中。只有 `result/experiments/intermediate_beta_neutral/` 受保护，其余 Price 结果目录（#1、#5、#7、#9、#10）不受保护。
6. **多处 “−35%”**：`notes2.md` 的 −35.06% 来自 #10 B1；#9 的 B 加 Beta 控制是 −35.81%。两者实现不同。
7. **样本重复使用**：冻结基准的选择基于 2021–2025（#5、#6），之后在 2010–2020（#7）和 2010–2025（#8）上查看。`research/intermediate_long_history.md:9` 与 `notes2.md:112` 都承认没有未触及的检验期。试验数约 130–160（见第 3 节）。
8. **`strategy_design.md` 存在两份完全相同的副本**（`method/` 与 `research/`），且仍把 Price-Only 写成每周 12–2 多空，与 AGENTS.md 的冻结定义不同（该文档自称“初始约定”）。
9. **`frozen_price_reference.csv` 的生成代码未找到**，但内容与冻结行逐值一致。
