"""Reports from completed research paths; never queries WRDS or reruns a strategy."""
import json
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt


def create_report(out,cfg,daily,coverage,metric_rows,annual_rows):
    out=Path(out);m=pd.DataFrame(metric_rows);annual=pd.DataFrame(annual_rows)
    cov=coverage.copy()
    if 'raw_rows' not in cov:cov['raw_rows']=np.nan
    cov['year']=pd.to_datetime(cov.start).dt.year
    numeric=[c for c in ('raw_rows','mapped_rows','ambiguous','unresolved','directional_A','directional_B') if c in cov]
    source_year=cov.groupby(['source','year'])[numeric].sum(min_count=1).reset_index()
    status=cov.groupby(['source','year']).status.agg(complete_months=lambda s:int(s.eq('archive_query_complete').sum()),failed_months=lambda s:int(s.ne('archive_query_complete').sum())).reset_index()
    source_year=source_year.merge(status,on=['source','year']);source_year['coverage_scope']='targeted archived records; not real-time full-feed certification'
    source_year.to_csv(out/'source_year_coverage.csv',index=False)
    d=daily.copy();d['year']=pd.to_datetime(d.date).dt.year
    d.groupby(['version','source','year'])[['positive','negative','neutral','total','purchase_count','sale_count','novel_net']].sum().reset_index().to_csv(out/'direction_year_counts.csv',index=False)
    pd.DataFrame([
      {'source':'ravenpack','version':'A','field':'receipt/count only','direction':'UNKNOWN','version_verified':False,'forward_risk':'scores excluded'},
      {'source':'ravenpack','version':'B','field':'ESS sign, ESD>=1 novelty proxy','direction':'sign(ESS)','version_verified':False,'forward_risk':'retrospective annotations; future correction possible'},
      {'source':'sec_insiders','version':'A','field':'original accession P/A and S/D action counts','direction':'UNKNOWN without verified public-market/security-class context','version_verified':False,'forward_risk':'original rendition assumption; P includes private purchases'},
      {'source':'sec_insiders','version':'B','field':'P/A action candidate','direction':'purchase-positive candidate; sales UNKNOWN','version_verified':False,'forward_risk':'issuer/security class and economic-direction assumption'},
      *[{'source':s,'version':'A/B','field':'targeted metadata coverage only','direction':'UNKNOWN','version_verified':False,'forward_risk':'no certified revision/surprise/semantic direction used'} for s in ('ciq_keydev','ciq_transcripts','sec','ibes','ravenpack_macro')]
    ]).to_csv(out/'field_usage_lineage.csv',index=False)
    for version in cfg['versions']:
        dest=out/('version_A_conservative' if version=='A' else 'version_B_retrospective')
        data=m[m.version.eq(version)]
        main=data[data.ablation.eq('directional')&data.scenario.eq('observed')&((data.book.eq('long_only')&data.borrow.eq(0))|(~data.book.eq('long_only')&data.borrow.eq(.01)))]
        main.to_csv(dest/'main_comparison.csv',index=False)
        selected=main[main.frequency.eq('monthly')]
        if len(annual):
            a=annual[annual.path.isin(selected.path)]
            if len(a):
                lookup=selected.set_index('path').book.to_dict();a=a.copy();a['book']=a.path.map(lookup)
                a['complete_year_plot_return']=a.net_return.where(~a.partial_year.astype(bool))
                table=a.pivot(index='year',columns='book',values='complete_year_plot_return')
                fig,ax=plt.subplots(figsize=(12,5));table.plot.bar(ax=ax)
                ax.set_ylabel('Annual net return (incomplete year bars omitted; partial values remain in CSV)');ax.set_title(f'Version {version} Monthly; '+('retrospective' if version=='B' else 'conservative; may be all cash'))
                fig.tight_layout();fig.savefig(dest/'annual_returns.png');plt.close(fig)
                a.to_csv(dest/'annual_leg_attribution.csv',index=False)
        for variable in ('cagr','sharpe','max_drawdown','annualized_turnover'):
            table=main.pivot(index='frequency',columns='book',values=variable)
            if table.notna().any().any():
                fig,ax=plt.subplots(figsize=(9,4));table.plot.bar(ax=ax);ax.set_title(f'Version {version}: {variable}; incomplete full-period values omitted');fig.tight_layout();fig.savefig(dest/(variable+'_by_frequency.png'));plt.close(fig)
        feature=data[data.frequency.eq('monthly')&data.scenario.eq('observed')&((data.book.eq('long_only')&data.borrow.eq(0))|(~data.book.eq('long_only')&data.borrow.eq(.01)))]
        feature.to_csv(dest/'feature_and_delay_comparison.csv',index=False)
        table=feature.pivot(index='ablation',columns='book',values='cagr')
        if table.notna().any().any():
            fig,ax=plt.subplots(figsize=(10,4));table.plot.bar(ax=ax);ax.set_title(f'Version {version}: fixed ablations; Surprise NOT TESTABLE');fig.tight_layout();fig.savefig(dest/'feature_groups.png');plt.close(fig)
    fig,ax=plt.subplots(figsize=(12,5))
    for source,g in source_year.groupby('source'):ax.plot(g.year,g.raw_rows,label=source)
    ax.set_yscale('symlog');ax.set_title('Extracted archive records by source/year; counts are not complete real-time feed coverage');ax.legend(fontsize=7);fig.tight_layout();fig.savefig(out/'source_coverage_by_year.png');plt.close(fig)
    incomplete=m[m.status.str.endswith('incomplete')].copy();incomplete.to_csv(out/'incomplete_paths.csv',index=False)
    lines=['# Multi-Source Directional News-Only Momentum',
      '', '2010–2025 is exploratory historical research. Version A and B are separate. No Price signal is used.',
      '', '## Admission and definitions',
      'Each source score = (positive21 − negative21)/(1 + prior252 ×21/252). The 252-session baseline ends before the current 21-session window. Source scores are divided by their contemporaneous RMS without centering, preserving sign. Fixed source rosters: A Form4 verified direction only; B RavenPack + Form4 purchase-action candidate. A composite is unavailable unless every fixed source has qualified coverage; a measured neutral source can contribute zero, while UNKNOWN never does; archive zero counts are not confirmed No-News.',
      'P/A and S/D denote reported transaction actions. P includes private purchases, and issuer links do not certify the traded security class; A does not infer positive economic news without that context. B treats purchases as an explicitly exploratory positive candidate, and does not treat sales as negative news.',
      'Novelty ablation leaves Form4 unchanged and retains the RavenPack source direction only when its ESS × ESD>=1 event evidence has the same sign. Attention ablation multiplies the directional source score by log(1+count21)/(1+expected21). Directional Only remains fixed. Delay sensitivity shifts every score one trading session before the same execution rule.',
      '', '## Results',
      m[['path','status','cagr','cumulative_return','sharpe','max_drawdown']].to_string(index=False) if len(m) else 'No evaluable paths.',
      '', '## Interpretation limits',
      'A cash-only result means directional admission failed, not that a profitable/negative news forecast was established. B is retrospective: realized performance cannot establish historically tradable or out-of-sample alpha. Rank IC is summarized by formation date and six-month moving-block bootstrap; overlapping windows and shared historical shocks remain limitations.',
      'Surprise is NOT TESTABLE without compatible prior expectations, units and vintage. Semantic direction and cross-source independent-fact/diffusion attribution are NOT TESTABLE without a validated direction rule and economic-event identity. Headers and attention are not polarity.',
      'Cash and short proceeds earn zero interest. Borrow scenarios assume availability at 0/1/3% and do not cover verified historical financing, recalls or close-out restrictions. Total-return short P&L already includes reversed distributions. Strict/scenario names refer only to CRSP return treatment, not strict news PIT or executable returns.',
      'Incomplete paths stop at the first unresolved held-security event; their full-period metrics are blank and partial metrics are separate. MP provisional valuations and Pn delayed returns follow the existing engine. No frozen Price benchmark code/results were rerun.',
      '', 'See CSV/Parquet ledgers, source_month_coverage.csv, missing_events.csv, field_usage_lineage.csv and limitations.json for exact scope.']
    (out/'research_report.md').write_text('\n\n'.join(lines))


