"""Complete source mapping audit only; no news signal or portfolio recalculation."""
import sys,json,time,logging
from pathlib import Path
import argparse
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from data.collect import DataAccess
from data.news.mapping import target_universe_links
from data.news.diagnostics import metadata_mapping_census

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('run',type=Path);args=p.parse_args();out=args.run/'metadata_mapping_validation';out.mkdir(exist_ok=True)
 logging.basicConfig(level=logging.INFO,format='%(asctime)s %(message)s');then=time.monotonic();db=DataAccess('edxh')
 try:
  members,links,failures=target_universe_links(db,'2008-07-01','2025-12-31')
  links.to_parquet(out/'audit_identifier_links.parquet',index=False)
  report,features=metadata_mapping_census(db,links)
  report.to_csv(out/'source_year_mapping_rates.csv',index=False);features.to_parquet(out/'metadata_company_day_audit.parquet',index=False)
  (out/'run_summary.json').write_text(json.dumps({'status':'complete' if report.status.eq('measured').all() else 'partial','queries':len(db.query_stats),'elapsed_seconds':round(time.monotonic()-then,2),'rows':len(features),'mapping_chain_failures':failures,'provenance':'post-extraction identity audit of same WRDS official-link views; not substitution for original strategy mapping or historical knowledge-date proof','raw_text_saved':False,'strategy_rerun':False},indent=2))
 finally:db.close()
 print(out)
if __name__=='__main__':main()
