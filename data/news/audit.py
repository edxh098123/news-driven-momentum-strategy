"""Persist only schema, counts, hashes and derived diagnostics, never licensed news text."""
import json
from pathlib import Path
import pandas as pd


def missingness(events):
    rows=[]
    for source,g in events.groupby('source'):
        for column in ['available_at_utc','permno','sentiment_raw','relevance_raw','novelty_raw','headline','body_or_summary']:
            rows.append(dict(source=source,field=column,rows=len(g),missing=int(g[column].isna().sum()),
                             missing_reason='source_field_absent_or_null; do not impute neutral'))
    return pd.DataFrame(rows,columns=['source','field','rows','missing','missing_reason'])


def write_audit(result,out):
    out=Path(out);out.mkdir(parents=True,exist_ok=True);x=result.views['event_level']
    def save(name,frame):frame.to_csv(out/f'{name}.csv',index=False)
    save('stage_counts',result.audit['stage_counts'])
    save('missingness_by_source',missingness(x))
    save('mapping_coverage',x.groupby(['source','mapping_status'],dropna=False).agg(rows=('event_uid','size'),events=('event_uid','nunique')).reset_index())
    save('pit_availability_audit',x.groupby(['source','availability_evidence','strict_eligible'],dropna=False).agg(rows=('event_uid','size'),events=('event_uid','nunique')).reset_index())
    save('dedup_and_diffusion_audit',x.groupby(['source','diffusion_class'],dropna=False).agg(rows=('event_uid','size'),events=('event_uid','nunique')).reset_index())
    save('technical_duplicates_audit',result.audit['technical_duplicates'])
    save('layer_classification_audit',x[['source','event_uid','information_layers','economic_themes','orthogonalization']].drop_duplicates('event_uid'))
    save('text_template_audit',x[['source','event_uid','text_hash','text_transform_spans','semantic_branch_available','numerical_branch_available']].drop_duplicates('event_uid'))
    save('cross_firm_edge_audit',result.audit['cross_firm_edge_audit'])
    save('excluded_records_audit',result.audit['excluded_records_audit'])
    return {'input_rows':len(result.views['normalized']),'mapped_rows':len(result.views['stage1_entity_time']),
            'event_rows':len(x),'unique_events':x.event_uid.nunique(),'strict_event_rows':len(result.views['strict_events']),
            'technical_duplicates':len(result.audit['technical_duplicates']),
            'excluded_reason_counts':result.audit['excluded_records_audit'].reason.value_counts().to_dict()}


def write_source_docs(rows,coverage,path,manifest=None):
    lines=['# Actual WRDS source audit','',
       'Audit uses current account catalog/column inspection and real SELECT checks. Read permission is not a redistribution license. No licensed raw text is persisted.',
       'Annual coverage is bounded date-presence evidence (at most two rows per source/year), not a full count or proof of uninterrupted entity coverage. Exact population min/max and licensed full-history completeness remain unverified.',
       'READY requires verified availability, version and mapping evidence; readable current snapshots are LIMITED. UNAVAILABLE sources retain adapters.','']
    for row in rows:
        lines.extend([f"## {row['source']} — {row['status']}",f"- Table: `{row['table']}`; access: {row.get('access')}; sampled rows: {row.get('smoke_rows',0)}.",
                      f"- Raw text field query: {row.get('text_access','not_probed')}; long-term text storage/redistribution: unverified, disabled.",
                      f"- Fields: {', '.join(row.get('columns',[]))}.",f"- PIT/mapping limitations: {row.get('notes','')}",
                      f"- Error evidence: {row.get('error_type','none')} / {row.get('sqlstate','none')}"])
        c=coverage[coverage.source==row['source']] if len(coverage) else pd.DataFrame()
        yes=c.loc[c.sample_rows.fillna(0)>0,'year'].tolist() if 'sample_rows' in c else []
        lines.append(f'- Years with observed bounded rows: {yes}; see source_coverage_by_year.csv for failures/missing years.')
        if 'observed_sample_min' in c:
            lines.append('- Sample time bounds are in the coverage report; they are not global first/last available dates.')
        lines.append('')
    if manifest:
        lines.extend(['## Related text / transaction reads','',json.dumps(manifest.get('related_access_checks',{}),indent=2,default=str),'',
                      '## Official historical link access',''])
        for item in manifest.get('link_tables',[]):
            lines.append(f"- `{item['table']}`: {item['access']}; known-at verified: False; columns: {', '.join(c['column_name'] for c in item['columns'])}.")
        lines.extend(['','Mapping-chain query failures (not silently repaired):',json.dumps(manifest.get('mapping_errors',[]),indent=2,default=str),''])
    lines.extend(['## Source interpretation gaps','',
      '- RavenPack DJPR equities/global-macro tables provide headline/event_text in the catalog; vendor analytics and NIP/similarity metrics remain raw until scale and timestamp/revision semantics are certified. Full newswire article text is not inferred from event_text.',
      '- CIQ KeyDev UTC announce, entered and lastmodified fields are distinct. Current row content is exposed no earlier than the maximum of these times; an old content version is not reconstructed from a revised row.',
      '- Transcript headers and speaker/component text have separate permission checks. Creation alone does not prove historical component availability; late corrected text remains excluded from strict PIT.',
      '- SEC records expose filing/acceptance/publication dates. SEC reporting period and insider transaction dates are not disclosure dates. Full text and Form4 transaction availability are audited separately.',
      '- IBES detu_epsus is unadjusted detail. No surprise or historical consensus is produced without matching activation timezone, fiscal period, share basis, currency, units and pre-announcement forecast availability.',
      '- Historical official interval links do not establish when a link was publicly known. Current-ticker matching is prohibited. Temporal matches without known-at evidence are historical_interval_only, not mapped_pit.',
      '- FactSet supply-chain effective dates lack known-at evidence; no direction is inferred. Revere/sample schemas are not substituted when the licensed full product is denied.',
      '- Datastream announceddate means database entry date, not an economic calendar publication timestamp. First release, consensus and revision vintages are unverified; macro surprise unavailable.'])
    Path(path).write_text('\n'.join(lines)+'\n')


