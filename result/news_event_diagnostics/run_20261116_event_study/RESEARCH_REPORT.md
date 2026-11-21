# Event-Level News Diagnostics — actual run

Native event candidates: 44,949,960; firms: 829; valid initial market windows: 44,932,841; valid late windows: 44,016,301.

Original census confirms 39,118,395 RavenPack physical observations, 30,583,429 missing ESS (78.18%); nonmissing 21.82%. This is not an independent economic-event count.

## Units, extraction and PIT
Existing caches preserve company-date counts, not event identities/taxonomy/precise timestamps. The new extraction targets six company sources and excludes macro tables and all raw text. Native story/entity/event-index, CIQ keydev, accession, transcript and analyst/period/activation identities are retained. Only identical native identities merge. Cross-source facts, material updates and conflicting narratives cannot be certified from these structured fields; cluster_uncertain remains true. N therefore counts native candidates; independent economic-event counts are unknown. No same-company/category proximity merge is performed.

Version A projects only admitted conservative metadata/form classifications; unverified taxonomy/ESS do not enter A. No STRICT source mapping/annotation certification is invented. Version B uses archived annotations retrospectively. Initial source/story/update counts are 1/1/0; future total source counts are explicitly final-only. Source record availability is not inferred from CRSP settlement dates.

## Return alignment
Actual XNYS closes, DST and early closes determine first reaction and next-close eligibility. Intraday daily returns mix pre/post-release response. SEC uses the existing conservative dissemination-day bound, not a fabricated precise public release; CIQ entry and transcript header clocks are not asserted first-publication times. IBES activation date retains a date-only conservative bound. Forward returns start after the next eligible execution close (reaction day +2). Fixed event CAR is a sum of daily abnormal returns, not a tradable HPR. HPR compounds total returns separately. Industry adjustment uses lagged historical daily SIC2 and at least five other observed-return PIT S&P peers. This is an exploratory available-peer benchmark, not a certified complete tradable industry index; peer missingness can affect it. Market adjustment subtracts the index return and does not establish beta neutrality. Market benchmark is S&P 500 Total Return.

Method A verified terminal outcomes are recognized once at their evidenced economic endpoint; subsequent hypothetical holding-period wealth is zero-interest cash, not forward-filled stock prices. Ordinary MP/P1 recovery supports economic HPR only for complete covered intervals; daily CAR remains missing when individual daily returns cannot be reconstructed; partial gaps, unknown actions and unverified terminal periods remain unresolved. Post-2025 windows are right censored.

## Inference and results
The matrix and all tests were fixed in prespecified_tests.json. Exact medians and company/month two-way clustered standard errors are reported; finite-cluster t confidence intervals and global Benjamini–Hochberg q-values and arbitrary-dependence Benjamini–Yekutieli sensitivity accompany all eligible tests. Overlap across month boundaries, few historical regimes and uncertain cross-source fact identity limit inference. Statistical association does not establish causal pricing or a tradable edge. Regression uses equal-weight issuer/day/category cells, observed ESS only, composite year/SIC2/lagged-size controls, initial-reaction interaction, and issuer/month clustered covariance. Missing ESS is never assigned sentiment zero.

FDR-significant followup matrix cells: 9. Complete details and every nonsignificant/insufficient cell are retained in statistical_tests.csv.
- B 2022_2025_previously_observed: Analyst Revisions, Neutral, late/industry: mean 1.8222%, q=0.001134, candidate N=179055.
- B 2022_2025_previously_observed: Management / Governance, Positive, late/market: mean -1.5256%, q=0.006064, candidate N=24033.
- B 2022_2025_previously_observed: Analyst Revisions, Neutral, medium/industry: mean 0.6780%, q=0.01006, candidate N=189785.
- B 2010_2021: Financing / Capital Structure, Neutral, early/industry: mean 0.1225%, q=0.0127, candidate N=264158.
- B 2010_2021: Financing / Capital Structure, Neutral, early/market: mean 0.1333%, q=0.02418, candidate N=282071.
- B 2022_2025_previously_observed: Earnings / Guidance, Neutral, late/market: mean -1.0720%, q=0.02799, candidate N=193692.
- B 2010_2021: Financing / Capital Structure, Neutral, medium/market: mean 0.5215%, q=0.03317, candidate N=280041.
- B 2022_2025_previously_observed: Analyst Revisions, Neutral, early/industry: mean 0.2163%, q=0.03799, candidate N=193374.
- B 2010_2021: Financing / Capital Structure, Neutral, late/industry: mean 1.0422%, q=0.04625, candidate N=257088.

