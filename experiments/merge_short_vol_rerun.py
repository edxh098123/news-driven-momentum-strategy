"""Preserve the capped preliminary outputs and merge corrected equal-target rows."""
import json,shutil,sys
from pathlib import Path
import pandas as pd

def main(main_dir,risk_dir):
    main=Path(main_dir);risk=Path(risk_dir)
    v=pd.read_csv(risk/'vol_matched_comparison.csv')
    if len(v)!=3 or set(v.portfolio)!={'A','B','C'} or set(v.policy)!={'vol'}:raise ValueError('Expected exactly three volatility-target paths')
    for name in ('portfolio_comparison.csv','vol_matched_comparison.csv','paired_bootstrap_results.csv','long_book_reconciliation.csv','reconciliation_checks.csv','missing_events.csv','execution_diagnostics.csv'):
        src=main/name;shutil.copy2(src,main/(src.stem+'_capped_preliminary.csv'))
    for name in ('portfolio_comparison.csv','paired_bootstrap_results.csv','long_book_reconciliation.csv','missing_events.csv','execution_diagnostics.csv'):
        prior=pd.read_csv(main/name);new=pd.read_csv(risk/name)
        pd.concat([prior[prior.policy!='vol'],new[new.policy=='vol']],ignore_index=True).to_csv(main/name,index=False)
    v.to_csv(main/'vol_matched_comparison.csv',index=False)
    prior=pd.read_csv(main/'reconciliation_checks.csv');daily=pd.read_csv(risk/'reconciliation_checks.csv');books=pd.read_csv(risk/'long_book_reconciliation.csv');daily['check_type']='daily_pnl_reconciliation';books['check_type']='long_book_reconciliation'
    pd.concat([prior[prior.policy!='vol'],daily[daily.policy=='vol'],books[books.policy=='vol']],ignore_index=True).to_csv(main/'reconciliation_checks.csv',index=False)
    path=main/'run_summary.json';stats=json.loads(path.read_text());stats['volatility_target_rerun']=json.loads((risk/'run_summary.json').read_text());stats['volatility_target_output']=str(risk.resolve());stats['volatility_policy']='common 15% ex-ante target, uncapped scaling; financing costs unknown';path.write_text(json.dumps(stats,indent=2,default=str))

if __name__=='__main__':main(sys.argv[1],sys.argv[2])
