# WRDS News Pipeline — field-level PIT repair v2

This section is the current contract. The v1 design and old smoke snapshot below are retained as historical context; the old single availability/version gate is superseded for the production source profiles. The frozen Price-Only benchmark, its configuration, code and saved results are unchanged and are never rerun by this entry point.

## Current implementation and evidence

Existing modules are extended in place. `data/news/pit.py` adds `assess_row`, `attach_pit`, `fields_asof`, `project_tier`, and `sec_availability`; `model.get_history_asof` accepts `evidence_level` and `field_group`. `mapping.target_universe_links` reverses official historical links from actual S&P members; `adapters.enrich_related` attaches real related records instead of only counting permissions. `features.event_candidates`, `tiered_company_features`, `tiered_category_features`, and `observed_price_context` emit actual data-derived values. `audit.write_field_audit` measures real feature production and independent blockers. Evidence and uncertainty are documented in `PIT_EVIDENCE.md`.

## Independent PIT dimensions

Keep `publication_time`, `vendor_received_or_entered_time`, `content_version_time`, `historical_mapping_evidence`, `trading_usable_time`, `pit_evidence_level`, `pit_exclusion_reason`, and `field_pit` independently. `field_pit` grades receipt clock, event metadata, mapping, sentiment, relevance, novelty, event type, numerical and semantic groups separately. `pit_conditions` gives independent exclusion counts. Unknown publication time stays missing; a conservative bound is stored only in `trading_usable_time` with `conservative_assumptions`.

Three evidence levels are separate: STRICT, CONSERVATIVE, EXPLORATORY. An unknown text version does not delete verified metadata. Conversely, an overall metadata grade is not permission to consume every raw column. STRICT/CONSERVATIVE projected views whitelist allowed groups and remove raw payloads. The main historical event feature CSV masks unknown-version derived text/numeric fields; `exploratory_observed_features.csv` contains separately labeled current observations without a historical usable time.

Source rules:

- RavenPack timestamp is original server receipt, not publication or proof of analysis delivery. Receipt-clock evidence is evaluated separately. Historical entity annotations, source-partition selection, scores and content versions remain uncertified; record observations are CONSERVATIVE, and sentiment/text are not backfilled.
- CIQ entry controls metadata arrival. Old announcement dates cannot move backfilled records into earlier history. The policy waits until the next XNYS open after the entry/announcement day has finished. SPEFFECTIVEDATE/SPTODATE are retained raw; their specific WRDS semantics and timezone are not certified. Modification time is retained independently; current text is EXPLORATORY, including when modification is later than the cutoff.
- SEC accepts original header times under the documented Eastern-clock convention. A regular after-17:30 filing uses the following SEC business day; Forms 3/4/5 follow the long-established exception. SEC holidays use the federal business calendar, not the stock-exchange calendar. A later reported publication date delays the bound. The explicit conservative policy waits until the XNYS open after that entire disclosure day, so it overdelays rather than claiming measured public latency. Filing/report dates are not interchanged. Original-accession text/nonderivative transaction assumptions are CONSERVATIVE, not STRICT. Header/search-clock disagreements block alignment.
- IBES review time is not revision time. The US unadjusted detail's activation date is retained with an explicit next-XNYS-open-after-date policy; no precise activation timezone is guessed. Value versions, units, currency/share basis compatibility and a truly prior consensus still gate numerical surprise independently.
- Transcript detail uses actual company IDs and UTC header creation time. Creation metadata has its own conservative bound; component publication/revision uncertainty excludes that text from historical semantic features, but not the header metadata. Speaker/order/type and actual prefix coverage are preserved.

No rule generates a supposedly observed timestamp merely to improve qualification rates. Conservative delays are fixed transparency policies, not optimized predictors or assertions of historical feed latency.

## Targeted historical identity mapping

`DataAccess.membership` supplies actual S&P membership intervals; source queries are restricted to official IDs for the research target. RP uses the existing historical CUSIP/name/member intersection. CIQ company/GVKEY and SEC CIK/GVKEY use official date intervals plus CCM LC/LU links. IBES uses the historical vendor ticker in ibcrsphist, never a current exchange ticker. Official links intersect membership intervals before event matching.

