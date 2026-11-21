"""Uncapped, resumable multi-source News-Only historical research; never reruns Price."""
import argparse,json,logging,os,sys,time,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import pandas as pd
from data.collect import DataAccess
from data.news.mapping import target_universe_links
from data.news.timestamps import MarketClock
from data.news.history import extract_history


def frozen_hashes():
    names=['data/collect.py','config/settings.json','method/engine.py','method/signals.py','method/price_variants.py',
        'method/monthly_long_only.py','method/report.py','method/missing_returns.py','experiments/intermediate_beta_neutral.py',
        'experiments/intermediate_long_history.py','research/intermediate_beta_neutral.md']
    paths=[ROOT/p for p in names]+list((ROOT/'result/experiments/intermediate_beta_neutral').rglob('*'))
    return {str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths if p.is_file()}


def validate_resume(out,base,cfg):
    """Resume only a matching unfinished News run, never a frozen/other result tree."""
    out=Path(out).resolve();base=Path(base).resolve()
    if not out.is_relative_to(base):raise ValueError('Resume must be inside the News-Only result tree')
    snapshot=out/'config_snapshot.json'
    if not snapshot.exists():raise ValueError('Resume requires an existing News-Only configuration snapshot')
    if json.loads(snapshot.read_text())!=cfg:raise ValueError('Resume configuration changed; create a new run instead')
    summary=out/'run_summary.json'
    if summary.exists() and str(json.loads(summary.read_text()).get('status','')).startswith('finished'):
        raise ValueError('Finalized research results cannot be overwritten by --resume; create a new run')


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--config',default='config/news_only_backtest.json')
    p.add_argument('--resume',type=Path);p.add_argument('--extract-only',action='store_true');args=p.parse_args()
    cfg=json.loads((ROOT/args.config).read_text());out=(args.resume or ROOT/cfg['output']/f'run_{time.time_ns()}').resolve()
    if args.resume:
        try:validate_resume(out,ROOT/cfg['output'],cfg)
        except ValueError as exc:p.error(str(exc))
    out.mkdir(parents=True,exist_ok=True);frozen=frozen_hashes();then=time.monotonic()
    previous_frozen=out/'frozen_before.json'
    if previous_frozen.exists():
        protected=json.loads(previous_frozen.read_text())
        changed=[k for k,v in protected.items() if frozen.get(k)!=v]
        if changed:raise ValueError('Frozen files changed since initial run: '+','.join(changed))
        frozen=protected
    (out/'config_snapshot.json').write_text(json.dumps(cfg,indent=2));(out/'frozen_before.json').write_text(json.dumps(frozen,indent=2))
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(message)s',handlers=[logging.StreamHandler(),logging.FileHandler(ROOT/'logs'/f'news_only_{out.name}.log')])
    (ROOT/cfg['output']/'latest_run.json').write_text(json.dumps({'output':str(out)},indent=2))
    os.environ['PGOPTIONS']=f"-c statement_timeout={cfg['statement_timeout_ms']}"
    clock=MarketClock(cfg['warm_start'],pd.Timestamp(cfg['end'])+pd.Timedelta(days=15));db=None
    state={'status':'running','out':str(out),'start':cfg['start'],'end':cfg['end'],'price_benchmark_rerun':False}
    try:
        db=DataAccess(json.loads((ROOT/'config/settings.json').read_text())['wrds_user'])
        members,links,errors=target_universe_links(db,cfg['warm_start'],cfg['end'])
        (out/'mapping_chain_failures.json').write_text(json.dumps(errors,indent=2))
        logging.info('Historic universe PERMNOs=%d official interval links=%d',members.permno.nunique(),len(links))
        daily,coverage=extract_history(db,members,links,clock,cfg,out/'blocks')
        # Prior completed blocks may retain raw P/A candidate polarity. Final field admission
        # does not certify open-market/security-class context merely from transaction code P.
        # Preserve original immutable block artifacts; apply the same admission to every year.
        daily['extracted_positive_candidate']=daily.positive
        restricted=daily.version.eq('A')&daily.source.eq('sec_insiders')
        daily.loc[restricted,['positive','negative','novel_net']]=0
        daily.loc[restricted,'neutral']=daily.loc[restricted,'total']
        coverage['prior_extraction_A_candidate']=coverage.directional_A
        coverage['directional_A']=0
        daily.to_parquet(out/'directional_daily_features.parquet',index=False);coverage.to_csv(out/'source_month_coverage.csv',index=False)
        if not args.extract_only:
            from method.news_only_evaluation import execute_research
            execute_research(db,members,links,daily,coverage,clock,cfg,out)
        state.update(status='extraction_complete' if args.extract_only else ('finished_with_data_gaps' if coverage.status.ne('archive_query_complete').any() else 'finished'),complete_blocks=int(coverage.status.eq('archive_query_complete').sum()),failed_blocks=int(coverage.status.ne('archive_query_complete').sum()))
    except BaseException as exc:
        state.update(status='failed',error_type=type(exc).__name__,error=str(exc));logging.exception('News-Only run failed')
        raise
    finally:
        if db is not None:
            db.close();state['query_count']=len(db.query_stats);pd.DataFrame(db.query_stats).to_csv(out/f'query_timings_{time.time_ns()}.csv',index=False)
        state['elapsed_seconds']=round(time.monotonic()-then,2);current_frozen=frozen_hashes();state['frozen_changed']=[k for k,v in frozen.items() if current_frozen.get(k)!=v]
        (out/'run_summary.json').write_text(json.dumps(state,indent=2));assert not state['frozen_changed']
        logging.info('NEWS ONLY RUN %s',state)

if __name__=='__main__':main()
