import unittest
import numpy as np
import pandas as pd
from method.news_directional import source_score,signed_standardize,directional_weights
from data.news.history import direction_rule

class DirectionalNewsTests(unittest.TestCase):
    def test_score_excludes_current_window(self):
        idx=pd.bdate_range('2008-01-01',periods=300)
        t=pd.DataFrame(1.,index=idx,columns=[1]);p=t.copy();n=t*0;c=t.astype(bool)
        score,base,_=source_score(p,n,t,c)
        self.assertAlmostEqual(score.iloc[-1,0],21/22)
        t.iloc[-21:]=100
        _,new,_=source_score(p,n,t,c)
        self.assertEqual(new.iloc[-1,0],base.iloc[-1,0])
    def test_unknown_is_not_zero(self):
        x=pd.DataFrame(1.,index=range(300),columns=[1]);c=x.astype(bool);c.iloc[-40]=False
        score,_,_=source_score(x,x*0,x,c)
        self.assertTrue(pd.isna(score.iloc[-1,0]))
    def test_future_perturbation(self):
        x=pd.DataFrame(1.,index=range(400),columns=[1]);c=x.astype(bool)
        a=source_score(x,x*0,x,c)[0];y=x.copy();y.iloc[350:]=500
        b=source_score(y,y*0,y,c)[0]
        pd.testing.assert_frame_equal(a.iloc[:350],b.iloc[:350])
    def test_sign_preserved(self):
        x=pd.DataFrame([[1,2,100],[-1,-2,-100]])
        self.assertTrue((signed_standardize(x).iloc[0]>0).all())
        self.assertTrue((signed_standardize(x).iloc[1]<0).all())
    def test_partial_book_cash(self):
        s=pd.Series({1:2.,2:0.,3:-1.})
        w,_=directional_weights(s,set(s.index),book='long_only');self.assertEqual(w.to_dict(),{1:.1})
        w,_=directional_weights(s,set(s.index),book='short_only');self.assertEqual(w.to_dict(),{3:-.1})
        w,_=directional_weights(s,set(s.index));self.assertEqual(w.to_dict(),{1:.05,3:-.05})
    def test_no_count_direction_and_sale_not_bearish(self):
        self.assertEqual(direction_rule('sec_insiders',sales=4)[0],0)
        self.assertEqual(direction_rule('ibes',score=3)[0],0)
        self.assertEqual(direction_rule('ravenpack',score=-.4,version='A')[0],0)
        self.assertEqual(direction_rule('ravenpack',score=-.4,version='B')[0],-1)
    def test_purchase_candidate_and_scale(self):
        self.assertEqual(direction_rule('sec_insiders',purchases=2)[0],0)
        self.assertEqual(direction_rule('sec_insiders',purchases=2,version='B')[0],1)
        self.assertEqual(direction_rule('sec_insiders',purchases=2,public_market_verified=True)[0],1)
        with self.assertRaises(ValueError):direction_rule('ravenpack',score=60,version='B')

if __name__=='__main__':unittest.main()

class ExtractionSafetyTests(unittest.TestCase):
    def test_native_interval_mapping_rejects_ambiguity(self):
        from data.news.mapping import map_aggregate_intervals
        g=pd.DataFrame({'rp_entity_id':['x','y','z'],'identity_date':pd.to_datetime(['2023-01-03']*3)})
        links=pd.DataFrame({'source':['ravenpack']*3,'source_entity_id':['x','y','y'],'permno':[1,2,3],
           'valid_from':pd.to_datetime(['2020-01-01']*3),'valid_to':pd.to_datetime(['2025-12-31']*3)})
        x=map_aggregate_intervals(g,links,'ravenpack')
        self.assertEqual(x.mapping_classification.tolist(),['successful_unique_mapping','ambiguous_mapping','mapping_unresolved'])
        self.assertEqual(x.permno.iloc[0],1)
    def test_uncapped_fetch_has_no_limit_and_exhausts_chunks(self):
        from data.news.adapters import WRDSAdapter,SourceSpec
        class DB:
            def raw_sql(self,sql,**kwargs):
                assert 'limit' not in sql.lower();assert kwargs['return_iter']
                yield pd.DataFrame({'id':[1,2]});yield pd.DataFrame({'id':[3]})
        class Access:
            db=DB();query_stats=[]
        a=WRDSAdapter(Access(),SourceSpec('x','schema','table','date','id'))
        a.columns=pd.DataFrame({'column_name':['id','date']})
        self.assertEqual(sum(len(x) for x in a.fetch_history('2023-01-01','2023-02-01',columns=['id','date'],chunksize=2)),3)

