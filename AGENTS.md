# 项目开发规范

本项目唯一正式工作目录是 `~/Desktop/news-driven/`；本文件适用于整个项目；处理有专属 AGENTS.md 的子目录前，读取该目录的规范作为补充。用户的明确指令优先于本文件。开始修改前，先检查相关现有模块、运行入口与依赖，复用已有代码，避免重复实现。

## 目录职责

- `config/`：统一管理数据库连接、策略与回测参数；不得存放凭据。
- `data/`：WRDS 查询接口、数据清洗、历史证券标识映射及数据验证；保留已有原始数据和元数据。
- `method/`：正式的信号构建、组合管理、回测引擎与绩效计算代码。
- `scripts/`：正式运行入口，负责参数解析和调用正式模块，不放临时实验或测试代码。
- `tests/`：单元测试、数据异常测试和程序正确性验证。
- `experiments/`：临时实验、局部回测、参数敏感性测试及历史发现脚本。
- `result/`：回测表格、图表和实验输出；不存放源代码。实验结果按实验名称或年份建立子目录。
- `research/`：文献综述、研究笔记和方法设计。
- `logs/`：程序运行日志与错误记录。

## 开发规则

1. 新文件创建前先检查现有实现及引用；正式策略代码放在 `method/`，测试放在 `tests/`。
2. 实验代码放在 `experiments/`；涉及回测或信号的实验必须导入并复用 `method/` 的正式实现，不复制核心代码。结果写入 `result/` 下对应实验子目录。
3. 数据通过 WRDS 接口直接查询并在内存中处理，不新增本地大规模历史数据集；已有历史数据与结果应保留。`data/clean.py` 和 `data/validate.py` 是保留的旧数据处理脚本，不应将其当作当前回测的数据入口或擅自运行以重建历史数据集。
4. 未经用户明确要求，不修改已有策略参数、收益计算规则或数据处理假设；不修改或删除其他项目的文件。移动已有文件前先确认引用和依赖，保留历史数据、结果与代码。
5. 修改代码后运行与改动相关的测试和必要的导入或入口检查；如无法运行，报告原因。最终答复列出实际修改或移动的文件、测试结果与输出位置；不把未执行的测试说成已通过。
6. 用户要求实际实现时，必须实际修改和执行相关代码，不能仅更新设计文档。是否运行完整历史回测遵从当次用户要求，勿在仅需局部验证时擅自运行。
7. 正式回测入口是 `python scripts/run_backtest.py`；依赖见 `requirements.txt`。测试入口是 `python -m unittest discover -s tests -v`。

# Price Momentum 项目 Agent 规则：CRSP 退市与价格缺失

> 适用范围：本项目所有 Price-Only、News-Only、Long-Only、Long-Short、指数对冲、风险匹配与敏感性实验。该规则是对现有项目研究设计的补充，不授权改变选股、交易或风险参数。

## 一、最高优先级原则

1. **禁止用任意数值制造“完整真实回测”**：缺失价格/收益不能直接填 `0`、前向填充、线性插值或历史均值；不可交易日不能假定按不存在的收盘价成交。
2. **严格结果与假设结果必须分开**：可验证的实际 CRSP 收益才属于 `strict/complete`；使用假设退市收益的路径必须标为 `scenario`，绝不标为严格完整历史结果。
3. **保留原始证据与路径状态**：每个异常记录 `PERMNO`、日期、持仓方向和实际权重、相关 CRSP 字段/标记、是否有可验证收益及执行价、处理方法、对 NAV 的影响、路径状态、情景标签。不得静默丢弃问题股票或异常日期。
4. **处理 Long 与 Short 均须一致**：以股票总回报为基础，持有多头的贡献为正权重乘总回报，空头为负权重乘总回报。借券、融资和交易成本单列；使用已含分红的 CRSP 总回报时，不可再重复扣除空头分红。
5. **复用已验证的实现**：先检查项目现有缺价处理、退市处理与测试；不要为每个实验另写不同规则，不得覆盖旧结果。任何变更都要新增回归测试并记录原因。

## 二、普通价格/收益缺失（非退市）

