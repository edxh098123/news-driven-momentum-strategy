"""Offline tests for PX-001 index momentum tilt (synthetic data, no credentials)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
import numpy as np
import pandas as pd
import exchange_calendars as xc
from method import index_tilt as it


class WeightTests(unittest.TestCase):
    def test_zscores_winsorize_then_standardize(self):
        s = pd.Series(np.r_[np.zeros(99), 100.0], index=range(100))
        z = it.zscores(s)
        mu, sd = s.mean(), s.std(ddof=1)
        w = s.clip(mu - 3 * sd, mu + 3 * sd)
        np.testing.assert_allclose(z, (w - w.mean()) / w.std(ddof=1))
        self.assertLess(w.max(), 100.0)
        self.assertAlmostEqual(z.mean(), 0.0, places=12)
        self.assertAlmostEqual(z.std(ddof=1), 1.0, places=12)

    def test_cap_redistribution(self):
        w = pd.Series([0.40, 0.20, 0.10] + [0.30 / 12] * 12)
        c = it.cap_weights(w, 0.10)
        self.assertAlmostEqual(c.sum(), 1.0, places=12)
        self.assertLessEqual(c.max(), 0.10 + 1e-12)
        free = c < 0.10 - 1e-12
        np.testing.assert_allclose(c[free] / c[free].sum(), w[free] / w[free].sum())   # proportional redistribution
        with self.assertRaises(ValueError):
            it.cap_weights(pd.Series([0.5, 0.5]), 0.10)

    def test_tilt(self):
        wb = pd.Series([0.05] * 20, index=[f's{i}' for i in range(20)])
        z = pd.Series(np.linspace(-2.5, 2.5, 19), index=wb.index[:19])           # s19 has no score -> z = 0
        w0 = it.tilt_weights(wb, z, 0.0)
        np.testing.assert_allclose(w0, wb)
        w = it.tilt_weights(wb, z, 1.0)
        self.assertAlmostEqual(w.sum(), 1.0, places=12)
        self.assertTrue((w >= 0).all())
        self.assertEqual(float(w[z.index[z <= -1]].max()), 0.0)                 # max(0, 1 + k z) clamps
        raw = wb * np.maximum(0, 1 + 1.0 * z.reindex(wb.index).fillna(0))
        self.assertAlmostEqual(w['s19'] / w['s10'], raw['s19'] / raw['s10'], places=10)   # unscored keeps its benchmark multiplier 1
        wb40 = pd.Series([0.025] * 40, index=range(40))
        z40 = pd.Series(np.linspace(-2, 2, 40), index=range(40))
        self.assertGreater(it.tilt_weights(wb40, z40, 1.0).max(), it.tilt_weights(wb40, z40, 0.5).max())   # below the cap, k=1 tilts more

    def test_benchmark_weights(self):
        b = it.benchmark_weights(pd.Series({1: 2.0, 2: np.nan, 3: 6.0, 4: 0.0}))
        self.assertEqual(b.to_dict(), {1: 0.25, 3: 0.75})

    def test_quarter_ends(self):
        cal = pd.DatetimeIndex(xc.get_calendar('XNYS', start='2019-01-01', end='2020-12-31').sessions)
        q = it.quarter_end_formations(cal, '2019-12-31', '2020-12-31')
        self.assertEqual([d.date().isoformat() for d in q], ['2019-12-31', '2020-03-31', '2020-06-30', '2020-09-30', '2020-12-31'])


class StatTests(unittest.TestCase):
    def test_active_and_bootstrap(self):
        idx = pd.bdate_range('2010-01-01', periods=1000)
        rng = np.random.default_rng(0)
        b = pd.Series(rng.normal(0.0004, 0.01, 1000), index=idx)
        r = b + rng.normal(0.0002, 0.002, 1000)
        a = it.active_stats(r, b)
        d = r - b
        self.assertAlmostEqual(a['information_ratio'], d.mean() / d.std(ddof=1) * np.sqrt(252))
        c1, c2 = it.block_bootstrap_ir(r, b), it.block_bootstrap_ir(r, b)
        self.assertEqual(c1, c2)
        self.assertLess(c1['ir_ci_low'], a['information_ratio'])
        self.assertGreater(c1['ir_ci_high'], a['information_ratio'])

    def test_annual_active(self):
        idx = pd.bdate_range('2010-01-01', '2011-12-31')
        r = pd.Series(0.001, index=idx)
        b = pd.Series(0.0, index=idx)
        t = it.annual_active(r, b)
        self.assertEqual(list(t.index), [2010, 2011])
        self.assertAlmostEqual(t.loc[2010, 'active'], 1.001 ** (idx.year == 2010).sum() - 1)

    def test_factor_alpha_recovers_intercept(self):
        idx = pd.bdate_range('2010-01-01', periods=1500)
        rng = np.random.default_rng(1)
        f = pd.DataFrame(rng.normal(0, 0.01, (1500, 4)), index=idx, columns=['mktrf', 'smb', 'hml', 'umd']).assign(rf=0.0001)
        r = 0.0002 + f.rf + 1.1 * f.mktrf + 0.3 * f.umd + rng.normal(0, 1e-5, 1500)
        a = it.factor_alpha(r, f, ['mktrf', 'smb', 'hml', 'umd'])
        self.assertAlmostEqual(a['alpha'], 0.0002 * 252, places=3)
        self.assertAlmostEqual(a['loading_umd'], 0.3, places=3)


class PartialPathMetricsTests(unittest.TestCase):
    def test_partial_path_is_cut_at_last_valued_session(self):
        import experiments.px001 as px
        cal = pd.DatetimeIndex(xc.get_calendar('XNYS', start='2009-12-01', end='2012-12-31').sessions)
        req = cal[(cal >= '2010-01-01') & (cal <= '2012-12-31')]
        rng = np.random.default_rng(3)
        mkt = pd.Series(rng.normal(0.0004, 0.01, len(cal)), index=cal)
        full = mkt.reindex(req) + 0.0001
        cut = full[full.index <= '2011-06-30']                       # stops mid-2011
        fac = pd.DataFrame(dict(mktrf=mkt - 0.0001, smb=0.0, hml=0.0, umd=rng.normal(0, .005, len(cal)), rf=0.0001), index=cal)
        card = dict(period=dict(start='2010-01-01', end='2012-12-31', first_formation='2009-12-31'),
                    subperiods=[['2010_2010', '2010-01-01', '2010-12-31'], ['2011_2012', '2011-01-01', '2012-12-31']])
        book = pd.DataFrame(dict(turnover=0.01, trade_cost=0.00001), index=cut.index)
        met, annual = px.compute_metrics({'A|strict': cut, 'sp500_tr': mkt.reindex(req)}, {'A|strict': 'strict_incomplete'}, mkt, fac.rf, fac, card, req,
                                         {'A|strict': book}, None, None)
        r = met[(met.series == 'A|strict') & (met.period == '2010_2025')].iloc[0]
        self.assertEqual(r.status, f'partial_to_{cut.index.max().date()}')
        yrs = (cut.index.max() - pd.Timestamp('2009-12-31')).days / 365.2425
        self.assertAlmostEqual(r.cagr, (1 + cut).prod() ** (1 / yrs) - 1)
        self.assertAlmostEqual(r.annual_turnover, 0.01 * len(cut) / yrs)
        self.assertEqual(met[(met.series == 'A|strict') & (met.period == '2010_2010')].iloc[0].status, 'complete_slice_of_incomplete_path')
        self.assertTrue(met[(met.series == 'A|strict') & (met.period == '2011_2012')].iloc[0].status.startswith('partial_to_'))
        self.assertEqual(sorted(annual[annual.series == 'A|strict'].year), [2010])   # partial 2011 excluded from hit rate


class OfflineCorrectionTests(unittest.TestCase):
    def test_offline_correction_matches_full_computation(self):
        import experiments.px001 as px
        cal = pd.DatetimeIndex(xc.get_calendar('XNYS', start='2009-06-01', end='2012-12-31').sessions)
        req = cal[(cal >= '2010-01-01') & (cal <= '2012-12-31')]
        rng = np.random.default_rng(4)
        mkt = pd.Series(rng.normal(0.0004, 0.01, len(cal)), index=cal)
        a_full = mkt.reindex(req) + rng.normal(0.0001, 0.003, len(req))
        b_cut = (mkt.reindex(req) + rng.normal(0.0, 0.003, len(req)))[lambda v: v.index <= '2011-09-30']
        fac = pd.DataFrame(dict(mktrf=mkt - 0.0001, smb=0.0, hml=0.0, umd=rng.normal(0, .005, len(cal)), rf=0.0001), index=cal)
        card = dict(period=dict(start='2010-01-01', end='2012-12-31', first_formation='2009-12-31', data_warm='2009-06-01'),
                    subperiods=[['2010_2010', '2010-01-01', '2010-12-31'], ['2011_2012', '2011-01-01', '2012-12-31']])
        series = {'A|strict': a_full, 'B|strict': b_cut, 'sp500_tr': mkt.reindex(req)}
        statuses = {'A|strict': 'strict_complete', 'B|strict': 'strict_incomplete'}
        books = {k: pd.DataFrame(dict(turnover=0.004, trade_cost=0.000004), index=v.index) for k, v in series.items() if k in statuses}
        new, _ = px.compute_metrics(series, statuses, mkt, fac.rf, fac, card, req, books, None, None)
        # the pre-fix report: CAGR over start..period end, totals divided by period years a..b, partial year in hit rate
        oldm = new.copy()
        per = {'2010_2025': ('2010-01-01', '2012-12-31'), '2010_2010': ('2010-01-01', '2010-12-31'), '2011_2012': ('2011-01-01', '2012-12-31')}
        for i, r in oldm.iterrows():
            a, b = per[r.period]
            x = series[r.series][(series[r.series].index >= a) & (series[r.series].index <= b)]
            start = pd.Timestamp('2009-12-31') if r.period == '2010_2025' else pd.Timestamp(a) - pd.Timedelta(days=1)
            oldm.loc[i, 'cagr'] = float((1 + x).prod()) ** (1 / px._years(start, b)) - 1
            if r.series in statuses:
                tot = 0.004 * len(x)
                oldm.loc[i, 'annual_turnover'] = tot / px._years(a, b)
                oldm.loc[i, 'annual_turnover_half'] = tot / px._years(a, b) / 2
                oldm.loc[i, 'cost_drag'] = 0.000004 * len(x) / px._years(a, b)
            oldm.loc[i, 'status'] = 'strict_incomplete' if r.series == 'B|strict' else r.status
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            pd.DataFrame({k: (1 + v).cumprod() for k, v in series.items()}).to_csv(out / 'daily_nav.csv')
            oldm.drop(columns=['path_status', 'last_valued']).to_csv(out / 'metrics.csv', index=False)
            pd.DataFrame([dict(variant='A', scenario='strict', status='strict_complete'), dict(variant='B', scenario='strict', status='strict_incomplete')]).to_csv(
                out / 'run_status.csv', index=False)
            fixed = px.correct_offline(out, card)
            self.assertTrue((out / 'metrics_original.csv').exists())
        for col in ('cagr', 'annual_turnover', 'cost_drag', 'years', 'years_outperformed', 'sharpe', 'information_ratio'):
            np.testing.assert_allclose(fixed[col].astype(float), new[col].astype(float), rtol=1e-9, atol=1e-12, err_msg=col)
        self.assertEqual(fixed.status.tolist(), new.status.tolist())


class LoadDataTests(unittest.TestCase):
    def test_query_parameters_are_python_types(self):
        """Every list parameter sent to WRDS must hold plain Python ints (numpy ints are rejected by psycopg2)."""
        import experiments.px001 as px
        sent = []

        class FakeDB:
            query_stats = []
            def membership(self, s, e): return pd.DataFrame(dict(permno=[10001], mbrstartdt=[pd.Timestamp('2000-01-01')], mbrenddt=[pd.Timestamp('2030-01-01')]))
            def prices(self, *a, **k): return pd.DataFrame(dict(permno=np.array([10001], dtype='int64'), dlycaldt=[pd.Timestamp('2010-01-04')]))
            def delistings(self, s, e, p): sent.append(p); return pd.DataFrame()
            def benchmark(self, s, e): return pd.DataFrame()
            def close(self): pass

        class FakeReader:
            audit = []
            def __init__(self, db): pass
            def table(self, schema, table, cols): return f'{schema}.{table}', ','.join(cols)
            def query(self, sql, params):
                sent.append(params)
                if 'stksecurityinfohist' in sql:
                    return pd.DataFrame(dict(permno=np.array([13851], dtype='int64'), ticker=['MTUM']))
                return pd.DataFrame()

        card = dict(period=dict(data_warm='2008-01-01', end='2025-12-31'))
        with mock.patch.object(px, 'DataAccess', return_value=FakeDB()), mock.patch.object(px.src, 'CatalogReader', FakeReader), \
             mock.patch.object(px.src, 'crsp_liquidity', side_effect=lambda r, p, s, e: sent.append(p) or pd.DataFrame()):
            px.load_data(card, dict(wrds_user='x'))
        lists = [v for x in sent for v in (x.values() if isinstance(x, dict) else [x]) if isinstance(v, list)]
        self.assertTrue(lists)
        for v in lists:
            self.assertTrue(all(type(i) is int for i in v), v)


class StepIntegrationTests(unittest.TestCase):
    """PX-001 step driver end to end on synthetic CRSP-like data (WRDS reads replaced), through the report."""

    def test_step_on_synthetic_data(self):
        import yaml
        import experiments.px001 as px
        cal = pd.DatetimeIndex(xc.get_calendar('XNYS', start='2008-01-02', end='2012-12-31').sessions)
        rng = np.random.default_rng(2)
        N = 60
        perm = np.arange(10001, 10001 + N)
        m = rng.normal(0.0004, 0.01, len(cal))
        rows = []
        for j, p in enumerate(perm):
            r = 0.0002 * (j % 5) + 1.0 * m + rng.normal(0, 0.015, len(cal))
            prc = 30 * np.cumprod(1 + r)
            cap = prc * (1e6 * (1 + j))
            rows.append(pd.DataFrame(dict(permno=p, dlycaldt=cal, dlyprc=prc, dlyret=r, dlyretx=r, dlydelflg='N', tradingstatusflg='A', dlyretmissflg='NA',
                                          dlyretdurflg='D1', dlyprcflg='TR', dlyprevdt=np.r_[np.datetime64('NaT'), cal.values[:-1]], dlyorddivamt=0.0,
                                          dlynonorddivamt=0.0, dlyfacprc=1.0, dlydistretflg='NO', dlycap=cap, dlyvol=1e6)))
        prices = pd.concat(rows, ignore_index=True)
        members = pd.DataFrame(dict(permno=perm, mbrstartdt=pd.Timestamp('2000-01-01'), mbrenddt=pd.Timestamp('2030-12-31')))
        members.loc[0, 'mbrenddt'] = pd.Timestamp('2011-06-30')              # one member leaves the index
        level = 100 * np.cumprod(1 + m)
        data = dict(members=members, prices=prices.drop(columns=['dlycap', 'dlyvol']),
                    dl=pd.DataFrame(columns=['permno', 'deldlydt', 'delnextdt', 'delamtdt', 'delret', 'delretmisstype']),
                    bench=pd.DataFrame(dict(datadate=cal, prccddiv=level)), caps=prices[['permno', 'dlycaldt', 'dlycap', 'dlyprc', 'dlyvol']],
                    factors=pd.DataFrame(dict(date=cal, mktrf=m - 0.0001, smb=rng.normal(0, .005, len(cal)), hml=rng.normal(0, .005, len(cal)),
                                              umd=rng.normal(0, .005, len(cal)), rf=0.0001)),
                    mtum_ids=pd.DataFrame(dict(permno=[99999], ticker=['MTUM'])), mtum=pd.DataFrame(dict(permno=99999, dlycaldt=cal[cal >= '2011-01-03'], dlyret=0.0005)),
                    query_stats=[], schema=pd.DataFrame())
        card = yaml.safe_load((Path(__file__).resolve().parents[1] / 'config/price/PX-001-S2.yaml').read_text())
        card['period'] = dict(start='2010-01-01', end='2012-12-31', first_formation='2009-12-31', data_warm='2008-01-02')
        card['subperiods'] = [['2010_2011', '2010-01-01', '2011-12-31'], ['2012_2012', '2012-01-01', '2012-12-31']]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fz = root / 'result/experiments/intermediate_beta_neutral'
            fz.mkdir(parents=True)
            req = cal[(cal >= '2010-01-01') & (cal <= '2012-12-31')]
            fz_r = m[-len(req):] + np.random.default_rng(9).normal(0.0002, 0.004, len(req))          # synthetic frozen path with real active returns
            pd.DataFrame(dict(date=req, strategy='annual_long_0_strict', nav=100 * np.cumprod(1 + fz_r))).to_csv(fz / 'derived_daily_nav.csv', index=False)
            pd.DataFrame([dict(strategy='annual_long', carry=0.0, scenario='strict', period='2010_2025', annualized_turnover=1.8, trade_cost=0.03, cagr=0.1, sharpe=0.6)]).to_csv(
                fz / 'portfolio_metrics.csv', index=False)
            (root / 'config').mkdir()
            (root / 'config/settings.json').write_text(json.dumps(dict(wrds_user='x', missing_returns=dict(max_stale_sessions=10))))
            out = root / 'out'
            out.mkdir()
            with mock.patch.object(px, 'ROOT', root), mock.patch.object(px, 'load_data', return_value=data):
                res, notes = px.run_step(card, out, {})
                px.write_report(out, card, notes, dict(files_checked=1, unchanged=True), dict(commit='0' * 40, dirty=False))
            met = pd.read_csv(out / 'metrics.csv')
            self.assertEqual(set(met.series), {'T-121-0.5|strict', 'T-121-1.0|strict', 'T-127-0.5|strict', 'T-127-1.0|strict', 'frozen_benchmark', 'sp500_tr'})
            self.assertTrue(all(r['status'] == 'strict_complete' for r in notes['runs']))
            fd = pd.read_csv(out / 'formation_diagnostics.csv')
            self.assertLessEqual(fd.max_weight.max(), 0.10 + 1e-9)
            self.assertEqual(sorted(pd.to_datetime(fd.formation).dt.month.unique()), [3, 6, 9, 12])
            hold = pd.read_csv(out / 'holdings_daily.csv')
            self.assertGreater(hold.holdings.min(), 30)
            self.assertLess(hold.cash_weight.max(), 0.01)
            self.assertIn('主表', (out / 'px001_step2_report.md').read_text(encoding='utf-8'))
            first = pd.read_csv(out / 'metrics.csv')
            with mock.patch.object(px, 'ROOT', root):
                px.regenerate(out, card, data['factors'], data['mtum'], old_turnover_years='nav')
            again = pd.read_csv(out / 'metrics.csv')
            self.assertTrue((out / 'metrics_original.csv').exists())
            for col in ('cagr', 'sharpe', 'max_drawdown', 'beta', 'active_return', 'tracking_error', 'information_ratio', 'carhart_alpha'):
                np.testing.assert_allclose(again[col].astype(float), first[col].astype(float), rtol=1e-7, atol=1e-10, err_msg=col)   # CSV round trip
            np.testing.assert_allclose(again.annual_turnover.astype(float), first.annual_turnover.astype(float), rtol=1e-9)


if __name__ == '__main__':
    unittest.main()
