"""Offline tests for News Impact v1.1 Stage A (synthetic inputs, no credentials)."""
import tempfile
import unittest
from pathlib import Path
import numpy as np
import pandas as pd
from data.news.timestamps import MarketClock
from data.news import macro_calendar as mc
from method import news_impact_events as ev
from method import news_impact_governance as gov

CLOCK = MarketClock('2015-01-01', '2026-03-31')
T = pd.Timestamp


def links(source, entity, permno, start='2010-01-01', end='2030-01-01'):
    return pd.DataFrame(dict(source=[source], source_entity_id=[entity], permno=[permno],
                             valid_from=[T(start)], valid_to=[T(end)]))


class TimingTests(unittest.TestCase):
    def day0(self, date, time):
        t = ev.announcement_timing([T(date)], [time], CLOCK)
        f = ev.attach_decision_times(t, CLOCK)
        return f.iloc[0]

    def test_bmo_intraday_amc_unknown(self):
        self.assertEqual(self.day0('2023-05-02', '07:00:00').day0, T('2023-05-02'))
        self.assertEqual(self.day0('2023-05-02', '07:00:00').timing, 'BMO')
        self.assertEqual(self.day0('2023-05-02', '11:00:00').timing, 'intraday')
        self.assertEqual(self.day0('2023-05-02', '11:00:00').day0, T('2023-05-02'))
        amc = self.day0('2023-05-02', '16:05:00')
        self.assertEqual((amc.timing, amc.day0), ('AMC', T('2023-05-03')))
        for unknown in (None, '00:00:00', np.nan):
            u = self.day0('2023-05-02', unknown)
            self.assertEqual((u.timing, u.day0), ('unknown', T('2023-05-02')))
        # Unknown time on a Saturday rolls to the next session.
        self.assertEqual(self.day0('2023-05-06', None).day0, T('2023-05-08'))

    def test_exact_close_is_next_session(self):
        self.assertEqual(self.day0('2023-05-02', '16:00:00').day0, T('2023-05-03'))

    def test_early_close_and_dst(self):
        # 2023-11-24 closes at 13:00 ET: a 13:30 release is after the close.
        r = self.day0('2023-11-24', '13:30:00')
        self.assertEqual((r.timing, r.day0), ('AMC', T('2023-11-27')))
        # DST began 2023-03-12: 09:00 EDT is 13:00 UTC and still pre-market.
        r = self.day0('2023-03-13', '09:00:00')
        self.assertEqual(pd.Timestamp(r.announce_ts_utc), T('2023-03-13 13:00', tz='UTC'))
        self.assertEqual(r.timing, 'BMO')
        r = self.day0('2023-01-13', '09:00:00')
        self.assertEqual(pd.Timestamp(r.announce_ts_utc), T('2023-01-13 14:00', tz='UTC'))

    def test_tau_and_execution_skip_holidays(self):
        r = self.day0('2023-07-03', '07:00:00')
        self.assertEqual((r.day0, r.tau_date, r.exec_date), (T('2023-07-03'), T('2023-07-05'), T('2023-07-06')))
        self.assertEqual(pd.Timestamp(r.tau_close_utc), T('2023-07-05 20:00', tz='UTC'))