1. 首先核查 CRSP `MP`、`P1`、退市标记、交易状态、价格、`dlyret`、可验证的公司行为/跨期收益，区分短暂缺价、不可交易、退市和真正无法估值的事件。**不可仅凭 `MP` 就认定退市、归零或单日收益为零。**
2. 对已持有且短暂缺价的证券：将估值状态设为 `pending_valuation`。可在内部账簿沿用最后一次已确认估值作为**暂定账面值**，但不能将其当作当日真实市场价格，也不能在该日登记已确认的 `0%` 证券收益；日度净值/风险指标要标注暂定估值与失真风险。
3. **禁止虚构成交**：缺少可核实执行价或不可交易时，保留原持仓或未成交订单与现金/负债状态；不得假装按上一收盘价卖出或买入。后续恢复交易也须根据真实可执行日与当时交易规则处理。
4. 若后续 CRSP 提供可验证、覆盖缺价期间的跨期总回报，可按现有账务模型**一次性延迟确认**该区间收益；不得再把该跨期收益拆成未经证实的逐日收益，不得对同一经济回报重复计入。要核对恢复日价格、回报字段、分红及公司行为的定义。
5. 如在缺价期间发生需要执行的调仓、现金流或公司行为，必须检查是否能够严格处理；无法恢复真实净值或退出时，路径标为 `incomplete`，不得强行接续。
6. **既有回归案例：** PERMNO **76744（VRTX）**，2015-05-11 已确认价格 124.08；2015-05-12 `MP` 且价格/收益缺失；2015-05-13 价格 125.52，CRSP `P1`，跨期收益约 +1.1605%；退市标记 `N`。按 `pending_valuation → 后续一次性跨期确认` 处理，禁止在 5 月 12 日假设可成交，避免 5 月 13 日重复计收益。此案例须作为自动化回归测试；所引数字以再次查询核验的数据口径为准。

## 三、退市及缺失退市收益

1. 优先查询并核实 CRSP 的每日收益、退市事件、退市收益/清算数据、价格和交易状态，确认是否存在**真实且可验证**的总回报或清算结果，并检查是否已经包含在相关日回报里。**不能双重计入退市收益。**
2. 若退市的真实最终收益/回收价值无法可靠确定：
   - `strict` 路径在首次无法可靠计算实际持仓收益或清算价值时标为 `incomplete`，报告截止日和具体原因；**不将缺口填成任意值以制造 complete**。
   - 同时允许从相同已知状态分叉三个**明确标注的假设情景**：`delist_-30pct`、`delist_-55pct`、`delist_-100pct`。这些是**该次缺失退市收益的假设**，不是 CRSP 实际值，也不代表真实可执行的平仓价格。
   - 三个情景须从同一事件之前的组合状态运行至统一结束日期，后续沿用同一策略规则和成本模型，单独保存收益、风险、敞口、交易及异常审计；情景不能混入严格结果的平均值/显著性计算。
3. 假设收益作用于**事件发生时实际持仓名义金额/漂移权重**，而非最初设定的目标权重。若股票总回报假设为 `r`，多头 P&L 贡献方向为 `+w*r`，空头按带符号权重 `w<0` 记为 `w*r`。例：事件时实际空头权重 −5%，若股票收益假设 −30%、−55%、−100%，其毛贡献分别为 +1.5、+2.75、+5 个组合净值百分点（仅为示例，不含成本/结算限制）。
4. **空头清算限制需披露**：股票理论归零不保证空头一定能以同样结果实现收益；借券召回、强制平仓、停牌、结算及融资均可能改变实际 P&L。无可核实信息时以“假设可借/假设结算”标注，不得声称完全可交易。
5. **既有案例：SBNY** 退市收益缺口。不得再次把 −30%/−55%/−100% 当成“待选默认修复”；这是**已预先约定的三种敏感性情景**。严格路径仍为 `incomplete`，分别报告三种情景。也不得删掉 SBNY 来改善策略结果。
6. 若新证据确认可靠的实际退市收益，可另行产生新的、可审计的严格版本，保留原 strict/incomplete 和全部情景历史，说明证据来源和版本差异。

## 四、输出、统计与测试要求

- 每次报告中单独列出 `strict_complete`、`strict_incomplete` 与 `scenario_*`，不可把情景结果写成历史已实现收益；对不完整路径只报告有明确截止日期的部分指标，**不与完整期间 CAGR、Sharpe、MDD 直接比较**。
- 对对照策略 A/B/C：必须使用同样的评价日期与共同有效期间作配对比较；若 A 的严格路径因 SBNY 不完整，可以并列报告 A 的三种情景与 B/C 的完整路径，但清晰说明比较对假设的依赖。
- 保留风险指标口径限制：短暂 `pending_valuation` 期间的日度 NAV 和波动率可能不是真正可交易的逐日价格路径；必要时单独披露风险指标敏感性。
- 最少测试：VRTX `MP→P1` 收益只计一次；缺价期间无虚假交易；SBNY 三情景分别处理多头/空头方向与实际漂移权重；总账与净值/费用核对；缺失真实收益时 strict 必须 incomplete；情景标签不可能进入 strict 结果；退市分红和收益不重复扣除；不同实验共享同一处理规则。
- 如对某个 CRSP 字段含义、退市收益是否包含于总回报、或异常日的执行规则存疑：**先查询数据字典或保存审计证据并报告未知**，不应猜测。不要为“跑通”回测改变经济假设。

