# Full-history directional consumer — executed 2026-11-13

Actual study: `result/news_only/run_1794547316521639000/`. All 1,470 source/month blocks (including warm-up) completed. Seven required sources were readable. No source is upgraded to READY or certified real-time history. A has no admitted directional portfolio; B uses retrospective ESS and exploratory P/A action candidates. Raw text and bulk CRSP inputs were not persisted.

Whole-period field counts, mapping evidence and temporal limits are in the run's `directional_field_census.csv`, `source_month_coverage.csv`, `metadata_mapping_validation/` and `validation/all_firm_source_mapping_rates.csv`. The four metadata-only sources have a separately executed 64-source/year event-identity audit; this is not a semantic or forecast-feature claim. Conditional mapping success must not be confused with full-universe or publicly-known historical mapping coverage. All 91 paths ran; 30 remain explicitly incomplete. See `research/news_only_directional_results.md` for interpretation and exact limitations.

The following field-level smoke report remains the source-specific baseline; its “latest” date refers to that smoke audit, not the full-history research consumer.

# WRDS source audit — current field-level PIT v2

Latest executed validation: `/Users/edward/Desktop/news-driven/result/data_audit/news/field_pit_1794544687716277000`.
Current status is field-specific. STRICT/CONSERVATIVE/EXPLORATORY are not source-wide labels, and a verified receipt clock does not certify later analysis fields. No READY source or historical tradability is asserted.
Annual presence lists in the preserved baseline audit below are inherited evidence, not rechecked population coverage or certification of changed source views.

| Source | Raw records | STRICT | CONSERVATIVE | EXPLORATORY | Actual historical company-date feature rows |
|---|---:|---:|---:|---:|---:|
| ciq_keydev | 60 | 0 | 60 | 0 | 42 |
| ciq_transcripts | 60 | 0 | 54 | 6 | 32 |
| ibes | 60 | 0 | 60 | 0 | 13 |
| ravenpack | 60 | 0 | 60 | 0 | 20 |
| ravenpack_macro | 60 | 0 | 60 | 0 | 0 |
| sec | 60 | 0 | 60 | 0 | 55 |
| sec_insiders | 60 | 0 | 60 | 0 | 19 |

## Historical target-link coverage (not the conditional sample mapping rate)

| Source | Target PERMNOs | Linked PERMNOs | Missing PERMNOs | Historical knowledge timestamp certified |
|---|---:|---:|---:|---|
| ravenpack | 504 | 484 | 20 | No |
| ciq_keydev | 504 | 46 | 458 | No |
| ciq_transcripts | 504 | 46 | 458 | No |
| sec | 504 | 502 | 2 | No |
| sec_insiders | 504 | 502 | 2 | No |
| ibes | 504 | 501 | 3 | No |

## Evidence and usable branches

- RP original receipt clock has documentary support. Entity/partition membership, sentiment, relevance, novelty and text vintages remain uncertified. Metadata observations are CONSERVATIVE; analysis values do not enter historical features.
- CIQ announcement/entry/modification and raw SP-effective/to fields remain separate. Old announcements backfilled in 2023 are not moved backwards. Official CIQ links with NULL date boundaries are not opened by assumption. This limits target coverage, even if every fetched row maps uniquely.
- SEC original acceptance uses the documented Eastern-clock convention under an explicit conservative dissemination-day/next-XNYS-open policy. Exact public delivery and WRDS clock preservation are not independently certified. Actual header/search acceptance comparisons are logged. Original-accession text-prefix and Form4 assumptions are CONSERVATIVE, not STRICT.
- IBES REVDATS/REVTIMS are REVIEW, not revision. Activation date metadata can be CONSERVATIVE; unknown timezone, units, numerical versions and prior consensus exclude current EPS values from historical numerical features.
- Transcript header creation metadata is separate from actual component text. Unknown component versions remain EXPLORATORY; current observed text candidates are saved only separately from historical features.
- Source truncation and absent independent coverage keep No-News unknown. A complete stock/date coverage index is separate from the sparse table of actual generated features. No blank panel is counted as successful feature generation.
- See PIT_EVIDENCE.md for primary references and the field_level_pit_audit.csv / pit_independent_exclusions.csv for exact independent blockers.
- One 18-month price query initializes all paths. Features are output only for the research window; missing/Pn observations are never filled. No model, embeddings or portfolio backtest is run.