Separate `successful_unique_mapping`, `ambiguous_mapping`, `historical_interval_only`, `mapping_unresolved`, `macro_no_permno_required` in `mapping_classification`. Unique interval matching is a referential success, not proof of historical public knowledge. Without known-at evidence it remains CONSERVATIVE. Every active security candidate is preserved; overlapping classes do not get an arbitrary first PERMNO. Macro documents need no PERMNO.

`universe_mapping_coverage.csv` measures links across **all** target PERMNOs. `mapping_rates.csv` measures the conditional success rate of actual selected records. They are not interchangeable. Many CIQ official links have NULL boundaries; these are not assigned fabricated open intervals. The alternative official security-level table was inspected and had the same issue in the checked sample. CIQ historical target coverage can remain limited even when every obtained row maps uniquely.

## Warm-up and real feature branches

Default price initialization is at least 18 months and is read once through the unchanged CRSP interface. True XNYS sessions are reindexed in memory. No missing or P-series return is filled or split into invented daily returns. Only research-date derived features are exported.

Fixed, nonoptimized contexts: prior 20/252-session annualized volatility, 20/60/252-session total-return-wealth moving averages and relative-to-MA values, abnormal return relative to prior mean and observed S&P total return, and abnormal volume relative to prior 20-session moments. Return-wealth segments break at missing/multiperiod observations; a complete new window is required afterwards. Wealth MA scales are arbitrary within segments, so relative-to-MA is the scale-free candidate. Missing observations and pre-listing/unavailable history remain explicit; the code does not pull future observations or silently widen rolling definitions. `price_warmup_coverage.csv` records required/valid observations and gaps.

Bounded real payloads are wired into the existing branches:

- RP raw analytics remain independently graded; no sentiment normalization is inferred.
- CIQ current summaries are actually purified and counted only in EXPLORATORY observations when their history is unknown.
- Transcript components are fetched for actual targeted header IDs, preserve speaker/order/type, and record global row-limit/prefix truncation and enriched-parent counts.
- SEC original-accession prefixes feed traceable semantic candidates; they are not represented as entire documents.
- Form 4 complete sampled-accession nonderivative rows provide observed market P/S transaction counts and separate raw reported share observations (not summed across unverified security classes). No shares/float ratio without a verified denominator.
- IBES observed unadjusted EPS values have current numeric candidates but no historical value/surprise feature without version, unit and prior-consensus evidence.

Semantic candidates are transparent character/numeric-mention/negation/guidance/risk counts, not model outputs. Blank text and absent numeric payloads count as zero generated branch features, not successful generation. Raw text is never persisted. Unknown versions stay outside historical company-date and category aggregations. No model, embeddings, optimized weights or portfolio backtest is run.

## Coverage, outputs and validation

The complete target member/date panel remains in memory; its coverage index is saved separately as `company_date_coverage_panel.csv`. `company_date_candidate_panel.csv` contains actual nonempty historical candidate rows; it is not passed off as a complete covered news panel. `price_context_qc.csv` contains research-date derived contexts. Missing news coverage stays unknown: a bounded sample or a mapping match alone cannot establish No-News. News/no-news price-movement labels are set only for actually evidenced states.

Primary additional reports: `source_raw_counts.csv`, `source_feature_counts.csv`, `event_level_candidate_features.csv`, `exploratory_observed_features.csv`, `mapping_rates.csv`, `mapping_records_audit.csv`, `universe_mapping_coverage.csv`, `field_level_pit_audit.csv`, `pit_independent_exclusions.csv`, `news_coverage_rates.csv`, `price_warmup_coverage.csv`, `ciq_version_evidence.csv`, `before_after_validation.json`. The standard five-stage reports remain. Exact source filters (ordinary SEC 10-K/10-Q/8-K plus amendments; Form 4 separately) and row caps are recorded. Prior annual presence-probe evidence is reused with its original path and `new_run_requeried=False`; this targeted validation does not repeat the old full-year audit.

Entry remains `python scripts/run_news_pipeline.py --smoke`, settings remain separate in `config/news_pipeline.json`. Latest audit is pointed to by `result/data_audit/news/latest_run.json`. Tests: `python -m unittest discover -s tests -v`; new cases are in `tests/test_news_field_pit.py`, including time/field separation, backfills, unknown SP dates, SEC late/dissemination holiday/DST rules, IBES REVIEW semantics, unknown transcript text, ambiguity, no blank semantic success, sufficient price initialization, price-gap isolation and future perturbations. The baseline comparison points to the original pre-repair audit, and count differences are not a statistical return comparison.