## Frozen Price-Only Benchmark

**FROZEN — DO NOT MODIFY OR OVERWRITE.** The official Price-Only benchmark is the existing **Intermediate 12–7 Annual Long-Only Momentum** path below. For News-Only and Combined research, reuse its verified saved results; do not reimplement or rerun it unless the user explicitly instructs otherwise. An explicitly authorized rerun must write to a separate location and must not overwrite the frozen results. Do not run `experiments/merge_beta_budget.py` against the frozen result directory: that script rewrites its tables.

- **Confirmed specification:** point-in-time CRSP S&P 500 membership and PERMNO; Intermediate 12–7 ranking; Top 10, equal target weights of 10%, 100% long-only; annual January phase (signal on the last trading day of December after close, execute next trading day at close); 10 bps per side on actual traded notional; continuous 2010-01-01–2025-12-31 evaluation. Positions and cash drift between scheduled annual rebalances. Existing 2009 warm-up holdings are carried into 2010; do not replace this with a cash reset at the 2010 boundary. Market beta is an accepted part of this benchmark; no short leg, index hedge or beta-neutral constraint applies to it.
- **Saved full-period row — FROZEN:** `result/experiments/intermediate_beta_neutral/portfolio_metrics.csv`, select exactly `strategy=annual_long`, `carry=0`, `scenario=strict`, `period=2010_2025`, `status=strict_complete`. This row has cumulative net return `10.756949090054544`, calendar-time `cagr=0.1665503532054881` (16.66%), annualized daily `volatility=0.2667636032121668` (26.68%), and `max_drawdown=-0.4316489786402782` (−43.16%). The separate `annualized_return=0.166880557596...` is 252-trading-day annualization and must not be mislabeled as the calendar-time CAGR.
- **Saved path and audit — FROZEN:** `result/experiments/intermediate_beta_neutral/derived_daily_nav.csv`, select `strategy=annual_long_0_strict`; the 4,024-date series is normalized to the pre-2010 boundary NAV. `subperiod_metrics.csv` contains slices of the same continuous path; `return_attribution.csv`, `reconciliation_checks.csv`, `execution_diagnostics.csv`, `missing_events.csv` and `run_summary.json` in the same directory record its ledger, execution, data-event and run evidence. Freeze these files and the identified row/path; preserve other contents as well. `research/intermediate_beta_neutral.md` provides the accompanying interpretation. The result directory also contains hedged experiments: do not confuse those rows with the frozen long-only benchmark.
- **Execution and configuration — FROZEN:** `experiments/intermediate_beta_neutral.py`, `main()` and its nested `execute(freq, hedged, carry, scenario=None)` with `freq='annual'`, `hedged=False`, `carry=0.0`, `scenario=None`; the script calls the engine with `fully_funded=True`, `cost=.001`, `weight_selector=long_weights`, and December-only formation dates. The fixed historical range and warm-up are script constants `START`, `END` and `WARM`; other connection and missing-return settings are in `config/settings.json`. These benchmark-specific implementation and configuration settings are frozen; settings not encoded in `settings.json` must not be inferred from that file alone.
- **Signal and shared dependencies — FROZEN BENCHMARK BEHAVIOR:** `method/price_variants.py::intermediate_signal` compounds complete daily total returns between the existing `completed.iloc[-13]` and `completed.iloc[-7]` month-end boundaries; `method/monthly_long_only.py::long_weights` supplies Top 10 equal long weights; `method/signals.py::formation_dates` supplies month ends; `method/engine.py::run` supplies next-close execution, position drift and actual-trade costs; `data/collect.py::DataAccess.membership`, `DataAccess.prices`, `DataAccess.delistings` and `build_crsp_flags` provide historical CRSP observations and audit flags; `experiments/intermediate_beta_neutral.py::AuditHandler`, `experiments/intermediate_long_history.py::StrictObserved` and `method/missing_returns.py::MissingReturnHandler` provide strict missing-return handling; `method/report.py::metrics` computes stored performance. Preserve their benchmark behavior exactly. If shared dependencies need unrelated changes, isolate the new behavior and verify that this frozen benchmark's signal, trades, accounting and output remain unchanged.
- **Provenance and verification:** the saved strict annual long-only row has no hedge, hedge costs or carry in its ledger. The NAV series reproduces the stored cumulative return, daily volatility and maximum drawdown; its relative values agree with the long-only ledger. `execution_diagnostics.csv` records December-end formations. `run_summary.json` records that annual paths were merged from an annual-only rerun, and the matching independently saved result is `result/experiments/intermediate_beta_neutral/run_1794523945246581000/` (also **FROZEN — DO NOT MODIFY OR OVERWRITE**). The script contains both long-only and hedged branches; only the identified `annual_long` branch is this benchmark. No immutable source commit or source hash tying the historical run to an exact byte-for-byte code revision was found, so preserve that provenance limitation rather than claiming cryptographic verification.


