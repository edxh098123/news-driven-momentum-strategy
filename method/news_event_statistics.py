"""Predeclared event-study statistics, exact quantiles and two-way cluster inference."""
from pathlib import Path
import json,math,logging,weakref,hashlib
import numpy as np
import pandas as pd
import duckdb
from scipy.stats import t as student_t,chi2
from data.news.event_diagnostics import CATEGORIES


def bh(pvalues):
    p=np.asarray(pvalues,float);q=np.full(len(p),np.nan);idx=np.flatnonzero(np.isfinite(p));order=idx[np.argsort(p[idx])]
    if len(order):q[order]=np.minimum.accumulate((p[order]*len(order)/np.arange(1,len(order)+1))[::-1])[::-1].clip(max=1)
    return q


def quoted_path(path):return "'"+str(path).replace("'","''")+"'"


_PARTITION_VALUES=weakref.WeakKeyDictionary()


def grouped(con,view,value,keys,date_block='month'):
    """Compute disjoint cells separately without changing any estimator."""
    columns=[c for c in ('version','split') if c in keys]
    if not columns:return _grouped_once(con,view,value,keys,date_block)
    cache=_PARTITION_VALUES.setdefault(con,{})
    name=(view,tuple(columns))
    if name not in cache:cache[name]=con.execute('select distinct '+','.join(columns)+' from '+view).fetchall()
    frames=[]
    for values in cache[name]:
        predicate=' and '.join(c+' is null' if v is None else c+'='+quoted_path(v) for c,v in zip(columns,values))
        frames.append(_grouped_once(con,view,value,keys,date_block,predicate))
    return pd.concat(frames,ignore_index=True) if frames else _grouped_once(con,view,value,keys,date_block,'false')


def _grouped_once(con,view,value,keys,date_block='month',predicate='true'):
    """Mean with company/month CRVE; exact median, no i.i.d. event assumption."""
    k=','.join(keys);join=' and '.join(f'b.{x}=g.{x}' for x in keys)
    maturity=''
    if value.endswith(('_market_car','_industry_car','_hpr_market_excess')) and 'split' in keys:
        end_column=value.replace('_market_car','').replace('_industry_car','').replace('_hpr_market_excess','')+'_end_date'
        columns=set(con.execute('describe '+view).df().column_name)
        maturity=(" and (split!='2010_2021' or "+end_column+"<=DATE '2021-12-31')") if end_column in columns else " and split!='2010_2021'"
    query=f'''with b as not materialized (select {k},permno,first_reaction_trading_day,
      date_trunc('{date_block}',first_reaction_trading_day) as month,year,{value} as y from {view} where isfinite({value}){maturity} and ({predicate})),
      g as (select {k},count(*) as n,count(distinct permno) as companies,count(distinct month) as date_blocks,
        avg(y) as mean,median(y) as median,avg((y>0)::integer) as positive_fraction,
        min(year) as first_year,max(year) as last_year,string_agg(distinct year::varchar,',' order by year::varchar) as years from b group by {k}),
      f as (select {k},permno,sum(y) as sy,count(*) as ni from b group by {k},permno),
      d as (select {k},month,sum(y) as sy,count(*) as ni from b group by {k},month),
      fd as (select {k},permno,month,sum(y) as sy,count(*) as ni from b group by {k},permno,month),
      fs as (select {k},sum((sy-ni*mean)*(sy-ni*mean))*count(*)/nullif(count(*)-1,0) as vf from f join g using({k}) group by {k}),
      ds as (select {k},sum((sy-ni*mean)*(sy-ni*mean))*count(*)/nullif(count(*)-1,0) as vd from d join g using({k}) group by {k}),
      fds as (select {k},sum((sy-ni*mean)*(sy-ni*mean))*count(*)/nullif(count(*)-1,0) as vfd from fd join g using({k}) group by {k})
      select g.*,(vf+vd-vfd)/(n*n) as mean_variance from g join fs using({k}) join ds using({k}) join fds using({k})'''
    x=con.execute(query).df()
    x['standard_error']=np.sqrt(x.mean_variance.where(x.mean_variance.ge(0)))
    dof=np.minimum(x.companies-1,x.date_blocks-1);crit=student_t.ppf(.975,dof)
    x['ci_low']=x['mean']-crit*x.standard_error;x['ci_high']=x['mean']+crit*x.standard_error
    x['p_value']=2*student_t.sf(np.abs(x['mean']/x.standard_error),dof)
    x['status']=np.where((x.n>=50)&(x.companies>=10)&(x.date_blocks>=12)&x.standard_error.notna(),'TESTED','INSUFFICIENT_SAMPLE')
    x.loc[(x.n>=50)&(x.companies>=10)&(x.date_blocks>=12)&x.mean_variance.lt(0),'status']='UNRESOLVED_CLUSTER_VARIANCE'
    x.loc[x.status.ne('TESTED'),'p_value']=np.nan
    x['inference']='company + calendar-month two-way clusters; overlapping-window dependence across month boundaries remains'
    return x


