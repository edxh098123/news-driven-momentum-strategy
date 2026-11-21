import unittest
import numpy as np
import pandas as pd
from data.news.timestamps import MarketClock
from data.news.event_diagnostics import canonicalize,classify,CATEGORIES
from method.news_event_returns import align_events,EventReturnContext
from method.news_event_statistics import bh

class EventDiagnosticsTests(unittest.TestCase):
 def test_category_is_not_direction(self):
  x=classify(pd.Series(['earnings','debt-financing','merger','regulatory-investigation','unrecognized']))
  self.assertEqual(x.tolist(),[CATEGORIES[i] for i in [0,2,3,4,8]])
 def test_calendar_after_hours_weekend_and_early_close(self):
  c=MarketClock('2023-11-20','2023-12-05');t=pd.Series(pd.to_datetime(['2023-11-24 12:59-05:00','2023-11-24 13:00-05:00','2023-11-25 10:00-05:00',None],utc=True));a=align_events(t,c)
  self.assertEqual(str(a.first_reaction_trading_day.iloc[0].date()),'2023-11-24');self.assertEqual(str(a.first_reaction_trading_day.iloc[1].date()),'2023-11-27');self.assertEqual(str(a.first_eligible_execution_day.iloc[2].date()),'2023-11-28');self.assertEqual(a.reaction_index.iloc[3],-1)
 def test_missing_ess_not_neutral_or_negative(self):
  c=MarketClock('2023-01-01','2023-03-01');r=pd.DataFrame([dict(source_entity_id='A',native_id='N',native_index=1,first_seen_at='2023-01-03 12:00Z',last_seen_at='2023-01-04 12:00Z',archived_observations=3,subtype='earnings',raw_type='earnings',ess_min=np.nan,ess_max=np.nan,ess_present_observations=0,relevance_min=100,relevance_max=100,similarity_min=np.nan,similarity_max=np.nan,source_count_final=3,similarity_key='x')]);l=pd.DataFrame([dict(source='ravenpack',source_entity_id='A',permno=1,valid_from=pd.Timestamp('2020-01-01'),valid_to=pd.Timestamp('2025-12-31'))]);x,e=canonicalize(r,'ravenpack',l,c)
  self.assertEqual(x.direction_evidence.iloc[0],'Unknown');self.assertTrue(x.ess_missing.iloc[0]);self.assertEqual(x.source_count_asof.iloc[0],1);self.assertEqual(x.source_count_final.iloc[0],3);self.assertEqual(x.event_update_count_asof.iloc[0],0);self.assertEqual(x.pit_grade.iloc[0],'EXPLORATORY')
 def test_conflicting_ess_not_silently_selected(self):
  c=MarketClock('2023-01-01','2023-03-01');r=pd.DataFrame([dict(source_entity_id='A',native_id='N',native_index=1,first_seen_at='2023-01-03 12:00Z',last_seen_at='2023-01-03 12:01Z',archived_observations=2,subtype='earnings',raw_type='earnings',ess_min=-1,ess_max=1,ess_present_observations=2,relevance_min=100,relevance_max=100,similarity_min=2,similarity_max=2,source_count_final=2,similarity_key='x')]);l=pd.DataFrame([dict(source='ravenpack',source_entity_id='A',permno=1,valid_from=pd.Timestamp('2020-01-01'),valid_to=pd.Timestamp('2025-12-31'))]);x,_=canonicalize(r,'ravenpack',l,c);self.assertTrue(x.ess_conflict.iloc[0]);self.assertFalse(x.ess_missing.iloc[0]);self.assertEqual(x.direction_evidence.iloc[0],'Unknown')
 def test_fdr_and_unknown_pvalues(self):
  q=bh([.001,.04,.2,np.nan]);np.testing.assert_allclose(q[:3],[.003,.06,.2]);self.assertTrue(np.isnan(q[3]))
 def fixture(self,missing=False,future_shock=False):
  clock=MarketClock('2022-01-01','2023-05-01');cal=clock.sessions;rows=[]
  for p in range(1,8):
   for i,d in enumerate(cal):rows.append(dict(permno=p,permco=p,dlycaldt=d,dlyprc=100.,dlyret=.001,dlyretx=.001,dlydelflg='N',tradingstatusflg='A',dlyretmissflg='NA',dlyretdurflg='D1',dlyprevdt=cal[max(0,i-1)],dlyorddivamt=0.,dlynonorddivamt=0.,dlyfacprc=1.,dlydistretflg='NO',siccd=3500,dlycap=1000))
  prices=pd.DataFrame(rows)
  if missing:
   a=(prices.permno.eq(1)&prices.dlycaldt.eq(cal[100]));b=(prices.permno.eq(1)&prices.dlycaldt.eq(cal[101]));prices.loc[a,['dlyret','dlyretx','dlyprc']]=np.nan;prices.loc[a,'dlyretmissflg']='MP';prices.loc[b,['dlyret','dlyretx']]=.02;prices.loc[b,'dlyretdurflg']='P1';prices.loc[b,'dlyprevdt']=cal[99]
  if future_shock:prices.loc[prices.dlycaldt.ge(cal[200]),['dlyret','dlyretx']]=.25
  m=pd.DataFrame({'permno':range(1,8),'mbrstartdt':pd.Timestamp('2000-01-01'),'mbrenddt':pd.Timestamp('2030-01-01')});ctx=EventReturnContext(prices,pd.DataFrame(),m,cal,pd.Series(.0002,index=cal));return clock,ctx
 def events(self,clock,i):
  return pd.DataFrame([dict(event_id='x',permno=1,event_type=CATEGORIES[0],direction_evidence='Positive',first_source='ravenpack',ravenpack_ess=1.,ess_missing=False,relevance=100.,novelty=2.,pit_grade='EXPLORATORY',metadata_pit_grade='CONSERVATIVE',event_type_pit_grade='EXPLORATORY',first_available_at=clock.opens[i])])
 def test_window_compounding_car_and_execution_skip(self):
  c,x=self.fixture();e=self.events(c,100);y=x.windows(e,c).iloc[0]
  self.assertAlmostEqual(y.initial_market_car,2*(.001-.0002));self.assertAlmostEqual(y.initial_hpr,1.001**2-1);self.assertAlmostEqual(y.future5_hpr,1.001**5-1);self.assertAlmostEqual(y.initial_industry_car,0)
  self.assertEqual(y.first_eligible_execution_day,c.sessions[101])
 def test_complete_gap_hpr_but_daily_car_unresolved(self):
  c,x=self.fixture(True);e=self.events(c,100);y=x.windows(e,c).iloc[0]
  self.assertAlmostEqual(y.initial_hpr,.02);self.assertTrue(pd.isna(y.initial_market_car));self.assertEqual(y.initial_status,'economic_HPR_only_daily_CAR_unresolved')
  y=x.windows(self.events(c,101),c).iloc[0];self.assertTrue(pd.isna(y.initial_hpr))
 def test_future_perturbation_does_not_change_features(self):
  c,x=self.fixture();a=x.windows(self.events(c,100),c).iloc[0];c2,x2=self.fixture(future_shock=True);b=x2.windows(self.events(c2,100),c2).iloc[0];self.assertEqual(a.pre_event_volatility,b.pre_event_volatility);self.assertEqual(a.initial_market_car,b.initial_market_car);self.assertEqual(a.future63_hpr,b.future63_hpr)
 def test_right_censoring_no_fill(self):
  c,x=self.fixture();a=x.windows(self.events(c,len(c.sessions)-2),c).iloc[0];self.assertTrue(pd.isna(a.late_hpr));self.assertEqual(a.late_status,'boundary_censored')