def derived_data_audit(daily,coverage,links,members,calendar,cfg,out):
    """Safe evidence reports from exhausted extraction; no extra DB reads or raw text."""
    out=Path(out);d=daily.copy();d['date']=pd.to_datetime(d.date)
    source_year=[]
    for source in coverage.source.unique():
        src_links=links[links.source.eq(source)]
        for year in range(2010,2026):
            start,end=pd.Timestamp(year,1,1),pd.Timestamp(year,12,31)
            u=members[(members.mbrstartdt<=end)&(members.mbrenddt>=start)].permno.nunique()
            matched=src_links[(src_links.valid_from<=end)&(src_links.valid_to>=start)].permno.nunique() if len(src_links) else 0
            source_year.append(dict(source=source,year=year,target_permnos=u,interval_linked_permnos=matched,interval_coverage=matched/u if u else np.nan,known_at_certified=False,macro_requires_permno=source!='ravenpack_macro'))
    pd.DataFrame(source_year).to_csv(out/'universe_link_coverage_by_year.csv',index=False)
    observed=d[(d.version=='B')&(d.permno>=0)&(d.total>0)].copy()
    if len(observed):
        overlap=observed.groupby(['permno','date']).agg(observed_sources=('source','nunique'),archive_rows=('total','sum')).reset_index()
        overlap=overlap[overlap.observed_sources>1]
        overlap['overlap_evidence']='same issuer/session only; economic equivalence unverified'
        overlap['independent_fact_count']=np.nan
        overlap.to_csv(out/'possible_cross_source_overlap.csv',index=False)
    status=d[['source','permno','date','version','total','positive','negative','neutral']].copy()
    status['news_state']=np.where(status.total>0,'NEWS','UNKNOWN')
    status['no_news_certified']=False
    status['independent_economic_events']=np.nan
    status['observation_scope']='derived archived-row counts; absent company/dates remain UNKNOWN'
    status.to_parquet(out/'observed_news_states.parquet',index=False)
    records=[]
    for version,g in d.groupby('version'):
        for source,x in g.groupby('source'):
            total=x.total.sum()
            records.append(dict(version=version,source=source,total_mapped_archive_events=int(total),direction_known=int((x.positive+x.negative).sum()),direction_unknown=int(x.neutral.sum()),direction_known_fraction=(x.positive+x.negative).sum()/total if total else np.nan,confirmed_no_news=0,independent_fact_count=np.nan))
    pd.DataFrame(records).to_csv(out/'direction_admission_summary.csv',index=False)
    evidence={'archive_zero_vs_no_news':'A complete targeted archive query defines database record counts only, not complete real-world news coverage. No absent record is a negative event or confirmed No-News.',
      'event_unit':'RP vendor story/entity/event-index/category/analytics observation after exact selected-field DISTINCT; Form4 accession observation. Reprints with distinct story IDs are retained.',
      'cross_source_overlap':'Same issuer/session flags are possible overlap only, not proof of independent or duplicate economic facts. Source contributions remain separate; no independent-fact claim.',
      'dedup_counts':'Block raw_rows count DISTINCT selected observations. directional_field_census.csv separately measures physical/unique rows, duplicates and used-field nulls for admitted directional sources; unmeasured metadata-only fields remain unavailable, not zero.',
      'missing_fields':'Directional-field census is explicit and status-checked. A per-field null census of unused metadata-only source fields is unavailable, not zero.',
      'metadata_mapping':'CIQ, SEC8K, transcripts and IBES are targeted-ID coverage/count audits only in this implementation. Event-level mapping rate is not measured; whole-universe interval-link coverage is separate.',
      'text':'No licensed raw full text or raw CRSP prices saved. No semantic polarity inferred from headers or unverified text.',
      'borrow_financing':'Stock borrow availability is assumed only in explicitly labeled rate scenarios; cash/short proceeds earn zero; real financing and recall costs remain unverified.'}
    (out/'data_evidence_limits.json').write_text(json.dumps(evidence,indent=2))
