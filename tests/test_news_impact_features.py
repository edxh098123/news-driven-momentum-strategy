"""Offline tests for News Impact v1.2 Stage B (synthetic arrays, no credentials)."""
import unittest
import numpy as np
import pandas as pd
from data.news.timestamps import MarketClock
from method import news_impact_features as nf

CLOCK = MarketClock('2015-01-01', '2026-03-31')
S = CLOCK.sessions
T_ = pd.Timestamp


def idx_of(dates):
    return S.searchsorted(pd.to_datetime(dates))


def make_panel(T=900, N=6, seed=0, start='2016-01-04', alpha=0.0002):
    rng = np.random.default_rng(seed)
    i0 = S.searchsorted(T_(start))
    cal = S[i0:i0 + T]
    m = rng.normal(3e-4, 0.01, T)
    r = alpha + 1.1 * m[:, None] + rng.normal(0, 0.015, (T, N))
    vol = rng.uniform(1e6, 2e6, (T, N))
    cap = np.full((T, N), 1e10) * (1 + np.arange(N))[None, :]
    p = nf.DailyPanel(calendar=cal, permnos=np.arange(1, N + 1) * 10, r=r, valid=np.ones((T, N), bool), m=m,
                      tradable=np.ones((T, N), bool), ind_ar=r - m[:, None], ind_valid=np.ones((T, N), bool), vol=vol,
                      dvol=vol * 50, cap=cap, size_lag=np.vstack([np.full((1, N), np.nan), cap[:-1]]),
                      sic2=np.tile(np.array([10, 10, 20, 20, 30, 30], float)[:N], (T, 1)), member=np.ones((T, N), bool))
    n = rng.poisson(2, (T, N)).astype(float)
    ess = rng.uniform(-1, 1, (T, N))
    news = nf.NewsPanel(n=n, n_ess=n, s_ess=n * ess, ss_ess=n * ess ** 2 + n * 0.01, coverage_end_idx=T - 1)
    return p, news, i0


class RevisionTests(unittest.TestCase):
    def master(self):
        rows = [  # event_id, permno, idx, has_c1, has_202, kind, items
            ('c1a', 1, 100, True, False, 'earnings', ''), ('only_a', 1, 99, False, True, 'earnings', '2.02;7.01'),
            ('c1b', 1, 200, True, False, 'earnings', ''), ('only_b', 1, 201, False, True, 'earnings', '2.02'),
            ('c1c', 1, 300, True, False, 'earnings', ''), ('only_c', 1, 303, False, True, 'earnings', '2.02'),
            ('c1d', 1, 400, True, True, 'earnings', '2.02'), ('only_d', 1, 402, False, True, 'earnings', '2.02'),
            ('only_far', 1, 600, False, True, 'earnings', '2.02'), ('other', 1, 700, False, False, '8k_other', '5.02'),
            ('only_other_stock', 2, 101, False, True, 'earnings', '2.02')]
        return pd.DataFrame([dict(event_id=e, permno=p, day0=S[i], has_c1=c, has_202=h, has_c3=False, event_kind=k,
                                  items_fixed=it, accessions='a_' + e, timing='BMO' if e == 'only_a' else 'AMC',
                                  first_announce_ts_utc=pd.NaT) for e, p, i, c, h, k, it in rows])

    def test_r1_r2(self):
        ev, audit = nf.revise_events(self.master(), lambda d: S.searchsorted(pd.to_datetime(d)))
        e = ev.set_index('event_id')
        self.assertEqual(audit['item202_only_absorbed'], 4)
        self.assertEqual(set(ev.event_id[ev.event_kind.eq('earnings_202_only')]), {'only_far', 'only_other_stock'})
        self.assertNotIn('only_a', e.index)
        a = e.loc['c1a']
        self.assertEqual((a.idx, a.day0_rule, a.offset_sessions, a.timing), (99, 'item202_earlier_by_1', -1, 'BMO'))
        self.assertTrue(a.has_adjacent_202)
        self.assertEqual(a.adjacent_202_items, '2.02;7.01')
        b = e.loc['c1b']
        self.assertEqual((b.idx, b.day0_rule, b.day0_conflict), (200, 'ibes_earlier_than_item202_by_1', False))
        c = e.loc['c1c']
        self.assertTrue(c.day0_conflict)
        self.assertEqual(c.day0_rule, 'conflict_ge2')
        d = e.loc['c1d']   # same-day 2.02 exists: adjacency is an attribute, no conflict
        self.assertEqual((d.day0_conflict, d.day0_rule, d.has_adjacent_202), (False, 'ibes', True))
        self.assertEqual(e.loc['other'].event_kind, '8k_other')
        self.assertEqual(audit['day0_conflict'], 1)


