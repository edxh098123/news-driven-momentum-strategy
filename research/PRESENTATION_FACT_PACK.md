# 项目汇报事实包（只读整理）

> 整理日期 2026-12-03，整理时 HEAD 为 `3fe7a46`。只读检索：未重跑任何回测，未访问 WRDS，未修改任何已有文件。
>
> **规则**
> - 每个数字后附来源：`文件:行号`、`结果文件 → 字段`或提交号。
> - 标“派生”的数字由已保存输出计算，计算方式写在旁边，派生表在 `result/presentation_data/`，见 K 节。
> - “未找到”表示仓库内没有对应证据。
> - **不一致**：文档与代码或结果不一致时两者并列。
> - 路径简写：`FZ/` = `result/experiments/intermediate_beta_neutral/`；`NO/` = `result/news_only/run_1794547316521639000/`；`MA/` = `result/news_only/method_a_1794800827439189000/`；`EV/` = `result/news_event_diagnostics/run_20261116_event_study/`；`PD/` = `result/presentation_data/`。

---

## A. 项目时间线

Git 共 42 个提交（`git log`）。2026-11-21 之前只有 3 个提交，早期阶段的时间只能取自 `logs/` 的日志文件名和日志内容。

| 阶段 | 时间 | 证据 |
|---|---|---|
| 数据源筛选（WRDS 目录与字段探查） | 2026-11-10 17:02–17:15 | `logs/discovery.txt`（1,425 行）、`logs/table_fields.txt`、`logs/collection.log`（17:05–17:15，旧版本地 `data/raw/crsp/daily_2010.parquet`） |
| 价格动量 | 2026-11-11 22:11 至 11-12 18:58 | `logs/experiment_*`、`price_signal_comparison_20261111_233444.log`、`kalman_price_momentum_20261111_235636.log`、`monthly_long_only_20261112_001543.log`、`frequency_20261112_00*.log`、`intermediate_history_*`、`short_diagnostics_*`、`beta_neutral_*`、`asymmetric_short_*`。代码与结果在 `2f284d4`（2026-11-12）和 `74ce896`（2026-11-21）入库 |
| 冻结基准运行 | 2026-11-12 17:40–17:52 | `logs/beta_neutral_20261112_17*.log`；`research/PRICE_STRATEGY_INVENTORY.md:128` |
| 新闻清洗流程（五阶段 + 字段级 PIT） | 2026-11-12 20:53–23:38 | `logs/news_pipeline_20261112_2*.log`、`logs/news_field_pit_20261112_2*.log`；入库 `74ce896` |
| News-Only V1 | 2026-11-13 00:21–02:01；Method A 账务重算 2026-11-15 23:12–23:16 | `logs/news_only_run_1794547316521639000.log`；`logs/news_method_a_1794800827439189000.log`；入库 `74ce896` |
| 事件级诊断 | 2026-11-16 02:15 至 11-17 16:59 | `logs/news_event_smoke.log`、`news_event_full.log`、`news_event_artifacts_final.log`；入库 `74ce896` |
| News Impact 阶段 A | 2026-11-21 | `010a923`（v1.1 规格与阶段 A）、`7b5d66a`、`d200606` |
| News Impact 阶段 B | 2026-11-21 | `aff4dc4`（v1.2，R1–R8）、`89ba28e` |
| News Impact 阶段 C | 2026-11-21 至 11-22 | `823926d`、`3aff0b8`、`68b39ed`（NI-C-002 与 α 诊断）、`9a86fde`（v1.3）、`d4e4905`、`e699e26`、`8bece2b`、`f52753e`、`f1d3921`、`cf3ddf7`（NI-C-003） |
| News Impact 阶段 D | 2026-11-22 | `a0a8cc5`（v1.3.1 与批准）、`fb988fe`、`d7882e3`、`afc36a8`、`810e4b4`、`c6e8254`；最终说明草稿 `e559a07` |
| Latency LT-001 | 2026-11-22 | `d0d2c6c`（规格 v1.0 与 518 个预设单元格）、`371ac76`、`c555847`、`0df3c22` |
| Price 审计 | 2026-12-02 | `ad90c74`、`a40b5f5` |
| PX-001 / PX-002 | 2026-12-02 至 12-03 | `293fce7`（v1.0）、`f952b1c`、`d6b5b17`、`1769293`、`a996853`、`f8d3469`、`72beefd`、`884fd00`（第二步）、`52b604d`（v1.1、PX-002、1995–2009 授权）、`5192e7f`、`3fe7a46`（两次运行结果） |

注：登记表时间戳为 UTC，例如 PX-S4 为 `20261204T023319Z`；Git 显示本地时间 2026-12-03。

---

## B. 数据与基础设施

### B.1 实际使用的 WRDS 表

**价格与基准**

| 库名.表名 | 代码位置 | 已验证覆盖 | 关键字段 |
|---|---|---|---|
| `crsp_a_indexes.dsp500list_v2` | `data/collect.py:21` | 成员起始最早 1925-12-31；1993-01-01 有 500 个成员（`result/price/PX-S4_20261204T023319Z/coverage.json` → `membership`） | permno, mbrstartdt, mbrenddt |
| `crsp.dsf_v2` | `data/collect.py:38` | 1991-06-03 至 2009-12-31 共 3,103,170 行、979 个 PERMNO（PX-S4 `coverage.json` → `crsp_daily`）；最晚到 2025-12-31（`result/news_impact/NI-B-001_20261122T025023Z/stage_b_report.md:119`） | dlycaldt, dlyprc, dlyret, dlyretx, dlydelflg, tradingstatusflg, dlyretmissflg, dlyretdurflg, dlyprevdt, dlycap, dlyvol |
| `crsp.stkdelists`（CIZ） | `data/collect.py:43` | 1993–2009 窗口 385 行，其中 384 行有 delret（PX-S4 `coverage.json`） | delistingdt, delret, delretmisstype |
| `crsp.dsedelist`（Legacy） | `experiments/px_v11.py:51` | 986 行，全部有代码，581 行有 dlret（同上） | dlstcd, dlret |
| `crsp.stksecurityinfohist` | `experiments/px_v11.py:52` | 8,861 行，全部有 SIC（同上） | primaryexch, siccd |
| `crsp.stocknames_v2` | `data/collect.py:25` | 未单独审计 | cusip, namedt, nameenddt |
| `comp.idx_daily`（gvkeyx 000003） | `data/collect.py:45` | 从 1991-06-03 起，0 个缺失交易日（PX-S4 `coverage.json` → `sp500_tr`） | prccddiv（含股息 S&P 500） |
| `ff.factors_daily` | `data/collect.py:47`；`experiments/px_v11.py:49` | 从 1991-06-03 起，mktrf/smb/hml/umd/rf 均无缺失（PX-S4 `coverage.json`） | mktrf, smb, hml, umd, rf |
| `crsp_a_ccm.ccmxpf_lnkhist`、`comp.co_hgic` | `experiments/px_v11.py:54`、`:59` | PIT GICS 从 1999-06-30 起（PX-S4 `coverage.json` → `gics`） | gvkey, lpermno, gind, ggroup, gsector |

**新闻、披露与分析师来源**

| 库名.表名 | 代码位置 | 已验证覆盖 | 关键字段 |
|---|---|---|---|
| `ravenpack_dj.rpa_djpr_equities_{year}`、`rpa_djpr_global_macro_{year}` | `data/news/sources.py:18`、`:20`；`data/collect.py:50` | 归档最早 2010-01-01 00:07:05，最晚 2025-12-31 18:49:32 ET（`NI-B-001/stage_b_report.md:130-133`） | timestamp_utc, rp_story_id, rp_entity_id, relevance, event_sentiment_score, event_similarity_days, category |
| `ravenpack_common.wrds_rpa_company_mappings_hist` | `data/collect.py:32` | 未单独审计 | rp_entity_id, cusip, range_start, range_end |
| `ciq_keydev.wrds_keydev` | `data/news/sources.py:22` | 见 B.2 | keydevid, companyid, announceddateutc, entereddateutc |
| `ciq_transcripts.wrds_transcript_detail` | `data/news/sources.py:28` | 见 B.2 | transcriptid, transcriptcreationdate_utc |
| `wrdssec_all.wrds_forms` | `data/news/sources.py:33` | 见 B.2 | accession, cik, secadate, secatime |
| `wrdssec_insiders.document_info` | `data/news/sources.py:36` | **2024 与 2025 年选中记录为 0**（`NO/validation/all_firm_source_mapping_rates.csv`，sec_insiders 2024/2025 行） | accession, issuercik |
| `ibes.detu_epsus` | `data/news/sources.py:39` | 见 B.2 | value, actdats, acttims, anndats |

**News Impact 与 Latency 额外读取**（各 run 的 `schema_audit.csv`）：`ibes.actu_epsus`、`ibes.det_guidance`、`ibes.act_xepsus`、`ibes.det_xepsus`、`comp.fundq`、`wrdssec_all.items8k`、`wrdssec_all.items8k_list`、`wrdssec_common.wciklink_gvkey`、`wrdsapps_link_crsp_ibes.ibcrsphist`、`frb.rates_daily`。
- `frb.rates_daily` 只更新到 2025-02-13，DGS2/DGS10 改用静态 FRED 文件（`research/NEWS_IMPACT_ML_SPEC.md` v1.2 登记块“数据来源补充”；`NI-B-001/stage_b_report.md:139-143`）。

**仅设计、未取得**：`factset_revere_supply_chain.wrds_relationship`（`data/news/sources.py:45`）。字段级 PIT 审计中 `cross_firm_edge_audit.csv` 为 0 行（`result/data_audit/news/field_pit_1794544687716277000/cross_firm_edge_audit.csv`）。

### B.2 股票池与 PERMNO 映射

