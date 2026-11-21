# Multi-Source Directional News-Only Momentum



2010–2025 is exploratory historical research. Version A and B are separate. No Price signal is used.



## Admission and definitions

Each source score = (positive21 − negative21)/(1 + prior252 ×21/252). The 252-session baseline ends before the current 21-session window. Source scores are divided by their contemporaneous RMS without centering, preserving sign. Fixed source rosters: A Form4 verified direction only; B RavenPack + Form4 purchase-action candidate. A composite is unavailable unless every fixed source has qualified coverage; a measured neutral source can contribute zero, while UNKNOWN never does; archive zero counts are not confirmed No-News.

P/A and S/D denote reported transaction actions. P includes private purchases, and issuer links do not certify the traded security class; A does not infer positive economic news without that context. B treats purchases as an explicitly exploratory positive candidate, and does not treat sales as negative news.

Novelty ablation leaves Form4 unchanged and retains the RavenPack source direction only when its ESS × ESD>=1 event evidence has the same sign. Attention ablation multiplies the directional source score by log(1+count21)/(1+expected21). Directional Only remains fixed. Delay sensitivity shifts every score one trading session before the same execution rule.



## Results

                                                path            status      cagr  cumulative_return     sharpe  max_drawdown
      A_directional_monthly_long_only_borrow0_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
     A_directional_monthly_short_only_borrow0_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
  A_directional_monthly_short_only_borrow0.01_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
  A_directional_monthly_short_only_borrow0.03_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
     A_directional_monthly_long_short_borrow0_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
  A_directional_monthly_long_short_borrow0.01_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
  A_directional_monthly_long_short_borrow0.03_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
       A_directional_weekly_long_only_borrow0_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
      A_directional_weekly_short_only_borrow0_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
   A_directional_weekly_short_only_borrow0.01_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
   A_directional_weekly_short_only_borrow0.03_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
      A_directional_weekly_long_short_borrow0_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
   A_directional_weekly_long_short_borrow0.01_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
   A_directional_weekly_long_short_borrow0.03_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
    A_directional_quarterly_long_only_borrow0_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
   A_directional_quarterly_short_only_borrow0_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
A_directional_quarterly_short_only_borrow0.01_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
A_directional_quarterly_short_only_borrow0.03_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
   A_directional_quarterly_long_short_borrow0_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
A_directional_quarterly_long_short_borrow0.01_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
A_directional_quarterly_long_short_borrow0.03_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
       A_directional_annual_long_only_borrow0_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
      A_directional_annual_short_only_borrow0_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
   A_directional_annual_short_only_borrow0.01_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
   A_directional_annual_short_only_borrow0.03_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
      A_directional_annual_long_short_borrow0_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
   A_directional_annual_long_short_borrow0.01_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
   A_directional_annual_long_short_borrow0.03_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
        A_attention_monthly_long_only_borrow0_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
       A_attention_monthly_short_only_borrow0_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
    A_attention_monthly_short_only_borrow0.01_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
    A_attention_monthly_short_only_borrow0.03_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
       A_attention_monthly_long_short_borrow0_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
    A_attention_monthly_long_short_borrow0.01_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
    A_attention_monthly_long_short_borrow0.03_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
           A_delay1_monthly_long_only_borrow0_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
          A_delay1_monthly_short_only_borrow0_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
       A_delay1_monthly_short_only_borrow0.01_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
       A_delay1_monthly_short_only_borrow0.03_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
          A_delay1_monthly_long_short_borrow0_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
       A_delay1_monthly_long_short_borrow0.01_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
       A_delay1_monthly_long_short_borrow0.03_strict   strict_complete  0.000000           0.000000 -10.900137      0.000000
      B_directional_monthly_long_only_borrow0_strict   strict_complete  0.080246           2.438465   0.428146     -0.467400
     B_directional_monthly_short_only_borrow0_strict strict_incomplete       NaN                NaN        NaN           NaN
  B_directional_monthly_short_only_borrow0.01_strict strict_incomplete       NaN                NaN        NaN           NaN
  B_directional_monthly_short_only_borrow0.03_strict strict_incomplete       NaN                NaN        NaN           NaN
     B_directional_monthly_long_short_borrow0_strict strict_incomplete       NaN                NaN        NaN           NaN
  B_directional_monthly_long_short_borrow0.01_strict strict_incomplete       NaN                NaN        NaN           NaN
  B_directional_monthly_long_short_borrow0.03_strict strict_incomplete       NaN                NaN        NaN           NaN
       B_directional_weekly_long_only_borrow0_strict   strict_complete  0.063733           1.687321   0.347738     -0.420344
      B_directional_weekly_short_only_borrow0_strict   strict_complete -0.198611          -0.971060  -0.794608     -0.975801
   B_directional_weekly_short_only_borrow0.01_strict   strict_complete -0.206638          -0.975365  -0.834033     -0.979264
   B_directional_weekly_short_only_borrow0.03_strict   strict_complete -0.222455          -0.982151  -0.912878     -0.984776
      B_directional_weekly_long_short_borrow0_strict   strict_complete -0.055826          -0.601126  -0.865723     -0.663477
   B_directional_weekly_long_short_borrow0.01_strict   strict_complete -0.060546          -0.631862  -0.929324     -0.687941
   B_directional_weekly_long_short_borrow0.03_strict   strict_complete -0.069916          -0.686417  -1.056470     -0.731667
    B_directional_quarterly_long_only_borrow0_strict   strict_complete  0.082763           2.568920   0.432950     -0.497186
   B_directional_quarterly_short_only_borrow0_strict strict_incomplete       NaN                NaN        NaN           NaN