class RegistryTests(unittest.TestCase):
 def test_native_id_restart_does_not_duplicate(self):
  import tempfile
  from pathlib import Path
  from data.news.event_diagnostics import NativeIdentityRegistry
  with tempfile.TemporaryDirectory() as t:
   p=Path(t)/'seen.sqlite';r=NativeIdentityRegistry(p);ids=['00'*16,'11'*16];self.assertEqual(r.fresh(ids),{0,1});r.publish(ids[:1]);self.assertEqual(r.fresh(ids),{1});r.close();r=NativeIdentityRegistry(p);self.assertEqual(r.count(),1);self.assertEqual(r.fresh(ids),{1});r.close()

class ProjectionAndMaturityTests(unittest.TestCase):
 def test_partitioned_cluster_statistics_equal_single_pass(self):
  import duckdb
  from method.news_event_statistics import grouped,_grouped_once
  rows=[]
  for version in ('A','B'):
   for split,start in [('2010_2021','2010-01-01'),('2022_2025_previously_observed','2022-01-01')]:
    for m,day in enumerate(pd.date_range(start,periods=24,freq='MS')):
     for p in range(1,13):rows.append(dict(version=version,split=split,event_type='Other',direction_evidence='Unknown',permno=p,first_reaction_trading_day=day,year=day.year,initial_end_date=day+pd.Timedelta(days=1),initial_market_car=.01*np.sin(p)+.001*m+(.002 if version=='B' else 0)))
  con=duckdb.connect();con.register('fixture',pd.DataFrame(rows));keys=['version','split','event_type','direction_evidence']
  a=grouped(con,'fixture','initial_market_car',keys).sort_values(keys).reset_index(drop=True);b=_grouped_once(con,'fixture','initial_market_car',keys).sort_values(keys).reset_index(drop=True)
  columns=['n','companies','date_blocks','mean','median','positive_fraction','mean_variance','standard_error','p_value']
  np.testing.assert_allclose(a[columns],b[columns],rtol=1e-10,atol=1e-12,equal_nan=True);con.close()

 def test_A_removes_exploratory_analytics(self):
  import duckdb
  from method.news_event_statistics import create_admitted_view
  x=pd.DataFrame([dict(event_type='Earnings / Guidance',event_type_pit_grade='EXPLORATORY',direction_evidence='Positive',ravenpack_ess=1.,ess_missing=False,relevance=100.,novelty=2.,metadata_pit_grade='CONSERVATIVE',pit_grade='EXPLORATORY')]);c=duckdb.connect();c.register('raw_panel',x);create_admitted_view(c);a=c.execute("select * from admitted where version='A'").df().iloc[0];b=c.execute("select * from admitted where version='B'").df().iloc[0];self.assertTrue(pd.isna(a.ravenpack_ess));self.assertTrue(pd.isna(a.novelty));self.assertEqual(a.event_type,'Other / Unclassified');self.assertEqual(a.direction_evidence,'Unknown');self.assertEqual(b.ravenpack_ess,1.);c.close()
 def test_training_labels_must_mature_before_2022(self):
  import duckdb
  from method.news_event_statistics import grouped
  x=pd.DataFrame([dict(version='B',split='2010_2021',event_type='Other',direction_evidence='Unknown',permno=1,first_reaction_trading_day=pd.Timestamp('2021-09-01'),year=2021,late_market_car=.1,late_end_date=pd.Timestamp('2021-12-01')),dict(version='B',split='2010_2021',event_type='Other',direction_evidence='Unknown',permno=2,first_reaction_trading_day=pd.Timestamp('2021-12-01'),year=2021,late_market_car=.9,late_end_date=pd.Timestamp('2022-03-01'))]);c=duckdb.connect();c.register('test',x);a=grouped(c,'test','late_market_car',['version','split','event_type','direction_evidence']);self.assertEqual(a.n.iloc[0],1);self.assertAlmostEqual(a['mean'].iloc[0],.1);c.close()