- **股票池**：CRSP 历史 S&P 500 成员 `dsp500list_v2`，按调仓日判断成员资格；价格面板包含曾为成员的全部 PERMNO（`data/collect.py:21`、`:38`；`research/PRICE_STRATEGY_INVENTORY.md:78`）。
- **映射规则**：
  - RavenPack 用历史 CUSIP × CRSP stocknames × 成员区间求交（`data/news/mapping.py:9` `ravenpack_links`；`data/news/docs/WRDS_NEWS_PIPELINE_SPEC.md:123`）；
  - CIQ、SEC、I/B/E/S 用官方链接（`mapping.py:107` `official_entity_links`、`:146` `target_universe_links`）；
  - 不使用当前 Ticker；多证券歧义整体保留或排除，不取第一条；只有有效区间时标 `historical_interval_only`（`WRDS_NEWS_PIPELINE_SPEC.md:123`）。
- **唯一映射成功率**：2010–2025 研究期，条件映射率，即“选中记录中的唯一映射比例”，不是全股票池覆盖率。

| 来源 | 选定归档记录 | 唯一历史区间匹配 | 歧义 | 未映射 | 条件成功率 |
|---|---:|---:|---:|---:|---:|
| ciq_keydev | 83,861 | 83,270 | 0 | 591 | 99.30% |
| ciq_transcripts | 19,986 | 19,944 | 0 | 42 | 99.79% |
| ibes | 5,982,708 | 5,965,971 | 0 | 16,737 | 99.72% |
| ravenpack | 39,118,395 | 38,249,873 | 779,907 | 88,615 | 97.78% |
| sec | 117,600 | 115,480 | 1,690 | 430 | 98.20% |
| sec_insiders | 538,357 | 531,448 | 4,057 | 2,852 | 98.72% |

来源：`research/news_only_directional_results.md:77-84`；逐年在 `NO/validation/all_firm_source_mapping_rates.csv`。

- **目标股票全体链接覆盖**（504 个目标 PERMNO，smoke 审计）：RavenPack 484、CIQ 46、SEC 502、I/B/E/S 501（`data/news/docs/SOURCE_AUDIT.md:25-34`）。CIQ 偏低的原因是官方链接起止日期为 NULL 时不自动开放（同文件 `:39`）。
- **News Impact 中的映射**：
  - 8-K 成员事件中 2.22%（1,536 个）因同一 CIK 对应两个 S&P 500 股票类别而排除；
  - I/B/E/S 成员事件链接失败 35 个（0.16%）。
  - 来源：`NI-B-001/stage_b_report.md:10-20`、`:387`。

### B.3 PIT 规则

- **MarketClock**（`data/news/timestamps.py:6-29`）：
  - 用实际 XNYS 开收盘时刻和半日市，不写死收盘小时或夏令时偏移（第 1 行注释）；
  - 收盘时刻或之后到达的消息归入下一信号交易日（`:25`，`searchsorted(side='right')`，注释 “At-close arrivals conservatively use next signal”）；
  - 最早执行为信号收盘后的下一交易日（`WRDS_NEWS_PIPELINE_SPEC.md:125`）。
- **执行价格与延迟**：

| 项目 | 规则 | 来源 |
|---|---|---|
| Price | 调仓日收盘后形成信号，下一交易日收盘执行，单边 10 bps，按实际成交金额计费 | `AGENTS.md:72`；`method/engine.py:19` |
| News-Only | 21 日窗口截至形成日收盘，下一交易日收盘执行 | `AGENTS.md:112` |
| News Impact | τ = day0+1 收盘；执行于 day0+2 收盘；8-K 在 16:00 ET 及之后接收的归下一交易日（R8） | `research/NEWS_IMPACT_FINAL_NOTE.md:17`、`:23`；`research/NEWS_IMPACT_ML_SPEC.md` v1.2 R8 |
| Latency | 入场日开盘或收盘拆分 | `result/latency/LT-001_20261122T171130Z/latency_report.md` 第 1 节 |

- **SEC**：保守的“传播日 / 下一 XNYS 开盘”规则，精确公开时点未认证（`SOURCE_AUDIT.md:40`）。
- **IBES**：`revdats/revtims` 是 REVIEW 而非修订时间（`AGENTS.md` WRDS News Field-Level PIT Repair v2 节）。

### B.4 五阶段清洗流程

**两条运行路径**
- 完整五阶段由 `NewsPipeline.run` 执行（`data/news/pipeline.py:30`、`:93-96`）。实际只在 smoke 样本上运行过：每来源 60 条，7 个来源（`result/data_audit/news/field_pit_1794544687716277000/stage_counts.csv`）。
- 全历史研究走 `prepare_research_batch`，只做映射与 PIT（`map_events` + `attach_pit`）；跨批次转载和更新不做文本比较（`data/news/pipeline.py:21-28`）。

| 阶段 | 已实现（代码） | 仅设计或未运行于全历史 |
|---|---|---|
| 1 实体映射与 PIT | `mapping.py:9`、`:25`、`:107`、`:146`、`:204`；`timestamps.py:6`；`pit.py`（`assess_row`、`attach_pit`）。全历史已执行（经 `prepare_research_batch`） | 映射公开时点（known-at）未认证，所有来源 `known_at_certified=False`（`all_firm_source_mapping_rates.csv`） |
| 2 微观去重与相关性 | `cleaning.py:19` `dedup_relevance`（精确哈希去重，≥0.90 相似度标为候选） | 全历史未做文本相似度去重（`pipeline.py:24-26`）；smoke 中 `technical_duplicates_audit.csv` 为 0 行 |
| 3 宏观 / 行业 / 公司分层 | `cleaning.py:63` `layer_classification`；8 类 economic themes（`WRDS_NEWS_PIPELINE_SPEC.md:135`）；`mapping.py:78` `cross_firm_edges` | 跨公司边：供应链来源未取得，`cross_firm_edge_audit.csv` 0 行；分层为词典候选标签，未验证 |
| 4 文本净化与数字 / 语义双通道 | `cleaning.py:78` `purify_text`、`:98` `text_branches` | 不运行 FinBERT、LLM 或 Embedding（`WRDS_NEWS_PIPELINE_SPEC.md:145`）；文本历史版本未认证，只能作 EXPLORATORY |
| 5 信息密度与来源候选 | `cleaning.py:116` `information_features` | `independent_fact_count` 为 unknown；连续 novelty 在供应商刻度验证前保持缺失（`WRDS_NEWS_PIPELINE_SPEC.md:149`） |

### B.5 特征矩阵

- **“8 个特征组”：未找到明确定义。** 仓库中最接近的两处：
  - 第 3 阶段的 8 类 economic themes：operations；macro/policy；earnings/management communication/expectations；management/insider activity；capital structure；M&A/restructuring；legal/regulatory/audit/governance；analyst/media/rumor（`WRDS_NEWS_PIPELINE_SPEC.md:135`）；
  - 字段级 PIT 的 9 个字段组：receipt clock、event metadata、mapping、sentiment、relevance、novelty、event type、numerical、semantic（`WRDS_NEWS_PIPELINE_SPEC.md:11`）。
- **已计算、但未进入任何模型或组合**：8 类 economic themes；文本 novelty；information density；diffusion；source credibility；Macro/Industry/Firm 层级标签。依据：`research/NEWS_IMPACT_ML_SPEC.md:337-348` 第 11.2 节明确列为“不在 v1.1 使用”。
- **进入过组合或模型的特征**：

| 研究 | 进入的特征 | 来源 |
|---|---|---|
| News-Only V1 Version B | RavenPack ESS 符号计数，Form4 P/A 计数 | `method/news_directional.py:27-37` |
| News-Only V1 Version A | 无：Form4 方向被置零（`:36`），所有路径为现金 | 同上 |
| News Impact C 模型 | 基本面惊喜、市场隐含冲击、个股响应画像、事前状态、RavenPack X 向量（relevance ≥ 90，排除价格报道和财报 / 8-K 类别）、宏观暴露 | `research/NEWS_IMPACT_FINAL_NOTE.md:22`；`config/news_impact/rp_x_exclusions.yaml` |

- **414 与 181 的来源**：
  - 414 = smoke 字段级 PIT 运行的 `event_level_candidate_features.csv` **行数**（414 行 × 45 列）；
  - 181 = `company_date_candidate_panel.csv` **行数**（181 行 × 36 列）；
  - 两个文件均在 `result/data_audit/news/field_pit_1794544687716277000/`，样本为每来源 60 条。另有 `company_date_coverage_panel.csv` 181,098 行。
  - **不一致（口径）**：如果草稿写的是“414 项元数据特征、181 项公司日特征”，仓库中二者都是**记录行数**而不是特征个数，且来自 smoke 样本。

### B.6 处理规模

| 数字 | 内容 | 来源 |
|---|---|---|
| 约 4.03 亿 | 七个来源累计归档观察（含预热），不是 4.03 亿篇独立文章 | `research/news_only_directional_results.md:73` |
| 1,470 | 来源/月分块全部完成，含 2008 年下半年至 2009 年预热 | 同上 `:7`；`AGENTS.md`（Event-level 节）；`NO/extraction_progress.csv` |
| 39,118,395 | RavenPack 研究期物理观察 | 同上 `:73`；`EV/RESEARCH_REPORT.md:5`；`EV/original_ess_census.csv` 中 physical_rows 合计（派生：16 年相加，与 39,118,395 一致） |
| 30,583,429（78.18%） | 其中 ESS 缺失 | 同上；`EV/original_ess_census.csv` 中 missing_event_sentiment_score 合计（派生核对一致） |
| 1,902 次 SQL，4,156.55 秒 | 主流程调用次数与用时；另有 18 个年度价格批次共 2,566,576 行 | `research/news_only_directional_results.md:86` |
| 714,776 | 四个元数据来源、64 个来源/年的有值元数据聚合行 | 同上 `:75` |
| 44,949,960 / 829 | 事件诊断的原生事件候选数 / PERMNO 数 | 见 F.1 |

---

## C. 价格动量探索

### C.1 10 种信号的定义

月末标记取项目交易日历的“已完成月末”。所有信号都要求窗口内每个日收益存在。