def write_field_audit(result,panel,context,source_rows,out,research_start,research_end,baseline=None):
    """Honest feature counts and independent blockers; never count blank panels as success."""
    out=Path(out);x=result.views['event_level'];rows=[];criteria=[]
    for event in x.to_dict('records'):
        for group,evidence in (event.get('field_pit') or {}).items():
            rows.append(dict(source=event['source'],event_uid=event['event_uid'],source_record_id=event['source_record_id'],
                permno=event.get('permno'),field_group=group,level=evidence['level'],usable_at=evidence['usable_at'],
                reason=evidence['reason'],evidence=evidence.get('evidence')))
        for name,failed in (event.get('pit_conditions') or {}).items():
            criteria.append(dict(source=event['source'],criterion=name,failed=bool(failed),event_uid=event['event_uid']))
    field=pd.DataFrame(rows);field.to_csv(out/'field_level_pit_audit.csv',index=False)
    independent=pd.DataFrame(criteria).drop_duplicates(['source','event_uid','criterion']).groupby(['source','criterion']).agg(checked=('failed','size'),failed=('failed','sum')).reset_index()
    independent.to_csv(out/'pit_independent_exclusions.csv',index=False)
    mapping=[]
    for source,g in x.groupby('source'):
        raw=len(g.drop_duplicates('event_uid'));unique=g[g.mapping_classification=='successful_unique_mapping'].event_uid.nunique()
        ambiguous=g[g.mapping_classification=='ambiguous_mapping'].event_uid.nunique();macro=g[g.mapping_classification=='macro_no_permno_required'].event_uid.nunique()
        mapping.append(dict(source=source,raw_records=raw,successful_unique_mapping=unique,unique_mapping_rate=unique/raw if raw and not macro else None,
           ambiguous_mapping=ambiguous,historical_interval_only=g[g.mapping_classification=='historical_interval_only'].event_uid.nunique(),
           mapping_unresolved=g[g.mapping_classification=='mapping_unresolved'].event_uid.nunique(),macro_no_permno_required=macro))
    pd.DataFrame(mapping).to_csv(out/'mapping_rates.csv',index=False)
    safe=['source','source_record_id','source_event_id','source_entity_id','permno','event_uid','mapping_classification','historical_mapping_evidence',
          'publication_time','vendor_received_or_entered_time','content_version_time','trading_usable_time','pit_evidence_level','pit_exclusion_reason',
          'semantic_feature_level','numerical_feature_level','text_sample_scope','metadata_observation_key','document_observation_count','observed_numeric_feature_count','observed_analytics_feature_count','sentiment_raw','relevance_raw','novelty_raw',
          'event_similarity_days_raw','historical_similarity_max','reprint_count','distinct_source_count','diffusion_speed','event_update_count',
          'novelty_continuous','novelty_missing_reason','information_density_proxy','diffusion_feature_level','diffusion_scope']
    safe+=[c for c in x if c.startswith('feat_') or c.startswith('num_')]
    historical=x[[c for c in safe if c in x]].copy()
    exploratory=historical.copy();exploratory['record_metadata_level']=exploratory.pit_evidence_level
    exploratory['pit_evidence_level']='EXPLORATORY';exploratory['derived_feature_usable_at']=pd.NaT
    exploratory.to_csv(out/'exploratory_observed_features.csv',index=False)
    # The main historical table never dates unknown-version text/scores to an old receipt.
    for i,row in x.iterrows():
        for col in historical:
            if col in ('sentiment_raw','relevance_raw','novelty_raw','event_similarity_days_raw','observed_analytics_feature_count'):
                historical.at[i,col]=None  # Vendor analytics versions are not certified in this run.
            if col in ('historical_similarity_max','reprint_count','distinct_source_count','diffusion_speed','event_update_count','information_density_proxy') and row.semantic_feature_level=='EXPLORATORY':historical.at[i,col]=None
            if col.startswith('feat_') and not col.startswith('feat_price_') and col not in ('feat_net_buy_fraction_of_float','feat_earnings_surprise'):
                if row.semantic_feature_level=='EXPLORATORY':historical.at[i,col]=None
            if (col.startswith('num_') or col=='observed_numeric_feature_count') and row.numerical_feature_level=='EXPLORATORY':historical.at[i,col]=None
    historical[historical.pit_evidence_level.isin(['STRICT','CONSERVATIVE'])].to_csv(out/'event_level_candidate_features.csv',index=False)
    x[['source','event_uid','mapping_classification','mapping_failure_reason','permno'] if 'mapping_failure_reason' in x else ['source','event_uid','mapping_classification','permno']].to_csv(out/'mapping_records_audit.csv',index=False)
    source_counts=[]
    for source,g in x.groupby('source'):
        c=panel[panel.source==source];actual=c[c.has_actual_news_features]
        source_counts.append(dict(source=source,normalized_records=g.event_uid.nunique(),
            STRICT=g[g.pit_evidence_level=='STRICT'].event_uid.nunique(),CONSERVATIVE=g[g.pit_evidence_level=='CONSERVATIVE'].event_uid.nunique(),EXPLORATORY=g[g.pit_evidence_level=='EXPLORATORY'].event_uid.nunique(),
            event_rows_with_observed_text_features=int(g.feat_semantic_char_count.notna().sum()),
            event_rows_with_observed_numeric_features=int((g.observed_numeric_feature_count>0).sum()),
            historical_event_text_features=int((g.semantic_feature_level.isin(['STRICT','CONSERVATIVE']) & g.pit_evidence_level.isin(['STRICT','CONSERVATIVE']) & g.feat_semantic_char_count.notna()).sum()),
            historical_event_numeric_features=int((g.numerical_feature_level.isin(['STRICT','CONSERVATIVE']) & g.pit_evidence_level.isin(['STRICT','CONSERVATIVE']) & (g.observed_numeric_feature_count>0)).sum()),
            historical_company_date_rows_with_real_features=len(actual),semantic_company_date_rows=int((actual.semantic_event_count.fillna(0)>0).sum()),
            numeric_company_date_rows=int((actual.numerical_event_count.fillna(0)>0).sum())))
    counts=pd.DataFrame(source_counts);counts.to_csv(out/'source_feature_counts.csv',index=False)
    coverage=panel.groupby(['source','pit_evidence_level']).agg(base_rows=('permno','size'),identified_rows=('has_actual_news_features','sum'),
         no_news_determined_rows=('news_state',lambda s:int(s.eq('no_identified_news').sum())))
    coverage['identified_news_rate']=coverage.identified_rows/coverage.base_rows
    coverage['no_news_determined_rate']=coverage.no_news_determined_rows/coverage.base_rows
    coverage.reset_index().to_csv(out/'news_coverage_rates.csv',index=False)
    before=context[context.dlycaldt<pd.Timestamp(research_start)]
    warm=before.groupby('permno').agg(warmup_sessions=('dlycaldt','size'),warmup_valid_returns=('observed_single_session_return','count'))
    window=context[(context.dlycaldt>=pd.Timestamp(research_start))&(context.dlycaldt<=pd.Timestamp(research_end))]
    current=window.groupby('permno').agg(research_rows=('dlycaldt','size'),vol20_valid=('feat_price_rolling_vol20','count'),
      vol252_valid=('feat_price_rolling_vol252','count'),ma20_valid=('feat_price_total_return_ma20','count'),ma252_valid=('feat_price_total_return_ma252','count'),
      abnormal_return_valid=('feat_price_abnormal_return_market','count'),abnormal_volume_valid=('feat_price_abnormal_volume','count'))
    warm_report=warm.join(current,how='outer').reset_index()
    warm_report['required_prior_observations']=252
    warm_report['warmup_gap_reason']=warm_report.warmup_valid_returns.map(lambda n:'no_prior_return_history_in_query_window' if n==0 else ('insufficient_valid_prior_returns' if n<252 else 'sufficient_observed_initialization'))
    warm_report.to_csv(out/'price_warmup_coverage.csv',index=False)
    if baseline:
        comparison={'previous_input_records':baseline.get('input_rows'),'previous_strict_records':baseline.get('strict_event_rows'),
                    'previous_price_warmup_months':0,'current_input_records':x.event_uid.nunique(),
                    'current_STRICT':int(x[x.pit_evidence_level=='STRICT'].event_uid.nunique()),
                    'current_CONSERVATIVE':int(x[x.pit_evidence_level=='CONSERVATIVE'].event_uid.nunique()),
                    'current_EXPLORATORY':int(x[x.pit_evidence_level=='EXPLORATORY'].event_uid.nunique()),
                    'note':'Targeted sample/window changed; count increases are not a paired statistical experiment. No historical borrowing/portfolio run.'}
        (out/'before_after_validation.json').write_text(json.dumps(comparison,indent=2))
    return {'source_features':source_counts,'company_date_actual_feature_rows':int(panel.has_actual_news_features.sum()),
            'event_text_feature_rows':int(x.feat_semantic_char_count.notna().sum()),'event_numeric_feature_rows':int((x.observed_numeric_feature_count>0).sum())}


