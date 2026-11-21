import unittest
from dataclasses import replace
import numpy as np
import pandas as pd
from method.delisting_accounting import (DelistingEvent,DelistingAccountingPolicy,AcademicReturnLedger,AcademicMissingReturnHandler,DelistingUnresolved,compose_legacy,run_academic,_reserve_targets)
from method.engine import run,PathIncomplete
from method.missing_returns import MissingReturnHandler


def event(r=-.9):
    d=pd.Timestamp
    return DelistingEvent(1,d('2023-04-28'),10.,d('2023-04-28'),d('2023-04-28'),d('2023-05-03'),d('2023-05-03'),1.,d('2023-05-03'),pd.NaT,d('2023-05-01'),r,r,'verified_CIZ_terminal_return',True,'fixture with explicit interval')

class DelistingAccountingTests(unittest.TestCase):
    def test_long_cash_reconciles(self):
        l=AcademicReturnLedger(0,{1:100});x=l.settle(event(),'2023-05-03');self.assertAlmostEqual(x['economic_pnl'],-90);self.assertAlmostEqual(l.cash,10)
    def test_short_cash_reconciles(self):
        l=AcademicReturnLedger(200,{1:-100});x=l.settle(event(),'2023-05-03');self.assertAlmostEqual(x['economic_pnl'],90);self.assertAlmostEqual(l.cash,190)
    def test_long_short_joint_ledger(self):
        l=AcademicReturnLedger(100,{1:-50,2:50});l.settle(event(),'2023-05-03');self.assertAlmostEqual(l.cash+sum(l.positions.values()),145)
    def test_duplicate_rejected(self):
        l=AcademicReturnLedger(0,{1:100});l.settle(event(),'2023-05-03')
        with self.assertRaises(DelistingUnresolved):l.settle(event(),'2023-05-03')
    def test_total_loss_bounded(self):
        l=AcademicReturnLedger(0,{1:100});l.settle(event(-1),'2023-05-03');self.assertEqual(l.cash,0)
        with self.assertRaises(DelistingUnresolved):AcademicReturnLedger(0,{1:100}).settle(event(-1.1),'2023-05-03')
    def test_cash_merger(self):
        l=AcademicReturnLedger(0,{1:100});l.settle(replace(event(.2),valuation_method='verified_cash_terms'),'2023-05-03');self.assertEqual(l.cash,120)
    def test_stock_exchange_inventory(self):
        l=AcademicReturnLedger(0,{1:100});l.settle(replace(event(.2),stock_deliveries={2:1}),'2023-05-03',cash_value=20,stock_values={2:100});self.assertEqual(l.positions,{2:100});self.assertEqual(l.cash,20)
    def test_stock_exchange_no_fake_cash(self):
        with self.assertRaises(DelistingUnresolved):AcademicReturnLedger(0,{1:100}).settle(replace(event(),stock_deliveries={2:1}),'2023-05-03')
    def test_unknown_terminal_no_haircut(self):
        with self.assertRaises(DelistingUnresolved):AcademicReturnLedger(0,{1:100}).settle(replace(event(),verified=False),'2023-05-03')
    def test_legacy_contiguous(self):self.assertAlmostEqual(compose_legacy(.1,-.5,'2023-04-27','2023-04-28','2023-04-28','2023-05-03'),-.45)
    def test_legacy_overlap_or_double_count(self):
        for args,kw in [((.1,-.5,'2023-04-27','2023-05-01','2023-04-28','2023-05-03'),{}),((.1,-.5,'2023-04-27','2023-04-28','2023-04-28','2023-05-03'),{'regular_already_booked':True})]:
            with self.assertRaises(DelistingUnresolved):compose_legacy(*args,**kw)
    def test_future_price_not_earlier_return(self):
        h=AcademicMissingReturnHandler(policy=DelistingAccountingPolicy([event()]))
        o=h.process(1,'2023-05-01','2023-04-28',np.nan,np.nan,'NA','P2',True)
        self.assertEqual(o.kind,'stale_valuation');self.assertIsNone(h.events[-1]['confirmed_return']);self.assertTrue(pd.isna(h.events[-1]['source_record_available_at']))
        o=h.process(1,'2023-05-03','2023-05-02',-.9,-.9,'NA','P2',True);self.assertTrue(o.settlement);self.assertEqual(o.total,-.9)
        with self.assertRaises(DelistingUnresolved):h.process(1,'2023-05-04','2023-05-03',-.9,-.9,'NA','P2',True)
    def test_wrong_recognition_date(self):
        with self.assertRaises(DelistingUnresolved):AcademicReturnLedger(0,{1:100}).settle(event(),'2023-05-01')
    def test_reserve_does_not_lever_other_leg(self):
        p=pd.Series({1:-.1,2:.5});t=pd.Series({2:.5,3:-.5});can=pd.Series({1:False,2:True,3:True})
        a=_reserve_targets(t,p,1,can,.001,(.5,.5));self.assertLess(a[3],0);self.assertGreater(a[3],-.5);self.assertEqual(a[2],.5)
    def test_ordinary_p1_cases(self):
        for p,r in [(76744,.011605),(76841,-.281666)]:
            h=AcademicMissingReturnHandler();a=h.process(p,'2015-05-12','2015-05-11',np.nan,np.nan,'MP','MR',False)
            self.assertEqual(a.kind,'stale_valuation');b=h.process(p,'2015-05-13','2015-05-12',r,r,'NA','P1',False,pd.Timestamp('2015-05-11'));self.assertEqual(b.total,r);self.assertFalse(h.pending)
    def test_normal_engine_regression(self):
        cal=pd.bdate_range('2023-01-30',periods=8);ret=pd.DataFrame({1:[.01,-.02,.03,.001,.002,-.001,.004,.001],2:[-.01,.01,-.01,.002,-.003,.004,.002,.003]},index=cal)
        tr=ret.notna();m=pd.DataFrame({'permno':[1,2],'mbrstartdt':pd.Timestamp('2000-01-01'),'mbrenddt':pd.Timestamp('2030-01-01')});scores={'news':pd.DataFrame({1:1.,2:-1.},index=cal)}
        from method.news_directional import directional_weights
        kw=dict(kind='news',weight_selector=lambda s,e,n:directional_weights(s,e,1),formation_schedule=[cal[0],cal[4]],cost=.001,borrow=.01,price_returns=ret,crsp_flags={},post_fee_targets=True)
        old,_=run(ret,tr,m,scores,cal,None,str(cal[0].date()),str(cal[-1].date()),missing_handler=MissingReturnHandler(),**kw)
        new,_=run_academic(ret,tr,m,scores,cal,None,str(cal[0].date()),str(cal[-1].date()),missing_handler=AcademicMissingReturnHandler(),**kw)
        for c in old.select_dtypes('number'):np.testing.assert_allclose(old[c],new[c],rtol=0,atol=1e-13,err_msg=c)
    def test_short_insolvency_preserved(self):
        l=AcademicReturnLedger(200,{1:-100});l.settle(event(3),'2023-05-03');self.assertLess(l.cash,0)

