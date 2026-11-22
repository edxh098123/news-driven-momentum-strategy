"""Offline tests for News Impact Stage C (v1.2) and Stage C' (v1.3) (synthetic data, no credentials)."""
import unittest
import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from data.news.timestamps import MarketClock
from method import news_impact_evaluation as evl
from method import news_impact_models as nm

CLOCK = MarketClock('2015-01-01', '2026-06-30')
S = CLOCK.sessions


def synthetic(n=4000, seed=0):
    rng = np.random.default_rng(seed)
    idx = np.sort(rng.integers(S.searchsorted(pd.Timestamp('2016-01-04')), S.searchsorted(pd.Timestamp('2021-12-20')), n))
    f = pd.DataFrame({'event_id': [f'e{i}' for i in range(n)], 'idx': idx, 'exec_idx': idx + 2, 'day0': S[idx],
                      'tau_date': S[idx + 1], 'class': 'corporate', 'event_kind': rng.choice(['earnings', '8k_other'], n),
                      'event_code': 'x', 'model_eligible': True})
    for c in set(nm.BASE + nm.X + nm.PROFILE) - set(f.columns):
        f[c] = rng.normal(size=n)
    f['sic2'] = rng.choice([10.0, 20.0, 30.0], n)
    f['agree_state'] = rng.choice(['sue_pos_sar_pos', 'sue_neg_sar_neg', None], n)
    for c in ('policy_shock_2y', 'nfp_shock_mkt', 'beta_policy', 'beta_nfp'):
        f[c] = np.nan
    f = nm.prepare(f)
    f['y21'] = 0.3 * f.sar01 + rng.normal(size=n)
    f['month'] = pd.to_datetime(f.tau_date).dt.to_period('M').astype(str)
    return f


class WalkForwardTests(unittest.TestCase):
    def test_training_maturity_and_year_split(self):
        f = synthetic()
        p, arts, imp, audit = nm.walk_forward(f, S, 'C-R0', 21, years=(2020, 2021))
        self.assertTrue((audit.max_train_exec_plus_63_plus_5 <= audit.cutoff_idx).all())
        self.assertTrue(set(p[p.oos_year == 2020].event_id) <= set(f.event_id[f.day0.dt.year == 2020]))
        for r in audit.itertuples():
            self.assertLess(pd.Timestamp(r.train_last_day0), pd.Timestamp(f'{r.oos_year}-01-01'))

    def test_oos_labels_cannot_change_predictions(self):
        f = synthetic()
        p1, *_ = nm.walk_forward(f, S, 'C-L', 21, years=(2020,))
        g = f.copy()
        late = g.exec_idx + 63 + 5 > S.searchsorted(pd.Timestamp('2020-01-01'))
        g.loc[late, 'y21'] = np.random.default_rng(5).normal(size=late.sum()) * 100
        p2, *_ = nm.walk_forward(g, S, 'C-L', 21, years=(2020,))
        np.testing.assert_allclose(p1.prediction.to_numpy(), p2.prediction.to_numpy())

    def test_lgbm_runs_and_is_deterministic(self):
        f = synthetic()
        a, arts, imp, _ = nm.walk_forward(f, S, 'C-G', 21, years=(2021,))
        b, *_ = nm.walk_forward(f, S, 'C-G', 21, years=(2021,))
        np.testing.assert_allclose(a.prediction.to_numpy(), b.prediction.to_numpy())
        self.assertGreaterEqual(arts[2021]['best_iteration'], 1)
        self.assertGreater(imp.loc[imp.feature.eq('sar01'), 'importance'].iloc[0], 0)

    def test_linear_prep_uses_training_statistics(self):
        tr = pd.DataFrame({'a': np.r_[np.arange(100.0), np.nan], 'c': ['x', 'y'] * 50 + ['x']})
        te = pd.DataFrame({'a': [1e9, np.nan], 'c': ['z', 'y']})
        prep = nm.LinearPrep().fit(tr, ['a'], ['c'])
        z = prep.transform(te)
        self.assertAlmostEqual(z.a.iloc[0], (tr.a.quantile(.99) - prep.mu['a']) / prep.sd['a'])
        self.assertEqual(z.a_missing.tolist(), [0.0, 1.0])
        self.assertEqual(z['c=y'].tolist(), [0.0, 1.0])

    def test_ridge_cv_folds_are_embargoed(self):
        rng = np.random.default_rng(1)
        day = np.arange(1000)
        X, y = rng.normal(size=(1000, 3)), rng.normal(size=1000)
        alpha, scores = nm.ridge_alpha(X, y, day, day + 2)
        self.assertIn(alpha, nm.RIDGE_ALPHAS)
        self.assertEqual(set(scores), set(nm.RIDGE_ALPHAS))