## Required conclusions and next step
Announcement, drift and reversal should be distinguished using the signed, FDR-adjusted window-specific results, not the sign of an uncorrected mean. An FDR-supported direction-consistent followup association is a candidate drift mechanism; a statistically supported opposite followup is a candidate reversal, not proof of mispricing. Initial reaction groups become known only after day +1 close and cannot be historical features before then.
ESS missingness is structurally nonrandom if year/category/relevance/lagged-size tables differ, but these coverage associations cannot alone establish the counterfactual first model bias or causality. Incremental ESS and taxonomy associations are in incremental_explanatory_regressions.csv; they are explanatory sample associations, not new trained trading models.
Novelty comparisons use the original vendor similarity-days proxy; source propagation, first true disclosure, material updates and conflicts remain unidentifiable. No additional explanatory value of those unavailable facts is claimed.
2022–2025 has already been inspected in previous backtests and is not a pristine holdout. Associations are reported separately in both periods; no future return changes an original event direction. No learned event-type mapping or new strategy is produced.
There is not yet sufficient evidence from this candidate-only, retrospective design to authorize a second trading strategy. Prioritize validating economic fact clusters, source-specific vintages and replicated category effects; do not pick a new category based on the largest mean/CAGR.

## Deliverables and limitations
event_master.parquet and event_return_panel.parquet are partitioned Parquet datasets, readable with Arrow/DuckDB. Per-source/period state supports restart; source_coverage.csv distinguishes failed, absent-linked and completed blocks. No raw news text or CRSP history is persisted. Endpoint statistics are retained separately. The final curves use all 69 observed trading days on a fixed full-window cohort, reuse cached one-session returns and query only missing stock/date pairs. Simultaneous conservative cluster bands and changing-cohort limitations are in daily_curve_audit.json. Economic HPR sensitivity retains verified outcomes where daily CAR cannot be observed. Missing material-update and cross-source diffusion identification are explicit unfinished items.

I/B/E/S detail records are forecast observations, not verified analyst revisions or earnings surprises. Without comparable prior forecasts and unit/currency/share-basis evidence, their category remains Other / Unclassified and direction Unknown. RavenPack vendor-tagged analyst revision candidates remain retrospective.

Terminal-value evidence is not proof of executable liquidation or cash receipt. Primary matrices and daily curves exclude windows requiring modeled post-terminal cash conversion. Original modeled wealth labels and known economic losses remain preserved, with *_cash_days and explicit assumption statuses; terminal_cash_continuation_sensitivity.csv reports zero-interest continuation separately. This exclusion can affect coverage and must not be interpreted as evidence that failed firms had no loss.

## Direct answers to the ten research questions

1. Drift: 0 category/direction/horizon/benchmark combinations retain direction-consistent significance in both time splits and both month/quarter cluster specifications. Full list: objective_conclusions.json; all tested cells, not just successes, remain in CSV. This concerns native candidates, not proven independent economic shocks.

2. Initial adjustment: significant initial-reaction types are Analyst Revisions, Earnings / Guidance, Financing / Capital Structure, Insider Transactions, M&A / Restructuring, Management / Governance, Operations / Demand / Customers, Other / Unclassified. Failure to reject later effects is not proof that pricing is complete.

3. Reversal: 1 FDR-significant initial-reaction-conditioned followup cells have the opposite sign from a strong initial reaction. Types: Analyst Revisions. Full cells: conditional_reversal_cells.csv. These are conditional descriptive associations and do not prove a tradable reversal.

4. ESS incremental association: 1 model/period/window cells pass global FDR after the stated controls; estimates and directions are retained in objective_conclusions.json. This is not independent causal or out-of-sample predictive proof.

