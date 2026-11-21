**Objective:** 根据 Michael 教授的建议，验证 Price-Only Short Selection、Rebound Risk、Beta Control 和 Portfolio Construction。

## 1. 排除的假设（DROP）

| 假设 | 实验结果 | 决策 |
|---|---|---|
| Bottom 10 可以直接用于做空 | 未来 63 日平均总收益 +3.53%，空头净收益不理想 | **DROP** |
| Recent-6M Veto 能防止反弹 | 被否决组的极端正残差比例反而较低 | **DROP** |
| Dynamic Beta Neutral 能提高收益 | Beta 0.124 → 0.005，但累计收益 +0.62% → −35.06% | **DROP** |
| Covariance Allocation 优于简单配置 | 无独立收益优势，平均 16 pp 空头敞口由指数补足 | **DROP** |
| Low Upside Beta 一定更适合做空 | High Beta 组未来平均残差更负 | **REJECT** 简单低 Beta 规则 |

## 2. 确认的发现（CONFIRMED / KEEP）

| 发现 | 实验证据 | 决策 |
|---|---|---|
| Long / Short 应采用不同信号 | Residual Momentum 与 Bottom 10 仅 56.8% 重叠，观察到 +1.69 pp 年化日均收益改善 | **KEEP Residual Momentum** |
| Bottom 10 存在未来相对弱势 | 未来 21/63/126 日平均市场残差 −0.14% / −1.40% / −3.75% | **CONFIRMED** |
| Short 存在显著 Rebound Risk | 未来 63 日正残差超过 20% 的比例 12.78% | **CONFIRMED** |
| Upside Beta 存在收益与风险权衡 | High Beta 平均残差 −2.16%，反弹率 11.95%；Low Beta −0.32%，9.81% | **KEEP as Risk Feature** |
| Dollar Neutral ≠ Beta Neutral | 动态对冲使实现 Beta 0.124 → 0.005 | **CONFIRMED** |
| Beta Neutral 不保证更高收益 | 对冲后收益下降，部分组合最大回撤加深 | **CONFIRMED** |

## 3. 未解决的问题（OPEN）

| 问题 | 当前限制 | 处理 |
|---|---|---|
| Residual Momentum 能否产生稳定 Short Alpha？ | +1.69 pp 改善，但 95% CI [−1.72, +5.17] | **KEEP，暂停调参** |
| 高 IVOL 应排除还是降低权重？ | 排除法情景收益改善，但指数补足敞口影响未分离 | **DEFER** |
| Upside Beta Screen 是否优于 Index Hedge？ | 累计收益 +23.17% vs +0.62%，但 MDD −52.13% vs −28.53% | **KEEP as Benchmark** |
| 真实借券成本影响多大？ | Borrow Fee / Availability / Recall 数据不足 | **DEFER** |
| 个股空头完整净收益如何？ | 部分严格路径于 2023-03-10 截止，退市收益缺失 | **OPEN** |
| Regime Model 是否改善 Momentum Crash？ | 尚未比较 Markov 与简单滞后 Volatility / Drawdown Rule | **DEFER** |

## 4. Michael 教授建议的验证情况

| 教授建议 | 今天的研究结果 | 状态 |
|---|---|---|
| Long / Short Asymmetry | Bottom 10 不适合作为当前最终空头；Residual Momentum 有改善 | **TESTED** |
| Forecasting / Costs / Construction 分离 | 分析未来残差、Short P&L、交易与对冲成本 | **TESTED** |
| Controlled Comparison | Original Bottom 10、Index Hedge、Upside Beta Screen | **TESTED** |
| Momentum Crash / Rebound Risk | 分析极端正残差、Upside Beta 和 Short Loss | **TESTED** |
| Joint Allocation / Beta Control | Beta Neutral 有效降低 Beta，但损害收益 | **TESTED** |
| Walk-Forward / Bootstrap | 因果估计及配对 Bootstrap，缺少独立测试集 | **PARTIAL** |
| Regime Incremental Value | Markov vs Simple Rule 尚未测试 | **NOT TESTED** |
| News-Only / Combined | RavenPack 尚未进入实证 | **NEXT** |

## 5. 重要发现

### Finding 1 — Relative Underperformance ≠ Profitable Short

| Horizon | Bottom 10 Total Return | Market Residual |
|---|---:|---:|
| 1M | +1.41% | −0.14% |
| 3M | +3.53% | −1.40% |
| 6M | +5.93% | −3.75% |

