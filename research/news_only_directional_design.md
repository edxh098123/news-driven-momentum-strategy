# Directional News-Only — fixed research definitions

Target 2010-01-01–2025-12-31, 2008-07-01 warm-up. Monthly is primary; Weekly, Quarterly and January-phase Annual are prespecified sensitivities. This document records definitions before observing strategy returns; no outcome-based parameter tuning is authorized.

## Implementation and data scope

The existing `data/news/` adapters, source profiles, historical identifier links, `MarketClock`, mapping and field-level PIT remain the only news pipeline. `data/news/history.py` exhausts source/month blocks, streaming Form4 headers and computing exact RavenPack sufficient statistics on WRDS. `WRDSAdapter.fetch_history` has no sample `LIMIT`; chunk size controls memory only. CIQ, transcripts, SEC8K and IBES currently supply exhaustive targeted metadata/count audits, not invented forecast or text polarity. These sources are not advertised as completed semantic features. The frozen CRSP interface is called in disjoint annual batches, reused by all portfolios, to bound memory without storing historical prices.

Raw row counts in extraction manifests are counts after exact selected-field SQL DISTINCT; the number of physical duplicates removed is unmeasured. Distinct story IDs/reprints and event updates remain. Economic-event identity across sources is not certified: same-issuer/session overlap is only a possible-overlap flag, not an independent-fact count. Licensed raw text and CRSP observations remain unpersisted. Cached outputs contain derived directional/count sufficient statistics and audit metadata with checksums; completed blocks are reused. Compatibility records explicitly distinguish older extraction-stage P/A candidates from final A admission.

## Field admission and direction

Version A uses only restricted fields admitted by existing STRICT/CONSERVATIVE policies. Receipt/header arrival does not establish polarity. In particular, Form4 P includes open-market **or private** purchase, and issuer-level links do not prove traded security class. Without verified context, P/A is a transaction-action count, not verified positive directional news. No such context is certified in the current inputs, so A may be entirely cash. No qualified direction is a data-admission outcome, not a tested zero-alpha strategy.

Version B is RETROSPECTIVE/EXPLORATORY. RavenPack DJPR ESS has documented range −1..1 with zero neutral; direction is its sign, with no relevance/return optimization. Scores outside this edition's range fail the block rather than being rescaled. Form4 P/A is a positive purchase-action candidate under explicit private/public/security-class assumptions. S/D remains unknown; selling does not prove bad economic news. Macro events are never copied into stock directions. Unverified text and IBES numerical revisions do not acquire directions by metadata arrival.

Evidence: [RavenPack original field specification](https://www.sec.gov/Archives/edgar/data/19617/000121390023026410/ea152343_424b2.htm); [SEC Form4 instructions](https://www.sec.gov/files/form4.pdf). Review-vs-revision, clock and historical-known-at limitations remain in `data/news/docs/PIT_EVIDENCE.md`. Version B performance cannot establish no-lookahead historical tradability or independent out-of-sample alpha.

## Score

At formation close t, use events with information availability strictly before the close. For each stock/source:

`score = (positive_count[t−20:t] − negative_count[t−20:t]) / (1 + total_count[t−272:t−21] ×21/252)`.

The baseline excludes the entire current 21-session window. Event weight is 1; prices and future returns do not enter scores. Source scores are divided by contemporaneous cross-sectional RMS **without centering**, so activity ranking cannot create negative signals. Neutral measured source scores can be zero. Each fixed source must have qualified archived-record coverage throughout all 273 sessions; UNKNOWN is not a zero contribution. Composite = equal source-weight average, requiring some nonzero directional evidence. Fixed potential rosters are A: admitted Form4 direction; B: RavenPack + Form4 candidate. They are not chosen by returns.

Query completion establishes targeted archive record counts under declared effective-interval identity assumptions, not complete real-time newswire coverage. Zero archived records never imply CONFIRMED_NO_NEWS. New members without sufficient historical member/link coverage are unqualified; histories are not backfilled with current identifiers.

Fixed ablations: Directional Only; RP novelty gate requiring sign-consistent observed ESS contributions with Event Similarity Days >=1 (Form4 unchanged); Attention multiplies source directional score by `log(1+count21)/(1+expected21)` without changing sign. Unknown novelty evidence excludes that candidate rather than creating a negative event. A novelty and Surprise are NOT TESTABLE. Diffusion and cross-source independent economic facts remain descriptive/uncertified, not fabricated causal increments. One-session delayed scores test a fixed additional trading-session information delay; execution remains next close. These formulas were fixed before strategy outcomes.

## Accounting and evaluation

Top positive and negative **up to** 10, respectively. Long-only targets +10% each; Short-only −10%; Long–Short ±5%. Missing candidates leave cash/unfilled exposure, never boosted other-side weights. Signals form at period end and execute next session close. Non-rebalance weights drift. Actual trades cost 10bps per side; assumed borrow sensitivities 0/1/3% use drifted short values and calendar days. No extra dividend charge on reversed CRSP total returns. Cash and short proceeds earn zero. No verified financing facility exists: unfunded negative cash stops that path. Real margin, borrow availability/recall and financing remain unverified; simulated net returns are not executable-performance certification.

The unchanged `method/engine.py` and `MissingReturnHandler` provide accounting, MP pending valuation/Pn recognition, delisting and checkpoint branching. Strict/incomplete refers to CRSP return treatment, not News PIT. Missing terminal returns stop strict; −30/−55/−100% branch from its checkpoint and are labeled assumptions. No unresolved position or date is discarded. An independent daily cash/distribution/position/cost ledger is reconciled; provisional valuation risk is labeled. Full-period metrics are blank on incomplete paths, with partial-period metrics separate.

Rank IC/forward 5/21/63-session total returns begin **after** next-close execution. Labels require complete observed single-session returns; Pn intervals are not split. Label coverage/censoring is reported, so complete-case diagnostics are not treated as unbiased delisting predictions. Formation cross sections are aggregated before a six-month moving-block bootstrap (1,000 replicates, fixed seed 417). SIC/size strata and company labels are queried historically for evaluation only; no group variable enters trading scores. Subperiods 2010–2018, 2019–2022 and 2023–2025 are descriptive slices, not automatic independent OOS proof.

## Running

`python scripts/run_news_only_backtest.py`

Resume the same unfinished run using `--resume result/news_only/<run_id>`. Every new invocation without `--resume` creates a new directory. Explicit resumption preserves completed verified source blocks; it must not be used to silently overwrite a finalized study. `--extract-only` performs data construction only. Configuration: `config/news_only_backtest.json`. No Price strategy or archived experiment is rerun. Frozen-file hashes are checked before/after.

## Read-back audit

`python experiments/validate_news_only_run.py result/news_only/<run_id>` reads existing outputs only, checks ledger/CSV/frozen-file integrity and scopes predictive diagnostics to the initial pre-2010 formation and study years. Older warm-up forecast rows in original diagnostic files are preserved for provenance and excluded from `validation/` study-only IC/bootstrap outputs. This does not rerun or change signals, holdings, costs or NAV paths. Final interpretation uses those study-scoped statistics, not forecasts from the warm-up interval.