## Preserved source/schema and previous annual-presence audit


# Actual WRDS source audit

Audit uses current account catalog/column inspection and real SELECT checks. Read permission is not a redistribution license. No licensed raw text is persisted.
Annual coverage is bounded date-presence evidence (at most two rows per source/year), not a full count or proof of uninterrupted entity coverage. Exact population min/max and licensed full-history completeness remain unverified.
READY requires verified availability, version and mapping evidence; readable current snapshots are LIMITED. UNAVAILABLE sources retain adapters.

## ravenpack — LIMITED
- Table: `ravenpack_dj.rpa_djpr_equities_2023`; access: readable; sampled rows: 60.
- Raw text field query: actual_prefix_or_summary_in_memory; long-term text storage/redistribution: unverified, disabled.
- Fields: rpa_date_utc, rpa_time_utc, timestamp_utc, rp_story_id, rp_entity_id, entity_type, entity_name, country_code, relevance, event_sentiment_score, event_relevance, event_similarity_key, event_similarity_days, topic, group, type, sub_type, property, fact_level, rp_position_id, position_name, evaluation_method, maturity, earnings_type, event_start_date_utc, event_end_date_utc, reporting_period, reporting_start_date_utc, reporting_end_date_utc, related_entity, relationship, category, event_text, news_type, rp_source_id, source_name, css, nip, peq, bee, bmq, bam, bca, ber, anl_chg, mcq, rp_story_event_index, rp_story_event_count, product_key, provider_id, provider_story_id, headline.
- PIT/mapping limitations: DJPR timestamp_utc documents original RavenPack server receipt; this does not certify historical analytics delivery or revision archive; headline/event_text readable only if actual query succeeds. NIP and similarity days retained raw, not conflated.
- Error evidence: none / none
- Years with observed bounded rows: [2010, 2011, 2012, 2013, 2014, 2015, 2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023, 2024, 2025]; see source_coverage_by_year.csv for failures/missing years.
- Sample time bounds are in the coverage report; they are not global first/last available dates.

## ravenpack_macro — LIMITED
- Table: `ravenpack_dj.rpa_djpr_global_macro_2023`; access: readable; sampled rows: 60.
- Raw text field query: actual_prefix_or_summary_in_memory; long-term text storage/redistribution: unverified, disabled.
- Fields: rpa_date_utc, rpa_time_utc, timestamp_utc, rp_story_id, rp_entity_id, entity_type, entity_name, country_code, relevance, event_sentiment_score, event_relevance, event_similarity_key, event_similarity_days, topic, group, type, sub_type, property, fact_level, rp_position_id, position_name, evaluation_method, maturity, earnings_type, event_start_date_utc, event_end_date_utc, reporting_period, reporting_start_date_utc, reporting_end_date_utc, related_entity, relationship, category, event_text, news_type, rp_source_id, source_name, css, nip, peq, bee, bmq, bam, bca, ber, anl_chg, mcq, rp_story_event_index, rp_story_event_count, product_key, provider_id, provider_story_id, headline.
- PIT/mapping limitations: Macro entities need no PERMNO; same timestamp/revision limitations as equities.
- Error evidence: none / none
- Years with observed bounded rows: [2010, 2011, 2012, 2013, 2014, 2015, 2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023, 2024, 2025]; see source_coverage_by_year.csv for failures/missing years.
- Sample time bounds are in the coverage report; they are not global first/last available dates.