class MacroTests(unittest.TestCase):
    def test_r4_shock_window(self):
        y = pd.DataFrame(dict(date=pd.to_datetime(['2021-03-31', '2021-04-01', '2021-04-02', '2021-04-05', '2023-03-21', '2023-03-22']),
                              dgs2=[0.15, 0.17, 0.20, 0.25, 4.00, 3.90], dgs10=[1.7, 1.7, 1.7, 1.8, 3.6, 3.5]))
        macro = pd.DataFrame(dict(event_id=['nfp', 'fomc'], event_code=['M2', 'M1'], release_date=['2021-04-02', '2023-03-22'],
                                  day0=pd.to_datetime(['2021-04-05', '2023-03-22'])))
        s = nf.macro_shocks(macro, y, S).set_index('event_id')
        # Good Friday release: last session before release is 2021-04-01; day0 is 2021-04-05.
        self.assertEqual(s.loc['nfp'].shock_pre_date, T_('2021-04-01'))
        self.assertAlmostEqual(s.loc['nfp'].nfp_shock_mkt, 0.25 - 0.17)
        self.assertTrue(np.isnan(s.loc['nfp'].policy_shock_2y))
        self.assertAlmostEqual(s.loc['fomc'].policy_shock_2y, 3.90 - 4.00)
        self.assertAlmostEqual(s.loc['fomc'].policy_shock_10y, 3.5 - 3.6)
        self.assertTrue(np.isnan(s.loc['fomc'].nfp_surprise_data))

    def test_recent_macro_window(self):
        val, has = nf.recent_macro(np.array([10, 14, 15]), np.array([10, 20]), np.array([0.1, 0.3]))
        self.assertEqual(list(has), [True, True, False])
        self.assertAlmostEqual(val[1], 0.1)

    def test_macro_beta_needs_12_matured_events(self):
        rng = np.random.default_rng(1)
        idx = np.arange(0, 400, 20)
        shock = rng.normal(0, 0.1, len(idx))
        rows = pd.DataFrame(dict(permno=1, idx=idx, event_code='M1', sic2=10.0, size_tercile=1.0, shock=shock,
                                 macro_resp=0.5 * shock))
        b = nf.macro_betas(rows)
        # matured: idx_f <= idx_e - 4 -> the 13th event (index 12) is the first with 12 past events
        self.assertTrue(b.macro_beta.iloc[:12].isna().all())
        self.assertAlmostEqual(b.macro_beta.iloc[12], 0.5)
        self.assertEqual(b.macro_beta_n.iloc[12], 12)


class R5Tests(unittest.TestCase):
    def test_days_to_next_expected(self):
        hist = pd.DataFrame(dict(permno=1, anndats=pd.to_datetime(['2022-02-01', '2022-05-01', '2023-01-05']),
                                 actual_available_at=pd.to_datetime(['2022-02-02 14:30', '2022-05-02 13:30', '2023-01-06 14:30'], utc=True)))
        tau_idx = S.searchsorted(T_('2022-12-20'))
        ev = pd.DataFrame(dict(permno=[1, 1, 2], idx=[tau_idx - 1] * 3, tau_date=[S[tau_idx]] * 3,
                               tau_close_utc=[CLOCK.closes[tau_idx]] * 3))
        out = nf.days_to_next_expected_earnings(ev, hist, S)
        expected = S.searchsorted(T_('2022-02-01') + pd.Timedelta(days=364)) - tau_idx
        self.assertEqual(out[0], expected)
        self.assertTrue(np.isnan(out[2]))