## WRDS News Data (existing data/ pipeline)

News/Events 数据接入和五阶段清洗使用现有 `data/` 管线扩展，入口为 `data.news.pipeline.NewsPipeline.run`；禁止另建顶层 `news_pipeline/` 或平行实现已有 WRDS 连接、CRSP 历史映射和行情读取。

- 实际模块：`data/news/adapters.py`（`WRDSAdapter`、`RelatedAdapter`、`SourceSpec`、`discover`）；`data/news/sources.py`（实际发现并逐次校验的来源 profile）；`data/news/model.py`（标准事件和 `get_history_asof`）；`data/news/mapping.py`（`ravenpack_links`、`official_entity_links`、`map_events`、`get_entity_links_asof`、`cross_firm_edges`）；`data/news/timestamps.py`（`MarketClock`）；`data/news/cleaning.py`（五阶段处理函数）；`data/news/pipeline.py`（编排及内存视图）；`data/news/features.py`（公司日期/类别候选、可比较数值差、历史价格上下文和单独的未来评价标签）；`data/news/audit.py`（安全审计输出）。只读复用 `data/collect.py`；不执行历史本地 `data/clean.py` / `data/validate.py`。
- 唯一完整规格：`data/news/docs/WRDS_NEWS_PIPELINE_SPEC.md`。字段定义：`DATA_DICTIONARY.md`；实际权限及缺口：`SOURCE_AUDIT.md`；处理决策：`CLEANING_DECISIONS.md`，均位于同一 docs 目录。配置为独立 `config/news_pipeline.json`；冻结的 `config/settings.json` 仅只读使用其 WRDS 用户名。
- 必须顺序：WRDS 权限/字段审计 → Stage 1 实体映射和 PIT 时间 → Stage 2 公司微观去重/相关性 → Stage 3 Macro/Industry/Firm 多层分类 → Stage 4 可追溯文本净化及数字/语义双通道 → Stage 5 信息密度代理/来源候选 → Event/Category/Company-Date 输出和 QC。各阶段保持行数、事件数、缺失、排除理由和来源字段 lineage；原始字段和文本仅在内存中保留。
- PIT 边界：研究期间 2010–2025；事件、首次公开、供应商可得、修订时间不互换。日期或时区、历史版本、链接公开时点不明则隔离；有效期不是 known-at。多证券映射显式保留，不取当前 Ticker 或第一条链接。每个历史收盘单独选择当时已知版本，盘后/周末及提前收市按真实 XNYS 日历处理；精确收盘时刻到达的消息保守地进入下次信号截点。跨公司传播必须有当时已知的历史边及事件方向证据，否则方向为 unknown，不自动复制同号情绪。
- `to_company_date_panel` 以完整历史成员×交易日为底表 LEFT JOIN 新闻。只有证明覆盖完整时才将无新闻记为 count=0、sentiment 缺失；订阅不可用、覆盖断层、映射不明与无新闻严格区分。限额样本不能证明 No-News。未经验证的供应商评分尺度保持原值，不生成猜测的标准化或方向。未来 1/5/21/63 日收益标签与当时特征分开。
- 正式数据审计/小样本入口：`python scripts/run_news_pipeline.py --smoke`；只读取配置窗口、每来源最多 20 条及受限相关文本前缀，不提供默认批量全文导出。重复运行生成新目录；`result/data_audit/news/latest_run.json` 指向最新审计。该目录保存 `source_coverage_by_year.csv`、`missingness_by_source.csv`、`mapping_coverage.csv`、`pit_availability_audit.csv`、`dedup_and_diffusion_audit.csv`、`layer_classification_audit.csv`、`text_template_audit.csv`、`cross_firm_edge_audit.csv`、`excluded_records_audit.csv`、`schema_manifest.json`、阶段统计及安全派生候选。逐年覆盖是每来源/年最多两条的真实存在性探测，不是完整计数、精确历史最早/最晚时点或逐公司完整覆盖；超时/无权限单独记录。不保存许可新闻原文或原始 CRSP 行情。
- 测试：`python -m unittest discover -s tests -p test_news_pipeline.py -v`；全项目已有回归：`python -m unittest discover -s tests -v`。合成测试不需要凭据；联网 smoke 与离线测试须分别报告。缺价、跨期收益、退市规则沿用现有验证，禁止为新闻特征填造零收益。
- **任何 News-Only / Combined 任务优先复用 data/ 中现有 WRDS News 模块；不得私自重新清洗或修改冻结 Price Benchmark；不得自动训练模型或回测。新增有损文本处理必须更新 CLEANING_DECISIONS.md 并附对照测试。** 不自动生成 Embeddings、搜索信号、优化权重或运行 Portfolio Backtest。来源无权限/历史时点不可验证时保留接口，报告 LIMITED/UNAVAILABLE，不以未说明的替代来源补齐。
- 上述扩展不改变 Frozen Price-Only Benchmark 小节的任何保护、参数、代码路径或结果复用规则。涉及共享代码的新功能必须用隔离适配器实现；不得改动或重跑该 Annual January-phase Intermediate 12–7 Long-Only 基准。


