import unittest
import numpy as np
import pandas as pd
from method.short_diagnostics import INDEX,estimate_betas,screened_signal,select_index,beta_policy,volatility_policy,block_bootstrap

class ShortDiagnosticsTests(unittest.TestCase):
    def test_screen_keeps_long_and_low_upside_beta(self):
        s=pd.Series(np.arange(100.),index=range(100));up=pd.Series(np.arange(100.),index=range(100));q=screened_signal(s,up)
        self.assertEqual(set(q.nsmallest(10).index),set(range(10)));self.assertEqual(set(q.nlargest(10).index),set(range(90,100)))
    def test_index_replaces_short_and_beta_control(self):
        s=pd.Series(np.arange(100.),index=range(100));w,n=select_index(s,set(range(100)),10);self.assertAlmostEqual(w[w>0].sum(),.5);self.assertAlmostEqual(w.loc[INDEX],-.5)
        d=pd.Timestamp('2020-12-31');b=pd.Series(1.2,index=range(100));x=beta_policy({d:b})(d,w,[]);self.assertAlmostEqual(x.loc[INDEX],-.6)
    def test_beta_and_vol_do_not_use_future(self):
        rng=np.random.default_rng(3);idx=pd.bdate_range('2019-01-01',periods=400);m=pd.Series(rng.normal(0,.01,400),index=idx);r=pd.DataFrame({1:m*1.2},index=idx);d=idx[300]
        a=estimate_betas(r,m,d);r2=r.copy();m2=m.copy();r2.loc[idx[301:]]=10;m2.loc[idx[301:]]=10;b=estimate_betas(r2,m2,d)
        pd.testing.assert_series_equal(a[0],b[0]);pd.testing.assert_series_equal(a[1],b[1]);self.assertAlmostEqual(a[0][1],1.2)
        w=pd.Series({1:.5});pd.testing.assert_series_equal(volatility_policy(r)(d,w,[]),volatility_policy(r2)(d,w,[]))
    def test_mixed_frequency_keeps_long_dollars_at_short_only_rebalance(self):
        from method.engine import run
        idx=pd.DatetimeIndex(['2020-12-30','2020-12-31','2021-01-04','2021-01-05','2021-01-06']);ret=pd.DataFrame(0.,index=idx,columns=[1,2,3]);ret.loc['2021-01-05',1]=.1;trad=pd.DataFrame(True,index=idx,columns=ret.columns)
        members=pd.DataFrame({'permno':[1,2,3],'mbrstartdt':pd.Timestamp('2020-01-01'),'mbrenddt':pd.Timestamp('2022-01-01')});panel={'x':pd.DataFrame(1.,index=idx,columns=ret.columns)};seen={}
        def selector(s,m,n):return pd.Series({1:.5,2:-.5}),3
        def transform(date,target,rows):return target if date.month==12 else pd.Series({1:.5,3:-.5})
        def observe(date,before,after,pnl,nav,prev):seen[date]=(before.copy(),after.copy())
        run(ret,trad,members,panel,idx,pd.Series(index=idx,dtype=float),'2020-12-31','2021-01-06',kind='x',count=1,cost=0,borrow=0,weight_selector=selector,formation_schedule=[idx[1],idx[2]],target_transform=transform,freeze_long_when=lambda d:d.month!=12,observer=observe)
        self.assertAlmostEqual(seen[idx[3]][0][1]*1.1,seen[idx[3]][1][1]);self.assertIn(3,seen[idx[3]][1]);self.assertNotIn(2,seen[idx[3]][1])

    def test_index_hedge_is_not_charged_stock_borrow(self):
        from method.engine import run
        dates=pd.bdate_range('2020-01-01',periods=5);r=pd.DataFrame(0.,index=dates,columns=[1,INDEX]);tr=pd.DataFrame(True,index=dates,columns=r.columns)
        members=pd.DataFrame({'permno':[1],'mbrstartdt':[pd.Timestamp('2019-01-01')],'mbrenddt':[pd.Timestamp('2021-01-01')]});panels={'x':pd.DataFrame({1:1.},index=dates)}
        out,_=run(r,tr,members,panels,dates,pd.Series(index=dates,dtype=float),str(dates[0].date()),str(dates[-1].date()),kind='x',count=1,cost=0,borrow=.05,weight_selector=lambda s,m,n:(pd.Series({1:.5,INDEX:-.5}),2),formation_schedule=[dates[0]],borrow_exempt=[INDEX])
        self.assertEqual(out.borrow_cost.sum(),0.);self.assertAlmostEqual((1+out.net).prod(),1.)

    def test_untradeable_controlled_basket_is_incomplete(self):
        from method.engine import run,PathIncomplete
        dates=pd.bdate_range('2020-01-01',periods=4);r=pd.DataFrame(0.,index=dates,columns=[1,2]);tr=pd.DataFrame(True,index=dates,columns=r.columns);tr.loc[dates[1],2]=False
        members=pd.DataFrame({'permno':[1,2],'mbrstartdt':pd.Timestamp('2019-01-01'),'mbrenddt':pd.Timestamp('2021-01-01')});panel={'x':pd.DataFrame(1.,index=dates,columns=[1,2])}
        with self.assertRaises(PathIncomplete):run(r,tr,members,panel,dates,pd.Series(index=dates,dtype=float),str(dates[0].date()),str(dates[-1].date()),kind='x',count=1,cost=0,borrow=0,weight_selector=lambda s,m,n:(pd.Series({1:.5,2:-.5}),2),formation_schedule=[dates[0]],require_complete_orders=True)

    def test_partial_unfilled_order_does_not_fake_fill_or_liquidate_other_leg(self):
        from method.engine import run
        dates=pd.bdate_range('2020-01-01',periods=4);r=pd.DataFrame(0.,index=dates,columns=[1,2]);tr=pd.DataFrame(True,index=dates,columns=r.columns);tr.loc[dates[1],2]=False
        members=pd.DataFrame({'permno':[1,2],'mbrstartdt':pd.Timestamp('2019-01-01'),'mbrenddt':pd.Timestamp('2021-01-01')});panel={'x':pd.DataFrame(1.,index=dates,columns=[1,2])};seen={}
        def observe(d,b,a,p,n,prev):seen[d]=a.copy()
        out,diag=run(r,tr,members,panel,dates,pd.Series(index=dates,dtype=float),str(dates[0].date()),str(dates[-1].date()),kind='x',count=1,cost=0,borrow=0,weight_selector=lambda s,m,n:(pd.Series({1:.5,2:-.5}),2),formation_schedule=[dates[0]],allow_partial_orders=True,observer=observe)
        self.assertEqual(set(seen[dates[1]].index),{1});self.assertAlmostEqual(seen[dates[1]][1],.5);self.assertAlmostEqual(out.loc[dates[1],'gross_exposure'],.5);self.assertTrue(diag.reason.fillna('').str.contains('unfilled orders').any())

    def test_equal_volatility_target_can_scale_above_one(self):
        idx=pd.bdate_range('2020-01-01',periods=100);r=pd.DataFrame({1:np.tile([-.002,.002],50)},index=idx);w=pd.Series({1:.5})
        actual=volatility_policy(r)(idx[-1],w,[]);self.assertGreater(actual.iloc[0],w.iloc[0]);self.assertAlmostEqual(r.iloc[-63:,0].std(ddof=1)*np.sqrt(252)*actual.iloc[0],.15)

    def test_bootstrap_reproducible(self):
        x=pd.Series(np.arange(100.)/10000);self.assertEqual(block_bootstrap(x),block_bootstrap(x))

if __name__=='__main__':unittest.main()