def regression(con,out):
    """Ex-post explanatory OLS, never used to label event direction or trade.

    Equal weight issuer/reaction-day/category/ESS cells; composite year/SIC2/lagged
    log-size FE. Standard errors cluster on issuer and reaction month.
    """
    results=[]
    for split in ('2010_2021','2022_2025_previously_observed'):
      for benchmark in ('market','industry'):
       for horizon in ('medium','late'):
        y=horizon+'_'+benchmark+'_car'
        available=set(con.execute('describe raw_panel').df().column_name)
        maturity=f"and (split!='2010_2021' or {horizon}_end_date<=DATE '2021-12-31')" if horizon+'_end_date' in available else "and split!='2010_2021'"
        sql=f'''select permno,first_reaction_trading_day,event_type,year,industry,
          floor(log10(company_size)) as size_bin,avg(ravenpack_ess) as ess,
          avg(initial_reaction_z) as initial_z,avg(novelty) as novelty,avg(relevance) as relevance,avg({y}) as y,count(*) as native_events
          from raw_panel where first_source='ravenpack' and split=? and isfinite(ravenpack_ess)
          and isfinite({y}) {maturity} and isfinite(initial_reaction_z) and company_size>0 and isfinite(industry) and isfinite(novelty) and novelty>=0 and isfinite(relevance)
          group by permno,first_reaction_trading_day,event_type,year,industry,size_bin'''
        a=con.execute(sql,[split]).df()
        if len(a)<100:
            results.append(dict(test_family='incremental_OLS',split=split,benchmark=benchmark,horizon=horizon,status='INSUFFICIENT_SAMPLE',n=len(a)));continue
        # Composite FE demeaning uses no outcomes to assign an event's original direction.
        names=['ESS','InitialReactionZ','ESS_x_InitialReactionZ','LogVendorSimilarityDays','RawRelevance']+CATEGORIES[:-1]
        X=np.column_stack([a.ess,a.initial_z,a.ess*a.initial_z,np.log1p(a.novelty),a.relevance]+[a.event_type.eq(c).astype(float) for c in CATEGORIES[:-1]]).astype(float)
        Y=a.y.to_numpy(float);fe=pd.factorize(a[['year','industry','size_bin']].astype(str).agg('|'.join,axis=1))[0];counts=np.bincount(fe)
        for j in range(X.shape[1]):X[:,j]-=(np.bincount(fe,weights=X[:,j])/counts)[fe]
        Y=Y-(np.bincount(fe,weights=Y)/counts)[fe]
        inv=np.linalg.pinv(X.T@X);beta=inv@(X.T@Y);residual=Y-X@beta
        firm=pd.factorize(a.permno)[0];month=pd.factorize(pd.to_datetime(a.first_reaction_trading_day).dt.to_period('M'))[0];joint=pd.factorize(pd.MultiIndex.from_arrays([firm,month]))[0]
        def meat(code):
            count=int(code.max()+1);s=np.column_stack([np.bincount(code,weights=X[:,j]*residual,minlength=count) for j in range(X.shape[1])]);return (s.T@s)*count/max(1,count-1)
        cov=inv@(meat(firm)+meat(month)-meat(joint))@inv;se=np.sqrt(np.where(np.diag(cov)>=0,np.diag(cov),np.nan));df=min(len(np.unique(firm)),len(np.unique(month)))-1
        for j,name in enumerate(names):
            identified=np.linalg.norm(X[:,j])>1e-10
            results.append(dict(test_family='incremental_OLS',split=split,benchmark=benchmark,horizon=horizon,term=name,estimate=beta[j] if identified else np.nan,standard_error=se[j] if identified else np.nan,p_value=2*student_t.sf(abs(beta[j]/se[j]),df) if identified and se[j]>0 else np.nan,n=len(a),native_events=int(a.native_events.sum()),companies=len(np.unique(firm)),date_blocks=len(np.unique(month)),status='EXPLORATORY_EX_POST_ASSOCIATION' if identified else 'UNIDENTIFIED',controls='composite year/SIC2/lagged-size FE; ESS; initial reaction; interaction; log vendor similarity days; raw relevance; native taxonomy; issuer-day-category equal weights'))
        ids=[j for j in range(5,len(names)) if np.linalg.norm(X[:,j])>1e-10]
        if ids:
            v=cov[np.ix_(ids,ids)];wald=float(beta[ids]@np.linalg.pinv(v)@beta[ids]);rank=np.linalg.matrix_rank(v)
            results.append(dict(test_family='incremental_OLS',split=split,benchmark=benchmark,horizon=horizon,term='Event_Type_Joint',estimate=wald,p_value=chi2.sf(wald,rank) if wald>=0 and rank and np.linalg.eigvalsh(v).min()>-1e-12 else np.nan,n=len(a),companies=len(np.unique(firm)),date_blocks=len(np.unique(month)),status='EXPLORATORY_ASYMPTOTIC_WALD; few date blocks caution'))
    pd.DataFrame(results).to_csv(out/'incremental_explanatory_regressions.csv',index=False);return pd.DataFrame(results)



def create_admitted_view(con,cutoff='2025-12-31'):
    columns=set(con.execute('describe raw_panel').df().column_name)
    cutoff_rule=(" and first_reaction_trading_day<=DATE '"+str(pd.Timestamp(cutoff).date())+"'") if 'first_reaction_trading_day' in columns else ''
    con.execute(f"""create view admitted as select r.* exclude(event_type,direction_evidence,ravenpack_ess,ess_missing,relevance,novelty,pit_grade),v.version,
      case when v.version='A' then metadata_pit_grade else pit_grade end as pit_grade,
      case when v.version='A' then 'PIT_EXCLUDED' when ravenpack_ess is null and ess_missing then 'RAW_MISSING_OR_NO_FIELD_SEE_SOURCE' when ravenpack_ess is null then 'ARCHIVE_CONFLICT_UNRESOLVED' when ravenpack_ess=0 then 'RAW_NEUTRAL' else 'RAW_SIGN_PRESENT_RETROSPECTIVE' end as ess_evidence_state,
      case when v.version='A' then NULL::double else ravenpack_ess end as ravenpack_ess,
      case when v.version='A' then TRUE else ess_missing end as ess_missing,
      case when v.version='A' then NULL::double else relevance end as relevance,
      case when v.version='A' then NULL::double else novelty end as novelty,
      case when v.version='A' and event_type_pit_grade='EXPLORATORY' then 'Other / Unclassified' else event_type end as event_type,
      case when v.version='A' then 'Unknown' else direction_evidence end as direction_evidence
      from raw_panel r cross join (values ('A'),('B')) v(version)
      where v.version='B' or (metadata_pit_grade in ('STRICT','CONSERVATIVE'){cutoff_rule})""")


