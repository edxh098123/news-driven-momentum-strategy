"""Synthetic PIT and deterministic audit tests; no credentials or network required."""
import copy
import unittest
import numpy as np
import pandas as pd
from data.news.adapters import SourceSpec,WRDSAdapter,quoted
from data.news.model import normalize,get_history_asof
from data.news.timestamps import MarketClock
from data.news.mapping import map_events,cross_firm_edges,LINK_COLUMNS,official_entity_links,ravenpack_links
from data.news.pipeline import NewsPipeline
from data.news.cleaning import purify_text,layer_classification
from data.news.features import to_company_date_panel,numerical_surprise,observed_price_context,future_return_labels


class NewsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.clock=MarketClock('2022-12-20','2023-12-10')

    def events(self,rows=None,source='unit'):
        spec=SourceSpec(source,'s','t','known','id','entity',
            {'headline':'title','body_or_summary':'body','event_type':'type','sentiment_raw':'sentiment','actor':'entity'},
            {'vendor_available_at_utc':('known','UTC'),'updated_at_utc':('updated','UTC')},
            availability_verified=True,text_revision_verified=True)
        row=dict(id='e',entity='A',title='Company guidance',body='Revenue did not fall. Guidance is 10 million if demand holds.',
                 type='earnings',sentiment=np.nan,known='2023-01-03T14:00:00Z',updated='2023-01-03T14:00:00Z')
        return normalize(pd.DataFrame([row] if rows is None else [{**row,**r} for r in rows]),spec)

    def links(self):
        return pd.DataFrame([['unit','A',1,'2010-01-01','2025-12-31','2010-01-01T00:00Z','direct_subject','official history'],
                             ['unit','A',2,'2023-01-01','2025-12-31','2023-01-01T00:00Z','direct_subject','second share class']],columns=LINK_COLUMNS)

    def runpipe(self,events=None,links=None,asof='2023-01-06T23:00Z'):
        return NewsPipeline(self.clock).run(self.events() if events is None else events,self.links() if links is None else links,asof)

    def test_historical_rename_multi_security_no_current_ticker(self):
        x=map_events(self.events(),self.links());self.assertEqual(set(x.permno),{1,2});self.assertTrue(x.mapping_status.eq('mapped_pit').all())
        links=self.links();links.loc[0,'valid_to']='2022-12-31';x=map_events(self.events(),links);self.assertEqual(x.permno.tolist(),[2])

    def test_effective_interval_not_assumed_knowledge_date(self):
        links=self.links();links['link_known_at']=pd.NaT;x=self.runpipe(links=links)
        self.assertTrue(x.views['event_level'].mapping_status.eq('historical_interval_only').all());self.assertEqual(len(x.views['strict_events']),0)

    def test_dst_early_close_after_hours_and_weekend(self):
        a=self.clock.align(pd.Timestamp('2023-03-10T14:00Z'));b=self.clock.align(pd.Timestamp('2023-03-13T13:00Z'))
        self.assertEqual(a['session_label'],b['session_label']);self.assertEqual(a['session_label'],'pre_market')
        half=self.clock.align(pd.Timestamp('2023-11-24T18:01Z'));self.assertEqual(half['session_label'],'after_hours');self.assertEqual(str(half['signal_session'].date()),'2023-11-27')
        weekend=self.clock.align(pd.Timestamp('2023-11-25T15:00Z'));self.assertEqual(weekend['session_label'],'non_trading');self.assertEqual(str(weekend['earliest_execution_session'].date()),'2023-11-28')

    def test_at_close_is_conservatively_next_signal(self):
        x=self.clock.align(pd.Timestamp('2023-01-03T21:00Z'));self.assertEqual(str(x['signal_session'].date()),'2023-01-04')

    def test_technical_duplicate_only_removed_once_per_link(self):
        e=self.events();x=self.runpipe(pd.concat([e,e],ignore_index=True))
        self.assertEqual(len(x.views['stage1_entity_time']),4);self.assertEqual(len(x.views['event_level']),2);self.assertEqual(len(x.audit['technical_duplicates']),2)

    def test_reprint_and_substantive_update_retained(self):
        e=self.events([{},dict(updated='2023-01-04T14:00Z',known='2023-01-04T14:00Z'),
                       dict(body='Revenue did not fall. New order is 20 million.',updated='2023-01-05T14:00Z',known='2023-01-05T14:00Z')])
        x=self.runpipe(e);classes=set(x.views['event_level'].diffusion_class)
        self.assertIn('event_reprint',classes);self.assertIn('event_update',classes);self.assertEqual(len(x.views['information_diffusion_view']),6)

    def test_multi_company_and_cross_source_reprints(self):
        a=self.events();b=self.events([dict(entity='B')]);c=self.events(source='other')
        x=self.runpipe(pd.concat([a,b,c],ignore_index=True));self.assertTrue(x.views['event_level'].multi_entity_event.any())
        self.assertIn('event_reprint',x.views['event_level'].diffusion_class.tolist())

    def test_future_entity_and_text_cannot_change_past_features(self):
        initial=self.events();future=self.events([dict(entity='B',known='2023-02-01T14:00Z',updated='2023-02-01T14:00Z')])
        a=self.runpipe(initial).views['event_level'];b=self.runpipe(pd.concat([initial,future],ignore_index=True)).views['event_level']
        old=b[b.event_uid.isin(a.event_uid)].reset_index(drop=True)
        for col in ('multi_entity_event','history_1d_count','reprint_count','distinct_source_count','event_update_count'):
            self.assertEqual(a[col].tolist(),old[col].tolist())

    def test_revision_never_backfills_asof(self):
        e=self.events([{},dict(body='Future revised 99 million.',known='2023-02-01T14:00Z',updated='2023-02-01T14:00Z')])
        old=get_history_asof(e,pd.Timestamp('2023-01-06T22:00Z'));self.assertEqual(len(old),1);self.assertNotIn('99',old.iloc[0].body_or_summary)
        x=self.runpipe(e);self.assertEqual(x.views['strict_events'].event_uid.nunique(),1)

    def test_asof_versions_preserved_for_earlier_panel(self):
        e=self.events([{},dict(body='Revision 99 million',known='2023-01-05T14:00Z',updated='2023-01-05T14:00Z')]);x=self.runpipe(e)
        base=pd.DataFrame({'permno':[1,1],'date':pd.to_datetime(['2023-01-03','2023-01-05'])})
        panel=to_company_date_panel(base,x.views['event_level'],self.clock,['unit'])
        self.assertEqual(panel.news_count.tolist(),[1,1])

    def test_unknown_availability_quarantined_not_event_time(self):
        e=self.events([dict(known=None,updated=None)]);x=self.runpipe(e)
        self.assertEqual(len(x.views['strict_events']),0);self.assertIn('availability_unknown',x.views['excluded_records'].reason.tolist())

    def test_multilayer_raw_not_residualized(self):
        e=self.events([dict(title='Industry inflation and company earnings guidance')]);x=self.runpipe(e)
        layers=x.views['event_level'].iloc[0].information_layers;self.assertEqual(set(layers),{'Macro','Industry','Firm-Specific'})
        self.assertEqual(x.views['event_level'].iloc[0].sentiment_raw is None or pd.isna(x.views['event_level'].iloc[0].sentiment_raw),True)

    def test_unpublished_network_and_unknown_competitor_sign(self):
        e=self.runpipe().views['event_level'];edges=pd.DataFrame([dict(source_company='A',target_company='B',relationship_type='competitor',edge_valid_from='2020-01-01',edge_valid_to='2025-01-01',edge_known_at='2023-02-01T00:00Z',direction_sign=1,sign_basis=None)])
        x=cross_firm_edges(e,edges,pd.Timestamp('2023-01-06T23:00Z'));self.assertTrue(x.edge_status.eq('not_known_or_not_effective').all());self.assertTrue(x.direction_sign.eq('unknown').all())

    def test_text_preserves_negation_numbers_risk_and_guidance(self):
        raw='<p>We do not lower guidance: 10% if demand holds.</p>\nRisk factors: debt covenant.'
        semantic,spans=purify_text(raw);self.assertIn('not',semantic);self.assertIn('10%',semantic);self.assertIn('Risk factors',semantic);self.assertIn('if demand holds',semantic)
        condition='Debt < 10% and margin > 5% if demand does not fall.'
        self.assertEqual(purify_text(condition)[0],condition)
        self.assertEqual(raw[spans[0]['start']:spans[0]['end']],'<p>')

    def test_hybrid_channels_independently_missing(self):
        e=self.events([dict(body=None,title=None)]);e['structured_numeric']=[{'reported_eps':1.2}];x=self.runpipe(e)
        self.assertEqual(len(x.views['event_level']),2);self.assertTrue(x.views['event_level'].numerical_branch_available.all());self.assertFalse(x.views['event_level'].semantic_branch_available.any())
        y=self.runpipe();self.assertTrue(y.views['event_level'].semantic_branch_available.all());self.assertFalse(y.views['event_level'].numerical_branch_available.any())

    def test_no_news_unavailable_mapping_unknown_distinct(self):
        e=self.runpipe().views['event_level'];base=pd.DataFrame({'permno':[3,4,5],'date':pd.to_datetime(['2023-01-03']*3)})
        coverage=base.assign(source='unit',coverage_status=['covered','source_unavailable','mapping_unknown'])
        x=to_company_date_panel(base,e,self.clock,['unit'],coverage)
        self.assertEqual(len(x),3);self.assertEqual(x.news_state.tolist(),['no_identified_news','source_unavailable','mapping_unknown']);self.assertEqual(x.news_count.iloc[0],0);self.assertTrue(pd.isna(x.news_count.iloc[1]));self.assertTrue(x.sentiment_raw_mean.isna().all())

    def test_surprise_requires_prior_comparable_expectation(self):
        a=dict(value=1.2,currency='USD',unit='per_share',measure='EPS',period='2022Q4',share_basis='diluted',available_at='2023-01-05T14:00Z')
        b={**a,'value':1.,'available_at':'2023-01-04T14:00Z'};self.assertAlmostEqual(numerical_surprise(a,b)['surprise'],.2)
        self.assertTrue(pd.isna(numerical_surprise(a,{**b,'unit':None})['surprise']));self.assertTrue(pd.isna(numerical_surprise(a,{**b,'available_at':'2023-01-06T14:00Z'})['surprise']))

    def test_date_only_knowledge_does_not_become_utc_midnight(self):
        a=dict(value=1.2,currency='USD',unit='per_share',measure='EPS',period='Q4',share_basis='diluted',available_at='2023-01-05')
        b={**a,'value':1.,'available_at':'2023-01-04'};self.assertTrue(pd.isna(numerical_surprise(a,b)['surprise']))
        links=self.links();links['link_known_at']='2010-01-01';self.assertTrue(map_events(self.events(),links).mapping_status.eq('historical_interval_only').all())

    def test_crsp_missing_not_filled_labels_separate_and_causal(self):
        p=pd.DataFrame({'permno':[1]*25,'dlycaldt':pd.bdate_range('2023-01-02',periods=25),'dlyret':[.01]*25,'dlyretdurflg':['D1']*25,'dlyvol':range(25)})
        p.loc[22,'dlyret']=np.nan;p.loc[23,'dlyretdurflg']='P1';a=observed_price_context(p);self.assertTrue(pd.isna(a.loc[22,'observed_single_session_return']));self.assertTrue(pd.isna(a.loc[23,'observed_single_session_return']))
        p2=p.copy();p2.loc[24,'dlyret']=99.;b=observed_price_context(p2);pd.testing.assert_frame_equal(a.iloc[:24],b.iloc[:24]);self.assertIn('future_return_label',future_return_labels(p,pd.DatetimeIndex(p.dlycaldt)).columns);self.assertNotIn('future_return_label',a.columns)

    def test_pipeline_deterministic_and_stage_counts_consistent(self):
        a=self.runpipe();b=self.runpipe();pd.testing.assert_frame_equal(a.audit['stage_counts'],b.audit['stage_counts']);self.assertEqual(a.views['event_level'].event_uid.tolist(),b.views['event_level'].event_uid.tolist())
        self.assertEqual(a.audit['stage_counts'].stage.tolist(),['stage1_entity_time','stage2_dedup_relevance','stage3_layers','stage4_text_numeric','stage5_information'])

    def test_empty_window_preserves_no_news_panel(self):
        x=self.runpipe(self.events().iloc[:0]);self.assertEqual(len(x.views['event_level']),0)
        base=pd.DataFrame({'permno':[3],'date':pd.to_datetime(['2023-01-03'])});coverage=base.assign(source='unit',coverage_status='covered')
        panel=to_company_date_panel(base,x.views['event_level'],self.clock,['unit'],coverage)
        self.assertEqual(panel.news_count.tolist(),[0]);self.assertEqual(len(x.audit['stage_counts']),5)

    def test_post2025_cutoff_rejected(self):
        with self.assertRaises(ValueError):self.runpipe(asof='2026-01-01T00:00Z')

    def test_utc_window_preserves_preceding_new_york_mapping_day(self):
        class Fake:
            def membership(self,start,end):return pd.DataFrame({'permno':[1],'mbrstartdt':pd.to_datetime(['2020-01-01']),'mbrenddt':pd.to_datetime(['2025-12-31'])})
            def names(self,start,end):return pd.DataFrame({'permno':[1],'cusip':['12345678'],'namedt':pd.to_datetime(['2020-01-01']),'nameenddt':pd.to_datetime(['2025-12-31'])})
            def mappings(self,start,end,cusips):return pd.DataFrame({'rp_entity_id':['A'],'cusip':['12345678'],'range_start':pd.to_datetime(['2020-01-01']),'range_end':pd.to_datetime(['2025-12-31'])})
        links,_=ravenpack_links(Fake(),'2023-01-03','2023-01-06')
        e=self.events([dict(known='2023-01-03T00:01Z',updated='2023-01-03T00:01Z')]);e['source']='ravenpack'
        x=map_events(e,links);self.assertEqual(x.permno.tolist(),[1]);self.assertEqual(x.mapping_classification.tolist(),['successful_unique_mapping']);self.assertFalse(x.iloc[0].historical_mapping_evidence['known_at_proven'])

    def test_missing_gvkey_not_sent_as_sql_array_parameter(self):
        class Fake:
            def query(self,sql,params):
                if 'pg_attribute' in sql:
                    return pd.DataFrame({'column_name':['cik','gvkey','link_start_date','link_end_date','lpermno','linkdt','linkenddt','linktype','linkprim']})
                if 'wciklink_gvkey' in sql:
                    return pd.DataFrame({'cik':['A','B'],'gvkey':[pd.NA,'000001'],'link_start_date':['2020-01-01']*2,'link_end_date':['2025-12-31']*2})
                self.assert_ids=params['ids']
                return pd.DataFrame({'gvkey':['000001'],'lpermno':[1],'linkdt':['2020-01-01'],'linkenddt':['2025-12-31'],'linktype':['LC'],'linkprim':['P']})
        db=Fake();x=official_entity_links(db,'sec',['A','B'],'2023-01-01','2023-01-06')
        self.assertEqual(db.assert_ids,['000001']);self.assertEqual(x.permno.tolist(),[1])

    def test_unknown_availability_interval_match_stays_provisional(self):
        e=self.events([dict(known=None,updated=None)]);e['mapping_date_raw']='2023-01-03'
        x=map_events(e,self.links());self.assertTrue(x.mapping_status.eq('historical_interval_only').all())

    def test_source_sql_catalog_validated_bounded(self):
        class Fake:
            def __init__(self):self.calls=[]
            def query(self,sql,params):
                self.calls.append((sql,params))
                if 'pg_attribute' in sql:return pd.DataFrame({'column_name':['id','date','entity'],'data_type':['text','date','text'],'description':[None]*3})
                return pd.DataFrame(columns=['id','date','entity'])
        db=Fake();a=WRDSAdapter(db,SourceSpec('x','real','table','date','id','entity'));list(a.fetch('2023-01-01','2023-01-02',identifiers=['A'],limit=5))
        sql,params=db.calls[-1];self.assertNotIn('SELECT *',sql.upper());self.assertIn('limit %(limit)s',sql);self.assertEqual(params['ids'],['A'])
        with self.assertRaises(ValueError):list(a.fetch('2023-01-01','2023-01-02',columns=['invented']))
        with self.assertRaises(ValueError):quoted('bad;drop')

if __name__=='__main__':unittest.main()
