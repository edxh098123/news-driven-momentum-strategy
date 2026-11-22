"""Offline tests for the News Impact Stage D event-book ledger (synthetic arrays, no credentials)."""
import unittest
import numpy as np
import pandas as pd
from method import news_impact_portfolio as pf


def returns(T=40, N=3, r=0.01):
    cal = pd.bdate_range('2020-01-01', periods=T)
    z = np.zeros((T, N), bool)
    return pf.BookReturns(calendar=cal, permnos=np.arange(1, N + 1) * 10, r=np.full((T, N), r), stale=z.copy(), unresolved=z.copy(),
                          cash=z.copy(), tradable=~z, valid=~z)


def orders(rows):
    d = pd.DataFrame(rows, columns=['event_id', 'permno', 'entry_row', 'prediction', 'side'])
    d['order'] = True
    d['liquidity_tercile'] = 1.0
    return d


class LedgerTests(unittest.TestCase):
    def test_single_lot_accounting_and_costs(self):
        R = returns()
        daily, lots, audit = pf.run_book(orders([('a', 10, 2, 1.0, 1)]), R, h=5, start_row=0, end_row=20)
        lot = lots.iloc[0]
        self.assertEqual((lot.entry_row, lot.exit_row), (2, 7))
        entry_nav = 1.0
        s = 0.02 * entry_nav
        expected = 1 - s * 0.001 + s * (1.01 ** 5 - 1) - s * 1.01 ** 5 * 0.001
        self.assertAlmostEqual(daily.nav.iloc[-1], expected, places=12)
        self.assertAlmostEqual(daily.cash.iloc[-1], daily.nav.iloc[-1], places=12)
        self.assertEqual(audit['status'], 'strict_complete')

    def test_caps(self):
        R = returns(r=0.0)
        rows = [(f's{k}', 10, 2, 1.0 - k / 100, 1) for k in range(4)] + [(f'g{k}', 20 + 10 * (k % 2), 3 + k // 2, 1.0, 1) for k in range(120)]
        daily, lots, audit = pf.run_book(orders(rows), R, h=30, start_row=0, end_row=35)
        same = lots[lots.permno.eq(10)]
        self.assertLessEqual(same.entry_value.sum(), 0.05 + 1e-12)       # 2% + 2% + 1% (cut) + none
        self.assertEqual(len(same), 3)
        self.assertGreaterEqual(audit['cut_by_stock_cap'], 1)
        self.assertLessEqual(daily.long_value.max(), daily.nav.max() + 1e-12)
        self.assertGreaterEqual(daily.cash.min(), -1e-12)                 # long-only never borrows

    def test_exit_waits_for_tradable_close(self):
        R = returns()
        R.tradable[7, 0] = R.tradable[8, 0] = False
        daily, lots, audit = pf.run_book(orders([('a', 10, 2, 1.0, 1)]), R, h=5, start_row=0, end_row=20)
        self.assertEqual(lots.iloc[0].exit_row, 9)
        self.assertEqual(audit['delayed_exits'], 1)

    def test_unfilled_entry_is_not_moved(self):
        R = returns()
        R.tradable[2, 0] = False
        daily, lots, audit = pf.run_book(orders([('a', 10, 2, 1.0, 1)]), R, h=5, start_row=0, end_row=20)
        self.assertEqual(len(lots), 0)
        self.assertEqual(audit['unfilled_not_tradable'], 1)
        self.assertAlmostEqual(daily.nav.iloc[-1], 1.0)

    def test_stale_interval_booked_once(self):
        """VRTX-type MP -> P1: no return recognized on the stale session, the verified interval return once on resumption."""
        R = returns(r=0.0)
        R.stale[4, 0], R.r[4, 0] = True, 0.0
        R.r[5, 0] = 0.011605
        daily, lots, audit = pf.run_book(orders([('a', 10, 2, 1.0, 1)]), R, h=10, start_row=0, end_row=20)
        d = daily.set_index(daily.index + 1)
        self.assertAlmostEqual(d.loc[4, 'pnl'], 0.0)
        self.assertAlmostEqual(d.loc[5, 'pnl'], 0.02 * 0.011605, places=14)
        self.assertEqual(audit['stale_lot_sessions'], 1)
        self.assertEqual(int(d.loc[4, 'pending']), 1)

    def test_terminal_claim_is_locked_not_cash(self):
        R = returns(r=0.0)
        R.r[4, 0], R.tradable[4:, 0] = -0.4, False
        R.cash[5:, 0] = True
        daily, lots, audit = pf.run_book(orders([('a', 10, 2, 1.0, 1)]), R, h=5, start_row=0, end_row=20)
        lot = lots.iloc[0]
        self.assertTrue(lot.locked)
        self.assertTrue(pd.isna(lot.get('exit_row')))
        self.assertAlmostEqual(daily.long_value.iloc[-1], 0.02 * 0.6)
        self.assertEqual(int(daily.locked.iloc[-1]), 1)

    def test_unresolved_return_makes_book_incomplete(self):
        R = returns()
        R.unresolved[6, 0] = True
        daily, lots, audit = pf.run_book(orders([('a', 10, 2, 1.0, 1)]), R, h=10, start_row=0, end_row=20)
        self.assertEqual(audit['status'], 'strict_incomplete')
        self.assertEqual(audit['cutoff'], str(R.calendar[6].date()))
        self.assertEqual(daily.date.max(), R.calendar[5])

    def test_short_sign_and_cash(self):
        R = returns(r=0.01)
        daily, lots, audit = pf.run_book(orders([('s', 10, 2, -1.0, -1)]), R, h=5, start_row=0, end_row=20)
        s = 0.02
        expected = 1 - s * 0.001 - s * (1.01 ** 5 - 1) - s * 1.01 ** 5 * 0.001
        self.assertAlmostEqual(daily.nav.iloc[-1], expected, places=12)

    def test_order_priority_by_prediction(self):
        R = returns(r=0.0)
        rows = [(f'e{k}', 10 * (1 + k % 3), 2, float(k), 1) for k in range(60)]
        daily, lots, audit = pf.run_book(orders(rows), R, h=5, start_row=0, end_row=10)
        self.assertEqual(lots.sort_values('prediction', ascending=False).event_id.iloc[0], 'e59')
        self.assertTrue(set(lots.event_id) <= {f'e{k}' for k in range(45, 60)})   # stock caps bind on the highest predictions first


class LiquidityTests(unittest.TestCase):
    def test_threshold_uses_previous_month_end(self):
        cal = pd.bdate_range('2020-01-01', '2020-04-30')
        T, N = len(cal), 20
        dvol = np.tile(np.arange(1, N + 1, dtype=float), (T, 1))
        dvol[cal >= '2020-03-01'] *= 100                       # March jump must not affect the March threshold
        tab = pf.monthly_liquidity_table(cal, np.ones((T, N), bool), dvol)
        self.assertAlmostEqual(tab.loc['2020-03', 'p10'], np.quantile(np.arange(1, N + 1), .1))
        self.assertGreater(tab.loc['2020-05', 'p10'], 50)
        self.assertEqual(tab.loc['2020-03', 'measured_at'], cal[cal < '2020-03-01'][-1])

    def test_metrics(self):
        idx = pd.bdate_range('2020-01-01', periods=252)
        r = pd.Series(np.random.default_rng(0).normal(0.0005, 0.01, 252), index=idx)
        m = pf.path_metrics(r, r * 2, '2019-12-31', idx[-1])
        self.assertAlmostEqual(m['beta'], 0.5)
        nav = (1 + r).cumprod()
        self.assertAlmostEqual(m['max_drawdown'], float((nav / np.maximum(nav.cummax(), 1.0) - 1).min()))
        self.assertAlmostEqual(m['cagr'], nav.iloc[-1] ** (365.25 / (idx[-1] - pd.Timestamp('2019-12-31')).days) - 1)


class ExcessTests(unittest.TestCase):
    def test_excess_uses_common_window(self):
        idx = pd.bdate_range('2020-01-01', periods=100)
        a = pd.Series(0.002, index=idx)
        b = pd.Series(0.001, index=idx[:60])                  # baseline book cut off earlier
        e = pf.excess_metrics(a, b, '2019-12-31', idx[-1])
        self.assertEqual(e['common_sessions'], 60)
        self.assertEqual(e['common_end'], str(idx[59].date()))
        days = (idx[59] - pd.Timestamp('2019-12-31')).days
        self.assertAlmostEqual(e['cagr_difference'], 1.002 ** (60 * 365.25 / days) - 1.001 ** (60 * 365.25 / days))


class StageDIntegrationTests(unittest.TestCase):
    """Stage D driver end to end on synthetic panels and predictions (WRDS reads and saved models replaced)."""

    def test_stage_d_on_synthetic_inputs(self):
        import json, tempfile
        from pathlib import Path
        from unittest import mock
        import experiments.news_impact_stage_d as sd
        from method import news_impact_features as nf
        from test_news_impact_features import make_panel, S, CLOCK   # discover puts tests/ on sys.path
        p, news, i0 = make_panel(T=1600, start='2016-01-04')
        rng = np.random.default_rng(3)
        idx = np.sort(rng.integers(i0 + 300, i0 + 1500, 400))
        corp = pd.DataFrame(dict(event_id=[f'e{k}' for k in range(len(idx))], permno=rng.choice(p.permnos, len(idx)), idx=idx,
                                 event_kind='8k_other', profile_group='other', day0_conflict=False, items_fixed='8.01', timing='AMC',
                                 sue_eps=np.nan, actual_available_at=pd.NaT, consensus_std=np.nan, price_m5=np.nan, n_estimates=np.nan, anndats=pd.NaT))
        macro = pd.DataFrame(dict(event_id=['m1'], event_code=['M1'], idx=[i0 + 500], day0=S[[i0 + 500]]))
        shocks = pd.DataFrame(dict(event_id=['m1'], event_code=['M1'], policy_shock_2y=[0.1], policy_shock_10y=[0.05], nfp_shock_mkt=[np.nan],
                                   nfp_surprise_data=np.nan))
        hist = pd.DataFrame(dict(permno=[10], anndats=[S[i0 + 10]], actual_available_at=[CLOCK.closes[i0 + 10]], idx=[i0 + 10]))
        fp, lab, _ = nf.assemble_panels(corp, macro, hist, p, news, shocks, S, CLOCK.closes, subtract_alpha=False)
        c = fp[fp['class'].eq('corporate') & fp.day0.dt.year.isin([2020, 2021])]
        preds = pd.concat([pd.DataFrame(dict(event_id=c.event_id, model=m, horizon=h, oos_year=c.day0.dt.year, prediction=rng.normal(size=len(c))))
                           for m in ('C-S0', 'C-GX', 'C-GXP') for h in (5, 21, 63)], ignore_index=True)
        T, N = p.T, len(p.permnos)
        z = np.zeros((T + 1, N))
        ctx = mock.Mock(sum=np.vstack([np.zeros((1, N)), np.cumsum(p.r, axis=0)]), bad=z, delayed=z, cash=np.zeros((T, N), bool),
                        tradable=np.ones((T, N), bool), calendar=p.calendar, permnos=p.permnos)
        liq = pd.DataFrame([dict(dlycaldt=d, permno=q, dlyprc=50.0) for d in p.calendar for q in p.permnos])
        th = {(m, h): {2020: (-0.8, 0.8), 2021: (-0.8, 0.8)} for m in ('C-S0', 'C-GX', 'C-GXP') for h in (5, 21, 63)}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for d in ('run_c', 'run_b', 'out', 'config'):
                (root / d).mkdir()
            preds.to_parquet(root / 'run_c/oos_predictions.parquet')
            fp.to_parquet(root / 'run_b/feature_panel.parquet')
            lab.to_parquet(root / 'run_b/label_panel.parquet')
            (root / 'config/settings.json').write_text('{"wrds_user": "x"}')
            (root / 'dc.yaml').write_text(f"calendar: {{clock_start: '{S[0].date()}', clock_end: '{S[-1].date()}'}}\nsample: {{crsp_end: '{p.calendar[-1].date()}'}}\n")
            card = dict(exp_id='T', portfolio_trials_in_run=18, spec=dict(sha256='0' * 64),
                        inputs=dict(stage_c_exp_id='C', stage_b_exp_id='B', data_card='dc.yaml'),
                        books=dict(models=['C-S0', 'C-GX', 'C-GXP'], horizons=[5, 21, 63],
                                   period=dict(start_nav_session='2019-12-31', last='2021-12-31')))
            chk = pd.DataFrame([dict(model='C-S0', horizon=5, oos_year=2020, train_rows=1, oos_rows=1, max_abs_diff=0.0, same_rows=True, ok=True)])
            with mock.patch.object(sd, 'ROOT', root), mock.patch.object(sd, 'approval_record', return_value=dict(approver='t', approved_at_utc='t')), \
                 mock.patch.object(sd, 'verify', side_effect=[(root / 'run_c', {}), (root / 'run_b', {})]), \
                 mock.patch.object(sd, 'thresholds_from_saved_models', return_value=(th, chk)), \
                 mock.patch.object(sd, 'DataAccess', return_value=mock.Mock(query_stats=[])), mock.patch.object(sd.src, 'CatalogReader'), \
                 mock.patch('experiments.news_impact_stage_b.read_market_inputs', return_value=dict(liq=liq)), \
                 mock.patch('experiments.news_impact_stage_b.build_daily_panel', return_value=(p, 0, ctx)):
                notes = {}
                res, _ = sd.stage_d(card, root / 'out', notes)
                sd.write_report_d(root / 'out', card, res, notes, dict(files_checked=1, unchanged=True), dict(commit='0' * 40, dirty=False))
            met = pd.read_csv(root / 'out/book_metrics.csv')
            self.assertEqual(met.book.nunique(), 36 + 2)
            self.assertTrue(set(notes['book_status'].values()) == {'strict_complete'})
            daily = pd.read_parquet(root / 'out/book_daily.parquet')
            lo = daily[daily.book.str.contains('long_only')]
            self.assertGreaterEqual(lo.cash.min(), -1e-12)
            self.assertLessEqual((lo.long_value / lo.nav).max(), 1 + 1e-9)
            self.assertGreater(lo.lots.max(), 0)
            self.assertIn('主表', (root / 'out/stage_d_report.md').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