def analyze(out,cfg):
    import time
    analysis_started=time.monotonic()
    out=Path(out)
    snapshot=out/'config_snapshot.json'
    if snapshot.exists() and {k:v for k,v in json.loads(snapshot.read_text()).items() if k!='smoke'}!=cfg:
        raise ValueError('Analysis configuration differs from the preserved run; select a separate output directory')
    # Long-lived extraction processes can hold an older imported schema. Analysis
    # runs in a fresh interpreter rather than mixing old and validated modules.
    from data.news import event_diagnostics as native_schema
    if getattr(native_schema,'EVENT_SCHEMA_VERSION',0)<2:
        import subprocess,sys,time
        config_file=out/'validated_analysis_config.json';config_file.write_text(json.dumps(cfg,indent=2))
        started=time.monotonic()
        subprocess.run([sys.executable,str(Path(__file__).resolve().parents[1]/'experiments/run_news_event_diagnostics.py'),'--analysis-only','--config',str(config_file),'--output',str(out)],check=True)
        (out/'analysis_process.json').write_text(json.dumps(dict(fresh_validated_interpreter=True,seconds=time.monotonic()-started),indent=2));return
    from data.news.event_source_repair import repair_failed_blocks
    repair_failed_blocks(out,cfg)
    coverage=pd.read_csv(out/'source_coverage.csv')
    failed=coverage[coverage.status.ne('complete')]
    if len(failed):raise RuntimeError('Incomplete source blocks; resume extraction before full diagnostics: '+failed[['source','month','status']].to_json(orient='records'))
    from data.news.event_date_repair import repair_metadata_dates,validate_identifier_fields,normalize_timestamp_semantics,annotate_terminal_cash_assumptions
    repair_metadata_dates(out,cfg);normalize_timestamp_semantics(out);validate_identifier_fields(out,cfg);annotate_terminal_cash_assumptions(out)
    inventory=json.loads((out/'asset_inventory.json').read_text()) if (out/'asset_inventory.json').exists() else {}
    sample=Path('result/data_audit/news/field_pit_1794544687716277000/event_level_candidate_features.csv')
    if sample.exists():
        audit_sample=pd.read_csv(sample);inventory['bounded_native_event_sample']=dict(path=str(sample),rows=len(audit_sample),fields=audit_sample.columns.tolist(),scope='bounded 2023 PIT sample; not a full-history event cache')
    inventory['full_history_native_event_cache_before_task']=False
    (out/'asset_inventory.json').write_text(json.dumps(inventory,indent=2))
    (out/'original_signal_audit.json').write_text(json.dumps(dict(module='data/news/history.py::aggregate_ravenpack; method/news_directional.py::source_score',old_neutral_definition='NULL ESS or ESS = 0',missing_ess_role='no signed numerator; retained total activity and prior 252-session denominator',diagnostic_correction='missing, true neutral, conflicting and PIT-excluded states separate; original strategy untouched'),indent=2))
    con=duckdb.connect();con.execute("set memory_limit='2GB'");con.execute('set threads=2');con.execute('set preserve_insertion_order=false');con.execute("set temp_directory="+quoted_path(out/'duckdb_tmp'));con.execute("set max_temp_directory_size='10GiB'")
    if not list((out/'event_return_panel.parquet').glob('*.parquet')):raise RuntimeError('No actual event labels generated; see failed source blocks')
    panel=quoted_path(out/'event_return_panel.parquet/*.parquet');master=quoted_path(out/'event_master.parquet/*.parquet')
    con.execute(f'create view raw_cached_panel as select * from read_parquet({panel},union_by_name=true)')
    register_market_holding_periods(con,out,cfg)
    con.execute(f'create view master as select * from read_parquet({master},union_by_name=true)')
    # A projection suppresses unverified historical taxonomy/ESS, not the valid metadata event.
    create_admitted_view(con,cfg['end'])
    con.execute("copy (select version,first_source,pit_grade,ess_evidence_state,count(*) as admitted_native_candidates from admitted group by all) to ? (header,delimiter ',')",[str(out/'pit_admission_by_version.csv')])
    results=[]
    keys=['version','split','event_type','direction_evidence']
    for horizon in cfg['windows']:
      for benchmark in ('market','industry'):
        logging.info('Clustered event matrix %s %s',horizon,benchmark)
        x=grouped(con,'admitted',f'{horizon}_{benchmark}_car',keys);x['horizon']=horizon;x['benchmark']=benchmark;x['test_family']='event_type_direction_horizon';results.append(x)
    primary=pd.concat(results,ignore_index=True)
    grid=pd.MultiIndex.from_product([['A','B'],cfg['split'],CATEGORIES,['Positive','Negative','Neutral','Unknown'],list(cfg['windows']),['market','industry']],names=keys+['horizon','benchmark'])
    primary=primary.set_index(keys+['horizon','benchmark']).reindex(grid).reset_index()
    for count_column in ('n','companies','date_blocks'):primary[count_column]=primary[count_column].fillna(0).astype('int64')
    primary['test_family']='event_type_direction_horizon'
    primary['pit_policy']=primary.version.map({'A':'CONSERVATIVE projected metadata/form fields; no certified STRICT direction','B':'RETROSPECTIVE_EXPLORATORY annotations'})
    primary['news_coverage_status']='targeted archive native candidates; feed completeness UNKNOWN'
    totals=con.execute('select '+','.join(keys)+',count(*) as native_candidates_total,count(distinct permno) as companies_total from admitted group by '+','.join(keys)).df()
    primary=primary.merge(totals,on=keys,how='left');primary['native_candidates_total']=primary.native_candidates_total.fillna(0).astype('int64');primary['window_complete_fraction']=primary.n/primary.native_candidates_total.replace(0,np.nan)
    primary['status']=np.where((primary.n>=cfg['minimum_group_events'])&(primary.companies>=cfg['minimum_group_companies'])&(primary.date_blocks>=cfg['minimum_group_date_blocks'])&primary.standard_error.notna(),'TESTED','INSUFFICIENT_SAMPLE')
    primary.loc[primary.status.ne('TESTED'),'p_value']=np.nan;primary['independent_economic_event_count']=pd.NA;primary['unit']='distinct native event candidates; cross-source economic independence unverified'
    primary.to_csv(out/'event_type_direction_horizon.csv',index=False)
    # Counts distinguish absence of ESS, neutral values, conflicts and unknown feed coverage.
    con.execute("""copy (select extract(year from coalesce(first_seen_date,(first_seen_at at time zone 'America/New_York')::date)) as year,event_type,
      case when first_source!='ravenpack' then 'NOT_AN_ESS_SOURCE' when ess_conflict then 'CONFLICTING_ARCHIVED_VALUES' when ess_missing then 'MISSING' when ravenpack_ess=0 then 'NEUTRAL' when ravenpack_ess>0 then 'POSITIVE' else 'NEGATIVE' end as ess_availability,
      count(*) as native_candidates,sum(archived_observations) as archive_observations,sum(ess_present_observations) as archive_nonnull_ess,
      avg(relevance) as mean_relevance from master group by year,event_type,ess_availability) to ? (header,delimiter ',')""",[str(out/'ess_coverage.csv')])
    con.execute("copy (select first_source,event_subtype,event_type,ess_missing,count(*) as native_candidates from master group by all) to ? (header,delimiter ',')",[str(out/'event_taxonomy_audit.csv')])
    con.execute("copy (select first_source,metadata_pit_grade,event_type_pit_grade,pit_grade,count(*) as n from master group by all) to ? (header,delimiter ',')",[str(out/'pit_feature_audit.csv')])
    con.execute("copy (select first_source,year,count(*) as candidates,count(distinct permno) as companies,count(initial_market_car) as initial_valid,count(late_market_car) as late_valid from raw_panel group by all) to ? (header,delimiter ',')",[str(out/'effective_event_coverage.csv')])
    con.execute("copy (select first_source,event_type,ess_missing,case when relevance>=90 then 'RELEVANCE_GE_90' when relevance is null then 'UNKNOWN' else 'RELEVANCE_LT_90' end as relevance_band,case when company_size>0 then floor(log10(company_size))::varchar else 'UNKNOWN' end as lagged_size_band,count(*) as n from raw_panel group by all) to ? (header,delimiter ',')",[str(out/'ess_size_relevance_coverage.csv')])
    con.execute("copy (select first_source,propagation_state,material_update_state,cluster_uncertain,count(*) as n,avg(source_count_asof) as initial_source_count,avg(source_count_final) as retrospective_source_count from master group by all) to ? (header,delimiter ',')",[str(out/'novelty_diffusion_identifiability.csv')])
    con.execute("""create view reactions as select * from admitted where isfinite(initial_reaction_z)""")
    reaction=[]
    for h in ('early','medium','late'):
        x=grouped(con,'reactions',h+'_market_car',keys+['initial_reaction_group']);x['horizon']=h;x['benchmark']='market';x['test_family']='initial_reaction';reaction.append(x)
    reaction=pd.concat(reaction,ignore_index=True)
    grouped(con,'reactions','late_market_car',['version','direction_evidence','initial_reaction_group']).to_csv(out/'initial_reaction_pooled.csv',index=False)
    reaction.to_csv(out/'initial_reaction_matrix.csv',index=False)
    con.execute("create view novelty as select *,case when novelty is null or novelty<0 then 'UNIDENTIFIABLE' when novelty>=1 then 'VENDOR_SIMILARITY_GE_1_DAY' else 'VENDOR_SIMILARITY_LT_1_DAY' end as novelty_group from admitted")
    novel=[]
    for h in ('initial','medium','late'):
        x=grouped(con,'novelty',h+'_market_car',['version','split','event_type','direction_evidence','novelty_group']);x['horizon']=h;x['benchmark']='market';x['test_family']='vendor_novelty_proxy';novel.append(x)
    novel=pd.concat(novel,ignore_index=True)
    grouped(con,'novelty','late_market_car',['version','novelty_group']).to_csv(out/'novelty_pooled.csv',index=False)
    novel.to_csv(out/'novelty_diffusion_analysis.csv',index=False)
    source_tests=[]
    for horizon in ('initial','early','medium','late'):
      for benchmark in ('market','industry'):
        x=grouped(con,'admitted',f'{horizon}_{benchmark}_car',keys+['first_source']);x['horizon']=horizon;x['benchmark']=benchmark;x['test_family']='source_stratified_event_matrix';source_tests.append(x)
    source_tests=pd.concat(source_tests,ignore_index=True)
    holding=[]
    for horizon in (1,5,21,63):
        x=grouped(con,'admitted',f'future{horizon}_hpr_market_excess',keys);x['horizon']=f'future{horizon}';x['benchmark']='market_compounded_hpr_excess';x['test_family']='holding_period_sensitivity';holding.append(x)
    holding=pd.concat(holding,ignore_index=True)
    source_tests.to_csv(out/'source_event_type_direction_horizon.csv',index=False)
    reg=regression(con,out);reg['version']='B'
    sensitivity=[]
    for horizon in ('initial','early','medium','late'):
      for benchmark in ('market','industry'):
        x=grouped(con,'admitted',f'{horizon}_{benchmark}_car',keys,date_block='quarter');x['horizon']=horizon;x['benchmark']=benchmark;x['test_family']='quarter_cluster_sensitivity';x['inference']='company + calendar-quarter clusters; overlap sensitivity; few quarters caution';sensitivity.append(x)
    sensitivity=pd.concat(sensitivity,ignore_index=True);sensitivity.to_csv(out/'quarter_cluster_sensitivity.csv',index=False)
    tests=pd.concat([primary,reaction,novel,reg,sensitivity,source_tests,holding],ignore_index=True)
    insufficient=tests.n.fillna(0).lt(cfg['minimum_group_events'])|tests.companies.fillna(0).lt(cfg['minimum_group_companies'])|tests.date_blocks.fillna(0).lt(cfg['minimum_group_date_blocks'])
    # Joint tests carry no inferred sample/cluster metadata: avoid publishing fake significance.
    tests.loc[insufficient,'p_value']=np.nan;tests['q_value']=bh(tests.p_value);tested_count=int(tests.p_value.notna().sum());harmonic=sum(1/i for i in range(1,tested_count+1));tests['q_by']=(tests.q_value*harmonic).clip(upper=1);tests['fdr_by_significant']=tests.q_by.le(cfg['fdr']);tests['fdr_significant']=tests.q_value.le(cfg['fdr']);tests.to_csv(out/'statistical_tests.csv',index=False)
    tests[tests.test_family.eq('incremental_OLS')].to_csv(out/'incremental_explanatory_regressions.csv',index=False)
    curve=[]
    for k in (-5,-1,1,5,21,63):
        for group in ('event_type','direction_evidence'):
            x=grouped(con,'admitted','curve_'+str(k).replace('-','m'),['version',group]);x['point']=k;x['curve_group']=group;curve.append(x)
    curves=pd.concat(curve,ignore_index=True);curves.to_csv(out/'event_time_curve_points.csv',index=False)
    curve_tests=curves.copy();curve_tests['test_family']='curve_points';curve_tests['horizon']='curve_'+curve_tests.point.astype(str);curve_tests['benchmark']='market';curve_tests['split']='all_2010_2025'
    pooled_reaction=pd.read_csv(out/'initial_reaction_pooled.csv');pooled_reaction['test_family']='pooled_initial_reaction';pooled_reaction['horizon']='late';pooled_reaction['benchmark']='market';pooled_reaction['split']='all_2010_2025'
    pooled_novelty=pd.read_csv(out/'novelty_pooled.csv');pooled_novelty['test_family']='pooled_novelty';pooled_novelty['horizon']='late';pooled_novelty['benchmark']='market';pooled_novelty['split']='all_2010_2025'
    tests=pd.concat([tests,curve_tests,pooled_reaction,pooled_novelty],ignore_index=True)
    eligible=(tests.n.fillna(0)>=cfg['minimum_group_events'])&(tests.companies.fillna(0)>=cfg['minimum_group_companies'])&(tests.date_blocks.fillna(0)>=cfg['minimum_group_date_blocks'])
    tests.loc[~eligible,'p_value']=np.nan;tests['q_value']=bh(tests.p_value);m=int(tests.p_value.notna().sum());tests['q_by']=(tests.q_value*sum(1/i for i in range(1,m+1))).clip(upper=1);tests['fdr_significant']=tests.q_value.le(cfg['fdr']);tests['fdr_by_significant']=tests.q_by.le(cfg['fdr']);tests.to_csv(out/'statistical_tests.csv',index=False)
    for family,file in [('event_type_direction_horizon','event_type_direction_horizon.csv'),('initial_reaction','initial_reaction_matrix.csv'),('vendor_novelty_proxy','novelty_diffusion_analysis.csv'),('incremental_OLS','incremental_explanatory_regressions.csv'),('quarter_cluster_sensitivity','quarter_cluster_sensitivity.csv'),('source_stratified_event_matrix','source_event_type_direction_horizon.csv'),('holding_period_sensitivity','holding_period_return_sensitivity.csv')]:tests[tests.test_family.eq(family)].to_csv(out/file,index=False)
    primary=tests[tests.test_family.eq('event_type_direction_horizon')]

    counts=con.execute('select count(*) n,count(distinct permno) companies,count(initial_market_car) initial_complete,count(late_market_car) late_complete from raw_panel').df().iloc[0].to_dict()
    counts['master_rows']=int(con.execute('select count(*) from master').fetchone()[0])
    (out/'diagnostic_counts.json').write_text(json.dumps(counts,indent=2,default=lambda x:int(x)))
    if counts['initial_complete']==0 or counts['late_complete']==0:raise RuntimeError('No nonempty initial/late return labels; not a successful event study')
    save_statistics_checkpoint(out,cfg,counts,tests)
    return finish_artifacts(out,cfg,con,counts,tests,curves,analysis_started)