5. ESS coverage: native-candidate nonmissing fractions range from 18.68% to 26.19% across years. Original history.aggregate_ravenpack explicitly pooled NULL ESS and zero ESS into its neutral aggregate; missing items still contributed total news activity and the prior-252-session denominator, but not signed numerator. This is information loss/possible structural attenuation, not evidence that all missing-news rows were discarded or that they were bearish. Counterfactual performance bias is not identified.

6. Event type beyond sentiment: 2 controlled joint tests pass global FDR. Statistical explanatory value alone does not establish superiority of an event-type trading signal.

7. Initial reaction: 1 main-effect and 0 ESS-interaction cells pass global FDR. These predictors are observed after the initial response window, not at first disclosure.

8. Novelty: 0 controlled proxy cells pass global FDR. True first disclosure, economic reprints, material updates and cross-source fact diffusion are not identifiable from these native metadata fields; no incremental effect is claimed for the unavailable variables.

9. Time stability: 0 drift combinations meet the fixed replication rule; 2022–2025 is previously observed, not a clean holdout. Training labels are required to mature before 2022.

10. Second News-Only model: not yet justified as a verified tradable strategy. Replicated cells are candidates for better fact/vintage validation, not a ranked parameter search. Do not optimize a portfolio from these exploratory means.

## Additional signal-composition audit

In this diagnostic RavenPack native cohort, all 29,821,526 raw-ESS-missing candidates also have no raw subtype. This co-missingness must not be interpreted automatically as a sentiment value that could have been recovered. The descriptive heatmap therefore measures joint taxonomy/analytics availability as well as sentiment coverage. Raw ESS exists for 60.16% of relevance >=90 records and 9.25% below 90; these are raw-field presence rates, not STRICT/PIT admission rates.

At least 1,893,287 scored native candidates carry the vendor labels stock-gain or stock-loss, 22.46% of the 8,428,278 raw-ESS-present candidates in this diagnostic cohort. The original history.aggregate_ravenpack implementation aggregates score signs without excluding those categories. This is a concrete risk of contemporaneous/endogenous price reporting, not proof that news predicted the price movement. The exact fraction and performance contribution in the original backtest population have not been identified. No category was removed and no strategy was rerun.

Other / Unclassified also contains retained revenue, partnership and conference-call subtypes not mapped by the fixed initial taxonomy. They were not reclassified after seeing outcomes. Any richer mapping should be specified independently before a new analysis.

The reported 829 company units and firm clusters use historical PERMNO as a security/company proxy, not a verified count of distinct legal issuers or economic facts. Related share classes and issuer transitions remain a limitation.

## Implementation and verification

- Entry: `experiments/run_news_event_diagnostics.py`.
- Configuration: `config/news_event_diagnostics.json`.
- Data and audit: `data/news/event_diagnostics.py`, `data/news/event_date_repair.py`, `data/news/event_source_repair.py`, `data/news/event_validation.py`.
- Returns and statistics: `method/news_event_returns.py`, `method/news_event_study.py`, `method/news_event_statistics.py`, `method/news_event_curves.py`.
- Tests: `tests/test_news_event_diagnostics.py`.
- Documentation and setup: `data/news/docs/EVENT_DIAGNOSTICS.md`, `AGENTS.md`, `requirements.txt`, `.gitignore`.

The full offline suite passed 177 tests; log: logs/news_event_full_regression_final.log. Final real-data validation passed for 507 paired parts and 44,949,960 unique native IDs. All 3,868 protected original News, Method A and frozen Price files retained their SHA-256 hashes. Existing unrelated Git differences in data/collect.py and method/engine.py predate this task; this task did not edit them. No historical portfolio backtest, model training or parameter optimization was performed.

For artifact-only recovery use `python experiments/run_news_event_diagnostics.py --finalize-only --output result/news_event_diagnostics/run_20261116_event_study`. It verifies the completed statistics cache rather than recomputing the statistical study; unchanged daily curves are reused. `--analysis-only` recomputes statistics from cleaned event caches. Do not restart historical extraction merely to read these results.