class DatePrecisionTests(unittest.TestCase):
 def test_ibes_DATE_is_not_previous_new_york_day(self):
  c=MarketClock('2023-01-01','2023-03-01');r=pd.DataFrame([dict(ticker='ABC',actdats=pd.Timestamp('2023-01-03'),acttims='08:00:00',anndats=pd.Timestamp('2023-01-03'),anntims='07:00:00',fpedats=pd.Timestamp('2023-12-31'),analys=1,estimator=2,fpi='1',measure='EPS',value=2.,curr='USD',pdf='P')]);l=pd.DataFrame([dict(source='ibes',source_entity_id='ABC',permno=1,valid_from=pd.Timestamp('2023-01-03'),valid_to=pd.Timestamp('2023-01-03'))]);x,e=canonicalize(r,'ibes',l,c);self.assertEqual(len(x),1);self.assertEqual(x.first_seen_date.iloc[0],pd.Timestamp('2023-01-03'));self.assertTrue(pd.isna(x.first_seen_at.iloc[0]));self.assertEqual(x.first_available_at.iloc[0],c.opens[c.sessions.get_loc('2023-01-04')]);self.assertEqual(x.event_type.iloc[0],'Other / Unclassified')
 def test_sec_acceptance_date_is_not_filing_DATE_midnight(self):
  c=MarketClock('2023-01-01','2023-03-01');r=pd.DataFrame([dict(accession='A',cik=123.,fdate=pd.Timestamp('2023-01-04'),form='8-K',secadate=pd.Timestamp('2023-01-03'),secatime='16:00:00',secpdate=pd.Timestamp('2023-01-03'))]);l=pd.DataFrame([dict(source='sec',source_entity_id='123',permno=1,valid_from=pd.Timestamp('2023-01-03'),valid_to=pd.Timestamp('2023-01-03'))]);x,e=canonicalize(r,'sec',l,c);self.assertEqual(len(x),1);self.assertEqual(x.first_seen_date.iloc[0],pd.Timestamp('2023-01-03'));self.assertEqual(x.first_seen_at.iloc[0],pd.Timestamp('2023-01-03 21:00Z'))