class MarketModelTests(unittest.TestCase):
    def test_prefix_estimates_match_polyfit(self):
        p, _, _ = make_panel(T=400, N=2)
        p.valid[100:130, 0] = False
        nf.DailyPanel.__post_init__(p)
        idx = np.array([300, 300])
        mm = nf.market_model(p, idx, np.array([0, 1]))
        rows = np.arange(300 - 252, 300 - 21 + 1)
        keep = p.valid[rows, 0]
        b, a = np.polyfit(p.m[rows][keep], p.r[rows, 0][keep], 1)
        self.assertAlmostEqual(mm.beta[0], b, places=10)
        self.assertAlmostEqual(mm.mm_alpha[0], a, places=10)
        self.assertEqual(mm.est_obs[0], keep.sum())
        resid = p.r[rows, 0][keep] - a - b * p.m[rows][keep]
        self.assertAlmostEqual(mm.sigma_idio[0], np.sqrt((resid ** 2).sum() / (keep.sum() - 2)), places=10)

    def test_min_observations(self):
        p, _, _ = make_panel(T=400, N=1)
        p.valid[48:180, 0] = False   # leaves fewer than 120 valid estimation days for idx=300
        nf.DailyPanel.__post_init__(p)
        self.assertTrue(np.isnan(nf.market_model(p, np.array([300]), np.array([0])).beta[0]))


class MaturityTests(unittest.TestCase):
    def test_training_mask(self):
        self.assertEqual(list(nf.training_mask(np.array([100, 101, 102]), 169)), [True, True, False])

    def test_profiles_use_only_matured_events(self):
        ev = pd.DataFrame(dict(permno=1, profile_group='C1', sic2=10.0, size_tercile=1.0,
                               idx=[50, 75, 76, 100], sar01=[1.0, 2.0, -3.0, 0.5], cont21=[0.4, -0.2, 9.0, 0.1]))
        out = nf.profiles(ev, None)
        # event at idx 100 may use idx <= 75 only (75 + 21 + 5 <= 101)
        self.assertEqual(out.prof_n.iloc[3], 2)
        self.assertEqual(out.prof_last_source_idx.iloc[3], 75)
        stock = np.mean([1.0, 2.0])
        self.assertAlmostEqual(out.prof_abs_sar.iloc[3], (2 * stock + 8 * stock) / (2 + 8))   # own group = same stock here
        self.assertAlmostEqual(out.prof_cont21.iloc[3], np.mean([0.4, -0.2]))
        self.assertAlmostEqual(out.prof_rev_freq.iloc[3], 0.5)
        self.assertEqual(out.prof_n.iloc[0], 0)
        self.assertTrue(np.isnan(out.prof_abs_sar.iloc[0]))   # no stock or group history