def write_field_source_addendum(out,path):
    out=Path(out);path=Path(path);summary=json.loads((out/'run_summary.json').read_text())
    features=pd.read_csv(out/'source_feature_counts.csv');mapping=pd.read_csv(out/'universe_mapping_coverage.csv')
    text=path.read_text();marker='# Actual WRDS source audit';text=text[text.index(marker):] if marker in text else text
    lines=['# WRDS source audit — current field-level PIT v2','',f'Latest executed validation: `{out}`.',
       'Current status is field-specific. STRICT/CONSERVATIVE/EXPLORATORY are not source-wide labels, and a verified receipt clock does not certify later analysis fields. No READY source or historical tradability is asserted.',
       'Annual presence lists in the preserved baseline audit below are inherited evidence, not rechecked population coverage or certification of changed source views.','',
       '| Source | Raw records | STRICT | CONSERVATIVE | EXPLORATORY | Actual historical company-date feature rows |',
       '|---|---:|---:|---:|---:|---:|']
    raw=pd.read_csv(out/'source_raw_counts.csv').set_index('source').raw_records.to_dict()
    for r in features.to_dict('records'):lines.append(f"| {r['source']} | {raw.get(r['source'],0)} | {r['STRICT']} | {r['CONSERVATIVE']} | {r['EXPLORATORY']} | {r['historical_company_date_rows_with_real_features']} |")
    lines.extend(['','## Historical target-link coverage (not the conditional sample mapping rate)','',
                  '| Source | Target PERMNOs | Linked PERMNOs | Missing PERMNOs | Historical knowledge timestamp certified |',
                  '|---|---:|---:|---:|---|'])
    for r in mapping.to_dict('records'):lines.append(f"| {r['source']} | {r['target_PERMNOs']} | {r['linked_PERMNOs']} | {r['missing_PERMNOs']} | No |")
    lines.extend(['','## Evidence and usable branches','',
       '- RP original receipt clock has documentary support. Entity/partition membership, sentiment, relevance, novelty and text vintages remain uncertified. Metadata observations are CONSERVATIVE; analysis values do not enter historical features.',
       '- CIQ announcement/entry/modification and raw SP-effective/to fields remain separate. Old announcements backfilled in 2023 are not moved backwards. Official CIQ links with NULL date boundaries are not opened by assumption. This limits target coverage, even if every fetched row maps uniquely.',
       '- SEC original acceptance uses the documented Eastern-clock convention under an explicit conservative dissemination-day/next-XNYS-open policy. Exact public delivery and WRDS clock preservation are not independently certified. Actual header/search acceptance comparisons are logged. Original-accession text-prefix and Form4 assumptions are CONSERVATIVE, not STRICT.',
       '- IBES REVDATS/REVTIMS are REVIEW, not revision. Activation date metadata can be CONSERVATIVE; unknown timezone, units, numerical versions and prior consensus exclude current EPS values from historical numerical features.',
       '- Transcript header creation metadata is separate from actual component text. Unknown component versions remain EXPLORATORY; current observed text candidates are saved only separately from historical features.',
       '- Source truncation and absent independent coverage keep No-News unknown. A complete stock/date coverage index is separate from the sparse table of actual generated features. No blank panel is counted as successful feature generation.',
       '- See PIT_EVIDENCE.md for primary references and the field_level_pit_audit.csv / pit_independent_exclusions.csv for exact independent blockers.',
       f"- One {summary.get('price_warmup_months',18)}-month price query initializes all paths. Features are output only for the research window; missing/Pn observations are never filled. No model, embeddings or portfolio backtest is run.",
       '', '## Preserved source/schema and previous annual-presence audit',''])
    path.write_text('\n'.join(lines)+'\n\n'+text)