def dataset_signature(out):
    out=Path(out)
    parts=[(str(p.relative_to(out)),p.stat().st_size,p.stat().st_mtime_ns) for d in ('event_master.parquet','event_return_panel.parquet') for p in sorted((out/d).glob('*.parquet'))]
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def save_statistics_checkpoint(out,cfg,counts,tests):
    out=Path(out)
    required={'event_type_direction_horizon','source_stratified_event_matrix','initial_reaction','quarter_cluster_sensitivity','vendor_novelty_proxy','holding_period_sensitivity','incremental_OLS','curve_points','pooled_initial_reaction','pooled_novelty'}
    if not required.issubset(set(tests.test_family)):raise ValueError('Incomplete statistical test families')
    expected=2*len(cfg['split'])*len(CATEGORIES)*4*len(cfg['windows'])*2
    if int(tests.test_family.eq('event_type_direction_horizon').sum())!=expected:raise ValueError('Incomplete primary matrix')
    np.testing.assert_allclose(tests.q_value,bh(tests.p_value),rtol=1e-10,atol=1e-12,equal_nan=True)
    m=int(tests.p_value.notna().sum());np.testing.assert_allclose(tests.q_by,(tests.q_value*sum(1/i for i in range(1,m+1))).clip(upper=1),rtol=1e-10,atol=1e-12,equal_nan=True)
    stamp=(out/'statistical_tests.csv').stat().st_mtime_ns
    files=[p for d in ('event_master.parquet','event_return_panel.parquet') for p in (out/d).glob('*.parquet')]
    if any(p.stat().st_mtime_ns>stamp for p in files):raise ValueError('Input dataset changed after statistical calculations')
    import pyarrow.parquet as pq
    n=sum(pq.ParquetFile(p).metadata.num_rows for p in (out/'event_master.parquet').glob('*.parquet'))
    if n!=int(counts['n']) or n!=int(counts['master_rows']):raise ValueError('Cached statistics describe a different event population')
    checkpoint=dict(complete=True,dataset_signature=dataset_signature(out),native_rows=n,test_rows=len(tests),config=cfg,
        statistics_sha256=hashlib.sha256((out/'statistical_tests.csv').read_bytes()).hexdigest(),counts_sha256=hashlib.sha256((out/'diagnostic_counts.json').read_bytes()).hexdigest(),
        validation='All declared test families and primary cells present; global BH/BY recomputed; population and input modification times checked. Independent economic fact identity remains unverified.')
    (out/'statistics_checkpoint.json').write_text(json.dumps(checkpoint,indent=2))