class EightKTests(unittest.TestCase):
    item_list = pd.DataFrame(dict(nitem=['1.01', '2.02', '5.02', '7.01', '9.01', '12'], item=['a'] * 6))

    def items(self, rows):
        return pd.DataFrame(rows, columns=['fdate', 'accession', 'form', 'rdate', 'secadate', 'secatime', 'cik', 'nitem', 'item']).assign(
            fdate=lambda d: pd.to_datetime(d.fdate))

    def test_item_parse(self):
        x = ev.parse_items(self.items([('2023-01-03', 'a', '8-K', None, '2023-01-03', '07:00:00', '1', n, '') for n in
                                       ('2.02', '12', '9.01', '2.2', None)]), self.item_list)
        self.assertEqual(list(x.item_parse_ok), [True, False, True, False, False])

    def test_day0_rule_with_conservative_bound(self):
        rows = [('2023-05-02', 'bmo', '8-K', None, '2023-05-02', '07:00:00', '1', '2.02', ''),
                # Columbus Day: NYSE open, SEC closed -> bound pushes day0 to the next session.
                ('2023-10-09', 'holiday', '8-K', None, '2023-10-09', '10:00:00', '1', '5.02', ''),
                ('2023-05-02', 'late', '8-K', None, '2023-05-02', '18:00:00', '1', '8.01', ''),
                ('2023-05-02', 'missing', '8-K', None, None, None, '1', '8.01', '')]
        f, _ = ev.build_8k_filings(self.items(rows), links('sec', '1', 10), self.item_list, CLOCK, '2015-01-01', '2025-12-31')
        f = f.set_index('accession')
        self.assertEqual(f.loc['bmo'].day0, T('2023-05-02'))
        self.assertFalse(f.loc['bmo'].day0_shifted_by_conservative_bound)
        self.assertEqual(f.loc['holiday'].day0, T('2023-10-10'))
        self.assertTrue(f.loc['holiday'].day0_shifted_by_conservative_bound)
        self.assertEqual(f.loc['late'].day0, T('2023-05-03'))
        self.assertTrue(pd.isna(f.loc['missing'].day0))
        dated = f[f.day0.notna()]
        self.assertTrue(dated.bound_le_tau.all())


class ClusterTests(unittest.TestCase):
    def test_cluster_rules(self):
        c1 = pd.DataFrame(dict(permno=[10], day0=[T('2023-05-03')], day0_idx=[0], c1_id=['c1'], timing=['AMC'],
                               announce_ts_utc=[T('2023-05-02 20:05', tz='UTC')]))
        acc = lambda t: T(t, tz='UTC')
        filings = pd.DataFrame(dict(
            permno=[10, 10, 10, 10, 10, 10, 20],
            day0=[T('2023-05-03'), T('2023-05-03'), T('2023-05-04'), T('2023-06-01'), T('2023-06-01'), T('2023-07-01'), T('2023-05-03')],
            day0_idx=[0] * 7, accession=['a202', 'a701', 'next202', 'x1', 'x2', 'amend', 'only901'],
            form=['8-K', '8-K', '8-K', '8-K', '8-K', '8-K/A', '8-K'],
            items_fixed=['2.02', '7.01', '2.02', '5.02', '1.01;8.01', '5.02', ''],
            timing=['AMC'] * 7, acceptance_ts_utc=[acc('2023-05-02 20:10')] * 7))
        out = ev.cluster_corporate(c1, filings).set_index(['permno', 'day0'])
        e = out.loc[(10, T('2023-05-03'))]
        self.assertEqual((e.event_kind, e.items_fixed, e.has_c1, e.n_8k), ('earnings', '2.02;7.01', True, 2))
        # No cross-day merge: an Item 2.02 one session later is its own earnings cluster.
        self.assertEqual(out.loc[(10, T('2023-05-04'))].event_kind, 'earnings')
        self.assertFalse(out.loc[(10, T('2023-05-04'))].has_c1)
        o = out.loc[(10, T('2023-06-01'))]
        self.assertEqual((o.event_kind, o.items_fixed, o.profile_group), ('8k_other', '1.01;5.02;8.01', 'other'))
        self.assertNotIn((10, T('2023-07-01')), out.index)  # 8-K/A excluded
        self.assertNotIn((20, T('2023-05-03')), out.index)  # no fixed-list item
        self.assertEqual(len(out), 3)