## ciq_keydev — LIMITED
- Table: `ciq_keydev.wrds_keydev`; access: readable; sampled rows: 60.
- Raw text field query: actual_prefix_or_summary_in_memory; long-term text storage/redistribution: unverified, disabled.
- Fields: keydevid, companyid, companyname, headline, situation, keydeveventtypeid, eventtype, keydevtoobjectroletypeid, objectroletype, announcedate, announcetime, announcedatetimezone, announceddateutc, enterdate, entertime, entereddateutc, lastmodifieddate, lastmodifieddateutc, mostimportantdateutc, speffectivedate, sptodate, gvkey, sourcetypename.
- PIT/mapping limitations: Announcement, entry and modification UTC are distinct raw evidence; first-publication and archive semantics require external certification. No earlier content version is reconstructed. Official CIQ/GVKEY/CCM link knowledge dates still unverified.
- Error evidence: none / none
- Years with observed bounded rows: [2010, 2011, 2012, 2013, 2014, 2015, 2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023, 2024, 2025]; see source_coverage_by_year.csv for failures/missing years.
- Sample time bounds are in the coverage report; they are not global first/last available dates.

## ciq_transcripts — LIMITED
- Table: `ciq_transcripts.wrds_transcript_detail`; access: readable; sampled rows: 60.
- Raw text field query: actual_prefix_or_summary_in_memory; long-term text storage/redistribution: unverified, disabled.
- Fields: companyid, keydevid, transcriptid, headline, mostimportantdateutc, mostimportanttimeutc, keydeveventtypeid, keydeveventtypename, companyname, transcriptcollectiontypeid, transcriptcollectiontypename, transcriptpresentationtypeid, transcriptpresentationtypename, transcriptcreationdate_utc, transcriptcreationtime_utc, audiolengthsec.
- PIT/mapping limitations: UTC creation header metadata is independent of component text versions. Actual bounded component prefixes are analyzed only as EXPLORATORY until historical text versions are verified.
- Error evidence: none / none
- Years with observed bounded rows: [2010, 2011, 2012, 2013, 2014, 2015, 2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023, 2024, 2025]; see source_coverage_by_year.csv for failures/missing years.
- Sample time bounds are in the coverage report; they are not global first/last available dates.

## sec — LIMITED
- Table: `wrdssec_all.wrds_forms`; access: readable; sampled rows: 60.
- Raw text field query: actual_prefix_or_summary_in_memory; long-term text storage/redistribution: unverified, disabled.
- Fields: fdate, accession, form, rdate, secadate, secatime, secpdate, findexdate, lindexdate, fsize, fsize_clean, doccount, regcount, cik, coname, fname, wrdsfname.
- PIT/mapping limitations: SEC acceptance date/time uses the documented Eastern-clock convention under a CONSERVATIVE policy; exact dissemination latency and WRDS timezone preservation are not independently certified. Original accession text prefixes are analyzed separately. Report period is never release time.
- Error evidence: none / none
- Years with observed bounded rows: [2010, 2011, 2012, 2013, 2014, 2015, 2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023, 2024, 2025]; see source_coverage_by_year.csv for failures/missing years.
- Sample time bounds are in the coverage report; they are not global first/last available dates.

## sec_insiders — LIMITED
- Table: `wrdssec_insiders.document_info`; access: readable; sampled rows: 60.
- Raw text field query: actual_prefix_or_summary_in_memory; long-term text storage/redistribution: unverified, disabled.
- Fields: accession, issuercik, issuername, issuertradingsymbol, issuersic, fdate, rdate, periodofreport, secadate, secatime, secpdate, documenttype, doccount, notsubjecttosection16, aff10b5one, schemaversion, remarks, n_reporting_owners, n_derivative, n_nonderivative, n_signatures, n_footnotes, wrdsfname, url.
- PIT/mapping limitations: Form4 header; transaction fields in nonderivatives require accession join. Actual disclosure-time timezone and revision evidence incomplete.
- Error evidence: none / none
- Years with observed bounded rows: [2010, 2011, 2012, 2013, 2014, 2015, 2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023]; see source_coverage_by_year.csv for failures/missing years.
- Sample time bounds are in the coverage report; they are not global first/last available dates.