| 信号 | 定义 | 来源 |
|---|---|---|
| 12–1 | 月末标记 −14（不含）到 −2（含）之间的 **12 个完整月**日总收益复利 | `research/monthly_long_only_comparison.md:5`；`method/monthly_long_only.py`（`momentum_12_1`） |
| 12–2 | 标记 −13 到 −2，**11 个月** | 同上；`method/signals.py`（`price_signal`） |
| 12–7（Intermediate） | 标记 −13 到 −7，6 个月（Novy-Marx 2012） | `research/price_signal_definitions.md:6`；`method/price_variants.py:42-47` |
| Residual | 月度超额收益对截距与 FF 市场、SMB、HML 回归；用前 36 个完整月滚动估计、一步样本外残差；取最近月之前的 11 个滞后残差之和，除以其样本标准差（Blitz–Huij–Martens 2011）。因子月份额外滞后一个月 | `research/price_signal_definitions.md:5` |
| Continuous（Frog in the Pan） | 11 个月 PRET；ID = sign(PRET) × (负收益日占比 − 正收益日占比)；按 PRET 分五组，在赢家组选 ID 最低的 10 只（Long-Only 用法） | `research/price_signal_definitions.md:7`；`research/monthly_long_only_comparison.md:7` |
| Kalman 版本（12–1、12–2、12–7） | 月度对数总收益；以前 24 个连续有效月的均值初始化状态，样本方差同时初始化 R 与 P（R ≥ 1e−12）；phi = 0.95，Q = 0.05R，R 固定；缺失月只预测不更新；窗口内滤波趋势求和后取 expm1 | `research/kalman_price_momentum.md:5-7`；`research/monthly_long_only_comparison.md:9` |
| Kalman Residual | 先滤波月度对数收益，expm1 后再套用 36 个月 FF3 残差流程（实验性扩展，非原论文） | `research/monthly_long_only_comparison.md:7` |
| Kalman Continuous | PRET 用滤波趋势之和；ID 用 11 个滤波月度趋势的符号，而非日度符号（实验性扩展） | 同上 |

### C.2 10 种策略，2021–2025，Top 10，Long-Only，月度调仓

**口径**
- 2020-12-31 形成信号，2021 年首个交易日收盘建仓；严格路径，10 种全部 complete。
- 来源：`result/experiments/monthly_long_only_comparison/run_1794460543886121000/five_year_comparison.csv`，字段 cumulative_return、sharpe、max_drawdown、beta。
- CAGR 为**派生**：(1 + cumulative_return)^(1/4.9994) − 1，年数 = (2025-12-31 − 2020-12-31) / 365.2425。存储的 `annualized_return` 是 252 日年化，不是日历 CAGR。

| 信号 | 累计净收益 | CAGR（派生） | Sharpe | 最大回撤 | Beta | 换手合计 |
|---|---:|---:|---:|---:|---:|---:|
| 12–1 | 147.82% | 19.90% | 0.621 | −34.28% | 1.34 | 39.9 |
| 12–2 | 117.49% | 16.81% | 0.543 | −33.09% | 1.33 | 44.0 |
| 12–7 Intermediate | **178.81%** | 22.76% | **0.711** | −30.64% | 1.36 | 56.8 |
| Residual | 71.87% | 11.44% | 0.464 | −20.77% | 0.95 | 54.6 |
| Continuous | 80.87% | 12.59% | 0.540 | −24.66% | 0.86 | 51.2 |
| Kalman 12–1 | 144.54% | 19.59% | 0.612 | −32.08% | 1.38 | 23.0 |
| Kalman 12–2 | 158.65% | 20.94% | 0.646 | −30.25% | 1.39 | 22.9 |
| Kalman 12–7 | 150.28% | 20.14% | 0.639 | −34.17% | 1.40 | 27.3 |
| Kalman Residual | 85.07% | 13.10% | 0.538 | −21.75% | 0.89 | 40.3 |
| Kalman Continuous | 83.40% | 12.90% | 0.515 | −27.85% | 0.95 | 27.5 |
| S&P 500 TR | 96.16% | 14.43% | 0.689 | −24.49% | 1.00 | — |

- 导出：`PD/C_price_10_signals_2021_2025.csv`。
- **注意**：同名顶层目录 `result/experiments/monthly_long_only_comparison/five_year_comparison.csv` 是作废初版。初始信号晚了一个月，2021 年 1 月空仓（`PRELIMINARY_INVALID.txt`），数字偏低，例如 Intermediate 为 158.58%。该列一并导出为 `preliminary_invalid_cumulative_return`，**不得引用**。

### C.3 组合构建各维度

| 维度 | 结果 | 结果文件 |
|---|---|---|
| Top 50 vs Top 10 | **未找到**：只运行过 Top 10；`research/strategy_design.md:43` 计划的 Top 20/50 和 `notes1.md:50` 的 Top 20 均未运行 | `research/PRICE_STRATEGY_INVENTORY.md:132` |
| 原始 12–2 每周多空 Top/Bottom 10（2021–2025） | 严格路径不完整（SBNY）；严格部分路径累计 −16.15%、Sharpe −0.34、Beta −0.14；−30% 情景累计 −18.51% | `result/experiments/2021_2025/`；`PRICE_STRATEGY_INVENTORY.md:121` |
| Long / Short / Long-Short（2010–2025，空头诊断 A/B/C，月度） | A（Bottom 10 个股空头）在 2023-03-10 不完整，借券 1% 时部分路径累计 −42.92%；B（−50% 指数空头）+0.62%、MDD −28.53%；C（低上行 Beta 空头）+23.17%、MDD −52.13% | `result/experiments/short_side_diagnostics/run_1794521079956077000/`；`research/short_side_diagnostics.md:19-23` |
| Monthly vs Annual（2010–2025 连续路径，Long-Only） | Monthly 累计 +637.59%、CAGR 13.30%、Sharpe 0.546、Beta 1.25；Annual（冻结）+1,075.69%、16.66%、0.661、1.21 | `FZ/portfolio_metrics.csv`（monthly_long / annual_long，carry 0，strict，2010_2025） |
| Monthly vs Annual（2010–2020 独立运行） | Monthly +147.14%；Annual +214.23%（较早的缺失处理代码，见 D.1） | `result/experiments/intermediate_long_history/`；`PRICE_STRATEGY_INVENTORY.md:127` |
| 年度调仓月份敏感性（phase 1/4/7/10） | **结果文件未找到**。日志显示 30 个相位配置跑完；只有文字结论“Annual 对具体调仓月份存在敏感性”（`notes1.md:7`） | `PRICE_STRATEGY_INVENTORY.md:126`、`:160-165` |
| 指数对冲（carry 1%） | 月度对冲累计 −51.89%、CAGR −4.47%、Beta 0.027；年度多头加月度对冲 −7.13%、CAGR −0.46%；carry 0/1/2/5% 下年度对冲 CAGR 为 +0.71/−0.46/−1.63/−5.06% | `FZ/portfolio_metrics.csv`；`research/intermediate_beta_neutral.md:17`、`:25` |
| 15% 波动率目标（2010–2020） | 年度 vol15 +129.63%（满仓 +214.23%）；月度 vol15 +46.44%（满仓 +147.14%） | `PRICE_STRATEGY_INVENTORY.md:127` |
| 空头诊断：Bottom 10 未来收益 | 21/63/126 日平均 CAPM 残差 −0.14%/−1.40%/−3.75%；同期平均总收益 +1.41%/+3.53%/+5.93% | `short_side_diagnostics/run_1794521079956077000/short_forecasting_diagnostics.csv`（side = bottom10，mean_future_residual / mean_future_return） |
| 空头诊断：反弹比例（正残差 > 20%） | Bottom 10：21 日 5.33%、63 日 12.78%、126 日 17.56%；Top 10：21 日 2.52%。按上行 Beta 三分组的 63 日：低 9.81%（残差均值 −0.32%），高 11.95%（−2.16%） | 同上 → `positive_residual_over_20pct_rate`；`rebound_by_upside_beta.csv` |
| 动态 Beta 中性（B1） | 实现 Beta 0.124 → 0.005，累计收益 +0.62% → −35.06% | `result/experiments/asymmetric_short_forecasting/portfolio_metrics.csv`；`notes2.md:9`；`PRICE_STRATEGY_INVENTORY.md:203-218` |

### C.4 试验数与缺失结果

- **2021–2025 窗口约 88 个配置**：#1 共 1 个，#3 新增 3，#4 新增 2，#5 共 10，#6 新增 72。
- **2010–2025 窗口约 35 个配置**。
- **合计约 130–160 个**，按脚本循环加日志计数估计。
- 来源：`research/PRICE_STRATEGY_INVENTORY.md:134-139`。
- **结果文件缺失**（只有日志与文档）：
  - #2：2015–2016 与 2023–2024 时期；
  - #3：四信号每周多空对比；
  - #4：每周多空 Kalman；
  - #6：频率与年度相位，82 个配置。
  - 来源：`PRICE_STRATEGY_INVENTORY.md:141`、`:253`。

---

## D. 冻结 Price 基准

### D.1 定义与调仓时点依据

- **规格**：Intermediate 12–7；PIT S&P 500 成员；Top 10 等权，每只 10%，100% 多头；10 bps 单边；2010-01-01 至 2025-12-31 连续路径；2008-12-31 开始模拟，2009 年持仓带入 2010 年。
  - 来源：`AGENTS.md:72`；`experiments/intermediate_beta_neutral.py:21`、`:82`、`:84`；逐项见 `research/PRICE_STRATEGY_INVENTORY.md:74-90`（预热与首个调仓日 2008-12-31 见 `:77`）。
- **形成月与执行月**：12 月最后一个交易日收盘后形成信号（`forms[forms.month==12]`，`experiments/intermediate_beta_neutral.py:82`），下一交易日收盘执行，即 1 月首个交易日（“January phase”，`AGENTS.md:72`）。
- **选择依据**：
  - `research/rebalance_frequency_comparison.md:5` 写道 “January is the main annual path”，并测试了 phase 4/7/10；
  - 相位结果文件未找到（C.3）；
  - 冻结基准的信号、频率和月份是在 2021–2025 窗口约 88 个配置中选出来的（`PRICE_STRATEGY_INVENTORY.md:135`）。