class VerifiedCIZTests(unittest.TestCase):
    def fixture(self,missing=False):
        raw=pd.DataFrame([dict(permno=12448,dlycaldt='2023-05-01',dlyprevdt='2023-04-28',dlyret=np.nan if missing else -.904843,dlyretx=np.nan if missing else -.904843)])
        dl=pd.DataFrame([dict(permno=12448,deldlydt='2023-05-01',deldtprc=3.51,delnextprc=.334,delamtdt='2023-05-03',delnextdt='2023-05-03',delret=-.904843,delistingdt='2023-04-28',delretmisstype='NA',delpaymenttype='PRCF',deldivamt=0)])
        return raw,dl
    def test_frc_ciz_already_inclusive(self):
        p=DelistingAccountingPolicy.from_ciz(*self.fixture());e=p.events[12448]
        self.assertTrue(e.verified);self.assertTrue(e.ciz_already_inclusive);self.assertEqual(e.economic_return,-.904843);self.assertEqual(e.economic_recognition_date,pd.Timestamp('2023-05-03'));self.assertFalse(e.is_executable_price)
    def test_verified_delret_fallback(self):
        p=DelistingAccountingPolicy.from_ciz(*self.fixture(True));e=p.events[12448]
        self.assertTrue(e.verified);self.assertFalse(e.ciz_already_inclusive);self.assertEqual(e.valuation_method,'verified_CRSP_delret_fallback')
    def test_conflicting_value_remains_unresolved(self):
        a,b=self.fixture();b['delnextprc']=1
        self.assertFalse(DelistingAccountingPolicy.from_ciz(a,b).events[12448].verified)
    def test_panels_no_early_trade_or_double_return(self):
        p=DelistingAccountingPolicy.from_ciz(*self.fixture());cal=pd.bdate_range('2023-05-01','2023-05-04')
        r=pd.DataFrame({12448:[-.904843,np.nan,np.nan,np.nan]},index=cal);t=pd.DataFrame(True,index=cal,columns=[12448]);term=~t
        rr,rx,tt,dd,flags=p.prepare_panels(r,r,t,term,{},cal)
        self.assertTrue(rr.iloc[:2].isna().all().all());self.assertEqual(rr.iloc[2,0],-.904843);self.assertFalse(tt.any().any());self.assertEqual(dd.sum().sum(),1)