class DailyCurveTests(unittest.TestCase):
 def test_complete_daily_curve_uses_cached_returns_and_sparse_pairs(self):
  import tempfile,json
  from pathlib import Path
  from unittest.mock import patch
  import duckdb
  from method.news_event_curves import daily_curves
  c=MarketClock('2023-01-01','2023-07-01');cal=c.sessions
  raw=pd.DataFrame({'permno':1,'first_reaction_trading_day':cal[:-2],'future1_end_date':cal[2:],'future1_hpr':.001,'event_type':'Earnings / Guidance','direction_evidence':'Positive'})
  admitted=pd.concat([raw.assign(version='B'),raw.assign(version='A',event_type='Other / Unclassified',direction_evidence='Unknown')])
  class Fake:
   def __init__(self,*a):self.query_stats=[]
   def close(self):pass
   def query(self,sql,params):
    self.query_stats.append({'query':'synthetic sparse pairs'});p=json.loads(params['pairs']);return pd.DataFrame([dict(permno=v['p'],dlycaldt=pd.Timestamp(v['d']),dlyret=.001,dlyretmissflg='NA',dlyretdurflg='D1',dlydelflg='N') for v in p])
  with tempfile.TemporaryDirectory() as temp:
   out=Path(temp);original=out/'original';original.mkdir();pd.Series(0.,index=cal).to_csv(original/'sp500_total_return.csv')
   pd.DataFrame(columns=['permno','verified','source_storage_date','economic_recognition_date','delisting_return_period_start','economic_return']).to_csv(out/'delisting_economic_events.csv',index=False);pd.DataFrame(columns=['status','date','permno']).to_csv(out/'price_missing_events.csv',index=False)
   con=duckdb.connect();con.register('raw_panel',raw);con.register('admitted',admitted)
   with patch('method.news_event_curves.DataAccess',Fake):daily_curves(con,out,dict(price_warm_start='2023-01-01',start='2023-01-01',end='2023-06-30',original_run=str(original)))
   x=pd.read_csv(out/'event_time_car_daily_curves.csv');self.assertEqual(x.point.nunique(),69);np.testing.assert_allclose(x.loc[x.point.eq(63),'mean'],.069,atol=1e-12);self.assertTrue((out/'event_time_car_curve.png').exists())
   (out/'event_time_car_curve.png').write_bytes(b'endpoint placeholder')
   with patch('method.news_event_curves.DataAccess',side_effect=AssertionError('cache reuse must not query')):daily_curves(con,out,dict(price_warm_start='2023-01-01',start='2023-01-01',end='2023-06-30',original_run=str(original)))
   self.assertTrue((out/'event_time_car_curve.png').read_bytes().startswith(b'\x89PNG'));con.close()