class PITPerturbationTests(unittest.TestCase):
    def build(self, p, news, i0, subtract_alpha=True):
        rng = np.random.default_rng(7)
        corp = []
        for k, (perm, rel) in enumerate([(10, 300), (10, 360), (20, 330), (10, 600), (30, 610), (40, 640)]):
            corp.append(dict(event_id=f'e{k}', permno=perm, idx=i0 + rel, event_kind='earnings', profile_group='C1',
                             day0_conflict=False, items_fixed='2.02', timing='AMC', sue_eps=rng.normal(0, 0.01),
                             actual_available_at=CLOCK.closes[i0 + rel], consensus_std=0.05, price_m5=50.0, n_estimates=8,
                             anndats=S[i0 + rel - 1]))
        corp = pd.DataFrame(corp)
        macro = pd.DataFrame(dict(event_id=['m1', 'm2'], event_code=['M1', 'M2'], idx=[i0 + 500, i0 + 605], day0=S[[i0 + 500, i0 + 605]]))
        shocks = pd.DataFrame(dict(event_id=['m1', 'm2'], event_code=['M1', 'M2'], policy_shock_2y=[0.1, np.nan],
                                   policy_shock_10y=[0.05, np.nan], nfp_shock_mkt=[np.nan, -0.04], nfp_surprise_data=np.nan))
        c1_hist = corp[['permno', 'anndats', 'actual_available_at', 'idx']]
        return nf.assemble_panels(corp, macro, c1_hist, p, news, shocks, S, CLOCK.closes, subtract_alpha=subtract_alpha)

    def test_features_ignore_post_tau_data(self):
        self._perturb(subtract_alpha=True)

    def test_features_ignore_post_tau_data_v13_residual(self):
        self._perturb(subtract_alpha=False)

    def _perturb(self, subtract_alpha):
        p, news, i0 = make_panel()
        fp, lab, _ = self.build(p, news, i0, subtract_alpha)
        target = fp.index[fp.event_id.eq('e3')][0]
        tau_row = fp.loc[target, 'idx'] - i0 + 1    # panel row of tau
        rng = np.random.default_rng(99)
        q, nq, _ = make_panel()
        for arr in ('r', 'ind_ar', 'vol', 'dvol', 'cap'):
            a = getattr(q, arr)
            a[tau_row + 1:] = rng.uniform(-0.5, 3, a[tau_row + 1:].shape) * (1 if arr in ('r', 'ind_ar') else 1e7)
        q.m[tau_row + 1:] = rng.normal(0, 0.2, len(q.m) - tau_row - 1)
        q.size_lag[tau_row + 1:] = q.cap[tau_row:-1]
        nf.DailyPanel.__post_init__(q)
        for arr in ('n', 'n_ess', 's_ess', 'ss_ess'):
            getattr(nq, arr)[tau_row + 1:] = rng.integers(0, 50, getattr(nq, arr)[tau_row + 1:].shape)
        nf.NewsPanel.__post_init__(nq)
        fq, lq, _ = self.build(q, nq, i0, subtract_alpha)
        cols = [c for c in fp.columns if c not in ('day0', 'tau_date', 'tau_close_utc', 'exec_date', 'actual_available_at', 'anndats')]
        a, b = fp.loc[target, cols], fq.loc[target, cols]
        for c in cols:
            x, y = a[c], b[c]
            if isinstance(x, (float, np.floating)) and (np.isnan(x) or np.isnan(y)):
                self.assertTrue(np.isnan(x) and np.isnan(y), c)
            elif isinstance(x, (float, np.floating)):
                self.assertAlmostEqual(x, y, places=12, msg=c)
            else:
                self.assertEqual(x, y, c)
        self.assertTrue(np.isfinite(fp.loc[target, 'sar01']) and np.isfinite(fp.loc[target, 'prof_n']))
        self.assertGreater(fp.loc[target, 'prof_n'], 0)   # past events of the same stock were usable
        self.assertNotAlmostEqual(lab.loc[target, 'y21'], lq.loc[target, 'y21'])   # labels do use the future

    def test_pseudo_rows_through_assembly(self):
        p, news, i0 = make_panel()
        pc = pd.DataFrame(dict(event_id=['pseudo_a', 'pseudo_b'], permno=[10, 20], idx=[i0 + 400, i0 + 450], event_kind='pseudo',
                               profile_group='pseudo', day0_conflict=False, items_fixed='', timing=None, sue_eps=np.nan,
                               actual_available_at=pd.NaT, consensus_std=np.nan, price_m5=np.nan, n_estimates=np.nan, anndats=pd.NaT))
        macro = pd.DataFrame(dict(event_id=['m1'], event_code=['M1'], idx=[i0 + 500], day0=S[[i0 + 500]]))
        shocks = pd.DataFrame(dict(event_id=['m1'], event_code=['M1'], policy_shock_2y=[0.1], policy_shock_10y=[0.05],
                                   nfp_shock_mkt=[np.nan], nfp_surprise_data=np.nan))
        hist = pd.DataFrame(dict(permno=[10], anndats=[S[i0 + 100]], actual_available_at=[CLOCK.closes[i0 + 100]], idx=[i0 + 100]))
        fp, lab, _ = nf.assemble_panels(pc, macro, hist, p, news, shocks, S, CLOCK.closes)
        corp = fp[fp['class'].eq('corporate')]
        self.assertEqual(len(corp), 2)
        self.assertTrue(corp.sue_eps_pit.isna().all() and corp.sar01.notna().all())
        self.assertEqual(set(lab.loc[corp.index, 'y21_status']), {'complete'})
        from method.news_impact_models import prepare, BASE, X, PROFILE
        prep = prepare(corp.assign(**{'class': 'pseudo'}))
        self.assertTrue(set(BASE + X + PROFILE) <= set(prep.columns))
        self.assertEqual(prep.n_adjacent_202.tolist(), [0.0, 0.0])

    def test_label_window_and_censoring(self):
        p, news, i0 = make_panel(T=650)
        fp, lab, _ = self.build(p, news, i0)
        row = fp.index[fp.event_id.eq('e3')][0]
        self.assertEqual(lab.loc[row, 'y63_status'], 'right_censored_beyond_crsp')   # 600+2+63 >= 650
        self.assertEqual(lab.loc[row, 'y5_status'], 'complete')
        self.assertEqual(lab.loc[row, 'y5_end_idx'], fp.loc[row, 'idx'] + 7)
        idx, c = fp.loc[row, 'idx'] - i0, p.lookup[10]
        a, b, s = fp.loc[row, ['mm_alpha', 'beta', 'sigma_idio']]
        ar = sum(p.r[idx + k, c] - a - b * p.m[idx + k] for k in range(3, 8))
        self.assertAlmostEqual(lab.loc[row, 'y5'], ar / (s * np.sqrt(5)), places=10)



