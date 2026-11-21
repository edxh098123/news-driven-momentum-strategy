import unittest
import numpy as np
import pandas as pd
from method.beta_neutral import estimate_long_beta,hedge_target,hac_alpha
from method.engine import run
from method.short_diagnostics import INDEX

class BetaNeutralTests(unittest.TestCase):
    def test_beta_is_past_only_and_excess_returns(self):
        idx=pd.bdate_range('2019-01-01',periods=400);rng=np.random.default_rng(32);m=pd.Series(rng.normal(.0002,.01,len(idx)),index=idx);rf=pd.Series(.0001,index=idx);l=rf+1.3*(m-rf);date=idx[300]
        beta,n=estimate_long_beta(l,m,rf,date);self.assertAlmostEqual(beta,1.3);self.assertEqual(n,252)
        l2=l.copy();m2=m.copy();l2.loc[idx[301:]]=99;m2.loc[idx[301:]]=99
        self.assertEqual((beta,n),estimate_long_beta(l2,m2,rf,date))
        self.assertTrue(np.isnan(estimate_long_beta(l,m,rf,idx[20])[0]))
    def test_caps_negative_and_unknown(self):
        a=hedge_target(2.,1.,0.);self.assertEqual(a['executed'],1.5);self.assertAlmostEqual(a['unhedged_beta'],.5);self.assertTrue(a['capped'])
        g=hedge_target(2.,1.3,0.,planned_long_weight=1.3);self.assertAlmostEqual(g['executed'],1.2);self.assertAlmostEqual(g['unhedged_beta'],1.4)
        b=hedge_target(-.2,1.,.5);self.assertEqual(b['executed'],0.);self.assertEqual(b['reason'],'negative_beta_close')
        c=hedge_target(np.nan,1.,.3);self.assertTrue(c['freeze']);self.assertEqual(c['executed'],.3)
    def test_hac_alpha_matches_known_intercept(self):
        rng=np.random.default_rng(4);idx=pd.bdate_range('2020-01-01',periods=300);market=pd.Series(rng.normal(0,.01,len(idx)),index=idx);rf=pd.Series(0.,index=idx);frame=pd.DataFrame({'net':.0002+.7*market},index=idx)
        alpha,se,t=hac_alpha(frame,market,rf);self.assertAlmostEqual(alpha,.0002*252,places=10)
    def test_warmup_and_missing_beta_freezes_both_books(self):
        from experiments.intermediate_beta_neutral import HedgeLedger,AuditHandler
        idx=pd.to_datetime(['2009-06-30','2009-12-31']);m=pd.Series(0.,index=idx);rf=m.copy();rx=pd.DataFrame({1:0.,INDEX:0.},index=idx);de=pd.DataFrame(False,index=idx,columns=rx.columns)
        ledger=HedgeLedger(m,rf,rx,de,{},AuditHandler(),.01,True);target=pd.Series({1:1.})
        self.assertNotIn(INDEX,ledger.transform(idx[0],target,[]));self.assertFalse(ledger.freeze_long(idx[0],'monthly'))
        output=ledger.transform(idx[1],target,[]);self.assertEqual(output[INDEX],0.);self.assertTrue(ledger.freeze_long(idx[1],'monthly'));self.assertEqual(ledger.freeze(idx[1]),[INDEX])

    def test_cash_hedge_liability_and_cost_reconcile(self):
        from experiments.intermediate_beta_neutral import HedgeLedger,AuditHandler
        idx=pd.to_datetime(['2020-01-02','2020-01-03']);m=pd.Series([0.,.02],index=idx);rf=pd.Series(0.,index=idx);rx=pd.DataFrame({1:[0.,.10],INDEX:[0.,.02]},index=idx);de=pd.DataFrame(False,index=idx,columns=rx.columns)
        l=HedgeLedger(m,rf,rx,de,{},AuditHandler(),0.,True)
        before=pd.Series(dtype=float);after=pd.Series({1:1.,INDEX:-.5});nav=1.-.0015
        l.observe(idx[0],before,after,pd.Series(dtype=float),nav,1.)
        row=l.daily[-1];self.assertAlmostEqual(row['cash'],nav-after.sum());self.assertAlmostEqual(row['restricted_margin'],.05);self.assertAlmostEqual(row['long_trade_cost'],.001);self.assertAlmostEqual(row['hedge_trade_cost'],.0005);self.assertAlmostEqual(row['reconciliation_error'],0.)
        next_after=pd.Series({1:1.1,INDEX:-.51});next_nav=nav+.1-.01;l.observe(idx[1],after,next_after,pd.Series({1:.1,INDEX:-.01}),next_nav,nav)
        self.assertAlmostEqual(l.daily[-1]['reconciliation_error'],0.,places=12)

    def test_missing_beta_keeps_hedge_shares_without_rebalancing(self):
        idx=pd.bdate_range('2020-01-01',periods=5);r=pd.DataFrame({1:[0.]*5,INDEX:[0.,0.,.1,0.,0.]},index=idx);trad=pd.DataFrame(True,index=idx,columns=r.columns)
        members=pd.DataFrame({'permno':[1],'mbrstartdt':[idx[0]],'mbrenddt':[idx[-1]]});panel={'x':pd.DataFrame({1:1.},index=idx)};seen={}
        def observe(d,b,a,p,n,prev):seen[d]=(b.copy(),a.copy())
        run(r,trad,members,panel,idx,pd.Series(index=idx,dtype=float),str(idx[0].date()),str(idx[-1].date()),kind='x',count=1,cost=0,borrow=0,weight_selector=lambda s,m,n:(pd.Series({1:1.}),1),target_transform=lambda d,t,rows:pd.concat([t,pd.Series({INDEX:-.5})]),formation_schedule=[idx[0],idx[1]],freeze_indices_when=lambda d:[INDEX] if d==idx[1] else [],observer=observe,post_fee_targets=True)
        self.assertAlmostEqual(seen[idx[2]][1][INDEX],seen[idx[2]][0][INDEX]*1.1)

    def test_execution_gross_cap_adjusts_hedge_not_frozen_long(self):
        idx=pd.DatetimeIndex(['2020-12-30','2020-12-31','2021-01-04','2021-01-05','2021-01-06']);r=pd.DataFrame(0.,index=idx,columns=[1,INDEX]);r.loc[idx[3],[1,INDEX]]=[-.1,.2];trad=pd.DataFrame(True,index=idx,columns=r.columns)
        members=pd.DataFrame({'permno':[1],'mbrstartdt':[idx[0]],'mbrenddt':[idx[-1]]});panel={'x':pd.DataFrame({1:1.},index=idx)};seen={}
        def observe(d,b,a,p,n,prev):seen[d]=(b.copy(),a.copy(),n)
        out,_=run(r,trad,members,panel,idx,pd.Series(index=idx,dtype=float),str(idx[1].date()),str(idx[-1].date()),kind='x',count=1,cost=0,borrow=0,weight_selector=lambda s,m,n:(pd.Series({1:1.}),1),target_transform=lambda d,t,rows:pd.concat([t,pd.Series({INDEX:-1.5})]),formation_schedule=[idx[1],idx[2]],freeze_long_when=lambda d:d.month!=12,observer=observe,post_fee_targets=True,max_gross_target=2.5,capped_hedge_id=INDEX,max_hedge_target=1.5)
        self.assertAlmostEqual(seen[idx[3]][1][1],seen[idx[3]][0][1]*.9);self.assertLessEqual(out.loc[idx[3],'gross_exposure'],2.5+1e-12);self.assertLess(-seen[idx[3]][1][INDEX]/seen[idx[3]][2],1.5)

    def test_post_fee_long_and_hedge_targets_and_annual_freeze(self):
        idx=pd.bdate_range('2020-12-30',periods=7);r=pd.DataFrame(0.,index=idx,columns=[1,INDEX]);r.loc[idx[3],1]=.1;trad=pd.DataFrame(True,index=idx,columns=r.columns)
        members=pd.DataFrame({'permno':[1],'mbrstartdt':[idx[0]],'mbrenddt':[idx[-1]]});panel={'x':pd.DataFrame({1:1.},index=idx)};seen={}
        def observe(d,b,a,p,n,prev):seen[d]=(b.copy(),a.copy(),n)
        out,_=run(r,trad,members,panel,idx,pd.Series(index=idx,dtype=float),str(idx[1].date()),str(idx[-1].date()),kind='x',count=1,cost=.001,borrow=0,weight_selector=lambda s,m,n:(pd.Series({1:1.}),1),target_transform=lambda d,t,rows:pd.concat([t,pd.Series({INDEX:-1.5})]),formation_schedule=[idx[1],idx[2]],freeze_long_when=lambda d:d.month!=12,observer=observe,post_fee_targets=True)
        self.assertAlmostEqual(seen[idx[2]][1][1]/seen[idx[2]][2],1.);self.assertAlmostEqual(-seen[idx[2]][1][INDEX]/seen[idx[2]][2],1.5)
        self.assertAlmostEqual(seen[idx[3]][1][1],seen[idx[3]][0][1]*1.1)

if __name__=='__main__':unittest.main()
