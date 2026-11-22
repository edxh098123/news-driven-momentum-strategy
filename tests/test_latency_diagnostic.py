"""Offline tests for the Latency Diagnostic (synthetic data, no credentials)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
import numpy as np
import pandas as pd
from method import latency_diagnostic as lt


def rows(**kw):
    base = dict(dlyopen=100.0, dlyhigh=102.0, dlylow=98.0, dlyprc=101.0, dlyprcflg='TR', dlyret=0.012, valid=True, dlyfacprc=1.0,
                dlycumfacpr=1.0, prev_cumfacpr=1.0)
    base.update(kw)
    return pd.DataFrame([base])


class SplitTests(unittest.TestCase):
    def test_product_equals_one_plus_ret(self):
        rng = np.random.default_rng(0)
        n = 500
        o = rng.uniform(20, 200, n)
        c = o * (1 + rng.normal(0, .02, n))
        d = pd.DataFrame(dict(dlyopen=o, dlyhigh=np.maximum(o, c) * 1.01, dlylow=np.minimum(o, c) * .99, dlyprc=c, dlyprcflg='TR',
                              dlyret=rng.normal(0, .03, n), valid=True, dlyfacprc=1.0, dlycumfacpr=1.0, prev_cumfacpr=1.0))
        s = lt.split_returns(d)
        np.testing.assert_allclose((1 + s.r_ovn) * (1 + s.r_intra), 1 + d.dlyret, rtol=1e-12)
        np.testing.assert_allclose(s.r_intra, c / o - 1)

    def test_dividend_goes_to_overnight(self):
        s = lt.split_returns(rows(dlyopen=100.0, dlyprc=100.0, dlyret=0.01))
        self.assertAlmostEqual(s.r_intra.iloc[0], 0.0)
        self.assertAlmostEqual(s.r_ovn.iloc[0], 0.01)

    def test_open_filters(self):
        cases = {'open_missing_or_nonpositive': dict(dlyopen=np.nan), 'close_missing_or_nonpositive': dict(dlyprc=-101.0),
                 'close_not_trade_price': dict(dlyprcflg='BA'), 'open_outside_high_low': dict(dlyopen=103.0),
                 'return_not_single_session': dict(valid=False)}
        for reason, kw in cases.items():
            s = lt.split_returns(rows(**kw))
            self.assertEqual(s.excluded.iloc[0], reason, reason)
            self.assertTrue(np.isnan(s.r_intra.iloc[0]) and np.isnan(s.r_ovn.iloc[0]))
        s = lt.split_returns(rows(dlyopen=0.0, dlyprcflg='BA'))        # first rule in the registered order wins
        self.assertEqual(s.excluded.iloc[0], 'open_missing_or_nonpositive')
        self.assertEqual(lt.split_returns(rows()).excluded.iloc[0], '')

    def test_split_flag(self):
        self.assertTrue(lt.split_returns(rows(dlycumfacpr=2.0, prev_cumfacpr=1.0)).split_flag.iloc[0])
        self.assertTrue(lt.split_returns(rows(dlyfacprc=0.5)).split_flag.iloc[0])
        self.assertFalse(lt.split_returns(rows(prev_cumfacpr=np.nan)).split_flag.iloc[0])
        self.assertEqual(lt.split_returns(rows(dlycumfacpr=2.0)).excluded.iloc[0], '')   # flagged, not excluded

    def test_spy_split_same_rules(self):
        spy = pd.DataFrame(dict(dlyopen=[400.0, 401.0], dlyhigh=[405.0, 402.0], dlylow=[399.0, 398.0], dlyprc=[404.0, 399.0], dlyprcflg='TR',
                                dlyret=[0.0125, -0.0124], valid=[True, True], dlyfacprc=1.0, dlycumfacpr=1.0, prev_cumfacpr=1.0),
                           index=pd.to_datetime(['2020-01-02', '2020-01-03']))
        s = lt.split_returns(spy)
        self.assertAlmostEqual(s.r_intra.iloc[0], 404 / 400 - 1)
        np.testing.assert_allclose((1 + s.r_ovn) * (1 + s.r_intra), 1 + spy.dlyret)


class EntryTests(unittest.TestCase):
    def test_entry_offsets(self):
        self.assertEqual(lt.entry_offset('earnings', 'BMO'), 0)
        self.assertEqual(lt.entry_offset('earnings', 'AMC'), 0)
        self.assertIsNone(lt.entry_offset('earnings', 'intraday'))
        self.assertIsNone(lt.entry_offset('earnings', 'non_trading_day'))
        self.assertEqual(lt.entry_offset('8k_other', 'BMO'), 0)
        self.assertEqual(lt.entry_offset('8k_other', 'intraday'), 1)
        self.assertEqual(lt.entry_offset('8k_other', 'AMC'), 0)
        self.assertEqual(lt.entry_offset('8k_other', 'non_trading_day'), 0)

    def test_acceptance_time_rules_with_clock(self):
        from data.news.timestamps import MarketClock
        clock = MarketClock('2021-03-01', '2021-03-31')
        S, O = clock.sessions, clock.opens
        i = S.searchsorted(pd.Timestamp('2021-03-10'))
        ts = pd.Series(pd.to_datetime(['2021-03-10 13:00', '2021-03-10 15:00', '2021-03-10 21:30'], utc=True))  # 08:00, 10:00, 16:30 ET
        timing = ['BMO', 'intraday', 'AMC']
        day0 = [i, i, i + 1]                                     # R8: after-close filing -> next session
        entry = [d + lt.entry_offset('8k_other', t) for d, t in zip(day0, timing)]
        self.assertEqual([S[e].date().isoformat() for e in entry], ['2021-03-10', '2021-03-11', '2021-03-11'])
        self.assertTrue(lt.announced_before_open(ts, pd.Series(O[entry])).all())
        self.assertFalse(lt.announced_before_open(pd.Series(pd.to_datetime(['2021-03-10 15:00'], utc=True)), pd.Series(O[[i]]))[0])


class InferenceTests(unittest.TestCase):
    def test_clustered_mean_singletons_equal_iid(self):
        rng = np.random.default_rng(1)
        x = rng.normal(0.001, 0.01, 400)
        r = lt.clustered_mean(x, np.arange(400))
        self.assertAlmostEqual(r['se'], x.std(ddof=1) / np.sqrt(400), places=12)
        self.assertAlmostEqual(r['ci_low'], x.mean() - 1.96 * r['se'])

    def test_clustered_mean_widens_with_common_shocks(self):
        rng = np.random.default_rng(2)
        g = np.repeat(np.arange(50), 20)
        x = rng.normal(0, 0.01, 50)[g] + rng.normal(0, 0.002, 1000)
        self.assertGreater(lt.clustered_mean(x, g)['se'], 2 * lt.clustered_mean(x, np.arange(1000))['se'])

    def test_within_year_groups(self):
        v = pd.Series(np.r_[np.arange(10.0), np.arange(100.0, 110.0)])
        g = lt.within_year_groups(v, np.repeat([2016, 2017], 10), 5)
        self.assertEqual(g[:10].tolist(), g[10:].tolist())
        self.assertEqual(sorted(g.unique()), [1, 2, 3, 4, 5])

    def test_decision_rules(self):
        ids = ['C1|beta|D1|all=all|C1', 'C1|beta|D1|all=all|C5', 'C1|beta|D2|all=all|C1', 'C1|beta|D2|all=all|C5']
        rows_ = []
        for cid, (m, lo, hi) in zip(ids, [(0.001, -0.001, 0.003), (0.004, 0.002, 0.006), (-0.003, -0.005, -0.001), (0.0001, -0.002, 0.002)]):
            rows_.append(dict(id=cid, mean=m, ci_low=lo, ci_high=hi, p_bh=0.01))
            for p, sm in zip(('2016_2019', '2020_2021', '2022_2025'), (m, m, m)):
                rows_.append(dict(id=cid.replace('all=all', f'subperiod={p}'), mean=sm, ci_low=np.nan, ci_high=np.nan, p_bh=np.nan))
        d = lt.decision(pd.DataFrame(rows_), dict(cells=ids, cost=0.002))
        self.assertFalse(d['rule_A'])
        self.assertEqual(d['rule_B_cells'], [ids[1]])
        self.assertEqual(d['rule_C_cells'], [ids[2]])


class LT001IntegrationTests(unittest.TestCase):
    """The LT-001 driver end to end on synthetic panels (WRDS reads replaced), through the report."""

    def test_driver_on_synthetic_inputs(self):
        import yaml
        import experiments.latency_lt as drv
        from method import news_impact_features as nf
        from test_news_impact_features import make_panel, S, CLOCK
        p, news, i0 = make_panel(T=1700, start='2015-01-02', alpha=0.0)
        rng = np.random.default_rng(5)
        n = 600
        idx = np.sort(rng.integers(i0 + 300, i0 + 1650, n))
        kind = np.where(np.arange(n) % 2 == 0, 'earnings', '8k_other')
        timing = rng.choice(['BMO', 'AMC', 'intraday'], n, p=[.45, .45, .1])
        opens = CLOCK.opens
        ts = [opens[i] - pd.Timedelta(hours=2) if t == 'BMO' else (opens[i] - pd.Timedelta(hours=16) if t == 'AMC' else opens[i] + pd.Timedelta(hours=2))
              for i, t in zip(idx, timing)]
        corp = pd.DataFrame(dict(event_id=[f'e{k}' for k in range(n)], permno=rng.choice(p.permnos, n), idx=idx, event_kind=kind,
                                 profile_group=np.where(kind == 'earnings', 'C1', 'other'), day0_conflict=False,
                                 items_fixed=np.where(kind == 'earnings', '2.02', rng.choice(['8.01', '5.02;7.01', '1.01'], n)), timing=timing,
                                 timing_source=np.where(kind == 'earnings', 'IBES_anntims', 'SEC_acceptance'), first_announce_ts_utc=ts,
                                 sue_eps=np.where(kind == 'earnings', rng.normal(0, 0.01, n), np.nan), actual_available_at=opens[idx],
                                 consensus_std=0.05, price_m5=50.0, n_estimates=8, anndats=S[idx - 1]))
        macro = pd.DataFrame(dict(event_id=['m1'], event_code=['M1'], idx=[i0 + 500], day0=S[[i0 + 500]]))
        shocks = pd.DataFrame(dict(event_id=['m1'], event_code=['M1'], policy_shock_2y=[0.1], policy_shock_10y=[0.05], nfp_shock_mkt=[np.nan],
                                   nfp_surprise_data=np.nan))
        c1 = corp[corp.event_kind.eq('earnings')][['permno', 'anndats', 'actual_available_at', 'idx']]
        fp, lab, _ = nf.assemble_panels(corp, macro, c1, p, news, shocks, S, CLOCK.closes, subtract_alpha=False)
        # Synthetic CRSP open/close consistent with the panel returns; SPY from the panel market return.
        recs = []
        for j, q in enumerate(list(p.permnos) + [lt.SPY_PERMNO]):
            r = p.r[:, j] if q != lt.SPY_PERMNO else p.m
            close = 50 * np.cumprod(1 + r)
            intra = 0.4 * r
            op = close / (1 + intra)
            recs.append(pd.DataFrame(dict(permno=q, dlycaldt=p.calendar, dlyopen=op, dlyhigh=np.maximum(op, close) * 1.01, dlylow=np.minimum(op, close) * .99,
                                          dlyprc=close, dlyprcflg='TR', dlyret=r, dlyprevdt=np.r_[np.datetime64('NaT'), p.calendar.values[:-1]],
                                          dlyfacprc=1.0, dlycumfacpr=1.0)))
        oc = pd.concat(recs, ignore_index=True)
        root_real = Path(__file__).resolve().parents[1]
        card = yaml.safe_load((root_real / 'config/latency/LT-001.yaml').read_text())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for d in ('run_b', 'out', 'config/latency'):
                (root / d).mkdir(parents=True)
            fp.to_parquet(root / 'run_b/feature_panel.parquet')
            (root / 'config/settings.json').write_text('{"wrds_user": "x"}')
            tests = (root_real / card['prespecified_tests']).read_bytes()
            (root / card['prespecified_tests']).write_bytes(tests)
            (root / 'dc.yaml').write_text(f"calendar: {{clock_start: '{S[0].date()}', clock_end: '{S[-1].date()}'}}\nsample: {{crsp_end: '{p.calendar[-1].date()}'}}\n")
            card['inputs']['data_card'] = 'dc.yaml'
            with mock.patch.object(drv, 'ROOT', root), mock.patch.object(drv, 'verify_manifest', return_value=(root / 'run_b', {})), \
                 mock.patch.object(drv, 'DataAccess', return_value=mock.Mock(query_stats=[])), mock.patch.object(drv.src, 'CatalogReader', return_value=mock.Mock(audit=[])), \
                 mock.patch.object(drv.src, 'crsp_open_close', return_value=oc), \
                 mock.patch('experiments.news_impact_stage_b.read_market_inputs', return_value={}), \
                 mock.patch('experiments.news_impact_stage_b.build_daily_panel', return_value=(p, 0)):
                res, notes = drv.run(card, root / 'out', {})
                drv.write_report(root / 'out', card, notes, dict(files_checked=1, unchanged=True), dict(commit='0' * 40, dirty=False))
            cells = pd.read_csv(root / 'out/cells.csv')
            self.assertEqual(len(cells), 518)
            flow = json.loads((root / 'out/sample_flow.json').read_text())
            self.assertGreater(flow['C1']['entry_rows'], 100)
            self.assertEqual(flow['C1']['by_timing'].get('intraday', 0) > 0, True)
            seg = pd.read_parquet(root / 'out/event_segments_C1_beta.parquet')
            self.assertTrue(set(seg.timing.dropna()) <= {'BMO', 'AMC'})
            g = seg.dropna(subset=['S3', 'S4'])
            np.testing.assert_allclose(g.C1, g.S3 + g.S4)
            self.assertIn('判断规则', (root / 'out/latency_report.md').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