class AlphaFreeResidualTests(unittest.TestCase):
    """v1.3 V1/V2: labels and residual features use r - beta*m; no alpha term enters anywhere."""

    def setUp(self):
        self.p, self.news, self.i0 = make_panel(alpha=0.004)     # large intercept so an alpha term would be visible
        self.t = PITPerturbationTests()
        self.v13 = self.t.build(self.p, self.news, self.i0, subtract_alpha=False)
        self.v12 = self.t.build(self.p, self.news, self.i0, subtract_alpha=True)

    def test_labels_and_features_contain_no_alpha(self):
        fp, lab, _ = self.v13
        p, i0 = self.p, self.i0
        self.assertTrue((fp.mm_alpha.dropna() > 0.002).all())          # the intercept is estimated and large
        for r in fp[fp.sigma_idio.notna()].itertuples():
            idx, c = r.idx - i0, p.lookup[r.permno]
            res = lambda k: p.r[idx + k, c] - r.beta * p.m[idx + k]
            self.assertAlmostEqual(r.ar01, res(0) + res(1), places=12)
            self.assertAlmostEqual(r.ar_day0, res(0), places=12)
            self.assertAlmostEqual(r.sar01, (res(0) + res(1)) / (r.sigma_idio * np.sqrt(2)), places=10)
            self.assertAlmostEqual(r.runup, sum(res(k) for k in range(-10, 0)) / r.sigma_idio, places=10)
            if r.event_code in ('M1', 'M2'):
                self.assertAlmostEqual(r.macro_resp, res(0), places=12)
            row = lab[lab.event_id.eq(r.event_id)].iloc[0]
            for h in (5, 21):
                if row[f'y{h}_status'] == 'complete':
                    self.assertAlmostEqual(row[f'y{h}'], sum(res(k) for k in range(3, 3 + h)) / (r.sigma_idio * np.sqrt(h)), places=10)

    def test_difference_to_v12_is_exactly_the_alpha_term(self):
        (f3, l3, _), (f2, l2, _) = self.v13, self.v12
        ok = l3.y5_status.eq('complete') & f3.sigma_idio.notna()
        for h in (5, 21):
            okh = l3[f'y{h}_status'].eq('complete') & f3.sigma_idio.notna()
            np.testing.assert_allclose((l3[f'y{h}'] - l2[f'y{h}'])[okh], (f3.mm_alpha * h / (f3.sigma_idio * np.sqrt(h)))[okh], rtol=1e-9)
        np.testing.assert_allclose((f3.ar01 - f2.ar01)[ok], 2 * f3.mm_alpha[ok], rtol=1e-9)
        for col in ('y5_mkt_adj', 'y21_industry', 'y21_status'):
            self.assertTrue(l3[col].equals(l2[col]), col)                 # sensitivity labels never contained alpha
        for col in ('mom_12_1', 'sigma_idio', 'beta', 'x_cnt_abn_pre', 'prof_n'):
            self.assertTrue(f3[col].equals(f2[col]), col)                 # non-residual features unchanged

    def test_recompute_block_matches_full_assembly(self):
        (f3, l3, _), (f2, l2, _) = self.v13, self.v12
        c1 = f2[f2.event_kind.eq('earnings')]
        c1_map = {k: np.sort(v.to_numpy() - self.i0) for k, v in c1.groupby('permno').idx}
        stored = f2.drop(columns=['size_tercile'])           # the Stage B feature panel does not store size_tercile
        for alpha_flag, (ft, lt) in ((True, (f2, l2)), (False, (f3, l3))):
            fr, lr = nf.recompute_residual_block(stored, l2, self.p, self.i0, c1_map, subtract_alpha=alpha_flag)
            for col in nf.RESIDUAL_FEATURES + nf.RESIDUAL_FEATURES_INVARIANT:
                a, b = fr[col], ft[col].reset_index(drop=True)
                if col == 'agree_state':
                    self.assertEqual(a.fillna('NA').tolist(), b.fillna('NA').tolist())
                else:
                    np.testing.assert_allclose(a.astype(float), b.astype(float), rtol=0, atol=1e-12, err_msg=col)
            for col in lr.columns.drop('event_id'):
                if lr[col].dtype == object or lr[col].dtype == bool:
                    self.assertEqual(lr[col].tolist(), lt[col].tolist(), col)
                else:
                    np.testing.assert_allclose(lr[col].astype(float), lt[col].astype(float), rtol=0, atol=1e-12, err_msg=col)