def load_completed_statistics(out,cfg):
    out=Path(out);snapshot=json.loads((out/'config_snapshot.json').read_text())
    if {k:v for k,v in snapshot.items() if k!='smoke'}!=cfg:raise ValueError('Cached statistics configuration mismatch')
    coverage=pd.read_csv(out/'source_coverage.csv')
    if coverage.status.ne('complete').any():raise ValueError('Sources remain incomplete')
    tests=pd.read_csv(out/'statistical_tests.csv');counts=json.loads((out/'diagnostic_counts.json').read_text())
    marker=out/'statistics_checkpoint.json'
    if marker.exists():
        p=json.loads(marker.read_text())
        if not p.get('complete') or p['config']!=cfg or p['dataset_signature']!=dataset_signature(out) or p['statistics_sha256']!=hashlib.sha256((out/'statistical_tests.csv').read_bytes()).hexdigest() or p['counts_sha256']!=hashlib.sha256((out/'diagnostic_counts.json').read_bytes()).hexdigest():raise ValueError('Completed statistics cache changed')
    else:save_statistics_checkpoint(out,cfg,counts,tests)
    return counts,tests,pd.read_csv(out/'event_time_curve_points.csv')


def finalize_cached(out,cfg):
    """Finish figures/report after a curve connection failure; no repeated tests."""
    import time
    begun=time.monotonic();out=Path(out);counts,tests,curves=load_completed_statistics(out,cfg)
    con=duckdb.connect();con.execute("set memory_limit='2GB'");con.execute('set threads=2');con.execute('set preserve_insertion_order=false');con.execute('set temp_directory='+quoted_path(out/'duckdb_tmp'));con.execute("set max_temp_directory_size='10GiB'")
    con.execute('create view raw_cached_panel as select * from read_parquet('+quoted_path(out/'event_return_panel.parquet/*.parquet')+',union_by_name=true)')
    register_market_holding_periods(con,out,cfg)
    con.execute('create view master as select * from read_parquet('+quoted_path(out/'event_master.parquet/*.parquet')+',union_by_name=true)')
    create_admitted_view(con,cfg['end'])
    logging.info('Reusing completed %d-row statistical table; final artifacts only',len(tests))
    return finish_artifacts(out,cfg,con,counts,tests,curves,begun)


def finish_artifacts(out,cfg,con,counts,tests,curves,analysis_started):
    import time
    primary=tests[tests.test_family.eq('event_type_direction_horizon')]
    plots(out,primary,tests,curves)
    from method.news_event_curves import daily_curves
    daily_curves(con,out,cfg)
    con.close()
    write_report(out,cfg,counts,tests)
    from data.news.event_validation import validate_outputs
    validation=validate_outputs(out,cfg)
    coverage=pd.read_csv(out/'source_coverage.csv')
    summary_path=out/'run_summary.json'
    if summary_path.exists() and not (out/'previous_summary_before_finalize.json').exists():
        (out/'previous_summary_before_finalize.json').write_bytes(summary_path.read_bytes())
    summary=dict(status='DIAGNOSTICS_COMPLETE_WITH_LIMITATIONS',output=str(out),final_analysis_and_recovery_seconds=time.monotonic()-analysis_started,
        source_blocks=len(coverage),failed_blocks=coverage[coverage.status.ne('complete')].to_dict(orient='records'),validation=validation,
        raw_text_saved=False,portfolio_backtests=0,strict_pit_upgrades=0,independent_economic_events_verified=False,
        runtime_note='Final phase measured by monotonic clock. Earlier extraction was interrupted and wall-clock logs include long inactive intervals; no exact combined CPU/runtime total is claimed.',
        incomplete_evidence=['historical annotation vintages/known-at mappings','independent economic fact clusters/material updates/cross-source diffusion','unresolved individual price windows','post-terminal cash continuation is a separate assumption sensitivity'])
    summary_path.write_text(json.dumps(summary,indent=2))
    (out/'run_status.json').write_text(json.dumps(dict(status=summary['status'],validation_passed=True,report=str(out/'RESEARCH_REPORT.md'),limitations=summary['incomplete_evidence']),indent=2))