## Executed v2 acceptance snapshot

Final targeted run: `result/data_audit/news/field_pit_1794544687716277000/`, January 3–31, 2023. All 28 CSV reports were read back successfully. Offline regression: 112/112 tests passed (40 news tests; pre-repair full suite 98/98). Task-start SHA-256 comparison of 85 frozen implementation/configuration/result files found no changes; see `validation_results.json` and `frozen_integrity_audit.json`.

- 420 actual source rows, 60 from each of seven core sources. Overall record grades: STRICT 0, CONSERVATIVE 414, EXPLORATORY 6. The six late transcript header bounds fall beyond the cutoff. RP receipt-clock evidence alone does not upgrade its historical annotations or firm features to STRICT.
- Sampled firm records mapped uniquely: 360/360; macro rows needing no PERMNO: 60. Whole-target effective-interval link coverage: RP 484/504, CIQ KeyDev/transcripts 46/504, SEC/Form4 502/504, IBES 501/504. This is not historical known-at certification or full event coverage. CIQ unknown interval boundaries are not repaired with current identifiers.
- Historical event feature export: 414 permitted metadata observations; real conservative text candidates on 62 events and transaction-count candidates on 23 events. Historical company-date rows with actual features: 181; category-specific rows: 78. Most company-date rows are metadata arrival/count observations, not sentiment or predictive semantic features. Separate current-snapshot exploratory observations have text candidates on 302 events and numeric/raw-analytics candidates on 203; these are not historical signal qualification.
- Real related reads: 600 transcript component prefixes (15 enriched parents, truncated), 60 SEC filing prefixes (60 matching acceptance clocks), 42 nonderivative Form4 rows across 23 parents. No authorized full-history archive or complete transcript text coverage is claimed. Reported share quantities remain unaggregated until security class/share basis is verified.
- Price initialization: 2021-07-03 through the research window; 377 potential pre-study sessions. At least 252 valid prior observations for 501/504 securities, two insufficient and one with no prior returns. Research-date contexts: 10,080 rows; 252-day volatility/wealth MA available on 10,020. Membership-filtered company/date base: 10,061; missing price contexts remain missing. No confirmed No-News days; bounded-source coverage remains unknown. Identified-news rates are sample lower bounds in `news_coverage_rates.csv`.
- 50 total WRDS queries including catalog/permissions/link inspection; one price query and one benchmark return query. Final measured execution 31.43 seconds. Original v1 audit used 222 queries/48.55 seconds, but its dates, row caps and repeated annual probes differ: this is an operational comparison, not a controlled performance benchmark. Prior year probes retain their original provenance and were not reissued.
- STRICT remains blocked by unknown historical mapping knowledge dates and source-specific field-version evidence: RP analytics/entity-partition vintages; CIQ SP interval semantics/timezone and modified content; SEC WRDS timezone preservation and precise public availability/rendition; IBES activation timezone, estimate versions and units; transcript component publication/version. Independent counts are in `pit_independent_exclusions.csv`; overlapping causes must not be summed as disjoint records. No gate was weakened to manufacture strict records.

## Archived v1 design and smoke snapshot (superseded where noted above)

# WRDS News pipeline specification

## Scope and actual entry points

This is an extension of `data/`, not a new top-level pipeline. `data/collect.py` is imported read-only for `DataAccess`, historical membership/prices/names/mappings, `link_entities`, and the existing connection. Neither legacy `data/clean.py` nor `data/validate.py` is imported: they execute local-file operations at module import. No frozen Price implementation, configuration or result is changed or rerun.

Research range is 2010-01-01–2025-12-31. No post-2025 information is allowed into a historical feature. Only bounded live data and date-presence probes are authorized here, not full-text export, model fitting, parameter search, embeddings, trading signals, or backtesting. Pre-2010 warm-up is not automatically downloaded by this smoke entry point. Historical windows with inadequate observations say `insufficient_history`.

Actual modules:

