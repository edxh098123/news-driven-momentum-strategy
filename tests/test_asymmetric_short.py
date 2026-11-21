import unittest
import numpy as np
import pandas as pd
from method.asymmetric_short import cap_weights,build_target,risk_features,recent_six,residual_history,residual_intermediate,dynamic_beta,covariance_weights
from method.short_diagnostics import INDEX
from method.signals import weights

class AsymmetricTests(unittest.TestCase):
 def test_cap_and_index_replacement(self):
  s=pd.Series(np.arange(50.),index=range(50));recent=pd.Series(1.,index=s.index);ivol=pd.Series(.2,index=s.index)
  t,info=build_target(s,s,recent,ivol,set(s.index),'S2',.5,pd.DataFrame());self.assertEqual(info['short_count'],0);self.assertAlmostEqual(t[INDEX],-.5);self.assertAlmostEqual(t[t>0].sum(),.5)
  a=cap_weights(pd.Series([1.,2.,3.],index=[1,2,3]));self.assertLessEqual(a.max(),.05);self.assertLess(a.sum(),.5)
 def test_original_baseline_matches_existing_weights(self):
  s=pd.Series(np.arange(60.),index=range(60));expected,_=weights(s,set(s.index),10)
  actual,_=build_target(s,s,pd.Series(0.,index=s.index),pd.Series(.2,index=s.index),set(s.index),'B0',.5,pd.DataFrame())
  pd.testing.assert_series_equal(actual.sort_index(),expected.sort_index())
 def test_no_veto_refill_and_long_unchanged(self):
  s=pd.Series(np.arange(60.),index=range(60));rec=pd.Series(1.,index=s.index);rec.loc[5:7]=0.;iv=pd.Series(.2,index=s.index)
  a,info=build_target(s,s,rec,iv,set(s.index),'S2',.5,pd.DataFrame());self.assertEqual(set(a[a>0].index),set(range(50,60)));self.assertEqual(set(a[(a<0)&(a.index!=INDEX)].index),{5,6,7});self.assertAlmostEqual(a[INDEX],-.35)
 def test_risk_and_residual_are_causal(self):
  rng=np.random.default_rng(4);cal=pd.bdate_range('2004-01-01','2014-12-31');m=pd.Series(rng.normal(0,.01,len(cal)),index=cal);r=pd.DataFrame({1:m+rng.normal(0,.005,len(cal))},index=cal);date=pd.Timestamp('2012-12-31')
  beta,v=risk_features(r,m,date);r2=r.copy();m2=m.copy();r2.loc['2013-01-01':]=10.;m2.loc['2013-01-01':]=10.
  b2,v2=risk_features(r2,m2,date);pd.testing.assert_series_equal(beta,b2);pd.testing.assert_series_equal(v,v2)
  a=residual_history(r,m,cal);b=residual_history(r2,m2,cal);pd.testing.assert_series_equal(residual_intermediate(a,cal,date),residual_intermediate(b,cal,date))
 def test_dynamic_beta_and_caps(self):
  t=pd.Series({1:.5,2:-.5});b=pd.Series({1:2.,2:.1});o,d=dynamic_beta(t,b);self.assertEqual(o[INDEX],-.5);self.assertEqual(d['reason'],'capped');self.assertAlmostEqual(d['residual_beta'],.45)
  base=pd.Series({1:.5,INDEX:-.5});z,q=dynamic_beta(base,pd.Series({1:1.}));self.assertAlmostEqual(z[INDEX],-.5);self.assertAlmostEqual(q['actual_overlay'],0.)
 def test_beta_missing_does_not_silently_estimate(self):
  target=pd.Series({1:.05,2:-.05,INDEX:-.45});actual,info=dynamic_beta(target,pd.Series({1:1.}))
  pd.testing.assert_series_equal(actual,target);self.assertEqual(info['reason'],'beta_unavailable')
 def test_covariance_uses_history_and_caps(self):
  rng=np.random.default_rng(5);r=pd.DataFrame(rng.normal(0,.02,(200,10)));w=covariance_weights(r,list(range(10)));self.assertLessEqual(w.max(),.05);self.assertLessEqual(w.sum(),.5)

if __name__=='__main__':unittest.main()
