# Field-level PIT v2 additions and corrections

The older dictionary below remains for raw/legacy fields. Current production grades are field-specific and separate STRICT / CONSERVATIVE / EXPLORATORY.

| Field | Meaning |
|---|---|
| publication_time | Source-reported announcement instant where supplied; not asserted first public disclosure. Missing otherwise. SEC publication DATE is not invented into an exact public timestamp. |
| vendor_received_or_entered_time | RP original receipt or CIQ entry/header creation as appropriate. IBES timezone uncertainty stays missing here, while its raw activation date/time is retained. |
| content_version_time | A separately retained modification/acceptance candidate; does not certify every field version. CIQ SP dates retain raw semantics and timezone uncertainty. |
| historical_mapping_evidence | Unique official effective-interval proof, plus independent known-at status. Interval proof alone is not STRICT mapping. |
| trading_usable_time | Field/record bound under the documented evidence policy; conservative assumptions are not observed publication timestamps. |
| pit_evidence_level | Overall usable-group grade, not a blanket authorization to consume all raw values on the row. |
| pit_exclusion_reason / pit_conditions | Independent strict blockers and per-source conditions; an unknown text field does not delete other metadata. |
| field_pit | Per-group level, usable_at, reason and evidence for receipt clock, metadata, mapping, analysis scores, type, numeric and semantic branches. |
| conservative_assumptions / observation_scope | Declared delay/identity assumptions; vendor entry and transcript creation counts are not claims of first public news. |
| mapping_classification | successful_unique_mapping / ambiguous_mapping / historical_interval_only / mapping_unresolved / macro_no_permno_required. Successful temporal identity can still have CONSERVATIVE PIT evidence. |
| review_date_raw / review_time_raw | IBES REVDATS/REVTIMS are REVIEW fields. The old revision aliases are removed; these do not prove EPS content-version time. |
| feat_semantic_* / feat_numeric_mention_count / feat_negation_count / feat_guidance_mention_count / feat_risk_mention_count | Actual transparent counts from the available prefix/summary. Main historical export masks unknown versions; exploratory observations are separate and undated for feature use. |
| num_market_transaction_count | Count of observed original-accession nonderivative P/S acquisitions/dispositions with the required transaction codes. |
| num_net_market_acquired_shares | Unavailable until reported security class and share basis are verified; raw quantities are not summed across unmatched classes. |
| feat_earnings_surprise / feat_net_buy_fraction_of_float | Missing unless the required historical expectations/basis or denominator is actually available; currently not fabricated. |
| feat_price_rolling_vol20/252 | Annualized sample volatility from complete prior windows of observed single-session total returns. |
| feat_price_total_return_ma20/60/252 / feat_price_relative_to_ma* | Complete-window MA of a causally accumulated wealth segment and scale-free ratio to that MA. Gaps/multiperiod observations break segments. |
| feat_price_abnormal_return_market / feat_price_abnormal_return_prior20 / feat_price_abnormal_volume | Actual at-close market-adjusted return / return minus prior mean / volume standardized using prior moments. |
| has_actual_news_features / metadata_event_count / semantic_event_count / numerical_event_count | Nonempty per-branch feature production, not panel row existence. Absent text/numeric payloads are not counted as successful branches. |
| text_sample_scope / component_segments / transactions_complete | Prefix/speaker/order/type and parent/row-limit completeness evidence. Prefix counts do not describe a whole transcript or filing. |

See PIT_EVIDENCE.md for documentary support and unresolved source facts; WRDS_NEWS_PIPELINE_SPEC.md v2 defines the authoritative current contract.

## Legacy raw dictionary (historical background)

# News event and candidate dictionary

The actual source column types/comments and read permissions are in each run's `schema_manifest.json`. Standardized fields never replace original values in `raw_fields` (memory only). No field below is a trained signal or optimized weight.