B_directional_quarterly_short_only_borrow0.01_strict strict_incomplete       NaN                NaN        NaN           NaN
B_directional_quarterly_short_only_borrow0.03_strict strict_incomplete       NaN                NaN        NaN           NaN
   B_directional_quarterly_long_short_borrow0_strict strict_incomplete       NaN                NaN        NaN           NaN
B_directional_quarterly_long_short_borrow0.01_strict strict_incomplete       NaN                NaN        NaN           NaN
B_directional_quarterly_long_short_borrow0.03_strict strict_incomplete       NaN                NaN        NaN           NaN
       B_directional_annual_long_only_borrow0_strict   strict_complete  0.085233           2.701407   0.458310     -0.497186
      B_directional_annual_short_only_borrow0_strict   strict_complete -0.155886          -0.933562  -0.677105     -0.942307
   B_directional_annual_short_only_borrow0.01_strict   strict_complete -0.166639          -0.945884  -0.726373     -0.952046
   B_directional_annual_short_only_borrow0.03_strict   strict_complete -0.188168          -0.964399  -0.824798     -0.967864
      B_directional_annual_long_short_borrow0_strict   strict_complete -0.029513          -0.380795  -0.525497     -0.488856
   B_directional_annual_long_short_borrow0.01_strict   strict_complete -0.034803          -0.432648  -0.594186     -0.525538
   B_directional_annual_long_short_borrow0.03_strict   strict_complete -0.045386          -0.524393  -0.731502     -0.593261
          B_novelty_monthly_long_only_borrow0_strict   strict_complete  0.079894           2.420558   0.428222     -0.454792
         B_novelty_monthly_short_only_borrow0_strict strict_incomplete       NaN                NaN        NaN           NaN
      B_novelty_monthly_short_only_borrow0.01_strict strict_incomplete       NaN                NaN        NaN           NaN
      B_novelty_monthly_short_only_borrow0.03_strict strict_incomplete       NaN                NaN        NaN           NaN
         B_novelty_monthly_long_short_borrow0_strict strict_incomplete       NaN                NaN        NaN           NaN
      B_novelty_monthly_long_short_borrow0.01_strict strict_incomplete       NaN                NaN        NaN           NaN
      B_novelty_monthly_long_short_borrow0.03_strict strict_incomplete       NaN                NaN        NaN           NaN
        B_attention_monthly_long_only_borrow0_strict   strict_complete  0.080273           2.439834   0.419177     -0.465661
       B_attention_monthly_short_only_borrow0_strict strict_incomplete       NaN                NaN        NaN           NaN
    B_attention_monthly_short_only_borrow0.01_strict strict_incomplete       NaN                NaN        NaN           NaN
    B_attention_monthly_short_only_borrow0.03_strict strict_incomplete       NaN                NaN        NaN           NaN
       B_attention_monthly_long_short_borrow0_strict strict_incomplete       NaN                NaN        NaN           NaN
    B_attention_monthly_long_short_borrow0.01_strict strict_incomplete       NaN                NaN        NaN           NaN
    B_attention_monthly_long_short_borrow0.03_strict strict_incomplete       NaN                NaN        NaN           NaN
           B_delay1_monthly_long_only_borrow0_strict   strict_complete  0.077589           2.305585   0.415190     -0.434823
          B_delay1_monthly_short_only_borrow0_strict strict_incomplete       NaN                NaN        NaN           NaN
       B_delay1_monthly_short_only_borrow0.01_strict strict_incomplete       NaN                NaN        NaN           NaN
       B_delay1_monthly_short_only_borrow0.03_strict strict_incomplete       NaN                NaN        NaN           NaN
          B_delay1_monthly_long_short_borrow0_strict strict_incomplete       NaN                NaN        NaN           NaN
       B_delay1_monthly_long_short_borrow0.01_strict strict_incomplete       NaN                NaN        NaN           NaN
       B_delay1_monthly_long_short_borrow0.03_strict strict_incomplete       NaN                NaN        NaN           NaN



## Interpretation limits

A cash-only result means directional admission failed, not that a profitable/negative news forecast was established. B is retrospective: realized performance cannot establish historically tradable or out-of-sample alpha. Rank IC is summarized by formation date and six-month moving-block bootstrap; overlapping windows and shared historical shocks remain limitations.

Surprise is NOT TESTABLE without compatible prior expectations, units and vintage. Semantic direction and cross-source independent-fact/diffusion attribution are NOT TESTABLE without a validated direction rule and economic-event identity. Headers and attention are not polarity.

Cash and short proceeds earn zero interest. Borrow scenarios assume availability at 0/1/3% and do not cover verified historical financing, recalls or close-out restrictions. Total-return short P&L already includes reversed distributions. Strict/scenario names refer only to CRSP return treatment, not strict news PIT or executable returns.

Incomplete paths stop at the first unresolved held-security event; their full-period metrics are blank and partial metrics are separate. MP provisional valuations and Pn delayed returns follow the existing engine. No frozen Price benchmark code/results were rerun.



See CSV/Parquet ledgers, source_month_coverage.csv, missing_events.csv, field_usage_lineage.csv and limitations.json for exact scope.