- Bottom 10 平均跑输市场，但仍然上涨。
- 负 Residual Return 不等于个股空头净利润。
- 必须将 Short Forecasting 与 Hedge Performance 分开评价。

### Finding 2 — Residual Momentum 改善 Short Selection

- 与原始 Bottom 10 平均重叠仅 56.8%。
- 观察到 +1.69 pp 年化平均日收益改善，并非 CAGR 改善。
- **决策：KEEP，作为后续 Price-Only Short Signal 候选。**

### Finding 3 — Upside Beta 同时影响收益与尾部风险

| 未来 63 日 | Low Upside Beta | High Upside Beta |
|---|---:|---:|
| Mean Residual Return | −0.32% | −2.16% |
| Positive Residual >20% | 9.81% | 11.95% |

- 高 Upside Beta 股票平均残差更负，但极端反弹率更高。
- 直接剔除高 Beta 可能同时损失潜在收益。
- **决策：保留 Upside Beta 作为 Tail Risk Feature，不作为唯一筛选规则。**

### Finding 4 — Dynamic Beta Neutral 降低 Beta，但损害收益

- Realized Beta：0.124 → 0.005。
- Cumulative Return：+0.62% → −35.06%。
- **决策：DROP 作为当前收益增强策略。**

### Finding 5 — Volatility Matching 的杠杆问题

- 15% Ex-Ante Volatility Matching 下，部分策略收益差为正。
- 最大 Gross Exposure 达 4.41×，融资成本未知。
- **决策：只用于公平的风险比较，不采用无约束杠杆策略。**

## 6. 研究决策（KEEP / DROP / DEFER）

| Decision | Method |
|---|---|
| **KEEP** | Residual Momentum — Short Ranking 候选 |
| **KEEP** | Upside Beta / Extreme Positive Residual — Tail Risk Diagnostics |
| **KEEP** | S&P 500 Index Hedge — Controlled Benchmark |
| **DROP** | Original Bottom 10 作为最终 Short Model |
| **DROP** | Recent-6M Veto 当前规则 |
| **DROP** | Dynamic Beta Neutral 作为收益增强策略 |
| **DROP** | 当前 Covariance Allocation |
| **DEFER** | IVOL 最优配置、Short Crowding、Borrow Constraints |
| **DEFER** | Markov Regime Model |

## 7. 数据与回测限制

- 使用 CRSP 历史 S&P 500 成分股，避免使用当前成分股回填历史。
- 部分个股空头在 2023-03-13 因退市收益缺失中断。
- −30%、−55%、−100% Delisting Return 均为假设情景，不代表真实观测。
- Borrow Availability 假设可借；真实 Borrow Fee、Recall 和 Financing 数据不足。
- 部分 Volatility-Matched Portfolio 使用过高杠杆。
- 2010–2025 已被多次用于模型研究，尚无独立 Untouched Test Period。

## 8. 下一步（NEXT）

1. **Freeze Price-Only Short Research：** 不继续增加过滤器或优化参数，保留已有结果。
2. **RavenPack Audit：** 检查 WRDS 新闻时间戳、PERMNO Mapping、Coverage 和字段定义。
3. **News Feature Research：** Sentiment、Novelty、Relevance、Event Type、Sentiment Change、Initial Price Response、Signal Decay。
4. **Asymmetric News Forecasting：** 分别研究 Positive / Negative News 对未来收益和反弹风险的作用。
5. **Controlled Comparison：** 比较 Price-Only、News-Only、Combined Models，并做 Feature Ablation。
6. **Final Portfolio Decision：** 根据净收益、风险和实施成本选择 Long-Only、Selective Short 或 Index Hedge，不强制 Beta Neutral。

## 9. Core Findings & Final Decision

**CONFIRMED**
- Bottom 10 具有未来相对弱势，但不等于可盈利的 Short Strategy。
- Residual Momentum 在样本中改善了 Short Selection。
- Upside Beta 同时关联负残差收益机会和正向尾部风险。
- Dollar Neutral 不等于 Beta Neutral。
- 更严格 Beta Neutral 未改善当前策略的投资表现。

**DROPPED**
- 原始 Bottom 10 直接作为最终空头策略。
- Recent-6M Veto 当前规则。
- 通过无限杠杆或复杂配置追求更高回测收益。

**FINAL DECISION**

**暂停 Price-Only Short Optimization。保留 Residual Momentum、Upside Beta 与 Index Hedge 的对照结果，下一阶段转向 RavenPack News Forecasting。**

**Core Insight:** *A successful long momentum ranking does not automatically produce profitable shorts. Short-side value depends on independent return prediction, rebound risk, and implementation costs.*