class NewsAccountingTests(unittest.TestCase):
    def simulate(self,book):
        from method.engine import run
        from method.news_only_evaluation import NewsAuditHandler
        dates=pd.bdate_range('2023-01-02',periods=4)
        returns=pd.DataFrame({1:[0,0,.10,0]},index=dates);trad=returns.notna()
        members=pd.DataFrame({'permno':[1],'mbrstartdt':[dates[0]],'mbrenddt':[dates[-1]]})
        sign=1 if book=='long_only' else -1
        score=pd.DataFrame(float(sign),index=dates,columns=[1])
        result,_=run(returns,trad,members,{'news':score},dates,pd.Series(pd.to_datetime(dates,utc=True),index=dates),str(dates[0].date()),str(dates[-1].date()),kind='news',formation_schedule=[dates[0]],price_returns=returns,crsp_flags={},missing_handler=NewsAuditHandler(),weight_selector=lambda s,e,n:directional_weights(s,e,n,book),borrow=0,post_fee_targets=True)
        return result
    def test_next_close_and_natural_drift(self):
        r=self.simulate('long_only')
        self.assertEqual(r.iloc[0].gross_exposure,0)
        self.assertAlmostEqual(r.iloc[1].gross_exposure,.1)
        self.assertAlmostEqual(r.iloc[2]['long'],.01)
        self.assertGreater(r.iloc[2].gross_exposure,.1)
        self.assertEqual(r.iloc[2].turnover,0)
        self.assertAlmostEqual(r.trade_cost.sum(),r.turnover.sum()*.001)
    def test_short_total_return_sign(self):
        r=self.simulate('short_only')
        self.assertAlmostEqual(r.iloc[2]['short'],-.01)
        self.assertEqual(r.borrow_cost.sum(),0)

class NewsScheduleTests(unittest.TestCase):
    def test_quarter_and_january_phase(self):
        from method.news_directional import news_formation_dates
        from data.news.timestamps import MarketClock
        d=MarketClock('2009-01-01','2011-01-10').sessions
        annual=news_formation_dates(d,'annual')
        self.assertIn(pd.Timestamp('2009-12-31'),annual)
        self.assertIn(pd.Timestamp('2010-12-31'),annual)
        quarterly=news_formation_dates(d,'quarterly')
        self.assertIn(pd.Timestamp('2010-06-30'),quarterly)
        self.assertIn(pd.Timestamp('2010-09-30'),quarterly)
        self.assertNotIn(pd.Timestamp('2010-02-26'),quarterly)

class CompositeCoverageTests(unittest.TestCase):
    def test_unknown_source_cannot_be_zero_contribution(self):
        from method.news_directional import build_scores
        cal=pd.bdate_range('2021-01-01',periods=300)
        d=pd.DataFrame([{'source':s,'version':'B','date':day,'permno':1,'positive':1,'negative':0,'total':1,'novel_net':1} for day in cal for s in ('ravenpack','sec_insiders')])
        cov={s:pd.DataFrame(True,index=cal,columns=[1]) for s in ('ravenpack','sec_insiders')}
        score,_=build_scores(d,cov,cal,[1],'B');self.assertGreater(score.iloc[-1,0],0)
        cov['ravenpack'].iloc[-1]=False
        score,_=build_scores(d,cov,cal,[1],'B');self.assertTrue(pd.isna(score.iloc[-1,0]))
    def test_measured_neutral_never_becomes_negative(self):
        from method.news_directional import signed_standardize
        x=pd.DataFrame([[0.,0.],[1.,0.]])
        z=signed_standardize(x)
        self.assertTrue((z.iloc[0]==0).all());self.assertEqual(z.iloc[1,1],0)

class ResumeProtectionTests(unittest.TestCase):
    def test_finalized_run_cannot_be_overwritten(self):
        import tempfile,json
        from pathlib import Path
        from scripts.run_news_only_backtest import validate_resume
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)/'news_only';out=base/'run_test';out.mkdir(parents=True)
            cfg={'output':'result/news_only','count':10}
            (out/'config_snapshot.json').write_text(json.dumps(cfg))
            (out/'run_summary.json').write_text(json.dumps({'status':'finished'}))
            with self.assertRaisesRegex(ValueError,'Finalized'):validate_resume(out,base,cfg)
    def test_resume_requires_same_configuration_and_tree(self):
        import tempfile,json
        from pathlib import Path
        from scripts.run_news_only_backtest import validate_resume
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)/'news_only';out=base/'run_test';out.mkdir(parents=True)
            cfg={'count':10};(out/'config_snapshot.json').write_text(json.dumps(cfg))
            (out/'run_summary.json').write_text(json.dumps({'status':'failed'}))
            validate_resume(out,base,cfg)
            with self.assertRaisesRegex(ValueError,'configuration changed'):validate_resume(out,base,{'count':20})
            with self.assertRaisesRegex(ValueError,'result tree'):validate_resume(out,base/'different',cfg)

class TerminalTimingRegression(unittest.TestCase):
    def test_terminal_P2_does_not_backdate_later_known_value_or_use_haircut(self):
        from method.news_only_evaluation import NewsAuditHandler
        from method.missing_returns import UnresolvedReturn
        r=.334/3.51-1
        for scenario in (None,-.3,-.55,-1.):
            with self.subTest(scenario=scenario):
                h=NewsAuditHandler(scenario)
                with self.assertRaisesRegex(UnresolvedReturn,'Method A requires verified terminal period evidence'):
                    h.process(12448,pd.Timestamp('2023-05-01'),pd.Timestamp('2023-04-28'),r,r,'NA','P2',True,pd.Timestamp('2023-04-28'),r,pd.Timestamp('2023-05-03'))
                self.assertFalse(any(e.get('assumed') for e in h.events))
