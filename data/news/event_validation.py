"""Offline checks for the event-study artifacts; no new source or portfolio reads."""
from pathlib import Path
import json,hashlib,sys,logging
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import duckdb


def validate_outputs(out,cfg):
    out=Path(out);master=out/'event_master.parquet';panel=out/'event_return_panel.parquet';files=sorted(master.glob('*.parquet'));paired=[]
    required=['RESEARCH_REPORT.md','event_time_car_daily_curves.csv','daily_curve_audit.json','event_type_direction_horizon.csv','ess_coverage.csv','source_coverage.csv','initial_reaction_matrix.csv','novelty_diffusion_analysis.csv','statistical_tests.csv','pit_feature_audit.csv']
    required+=['event_time_car_curve.png','event_type_car_curve.png','direction_car_curve.png','ess_coverage_heatmap.png','initial_reaction_future_drift.png','novelty_diffusion.png','first_repeat_material_update.png','event_coverage_by_year.png','event_type_followup_car.png']
    missing=[name for name in required if not (out/name).exists() or not (out/name).stat().st_size]
    if missing:raise ValueError('Final artifacts incomplete: '+str(missing))
    curves=pd.read_csv(out/'event_time_car_daily_curves.csv')
    if set(curves.point.unique())!=set(range(-5,64)):raise ValueError('The actual 69-day curve is incomplete')
    from PIL import Image
    for name in required:
        if name.endswith('.png'):
            with Image.open(out/name) as artifact:artifact.verify()
    for f in files:
        p=panel/f.name
        if not p.exists():raise ValueError('Missing paired return part: '+f.name)
        a=pq.read_table(f,columns=['event_id']).column(0).to_numpy();b=pq.read_table(p,columns=['event_id']).column(0).to_numpy()
        same=np.array_equal(a,b)
        paired.append(dict(part=f.name,master_rows=len(a),return_rows=len(b),identical_event_id_order=bool(same)))
        if not same:raise ValueError('Event/return keys disagree: '+f.name)
    orphan=sorted(set(p.name for p in panel.glob('*.parquet'))-set(f.name for f in files))
    if orphan:raise ValueError('Orphan active return parts: '+str(orphan))
    pd.DataFrame(paired).to_csv(out/'dataset_pair_validation.csv',index=False)
    con=duckdb.connect();con.execute("set memory_limit='2GB'");con.execute('set threads=2');con.execute("set temp_directory='"+str(out/'validation_tmp').replace("'","''")+"'");con.execute("set max_temp_directory_size='1GB'")
    path=str(master/'*.parquet').replace("'","''")
    # Exact, disjoint hash-prefix partitions keep uniqueness validation bounded
    # even when tens of millions of native IDs exceed the in-memory hash table.
    n=unique_ids=0
    for prefix in '0123456789abcdef':
        part=con.execute(f"select count(*) n,count(distinct unhex(event_id)) unique_ids from read_parquet('{path}',union_by_name=true) where starts_with(event_id,?)",[prefix]).fetchone()
        n+=part[0];unique_ids+=part[1]
        logging.info('Native identity validation prefix=%s rows=%d',prefix,part[0])
    row=pd.Series({'n':n,'unique_ids':unique_ids})
    con.close()
    if row.n!=sum(p['master_rows'] for p in paired):raise ValueError('Native identity partition coverage excludes malformed IDs')
    if row.n!=row.unique_ids:raise ValueError('Duplicate native event IDs after metadata repair')
    protected=json.loads((out/'protected_assets.json').read_text());changed=[p for p,h in protected.items() if not Path(p).exists() or hashlib.sha256(Path(p).read_bytes()).hexdigest()!=h]
    if changed:raise ValueError('Protected archive changed: '+str(changed))
    coverage=pd.read_csv(out/'source_coverage.csv')
    snapshot=json.loads((out/'config_snapshot.json').read_text()) if (out/'config_snapshot.json').exists() else cfg
    periods=['2023-01-01'] if snapshot.get('smoke') else [f'{year}-01-01' for year in range(pd.Timestamp(cfg['start']).year,pd.Timestamp(cfg['end']).year+1)]
    expected={(source,date) for source in cfg['sources'] for date in periods}
    observed=set(zip(coverage.source,coverage.month))
    if observed!=expected or len(coverage)!=len(expected):raise ValueError('Source coverage matrix is incomplete or duplicated: '+str(expected-observed))
    if coverage.status.ne('complete').any():raise ValueError('Incomplete source blocks')
    tests=pd.read_csv(out/'statistical_tests.csv');counts=json.loads((out/'diagnostic_counts.json').read_text())
    result=dict(passed=True,paired_parts=len(paired),event_rows=int(row.n),unique_native_event_ids=int(row.unique_ids),raw_native_candidates_not_proven_independent_economic_events=True,protected_files_checked=len(protected),protected_files_changed=[],source_blocks=len(coverage),failed_source_blocks=0,statistical_test_rows=len(tests),eligible_p_values=int(tests.p_value.notna().sum()),BH_significant=int(tests.fdr_significant.sum()),BY_significant=int(tests.fdr_by_significant.sum()),actual_initial_label_rows=counts['initial_complete'],actual_late_label_rows=counts['late_complete'],raw_text_persisted=False,historical_portfolio_backtests=0)
    (out/'validation_results.json').write_text(json.dumps(result,indent=2))
    import numpy,pandas,scipy,pyarrow
    modules=['data/news/event_diagnostics.py','data/news/event_date_repair.py','data/news/event_source_repair.py','data/news/event_validation.py','method/news_event_returns.py','method/news_event_study.py','method/news_event_statistics.py','method/news_event_curves.py','experiments/run_news_event_diagnostics.py','config/news_event_diagnostics.json']
    manifest={p:hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in modules}
    (out/'software_manifest.json').write_text(json.dumps(dict(python=sys.version,numpy=numpy.__version__,pandas=pandas.__version__,scipy=scipy.__version__,pyarrow=pyarrow.__version__,duckdb=duckdb.__version__,current_validated_code_sha256=manifest,provenance_note='Initial extraction encountered a connection failure and intermediate date precision corrections; attempt summaries and superseded parts retained. These hashes describe the validated implementation, not an immutable source commit for the first attempt.'),indent=2))
    return result