| Field / group | Type and interpretation |
|---|---|
| source / source_record_id / source_event_id | Vendor/product and source-defined record/event identity; composite for IBES/Datastream. `event_uid` hashes the normalized source payload/version/entity; source IDs are not interchangeable across vendors. |
| source_entity_id / source_security_id / actor / mentioned_entities / affected_security | Separate company, security, event actor and mentioned entities. Unknown subject roles remain unknown; do not derive a ticker from a name. |
| permno / mapping_status / mapping_evidence / link_known_at | Explicit one-to-many security links; mapped_pit only when interval and known-at evidence pass. historical_interval_only and mapping_unresolved do not enter strict firm features. |
| event_type / economic_themes | Source type and eight multi-label economic candidate themes. Unmatched is unclassified. |
| information_layers / classification_evidence | Nonexclusive Macro / Industry / Firm-Specific labels and rule lineage. No fitted orthogonalization. |
| event_time_utc | Occurrence/scheduled event evidence if provided, not substituted for release. |
| first_published_at_utc | Earliest verified public release, otherwise NaT. CIQ announcement date is not automatically called FIRST public release. |
| vendor_available_at_utc | Vendor time candidate. Its presence does not certify profile availability_verified. |
| updated_at_utc / record_version | Revision time/identifier where provided; absence remains unknown. |
| *_raw / *_original_timezone | Original vendor timestamp value and declared/unknown timezone. No timezone guessed for local IBES/SEC fields. |
| available_at_utc / availability_evidence / version_safe | Conservative maximum proven availability bound only for certified semantics; unsafe current snapshots remain isolated. |
| session_label | pre_market / intraday / after_hours / non_trading / availability_unknown; true XNYS calendar. |
| signal_session / earliest_execution_session | First eligible signal close and next trading-session close; exact-at-close arrival conservatively skips that close. Timing labels only. |
| elapsed_calendar_seconds / elapsed_trading_seconds | Actual seconds since prior first cluster observation; trading seconds use exchange opens/half-day closes. No fitted half-life. |
| headline / body_or_summary / raw_text | In-memory licensed text if query allowed; summary/event_text is not assumed full article. |
| semantic_text / semantic_segments / text_hash | Parallel cleaned view, preserved paragraph/supplied speaker/section, raw reference hash. No embeddings. |
| text_transform_spans / text_transform_operations | Original offsets, rules, reasons, entity decoding/format normalization; raw text retained in memory for traceability. |
| sentiment_raw / relevance_raw / novelty_raw | Independent raw vendor numbers. Missing stays missing. No universal sentiment scalar or novelty normalization. RP NIP and event_similarity_days are not the same variable. |
| novelty_continuous | Missing pending certification of product-specific definition/scale; reason recorded, vendor numeric value retained separately. |
| diffusion_class | first_observed_in_sample / unresolved / event_reprint / event_update / possible_event_update / old_news_restatement; technical duplicates are in a separate removed-row audit. |
| cluster_id / content_hash / historical_similarity_max | Per-entity past-only diagnostic cluster and text hashes/similarity. Similarity is not proof of economic equivalence. |
| relevance_label / company_relevance | direct_subject / materially_related / incidental_mention / unresolved, independent of raw vendor relevance. |
| history_1d_count / history_3d_count / history_last10_count | Only available past/same-time history; record insufficient_history. Not optimized windows. |
| reprint_count / distinct_source_count / diffusion_speed / event_update_count | As-of propagation metadata. Counts never use a later record to amend an earlier event feature. |
| independent_fact_count | Unknown: no verified independent fact extractor implemented. |
| information_density_proxy | Distinct numeric strings / nonempty semantic paragraph count. Explicit proxy, not word count or economic fact count. |
| structured_numeric / numeric_mentions | Observed structured values with basis metadata, and separate traceable text number mentions; missing denominators/units remain missing. |
| numerical_branch_available / semantic_branch_available / representation | Independent branch availability and Structured/Text/Hybrid candidate representation; neither missing branch deletes event. |
| surprise_missing_reason / numerical_surprise | Difference only when currency/unit/measure/fiscal period/share basis match and expectation is strictly prior. No fabricated surprise/consensus. |
| source_type / source_provenance / source_credibility_metadata | Observed source attributes or unresolved; no empirical/predictive weight implied. |
| pit_eligible / latest_version_asof / strict_eligible | Historically eligible / current as-of safe version / intersection. Company-date history reselects each close from historically eligible rows. |
| quality_flags / provenance | Quarantine reasons plus exact source-table/column/time-field lineage. No silent deletion. |
| edge_* / direction_sign / sign_basis / relation_weight_raw | Historical effective/known network edge evidence. Direction requires event-specific basis; otherwise unknown. Raw relationship strength is not a fitted allocation. |
| coverage_status / news_state | covered, coverage_gap, source_unavailable, mapping_unknown; only covered+zero events gives no_identified_news. Smoke sampling is not complete coverage. |
| news_count / has_news / sentiment_raw_mean | As-of source/company/date counts and unweighted raw mean. In uncovered rows count/has_news stay unknown; absent sentiment always NaN. Source means are not merged across incompatible scales. |
| observed_single_session_return / standardized price/volume context | Derived only from past observations; MP/Pn do not become zero or fake daily returns. Twenty prior observations required. |
| future_return_label | Separate 1/5/21/63-session evaluation labels using complete explicit calendar and observed returns only. Never part of at-time feature matrix. |