### WRDS News Field-Level PIT Repair v2

- 此节覆盖上节旧 smoke 限额：当前 `config/news_pipeline.json` 定向验证每来源最多 60 条、相关子记录最多 600 条、单条文本前缀最多 8192 字符；不是完整历史覆盖查询。Form4 数量未匹配证券类别及股份口径时不汇总，当前保守数值特征仅为已观察 P/S 交易数量。
- 生产来源使用 `data/news/pit.py::assess_row/attach_pit/fields_asof/project_tier/sec_availability`，分别审计 publication、vendor receipt/entry、content version、historical mapping、trading usable time、evidence level 和独立排除原因。`STRICT`、`CONSERVATIVE`、`EXPLORATORY` 不得混用；字段未知不自动删除整个事件，但验证过接收时钟也不等于验证过全部分析字段或历史实体/分区选择。
- `data/news/model.py::get_history_asof` 支持 `evidence_level` 和 `field_group`；STRICT/CONSERVATIVE 视图必须按字段白名单投影，不携带未知版本原文。保守延迟只写入 `trading_usable_time` 和 assumptions，不伪装成实际首次发布时间。
- `data/news/mapping.py::target_universe_links` 从真实 S&P 500 历史成员反向取得官方来源 ID，交集历史有效区间。`mapping_classification` 区分唯一、歧义、仅区间、未解析和宏观无需 PERMNO。唯一历史区间匹配不等于 STRICT 知晓时点；目标股票全体链接覆盖率与抽样记录成功率分别报告。CIQ NULL 起始日期不得擅自开为无限有效，不得使用当前 Ticker 补齐。
- `data/news/adapters.py::enrich_related` 接通真实 Transcript component、SEC 原始 accession 文本前缀和 Form4 交易记录；未知历史文本/数值版本仅供 EXPLORATORY，不能回填进历史面板。IBES `revdats/revtims` 是 REVIEW 而非修订时间。SEC 规则与联邦工作日、精确传播延迟及 WRDS 时钟保留证据必须分开；过度延迟场景不得称为严格历史交付。
- 默认价格初始化至少 18 个月，只读调用现有 CRSP 接口一次；实际有效观测不足保持缺失。`features.observed_price_context` 提供过去窗口波动率、收益财富段均线、异常收益/量，缺价和 Pn 不填零或拆分。仅正式研究日期输出派生特征。
- `features.event_candidates/tiered_company_features/tiered_category_features` 和 `audit.write_field_audit/write_field_source_addendum` 测量真实非空字段。`company_date_candidate_panel.csv` 是有值特征的稀疏主表；完整成员日期覆盖保存在 `company_date_coverage_panel.csv`，不得把空白行或价格值重复当成已生成新闻特征。未知覆盖不能标为 No-News；未知版本候选单独存 `exploratory_observed_features.csv` 且无历史可用时间。
- 运行入口仍为 `python scripts/run_news_pipeline.py --smoke`，独立配置仍为 `config/news_pipeline.json`；最新结果仍由 `result/data_audit/news/latest_run.json` 指向。新增测试 `tests/test_news_field_pit.py`，全套命令 `python -m unittest discover -s tests -v`。源码、规格、字典、决策在原有模块上增量扩展；额外来源证据索引为 `data/news/docs/PIT_EVIDENCE.md`，不是另一套 Pipeline 或另一份完整规格。
- 以上不授权重跑或修改 Frozen Price-Only Benchmark，也不授权模型训练、Embedding、参数优化或组合回测。STRICT 为零时报告具体阻塞字段和证据；不得通过时间填补、未知链接开放区间或降低版本要求制造合格率。

## Directional News-Only Research