class CacheEvidenceRepairTests(unittest.TestCase):
 def test_terminal_cash_is_labeled_as_assumption_without_changing_economic_loss(self):
  import tempfile
  from pathlib import Path
  from data.news.event_date_repair import annotate_terminal_cash_assumptions
  with tempfile.TemporaryDirectory() as t:
   out=Path(t);(out/'event_return_panel.parquet').mkdir();p=out/'event_return_panel.parquet/part.parquet'
   pd.DataFrame(dict(event_id=['a','b'],late_cash_days=[5,0],late_hpr=[-.8,.1],late_status=['complete_economic_window']*2)).to_parquet(p)
   annotate_terminal_cash_assumptions(out);a=pd.read_parquet(p)
   self.assertEqual(a.late_hpr.iloc[0],-.8);self.assertEqual(a.late_status.iloc[0],'ASSUMED_POST_TERMINAL_CASH_CONTINUATION');self.assertEqual(a.late_status.iloc[1],'complete_economic_window')

 def test_primary_cash_projection_preserves_loss_in_separate_sensitivity(self):
  import tempfile,duckdb
  from pathlib import Path
  from method.news_event_statistics import register_market_holding_periods
  with tempfile.TemporaryDirectory() as t:
   out=Path(t);original=out/'original';original.mkdir();c=MarketClock('2023-01-01','2024-01-09');pd.Series(0.,index=c.sessions).to_csv(original/'sp500_total_return.csv')
   data=pd.DataFrame(dict(event_id=['cash','observed'],first_source=['ravenpack']*2,first_reaction_trading_day=[pd.Timestamp('2023-02-01')]*2,late_hpr=[-.8,-.8],late_market_car=[-.8,-.8],late_cash_days=[5,0],future63_cash_days=[5,0]))
   for h in (1,5,21,63):data[f'future{h}_hpr']=-.8
   con=duckdb.connect();con.register('raw_cached_panel',data);register_market_holding_periods(con,out,dict(price_warm_start='2023-01-01',start='2023-01-01',end='2023-12-31',windows={'late':[22,63]},original_run=str(original)))
   a=con.execute('select * from raw_panel order by event_id').df();self.assertTrue(pd.isna(a.future63_hpr.iloc[0]));self.assertEqual(a.future63_hpr.iloc[1],-.8)
   sensitivity=pd.read_csv(out/'terminal_cash_continuation_sensitivity.csv');self.assertTrue((sensitivity.mean_modeled_hpr==-.8).all());self.assertEqual(con.execute("select future63_hpr from raw_cached_panel where event_id='cash'").fetchone()[0],-.8);con.close()

 def test_conflicting_ess_is_not_missing_in_either_paired_table(self):
  import tempfile,json
  from pathlib import Path
  from data.news.event_date_repair import normalize_timestamp_semantics
  with tempfile.TemporaryDirectory() as t:
   out=Path(t)
   for d in ('event_master.parquet','event_return_panel.parquet'):(out/d).mkdir()
   master=pd.DataFrame(dict(event_id=['abc'],announcement_timestamp=pd.to_datetime(['2015-01-02 12:00Z']),ess_missing=[True],ess_present_observations=[2]))
   labels=pd.DataFrame(dict(event_id=['abc'],ess_missing=[True],initial_market_car=[.012]))
   name='ravenpack_2015_0000.parquet';master.to_parquet(out/'event_master.parquet'/name);labels.to_parquet(out/'event_return_panel.parquet'/name)
   normalize_timestamp_semantics(out)
   a=pd.read_parquet(out/'event_master.parquet'/name);b=pd.read_parquet(out/'event_return_panel.parquet'/name)
   self.assertTrue(a.announcement_timestamp.isna().all());self.assertFalse(a.ess_missing.iloc[0]);self.assertFalse(b.ess_missing.iloc[0]);self.assertEqual(b.initial_market_car.iloc[0],.012)
   self.assertEqual(json.loads((out/'announcement_timestamp_semantics.json').read_text())['policy_version'],4)

class StatisticsCacheTests(unittest.TestCase):
 def test_changed_results_and_config_cannot_reuse_completed_cache(self):
  import tempfile,json,hashlib
  from pathlib import Path
  from method.news_event_statistics import load_completed_statistics,dataset_signature
  with tempfile.TemporaryDirectory() as t:
   out=Path(t);cfg={'start':'2010-01-01','end':'2025-12-31'}
   for d in ('event_master.parquet','event_return_panel.parquet'):
    (out/d).mkdir();pd.DataFrame({'event_id':['0'*32]}).to_parquet(out/d/'part.parquet')
   (out/'config_snapshot.json').write_text(json.dumps(cfg));pd.DataFrame({'status':['complete']}).to_csv(out/'source_coverage.csv',index=False)
   (out/'diagnostic_counts.json').write_text(json.dumps({'n':1,'master_rows':1}));pd.DataFrame({'test_family':['curve_points'],'p_value':[.2]}).to_csv(out/'statistical_tests.csv',index=False);pd.DataFrame({'point':[-5]}).to_csv(out/'event_time_curve_points.csv',index=False)
   marker=dict(complete=True,config=cfg,dataset_signature=dataset_signature(out),statistics_sha256=hashlib.sha256((out/'statistical_tests.csv').read_bytes()).hexdigest(),counts_sha256=hashlib.sha256((out/'diagnostic_counts.json').read_bytes()).hexdigest());(out/'statistics_checkpoint.json').write_text(json.dumps(marker))
   self.assertEqual(load_completed_statistics(out,cfg)[0]['n'],1)
   with self.assertRaises(ValueError):load_completed_statistics(out,{**cfg,'end':'2024-12-31'})
   pd.DataFrame({'test_family':['curve_points'],'p_value':[.001]}).to_csv(out/'statistical_tests.csv',index=False)
   with self.assertRaises(ValueError):load_completed_statistics(out,cfg)

