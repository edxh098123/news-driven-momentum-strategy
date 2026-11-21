"""Incremental tests for field-specific evidence and real-feature prerequisites."""
import unittest
import numpy as np
import pandas as pd
from data.news.pit import assess_row,attach_pit,sec_availability,project_tier,fields_asof
from data.news.timestamps import MarketClock
from data.news.sources import profiles
from data.news.adapters import WRDSAdapter,enrich_related
from data.news.mapping import map_events,LINK_COLUMNS
from data.news.features import observed_price_context,event_candidates,to_company_date_panel,category_features
from data.news.pipeline import NewsPipeline


class FieldPITTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.clock=MarketClock('2021-06-01','2023-02-15');cls.cut=pd.Timestamp('2023-01-31T23:59:59Z')

    def row(self,source='ravenpack',raw=None):
        return dict(source=source,raw_fields=raw or {'timestamp_utc':'2023-01-03 14:00:00'},
          source_record_id='r1',source_entity_id='company1',mapping_status='successful_unique_mapping',
          mapping_classification='successful_unique_mapping',historical_mapping_evidence={'official_interval':True,'unique':True,'known_at_proven':False})

    def test_receipt_does_not_certify_analytics_or_text(self):
        r=assess_row(self.row(),self.clock,self.cut)
        self.assertEqual(r['field_pit']['event_metadata']['level'],'CONSERVATIVE')
        self.assertEqual(r['field_pit']['vendor_receipt_clock']['level'],'STRICT')
        self.assertEqual(r['field_pit']['sentiment_raw']['level'],'EXPLORATORY')
        self.assertEqual(r['field_pit']['semantic_text']['level'],'EXPLORATORY')
        self.assertEqual(r['pit_evidence_level'],'CONSERVATIVE')
        self.assertTrue(pd.isna(r['publication_time']))

    def test_macro_no_security_is_not_mapping_failure(self):
        row=self.row('ravenpack_macro');row['mapping_classification']='macro_no_permno_required'
        r=assess_row(row,self.clock,self.cut);self.assertEqual(r['pit_evidence_level'],'CONSERVATIVE')
        self.assertFalse(r['pit_conditions']['historical_mapping_not_strict'])

    def test_ciq_backfilled_old_announcement_uses_entry(self):
        raw=dict(announceddateutc='2003-01-01',entereddateutc='2023-01-03 16:00',lastmodifieddateutc='2026-01-01',speffectivedate='2023-01-03 22:00',sptodate='2023-07-01')
        r=assess_row(self.row('ciq_keydev',raw),self.clock,self.cut)
        self.assertGreaterEqual(r['trading_usable_time'],pd.Timestamp('2023-01-04T14:30Z'))
        self.assertEqual(r['pit_evidence_level'],'CONSERVATIVE')
        self.assertTrue(r['pit_conditions']['current_text_modified_after_cutoff'])
        self.assertTrue(pd.isna(r['field_pit']['semantic_text']['usable_at']))
        self.assertTrue(r['pit_conditions']['sp_validity_semantics_unverified'])

    def test_sec_late_regular_and_form4_have_different_disclosure_days(self):
        raw=dict(secadate='2023-01-06',secatime='20:00:00',form='10-K')
        a,b,day,_=sec_availability(raw,self.clock)
        self.assertEqual(a,pd.Timestamp('2023-01-07T01:00Z'));self.assertEqual(day,'2023-01-09')
        self.assertEqual(b,pd.Timestamp('2023-01-10T14:30Z'))
        _,c,day,_=sec_availability({**raw,'form':'4'},self.clock)
        self.assertEqual(day,'2023-01-06');self.assertEqual(c,pd.Timestamp('2023-01-09T14:30Z'))

    def test_sec_calendar_is_federal_not_only_exchange(self):
        raw=dict(secadate='2023-01-13',secatime='20:00:00',form='10-Q')
        _,time,day,_=sec_availability(raw,self.clock)
        self.assertEqual(day,'2023-01-17');self.assertEqual(time,pd.Timestamp('2023-01-18T14:30Z'))

    def test_sec_dst_and_report_period_not_public_time(self):
        clock=MarketClock('2023-03-01','2023-03-30')
        a,_,_,_=sec_availability(dict(secadate='2023-03-13',secatime='15:00:00',rdate='2022-12-31',form='8-K'),clock)
        self.assertEqual(a,pd.Timestamp('2023-03-13T19:00Z'))

    def test_ibes_review_is_not_revision_or_unit_proof(self):
        spec=next(s for s in profiles() if s.source=='ibes')
        self.assertEqual(spec.fields['review_date_raw'],'revdats');self.assertNotIn('revision_date_raw',spec.fields)
        r=assess_row(self.row('ibes',{'actdats':'2023-01-03','acttims':'14:00','revdats':'2026-01-01'}),self.clock,self.cut)
        self.assertTrue(pd.isna(r['vendor_received_or_entered_time']))
        self.assertEqual(r['pit_evidence_level'],'CONSERVATIVE')
        self.assertEqual(r['field_pit']['structured_numeric']['level'],'EXPLORATORY')

    def test_transcript_unknown_text_does_not_delete_metadata(self):
        r=assess_row(self.row('ciq_transcripts',{'transcriptcreationdate_utc':'2023-01-03','transcriptcreationtime_utc':'18:00:00'}),self.clock,self.cut)
        self.assertEqual(r['field_pit']['event_metadata']['level'],'CONSERVATIVE')
        self.assertEqual(r['field_pit']['semantic_text']['level'],'EXPLORATORY')
        self.assertEqual(r['pit_evidence_level'],'CONSERVATIVE')

    def test_ambiguous_mapping_not_first_link(self):
        spec=next(s for s in profiles() if s.source=='ravenpack');raw=pd.DataFrame([{'rp_story_id':'story','rp_entity_id':'company1','timestamp_utc':'2023-01-03 14:00'}])
        e=WRDSAdapter(None,spec).normalize(raw)
        links=pd.DataFrame([['ravenpack','company1',p,'2020-01-01','2025-01-01',None,'unresolved','official history'] for p in (1,2)],columns=LINK_COLUMNS)
        mapped=map_events(e,links);self.assertEqual(set(mapped.permno),{1,2});self.assertTrue(mapped.mapping_classification.eq('ambiguous_mapping').all())

    def test_source_specific_pipeline_builds_real_metadata_panel(self):
        spec=next(s for s in profiles() if s.source=='ravenpack')
        e=WRDSAdapter(None,spec).normalize(pd.DataFrame([{'rp_story_id':'story','rp_entity_id':'company1','timestamp_utc':'2023-01-03 14:00','headline':'Unknown-version forecast 99','event_sentiment_score':80}]))
        links=pd.DataFrame([['ravenpack','company1',1,'2020-01-01','2025-01-01',None,'unresolved','official history']],columns=LINK_COLUMNS)
        result=NewsPipeline(self.clock).run(e,links,self.cut)
        self.assertEqual(len(result.views['conservative_events']),1);self.assertTrue(result.views['conservative_events'].headline.isna().all())
        self.assertEqual(result.views['event_level'].observed_analytics_feature_count.iloc[0],1)
        self.assertTrue(result.views['event_level'].numerical_branch_available.iloc[0])
        base=pd.DataFrame({'permno':[1,2],'date':pd.to_datetime(['2023-01-03']*2)})
        p=to_company_date_panel(base,result.views['event_level'],self.clock,['ravenpack'])
        actual=p[p.has_actual_news_features];self.assertEqual(len(actual),1);self.assertEqual(actual.iloc[0].pit_evidence_level,'CONSERVATIVE')
        self.assertTrue(p.sentiment_raw_mean.isna().all());self.assertFalse(p.news_state.eq('no_identified_news').any())
        snapshot=fields_asof(result.views['event_level'],self.cut,'CONSERVATIVE')
        self.assertEqual(len(snapshot),1);self.assertTrue(snapshot.headline.isna().all())
        self.assertEqual(len(fields_asof(result.views['event_level'],self.cut,'CONSERVATIVE','semantic_text')),0)

    def test_metadata_without_text_is_not_counted_as_semantic_success(self):
        spec=next(s for s in profiles() if s.source=='sec_insiders')
        e=WRDSAdapter(None,spec).normalize(pd.DataFrame([dict(accession='acc',issuercik='company1',fdate='2023-01-03',secadate='2023-01-03',secatime='15:00:00',documenttype='4')]))
        links=pd.DataFrame([['sec_insiders','company1',1,'2020-01-01','2025-01-01',None,'unresolved','official history']],columns=LINK_COLUMNS)
        result=NewsPipeline(self.clock).run(e,links,self.cut)
        base=pd.DataFrame({'permno':[1],'date':pd.to_datetime(['2023-01-04'])})
        p=to_company_date_panel(base,result.views['event_level'],self.clock,['sec_insiders']);actual=p[p.has_actual_news_features]
        self.assertEqual(len(actual),1);self.assertEqual(actual.semantic_event_count.iloc[0],0);self.assertEqual(actual.numerical_event_count.iloc[0],0)
        self.assertGreater(len(category_features(result.views['event_level'])),0)

    def test_form4_counts_do_not_invent_share_class_sums(self):
        class Fake:
            def query(self,sql,params):
                if 'pg_attribute' in sql:return pd.DataFrame({'column_name':['accession','order','index','transactiondate','transactioncode','transactionacquireddisposedcode','transactionshares','transactionpricepershare']})
                return pd.DataFrame({'accession':['acc','acc'],'order':[1,2],'index':['a','b'],'transactiondate':['2023-01-03']*2,
                    'transactioncode':['P','S'],'transactionacquireddisposedcode':['A','D'],'transactionshares':[10.,np.nan],'transactionpricepershare':[1.,2.]})
        spec=next(s for s in profiles() if s.source=='sec_insiders')
        n=WRDSAdapter(None,spec).normalize(pd.DataFrame([dict(accession='acc',issuercik='company1',fdate='2023-01-03',secadate='2023-01-03',secatime='15:00:00',documenttype='4')]))
        e,_=enrich_related(Fake(),'sec_insiders',n)
        self.assertEqual(e.structured_numeric.iloc[0]['market_transaction_count'],2)
        self.assertIsNone(e.structured_numeric.iloc[0]['net_market_acquired_shares'])

    def test_future_perturbations_do_not_change_price_context(self):
        dates=self.clock.sessions[(self.clock.sessions>='2021-07-01')&(self.clock.sessions<='2023-01-31')]
        rng=np.random.default_rng(6);r=rng.normal(.0002,.01,len(dates))
        p=pd.DataFrame(dict(permno=1,dlycaldt=dates,dlyret=r,dlyvol=rng.integers(100,1000,len(dates)),dlyretdurflg='D1'))
        a=observed_price_context(p,calendar=dates);p2=p.copy();p2.loc[p2.dlycaldt>'2023-01-06','dlyret']=.9
        b=observed_price_context(p2,calendar=dates);pd.testing.assert_frame_equal(a[a.dlycaldt<='2023-01-06'],b[b.dlycaldt<='2023-01-06'])
        self.assertTrue(a.loc[a.dlycaldt>='2023-01-03','feat_price_rolling_vol252'].notna().all())
        self.assertTrue(a.loc[a.dlycaldt>='2023-01-03','feat_price_total_return_ma252'].notna().all())

    def test_pending_and_multiperiod_do_not_create_fake_daily_price_features(self):
        dates=pd.bdate_range('2022-01-01',periods=40);p=pd.DataFrame(dict(permno=1,dlycaldt=dates,dlyret=.01,dlyvol=100,dlyretdurflg='D1'))
        p.loc[20,'dlyret']=np.nan;p.loc[21,'dlyretdurflg']='P1'
        a=observed_price_context(p,calendar=dates)
        self.assertTrue(a.loc[[20,21],'feat_price_observed_return'].isna().all())
        self.assertTrue(a.loc[22,'feat_price_total_return_ma20']!=a.loc[22,'feat_price_total_return_ma20'])

if __name__=='__main__':unittest.main()