- 用户已明确授权本轮 2010–2025 News-Only 研究；新增入口 `scripts/run_news_only_backtest.py`，独立配置 `config/news_only_backtest.json`。该授权不扩大到 Price+News、模型训练、参数优化或冻结 Price 基准重跑。
- 数据继续使用唯一 `data/news/` 管线：`adapters.WRDSAdapter.fetch_history` 为无抽样总量上限的流式历史接口；`history.extract_history/aggregate_ravenpack` 为分月安全派生缓存；`pipeline.NewsPipeline.prepare_research_batch` 复用既有字段 PIT；`mapping.map_aggregate_intervals` 只证明唯一有效区间身份，不升级 known-at。
- 正式方法在 `method/news_directional.py`、`method/news_only_evaluation.py`、`method/news_only_reporting.py`。研究定义及预先固定消融见 `research/news_only_directional_design.md`。测试在 `tests/test_news_directional.py` 和 `tests/test_news_only_integration.py`，默认离线，不使用凭据。
- 统一历史 S&P 500，21交易日方向窗口、前置且不重叠的252日新闻基准；符号保持的横截面 RMS，固定来源等权。缺少任一固定来源的合格覆盖时不计算 Composite，UNKNOWN 不补0；已测量的中性来源不产生正负方向。无新闻不做空，不足候选留现金。Long-only / Short-only / Long–Short 分开，最多每侧10只、10%或5%目标权重；Monthly主结果，Weekly/Quarterly/Annual固定敏感性，下一交易日收盘执行，原有成本和自然漂移机制复用。
- Version A 只消费获准的限制字段。Form4 P 同时涵盖公开和私下购买，且申报证券类别未匹配时，不把 P/A 自动升级为已核实的公开市场正面新闻。Version B 的归档 ESS 和 P/A 候选明确为 RETROSPECTIVE/EXPLORATORY，不得与 A 合并或声称无前视、可交易/OOS Alpha；卖出行为、新闻计数、宏观到达均不自动产生负方向。
- 结果唯一保存 `result/news_only/<run_id>/`；`--resume` 仅继续同一未完成运行，校验派生分块指纹及 SHA-256。不得以现有 smoke 上限代替历史提取，不保存许可全文或大规模原始行情。完整归档查询不等于完整实时新闻覆盖，不能据此制造 CONFIRMED_NO_NEWS。
- CRSP 用互不重叠的年度批次控制峰值内存，所有路径复用同一内存收益面板；该年度读取不改变冻结的 DataAccess、信号或引擎。SIC/市值只用于事后分组，不进入新闻信号。
- CRSP strict/scenario 状态与新闻 PIT 等级必须分别输出。MP暂估、Pn确认、退市三情景和真实执行价规则沿用原实现；未获支持的负现金融资或账务核对失败将受影响路径标为 incomplete。借券0/1/3%为假设费率，不能称历史实际报价或保证可借。完整期指标不能填入不完整路径。
- **Frozen Price-Only Benchmark 的全部保护继续有效：不修改、不重跑、不覆盖。** 每次报告实际测试、完整/不完整路径、数据限制与冻结文件哈希。未完成的真实提取或回测不能因单元测试通过而宣称完成；最终状态以该 run 的审计文件为准。

## Mandatory Delisting Policy — News-Driven Strategies

All News-Driven Momentum backtests must use Method A — Academic Return Ledger as the default delisting accounting policy.

This applies to News-Driven accounting only; it does not authorize changes to frozen Price-Only behavior, signals, source weights, ranking, scheduling or cost assumptions. Read `research/method_a_academic_return_ledger.md` before running a News strategy. Implementation: `method/delisting_accounting.py::DelistingAccountingPolicy`, `AcademicMissingReturnHandler`, `AcademicReturnLedger`, and `run_academic`; the existing News research entry `method/news_only_evaluation.py::execute_research` uses this policy. Archived-signal continuation is `method/news_method_a.py::recalculate`, invoked by `experiments/recalculate_news_method_a.py`. Tests: `tests/test_delisting_accounting.py`.

