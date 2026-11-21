# Event-Level News Diagnostics — actual run

Native event candidates: 314,139; firms: 502; valid initial market windows: 314,138; valid late windows: 313,585.

Original census confirms 39,118,395 RavenPack physical observations, 30,583,429 missing ESS (78.18%); nonmissing 21.82%. This is not an independent economic-event count.

## Units, extraction and PIT
Existing caches preserve company-date counts, not event identities/taxonomy/precise timestamps. The new extraction targets six company sources and excludes macro tables and all raw text. Native story/entity/event-index, CIQ keydev, accession, transcript and analyst/period/activation identities are retained. Only identical native identities merge. Cross-source facts, material updates and conflicting narratives cannot be certified from these structured fields; cluster_uncertain remains true. N therefore counts native candidates; independent economic-event counts are unknown. No same-company/category proximity merge is performed.

Version A projects only admitted conservative metadata/form classifications; unverified taxonomy/ESS do not enter A. No STRICT source mapping/annotation certification is invented. Version B uses archived annotations retrospectively. Initial source/story/update counts are 1/1/0; future total source counts are explicitly final-only. Source record availability is not inferred from CRSP settlement dates.

## Return alignment
Actual XNYS closes, DST and early closes determine first reaction and next-close eligibility. Intraday daily returns mix pre/post-release response. SEC uses the existing conservative dissemination-day bound, not a fabricated precise public release; CIQ entry and transcript header clocks are not asserted first-publication times. IBES activation date retains a date-only conservative bound. Forward returns start after the next eligible execution close (reaction day +2). Fixed event CAR is a sum of daily abnormal returns, not a tradable HPR. HPR compounds total returns separately. Industry adjustment uses lagged historical daily SIC2 and at least five other observed-return PIT S&P peers. This is an exploratory available-peer benchmark, not a certified complete tradable industry index; peer missingness can affect it. Market adjustment subtracts the index return and does not establish beta neutrality. Market benchmark is S&P 500 Total Return.

Method A verified terminal outcomes are recognized once at their evidenced economic endpoint; subsequent hypothetical holding-period wealth is zero-interest cash, not forward-filled stock prices. Ordinary MP/P1 recovery supports economic HPR only for complete covered intervals; daily CAR remains missing when individual daily returns cannot be reconstructed; partial gaps, unknown actions and unverified terminal periods remain unresolved. Post-2025 windows are right censored.

## Inference and results
The matrix and all tests were fixed in prespecified_tests.json. Exact medians and company/month two-way clustered standard errors are reported; finite-cluster t confidence intervals and global Benjamini–Hochberg q-values and arbitrary-dependence Benjamini–Yekutieli sensitivity accompany all eligible tests. Overlap across month boundaries, few historical regimes and uncertain cross-source fact identity limit inference. Statistical association does not establish causal pricing or a tradable edge. Regression uses equal-weight issuer/day/category cells, observed ESS only, composite year/SIC2/lagged-size controls, initial-reaction interaction, and issuer/month clustered covariance. Missing ESS is never assigned sentiment zero.

FDR-significant followup matrix cells: 0. Complete details and every nonsignificant/insufficient cell are retained in statistical_tests.csv.

## Required conclusions and next step
Announcement, drift and reversal should be distinguished using the signed, FDR-adjusted window-specific results, not the sign of an uncorrected mean. An FDR-supported direction-consistent followup association is a candidate drift mechanism; a statistically supported opposite followup is a candidate reversal, not proof of mispricing. Initial reaction groups become known only after day +1 close and cannot be historical features before then.
ESS missingness is structurally nonrandom if year/category/relevance/lagged-size tables differ, but these coverage associations cannot alone establish the counterfactual first model bias or causality. Incremental ESS and taxonomy associations are in incremental_explanatory_regressions.csv; they are explanatory sample associations, not new trained trading models.
Novelty comparisons use the original vendor similarity-days proxy; source propagation, first true disclosure, material updates and conflicts remain unidentifiable. No additional explanatory value of those unavailable facts is claimed.
2022–2025 has already been inspected in previous backtests and is not a pristine holdout. Associations are reported separately in both periods; no future return changes an original event direction. No learned event-type mapping or new strategy is produced.
There is not yet sufficient evidence from this candidate-only, retrospective design to authorize a second trading strategy. Prioritize validating economic fact clusters, source-specific vintages and replicated category effects; do not pick a new category based on the largest mean/CAGR.

## Deliverables and limitations
event_master.parquet and event_return_panel.parquet are partitioned Parquet datasets, readable with Arrow/DuckDB. Per-source/period state supports restart; source_coverage.csv distinguishes failed, absent-linked and completed blocks. No raw news text or CRSP history is persisted. Endpoint statistics are retained separately. The final curves use all 69 observed trading days on a fixed full-window cohort, reuse cached one-session returns and query only missing stock/date pairs. Simultaneous conservative cluster bands and changing-cohort limitations are in daily_curve_audit.json. Economic HPR sensitivity retains verified outcomes where daily CAR cannot be observed. Missing material-update and cross-source diffusion identification are explicit unfinished items.

## Direct answers to the ten research questions

1. Drift: 0 category/direction/horizon/benchmark combinations retain direction-consistent significance in both time splits and both month/quarter cluster specifications. Full list: objective_conclusions.json; all tested cells, not just successes, remain in CSV. This concerns native candidates, not proven independent economic shocks.

2. Initial adjustment: significant initial-reaction types are . Failure to reject later effects is not proof that pricing is complete.

3. Reversal: 0 FDR-significant initial-reaction-conditioned followup cells have the opposite sign from a strong initial reaction. These are conditional descriptive associations and do not prove a tradable reversal.

4. ESS incremental association: 0 model/period/window cells pass global FDR after the stated controls; estimates and directions are retained in objective_conclusions.json. This is not independent causal or out-of-sample predictive proof.

5. ESS coverage: native-candidate nonmissing fractions range from 10.81% to 24.27% across years. Original history.aggregate_ravenpack explicitly pooled NULL ESS and zero ESS into its neutral aggregate; missing items still contributed total news activity and the prior-252-session denominator, but not signed numerator. This is information loss/possible structural attenuation, not evidence that all missing-news rows were discarded or that they were bearish. Counterfactual performance bias is not identified.

6. Event type beyond sentiment: 0 controlled joint tests pass global FDR. Statistical explanatory value alone does not establish superiority of an event-type trading signal.

7. Initial reaction: 0 main-effect and 0 ESS-interaction cells pass global FDR. These predictors are observed after the initial response window, not at first disclosure.

8. Novelty: 0 controlled proxy cells pass global FDR. True first disclosure, economic reprints, material updates and cross-source fact diffusion are not identifiable from these native metadata fields; no incremental effect is claimed for the unavailable variables.

9. Time stability: 0 drift combinations meet the fixed replication rule; 2022–2025 is previously observed, not a clean holdout. Training labels are required to mature before 2022.

10. Second News-Only model: not yet justified as a verified tradable strategy. Replicated cells are candidates for better fact/vintage validation, not a ranked parameter search. Do not optimize a portfolio from these exploratory means.