- **同名的三个运行版本**：冻结版、2010–2020 独立运行、2021–2025 相位 1 运行。三者起点、缺失处理和成交选项不同。`notes1.md:33-34` 的 214.23% / 262.76% 不是冻结路径的切片（`PRICE_STRATEGY_INVENTORY.md:145-158`）。

### D.2 指标

同一连续路径的切片，来源 `FZ/subperiod_metrics.csv`（annual_long，carry 0，strict）。S&P 500 TR 一行来自 `result/price/PX-001-S2R2_20261202T201445Z/metrics.csv`（sp500_tr）。

| 时期 | 累计 | CAGR | 波动率 | Sharpe | 最大回撤 | Beta | S&P TR CAGR / Sharpe / MDD |
|---|---:|---:|---:|---:|---:|---:|---|
| 2010–2025 | +1,075.69% | 16.66% | 26.68% | 0.661 | −43.16% | 1.211 | 14.13% / 0.772 / −33.79% |
| 2010–2020 | +230.79% | 11.49% | 24.18% | 0.551 | −43.16% | 1.186 | 13.99% / 0.808 / −33.79% |
| 2021–2025 | +255.42% | 28.89% | 31.49% | 0.863 | −35.05% | 1.272 | 14.43% / 0.689 / −24.49% |

- 全期 CAPM α（HAC）1.43%，t = 0.37（`FZ/portfolio_metrics.csv` → alpha_hac、alpha_hac_t）。
- 2010–2020 段 α −3.45%（t −1.03），2021–2025 段 12.30%（t 1.25）（`subperiod_metrics.csv`）。
- 导出：`PD/D_frozen_metrics_by_period.csv`。

### D.3 逐年收益与 NAV

**派生**：用 `FZ/derived_daily_nav.csv`（`annual_long_0_strict`，2009 年末边界 = 100）与 `FZ/derived_benchmark_nav.csv` 的年末值相除。

| 年 | 冻结 | S&P TR | 差 | 年 | 冻结 | S&P TR | 差 |
|---|---:|---:|---:|---|---:|---:|---:|
| 2010 | 22.58% | 15.06% | +7.52 | 2018 | 2.58% | −4.38% | +6.97 |
| 2011 | −16.57% | 2.11% | −18.68 | 2019 | 19.67% | 31.49% | −11.82 |
| 2012 | 19.95% | 16.00% | +3.94 | 2020 | 28.85% | 18.40% | +10.45 |
| 2013 | 31.20% | 32.39% | −1.19 | 2021 | 31.90% | 28.71% | +3.19 |
| 2014 | 32.94% | 13.69% | +19.25 | 2022 | 12.43% | −18.11% | +30.54 |
| 2015 | −11.77% | 1.38% | −13.15 | 2023 | 2.40% | 26.29% | −23.89 |
| 2016 | 12.11% | 11.96% | +0.15 | 2024 | 50.19% | 25.02% | +25.17 |
| 2017 | −1.19% | 21.83% | −23.02 | 2025 | 55.84% | 17.88% | +37.96 |

- 跑赢 10/16 年。
- 导出：
  - `PD/D_frozen_vs_sp500_annual_2010_2025.csv`；
  - `PD/D_frozen_vs_sp500_nav_daily_2010_2025.csv`（4,025 行，含 2009-12-31 = 100）；
  - `PD/D_frozen_vs_sp500_nav_monthly_2010_2025.csv`。

### D.4 收益集中度（MU、NVDA）

- 说法：2021–2025 年 MU 与 NVDA 合计贡献 Intermediate Annual 五年净收益的约 39%（`notes1.md:40`）。
- **计算文件未找到**。`research/rebalance_frequency_comparison.md:9` 定义了个股对 2021 年初始 NAV 的美元贡献口径，但该实验（#6）的结果目录未保存（C.4）。冻结目录没有逐股持仓或贡献文件（`PRICE_STRATEGY_INVENTORY.md:194-198`）。
- 因此 39% 无法从已保存输出复核，也无法从冻结路径派生。

---

## E. News-Only V1

### E.1 信号公式与窗口

| 环节 | 实现 | 位置 |
|---|---|---|
| 来源分数 | (pos₂₁ − neg₂₁) / (1 + prior₂₅₂ × 21/252)；prior 为**当前 21 日窗口之前**的 252 日总条数（`shift(window)` 后滚动求和）；要求 21 + 252 日全部有合格覆盖 | `method/news_directional.py:11-18` |
| 标准化 | 横截面 RMS 缩放，不去均值，保持符号 | `:21-24` |
| 合成 | 固定来源等权（A：sec_insiders；B：ravenpack + sec_insiders）；任一固定来源缺覆盖则为 NaN，UNKNOWN 不补 0 | `:27-56` |
| 选股 | 正分数取前 10、负分数取前 10；Long-Only / Short-Only 每只 10%，Long-Short 每只 5% | `:59-67` |
| 窗口参数 | `formation_sessions` 21，`baseline_sessions` 252，`count` 10，成本 0.001，借券 0/1/3% | `config/news_only_backtest.json:4-6` |

### E.2 12 组设定（Version B，directional；Short 与 Long-Short 借券 1%）

**来源**
- 完整路径：`NO/portfolio_metrics.csv` → cagr、sharpe、max_drawdown、beta、alpha。
- 原严格路径因 FRC（PERMNO 12448）P2 在 2023-04-28 中断的路径：采用 Method A 续算，`MA/recalculated_metrics.csv` → calendar_cagr_2010_2025。
- alpha 为日度 CAPM 截距 × 252（`method/report.py:13`）。

| 频率 | 组合 | 状态 | CAGR | Sharpe | 最大回撤 | Beta | α |
|---|---|---|---:|---:|---:|---:|---:|
| Monthly | Long-Only | strict_complete | 8.02% | 0.428 | −46.74% | 0.944 | −4.43% |
| Monthly | Short-Only | Method A 续算完整 | −17.35% | −0.579 | −95.98% | −1.085 | −1.91% |
| Monthly | Long-Short | Method A 续算完整 | −3.25% | −0.539 | −53.17% | −0.087 | −3.21% |
| Weekly | Long-Only | strict_complete | 6.37% | 0.348 | −42.03% | 0.950 | −6.06% |
| Weekly | Short-Only | strict_complete | −20.66% | −0.834 | −97.93% | −1.094 | −6.65% |
| Weekly | Long-Short | strict_complete | −6.05% | −0.929 | −68.79% | −0.076 | −6.31% |
| Quarterly | Long-Only | strict_complete | 8.28% | 0.433 | −49.72% | 0.947 | −4.11% |
| Quarterly | Short-Only | **strict_incomplete**，2020-06-05 权益耗尽，最后估值 2020-06-04 | 部分 −24.32%* | −0.622* | −94.99%* | −1.121* | −7.51%* |
| Quarterly | Long-Short | Method A 续算完整 | −3.22% | −0.481 | −54.72% | −0.088 | −3.07% |
| Annual | Long-Only | strict_complete | 8.52% | 0.458 | −49.72% | 0.911 | −3.60% |
| Annual | Short-Only | strict_complete | −16.66% | −0.726 | −95.20% | −1.004 | −3.50% |
| Annual | Long-Short | strict_complete | −3.48% | −0.594 | −52.55% | −0.061 | −3.80% |

\* 截至 2020-06-04 的部分路径指标，不能与完整期比较（`research/news_only_directional_results.md:36`）。S&P 500 TR 同期 CAGR 14.13%、Sharpe 0.772、MDD −33.79%（`NO/benchmark_metrics.csv`）。

**Rank IC**
- Rank IC 是信号层面的统计，不随频率或方向变化。
- 来源：`NO/validation/study_rank_ic_block_bootstrap.csv`，6 个月块 bootstrap 1,000 次。

| 期限 | 平均 Rank IC | 95% 区间 | 形成月数 |
|---|---:|---|---:|
| 5 日 | −0.00187 | [−0.01653, 0.01039] | 192 |
| 21 日 | −0.00331 | [−0.01317, 0.00594] | 192 |
| 63 日 | −0.00867 | [−0.02236, 0.00338] | 190 |

导出：`PD/E_news_only_12_settings.csv`（A、B 共 24 行）、`PD/E_news_only_rank_ic.csv`。

### E.3 Version A 与 Version B

- **A**：只消费获准字段。Form4 P 同时含公开与私下购买，且证券类别未匹配，因此不自动视为正面，方向被置零（`method/news_directional.py:36`）。全部 42 条路径为现金，CAGR 0%（`research/news_only_directional_results.md:7`、`:9`）。
  - 存储的 Sharpe −10.90 是“零利率现金对 rf 的超额收益 ÷ 极小波动”造成的数值，没有经济含义（`NO/portfolio_metrics.csv`）。
- **B**：归档 RavenPack ESS 与 Form4 P/A 候选，标注为 RETROSPECTIVE/EXPLORATORY，不得声称无前视或可交易（`AGENTS.md:113`；`research/news_only_directional_results.md:11`）。

### E.4 固定消融（Version B，Monthly Long-Only）

| 版本 | 定义 | CAGR | Sharpe | 最大回撤 |
|---|---|---:|---:|---:|
| directional | 基线 | 8.02% | 0.428 | −46.74% |
| novelty | 只保留 Event Similarity Days ≥ 1 且同号的 RP 证据 | 7.99% | 0.428 | −45.48% |
| attention | 来源分数 × log(1 + count₂₁) / (1 + expected₂₁) | 8.03% | 0.419 | −46.57% |
| delay1 | 分数整体滞后 1 个交易日 | 7.76% | 0.415 | −43.48% |

- 来源：`research/news_only_directional_results.md:52-57`；`NO/portfolio_metrics.csv`。
- 定义：`research/news_only_directional_design.md:29`；delay1 在代码中额外加入（`method/news_only_evaluation.py:156-158`），不在 `config/news_only_backtest.json:10` 的 ablations 列表里。
- 导出：`PD/E_news_only_ablations_B_monthly_long_only.csv`。

---

## F. 事件级诊断与信号质量审计

### F.1 44,949,960 条候选与 829 个 PERMNO