class StatisticsTests(unittest.TestCase):
    def test_monthly_pooled_and_daily_ic(self):
        rng = np.random.default_rng(2)
        d = pd.DataFrame({'month': np.repeat(['2020-01', '2020-02'], 50), 'tau_date': np.repeat(pd.date_range('2020-01-02', periods=10), 10),
                          'prediction': rng.normal(size=100)})
        d['y'] = d.prediction + rng.normal(size=100)
        ic = evl.monthly_pooled_ic(d)
        self.assertAlmostEqual(ic.ic.iloc[0], spearmanr(d.prediction[:50], d.y[:50]).statistic)
        self.assertEqual(len(evl.daily_ic(d.iloc[:60])), 2)
        self.assertTrue(evl.daily_ic(d.iloc[:9]).empty)

    def test_block_bootstrap(self):
        x = pd.Series(np.r_[np.full(36, 0.05), np.full(36, 0.03)])
        a, b = evl.block_bootstrap(x), evl.block_bootstrap(x)
        self.assertEqual(a, b)
        self.assertTrue(a['ci_low'] > 0 and a['p_value'] == 1 / evl.BOOT_REPS)
        self.assertAlmostEqual(a['mean'], 0.04)

    def test_bh_by(self):
        p = np.array([0.01, 0.04, 0.03, 0.2])
        np.testing.assert_allclose(evl.bh(p), [0.04, 0.0533333, 0.0533333, 0.2], rtol=1e-5)
        np.testing.assert_allclose(evl.by(p), np.minimum(evl.bh(p) * (1 + 1 / 2 + 1 / 3 + 1 / 4), 1))

    def test_shuffle_preserves_dates(self):
        rng = np.random.default_rng(3)
        d = pd.DataFrame({'tau_date': np.repeat(pd.date_range('2020-01-02', periods=30), 20), 'prediction': rng.normal(size=600)})
        d['y'] = d.prediction
        d['month'] = d.tau_date.dt.to_period('M').astype(str)
        r = evl.shuffle_within_date(d, reps=20)
        self.assertLess(abs(r['mean']), 0.1)   # perfect raw IC collapses once ranks are permuted within date