| File | Responsibility |
|---|---|
| `data/news/adapters.py` | `SourceSpec`, `WRDSAdapter.inspect_schema/check_access/fetch/normalize/validate/year_probe`; `RelatedAdapter.fetch_for_ids`; `discover` |
| `data/news/sources.py` | Actual catalog-verified source profiles, revalidated at each use |
| `data/news/model.py` | Standard event model; original timestamp/zone/field lineage; `get_history_asof` |
| `data/news/timestamps.py` | `MarketClock.align/elapsed` using XNYS sessions, holidays, DST and half days |
| `data/news/mapping.py` | Existing RP/CRSP mapping wrapper, official historical CIQ/SEC/IBES link adapters, `map_events`, `get_entity_links_asof`, `cross_firm_edges` |
| `data/news/cleaning.py` | Stages 2–5, reversible text view and unoptimized numerical/semantic candidates |
| `data/news/pipeline.py` | `NewsPipeline.run`; in-memory stage views, snapshots, quarantine and counts |
| `data/news/features.py` | `to_company_date_panel`, `category_features`, comparable `numerical_surprise`, observed price context, separate future labels |
| `data/news/audit.py` | Text-free schema/count/hash/QC exports and actual source audit document |
| `config/news_pipeline.json` | Separate news-only date/limit/timeout/output settings; frozen `settings.json` only read for connection username |
| `scripts/run_news_pipeline.py` | Official bounded data-audit/smoke entry; `--smoke` required |
| `tests/test_news_pipeline.py` | Offline correctness matrix; no credentials required |

## API and data ownership

`WRDSAdapter(access, SourceSpec(...))` receives an existing `DataAccess` connection; it does not open a second one. Before final SQL, inspect actual catalog fields, validate identifiers, and check actual SELECT access. All values use SQL parameters. No `SELECT *`. Fetch is a generator with date chunks, server-side source-ID filters and a global row limit (1..10000); smoke uses 20/source. Related text uses <=20 rows, <=10 parent IDs and 512-character prefixes. Text stays in memory. The adapter only retries SQLSTATE class 08 connection failures, at most once; no permission/timeout retry loop. Connection-level statement timeout is 20 seconds for this entry point. Logging omits payloads and parameters and reports count/time/source/error type.

Discovery catalogs can expose unsubscribed products. Status READY requires validated availability, revision and historical entity knowledge evidence, not just readable rows. LIMITED indicates readable data with unresolved fields/coverage/PIT. UNAVAILABLE denotes actual denied access; there is no automatic sample-schema/vendor substitution. Schema/privilege results, exact source fields, related text checks and query timings are persisted in `schema_manifest.json`.

2010–2025 coverage audit executes a bounded presence probe of at most two rows per source/year. It is not a population row count, an exact earliest/latest date, a proof of uninterrupted coverage, or firm-level completeness. Denial, timeout, empty result and observed sample are distinct. Date-field meaning (vendor receipt, estimate activation, database entry etc.) is documented per source. Global first/last dates remain unverified instead of being fabricated from the smoke window. Sample min/max values are labeled as such. SOURCE_AUDIT.md is an account-specific audit; public product descriptions do not establish account subscription.