class StageBRecomputeIntegrationTests(unittest.TestCase):
    """Stage B' end to end on a parent panel written by the same Stage B finalize (WRDS reads replaced by the synthetic panel)."""

    def test_stage_b_recompute_on_finalized_parent(self):
        import json, tempfile
        from pathlib import Path
        from unittest import mock
        import experiments.news_impact_stage_b as sb
        p, news, i0 = make_panel(alpha=0.004)
        t = PITPerturbationTests()
        fp, lab, _ = t.build(p, news, i0, subtract_alpha=True)
        fp3, lab3, _ = t.build(p, news, i0, subtract_alpha=False)
        with tempfile.TemporaryDirectory() as tmp:
            parent, out = Path(tmp) / 'parent', Path(tmp) / 'out'
            parent.mkdir(); out.mkdir()
            card_b = dict(calendar=dict(clock_start=str(S[0].date()), clock_end=str(S[-1].date())))
            sb.finalize(card_b, parent, {}, fp.copy(), lab.copy(), 0.0)
            pd.DataFrame(dict(event_id=['m1'])).to_csv(parent / 'macro_shocks.csv', index=False)
            card = dict(reproduction_tolerance=1e-9, inputs=dict(stage_b_exp_id='X', data_card='unused'),
                        recompute=dict(features=nf.RESIDUAL_FEATURES, labels=nf.RESIDUAL_LABELS,
                                       labels_check_equal_to_parent=['y5_mkt_adj', 'y21_industry', 'y21_status']))
            (Path(tmp) / 'config').mkdir()
            (Path(tmp) / 'config/settings.json').write_text('{"wrds_user": "x"}')
            (Path(tmp) / 'data_card.yaml').write_text('unused')
            card['inputs']['data_card'] = 'data_card.yaml'
            with mock.patch.object(sb, 'ROOT', Path(tmp)), mock.patch.object(sb, 'verify_stage_a', return_value=(parent, {})), \
                 mock.patch.object(sb.yaml, 'safe_load', return_value=card_b), \
                 mock.patch.object(sb, 'DataAccess', return_value=mock.Mock(query_stats=[])), mock.patch.object(sb.src, 'CatalogReader'), \
                 mock.patch.object(sb, 'read_market_inputs', return_value={}), \
                 mock.patch.object(sb, 'build_daily_panel', return_value=(p, 0)):
                notes = {}
                res, _ = sb.stage_b_recompute(card, out, notes)
            self.assertFalse(res.get('stopped'), notes.get('stopped'))
            self.assertTrue(all(v['ok'] for v in notes['reproduction_check'].values()))
            self.assertTrue(notes['copied_identical'])
            self.assertIn('ar_day0', notes['not_stored_in_parent'])
            new_f = pd.read_parquet(out / 'feature_panel.parquet')
            new_l = pd.read_parquet(out / 'label_panel.parquet')
            old_f = pd.read_parquet(parent / 'feature_panel.parquet')
            self.assertEqual(list(new_f.columns), list(old_f.columns))          # parent layout kept
            k = fp3.set_index('event_id')
            for col in ('sar01', 'runup', 'prof_cont21', 'macro_resp', 'beta_policy'):
                np.testing.assert_allclose(new_f.set_index('event_id')[col].astype(float), k.loc[new_f.event_id, col].astype(float),
                                           atol=1e-12, err_msg=col)
            np.testing.assert_allclose(new_l.y21.astype(float), lab3.set_index('event_id').loc[new_l.event_id, 'y21'].astype(float), atol=1e-12)
            json.loads((out / 'recompute_audit.json').read_text())
            card.update(exp_id='T', spec=dict(path='spec.md', sha256='0' * 64))
            sb.write_report_b2(out, card, res, notes, dict(files_checked=1, unchanged=True), dict(commit='0' * 40, dirty=False))
            self.assertIn('复现检查', (out / 'stage_b_report.md').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