- 数字来自 `EV/RESEARCH_REPORT.md:3`，以及 `EV/diagnostic_counts.json`、`run_summary.json`。
- 六个公司来源的原生事件候选，只合并完全相同的原生 ID。数量**不是**独立经济事件数（`:8`）。
- 829 是历史 PERMNO 数，作为公司代理，不是法律主体数（`:75`）。
- 实际数据验证：507 个配对分块，44,949,960 个唯一原生 ID（`:86`）。

### F.2 检验总数与通过数

- 主判断标准：全局 Benjamini–Hochberg q ≤ 0.05。
- 检验集合在 `EV/prespecified_tests.json` 中预先固定。
- 导出：`PD/F_event_tests_summary.csv`；按检验族的完整计数在 `PD/F_event_tests_by_family.csv`。

| 检验组 | 检验数 | 通过 | 报告位置 |
|---|---:|---:|---|
| 事件类别 × 方向 × 期限（early/medium/late）× 基准的后续 CAR，两个版本、两个时期 | 456 | **9** | `RESEARCH_REPORT.md:20` |
| 事件类别联合项（增量 OLS，B） | 8 | **2** | `:57` |
| 条件反转：强初始反应后 FDR 显著的反向后续单元 | 410 | **1** | `:51` |
| ESS 增量项（增量 OLS，B） | 8 | **1** | `:53` |
| InitialReactionZ 主效应 | 8 | **1** | `:59` |
| ESS × InitialReactionZ 交互 | 8 | **0** | `:59` |
| 供应商 novelty 代理（LogVendorSimilarityDays） | 8 | **0** | `:61` |
| 稳定的方向一致漂移（复制规则） | 108 个组合 | **0** | `:47`、`:63` |

- **检验数是派生**：对 `EV/statistical_tests.csv` 和 `mechanism_classification.csv` 按 p 值非空计数。
- **复制规则**（`method/news_event_statistics.py:376-386`）。只看 Version B，方向为 Positive 或 Negative，期限为 early/medium/late。一个组合须**同时**满足：
  1. 在 2010–2021 与 2022–2025 两个时期都 q ≤ 0.05；
  2. 在公司/月与公司/季度两种聚类下都 q ≤ 0.05，且两种聚类下均值同号；
  3. 均值与新闻方向一致。
  - 2022–2025 已在之前的回测中看过，不是干净的留出样本（`RESEARCH_REPORT.md:35`）。

### F.3 ESS 覆盖、relevance 与 Stock Gain/Loss

- **全期 ESS 覆盖**：缺失 78.18%，非缺失 21.82%（`RESEARCH_REPORT.md:5`）。
- **原生候选的 ESS 覆盖率逐年**在 18.68%–26.19%（`EV/objective_conclusions.json` → ess_native_availability_by_year）。逐年数据与原始缺失数导出为 `PD/F_ess_coverage_by_year.csv`。
- **relevance 分组**（**派生**：`EV/ess_size_relevance_coverage.csv`，first_source = ravenpack，按 relevance_band 汇总 n）：

| relevance | 原生候选 | ESS 存在 | 覆盖率 |
|---|---:|---:|---:|
| ≥ 90 | 9,603,815 | 5,777,238 | 60.16% |
| < 90 | 28,645,989 | 2,651,040 | 9.25% |

与 `RESEARCH_REPORT.md:69` 一致。导出：`PD/F_ess_by_relevance_band.csv`。

- **Stock Gain/Loss**（**派生**：`EV/event_taxonomy_audit.csv`，first_source = ravenpack，ess_missing = False）：
  - stock-gain 802,312，stock-loss 1,090,975，合计 1,893,287；
  - 占 ESS 存在候选 8,428,278 的 22.46%；
  - 与 `RESEARCH_REPORT.md:71` 一致。
  - 导出：`PD/F_stock_gain_loss_share.csv`。
- `history.aggregate_ravenpack` 在聚合 ESS 符号时没有排除这两类（`RESEARCH_REPORT.md:71`）。

---

## G. News Impact（v1.1–v1.3.1）

### G.1 规格版本

| 版本 | 提交 | 修订摘要 |
|---|---|---|
| v1.1 | `010a923`（2026-11-21） | 原始规格：C1 财报、C2 8-K、C3 指引、M1 FOMC、M2 就业报告；h5/h21/h63 残差标签；7 个模型族；阶段闸门。原文：`research/NEWS_IMPACT_ML_SPEC_v1.1.md` |
| v1.2 | `aff4dc4` | R1–R8，在任何标签计算前登记。R1 2.02 簇并入 C1；R2 day0 冲突；R3 排除 C3（72.6% < 90%）；R4 宏观冲击窗口；R5 下次财报距离；R6 月度合并 IC；R7 阶段 B 禁止特征–标签关联；R8 16:00 ET 规则 |
| v1.3 | `9a86fde`（2026-11-22） | V1–V6，在 NI-C-002 结果之后登记（`results_seen_before_design=true`）：标签不减 α；新增 C-S0；ISO 周去均值 IC 与打乱检查；新晋级标准；未通过即归档 |
| v1.3.1 | `a0a8cc5` | V6 澄清：经批准以 exploratory 方式运行阶段 D，不改变 V5 / V6 判定（`research/NEWS_IMPACT_ML_SPEC.md:3-9`） |

### G.2 阶段 A（NI-A-002）

来源：`result/news_impact/NI-A-002_20261122T014008Z/gate_results.json`、`run_counts.json`。

- **闸门**（全部通过，`all_gates_passed=true`）：

| 闸门 | 结果 | 阈值 |
|---|---|---|
| G1 I/B/E/S 与 rdq 相差 ≤ 1 个交易日 | 0.998（21,871 / 21,912） | 0.9 |
| G2 anntims 已报告 | BMO 12,989；AMC 8,955；盘中 100；非交易日 50 | — |
| G3 SUE 可计算 | 0.984 | 0.7 |
| G4 宏观日历 | 87 次例行 FOMC 已核验 | — |
| G5、G6 | 通过 | — |

- C3 指引另行评估：72.6% < 90%，按 R3 排除（`NEWS_IMPACT_FINAL_NOTE.md:19`）。
- **事件数**：C1 22,094；公司事件 66,061（财报 24,050，其他 8-K 42,011）；宏观行 228，其中 v1 纳入 M1 87、M2 131。

### G.3 阶段 B（NI-B-001）

- **面板**：3,059 个交易日 × 773 个 PERMNO，2013-11-01 至 2025-12-31，观测占比 0.840（`stage_b_report.md:121-127`）。
- **特征行**：175,171 行（宏观 109,899，公司 65,272），model_eligible 175,121，day0 冲突 50（`:158-175`）。
- **RavenPack**：归档 38,249,804 行，其中 relevance ≥ 90 为 9,603,815；过滤后 X 记录 5,729,700，其中有 ESS 1,903,123（`:130-136`）。
- **available_at 审计**：违规 0 行（`:181`）。
- **缺失率**：
  - 按适用子集（2016–2025）：sue_eps_pit 1.6%、sue_rev 2.0%、surprise_agree 6.2%、sue_lag1 2.5%、forecast_disp 3.8%（`:400`）；
  - 全期按类别：见 `:229` 起的表；
  - 逐年：`feature_missing_by_year.csv`。

### G.4 NI-C-002 的 α 外推诊断

来源：`result/news_impact/NI-C-002_20261122T033431Z/post_hoc/alpha_term_diagnostic.csv`，事后诊断，非预注册，不计试验数。导出：`PD/G_ni_c002_alpha_diagnostic.csv`。

| h21 预测量 | 标签 | 月度合并 IC [95%] |
|---|---|---|
| −α/σ_idio（τ 时已知量，非模型） | y21 | 0.2484 [0.2104, 0.2887] |
| −mom_12_1 | y21 | 0.2482 [0.2132, 0.2898] |
| C-GX | y21 | 0.2468 [0.2120, 0.2859] |
| C-GX | 加回 α 项的标签 | 0.0118 [−0.0256, 0.0535] |
| C-GX | 市场调整标签 | 0.0199 [−0.0195, 0.0667] |

- h63 时 −α/σ 的 IC 为 0.405。
- 伪事件 IC 约 0.23，与真实事件几乎相同（`NEWS_IMPACT_FINAL_NOTE.md:33`）。

### G.5 NI-C-003（v1.3）

来源：`result/news_impact/NI-C-003_20261122T054340Z/statistical_tests.csv`、`stage_c_report.md`。

**月度合并 IC**（ISO 周去均值），主检验族共 30 项，BH 最小 0.06（`stage_c_report.md:38-68`）：

| 模型 | h5 | h21 | h63 |
|---|---|---|---|
| C-S0 | 0.0172 [−0.0002, 0.0374] | 0.0229 [−0.0021, 0.0543] | 0.0320 [0.0016, 0.0700] |
| C-R0 | −0.0042 [−0.0291, 0.0152] | −0.0070 [−0.0283, 0.0107] | 0.0137 [−0.0048, 0.0312] |
| C-R1（PEAD，单独一族） | 0.0050 [−0.0233, 0.0312] | −0.0266 [−0.0600, −0.0004] | −0.0111 [−0.0455, 0.0250] |
| C-L | 0.0183 [0.0010, 0.0342] | 0.0216 [−0.0025, 0.0523] | 0.0423 [0.0141, 0.0787] |
| C-G | 0.0021 [−0.0133, 0.0171] | 0.0235 [−0.0039, 0.0520] | 0.0471 [0.0173, 0.0775] |
| C-GX | 0.0041 [−0.0089, 0.0190] | 0.0157 [−0.0083, 0.0432] | 0.0415 [0.0108, 0.0762] |
| C-GXP | 0.0030 [−0.0145, 0.0188] | 0.0093 [−0.0184, 0.0384] | 0.0320 [−0.0009, 0.0691] |
| M-L | 0.0238 [−0.0141, 0.0575] | 0.0271 [−0.0056, 0.0672] | 0.0442 [0.0088, 0.0821] |

**对照检查**
- **打乱对照**：24 个模型 × 期限的均值在 −0.0056 至 +0.0059，范围全部含 0，有效性检查通过（`stage_c_report.md:7-36`）。
- **伪事件 IC**：C-L、C-R0 三个期限和 C-S0 h63 的区间高于 0（同文件第 5 节）。
- 导出：`PD/G_ni_c003_tests.csv`、`PD/G_ni_c003_subperiod_pseudo.csv`。