Public references: [WRDS RavenPack product catalog](https://wrds-www.wharton.upenn.edu/pages/about/data-vendors/ravenpack/) distinguishes RPA 1.0 and legacy products; [RavenPack's WRDS page](https://www.ravenpack.com/solutions/research/wrds) describes availability on WRDS. Neither certifies that current archive text/scores are byte-identical to historical delivery or certifies our entity-link knowledge dates. Score scales therefore remain raw; do not transplant another RavenPack edition's normalization.

## Standard event model and PIT rules

`source`, `source_record_id`, `source_event_id`, `source_entity_id`, `source_security_id`, `permno`, `event_type`, `event_time_utc`, `first_published_at_utc`, `vendor_available_at_utc`, `available_at_utc`, `updated_at_utc`, `record_version`, `session_label`, `headline`, `body_or_summary`, `sentiment_raw`, `relevance_raw`, `novelty_raw`, `source_type`, `mapping_status`, `coverage_status`, `quality_flags`, `provenance`.

Missing fields remain null. Each source timestamp retains its original value and original timezone separately. A timestamp column with UTC in its inspected name is parsed as UTC; unverified local times are retained raw and are not guessed. Event occurrence, announcement, publication, vendor availability and modification are distinct. CIQ announcement is not automatically called first-publication. `available_at_utc` is populated only for a source profile with certified availability semantics; it is no earlier than the maximum proven public/vendor/version-availability bound. Revision safety must independently be established. Current profiles retain unresolved evidence rather than promising strict real-time semantics.

IBES estimates use a composite event ID including historical vendor ID, estimator, analyst, period, measure and announcement fields; activation/revision fields identify records. Analysts' forecasts do not collapse into one current-ticker event. Macro database records use series+period and revision/message sequence, rather than one event per series forever. SEC accession versions/amendments are distinct; no unsupported amendment-to-original relation is invented.

`get_history_asof` selects only known safe versions visible at the requested instant. `pit_eligible` identifies historically usable rows even if later superseded; `strict_eligible` additionally identifies the latest safe version at the requested snapshot. The company-date API reconstructs visibility separately for every close; it must not reuse a final-version-only snapshot for earlier dates. Source/company/version IDs and all map relations remain explicit.

## Mandatory five-stage order

WRDS read and source audit → **1 Entity/time** → **2 micro dedup/relevance** → **3 Macro/Industry/Firm layers** → **4 text/numeric parallel branches** → **5 information/source candidates** → event/category/company-date outputs and QC.

### Stage 1: Entity Mapping & PIT Alignment

Use existing RP historical CUSIP + CRSP stocknames + point-in-time membership interval intersection. Additional read-only link adapters inspect official `ciq_common.wrds_gvkey`→`crsp_a_ccm.ccmxpf_lnkhist`, SEC `wrdssec_common.wciklink_gvkey`→CCM, and `wrdsapps_link_crsp_ibes.ibcrsphist`. Preserve all security classes and original link score/type metadata. No current-ticker matching. Effective intervals alone do not prove the date a relationship became known; absent known-at evidence yields `historical_interval_only`, excluded from strict firm features. Unknown/ambiguous relations are audited rather than assigned an arbitrary first PERMNO. Explicit verified multi-security links expand to separate affected securities; actor and mentioned entities are kept separate.

MarketClock uses actual XNYS opening/closing times and half days. Arrivals at or after close go to the next signal session; earliest execution is one trading session after that signal close. This is only information timing metadata, not a strategy or simulated order. Exact-at-close arrivals use a documented conservative next-close convention. Unknown availability is quarantined. Macro events do not need a natural PERMNO and are never force-copied to each stock.

### Stage 2: Micro Deduplication & Relevance

Exact normalized source-payload hash + security relation identifies technical replay. Only those duplicates merge, with removal audit. Same-event altered content is labeled `event_update`, identical replay/other-source identical text `event_reprint`; exact old content after 3 calendar days `old_news_restatement`. Similarity >=0.90 within three days is a **candidate connection**, not proof of duplicate facts: label `possible_event_update`, keep it. This threshold defines a transparent diagnostic rule, not an optimized predictive parameter. Empty text cannot establish identity. All views retain missing sentiment, short titles and missing bodies.

Each record's history uses only earlier/same-time available observations for its source entity; report 1-day, 3-day and last-10 counts, similarity and insufficient history. Multi-company events remain multi-company. Role-based relevance labels are `direct_subject`, `materially_related`, `incidental_mention`, `unresolved`; raw vendor relevance remains independent. Low relevance stays in the base. `unique_information_view` and `information_diffusion_view` are separate in-memory views; neither is a license to use quarantined records for strict features.

### Stage 3: Layers and Spillover

Eight multi-label economic themes are operations; macro/policy; earnings/management communication/expectations; management/insider activity; capital structure; M&A/restructuring; legal/regulatory/audit/governance; analyst/media/rumor. Explicit rule evidence is preserved; lexical classification is a candidate label with no claim of exhaustive economic understanding. Layers can simultaneously contain Macro, Industry and Firm-Specific. Raw layers are not statistically orthogonalized; this round fits no regression transformation.

`cross_firm_edges` requires effective dates and `edge_known_at` before the event and cutoff. Source/target company, relation type/strength and event-specific direction evidence remain separate. Supplier/customer/competitor alone does not set sign; lacking economic evidence leaves `unknown`. Undisclosed edges are present only in the edge audit, not usable spillovers. No current network backfill. The future consumer must explicitly join usable edges and target historical securities; there is no automatic same-signed sentiment propagation.

### Stage 4: Text Purification and Hybrid Branches

Raw source fields and text remain in memory; semantic text is a separate view. Default removal only replaces HTML tags with spaces, decodes entities, and normalizes horizontal whitespace while retaining line/paragraph structure. Original hash, raw offsets, reasons, rules and operations remain available for comparison. There is no default finance/legal/risk boilerplate deletion. Additional template rules are explicit source/document-specific patterns; update CLEANING_DECISIONS.md and add comparison tests before adding a lossy rule.

Negation, digits, units, conditions, names, risk factors, guidance, tables' contents and forward-looking language are preserved. Speaker/section/Item fields are preserved when supplied; no speaker labels are fabricated from header-only data. Transcript component and SEC full-text prefixes are permission probes; this round does not certify historical full-text publication or production document segmentation.

Numerical branch retains observed structured values and traceable number mentions. Currency, unit, share basis, fiscal period and prior expectation must match before `numerical_surprise` returns a difference. Missing expectation/basis/time stays NaN with reason; no EPS/revenue surprise, insider shares/float, buyback/capitalization or debt/assets ratio is fabricated from unavailable denominators. Mention extraction is not verified fact extraction. Text can be present without numeric data, and numeric metadata without text; neither absence deletes the event. No FinBERT, LLM, embeddings or trained semantic model is run.

### Stage 5: Information and Source Candidates

Preserve raw vendor sentiment/relevance/NIP and distinct similarity-days fields. Standardized continuous novelty stays missing until vendor scale/edition is verified. Preserve discrete diffusion labels and historical text similarity. `independent_fact_count` is unknown; `information_density_proxy` is a declared distinct numeric-mention count per nonempty paragraph, not verified independent facts, word length or total article count. Other candidates: source provenance/type, credibility metadata, as-of reprint/distinct-source/update counts, propagation per elapsed calendar second, elapsed trading seconds, company relevance and time since first disclosure. No media predictive weights are assigned. Information innovation and media diffusion remain separate.

## Outputs, coverage and missing returns

All five in-memory views retain raw/source field lineage and are accessible in `PipelineResult.views`. Aggregates come from strict historical views only; source absence, mapping ambiguity and unknown availability cannot turn into neutral news. `historical_base_panel` builds every PIT member×trading-date row. `to_company_date_panel` LEFT JOINs source-specific news; no-news rows survive. Known complete coverage + no event means `news_count=0`, `has_news=False`, sentiment NaN. No verified coverage means coverage_gap/source_unavailable/mapping_unknown and counts remain unknown. Smoke-limit truncation cannot certify no-news. Sign-of-news×price conditions require explicitly evidenced vendor score scales; default configuration leaves scale-dependent direction unknown.

Prices/volumes use existing `DataAccess.prices(..., audit_actions=True, include_liquidity=True)`, without modifying it. Standardized return/volume candidates use a fixed 20-observation **prior** window and report insufficient history. Raw and P-series multi-period returns are not filled or split; unknown price observations keep unknown move labels. `future_return_labels` requires an explicit complete trading calendar and emits a separate evaluation table for 1/5/21/63 sessions. It is never joined into at-time features. This data module does not alter CRSP pending/delisting accounting or run the engine; existing return-handling regression tests are run unchanged.

Audit-only persistence is under `result/data_audit/news/`; repeat runs use a new run directory and `latest_run.json` points to it. No raw licensed event text or raw CRSP price/volume history is exported. Required schema, annual coverage, missingness, map, PIT, diffusion, layers, templates, edges, exclusions and stage-count reports are generated, plus safe company-date derived candidates. Raw/semantic text and original source fields remain in memory, not in Git. Failures and timeouts are recorded by source/year. Source docs are generated from actual metadata, not optimistic product claims.

## Execution examples and validation

```bash
python -m unittest discover -s tests -p test_news_pipeline.py -v
python -m unittest discover -s tests -v
python scripts/run_news_pipeline.py --smoke
```

Minimal in-memory API after normalized events and historical links are available:

```python
from data.news.pipeline import NewsPipeline
from data.news.timestamps import MarketClock
clock = MarketClock('2023-01-01', '2023-01-20')
result = NewsPipeline(clock).run(events, links, asof='2023-01-06T23:59:59Z')
strict_snapshot = result.views['strict_events']
# Check source/version/map evidence before consuming a possibly empty strict view.
```

Mandatory synthetic tests cover multi-security historical mapping, DST/early close/weekend/at-close release, duplicates/reprints/updates and multi-entity events, revisions/as-of history, multilayer data, future network edges and unknown competitor direction, preserved negation/numbers/guidance, independently absent hybrid branches, three distinct missing-news/coverage/map states, CRSP missing/P-series values without imputation, deterministic stage counts and parameterized bounded catalog-validated SQL. Existing VRTX/delisting/frozen-strategy tests remain unchanged. Smoke uses 2023-01-03–06 only, no backtest. No acceptance claim is made for unknown historical data availability or coverage.

A first observed record in a bounded sample is not proven first public disclosure; diffusion labels use `first_observed_in_sample` or `unresolved`, and the age feature records `first_disclosure_basis=first_observed_in_query_sample`. Multi-entity flags at an earlier timestamp never use later observations.

HTML removal is restricted to recognized HTML tags with valid tag/attribute syntax; mathematical less-than/greater-than conditions are retained and have regression coverage. Candidate vendor timestamps or original filing dates may be used for an explicitly provisional historical interval-mapping audit, but do not establish availability or mapped_pit status.


## Executed validation snapshot

The final bounded smoke run is `result/data_audit/news/run_1794535953833463000/` (latest pointer in the parent directory), covering 2023-01-03–06 with <=20 records/source and separate 2010–2025 presence probes. It read 160 records, retained 160 through the five stages, and merged no technical duplicates in this sample. There are 73 provisional historical interval matches; none establishes public knowledge time, and all 160 records lack certified strict availability/revision evidence. Consequently strict PIT feature count is **0**, not a ready-for-trading dataset. Macro records' lack of PERMNO is expected, not an entity-match failure.

Eight source profiles returned 20 records each; the full FactSet supply-chain schema returned SQLSTATE 42501 permission denial. Transcript component prefix probes returned 20 rows, SEC filing prefix probes 10, and Form4 transaction probes 16. Readability does not prove historical revision or storage/redistribution rights. All readable sources had bounded date evidence in 2010–2025 except insider-header probes, which had no rows in 2010/2011 and rows in 2012–2025. These are not population coverage or exact first/last historical dates. Some development smoke attempts hit the configured 20-second timeout; earlier audit directories are preserved, final SOURCE_AUDIT reflects the final successful bounded reads.

The final full smoke took 48.55 seconds, with 222 queries including schema/permission discovery, link checks, related-record probes and 144 source/year probes. No full text, raw prices or volumes were saved. Offline suite: **98 tests passed**, including **26 news tests**. Existing CRSP/strategy regression tests were executed with synthetic inputs only. The 85 frozen files' SHA-256 checks are unchanged (`frozen_integrity_audit.json`); no Price benchmark or other portfolio backtest was rerun.

Remaining work requires evidence rather than imputation: certify source delivery and revision semantics, prove historical link knowledge dates, establish full entity-level coverage, obtain authorized historical network publication data, and match historical estimate currency/unit/share basis and prior consensus. No FF3/news model/embedding, optimal weight, surprise with absent basis, or trading strategy is claimed here.

Form4 quantity boundary: the current historical numerical feature is the observed market-transaction count. Signed share totals and shares/float ratios remain missing because the reported security class and share basis have not been matched to the trading security; raw transaction rows stay in memory for audit. Do not add common/preferred or split-incompatible share amounts.

## Authorized directional research consumer (2010–2025)

The existing pipeline now exposes `WRDSAdapter.fetch_history` (uncapped streamed half-open date blocks), `NewsPipeline.prepare_research_batch` and `mapping.map_aggregate_intervals` for the explicitly authorized News-Only consumer. `history.py` caches derived sufficient statistics/checksum manifests, never raw text or CRSP histories. The original smoke entry/limits remain unchanged. Metadata-only source audits do not count as generated semantic/revision features. Strategy definitions and A/B admission are in `research/news_only_directional_design.md`; methods remain in `method/`, not another data pipeline. Final runtime provenance/status is under `result/news_only/<run_id>/`.

Important: source-day aggregate counts are archive observations, not a certification of independent economic disclosures. Existing field PIT thresholds remain unchanged. A excludes unverified Form4 public/private/security-class direction. B allows explicitly retrospective analytics/action candidates. Every fixed composite source needs qualified archive-window coverage; UNKNOWN is never a zero source score. Confirmed No-News remains a separate unverified state.