class ConsensusTests(unittest.TestCase):
    def setUp(self):
        t = ev.announcement_timing([T('2023-05-02')], ['16:05:00'], CLOCK)
        c1 = pd.DataFrame(dict(c1_id=['e'], ticker=['ABC'], permno=[10], pends=[T('2023-03-31')], anndats=[T('2023-05-02')],
                               value=[1.10], curr_act=['USD'], actdats=[T('2023-05-02')]))
        c1 = ev.attach_decision_times(pd.concat([c1, t], axis=1), CLOCK)
        c1['actual_available_at'] = c1.actdats.map(lambda d: ev.next_open_after_day(d, CLOCK))
        self.c1 = c1
        rows = [  # analys, anndats, actdats, value, pdf, curr
            (1, '2023-03-01', '2023-03-01', 0.90, 'D', 'USD'), (1, '2023-04-20', '2023-04-20', 1.00, 'D', 'USD'),  # latest kept
            (2, '2023-04-25', '2023-04-25', 1.02, 'D', 'USD'),
            (3, '2023-04-26', '2023-04-26', 0.98, 'D', 'USD'),
            (4, '2023-05-02', '2023-05-02', 5.00, 'D', 'USD'),  # same day as actual: not strictly prior
            (5, '2023-04-10', '2023-05-03', 5.00, 'D', 'USD'),  # activated after actual
            (6, '2023-01-15', '2023-01-15', 5.00, 'D', 'USD'),  # older than 90 days
            (7, '2023-04-20', '2023-04-20', 5.00, 'D', 'CAD'),  # other currency
            (8, '2023-04-20', '2023-04-20', 5.00, 'P', 'USD'),  # minority basis
            (9, '2023-02-20', '2023-02-20', 5.00, 'D', 'USD'),  # before a share-factor change
        ]
        self.est = pd.DataFrame([dict(ticker='ABC', analys=a, estimator=1, fpi='6', measure='EPS', fpedats=T('2023-03-31'),
                                      anndats=T(d), anntims='09:00:00', actdats=T(ad), acttims='10:00:00', value=v, pdf=p,
                                      report_curr=c, curr=None, usfirm=1) for a, d, ad, v, p, c in rows])
        days = pd.bdate_range('2023-01-01', '2023-06-30')
        self.factors = pd.DataFrame(dict(permno=10, dlycaldt=days, dlyprc=-50.0,
                                         dlycumfacpr=np.where(days < T('2023-03-01'), 2.0, 1.0),
                                         dlycumfacshr=np.where(days < T('2023-03-01'), 2.0, 1.0)))

    def test_consensus_and_sue(self):
        out, rows = ev.consensus_sue(self.c1, self.est, self.factors, CLOCK)
        r = out.iloc[0]
        self.assertEqual(r.n_estimates, 3)
        self.assertAlmostEqual(r.consensus_median, 1.00)
        self.assertEqual(r.sue_status, 'computed')
        self.assertAlmostEqual(r.sue_eps, (1.10 - 1.00) / 50.0)
        self.assertTrue(r.sue_available_by_tau)
        self.assertAlmostEqual(r.sue_eps_pit, r.sue_eps)
        self.assertEqual(rows['currency_mismatch_rows'], 1)

    def test_nullable_wrds_dtypes(self):
        from data.news.impact_sources import plain
        est = self.est.astype({'analys': 'Float64', 'estimator': 'Float64', 'value': 'Float64', 'pdf': 'string',
                               'report_curr': 'string', 'ticker': 'string', 'usfirm': 'Int64'})
        fac = self.factors.astype({'permno': 'Int64', 'dlyprc': 'Float64', 'dlycumfacpr': 'Float64', 'dlycumfacshr': 'Float64'})
        out, _ = ev.consensus_sue(self.c1, plain(est), plain(fac), CLOCK)
        self.assertAlmostEqual(out.iloc[0].sue_eps, (1.10 - 1.00) / 50.0)
        p = plain(pd.DataFrame(dict(a=pd.array([1, None], dtype='Int64'), b=pd.array(['x', None], dtype='string'))))
        self.assertTrue(np.isnan(p.a.iloc[1]))
        self.assertIsNone(p.b.iloc[1])

    def test_late_actual_activation_masks_pit_value(self):
        c1 = self.c1.copy()
        c1['actual_available_at'] = ev.next_open_after_day(T('2023-05-10'), CLOCK)
        out, _ = ev.consensus_sue(c1, self.est, self.factors, CLOCK)
        self.assertEqual(out.iloc[0].sue_status, 'computed')
        self.assertFalse(out.iloc[0].sue_available_by_tau)
        self.assertTrue(np.isnan(out.iloc[0].sue_eps_pit))

    def test_price_factor_change_is_missing(self):
        f = self.factors.copy()
        f.loc[f.dlycaldt >= T('2023-05-01'), 'dlycumfacpr'] = 0.5
        out, _ = ev.consensus_sue(self.c1, self.est, f, CLOCK)
        self.assertTrue(np.isnan(out.iloc[0].sue_eps))
        self.assertEqual(out.iloc[0].sue_status, 'price_factor_change_between_price_date_and_announcement')

    def test_non_usd_actual_is_missing(self):
        c1 = self.c1.assign(curr_act='CAD')
        est = self.est.assign(report_curr='CAD')
        out, _ = ev.consensus_sue(c1, est, self.factors, CLOCK)
        self.assertEqual(out.iloc[0].sue_status, 'actual_not_usd_price_usd')


