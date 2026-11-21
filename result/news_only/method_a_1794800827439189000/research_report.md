# Method A News accounting repair — actual results

Recovered **27/27** FRC-interrupted paths to 2025-12-31; 3 original equity-depletion paths remain incomplete. Original and frozen files unchanged: True.

Economic completeness is distinct from News PIT certification and execution feasibility. Version B remains retrospective/exploratory.

Runtime 246.8s; continuation WRDS queries 3; bounded case evidence queries 2; news extraction queries 0.

| Directional version | Borrow | Period | 2010–2025 net return | Calendar CAGR | MDD |
|---|---:|---|---:|---:|---:|
| monthly short_only | 0% | full 16 years | -94.41% | -16.50% | -95.28% |
| monthly short_only | 1% | full 16 years | -95.26% | -17.35% | -95.98% |
| monthly short_only | 3% | full 16 years | -96.59% | -19.03% | -97.09% |
| monthly long_short | 0% | full 16 years | -36.16% | -2.77% | -50.25% |
| monthly long_short | 1% | full 16 years | -41.10% | -3.25% | -53.17% |
| monthly long_short | 3% | full 16 years | -49.88% | -4.22% | -58.51% |
| quarterly long_short | 0% | full 16 years | -35.62% | -2.71% | -51.89% |
| quarterly long_short | 1% | full 16 years | -40.72% | -3.22% | -54.72% |
| quarterly long_short | 3% | full 16 years | -49.75% | -4.21% | -59.89% |

FRC is one market event, posted separately in each affected portfolio. Its observed stock return is −90.4843%, confirmed once on May 3; the May 1–2 values are unconfirmed pending marks. No −30/−55/−100% assumption replaces this real outcome. VRTX/76841 ordinary MP/P1 evidence is retained separately from the original run.

Maximum cash residual 1.07e-14; maximum P&L residual 1.32e-16.

Known limitation: verified stock-exchange inventory is supported by the standalone journal; the continuing portfolio adapter requires explicit inventory-transfer support before such a new real event can continue. Unverified cash/stock terms, source availability, OTC execution and borrow realizability remain unresolved.

See confirmed_delisting_contributions.csv, before_after_comparison.csv, protection_validation.json and run_summary.json for evidence.
