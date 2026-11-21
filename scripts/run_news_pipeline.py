"""Targeted WRDS News data audit and field-level PIT validation. No model/backtest."""
import argparse
import hashlib
import json
import logging
import os
from pathlib import Path
import sys
import time
import pandas as pd
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from data.collect import DataAccess
from data.news.adapters import WRDSAdapter,discover,error_evidence,enrich_related
from data.news.sources import profiles
from data.news.mapping import target_universe_links
from data.news.timestamps import MarketClock
from data.news.pipeline import NewsPipeline
from data.news.audit import write_audit,write_source_docs,write_field_audit,write_field_source_addendum
from data.news.features import historical_base_panel,to_company_date_panel,category_features,observed_price_context

CORE=('ravenpack','ravenpack_macro','ciq_keydev','ciq_transcripts','sec','sec_insiders','ibes')


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--config',default='config/news_pipeline.json');parser.add_argument('--smoke',action='store_true')
    args=parser.parse_args()
    if not args.smoke:parser.error('--smoke explicitly authorizes a bounded live targeted data validation')
    cfg=json.loads((ROOT/args.config).read_text());started=time.monotonic();parent=ROOT/cfg['output'];previous=None
    if (parent/'latest_run.json').exists():previous=Path(json.loads((parent/'latest_run.json').read_text())['output'])
    baseline_path=(ROOT/cfg['comparison_baseline']) if cfg.get('comparison_baseline') else (previous/'run_summary.json' if previous else None)
    baseline=json.loads(baseline_path.read_text()) if baseline_path and baseline_path.exists() else {}
    out=parent/f'field_pit_{time.time_ns()}';out.mkdir(parents=True,exist_ok=False)
    log=ROOT/'logs'/f'news_field_pit_{time.strftime("%Y%m%d_%H%M%S")}.log'
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(message)s',handlers=[logging.StreamHandler(),logging.FileHandler(log)])
    start,end=cfg['smoke_start'],cfg['smoke_end'];warm=str((pd.Timestamp(start)-pd.DateOffset(months=max(18,cfg.get('price_warmup_months',18)))).date())
    os.environ['PGOPTIONS']=f"-c statement_timeout={int(cfg['statement_timeout_ms'])}"
    clock=MarketClock(warm,pd.Timestamp(end)+pd.Timedelta(days=20))
    calendar=clock.sessions[(clock.sessions>=pd.Timestamp(warm))&(clock.sessions<=pd.Timestamp(end))]
    db=DataAccess(json.loads((ROOT/'config/settings.json').read_text())['wrds_user'])
    status=[];event_frames=[];related=[];manifest={'field_pit_version':'v2','raw_saved':False,'sources':{},'log_file':str(log)}
    try:
        schemas,tables=discover(db);manifest['schemas']=schemas.to_dict('records');manifest['catalog_tables']=tables.to_dict('records')
        members,links,mapping_errors=target_universe_links(db,start,end);manifest['mapping_errors']=mapping_errors
        logging.info('PIT members=%d, official interval links=%d',members.permno.nunique(),len(links))
        universe_mapping=[]
        for source in ('ravenpack','ciq_keydev','ciq_transcripts','sec','sec_insiders','ibes'):
            g=links[links.source==source]
            universe_mapping.append(dict(source=source,target_PERMNOs=members.permno.nunique(),linked_PERMNOs=g.permno.nunique(),linked_entities=g.source_entity_id.nunique(),
               missing_PERMNOs=members.permno.nunique()-g.permno.nunique(),coverage=g.permno.nunique()/members.permno.nunique(),known_at_verified=False))
        pd.DataFrame(universe_mapping).to_csv(out/'universe_mapping_coverage.csv',index=False)
        # A single price read for all source paths; necessary 18-month initialization stays in memory.
        prices=db.prices(warm,end,start,audit_actions=True,include_liquidity=True)
        benchmark=db.benchmark(warm,end)
        levels=benchmark.assign(datadate=pd.to_datetime(benchmark.datadate)).set_index('datadate').prccddiv.astype(float).sort_index()
        market=levels.pct_change(fill_method=None)
        raw_counts=[];ciq_versions=[]
        for spec in profiles(pd.Timestamp(start).year):
            a=WRDSAdapter(db,spec);cols=a.inspect_schema();permission=a.check_access()
            row=dict(source=spec.source,table=f'{spec.schema}.{spec.table}',columns=cols.column_name.tolist(),notes=spec.notes,**permission)
            manifest['sources'][spec.source]={'columns':cols.to_dict('records'),'permission':permission}
            row.update(smoke_rows=0,access='denied' if permission['status']=='UNAVAILABLE' else 'readable',text_access='not_fetched')
            if spec.source not in CORE:status.append(row);continue
            if permission['status']=='UNAVAILABLE':status.append(row);continue
            ids=None if spec.source=='ravenpack_macro' else links.loc[links.source.eq(spec.source),'source_entity_id'].dropna().unique().tolist()
            if ids is not None and not len(ids):row.update(access='no_target_identifier_links');status.append(row);continue
            if spec.source=='ciq_keydev':ids=[int(float(v)) for v in ids]
            if spec.source=='ciq_transcripts':ids=[int(float(v)) for v in ids]
            logging.info('Fetching %s target_entities=%s',spec.source,len(ids) if ids is not None else 'macro_no_security_filter')
            try:
                filters=({'form':['10-K','10-Q','8-K','10-K/A','10-Q/A','8-K/A']} if spec.source=='sec' else
                         ({'documenttype':['4','4/A']} if spec.source=='sec_insiders' else {}))
                row['source_filters']=filters
                chunks=list(a.fetch(start,end,identifiers=ids,limit=cfg['smoke_rows_per_source'],chunk_days=cfg['chunk_days'],filters=filters))
                raw=pd.concat(chunks,ignore_index=True) if chunks else pd.DataFrame();n=a.normalize(raw)
                row['smoke_rows']=len(raw);row['target_identifiers']=len(ids) if ids is not None else None
                row['limit_reached']=len(raw)>=cfg['smoke_rows_per_source'];raw_counts.append({'source':spec.source,'raw_records':len(raw),'sample_truncated':row['limit_reached']})
                if spec.source=='ciq_keydev':ciq_versions=raw[[c for c in ('keydevid','companyid','announceddateutc','entereddateutc','lastmodifieddateutc','speffectivedate','sptodate') if c in raw]].to_dict('records')
                try:n,report=enrich_related(db,spec.source,n,prefix_chars=cfg.get('related_text_prefix_chars',8192),row_limit=cfg.get('related_rows_limit',600));related.append(report)
                except Exception as exc:related.append({'source':spec.source,**error_evidence(exc),'related_rows':0})
                event_frames.append(n);row['text_access']='actual_prefix_or_summary_in_memory' if n.text_available.any() else 'no_text_in_sample'
            except Exception as exc:row.update(access='query_failed',**error_evidence(exc))
            status.append(row)
        manifest.update(related_payloads=related,target_member_count=members.permno.nunique(),official_link_count=len(links),
                        price_rows=len(prices),price_warmup_start=warm,price_query_count=1,queries=db.query_stats)
    finally:db.close()
    (out/'schema_manifest.json').write_text(json.dumps(manifest,indent=2,default=str))
    pd.DataFrame(raw_counts).to_csv(out/'source_raw_counts.csv',index=False)
    pd.DataFrame(ciq_versions).to_csv(out/'ciq_version_evidence.csv',index=False)
    pd.DataFrame([{k:v for k,v in r.items() if k!='columns'} for r in status]).to_csv(out/'source_access.csv',index=False)
    if not event_frames:raise RuntimeError('No targeted records; source/schema reports saved')
    events=pd.concat([f for f in event_frames if len(f)],ignore_index=True)
    result=NewsPipeline(clock).run(events,links,pd.Timestamp(end,tz='UTC')+pd.Timedelta(days=1)-pd.Timedelta(microseconds=1))
    summary=write_audit(result,out)
    context=observed_price_context(prices,calendar=calendar,market=market)
    output=context[(context.dlycaldt>=pd.Timestamp(start))&(context.dlycaldt<=pd.Timestamp(end))]
    research_sessions=calendar[calendar>=pd.Timestamp(start)];base=historical_base_panel(members,research_sessions)
    # Finite samples cannot certify vendor/entity continuity. Leave No-News unknown.
    coverage=pd.concat([base.assign(source=r['source'],coverage_status='source_unavailable' if r['status']=='UNAVAILABLE' else 'coverage_gap') for r in status],ignore_index=True)
    panel=to_company_date_panel(base,result.views['event_level'],clock,[r['source'] for r in status],coverage,output,cfg['sentiment_scales'])
    panel.loc[panel.has_actual_news_features].drop(columns=['feat_price_observed_return'],errors='ignore').to_csv(out/'company_date_candidate_panel.csv',index=False)
    panel[['permno','date','source','pit_evidence_level','coverage_status','news_state','news_count','has_actual_news_features']].to_csv(out/'company_date_coverage_panel.csv',index=False)
    categories=category_features(result.views['event_level']);categories.to_csv(out/'category_specific_features.csv',index=False)
    price_cols=['permno','dlycaldt','context_status']+[c for c in output if c.startswith('feat_price_') and c!='feat_price_observed_return']
    output[price_cols].to_csv(out/'price_context_qc.csv',index=False)
    measured=write_field_audit(result,panel,context,status,out,start,end,baseline)
    summary.update(measured,start=start,end=end,price_warmup_start=warm,price_warmup_months=cfg.get('price_warmup_months',18),
       price_query_count=1,query_count=len(db.query_stats),elapsed_seconds=round(time.monotonic()-started,2),
       base_panel_rows=len(base),company_date_panel_rows=len(panel),category_specific_rows=len(categories),
       source_status={r['source']:r['access'] for r in status},models_trained=False,backtests_run=False,
       no_news_policy='unknown unless independent source/entity completeness evidence; finite sample never proves zero news',
       source_evidence_notes='STRICT applies only to used field groups; unknown analysis/text fields stay EXPLORATORY',related_payloads=related)
    (out/'run_summary.json').write_text(json.dumps(summary,indent=2,default=str))
    # Preserve previously obtained yearly evidence; explicitly record its origin rather than rerunning 144 probes.
    old_cov=previous/'source_coverage_by_year.csv' if previous else None
    cov=pd.read_csv(old_cov) if old_cov and old_cov.exists() else pd.DataFrame()
    if len(cov):cov.assign(evidence_origin=str(old_cov),new_run_requeried=False).to_csv(out/'source_coverage_by_year.csv',index=False)
    write_source_docs(status,cov,ROOT/'data/news/docs/SOURCE_AUDIT.md')
    write_field_source_addendum(out,ROOT/'data/news/docs/SOURCE_AUDIT.md')
    (parent/'latest_run.json').write_text(json.dumps({'output':str(out),'summary':'run_summary.json'},indent=2))
    logging.info('Field-level validation complete: %s; actual feature rows=%d',out,summary['company_date_actual_feature_rows'])

if __name__=='__main__':main()