`source_coverage_by_year.csv`: bounded actual date-presence probes; `sample_rows` is not a population total; `observed_sample_min/max` are sample boundaries only. `schema_manifest.json` contains exact source fields, privileges, supplemental transcript/SEC/Form4 read checks and query timings. All persisted exports omit licensed raw text and raw price/volume series.

A first observed record in a bounded sample is not proven first public disclosure; diffusion labels use `first_observed_in_sample` or `unresolved`, and the age feature records `first_disclosure_basis=first_observed_in_query_sample`. Multi-entity flags at an earlier timestamp never use later observations.

Form4 quantity boundary: the current historical numerical feature is the observed market-transaction count. Signed share totals and shares/float ratios remain missing because the reported security class and share basis have not been matched to the trading security; raw transaction rows stay in memory for audit. Do not add common/preferred or split-incompatible share amounts.

## News-Only sufficient statistics and research outputs

`directional_daily_features.parquet` uses source / historical PERMNO / first-usable exchange session / A-or-B version keys. `positive`, `negative`, `neutral`, `total` count admitted archive observations, not physical database rows or independently verified economic facts. `purchase_count`/`sale_count` are original reported transaction-action counts, not automatic economic polarity. `extracted_positive_candidate` preserves prior extraction-stage candidates; final A admission independently excludes unverified public-market/security-class context. `novel_net` is the observed signed ESS subset with ESD>=1, B-only, not a certified first-public-news field.

`source_month_coverage.csv` describes successful or failed exhaustive targeted SQL blocks. `raw_rows` in legacy block manifests counts DISTINCT selected observations; pre-DISTINCT physical duplicates and unmeasured null counts must be marked unmeasured. Whole-universe interval-link coverage and per-event mapping rates are distinct. Metadata-only sources do not have an asserted event-level mapping rate.

`return_path_status`/`status` refer to CRSP observed/scenario accounting. `news_pit_grade` separately distinguishes conservative restricted from retrospective exploratory news. No path is certified historically tradable. Incomplete full-period metrics are missing; `partial_*` fields have explicit first/last dates. `pending_valuation_days` flags provisional daily risk metrics. Transaction/borrow costs are both daily NAV fractions and totals in initial-NAV units; turnover sums absolute executed notional/prior NAV without dividing by two. Per-path Parquet ledgers separate actual trades, signed positions, applied/observed returns and an independent cash reconciliation. Assumed asset returns are never labeled observed holding returns.

For this research run, `directional_field_census.csv` separately supplies measured pre-DISTINCT physical rows, unique selected rows, technical duplicates and used-field nulls for the directional sources, with query status. It does not claim a null census for unused metadata-only fields. Census targeting matches each source/month identifier cohort. Missing story IDs quarantine the affected RP year rather than being replaced by invented identifiers.