class V13EvaluationTests(unittest.TestCase):
    def test_iso_week_demeaning(self):
        d = pd.DataFrame({'tau_date': pd.to_datetime(['2021-01-04', '2021-01-08', '2021-01-11', '2021-01-15', '2021-01-01']),
                          'p': [1.0, 3.0, 10.0, 20.0, 7.0]})
        z = evl.iso_week_demean(d, ['p'])
        # 2021-01-01 is ISO week 2020-W53; 01-04/01-08 week 1; 01-11/01-15 week 2
        self.assertEqual(z.p.round(10).tolist(), [-1.0, 1.0, -5.0, 5.0, 0.0])

    def test_week_demeaning_removes_common_time_component(self):
        rng = np.random.default_rng(4)
        days = pd.bdate_range('2020-01-01', '2020-12-31')
        d = pd.DataFrame({'tau_date': np.repeat(days, 8)})
        wk = d.tau_date.dt.isocalendar().week.to_numpy().astype(float)
        common = np.sin(wk)                                    # shared weekly level in both prediction and label
        d['prediction'] = common + rng.normal(size=len(d))
        d['y'] = common + rng.normal(size=len(d))
        d['month'] = d.tau_date.dt.to_period('M').astype(str)
        raw = evl.monthly_pooled_ic(d).ic.mean()
        dm = evl.monthly_pooled_ic(d, demean='iso_week').ic.mean()
        self.assertGreater(raw, 0.1)
        self.assertLess(abs(dm), 0.05)
        sh = evl.shuffle_within_date(d, reps=30, demean='iso_week')
        self.assertTrue(evl.shuffle_contains_zero(sh))
        # the demeaned IC equals the plain Spearman of week-demeaned values within each month
        z = evl.iso_week_demean(d, ['prediction', 'y'])
        g = z[z.month.eq('2020-03')]
        self.assertAlmostEqual(evl.monthly_pooled_ic(d, demean='iso_week').set_index('month').ic['2020-03'],
                               spearmanr(g.prediction, g.y).statistic)

    def test_empty_subset_keeps_columns(self):
        d = pd.DataFrame({'month': ['2020-01'] * 3, 'tau_date': pd.to_datetime(['2020-01-02'] * 3), 'prediction': [1.0, 2.0, 3.0],
                          'y': [np.nan] * 3})
        for kw in ({}, {'demean': 'iso_week'}):
            ic = evl.monthly_pooled_ic(d, **kw)
            self.assertEqual(list(ic.columns), ['month', 'n', 'ic'])
            self.assertTrue(np.isnan(evl.block_bootstrap(ic.set_index('month').ic)['mean']))

    def test_monthly_difference_aligns_months(self):
        a = pd.Series({'2020-01': 0.1, '2020-02': 0.2, '2020-03': np.nan})
        b = pd.Series({'2020-02': 0.05, '2020-03': 0.1, '2020-04': 0.3})
        self.assertEqual(evl.monthly_difference(a, b).round(10).to_dict(), {'2020-02': 0.15})

    def test_c_s0_uses_state_only(self):
        spec = nm.MODELS['C-S0']
        self.assertEqual(set(spec['numeric']), set(nm.STATE))
        self.assertEqual(spec['categorical'], ['sic2'])
        self.assertFalse(set(spec['numeric']) & set(nm.SHOCK + nm.SUE + nm.X + nm.PROFILE + nm.MACRO_STATE + nm.EVENT))
        self.assertNotIn('C-S0', nm.V12_FAMILY)
        f = synthetic()
        p, arts, imp, audit = nm.walk_forward(f, S, 'C-S0', 21, years=(2021,))
        self.assertEqual(len(p), (f.day0.dt.year == 2021).sum())
        self.assertTrue(set(imp.feature) <= set(nm.STATE) | {'sic2'})


class PseudoEventTests(unittest.TestCase):
    def test_pseudo_dates(self):
        i0 = S.searchsorted(pd.Timestamp('2022-04-01'))
        ev = pd.DataFrame(dict(event_id=['a', 'b'], permno=[1, 1], idx=[i0 + 10, i0 + 30], event_kind='earnings'))
        macro = [i0 + 20]
        d1, skipped = evl.pseudo_event_dates(ev, macro, S, len(S) - 1)
        d2, _ = evl.pseudo_event_dates(ev, macro, S, len(S) - 1)
        self.assertTrue(d1.equals(d2))
        self.assertEqual(skipped, 0)
        q = pd.PeriodIndex(S, freq='Q')
        for r in d1.itertuples():
            self.assertEqual(q[r.idx], q[ev.set_index('event_id').idx[r.source_event_id]])
            self.assertTrue((np.abs(ev.idx - r.idx) > 5).all())
            self.assertNotIn(r.idx, macro)
        self.assertEqual(d1.idx.nunique(), 2)


if __name__ == '__main__':
    unittest.main()