class RdqTests(unittest.TestCase):
    def test_session_distance(self):
        c1 = pd.DataFrame(dict(c1_id=['a', 'b', 'c'], permno=[1, 1, 2], pends=[T('2023-03-31'), T('2023-06-30'), T('2023-03-31')],
                               anndats=[T('2023-04-28'), T('2023-07-28'), T('2023-04-28')]))
        ccm = pd.DataFrame(dict(permno=[1], gvkey=['001'], linkdt=[T('2000-01-01')], linkenddt=[T('2262-01-01')]))
        fundq = pd.DataFrame(dict(gvkey=['001', '001'], datadate=[T('2023-03-31'), T('2023-06-30')],
                                  rdq=[T('2023-05-01'), T('2023-08-03')], fyearq=[2023, 2023], fqtr=[1, 2]))
        out = ev.rdq_agreement(c1, ccm, fundq, CLOCK).set_index('c1_id')
        self.assertEqual(out.loc['a'].rdq_status, 'agree_within_1_session')  # Fri -> Mon is one session
        self.assertEqual(out.loc['b'].rdq_status, 'disagree')
        self.assertEqual(out.loc['c'].rdq_status, 'no_gvkey_link')


class MacroCalendarTests(unittest.TestCase):
    CURRENT = ('<h4><a>2024 FOMC Meetings</a></h4><div class="row fomc-meeting" "><div class="fomc-meeting__month x"><strong>January</strong></div>'
               '<div class="fomc-meeting__date x">30-31</div><a href="/newsevents/pressreleases/monetary20240131a.htm">HTML</a>'
               '<a href="/monetarypolicy/fomcpresconf20240131.htm">Press Conference</a></div>'
               '<div class="fomc-meeting--shaded row fomc-meeting" "><div class="fomc-meeting__month x"><strong>March</strong></div>'
               '<div class="fomc-meeting__date x">19-20*</div><a href="/newsevents/pressreleases/monetary20240320a.htm">HTML</a></div>'
               '<div class="row fomc-meeting" "><div class="fomc-meeting__month x"><strong>August</strong></div>'
               '<div class="fomc-meeting__date x">22 (notation vote)</div></div>')
    HISTORICAL = ('<h5 class="panel-heading">March 15 (unscheduled) Meeting - 2020</h5><a href="/newsevents/pressreleases/monetary20200315a.htm">S</a>'
                  '<h5 class="panel-heading panel-heading--shaded">March 17-18 (cancelled) Meeting - 2020</h5><p>none</p>'
                  '<h5 class="panel-heading">June 9-10 Meeting - 2020</h5><a href="/newsevents/pressreleases/monetary20200610a.htm">S</a>'
                  '<a href="/monetarypolicy/files/FOMC20200610SEPcompilation.pdf">SEP</a>')

    def test_parsers(self):
        c = mc.parse_current_calendar(self.CURRENT)
        self.assertEqual(list(c.statement_dates), ['20240131', '20240320', ''])
        self.assertEqual(list(c.has_sep), [False, True, False])
        self.assertEqual(list(c.scheduled), [True, True, False])
        self.assertEqual(list(c.has_press_conference), [True, False, False])
        h = mc.parse_historical_calendar(self.HISTORICAL, 2020)
        self.assertEqual(list(h.scheduled), [False, True, True])
        self.assertEqual(list(h.cancelled), [False, True, False])
        self.assertEqual(list(h.has_sep), [False, False, True])
        page = mc.parse_statement_page('<p class="article__time">December 13, 2023</p><p class="releaseTime">For release at 2:00 p.m. EST <ul>')
        self.assertEqual((page['page_date'], page['stated_time_et']), (T('2023-12-13'), '14:00'))
        self.assertIsNone(mc.parse_statement_page('<p class="releaseTime">For immediate release <ul>')['stated_time_et'])

    def fake_alfred(self, release, ref):
        def fetch(url):
            date = T(url.split('vintage_date=')[1])
            last = pd.Period(ref, 'M') if date >= T(release) else pd.Period(ref, 'M') - 1
            months = pd.period_range('2024-01', last, freq='M')
            return 200, 'observation_date,PAYEMS\n' + '\n'.join(f'{m.start_time.date()},1' for m in months)
        return fetch

    def test_employment_verification_and_build(self):
        ok = mc.verify_employment_release('2024-11', '2024-12-06', self.fake_alfred('2024-12-06', '2024-11'))
        self.assertEqual(ok['verification_status'], 'verified_alfred_vintage')
        wrong = mc.verify_employment_release('2024-11', '2024-12-05', self.fake_alfred('2024-12-06', '2024-11'))
        self.assertEqual(wrong['verification_status'], 'not_verified')
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'links.csv'
            p.write_text('reference_month,archive_href,bls_archive_status,transcription_source,transcribed_on\n'
                         '2024-11,https://www.bls.gov/news.release/archives/empsit_12062024.htm,listed,x,2026\n'
                         '2024-10,,not_published,x,2026\n')
            e = mc.build_employment(p, '2015-01-01', '2025-12-31', self.fake_alfred('2024-12-06', '2024-11'))
            self.assertEqual(list(e.verification_status), ['verified_alfred_vintage', 'not_published_per_bls_archive'])

    def test_macro_day0_good_friday(self):
        cal = pd.DataFrame(dict(event_code=['M2', 'M1', 'M1'], release_date=['2021-04-02', '2021-03-17', '2020-03-15'],
                                release_time_et=['08:30', '14:00', '14:00'], scheduled=[True, True, False],
                                cancelled=[False, False, False],
                                verification_status=['verified_alfred_vintage', 'statement_page_date_matches_link',
                                                     'statement_page_date_matches_link']))
        m = ev.macro_events(cal, CLOCK, '2015-01-01', '2025-12-31').set_index('release_date')
        self.assertEqual(m.loc[T('2021-04-02')].day0, T('2021-04-05'))  # NYSE closed on Good Friday
        self.assertEqual(m.loc[T('2021-03-17')].day0, T('2021-03-17'))
        self.assertFalse(m.loc[T('2020-03-15')].v1_included)  # unscheduled meetings excluded


class GovernanceTests(unittest.TestCase):
    def test_registry_append_only_and_hash_compare(self):
        with tempfile.TemporaryDirectory() as d:
            reg = Path(d) / 'registry.jsonl'
            gov.append_registry(reg, dict(exp_id='a', trials_in_run=0))
            first = reg.read_text()
            gov.append_registry(reg, dict(exp_id='b', trials_in_run=3))
            self.assertTrue(reg.read_text().startswith(first))
            self.assertEqual(gov.cumulative_trials(reg), 3)
            f = Path(d) / 'x.txt'
            f.write_text('1')
            before = gov.protected_hashes(d, ('x.txt',))
            f.write_text('2')
            self.assertEqual(gov.compare_hashes(before, gov.protected_hashes(d, ('x.txt',)))['changed'], ['x.txt'])


if __name__ == '__main__':
    unittest.main()