## ibes — LIMITED
- Table: `ibes.detu_epsus`; access: readable; sampled rows: 60.
- Raw text field query: no_text_in_sample; long-term text storage/redistribution: unverified, disabled.
- Fields: ticker, cusip, oftic, cname, actdats, estimator, analys, currfl, pdf, fpi, measure, value, curr, usfirm, fpedats, acttims, revdats, revtims, anndats, anntims, report_curr.
- PIT/mapping limitations: Unadjusted detail avoids using future-adjusted EPS. Activation/announcement/REVIEW date+time retained; REVDATS/REVTIMS are review, not revision. Precise timezone, value version, units and historical consensus remain unverified; activation DATE metadata uses an explicit conservative bound. IBES ticker is historical vendor ID, not current exchange ticker.
- Error evidence: none / none
- Years with observed bounded rows: [2010, 2011, 2012, 2013, 2014, 2015, 2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023, 2024, 2025]; see source_coverage_by_year.csv for failures/missing years.
- Sample time bounds are in the coverage report; they are not global first/last available dates.

## supply_chain — UNAVAILABLE
- Table: `factset_revere_supply_chain.wrds_relationship`; access: denied; sampled rows: 0.
- Raw text field query: not_fetched; long-term text storage/redistribution: unverified, disabled.
- Fields: start_, end_, id, rel_type, source_company_id, target_company_id, subsidiaries, revenue_percent, percent_estimated, source_company_subsidiaries, target_company_subsidiaries, source_name, source_ticker, source_cusip, source_isin, source_sedol, target_name, target_ticker, target_cusip, target_isin, target_sedol, relationship_id, source_company_keyword, target_company_keyword, keyword1, keyword2, keyword3, keyword4, keyword5, keyword6, keyword7, keyword8, keyword9, keyword10.
- PIT/mapping limitations: start/end effective dates do not prove disclosure time; edge_known_at absent. No current-network backfill or inferred direction.
- Error evidence: ProgrammingError / 42501
- Years with observed bounded rows: []; see source_coverage_by_year.csv for failures/missing years.
- Sample time bounds are in the coverage report; they are not global first/last available dates.

## macro_calendar — LIMITED
- Table: `tr_ds_econ.ecodata`; access: readable; sampled rows: 0.
- Raw text field query: not_fetched; long-term text storage/redistribution: unverified, disabled.
- Fields: ecoseriesid, changeseq, perioddate, series_value, msgseq, announceddate.
- PIT/mapping limitations: Announceddate is Datastream DATABASE ENTRY DATE per catalog, not economic public release time. No verified expectations/first-vintage archive; no macro surprise.
- Error evidence: none / none
- Years with observed bounded rows: [2010, 2011, 2012, 2013, 2014, 2015, 2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023, 2024, 2025]; see source_coverage_by_year.csv for failures/missing years.
- Sample time bounds are in the coverage report; they are not global first/last available dates.

## Source interpretation gaps

- RavenPack DJPR equities/global-macro tables provide headline/event_text in the catalog; vendor analytics and NIP/similarity metrics remain raw until scale and timestamp/revision semantics are certified. Full newswire article text is not inferred from event_text.
- CIQ KeyDev UTC announce, entered and lastmodified fields are distinct. Current row content is exposed no earlier than the maximum of these times; an old content version is not reconstructed from a revised row.
- Transcript headers and speaker/component text have separate permission checks. Creation alone does not prove historical component availability; late corrected text remains excluded from strict PIT.
- SEC records expose filing/acceptance/publication dates. SEC reporting period and insider transaction dates are not disclosure dates. Full text and Form4 transaction availability are audited separately.
- IBES detu_epsus is unadjusted detail. No surprise or historical consensus is produced without matching activation timezone, fiscal period, share basis, currency, units and pre-announcement forecast availability.
- Historical official interval links do not establish when a link was publicly known. Current-ticker matching is prohibited. Temporal matches without known-at evidence are historical_interval_only, not mapped_pit.
- FactSet supply-chain effective dates lack known-at evidence; no direction is inferred. Revere/sample schemas are not substituted when the licensed full product is denied.
- Datastream announceddate means database entry date, not an economic calendar publication timestamp. First release, consensus and revision vintages are unverified; macro surprise unavailable.