**V5 晋级标准（h21）**（`stage_c_report.md:132-139`；导出 `PD/G_ni_c003_promotion_v5.csv`）

| 模型 | (1) IC 区间不跨零 | (2) 子时期同号 | (3) 相对 C-S0 > 0 | (4) 真实 − 伪事件 > 0 | 通过 |
|---|---|---|---|---|---|
| C-GX | 否：0.0157 [−0.0083, 0.0432] | 是：0.0002 / 0.0237 | 否：−0.0072 [−0.0271, 0.0089] | 否：−0.0062 [−0.0366, 0.0227] | 否 |
| C-GXP | 否：0.0093 [−0.0184, 0.0384] | 否：−0.0071 / 0.0176 | 否：−0.0137 [−0.0331, 0.0033] | 否：−0.0085 [−0.0354, 0.0199] | 否 |

按 V6 归档本研究线。

### G.6 阶段 D 与最终说明

- **NI-D-001**（exploratory，经用户批准，登记表第 15 行 `record_type=approval`）：
  - 36 本书全部 `strict_incomplete`；
  - 截止原因：持有的并购标的退市时，Method A 判定“对价条款与结算时点未解析”；
  - 7 个 PERMNO，截止于 2020-05-11 至 2021-08-26（`result/news_impact/NI-D-001_20261122T063214Z/stage_d_report.md:7-21`）；
  - 截断窗口内的数字见 `NEWS_IMPACT_FINAL_NOTE.md:60`，例如 C-GXP h21 至 2021-08-25 年化 15.9%，同窗口 S&P 500 TR 24.2%。
- **NI-D-002**：**未找到**。没有实验卡、登记记录或结果目录。
- **最终研究说明**：`research/NEWS_IMPACT_FINAL_NOTE.md`。提交 `e559a07`，自述状态为“草稿，待审阅”（第 1 行），归档状态见第 3 行。

---

## H. 延迟诊断 LT-001

来源：`result/latency/LT-001_20261122T171130Z/`。规格 `research/LATENCY_DIAGNOSTIC_SPEC.md` v1.0；预设单元格 518 个，即试验数 518。

### H.1 C1 财报：各区段方向调整异常收益

- 单位为 bp，β 异常；值为均值 [95% 区间]。
- 来源：`latency_report.md` 第 2 节；`cells.csv`。

| 区段 | D1 = sign(SUE) | D2 = sign(跳空) |
|---|---|---|
| S1 [e−5, e−1] | 13.1 [7.1, 19.2] | −5.8 [−11.1, −0.6] |
| S2 隔夜跳空 | 91.1 [84.1, 98.1] | 312.5 [305.7, 319.4]（机械为正） |
| S3 day0 日内 | 8.5 [3.4, 13.6] | 3.5 [−1.5, 8.4] |
| S4 day+1 | −1.4 [−5.2, 2.4] | 2.5 [−0.9, 5.8] |
| S5 day+2..+5 | −0.6 [−6.3, 5.0] | 1.0 [−4.3, 6.3] |
| S6 day+6..+21 | 13.2 [1.8, 24.7] | 6.5 [−3.7, 16.8] |

导出：`PD/H_lt001_segments_C1_beta.csv`。

### H.2 定价比例 |S2| / (|S2| + |S3+S4+S5|)

来源：`pricing_ratio.json`。

| 样本 | n | 中位 | 均值 | > 0.5 比例 |
|---|---:|---:|---:|---:|
| C1 全部 | 18,875 | 0.421 | 0.444 | 41.4% |
| C1 BMO | 11,085 | 0.399 | 0.428 | 38.7% |
| C1 AMC | 7,790 | 0.455 | 0.466 | 45.4% |
| 8-K 全部 | 35,119 | 0.138 | 0.215 | 12.1% |

导出：`PD/H_lt001_pricing_ratio.csv`。

### H.3 可捕捉延续 C(h) 与 20 bp 往返成本

扣除 20 bp 后的均值（`latency_report.md` 第 3 节）：

| 部分 / 方向 | C0 − 20 | C1 − 20 | C5 − 20 | C21 − 20 |
|---|---:|---:|---:|---:|
| C1 D1 | −11.5 | −12.9 | −13.2 | −0.2 |
| C1 D2 | −16.5 | −14.1 | −13.4 | −7.0 |
| 8-K D2 | −17.2 | −16.4 | −15.6 | −24.5 |

- 全部 518 个单元格中，BH q < 0.05 的有 110 个（`latency_report.md` 第 5 节末）。
- 导出：`PD/H_lt001_capture_vs_cost.csv`。

### H.4 按规则得出的结论

- 四个判断单元格均满足 A 条件，不满足 B、C 条件（`decision.json`；`PD/H_lt001_decision_cells.csv`）。
- 结论：“**A：S&P500 中开盘入场无可捕捉延续；建议转向中盘股，用同一诊断**”（`latency_report.md` 第 6 节）。

### H.5 LT-002

**未找到**。没有规格、实验卡、登记记录或结果目录。

---

## I. Price 审计与 PX-001 / PX-002

### I.1 `research/PRICE_STRATEGY_INVENTORY.md` 的主要发现

1. 冻结基准逐项定义见 D.1；冻结行与 `frozen_price_reference.csv` 逐值一致，但后者的生成代码未找到（`:33-38`）。
2. 所有 Price 实验都运行在冻结基准之前或同时；冻结是在 `74ce896` 写入 AGENTS.md 时确立的（`:64`）。
3. 估计试验数约 130–160；#2、#3、#4、#6 只有日志没有结果（`:134-141`）。
4. “Intermediate 12–7 Annual Top 10”有三个运行版本；`notes1.md:33-34` 的数字不是冻结路径的切片，其中 262.76% 未找到出处（`:145-158`、`:254`）。
5. 运行冻结基准时的代码在运行后才入库，“运行代码等于当前代码”只能推定（`:258-261`）。
6. 所有 Price 实验现金不计息（`:227`）；没有以 2010 年以前为评估期的运行（审计时，`:243`）。

### I.2 PX-001 第二步主表（2010–2025，v1.0，S2R2）

**来源**：`result/price/PX-001-S2R2_20261202T201445Z/metrics.csv`，为离线修正版；原版保存为 `*_original`。

**口径**
- **CAGR 差**为派生：变体日历 CAGR − S&P 500 TR 日历 CAGR，只对完整路径计算。
- **算术主动收益**：日度主动收益均值 × 252（`method/index_tilt.py:74-79`）。

| 变体 / 路径 | 状态 | CAGR | CAGR 差（派生） | 算术主动收益 | Sharpe | IR |
|---|---|---:|---:|---:|---:|---:|
| T-121-0.5 strict | 截至 2023-03-10 | 11.61%* | — | −0.35%* | 0.664* | −0.14* |
| T-121-1.0 strict | strict_complete | 14.00% | −0.13 pp | +0.11% | 0.726 | 0.03 |
| T-127-0.5 strict | 截至 2023-03-10 | 11.20%* | — | −0.68%* | 0.641* | −0.32* |
| T-127-1.0 strict | 截至 2023-04-28 | 11.13%* | — | −1.11%* | 0.621* | −0.30* |
| 冻结基准（参照） | reference | 16.65% | +2.53 pp | +4.26% | 0.661 | 0.25 |
| S&P 500 TR | reference | 14.13% | 0 | — | 0.772 | — |

\* 截至中断日的部分路径。−30/−55/−100% 退市情景行见导出文件。导出：`PD/I_px001_step2_main_2010_2025.csv`。

**Sharpe 与 alpha 是否用 rf 计算超额收益：是。**
- Sharpe：`ex = r − rf`，`mx = m − rf`（`method/index_tilt.py:138-140`）。
- 因子回归：被解释变量 `y = r − rf`（`:117`）。
- CAPM 的市场因子为 S&P 500 TR − rf（`experiments/px001.py:237`）；Carhart 用 FF 的 mktrf、smb、hml、umd（`:238`）。
- rf 来自 `ff.factors_daily.rf`。

### I.3 第四步（1995–2009）：已运行

- 运行：PX-S4，`result/price/PX-S4_20261204T023319Z/`，登记表第 31 行。
- 数据覆盖核查无缺口（`coverage.json` → `gaps: []`）。
- 主表（主判断路径）：

| 变体 | 状态 | CAGR | CAGR 差（派生） | 算术主动 | Sharpe | 最大回撤 | IR [95%] | 主动 95–02 / 03–09 |
|---|---|---:|---:|---:|---:|---:|---|---|
| T-121-0.5 | 截至 2007-01-31（NT） | 12.04%* | — | 0.35%* | 0.51 | −52.85% | 0.10 [−0.57, 0.81] | 0.61% / −0.17%* |
| T-121-1.0 | 完整 | 8.26% | +0.22 pp | 0.31% | 0.32 | −57.44% | 0.05 [−0.56, 0.71] | 0.80% / −0.25% |
| T-127-0.5 | 截至 2003-03-18（NT） | 10.58%* | — | 0.82%* | 0.38 | −53.60% | 0.23 [−0.69, 1.44] | 0.89% / * |
| T-127-1.0 | 截至 2003-03-18（NT） | 10.84%* | — | 1.30%* | 0.38 | −58.67% | 0.21 [−0.72, 1.47] | 1.39% / * |
| R-A-0.5 | 截至 2003-03-18（NT） | 10.30%* | — | 0.49%* | 0.37 | −50.47% | 0.13 [−0.60, 0.82] | 0.43% / * |
| R-A-1.0 | 完整 | 8.50% | +0.46 pp | 0.42% | 0.33 | −53.49% | 0.08 [−0.46, 0.62] | 0.40% / 0.44% |
| R-B-0.5 | 截至 2003-03-18（NT） | 10.21%* | — | 0.35%* | 0.37 | −48.73% | 0.17 [−0.54, 0.87] | 0.27% / * |
| R-B-1.0 | 截至 2007-01-31（NT） | 11.92%* | — | 0.17%* | 0.51 | −49.81% | 0.06 [−0.48, 0.60] | 0.33% / −0.13%* |
| 冻结规则 | 完整 | 7.59% | **−0.45 pp** | **+3.58%** | 0.28 | −84.30% | 0.16 [−0.35, 0.62] | −2.59% / 10.63% |
| S&P 500 TR | 参照 | 8.04% | 0 | — | 0.31 | −55.25% | — | — |

