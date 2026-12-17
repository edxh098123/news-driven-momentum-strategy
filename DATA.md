# Data

This page lists the data used in the News-Driven Momentum project, where each item is in this repository, and what cannot be shared. All paths are on the branch `news-impact-v1.1`.

## 1. Raw data: licensed, not included

All market, fundamental and news data come from **WRDS** (Wharton Research Data Services) under our university subscription. The WRDS terms of use prohibit redistribution, so the raw data files are not in this repository (`data/raw/` and `data/processed/` are excluded by `.gitignore`). This is a data-vendor license restriction. The code reads these tables directly from WRDS and processes them in memory.

| Source | WRDS tables | Used for |
|---|---|---|
| CRSP | `crsp.dsf_v2`, `crsp.stkdelists`, `crsp.dsedelist`, `crsp.stocknames_v2`, `crsp.stksecurityinfohist`, `crsp_a_indexes.dsp500list_v2` | Daily prices and total returns, delisting returns, identifiers, historical S&P 500 membership |
| Compustat / CCM | `comp.idx_daily`, `comp.fundq`, `comp.co_hgic`, `crsp_a_ccm.ccmxpf_lnkhist` | S&P 500 total-return index, quarterly fundamentals, historical GICS |
| Fama-French | `ff.factors_daily` | Daily factors and risk-free rate |
| RavenPack | `ravenpack_dj.rpa_djpr_equities_{year}`, `ravenpack_dj.rpa_djpr_global_macro_{year}`, `ravenpack_common.wrds_rpa_company_mappings_hist` | Firm and macro news events, sentiment, entity mapping |
| S&P Capital IQ | `ciq_keydev.wrds_keydev`, `ciq_transcripts.wrds_transcript_detail` | Key corporate developments, earnings call transcripts |
| SEC filings | `wrdssec_all.wrds_forms`, `wrdssec_all.items8k`, `wrdssec_all.items8k_list`, `wrdssec_insiders.document_info`, `wrdssec_common.wciklink_gvkey` | Filing timestamps, 8-K items, Form 4 insider trades |
| I/B/E/S | `ibes.detu_epsus`, `ibes.actu_epsus`, `ibes.det_guidance`, `ibes.act_xepsus`, `ibes.det_xepsus`, `wrdsapps_link_crsp_ibes.ibcrsphist` | Analyst estimates, actuals, guidance, CRSP link |
| Federal Reserve | `frb.rates_daily` | Interest rates (replaced by the FRED file below after 2025-02-13) |

Research period: 2010-2025, with earlier CRSP data for the 1995-2009 price-strategy test and signal warm-up.

## 2. How to rebuild the data (requires WRDS access)

| Item | Path |
|---|---|
| CRSP prices, delistings, S&P 500 membership | [`data/collect.py`](data/collect.py) |
| News pipeline: source adapters, historical entity mapping, point-in-time timestamps, cleaning, features | [`data/news/`](data/news/) |
| Pipeline specification | [`data/news/docs/WRDS_NEWS_PIPELINE_SPEC.md`](data/news/docs/WRDS_NEWS_PIPELINE_SPEC.md) |
| Field definitions | [`data/news/docs/DATA_DICTIONARY.md`](data/news/docs/DATA_DICTIONARY.md), [`data/metadata/data_dictionary.json`](data/metadata/data_dictionary.json) |
| WRDS tables and fields selected | [`data/metadata/wrds_catalog.txt`](data/metadata/wrds_catalog.txt), [`data/metadata/selected_fields.txt`](data/metadata/selected_fields.txt) |
| Source access and coverage audit | [`data/news/docs/SOURCE_AUDIT.md`](data/news/docs/SOURCE_AUDIT.md) |
| Cleaning and point-in-time decisions | [`data/news/docs/CLEANING_DECISIONS.md`](data/news/docs/CLEANING_DECISIONS.md), [`data/news/docs/PIT_EVIDENCE.md`](data/news/docs/PIT_EVIDENCE.md) |
| Event-study data definitions | [`data/news/docs/EVENT_DIAGNOSTICS.md`](data/news/docs/EVENT_DIAGNOSTICS.md) |

Python dependencies are in [`requirements.txt`](requirements.txt). WRDS credentials are not stored in the repository.

## 3. Public-source data: included

| File | Content | Source |
|---|---|---|
| [`data/metadata/fred_treasury_yields.csv`](data/metadata/fred_treasury_yields.csv) | Daily 2-year and 10-year Treasury yields (DGS2, DGS10), 2013-2026 | FRED; download URLs and hashes in `fred_treasury_yields_provenance.json` |
| [`data/metadata/macro_calendar.csv`](data/metadata/macro_calendar.csv) | 96 FOMC statements and 132 Employment Situation releases, 2015-2025 | federalreserve.gov, bls.gov, ALFRED; URLs and hashes in `macro_calendar_provenance.json` |
| [`data/metadata/bls_empsit_archive_links.csv`](data/metadata/bls_empsit_archive_links.csv) | Links to the BLS Employment Situation release archive | bls.gov |

## 4. Derived data used in the report

[`result/presentation_data/`](result/presentation_data/) has the 29 summary tables behind the figures and numbers in the report and presentation. File name prefixes:

| Prefix | Content |
|---|---|
| `C_` | Price signals, 2021-2025 |
| `D_` | Price-Only benchmark vs S&P 500: NAV and metrics |
| `E_` | News-Only backtests: settings, ablations, rank IC |
| `F_` | Event study: sentiment coverage and test results |
| `G_` | News Impact ML model tests |
| `H_` | Latency experiment LT-001 |
| `I_` | Price strategy 1995-2009 vs 2010-2025, missing-return handling |
| `J_` | Experiment registry records |

The source of each number in these tables is documented in [`research/PRESENTATION_FACT_PACK.md`](research/PRESENTATION_FACT_PACK.md). Full experiment outputs are in the other folders under [`result/`](result/).