1. Always retain historically held securities through delisting. Index removal does not extinguish an existing economic position.
2. Use verified CRSP delisting-inclusive economic returns and avoid double-counting. CIZ inclusion must be checked; Legacy composition requires explicitly contiguous, nonoverlapping intervals that have not already been booked.
3. Distinguish delisting economic period, subsequent valuation date, data availability date and executable trading date. Preserve unknown availability as unknown; storage dates alone do not establish any of these other dates.
4. Never treat future OTC prices as earlier executable prices. A verified period-end economic mark does not establish public information availability or execution feasibility.
5. Do not delete delisted positions or silently fill missing returns with zero. Unsettled claims remain on the ledger as pending, explicitly unconfirmed valuations; ordinary MP/P1 processing and its action/execution audits remain unchanged.
6. Use actual CRSP outcomes before considering missing-return sensitivity scenarios. Known but temporally unresolved actual returns cannot be replaced with loss haircuts; only genuinely missing terminal outcomes may branch into separately labeled pre-existing scenarios.
7. Apply identical economic-return accounting rules to Long-Only, Short-Only and Long–Short. Apply returns to signed actual positions, maintain the same leg budgets, and never infer Long–Short performance by subtracting independent CAGRs.
8. Maintain portfolio cash/equity reconciliation and preserve genuine equity-depletion outcomes. No recapitalization, positive NAV floor or implicit increase of the opposite leg is permitted. Locked terminal claims reserve execution capital; distinguish original targets from partially filled orders.
9. Report economic returns separately from execution feasibility. Do not claim verified OTC trading, stock-borrow availability, settlement timing or data vintage when these are unknown. Cash/stock consideration requires verified terms and explicit inventory/cash reconciliation; unsupported terms remain unresolved.
10. Never alter frozen Price-Only strategies, their results or archived research. Preserve original News results and hashes; accounting repairs write to a distinct run directory and reuse cached signals. No automatic full news re-extraction or benchmark rerun.

A successful Method A economic ledger does not upgrade exploratory News PIT evidence to STRICT. Count the same security/interval as one market event even when many portfolio paths record its P&L. Unknown return intervals, corporate-action terms or unreconciled ledgers remain incomplete. Future `data/news/` strategy tasks must apply this section before execution.

### Event-Level News Diagnostics (no portfolio strategy)

Event studies reuse `data/news/event_diagnostics.py` with existing WRDS adapters, field PIT and historical links; labels/statistics live in `method/news_event_returns.py`, `method/news_event_statistics.py`, and `method/news_event_study.py`. Entry: `experiments/run_news_event_diagnostics.py`; config: `config/news_event_diagnostics.json`; specification/dictionary: `data/news/docs/EVENT_DIAGNOSTICS.md`; tests: `tests/test_news_event_diagnostics.py`. Outputs go to an independent `result/news_event_diagnostics/<run_id>/`.

Native IDs are event candidates, not proof of independent economic shocks. Do not infer fact clusters, material updates, narrative conflicts or No-News from aggregate counts. Preserve initial as-of counts separately from final audit counts; never use future CAR to label initial direction. A projects admitted fields only; B remains retrospective. MP/P1 complete intervals may support economic HPR but not fabricated daily CAR. Future labels require a valid next-close entry and matured observation window. This extension authorizes no strategy optimization, frozen Price rerun or overwrite of original News/Method A results.

Event-study precision/validation additions: `data/news/event_date_repair.py` keeps DATE-only evidence separate from timestamps and revalidates official membership/mapping; first public announcement time remains unknown when only vendor receipt/header creation is known. It reuses derived return labels and only supplements missing identity/time evidence. `method/news_event_curves.py` reuses cached one-session returns before querying missing stock/date pairs and produces 69-day curves; verified economic holding returns are reported separately when a daily CAR path is unobservable. Superseded intermediate cache parts must stay outside the active Parquet dataset directories. `--analysis-only` reuses completed caches; failed source blocks must not be presented as a full historical run. Preserve original News, Method A and frozen Price files.

Event-study recovery: `data/news/event_source_repair.py` retries failed CIQ metadata blocks and resumes failed RavenPack quarters only after bounded group counts certify the completed prefix. It reuses saved labels by exact PERMNO/reaction-day; genuinely absent keys use `method/news_event_returns.py::focused_context` and explicit `data/news/event_diagnostics.py::read_label_prices` fields, with overlap reconciliation. Uncertifiable partial-quarter boundaries remain incomplete rather than guessing coverage. `data/news/event_validation.py` requires the complete source/year matrix, paired native keys, exact hash-partitioned ID uniqueness, and unchanged protected archives. Daily-curve cache reuse checks its dataset signature and restores measured 69-day figures, never substitutes endpoint interpolation. ESS evidence corrections must agree in both paired tables and must not change physical return labels.

Event-study cash boundary: a verified economic terminal value does not verify executable liquidation or cash receipt. `data/news/event_date_repair.py::annotate_terminal_cash_assumptions` labels modeled continuation; primary event statistics and curves mask post-terminal cash-assumption windows, while `terminal_cash_continuation_sensitivity.csv` retains modeled wealth and known losses separately. This is isolated event-label inference and does not change the frozen benchmark or any existing Method A portfolio ledger.

Interrupted event-study recovery may use `--analysis-only --interrupted-log <log>` only after paired-ID and commit-following quarterly trace counts agree; lost counters stay unknown, not zero. Clustered statistics may partition existing version/split cells to bound memory, but must preserve their estimator and global FDR family; the equivalence test is mandatory. Resource limits are computational settings, not strategy parameters.

## News Impact Learning v1.1 (event-driven ML research)

