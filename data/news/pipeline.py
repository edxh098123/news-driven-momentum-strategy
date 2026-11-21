"""Five-stage data-only pipeline with explicit views, quarantine and lineage audits."""
from dataclasses import dataclass
import pandas as pd
from .timestamps import MarketClock
from .model import get_history_asof
from .mapping import map_events, cross_firm_edges
from .cleaning import dedup_relevance,layer_classification,text_branches,information_features
from .pit import attach_pit,project_tier,SOURCES


@dataclass
class PipelineResult:
    views: dict
    audit: dict


class NewsPipeline:
    def __init__(self, clock, template_rules=None):
        self.clock=clock;self.template_rules=template_rules

    def prepare_research_batch(self, normalized, links, asof):
        """Linear field-level preparation for exhausted, SQL-DISTINCT historical blocks.

        This shares the canonical mapping/PIT policy. Cross-batch reprints and updates are
        retained for the directional research aggregator, not removed or text-compared here.
        Raw text is in memory only. No strict-field gate is relaxed.
        """
        return attach_pit(map_events(normalized,links),self.clock,asof)

    def run(self, events, links, asof, edges=None):
        cutoff=pd.Timestamp(asof)
        if cutoff.tzinfo is None or cutoff>pd.Timestamp('2025-12-31 23:59:59.999999',tz='UTC'):
            raise ValueError('Require timezone-aware asof no later than 2025')
        views={'normalized':events.copy()};audits=[];excluded=[]
        if events.empty:
            empty=events.copy()
            fields=('pit_eligible','latest_version_asof','strict_eligible','unique_information','diffusion_class',
                    'economic_themes','classification_evidence','orthogonalization','availability_evidence',
                    'text_hash','text_transform_spans','semantic_branch_available','numerical_branch_available',
                    'signal_session','information_layers')
            for field in fields:
                if field not in empty:empty[field]=pd.Series(dtype=bool if field in ('pit_eligible','strict_eligible','unique_information') else object)
            for name in ('stage1_entity_time','stage2_dedup_relevance','stage3_layers','stage4_text_numeric','stage5_information',
                         'event_level','strict_events','unique_information_view','information_diffusion_view','macro_view','industry_view','firm_view'):
                views[name]=empty.copy()
            excluded_frame=pd.DataFrame(columns=['event_uid','source','reason']);views['excluded_records']=excluded_frame
            edges_frame=cross_firm_edges(empty,pd.DataFrame(),cutoff);views['spillover_view']=edges_frame
            counts=pd.DataFrame([dict(stage=s,source='all',input_rows=0,output_rows=0,input_events=0,output_events=0) for s in
                 ('stage1_entity_time','stage2_dedup_relevance','stage3_layers','stage4_text_numeric','stage5_information')])
            return PipelineResult(views,dict(stage_counts=counts,excluded_records_audit=excluded_frame,
                technical_duplicates=pd.DataFrame(columns=['event_uid','reason']),cross_firm_edge_audit=edges_frame))
        def record(stage,before,after):
            for source in sorted(set(before.get('source',[]))|set(after.get('source',[]))):
                a=before[before.source==source];b=after[after.source==source]
                audits.append(dict(stage=stage,source=source,input_rows=len(a),output_rows=len(b),
                  input_events=a.event_uid.nunique(),output_events=b.event_uid.nunique(),
                  input_unique_source_events=a.source_event_id.nunique(),output_unique_source_events=b.source_event_id.nunique(),
                  missing_input={c:int(a[c].isna().sum()) for c in ('permno','available_at_utc','sentiment_raw') if c in a},
                  missing_output={c:int(b[c].isna().sum()) for c in ('permno','available_at_utc','sentiment_raw') if c in b},
                  lineage='normalized.provenance + raw_fields; event_uid retained',asof=str(cutoff)))
        mapped=map_events(events,links)
        for column in ('available_at_utc','updated_at_utc','event_time_utc','first_published_at_utc','vendor_available_at_utc'):
            mapped[column]=pd.to_datetime(mapped[column],utc=True,errors='coerce')
        align=pd.DataFrame([self.clock.align(t) for t in mapped.available_at_utc],index=mapped.index)
        mapped=pd.concat([mapped,align.drop(columns=['session_label'],errors='ignore')],axis=1)
        mapped['session_label']=[self.clock.align(t)['session_label'] for t in mapped.available_at_utc]
        snapshots=get_history_asof(mapped,cutoff);visible=set(snapshots.event_uid)
        for row in mapped.to_dict('records'):
            flags=[]
            t=row.get('available_at_utc')
            if pd.isna(t):flags.append('availability_unknown')
            elif t>cutoff:flags.append('not_available_asof')
            if not row.get('version_safe'):flags.append('revision_history_unverified')
            if row['event_uid'] not in visible and pd.notna(t) and t<=cutoff and row.get('version_safe'):flags.append('superseded_version_asof')
            firm='Firm-Specific' in (row.get('information_layers') or ())
            if firm and row.get('mapping_status')!='mapped_pit':flags.append('mapping_unknown')
            row['quality_flags']=tuple(flags)
            for reason in flags:excluded.append(dict(event_uid=row['event_uid'],source=row['source'],reason=reason))
        # Preserve every mapped row; only explicit strict view feeds company-date features.
        reasons={}
        for x in excluded:reasons.setdefault(x['event_uid'],set()).add(x['reason'])
        mapped['quality_flags']=mapped.event_uid.map(lambda k:tuple(sorted(reasons.get(k,set()))))
        mapped['pit_eligible']=mapped.event_uid.map(lambda k:not (reasons.get(k,set())-{'superseded_version_asof'}))
        mapped['latest_version_asof']=mapped.event_uid.isin(visible)
        mapped['strict_eligible']=mapped.pit_eligible & mapped.latest_version_asof
        mapped=attach_pit(mapped,self.clock,cutoff)
        if 'pit_evidence_level' in mapped:
            excluded=[r for r in excluded if r['source'] not in SOURCES]
            for row in mapped[mapped.source.isin(SOURCES)].to_dict('records'):
                for condition,failed in row['pit_conditions'].items():
                    if failed:excluded.append(dict(event_uid=row['event_uid'],source=row['source'],reason=condition))
        views['stage1_entity_time']=mapped;record('stage1_entity_time',events,mapped)
        cleaned,duplicates=dedup_relevance(mapped);views['stage2_dedup_relevance']=cleaned;record('stage2_dedup_relevance',mapped,cleaned)
        layered=layer_classification(cleaned);views['stage3_layers']=layered;record('stage3_layers',cleaned,layered)
        branched=text_branches(layered,self.template_rules);views['stage4_text_numeric']=branched;record('stage4_text_numeric',layered,branched)
        enriched=information_features(branched,self.clock);views['stage5_information']=enriched;record('stage5_information',branched,enriched)
        views['event_level']=enriched
        views['strict_events']=enriched[enriched.strict_eligible].copy()
        if 'pit_evidence_level' in enriched:
            from .features import event_candidates
            enriched=event_candidates(enriched);views['event_level']=enriched;views['stage5_information']=enriched
            views['strict_events']=project_tier(enriched,'STRICT')
            views['conservative_events']=project_tier(enriched,'CONSERVATIVE')
            views['exploratory_events']=enriched[enriched.pit_evidence_level.eq('EXPLORATORY')].copy()
        views['unique_information_view']=enriched[enriched.unique_information].copy() if len(enriched) else enriched.copy()
        views['information_diffusion_view']=enriched.copy()
        views['macro_view']=enriched[enriched.information_layers.map(lambda x:'Macro' in x)].copy()
        views['industry_view']=enriched[enriched.information_layers.map(lambda x:'Industry' in x)].copy()
        views['firm_view']=enriched[enriched.information_layers.map(lambda x:'Firm-Specific' in x)].copy()
        views['spillover_view']=cross_firm_edges(enriched,pd.DataFrame() if edges is None else edges,cutoff)
        audits_frame=pd.DataFrame(audits)
        views['excluded_records']=pd.DataFrame(excluded,columns=['event_uid','source','reason'])
        audit={'stage_counts':audits_frame,'excluded_records_audit':views['excluded_records'],
               'technical_duplicates':duplicates,'cross_firm_edge_audit':views['spillover_view']}
        return PipelineResult(views,audit)