def plots(out,primary,tests,curves):
    import matplotlib;matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import matplotlib.ticker as mtick
    for group,name in [('event_type','event_type_car_curve.png'),('direction_evidence','direction_car_curve.png')]:
        fig,axes=plt.subplots(1,2,figsize=(15,6))
        for version,ax in zip(('A','B'),axes):
            z=curves[curves.version.eq(version)&curves.curve_group.eq(group)]
            for label,a in z.groupby(group):
                a=a.sort_values('point');ax.plot(a.point,a['mean']*100,marker='o',label=f'{label} (N={a.n.min():,}–{a.n.max():,})');ax.fill_between(a.point,a.ci_low*100,a.ci_high*100,alpha=.08)
            ax.axvline(0,color='gray',linestyle='--');ax.set_title(f'Version {version}: 2010–2025, market-adjusted\nNative candidates; 95% company/month cluster CI');ax.set_xlabel('Event day (measured fixed-window endpoints)');ax.set_ylabel('CAR from day −5 (%)');ax.legend(fontsize=6)
        fig.tight_layout();fig.savefig(out/name,dpi=130);plt.close(fig)
    import shutil
    shutil.copyfile(out/'direction_car_curve.png',out/'event_time_car_curve.png')
    ess=pd.read_csv(out/'ess_coverage.csv');z=ess[ess.ess_availability.ne('NOT_AN_ESS_SOURCE')].copy();z['nonnull']=z.ess_availability.isin(['POSITIVE','NEGATIVE','NEUTRAL'])*z.native_candidates
    a=z.groupby(['event_type','year'])[['nonnull','native_candidates']].sum();a['fraction']=a.nonnull/a.native_candidates
    heat=a.fraction.unstack('year');fig,ax=plt.subplots(figsize=(13,6));im=ax.imshow(heat.to_numpy(),aspect='auto',vmin=0,vmax=1);ax.set_yticks(range(len(heat)),heat.index,fontsize=8);ax.set_xticks(range(len(heat.columns)),heat.columns,rotation=45);fig.colorbar(im,ax=ax,label='Nonmissing, nonconflicting archived ESS fraction');ax.set_title(f'Version B retrospective ESS | native N={int(z.native_candidates.sum()):,}\n2010–2025; coverage descriptive, CI not applicable');fig.tight_layout();fig.savefig(out/'ess_coverage_heatmap.png',dpi=130);plt.close(fig)
    x=pd.read_csv(out/'initial_reaction_pooled.csv');x=x[x.version.eq('B')]
    a=x.pivot(index='direction_evidence',columns='initial_reaction_group',values='mean')
    fig,ax=plt.subplots(figsize=(11,6));im=ax.imshow(a*100,aspect='auto',cmap='RdBu');ax.set_yticks(range(len(a)),a.index);ax.set_xticks(range(len(a.columns)),a.columns);fig.colorbar(im,ax=ax,label='CAR[22,63] (%)')
    for row in x.itertuples():
        ax.text(a.columns.get_loc(row.initial_reaction_group),a.index.get_loc(row.direction_evidence),f'{row.mean:.2%}\n[{row.ci_low:.2%}, {row.ci_high:.2%}]\nN={row.n:,}',ha='center',va='center',fontsize=7)
    ax.set_title('B retrospective: Initial Reaction × Future Drift | 2010–2025\nMarket adjusted; 95% company/month cluster CI');fig.tight_layout();fig.savefig(out/'initial_reaction_future_drift.png',dpi=130);plt.close(fig)
    z=pd.read_csv(out/'novelty_pooled.csv');z=z[z.version.eq('B')]
    fig,ax=plt.subplots(figsize=(11,6));ax.bar(np.arange(len(z)),z['mean']*100);ax.errorbar(np.arange(len(z)),z['mean']*100,yerr=np.vstack([(z['mean']-z.ci_low).clip(lower=0),(z.ci_high-z['mean']).clip(lower=0)])*100,fmt='none',color='black');ax.set_xticks(np.arange(len(z)),[f'{r.novelty_group}\nN={r.n:,}' for r in z.itertuples()],fontsize=8);ax.set_ylabel('CAR[22,63] (%)');ax.set_title('B: vendor similarity proxy, NOT proven material updates\n2010–2025; market adjusted; company/month 95% CI');fig.tight_layout();fig.savefig(out/'novelty_diffusion.png',dpi=130);plt.close(fig)
    fig,ax=plt.subplots(figsize=(10,5));ax.bar([0],[int(z.n.sum())],color='gray');ax.bar([1,2],[0,0],hatch='//',fill=False);ax.set_xticks([0,1,2],['Native first observation candidates','Verified repeated economic fact','Verified material update']);ax.text(1,0,'UNIDENTIFIABLE',ha='center',va='bottom');ax.text(2,0,'UNIDENTIFIABLE',ha='center',va='bottom');ax.set_title(f'2010–2025 retrospective identifiability | labeled-window N={int(z.n.sum()):,}\nUnknown categories are not zero counts; descriptive, CI not applicable');fig.tight_layout();fig.savefig(out/'first_repeat_material_update.png',dpi=130);plt.close(fig)
    e=pd.read_csv(out/'effective_event_coverage.csv');fig,ax=plt.subplots(figsize=(12,5))
    for source,g in e.groupby('first_source'):ax.plot(g.year,g.candidates,marker='.',label=source)
    ax.set_yscale('log');ax.set_title(f'2010–2025 native event candidate counts by source | total N={int(e.candidates.sum()):,}\nDescriptive coverage; not independent shock counts; CI not applicable');ax.legend();fig.tight_layout();fig.savefig(out/'event_coverage_by_year.png',dpi=130);plt.close(fig)
    z=tests[(tests.test_family=='event_type_direction_horizon')&(tests.version=='B')&(tests.horizon=='late')&(tests.benchmark=='market')]
    fig,ax=plt.subplots(figsize=(14,6));labels=z.event_type.str.split(' / ').str[0]+' '+z.direction_evidence+' '+z.split.str[:4];ax.errorbar(np.arange(len(z)),z['mean']*100,yerr=np.vstack([(z['mean']-z.ci_low).clip(lower=0),(z.ci_high-z['mean']).clip(lower=0)])*100,fmt='.');ax.set_xticks(np.arange(len(z)),labels,rotation=90,fontsize=6);ax.axhline(0,color='black');ax.set_title(f'B CAR[22,63], market adjusted | company/month 95% CI\n2010–2021 vs already-observed 2022–2025; cell N={int(z.n.min()):,}–{int(z.n.max()):,}');fig.tight_layout();fig.savefig(out/'event_type_followup_car.png',dpi=130);plt.close(fig)