- Pre-registered specification: `research/NEWS_IMPACT_ML_SPEC.md` (v1.1). Do not edit it after results exist; register a new version and log the reason in `experiments/registry.jsonl`.
- Entry: `python experiments/run_news_impact.py --stage A --card config/news_impact/<exp_id>.yaml`; experiment cards live in `config/news_impact/` and are committed before each run. The registry is append-only: one line per run, including failed or interrupted runs.
- Modules: `data/news/impact_sources.py` (catalog-validated WRDS reads), `data/news/macro_calendar.py` (official FOMC/BLS calendar, ALFRED-verified), `method/news_impact_events.py` (timing, day0/tau/execution, C1/C2/C3, clusters, consensus/SUE), `method/news_impact_governance.py` (protected hashes, registry). Tests: `tests/test_news_impact.py`.
- Static calendar: `data/metadata/macro_calendar.csv` plus provenance JSON and `bls_empsit_archive_links.csv`; rebuild only with `--build-macro-calendar`.
- Outputs: `result/news_impact/<exp_id>_<UTC stamp>/`. Each stage stops at its gate and waits for user confirmation. Stage A authorizes no labels, features, models or portfolios. Protected files listed in the governance module are hashed before and after every run and must stay unchanged.
- v1.2 (registered before any label computation): `research/NEWS_IMPACT_ML_SPEC.md` carries revisions R1–R8 at the top; the v1.1 text is kept verbatim in `research/NEWS_IMPACT_ML_SPEC_v1.1.md`. Stage B: `python experiments/run_news_impact.py --stage B --card config/news_impact/NI-B-001.yaml` (`experiments/news_impact_stage_b.py`, `method/news_impact_features.py`, `method/news_impact_audits.py`, tests in `tests/test_news_impact_features.py`). Stage B reuses `EventReturnContext` read-only for Method A returns and the existing RavenPack archive via DuckDB; the X exclusion list is fixed by category name in `config/news_impact/rp_x_exclusions.yaml`; Treasury yields come from the static FRED file `data/metadata/fred_treasury_yields.csv`. Stage B computes no feature-label association (R7) and trains nothing.
- Stage C: `python experiments/run_news_impact.py --stage C --card config/news_impact/NI-C-001.yaml` (`experiments/news_impact_stage_c.py`, `method/news_impact_models.py`, `method/news_impact_evaluation.py`, tests in `tests/test_news_impact_models.py`). All tests are pre-registered in `config/news_impact/NI-C-001_prespecified_tests.json`; nothing is tuned on 2020–2025. The `smoke_label_noise_seed` option exists only for code checks and replaces every label with noise before fitting. Stage D (portfolio) runs only if promotion criteria 1–4 hold or the user approves explicitly.
- v1.3 (exploratory, registered after the v1.2 Stage C results; `results_seen_before_design=true`): the v1.2 label and residual features subtracted the ex-ante market-model alpha, a tau-known extrapolation term. V1/V2 use the residual r − β·r_m (`method/news_impact_features.py::alpha_for_residual`, `recompute_residual_block`; `subtract_alpha=True` keeps v1.2 behavior). Stage B' reruns only those columns from the NI-B-001 panels and first must reproduce NI-B-001 exactly: `python experiments/run_news_impact.py --stage B --card config/news_impact/NI-B-004.yaml` (card `mode: residual_recompute`; NI-B-002 and NI-B-003 failed in the reproduction step before computing anything). Stage C': `--stage C --card config/news_impact/NI-C-003.yaml` adds C-S0 (state-only LightGBM), ISO-week-demeaned monthly pooled IC with a shuffle validity check that stops the run before any model result (V4), and the V5 promotion criteria in `config/news_impact/NI-C-003_prespecified_tests.json`. V6 pre-commitment: not passed → archive the line, no v1.4 on 2020–2025; passed → no Stage D, register an out-of-time confirmation sample first. v1.3 authorizes no Stage D.
- v1.3.1 Stage D (exploratory, user-approved; approval recorded in `experiments/registry.jsonl` as `record_type=approval`): `python experiments/run_news_impact.py --stage D --card config/news_impact/NI-D-001.yaml` (`experiments/news_impact_stage_d.py`, `method/news_impact_portfolio.py`, tests `tests/test_news_impact_portfolio.py`). Uses only saved NI-C-003 predictions (reloaded models must reproduce them), an independent event-book ledger with daily cash/NAV reconciliation over Method A `EventReturnContext` returns (stale sessions pending, verified interval booked once, terminal values locked as unsettled claims, unresolved intervals -> strict_incomplete). Portfolio trials are counted separately (`portfolio_trials_in_run`). Results never change the V5 verdict or the V6 archive decision.
