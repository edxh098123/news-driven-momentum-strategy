from pathlib import Path
import tempfile,pandas as pd,numpy as np,json
from data.news.timestamps import MarketClock
from method.news_only_evaluation import execute_research
clock=MarketClock('2021-01-01','2023-02-15');cal=clock.sessions[clock.sessions<='2023-01-31']
class Fake:
 def prices(self,*a,**k):
  rows=[]
  for p in (1,2):
   for i,d in enumerate(cal):
    if a and not pd.Timestamp(a[0])<=d<=pd.Timestamp(a[1]):continue
    rows.append(dict(permno=p,dlycaldt=d,dlyret=.001 if p==1 else -.0001,dlyretx=.001 if p==1 else -.0001,dlyprc=100.,dlydelflg='N',tradingstatusflg='A',dlyretmissflg='NA',dlyretdurflg='D1',dlyprevdt=cal[max(0,i-1)],dlyorddivamt=0.,dlynonorddivamt=0.,dlyfacprc=1.,dlydistretflg='NO'))
  return pd.DataFrame(rows)
 def delistings(self,*a):return pd.DataFrame()
 def benchmark(self,*a):return pd.DataFrame({'datadate':cal,'prccddiv':100*1.0002**np.arange(len(cal))})
 def riskfree(self,*a):return pd.DataFrame({'date':cal,'rf':0.})
members=pd.DataFrame({'permno':[1,2],'mbrstartdt':pd.Timestamp('2020-01-01'),'mbrenddt':pd.Timestamp('2025-12-31')})
links=pd.DataFrame([dict(source=s,source_entity_id=str(p),permno=p,valid_from=pd.Timestamp('2020-01-01'),valid_to=pd.Timestamp('2025-12-31')) for s in ('ravenpack','sec_insiders','ciq_keydev','ciq_transcripts','sec','ibes') for p in (1,2)])
reports=pd.DataFrame([dict(source=s,status='archive_query_complete',raw_rows=0,start='2021-01-01',stop='2023-02-01') for s in links.source.unique()])
daily=pd.DataFrame([dict(date=d,permno=p,source='sec_insiders',version='B',positive=1 if p==1 else 0,negative=0,neutral=1 if p==2 else 0,total=1,novel_net=0,purchase_count=1 if p==1 else 0,sale_count=0) for d in cal for p in (1,2)])
cfg=json.loads(Path('config/news_only_backtest.json').read_text());cfg.update(start='2023-01-01',end='2023-01-31',warm_start='2021-01-01',versions=['B'],ablations=['directional'],frequencies=['monthly'],borrow_rates=[.01])

import unittest
class NewsResearchIntegration(unittest.TestCase):
 def test_end_to_end_and_independent_ledger(self):
  with tempfile.TemporaryDirectory() as t:
   execute_research(Fake(),members,links,daily,reports,clock,cfg,Path(t))
   metrics=pd.read_csv(Path(t)/'portfolio_metrics.csv')
   self.assertEqual(len(metrics),6)
   self.assertTrue(metrics.status.eq('strict_complete').all())
   self.assertTrue(metrics.days.eq(20).all())
   self.assertTrue((Path(t)/'version_B_retrospective/nav.png').exists())
   for p in Path(t).glob('version_*/reconciliation_checks/*.parquet'):
    x=pd.read_parquet(p);self.assertLess(x.cash_identity_residual.abs().max(),1e-10)
   for p in Path(t).glob('version_*/trades/*.parquet'):
    x=pd.read_parquet(p)
    if len(x):
     self.assertTrue((pd.to_datetime(x.date)>pd.to_datetime(x.formation)).all())
     self.assertAlmostEqual(x.traded_weight.abs().sum()*.001,x.transaction_cost.sum())
   self.assertTrue((Path(t)/'research_report.md').exists())
