"""Reproducible event diagnostics entry; no strategy or portfolio backtest."""
import sys,argparse,logging,json,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from method.news_event_study import execute
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--config',default='config/news_event_diagnostics.json');p.add_argument('--output',required=True);p.add_argument('--smoke',action='store_true');p.add_argument('--analysis-only',action='store_true');p.add_argument('--finalize-only',action='store_true');p.add_argument('--interrupted-log');a=p.parse_args()
 logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s')
 cfg=json.loads(Path(a.config).read_text())
 if a.finalize_only:
  from method.news_event_statistics import finalize_cached
  finalize_cached(Path(a.output),cfg)
 elif a.analysis_only:
  if a.interrupted_log:
   from data.news.event_source_repair import certify_interrupted_extraction
   certify_interrupted_extraction(Path(a.output),Path(a.interrupted_log))
  from method.news_event_statistics import analyze
  analyze(Path(a.output),cfg)
 else:execute(cfg,Path(a.output),smoke=a.smoke)
