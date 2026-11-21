"""Offline audit of archived/reconstructed news scores; no WRDS access."""
import sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pandas as pd,numpy as np
from data.news.timestamps import MarketClock
from method.news_directional import coverage_matrices,build_scores,news_formation_dates,directional_weights

def validate(original,out):
    p=Path(original);out=Path(out);saved=pd.read_parquet(p/'version_B_retrospective/scores.parquet').score.unstack('permno')
    links=pd.read_parquet(p/'metadata_mapping_validation/audit_identifier_links.parquet');permnos=sorted(set(saved.columns)|set(links.permno.dropna().astype(int)))
    cal=MarketClock('2008-07-01','2026-01-10').sessions;cal=cal[cal<='2025-12-31']
    cov=coverage_matrices(pd.read_csv(p/'effective_source_month_coverage.csv'),links,cal,permnos)
    actual,_=build_scores(pd.read_parquet(p/'directional_daily_features.parquet'),cov,cal,permnos,'B');actual=actual.reindex(index=saved.index,columns=saved.columns)
    difference=actual.rank(axis=1,method='first')-saved.rank(axis=1,method='first')
    changes=difference.where(difference.ne(0)).stack().rename('rank_difference').reset_index();changes.columns=['date','permno','rank_difference'];changes.to_csv(out/'score_roundoff_rank_changes.csv',index=False)
    result=dict(max_absolute_score_difference=float((actual-saved).abs().max().max()),all_history_rank_changes=len(changes),continuation_rank_changes=int(changes.date.ge('2023-04-28').sum()),changed_dates=sorted(changes.date.dt.strftime('%Y-%m-%d').unique().tolist()),values=int(saved.notna().sum().sum()),nan_patterns_equal=actual.isna().equals(saved.isna()))
    (out/'full_signal_rank_regression.json').write_text(json.dumps(result,indent=2));print(result)
if __name__=='__main__':validate('result/news_only/run_1794547316521639000','result/news_only/method_a_1794800827439189000')