- 部分路径 * 只算到各自截止日，不与完整期比较。
- 导出：`PD/I_px_v11_main_1995_2009.csv`（含严格路径行）、`PD/I_px_v11_main_2010_2025.csv`（v1.1 重跑，含 judgment、judgment_m100、strict）。
- **两种口径差异明显**：冻结规则 1995–2009 的 CAGR 低于 S&P 500 TR（−0.45 pp），但算术主动收益为 +3.58%。汇报时须说明所用口径。

**正式判定**（`PX-S4/decisions.json`；`PD/I_px_decisions_1995_2009.csv`）

- **PX-001：不可判定。**
  - T-121-0.5 不可判定：主判断路径中断。
  - T-121-1.0 未通过：IR 0.052 > 0，但两段主动收益异号（+0.80% / −0.25%）。
- **PX-002**：
  - R-A-1.0 未通过：IR 差 +0.025，两段 IR 差 −0.051 / +0.158，异号。
  - R-A-0.5、R-B-0.5、R-B-1.0：不可判定。

**NT 缺失**（`PX-S4/missing_events.csv`，kind = unresolved_other，flag NT，duration MR）

| PERMNO | 日期 | 权重范围 | 受影响 |
|---|---|---|---|
| 10693 | 2003-03-19 | 0.001%–0.016% | T-127-0.5、T-127-1.0、R-A-0.5（判断路径）、R-B-0.5 |
| 10942 | 2007-02-01 | 0.001%–0.003% | T-121-0.5、R-B-1.0 |

v1.1 的四条判断规则都不覆盖 NT 缺失（`research/PX_001_SPEC.md` 第 9 节）。这属于规则覆盖缺口，不是代码或数据错误；规则未作修改（登记表第 34 行 note）。

**退市与缺失收益处理汇总**（`PD/I_px_v11_missing_return_handling.csv`）

- **2010–2025**：

| PERMNO | 日期 | 情况 | 采用值 | 持仓权重 |
|---|---|---|---|---|
| 90090（SBNY） | 2023-03-13 | 代码 584，NASDAQ，CRSP dlret 缺失 | −55%（敏感性 −100%） | 0.0015%–0.0038% |
| 11786 | 2023-03-13 | 代码 584，NASDAQ，CRSP dlret 缺失 | −55%（敏感性 −100%） | 0.0025% |
| 12448（FRC） | 2023-05-01 | P2 跨期收益 | 两日摊分，每日 −90.48% | 0.0003%–0.0016% |

  另有 153 个 PERMNO 的退市收益直接取自 CRSP 实际值。
- **1995–2009**：
  - PERMNO 86976，2002-08-09，P2 跨期收益摊分，每日 −79.71%，权重 0.0005%，只涉及 R-A-0.5；
  - 没有使用 500–599 退市代码规则，因此没有 −100% 路径；
  - 273 个 PERMNO 的退市收益取自 CRSP 实际值。
- 实际值计数为**派生**：`missing_events.csv` 中 kind = observed_delisting_return 的唯一 PERMNO 数。

**图表数据**
- `PD/I_frozen_rule_vs_sp500_nav_monthly_both_periods.csv`：月度 NAV，两段各自起点 = 100。
  - 1995–2009：PX-S4 `daily_nav.csv` 中 FROZEN-RULE|judgment，与 strict 逐日相同。
  - 2010–2025：冻结的已保存路径。
- `PD/I_frozen_rule_vs_sp500_annual_both_periods.csv`：逐年收益。1995–2009 冻结规则跑赢 8/15 年；2008 年 −56.01%（S&P −37.00%），2009 年 +97.03%（S&P +26.46%）。
- `PD/I_cumulative_active_monthly_T121_RA_1.0.csv`：T-121-1.0、R-A-1.0 判断路径相对 S&P 500 TR 的月度累计主动收益。两列：财富差，以及相对财富 − 1。

---

## J. 研究治理

- **登记表** `experiments/registry.jsonl` 共 34 条：

| 类型 | 条数 |
|---|---:|
| run | 16 |
| artifact_manifest | 10 |
| registration | 3 |
| registration_amendment | 2 |
| approval | 2 |
| audit | 1 |

  派生自逐行解析，导出 `PD/J_registry_records.csv`。

- **累计试验数**（登记表字段 cumulative_trials）：

| 项目 | 累计试验 | 来源 |
|---|---:|---|
| news_impact（模型层） | 45 | 第 13、16 行；v1.2 计 21，v1.3 计 24 |
| news_impact（组合层，单独计数） | 18 | `NEWS_IMPACT_FINAL_NOTE.md:93`；不在 cumulative_trials 字段中 |
| latency | 518 | 第 19 行 |
| price（PX-001 + PX-002） | 8 | 第 32 行 |
| 登记制度建立之前的 Price 探索 | 约 130–160（估计） | `research/PRICE_STRATEGY_INVENTORY.md:134-139` |

  News-Only V1 与事件诊断不在登记表中。

- **受保护文件**：每次登记运行前后核对 5,419 个文件，全部未变（例如 `result/price/PX-S4_20261204T023319Z/protected_integrity.json` → files_checked 5419，unchanged true）。清单由 `method/news_impact_governance.py:8` 的 `PROTECTED_GLOBS` 定义。
- **测试总数**：`tests/` 下共有 272 个 `def test` 函数（静态计数，26 个测试文件）。本次未运行测试。已保存的运行日志：`logs/news_event_full_regression_final.log` 记录 “Ran 177 tests”，`logs/method_a_tests.log` 记录 “Ran 154 tests”。
- **预注册规格清单**：

| 规格 | 文件 |
|---|---|
| News Impact | `research/NEWS_IMPACT_ML_SPEC_v1.1.md`、`_v1.2.md`、`_v1.3.md`、`NEWS_IMPACT_ML_SPEC.md`（v1.3.1）；`config/news_impact/NI-C-001_prespecified_tests.json`、`NI-C-003_prespecified_tests.json` |
| Latency | `research/LATENCY_DIAGNOSTIC_SPEC.md`；`config/latency/LT-001_prespecified_tests.json` |
| PX | `research/PX_001_SPEC_v1.0.md`、`PX_001_SPEC.md`（v1.1）、`PX_002_SPEC.md` |
| 运行前固定的定义（不在登记表中） | `research/news_only_directional_design.md`（第 3 行）、`EV/prespecified_tests.json`、`research/price_signal_definitions.md`（标题 “definitions fixed before evaluation”）、`research/kalman_price_momentum.md` |

---

## K. 可用图表与导出数据

### K.1 仓库中已有的图片

共 140 个 PNG，同一图集常在顶层和 `run_*` 子目录各存一份。

| 路径 | 内容 | 章节 |
|---|---|---|
| `result/experiments/monthly_long_only_comparison/run_1794460543886121000/nav_original_strict.png`、`nav_kalman_strict.png`、`nav_pair_*_strict.png`、`annual_net_strict.png` | 10 信号 2021–2025 NAV、原始与 Kalman 配对、逐年净收益。`*_loss_30/55/100` 为退市情景版本 | C |
| `result/experiments/2021_2025/*.png`（8 个） | 原始每周多空与情绪腿的累计收益和逐年腿贡献 | C |
| `result/experiments/intermediate_long_history/nav_strict.png`、`annual_returns.png` | 2010–2020 Monthly / Annual / vol15 | C |
| `FZ/nav_comparison.png`、`drawdown_comparison.png`、`rolling_beta.png`、`hedge_ratio.png`、`gross_exposure.png` | 冻结目录：多头与对冲 NAV、回撤、滚动 Beta | C、D |
| `result/experiments/asymmetric_short_forecasting/*.png`（7 个） | 空头选择、IVOL、否决、滚动净 Beta | C |
| `NO/version_B_retrospective/*.png`、`version_A_conservative/*.png`（各 8 个） | NAV、回撤、逐年收益，以及按频率的 CAGR、Sharpe、MDD、换手，消融对比（`feature_groups.png`） | E |
| `NO/source_coverage_by_year.png`、`historical_link_coverage_rate.png` | 来源逐年记录数、历史链接覆盖 | B |
| `MA/recalculated_nav.png` | Method A 续算 NAV | E |
| `EV/*.png`（11 个） | ESS 覆盖热图、事件类别与方向的 CAR 曲线、初始反应与后续漂移、novelty | F |
| `result/archived_from_news_spaced/figures/cumulative_returns.png` | 归档的早期新闻实验累计收益 | — |

- **未找到图片**：News Impact、Latency、PX 的运行目录都没有图片，可用 K.2 的 CSV 作图。

### K.2 `result/presentation_data/` 中的 CSV

所有收益与比率为小数（0.10 = 10%），bp 列另注明。每个文件含 `source` 列，指向原始结果文件。