def write_report(out,cfg,counts,tests):
    census=pd.read_csv(out/'original_ess_census.csv');total=int(census.physical_rows.sum());missing=int(census.missing_event_sentiment_score.sum())
    significant=tests[tests.fdr_significant&tests.test_family.eq('event_type_direction_horizon')&tests.horizon.isin(['early','medium','late'])]
    lines=['# Event-Level News Diagnostics — actual run','',f'Native event candidates: {int(counts["n"]):,}; firms: {int(counts["companies"]):,}; valid initial market windows: {int(counts["initial_complete"]):,}; valid late windows: {int(counts["late_complete"]):,}.', '',f'Original census confirms {total:,} RavenPack physical observations, {missing:,} missing ESS ({missing/total:.2%}); nonmissing {(total-missing)/total:.2%}. This is not an independent economic-event count.','', '## Units, extraction and PIT','Existing caches preserve company-date counts, not event identities/taxonomy/precise timestamps. The new extraction targets six company sources and excludes macro tables and all raw text. Native story/entity/event-index, CIQ keydev, accession, transcript and analyst/period/activation identities are retained. Only identical native identities merge. Cross-source facts, material updates and conflicting narratives cannot be certified from these structured fields; cluster_uncertain remains true. N therefore counts native candidates; independent economic-event counts are unknown. No same-company/category proximity merge is performed.','', 'Version A projects only admitted conservative metadata/form classifications; unverified taxonomy/ESS do not enter A. No STRICT source mapping/annotation certification is invented. Version B uses archived annotations retrospectively. Initial source/story/update counts are 1/1/0; future total source counts are explicitly final-only. Source record availability is not inferred from CRSP settlement dates.','', '## Return alignment','Actual XNYS closes, DST and early closes determine first reaction and next-close eligibility. Intraday daily returns mix pre/post-release response. SEC uses the existing conservative dissemination-day bound, not a fabricated precise public release; CIQ entry and transcript header clocks are not asserted first-publication times. IBES activation date retains a date-only conservative bound. Forward returns start after the next eligible execution close (reaction day +2). Fixed event CAR is a sum of daily abnormal returns, not a tradable HPR. HPR compounds total returns separately. Industry adjustment uses lagged historical daily SIC2 and at least five other observed-return PIT S&P peers. This is an exploratory available-peer benchmark, not a certified complete tradable industry index; peer missingness can affect it. Market adjustment subtracts the index return and does not establish beta neutrality. Market benchmark is S&P 500 Total Return.','', 'Method A verified terminal outcomes are recognized once at their evidenced economic endpoint; subsequent hypothetical holding-period wealth is zero-interest cash, not forward-filled stock prices. Ordinary MP/P1 recovery supports economic HPR only for complete covered intervals; daily CAR remains missing when individual daily returns cannot be reconstructed; partial gaps, unknown actions and unverified terminal periods remain unresolved. Post-2025 windows are right censored.','', '## Inference and results','The matrix and all tests were fixed in prespecified_tests.json. Exact medians and company/month two-way clustered standard errors are reported; finite-cluster t confidence intervals and global Benjamini–Hochberg q-values and arbitrary-dependence Benjamini–Yekutieli sensitivity accompany all eligible tests. Overlap across month boundaries, few historical regimes and uncertain cross-source fact identity limit inference. Statistical association does not establish causal pricing or a tradable edge. Regression uses equal-weight issuer/day/category cells, observed ESS only, composite year/SIC2/lagged-size controls, initial-reaction interaction, and issuer/month clustered covariance. Missing ESS is never assigned sentiment zero.','',f'FDR-significant followup matrix cells: {len(significant)}. Complete details and every nonsignificant/insufficient cell are retained in statistical_tests.csv.']
    for r in significant.sort_values('q_value').head(20).itertuples():lines.append(f'- {r.version} {r.split}: {r.event_type}, {r.direction_evidence}, {r.horizon}/{r.benchmark}: mean {r.mean:.4%}, q={r.q_value:.4g}, candidate N={r.n:g}.')
    lines+=['','## Required conclusions and next step','Announcement, drift and reversal should be distinguished using the signed, FDR-adjusted window-specific results, not the sign of an uncorrected mean. An FDR-supported direction-consistent followup association is a candidate drift mechanism; a statistically supported opposite followup is a candidate reversal, not proof of mispricing. Initial reaction groups become known only after day +1 close and cannot be historical features before then.','ESS missingness is structurally nonrandom if year/category/relevance/lagged-size tables differ, but these coverage associations cannot alone establish the counterfactual first model bias or causality. Incremental ESS and taxonomy associations are in incremental_explanatory_regressions.csv; they are explanatory sample associations, not new trained trading models.','Novelty comparisons use the original vendor similarity-days proxy; source propagation, first true disclosure, material updates and conflicts remain unidentifiable. No additional explanatory value of those unavailable facts is claimed.','2022–2025 has already been inspected in previous backtests and is not a pristine holdout. Associations are reported separately in both periods; no future return changes an original event direction. No learned event-type mapping or new strategy is produced.','There is not yet sufficient evidence from this candidate-only, retrospective design to authorize a second trading strategy. Prioritize validating economic fact clusters, source-specific vintages and replicated category effects; do not pick a new category based on the largest mean/CAGR.','', '## Deliverables and limitations','event_master.parquet and event_return_panel.parquet are partitioned Parquet datasets, readable with Arrow/DuckDB. Per-source/period state supports restart; source_coverage.csv distinguishes failed, absent-linked and completed blocks. No raw news text or CRSP history is persisted. Endpoint statistics are retained separately. The final curves use all 69 observed trading days on a fixed full-window cohort, reuse cached one-session returns and query only missing stock/date pairs. Simultaneous conservative cluster bands and changing-cohort limitations are in daily_curve_audit.json. Economic HPR sensitivity retains verified outcomes where daily CAR cannot be observed. Missing material-update and cross-source diffusion identification are explicit unfinished items.']
    lines+=['','I/B/E/S detail records are forecast observations, not verified analyst revisions or earnings surprises. Without comparable prior forecasts and unit/currency/share-basis evidence, their category remains Other / Unclassified and direction Unknown. RavenPack vendor-tagged analyst revision candidates remain retrospective.']
    lines+=['','Terminal-value evidence is not proof of executable liquidation or cash receipt. Primary matrices and daily curves exclude windows requiring modeled post-terminal cash conversion. Original modeled wealth labels and known economic losses remain preserved, with *_cash_days and explicit assumption statuses; terminal_cash_continuation_sensitivity.csv reports zero-interest continuation separately. This exclusion can affect coverage and must not be interpreted as evidence that failed firms had no loss.']
    (out/'RESEARCH_REPORT.md').write_text('\n'.join(lines)+'\n')
    answer_questions(out,tests)


