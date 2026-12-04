"""Offline tests for PX-001 v1.1 judgment path and PX-002 scores (synthetic data, no credentials)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
import numpy as np
import pandas as pd
import exchange_calendars as xc
from method import index_tilt as it
from method import px_judgment as pj
from method.missing_returns import UnresolvedReturn

CAL = pd.DatetimeIndex(xc.get_calendar('XNYS', start='2020-01-02', end='2020-03-31').sessions)


def proc(h, permno, i, total, flag='NA', dur='D1', delisted=False, prev=None):
    return h.process(permno, CAL[i], CAL[i - 1], total, total, flag, dur, delisted, prev, None, None)


class JudgmentHandlerTests(unittest.TestCase):
    def test_spread_multiperiod_without_tracked_stale(self):
        R = 0.0609
        prices = pd.DataFrame([dict(permno=1, dlycaldt=CAL[10], dlyret=R, dlyretx=R, dlyretdurflg='P2', dlyprevdt=CAL[8], dlyretmissflg='NA')])
        sp = pj.spread_table(prices, CAL)
        self.assertEqual(sorted(k[0] for k in sp), [CAL[9], CAL[10]])
        h = pj.JudgmentHandler(sp, {})
        a = proc(h, 1, 9, np.nan, flag='')                         # row absent on the gap day
        b = proc(h, 1, 10, R, dur='P2', prev=CAL[8])
        self.assertAlmostEqual((1 + a.total) * (1 + b.total), 1 + R, places=12)
        self.assertTrue(a.assumed and b.assumed)
        strict = pj.StrictObserved(None)
        with self.assertRaises(UnresolvedReturn):
            proc(strict, 1, 9, np.nan, flag='')                     # the strict path stops here

    def test_single_session_p_return_booked_whole(self):
        prices = pd.DataFrame([dict(permno=1, dlycaldt=CAL[10], dlyret=0.02, dlyretx=0.02, dlyretdurflg='P2', dlyprevdt=CAL[9], dlyretmissflg='NA')])
        h = pj.JudgmentHandler(pj.spread_table(prices, CAL), {})
        self.assertAlmostEqual(proc(h, 1, 10, 0.02, dur='P2', prev=CAL[9]).total, 0.02)

    def test_mp_gap_left_to_strict_rules(self):
        prices = pd.DataFrame([dict(permno=1, dlycaldt=CAL[9], dlyret=np.nan, dlyretx=np.nan, dlyretdurflg='MR', dlyprevdt=CAL[8], dlyretmissflg='MP'),
                               dict(permno=1, dlycaldt=CAL[10], dlyret=0.03, dlyretx=0.03, dlyretdurflg='P1', dlyprevdt=CAL[8], dlyretmissflg='NA')])
        sp = pj.spread_table(prices, CAL)
        self.assertEqual(sp, {})
        h, s = pj.JudgmentHandler(sp, {}), pj.StrictObserved(None)
        for x in (h, s):
            self.assertEqual(proc(x, 1, 9, np.nan, flag='MP', dur='MR').kind, 'stale_valuation')
            self.assertAlmostEqual(proc(x, 1, 10, 0.03, dur='P1', prev=CAL[8]).total, 0.03)

    def test_delisting_rules(self):
        delist = {1: dict(ciz_delret=np.nan, legacy_dlret=-0.42, code=552, primaryexch='N'),
                  2: dict(ciz_delret=np.nan, legacy_dlret=np.nan, code=552, primaryexch='N'),
                  3: dict(ciz_delret=np.nan, legacy_dlret=np.nan, code=584, primaryexch='Q'),
                  4: dict(ciz_delret=np.nan, legacy_dlret=np.nan, code=233, primaryexch='N'),
                  5: dict(ciz_delret=np.nan, legacy_dlret=np.nan, code=470, primaryexch='N'),
                  6: dict(ciz_delret=0.05, legacy_dlret=-0.9, code=552, primaryexch='N')}
        h = pj.JudgmentHandler({}, delist)
        out = {p: proc(h, p, 20, np.nan, flag='DG', dur='DD', delisted=True).total for p in (1, 2, 3, 4, 6)}
        self.assertEqual(out, {1: -0.42, 2: -0.30, 3: -0.55, 4: 0.0, 6: 0.05})
        self.assertTrue(h.used_500_599)
        with self.assertRaises(UnresolvedReturn):
            proc(h, 5, 20, np.nan, flag='DG', dur='DD', delisted=True)
        m = pj.JudgmentHandler({}, delist, m100=True)
        self.assertEqual(proc(m, 3, 20, np.nan, flag='DG', dur='DD', delisted=True).total, -1.0)
        kinds = [e['kind'] for e in h.events]
        self.assertEqual(kinds.count('judgment_delisting'), 5)
        self.assertNotIn('unresolved_delisting', kinds)
        with self.assertRaises(UnresolvedReturn):
            proc(pj.StrictObserved(None), 2, 20, np.nan, flag='DG', dur='DD', delisted=True)

    def test_strict_cases_unchanged(self):
        h, s = pj.JudgmentHandler({}, {}), pj.StrictObserved(None)
        for x in (h, s):
            o = proc(x, 1, 5, 0.01)
            self.assertEqual((o.total, o.kind), (0.01, 'observed'))


class PX002ScoreTests(unittest.TestCase):
    def setUp(self):
        self.cal = pd.DatetimeIndex(xc.get_calendar('XNYS', start='2016-01-04', end='2019-12-31').sessions)
        rng = np.random.default_rng(0)
        self.ret = pd.DataFrame(rng.normal(0.0005, 0.01, (len(self.cal), 5)), index=self.cal, columns=[1, 2, 3, 4, 5])
        self.rf = pd.Series(0.0001, index=self.cal)

    def test_excess_momentum(self):
        d = pd.Timestamp('2019-12-31')
        x = it.excess_momentum(self.ret, self.cal, d, self.rf, 12)
        marks = pd.Series(self.cal, index=self.cal).groupby(self.cal.to_period('M')).max()
        m = marks[marks <= d]
        w = self.ret.loc[(self.ret.index > m.iloc[-14]) & (self.ret.index <= m.iloc[-2])]
        np.testing.assert_allclose(x, (1 + w).prod() - 1 - ((1.0001 ** len(w)) - 1))
        six = it.excess_momentum(self.ret, self.cal, d, self.rf, 6)
        w6 = self.ret.loc[(self.ret.index > m.iloc[-8]) & (self.ret.index <= m.iloc[-2])]
        np.testing.assert_allclose(six, (1 + w6).prod() - 1 - ((1.0001 ** len(w6)) - 1))

    def test_weekly_vol(self):
        wk = it.weekly_returns(self.ret, self.cal)
        v = it.weekly_vol(wk, pd.Timestamp('2019-12-31'))
        last = wk.loc[:pd.Period('2019-12-27', 'W-FRI')].tail(156)                  # 2019-12-31 is a Tuesday: its week is incomplete
        np.testing.assert_allclose(v, last.std(ddof=1) * np.sqrt(52))
        r2 = self.ret.copy()
        r2.loc['2017-01-01':, 1] = np.nan
        self.assertTrue(np.isnan(it.weekly_vol(it.weekly_returns(r2, self.cal), pd.Timestamp('2019-12-31'))[1]))   # fewer than 104 weeks

    def test_industry_groups_and_standardize(self):
        codes = pd.DataFrame({'gind': ['A'] * 6 + ['B'] * 3 + ['C'] * 2 + [None], 'ggroup': ['G1'] * 6 + ['G2'] * 3 + ['G2'] * 2 + [None],
                              'gsector': ['S'] * 12}, index=range(12))
        g = it.industry_groups(codes, codes.index)
        self.assertEqual(g.iloc[0], 'gind:A')
        self.assertEqual(set(g.iloc[6:11]), {'ggroup:G2'})                             # B (3) and C (2) move up to the industry group
        self.assertEqual(g.iloc[11], 'ALL')                                              # alone at the sector level (< 5 moved up) -> ALL
        s = pd.Series(np.arange(12, dtype=float))
        z = it.group_standardize(s, g)
        self.assertAlmostEqual(z[g.eq('gind:A')].mean(), 0.0)


class StepV11IntegrationTests(unittest.TestCase):
    def test_run_step_strict_and_judgment(self):
        import yaml
        import experiments.px_v11 as pv
        cal = pd.DatetimeIndex(xc.get_calendar('XNYS', start='2006-12-01', end='2011-12-30').sessions)
        rng = np.random.default_rng(5)
        N = 40
        perm = np.arange(20001, 20001 + N)
        m = rng.normal(0.0004, 0.01, len(cal))
        D = cal[cal.searchsorted(pd.Timestamp('2010-06-15'))]                         # PERMNO 20006 delists with a missing return
        G = cal[cal.searchsorted(pd.Timestamp('2011-03-15'))]                         # PERMNO 20008: P2 return, no row the session before
        rows = []
        for j, p in enumerate(perm):
            r = 0.0002 * (j % 5) + m + rng.normal(0, 0.012, len(cal))
            prc = 30 * np.cumprod(1 + r)
            f = pd.DataFrame(dict(permno=p, dlycaldt=cal, dlyprc=prc, dlyret=r, dlyretx=r, dlydelflg='N', tradingstatusflg='A', dlyretmissflg='NA',
                                  dlyretdurflg='D1', dlyprcflg='TR', dlyprevdt=np.r_[np.datetime64('NaT'), cal.values[:-1]], dlyorddivamt=0.0,
                                  dlynonorddivamt=0.0, dlyfacprc=1.0, dlydistretflg='NO', dlycap=prc * 1e6 * (1 + j), dlyvol=1e6))
            if p == 20006:
                f = f[f.dlycaldt <= D].copy()
                f.loc[f.dlycaldt.eq(D), ['dlyret', 'dlyretx', 'dlyretmissflg', 'dlydelflg', 'tradingstatusflg', 'dlyretdurflg']] = [np.nan, np.nan, 'DG', 'Y', 'D', 'DD']
            if p == 20008:
                i = cal.get_loc(G)
                two = (1 + f.dlyret.iloc[i - 1]) * (1 + f.dlyret.iloc[i]) - 1
                f.loc[f.dlycaldt.eq(G), ['dlyret', 'dlyretx', 'dlyretdurflg', 'dlyprevdt']] = [two, two, 'P2', cal[i - 2]]
                f = f[f.dlycaldt.ne(cal[i - 1])]
            rows.append(f)
        prices = pd.concat(rows, ignore_index=True)
        members = pd.DataFrame(dict(permno=perm, mbrstartdt=pd.Timestamp('2000-01-01'), mbrenddt=pd.Timestamp('2030-12-31')))
        data = dict(members=members, prices=prices.drop(columns=['dlycap', 'dlyvol']),
                    dl=pd.DataFrame(dict(permno=[20006], delistingdt=[D], deldlydt=[D], delret=[np.nan], delretmisstype=['DG'], delnextdt=[pd.NaT], delamtdt=[pd.NaT])),
                    bench=pd.DataFrame(dict(datadate=cal, prccddiv=100 * np.cumprod(1 + m))), caps=prices[['permno', 'dlycaldt', 'dlycap', 'dlyprc', 'dlyvol']],
                    factors=pd.DataFrame(dict(date=cal, mktrf=m - 0.0001, smb=rng.normal(0, .005, len(cal)), hml=rng.normal(0, .005, len(cal)),
                                              umd=rng.normal(0, .005, len(cal)), rf=0.0001)),
                    legacy=pd.DataFrame(dict(permno=[20006], dlstdt=[D], dlstcd=[552], dlret=[np.nan])),
                    secinfo=pd.DataFrame(dict(permno=perm, secinfostartdt=pd.Timestamp('2000-01-01'), secinfoenddt=pd.Timestamp('2030-12-31'), primaryexch='N',
                                              siccd=[1000 + 100 * (j % 6) + j for j in range(N)])),
                    ccm=None, gics=None, mtum=None, gaps=[], query_stats=[], schema=pd.DataFrame())
        card = dict(exp_id='T', driver='px_v11', scope='test', decision=True,
                    period=dict(start='2010-01-01', end='2011-12-30', first_formation='2009-12-31', data_warm='2006-12-01'),
                    subperiods=[['2010_2010', '2010-01-01', '2010-12-31'], ['2011_2011', '2011-01-01', '2011-12-30']],
                    variants={'T-121-0.5': dict(signal='mom_12_1', k=0.5), 'T-121-1.0': dict(signal='mom_12_1', k=1.0), 'R-A-0.5': dict(signal='ram', k=0.5),
                              'R-B-1.0': dict(signal='ram_ind', k=1.0), 'FROZEN-RULE': dict(rule='frozen', first_formation='2008-12-31')})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'config').mkdir()
            (root / 'config/settings.json').write_text(json.dumps(dict(wrds_user='x', missing_returns=dict(max_stale_sessions=10))))
            out = root / 'out'
            out.mkdir()
            with mock.patch.object(pv, 'ROOT', root), mock.patch.object(pv, 'load_data', return_value=data):
                res, notes = pv.run_step(card, out, {})
                pv.write_report(out, card, notes, dict(files_checked=1, unchanged=True), dict(commit='0' * 40, dirty=False))
            st = pd.read_csv(out / 'run_status.csv').set_index(['variant', 'scenario']).status
            self.assertEqual(st[('T-121-0.5', 'strict')], 'strict_incomplete')
            self.assertEqual(st[('T-121-0.5', 'judgment')], 'judgment_complete')
            self.assertIn(('T-121-0.5', 'judgment_m100'), st.index)                    # a 500-599 haircut was used
            ev = pd.read_csv(out / 'judgment_events.csv')
            self.assertEqual(set(ev.kind), {'judgment_delisting', 'judgment_spread_multiperiod'})
            self.assertTrue((ev[ev.kind.eq('judgment_delisting')].value_used.isin([-0.30, -1.0])).all())
            dec = json.loads((out / 'decisions.json').read_text())
            self.assertIn(dec['px001']['overall'], ('通过', '未通过', '不可判定'))
            self.assertEqual(dec['px002']['variants']['R-A-1.0']['result'], '不可判定')     # not part of this run
            ind = pd.read_csv(out / 'industry_scheme_by_formation.csv')
            self.assertEqual(set(ind.scheme), {'SIC'})
            self.assertIn('主表', (out / 'px_v11_report.md').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