| 文件 | 主要列 | 单位与说明 | 章节 |
|---|---|---|---|
| `C_price_10_signals_2021_2025.csv` | strategy, cumulative_net_return, cagr_calendar_derived, annualized_return_252_stored, sharpe, max_drawdown, beta, capm_alpha_252, turnover_total, preliminary_invalid_cumulative_return | 小数；CAGR 为派生；最后一列为作废初版，仅供核对 | C |
| `D_frozen_metrics_by_period.csv` | period, cumulative_return, cagr, volatility, sharpe, max_drawdown, beta, alpha, alpha_hac_t | 小数 | D |
| `D_frozen_vs_sp500_annual_2010_2025.csv` | year, frozen_return, sp500_tr_return, difference | 小数，派生 | D |
| `D_frozen_vs_sp500_nav_daily_2010_2025.csv` | date, frozen_nav, sp500_tr_nav | 2009-12-31 = 100 | D |
| `D_frozen_vs_sp500_nav_monthly_2010_2025.csv` | month, frozen_nav, sp500_tr_nav | 月末值，2009-12 = 100 | D |
| `E_news_only_12_settings.csv` | version, frequency, book, borrow, status, last_valued, cagr, sharpe, max_drawdown, beta, capm_alpha_252, note | 小数；status 为 `method_a_*` 的行来自 Method A 续算；incomplete 行为部分期指标 | E |
| `E_news_only_rank_ic.csv` | horizon, months, mean_ic, ci_low, ci_high | Spearman IC | E |
| `E_news_only_ablations_B_monthly_long_only.csv` | ablation, cagr, sharpe, max_drawdown, beta, alpha, annualized_turnover | 小数 | E |
| `F_event_tests_summary.csv` | test_group, tests, passed, rule | 计数，派生 | F |
| `F_event_tests_by_family.csv` | test_family, rows, tested, bh_significant, by_significant | 计数 | F |
| `F_ess_coverage_by_year.csv` | year, native_candidate_ess_present_share, original_archive_rows, original_missing_ess, original_missing_ess_share | 比例与行数 | F |
| `F_ess_by_relevance_band.csv` | relevance_band, native_candidates, ess_present, ess_present_share | 派生 | F |
| `F_stock_gain_loss_share.csv` | item, native_candidates, share_of_ess_present | 派生 | F |
| `G_ni_c003_tests.csv` | id, family, model, baseline, horizon, n_months, mean, ci_low, ci_high, p_value, p_bh, p_by | IC 与 IC 差 | G |
| `G_ni_c003_subperiod_pseudo.csv` | model_horizon、各子时期与敏感性 IC、pseudo_event_ic_ci | 自报告第 5 节转录的文本值 | G |
| `G_ni_c003_promotion_v5.csv` | model, c1…c4 结果与数值, all_passed | 文本 | G |
| `G_ni_c002_alpha_diagnostic.csv` | h, predictor, label, mean, ci, months | IC | G |
| `H_lt001_segments_C1_beta.csv` | direction, metric（S1–S6）, n, mean_bp, median_bp, ci_low_bp, ci_high_bp, p_bh | **bp** | H |
| `H_lt001_capture_vs_cost.csv` | part, abnormal, direction, metric（C0/C1/C5/C21）, mean_bp, …, mean_minus_20bp_roundtrip | **bp** | H |
| `H_lt001_pricing_ratio.csv` | sample, n, p10–p90, mean, share_above_half | 比例 | H |
| `H_lt001_decision_cells.csv` | cell, mean_bp, ci_low_bp, ci_high_bp, p_bh, 三个子时期 bp, A/B/C_condition | **bp** | H |
| `I_px001_step2_main_2010_2025.csv` | series, status, last_valued, cagr, cagr_minus_sp500_cagr_derived, active_return, tracking_error, information_ratio, CAPM/Carhart α, 子时期主动收益 | 小数 | I |
| `I_px_v11_main_1995_2009.csv` | 同上（子时期 1995–2002 / 2003–2009） | 小数 | I |
| `I_px_v11_main_2010_2025.csv` | 同上（子时期 2010–2020 / 2021–2025） | 小数 | I |
| `I_px_decisions_1995_2009.csv` | project, item, result, reason, ir, active_sub, ir_difference, ir_difference_sub | 判定 | I |
| `I_px_v11_missing_return_handling.csv` | period, permno, kind, path_rule, date, code, primaryexch, crsp_dlret, value_used, weight_min, weight_max, variants, flag, duration | 权重为小数（1e−5 = 0.001%） | I |
| `I_frozen_rule_vs_sp500_nav_monthly_both_periods.csv` | period, month, frozen_rule_nav, sp500_tr_nav | 各段起点 = 100 | I、D |
| `I_frozen_rule_vs_sp500_annual_both_periods.csv` | period, year, frozen_rule_return, sp500_tr_return, difference | 小数，派生 | I、D |
| `I_cumulative_active_monthly_T121_RA_1.0.csv` | period, variant, month, strategy_wealth, sp500_tr_wealth, cum_return_difference, relative_wealth_minus_1 | 财富以起点 = 1 计；派生 | I |
| `J_registry_records.csv` | line, record_type, exp_id, project, status, trials_in_run, cumulative_trials, timestamp_utc, protected_unchanged | — | J |

---

## L. 与汇报草稿的差异

1. **冻结基准的年度调仓时点（草稿写“January”）**
   - 仓库：12 月最后一个交易日收盘后形成信号，下一交易日（1 月首个交易日）收盘执行（`AGENTS.md:72`；`experiments/intermediate_beta_neutral.py:82`）。
   - “January”作为执行月份是对的，但应写明“12 月末形成、1 月首日执行”。
   - 选择 1 月的依据只有 `research/rebalance_frequency_comparison.md:5` 的一句话；相位比较结果未保存（C.3）。
2. **10 种策略的累计收益数字**
   - 仓库有效值见 C.2，来自 `run_1794460543886121000/`。
   - 可能出错的地方：
     - 顶层同名文件是作废初版，数字偏低，例如 Intermediate 158.58%，有效值为 178.81%；
     - `annualized_return` 是 252 日年化，不是 CAGR；
     - `notes1.md:34` 的 Annual 2021–2025 “262.76%”来源未找到（`PRICE_STRATEGY_INVENTORY.md:141`）。
   - 草稿的具体数字没有附在本次请求中，无法逐值核对。
3. **“Kalman Filter 没有带来一致改善” vs “Kalman 对 12–1、12–2 有明显改善”（`notes1.md:21`）**：**不一致**。月度 Long-Only 2021–2025 的已保存结果（C.2）：

| 信号 | 原始累计 → Kalman 累计 | Sharpe 变化 | 方向 |
|---|---|---|---|
| 12–1 | 147.82% → 144.54% | 0.621 → 0.612 | 变差 |
| 12–2 | 117.49% → 158.65% | 0.543 → 0.646 | 改善 |
| 12–7 | 178.81% → 150.28% | 0.711 → 0.639 | 变差 |
| Residual | 71.87% → 85.07% | — | 改善 |
| Continuous | 80.87% → 83.40% | — | 改善 |

   - 所有信号的换手都下降，例如 12–1 从 39.9 降到 23.0（`kalman_pairs.csv`）。
   - “没有一致改善”与已保存结果相符；“对 12–1 明显改善”不被已保存的收益结果支持，只有换手下降这一点成立。
   - 每周多空 Kalman 实验（#4）的结果未保存，无法核对 `notes1.md` 是否基于该实验。
4. **研究路线第 07、08 步的完成状态**：**未找到**以 07/08 编号的研究路线，请提供草稿原文。可核对的候选：
   - `notes1.md:48-54` 的下一阶段计划：
     - Top 10 vs Top 20：未运行；
     - Winner Persistence：未找到；
     - Drawdown Attribution：未找到。
   - `notes2.md:114-121` 的 NEXT 1–6：
     - RavenPack 审计：已完成（B 节）；
     - News Feature Research 与 Asymmetric News Forecasting：以事件诊断和 News Impact 的形式完成，结论为无可复制效应；
     - Price / News / Combined 的 Controlled Comparison：Combined 未运行，`AGENTS.md:109` 写明授权不扩大到 Price+News；
     - Final Portfolio Decision：未找到。
5. **剔除 Stock Gain/Loss 后是否重新回测：否。**
   - `EV/RESEARCH_REPORT.md:71`：“No category was removed and no strategy was rerun.”
   - News Impact 的 X 向量在新模型中按类别名称排除了 stock-gain、stock-loss、stock-price 等价格报道类（`config/news_impact/rp_x_exclusions.yaml:10-11`、`:38-47`）。但这是新的模型研究，不是 News-Only V1 的重新回测。

### L.1 整理中发现的其他不一致或过时之处

| # | 文档描述 | 代码或结果 | 判断 |
|---|---|---|---|
| 1 | `NI-C-003/stage_c_report.md:5` 写“标签为不减 α 的残差（V1，NI-B-002）” | 实验卡 `config/news_impact/NI-C-003.yaml` 的 inputs 为 `stage_b_exp_id: NI-B-004`；NI-B-002 在复现检查中失败，未产生数值（登记表第 9 行） | **不一致**（报告文字） |
| 2 | `research/news_only_directional_results.md:20-21`、`:36`：Monthly Short-Only / Long-Short 只算到 2023-04-28 | Method A 续算后 27/27 条 FRC 中断路径完整到 2025-12-31（`MA/research_report.md:3`） | 原文档已过时，原结果按规则保留 |
| 3 | `notes1.md:33-34`：2010–2020 Annual 214.23%、2021–2025 Annual 262.76% | 冻结连续路径切片为 230.79% / 255.42%（`FZ/subperiod_metrics.csv`） | **不一致**（不同运行版本） |
| 4 | `research/strategy_design.md:15-17`（与 `method/strategy_design.md` 相同）：Price-Only 为每周 12–2 多空 | `AGENTS.md:72`：Intermediate 12–7 Annual Long-Only | **不一致**（该文档自称“初始约定”） |
| 5 | AGENTS 冻结行 CAGR 0.16655（16.66%） | PX 运行读取同一路径后重算为 0.16652（16.65%，`PX-001-S2R2/metrics.csv` → frozen_benchmark） | 0.003 pp 差，来自计算窗口或约定差异，冻结值以 16.66% 为准 |
| 6 | `config/news_only_backtest.json:10` 的 ablations 为 directional、novelty、attention | 结果另有 delay1，在 `method/news_only_evaluation.py:156` 硬编码加入 | 文档与配置未列出 delay1 |
| 7 | sec_insiders（Form4）作为 2010–2025 固定来源 | 2024、2025 年选中记录为 0（`NO/validation/all_firm_source_mapping_rates.csv`）；`news_only_directional_results.md` 未提及 | **未披露的数据缺口** |
| 8 | `research/NEWS_IMPACT_FINAL_NOTE.md` 被称为“最终研究说明” | 第 1 行自述“草稿，待审阅” | 状态需在汇报中注明 |