class FailedSourceRecoveryTests(unittest.TestCase):
 def test_interrupted_trace_certifies_only_completed_quarters(self):
  import tempfile,json
  from pathlib import Path
  from data.news.event_source_repair import certify_interrupted_extraction
  with tempfile.TemporaryDirectory() as t:
   out=Path(t)
   for d in ('event_master.parquet','event_return_panel.parquet','blocks'):(out/d).mkdir()
   for k,day in enumerate(['2025-01-03 12:00Z','2025-04-02 12:00Z']):
    name=f'ravenpack_2025_0000_hash{k}.parquet';a=pd.DataFrame(dict(event_id=[f'{k+1:032x}'],first_seen_at=pd.to_datetime([day],utc=True)))
    a.to_parquet(out/'event_master.parquet'/name);a[['event_id']].to_parquet(out/'event_return_panel.parquet'/name)
   report=dict(source='ravenpack',month='2025-01-01',stop_exclusive='2026-01-01',period='annual',status='failed',new_native_events=0,raw_or_grouped_rows=0)
   p=out/'blocks/ravenpack_2025.json';p.write_text(json.dumps(report));log=out/'trace.log';log.write_text('EVENT ravenpack_2025 batch=0 candidates=1\nEVENT ravenpack_2025 batch=0 candidates=1\n')
   certify_interrupted_extraction(out,log);r=json.loads(p.read_text());self.assertEqual(r['certified_prefix_after_abort']['quarters'],1);self.assertIsNone(r['mapped_rows']);self.assertEqual(r['new_native_events'],2);self.assertEqual(len(pd.read_csv(out/'source_coverage.csv')),1)

 def test_ravenpack_recovers_only_missing_quarters_with_cached_returns(self):
  import tempfile,json
  from pathlib import Path
  from unittest.mock import patch
  from data.news.event_source_repair import repair_ravenpack_blocks
  from data.news.history import source_profile,selected_columns
  raw=pd.DataFrame([dict(source_entity_id='A',native_id='NEW',native_index=1.,first_seen_at=pd.Timestamp('2024-04-02 12:00Z'),last_seen_at=pd.Timestamp('2024-04-02 12:00Z'),archived_observations=1,subtype='earnings',raw_type='earnings',ess_min=1.,ess_max=1.,ess_present_observations=1,relevance_min=100.,relevance_max=100.,similarity_min=2.,similarity_max=2.,source_count_final=1,similarity_key='x')])
  reads=[]
  class Fake:
   def __init__(self,*a):self.db=self;self.query_stats=[]
   def close(self):pass
   def query(self,sql,params):
    if 'pg_attribute' in sql:return pd.DataFrame({'column_name':list(dict.fromkeys(selected_columns(source_profile('ravenpack',2024))+['sub_type','type']))})
    self.query_stats.append({'query':'bounded completed-prefix count'});return pd.DataFrame({'n':[1]})
   def raw_sql(self,sql,params,**kw):
    reads.append(pd.Timestamp(params['start']).month);return iter([raw if reads[-1]==4 else raw.iloc[:0]])
  with tempfile.TemporaryDirectory() as t:
   out=Path(t);original=out/'original';(original/'metadata_mapping_validation').mkdir(parents=True)
   pd.DataFrame([dict(source='ravenpack',source_entity_id='A',permno=1,valid_from=pd.Timestamp('2020-01-01'),valid_to=pd.Timestamp('2025-12-31'),mbrstartdt=pd.Timestamp('2020-01-01'),mbrenddt=pd.Timestamp('2025-12-31'))]).to_parquet(original/'metadata_mapping_validation/audit_identifier_links.parquet')
   for d in ('event_master.parquet','event_return_panel.parquet','blocks'):(out/d).mkdir()
   for name,identity,day in [('ravenpack_2024_0000.parquet','0'*31+'1','2024-01-03'),('ibes_2024_0000.parquet','0'*31+'2','2024-04-02')]:
    pd.DataFrame({'event_id':[identity]}).to_parquet(out/'event_master.parquet'/name)
    pd.DataFrame([dict(event_id=identity,permno=1,first_reaction_trading_day=pd.Timestamp(day),permco=2.,industry=35.,company_size=1000.,initial_hpr=.02,initial_market_car=.01)]).to_parquet(out/'event_return_panel.parquet'/name)
   report=dict(source='ravenpack',month='2024-01-01',stop_exclusive='2025-01-01',period='annual',status='failed',raw_or_grouped_rows=1,new_native_events=1,archived_observations=1,mapping_unresolved=0,ambiguous_mapping=0)
   (out/'blocks/ravenpack_2024.json').write_text(json.dumps(report))
   with patch('data.news.event_source_repair.DataAccess',Fake),patch('method.news_event_returns.focused_context',side_effect=AssertionError('saved labels must be reused')):
    repair_ravenpack_blocks(out,dict(original_run=str(original),price_warm_start='2009-01-01',end='2025-12-31',chunksize=100000),pd.DataFrame([report]))
   r=json.loads((out/'blocks/ravenpack_2024.json').read_text());self.assertEqual(reads,[4,7,10]);self.assertEqual(r['status'],'complete');self.assertEqual(r['recovery']['certified_complete_prefix_quarters'],1);self.assertEqual(r['recovery']['labels_reused'],1);self.assertEqual(r['new_native_events'],2)

 def test_metadata_retry_reuses_price_labels_and_does_not_invent_direction(self):
  import tempfile,json
  from pathlib import Path
  from unittest.mock import patch
  from data.news.event_source_repair import repair_failed_blocks
  from data.news.history import source_profile,selected_columns
  class Fake:
   def __init__(self,*a):self.query_stats=[]
   def close(self):pass
   def query(self,sql,params):
    self.query_stats.append({'query':'synthetic source repair'})
    if 'pg_attribute' in sql:return pd.DataFrame({'column_name':selected_columns(source_profile('ciq_keydev',2023))})
    return pd.DataFrame([dict(keydevid=101,companyid=10.,eventtype='Earnings Releases',entereddateutc=pd.Timestamp('2023-01-03 12:00Z'),announceddateutc=pd.Timestamp('2023-01-03 10:00Z'),lastmodifieddateutc=pd.Timestamp('2023-01-03 12:00Z'))])
  with tempfile.TemporaryDirectory() as t:
   out=Path(t);original=out/'original';(original/'metadata_mapping_validation').mkdir(parents=True)
   links=pd.DataFrame([dict(source='ciq_keydev',source_entity_id='10',permno=1,valid_from=pd.Timestamp('2020-01-01'),valid_to=pd.Timestamp('2025-12-31'),mbrstartdt=pd.Timestamp('2000-01-01'),mbrenddt=pd.Timestamp('2025-12-31'),gvkey='000001')]);links.to_parquet(original/'metadata_mapping_validation/audit_identifier_links.parquet')
   for d in ('event_master.parquet','event_return_panel.parquet','blocks'):(out/d).mkdir()
   pd.DataFrame([dict(source='ciq_keydev',month='2023-01-01',stop_exclusive='2024-01-01',period='annual',status='failed')]).to_csv(out/'source_coverage.csv',index=False)
   pd.DataFrame([dict(event_id='cached',permno=1,first_reaction_trading_day=pd.Timestamp('2023-01-04'),permco=2,company_size=1000.,industry=35.,initial_market_car=.1,initial_hpr=.11)]).to_parquet(out/'event_return_panel.parquet/ravenpack_2023_0000.parquet')
   with patch('data.news.event_source_repair.DataAccess',Fake):repair_failed_blocks(out,dict(original_run=str(original),price_warm_start='2009-01-01',end='2025-12-31'))
   report=json.load(open(out/'failed_source_repair.json'));self.assertEqual(report['repaired'][0]['labels_reused'],1);self.assertEqual(report['repaired'][0]['focused_price_rows'],0)
   f=list((out/'event_master.parquet').glob('*.parquet'))[0];e=pd.read_parquet(f);self.assertEqual(e.direction_evidence.iloc[0],'Unknown');self.assertEqual(pd.read_csv(out/'source_coverage.csv').status.iloc[0],'complete')