def answer_questions(out,tests):
    """Fixed interpretation rules; no return-based relabeling or strategy selection."""
    out=Path(out);b=tests[tests.version.eq('B')]
    primary=b[b.test_family.eq('event_type_direction_horizon')];sens=b[b.test_family.eq('quarter_cluster_sensitivity')]
    keys=['split','event_type','direction_evidence','horizon','benchmark']
    joined=primary.merge(sens[keys+['q_value','mean']],on=keys,suffixes=('','_quarter'),how='left')
    joined['both_cluster_significant']=joined.q_value.le(.05)&joined.q_value_quarter.le(.05)&(joined['mean']*joined.mean_quarter>0)
    follow=joined[joined.horizon.isin(['early','medium','late'])&joined.direction_evidence.isin(['Positive','Negative'])].copy()
    expected=follow.direction_evidence.map({'Positive':1,'Negative':-1});follow['direction_consistent_drift']=follow.both_cluster_significant&(follow['mean']*expected>0)
    follow.to_csv(out/'mechanism_classification.csv',index=False)
    stable=[]
    for key,g in follow.groupby(['event_type','direction_evidence','horizon','benchmark']):
        if g.split.nunique()==2 and g.direction_consistent_drift.all():stable.append(dict(zip(['event_type','direction','horizon','benchmark'],key)))
    reactions=b[b.test_family.eq('initial_reaction')&b.fdr_significant].copy()
    rev=((reactions.initial_reaction_group.eq('Strong Positive')&reactions['mean'].lt(0))|(reactions.initial_reaction_group.eq('Strong Negative')&reactions['mean'].gt(0)))
    reversal=reactions[rev]
    reversal.to_csv(out/'conditional_reversal_cells.csv',index=False)
    initial=joined[joined.horizon.eq('initial')&joined.both_cluster_significant]
    reg=b[b.test_family.eq('incremental_OLS')]
    terms={}
    for name in ['ESS','Event_Type_Joint','InitialReactionZ','ESS_x_InitialReactionZ','LogVendorSimilarityDays']:
        a=reg[reg.term.eq(name)]
        terms[name]=a.loc[a.q_value.le(.05),['split','horizon','benchmark','estimate','q_value']].replace({np.nan:None}).to_dict('records')
    ess=pd.read_csv(out/'ess_coverage.csv');rp=ess[ess.ess_availability.ne('NOT_AN_ESS_SOURCE')].copy();rp['present']=rp.native_candidates.where(rp.ess_availability.isin(['POSITIVE','NEGATIVE','NEUTRAL']),0)
    yearly=rp.groupby('year')[['present','native_candidates']].sum();rates=yearly.present/yearly.native_candidates
    result=dict(stable_direction_consistent_drift=stable,initial_reaction_association_types=sorted(initial.event_type.unique().tolist()),conditional_reversal_cells=len(reversal),incremental_significant_terms=terms,ess_native_availability_by_year=rates.to_dict(),independent_economic_events_verified=False,material_updates_identifiable=False,cross_source_fact_diffusion_identifiable=False,second_strategy_supported=False,reason='retrospective annotations, unknown fact clusters and non-pristine validation period; associations are not executable alpha')
    result['conditional_reversal_types']=sorted(reversal.event_type.dropna().unique().tolist())
    result['replicated_mechanism_research_candidates_supported']=bool(stable)
    result['second_strategy_scope']='No verified tradable strategy is established; replicated retrospective cells may support further evidence validation.'
    (out/'objective_conclusions.json').write_text(json.dumps(result,indent=2,default=str))
    with (out/'RESEARCH_REPORT.md').open('a') as f:
        f.write('\n## Direct answers to the ten research questions\n\n')
        f.write(f'1. Drift: {len(stable)} category/direction/horizon/benchmark combinations retain direction-consistent significance in both time splits and both month/quarter cluster specifications. Full list: objective_conclusions.json; all tested cells, not just successes, remain in CSV. This concerns native candidates, not proven independent economic shocks.\n\n')
        f.write('2. Initial adjustment: significant initial-reaction types are '+', '.join(result['initial_reaction_association_types'])+'. Failure to reject later effects is not proof that pricing is complete.\n\n')
        f.write(f'3. Reversal: {len(reversal)} FDR-significant initial-reaction-conditioned followup cells have the opposite sign from a strong initial reaction. Types: '+', '.join(result['conditional_reversal_types'])+'. Full cells: conditional_reversal_cells.csv. These are conditional descriptive associations and do not prove a tradable reversal.\n\n')
        f.write(f"4. ESS incremental association: {len(terms['ESS'])} model/period/window cells pass global FDR after the stated controls; estimates and directions are retained in objective_conclusions.json. This is not independent causal or out-of-sample predictive proof.\n\n")
        f.write(f'5. ESS coverage: native-candidate nonmissing fractions range from {rates.min():.2%} to {rates.max():.2%} across years. Original history.aggregate_ravenpack explicitly pooled NULL ESS and zero ESS into its neutral aggregate; missing items still contributed total news activity and the prior-252-session denominator, but not signed numerator. This is information loss/possible structural attenuation, not evidence that all missing-news rows were discarded or that they were bearish. Counterfactual performance bias is not identified.\n\n')
        f.write(f"6. Event type beyond sentiment: {len(terms['Event_Type_Joint'])} controlled joint tests pass global FDR. Statistical explanatory value alone does not establish superiority of an event-type trading signal.\n\n")
        f.write(f"7. Initial reaction: {len(terms['InitialReactionZ'])} main-effect and {len(terms['ESS_x_InitialReactionZ'])} ESS-interaction cells pass global FDR. These predictors are observed after the initial response window, not at first disclosure.\n\n")
        f.write(f"8. Novelty: {len(terms['LogVendorSimilarityDays'])} controlled proxy cells pass global FDR. True first disclosure, economic reprints, material updates and cross-source fact diffusion are not identifiable from these native metadata fields; no incremental effect is claimed for the unavailable variables.\n\n")
        f.write(f'9. Time stability: {len(stable)} drift combinations meet the fixed replication rule; 2022–2025 is previously observed, not a clean holdout. Training labels are required to mature before 2022.\n\n')
        f.write('10. Second News-Only model: not yet justified as a verified tradable strategy. Replicated cells are candidates for better fact/vintage validation, not a ranked parameter search. Do not optimize a portfolio from these exploratory means.\n')


def register_market_holding_periods(con,out,cfg):
    """Reuse the archived official market return series; no price re-download.

    This sensitivity retains verified economic HPR even when a missing daily path
    prevents exact daily CAR. No assumed delisting loss is inserted.
    """
    from data.news.timestamps import MarketClock
    cal=MarketClock(cfg['price_warm_start'],'2026-01-10').sessions
    market=pd.read_csv(Path(cfg['original_run'])/'sp500_total_return.csv',index_col=0,parse_dates=True).iloc[:,0].reindex(cal).to_numpy(float)
    bad=np.r_[0,np.cumsum(~np.isfinite(market))];log=np.r_[0,np.cumsum(np.log1p(np.where(np.isfinite(market),market,0.)))]
    dates=cal[(cal>=cfg['start'])&(cal<=pd.Timestamp('2026-01-09'))];idx=cal.get_indexer(dates);a=pd.DataFrame({'first_reaction_trading_day':dates})
    for h in (1,5,21,63):
        lo=idx+2;hi=idx+h+2;l=np.clip(lo,0,len(cal));r=np.clip(hi,0,len(cal));good=(hi<=len(cal))&(bad[r]-bad[l]==0)
        a[f'market_future{h}_hpr']=np.where(good,np.expm1(log[r]-log[l]),np.nan)
    a.to_csv(out/'market_holding_periods.csv',index=False);con.register('market_holding',a)
    columns=set(con.execute('describe raw_cached_panel').df().column_name);replaced={}
    windows=list(cfg['windows'])+[f'future{h}' for h in (1,5,21,63)]
    cash_fields=[w+'_cash_days' for w in windows if w+'_cash_days' in columns]
    for window in windows:
        if window+'_cash_days' not in columns:continue
        for suffix in ('hpr','market_car','industry_car','economic_ledger_market_car'):
            c=window+'_'+suffix
            if c in columns:replaced[c]=f'case when coalesce({window}_cash_days,0)>0 then NULL::double else "{c}" end as "{c}"'
    if cash_fields:
        cash_any=' or '.join(f'coalesce({c},0)>0' for c in cash_fields)
        for c in columns:
            if c.startswith('curve_'):replaced[c]=f'case when {cash_any} then NULL::double else "{c}" end as "{c}"'
    selection='*'
    if replaced:selection='* exclude('+','.join('"'+c+'"' for c in replaced)+'),'+','.join(replaced.values())
    con.execute('create view observed_economic_panel as select '+selection+' from raw_cached_panel')
    extra=','.join(f'r.future{h}_hpr-m.market_future{h}_hpr as future{h}_hpr_market_excess' for h in (1,5,21,63))
    con.execute('create view raw_panel as select r.*,'+extra+' from observed_economic_panel r left join market_holding m using(first_reaction_trading_day)')
    sensitivity=[]
    for w in windows:
        if w+'_cash_days' not in columns:continue
        z=con.execute(f'''select first_source,count(*) as native_candidates,count({w}_hpr) as modeled_hpr_available,
           avg({w}_hpr) as mean_modeled_hpr,avg({w}_cash_days) as mean_assumed_cash_sessions
           from raw_cached_panel where {w}_cash_days>0 group by first_source''').df()
        z['window']=w;z['status']='ASSUMED_CASH_CONTINUATION_NOT_VERIFIED_SETTLEMENT';sensitivity.append(z)
    pd.concat(sensitivity,ignore_index=True).to_csv(out/'terminal_cash_continuation_sensitivity.csv',index=False) if sensitivity else None
    (out/'terminal_cash_policy.json').write_text(json.dumps(dict(primary='Exclude windows requiring cash conversion after a verified economic terminal value without settlement evidence',secondary='Preserve modeled zero-interest terminal-value cash continuation separately; never claim actual settlement or executable exit',economic_terminal_losses='Retained to their verified economic endpoint; unresolved/assumed continuation remains visible',raw_panel_contract='Persisted *_hpr and *_car are derived economic labels; inspect *_cash_days and *_status. Primary statistics mask assumed continuation.'),indent=2))