class AcademicEngineIntegration(unittest.TestCase):
    def sample(self,terminal_return=-.9):
        cal=pd.bdate_range('2023-05-01','2023-05-04');r=pd.DataFrame({1:[terminal_return,np.nan,np.nan,np.nan],2:0.},index=cal)
        t=pd.DataFrame(True,index=cal,columns=[1,2]);d=pd.DataFrame(False,index=cal,columns=[1,2]);d.iloc[0,0]=True
        policy=DelistingAccountingPolicy([event(terminal_return)]);r,rx,t,d,flags=policy.prepare_panels(r,r,t,d,{},cal)
        m=pd.DataFrame({'permno':[1,2],'mbrstartdt':pd.Timestamp('2000-01-01'),'mbrenddt':pd.Timestamp('2030-01-01')})
        cp=dict(date=cal[0],nav=1.,position=pd.Series({1:-.1}),pending=(pd.Series({2:-1.}),pd.Timestamp('2023-04-28')),prev_date=pd.Timestamp('2023-04-28'),rows=[],diagnostics=[],handler_pending={},handler_events=[])
        h=AcademicMissingReturnHandler(policy=policy);observations=[]
        frame,_=run_academic(r,t,m,{'news':r*0},cal,None,str(cal[0].date()),str(cal[-1].date()),kind='news',formation_schedule=[],checkpoint=cp,missing_handler=h,crsp_flags=flags,price_returns=rx,delisted=d,borrow=0,cost=.001,post_fee_targets=True,allow_partial_orders=True,academic_leg_limits=(0,1),observer=lambda date,prior,pos,pnl,nav,before:observations.append((date,pos,pnl,nav)))
        return frame,h,observations
    def test_terminal_pending_locked_and_once(self):
        frame,h,o=self.sample();self.assertAlmostEqual(o[0][1][1],-.1);self.assertEqual(o[0][2][1],0.)
        self.assertLessEqual(frame.gross_exposure.iloc[0],1+1e-12)
        self.assertNotIn(1,o[2][1]);self.assertAlmostEqual(o[2][2][1],.09)
        self.assertEqual(sum(e['kind']=='academic_terminal_recognition' for e in h.events),1)
        self.assertTrue(frame.terminal_pending_valuation.iloc[0]);self.assertFalse(frame.terminal_pending_valuation.iloc[2])
    def test_future_outcome_does_not_change_past_orders(self):
        a,_,oa=self.sample(-.9);b,_,ob=self.sample(-.5)
        pd.testing.assert_series_equal(oa[0][1],ob[0][1]);pd.testing.assert_frame_equal(a.iloc[:2],b.iloc[:2])
    def test_actual_engine_insolvency(self):
        cal=pd.bdate_range('2023-05-01',periods=2);r=pd.DataFrame({1:[3.,0.]},index=cal);t=r.notna();m=pd.DataFrame({'permno':[1],'mbrstartdt':pd.Timestamp('2000-01-01'),'mbrenddt':pd.Timestamp('2030-01-01')})
        cp=dict(date=cal[0],nav=1.,position=pd.Series({1:-1.}),pending=None,prev_date=pd.Timestamp('2023-04-28'),rows=[],diagnostics=[],handler_pending={},handler_events=[])
        with self.assertRaisesRegex(PathIncomplete,'equity exhausted'):run_academic(r,t,m,{'news':r},cal,None,'2023-05-01','2023-05-02',kind='news',checkpoint=cp,missing_handler=AcademicMissingReturnHandler(),crsp_flags={})
