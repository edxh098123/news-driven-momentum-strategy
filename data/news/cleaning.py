"""Ordered, reversible news views. Rules label uncertainty instead of deleting it."""
from difflib import SequenceMatcher
from html import unescape
import re
import pandas as pd
from .model import stable_hash

THEMES = {
 'company_operations': ('product','order','customer','production','supply','competition','partnership'),
 'macro_policy': ('interest-rate','inflation','employment','gdp','tariff','monetary','macroeconomic'),
 'earnings_expectations': ('earning','guidance','revenue','conference call','forecast'),
 'management_insider': ('insider','director','chief executive','management','officer'),
 'capital_structure': ('debt','bond','financ','buyback','repurchase','default','equity offering'),
 'merger_restructuring': ('merger','acquisition','divest','spin-off','restructur'),
 'legal_governance': ('lawsuit','litigation','audit','governance','regulat','sec investigation'),
 'analyst_media': ('analyst','rating','rumor','rumour','media','investor comment')}


def dedup_relevance(events):
    if events.empty: return events.copy(),pd.DataFrame(columns=['event_uid','reason'])
    keys=['event_uid','permno','mapping_status']
    duplicate=events.duplicated(keys)
    removed=events.loc[duplicate,['event_uid']].assign(reason='technical_duplicate')
    x=events.loc[~duplicate].copy()
    x['processing_time_utc']=pd.to_datetime(x.get('trading_usable_time',x.available_at_utc),utc=True,errors='coerce').fillna(x.available_at_utc)
    logical=x.drop_duplicates('event_uid').sort_values(['processing_time_utc','event_uid'],na_position='last',kind='stable')
    histories={};labels={}
    for row in logical.to_dict('records'):
        actor=str(row.get('source_entity_id'));time=row.get('processing_time_utc',row.get('available_at_utc'))
        text=' '.join(str(row.get(c) or '') for c in ('headline','body_or_summary'))
        text_hash=stable_hash(text);history=histories.setdefault(actor,[])
        past=[p for p in history if pd.notna(time) and pd.notna(p['time']) and p['time']<=time]
        last10=past[-10:];one=[p for p in past if (time-p['time']).total_seconds()<=86400];three=[p for p in past if (time-p['time']).total_seconds()<=3*86400]
        matches=[p for p in past if p['event']==str(row.get('source_event_id')) and p['source']==row['source']]
        exact=[p for p in past if text.strip() and p['hash']==text_hash]
        similar=[p for p in three[-10:] if text.strip() and SequenceMatcher(None,p['text'],text).ratio()>=.90]
        kind='first_observed_in_sample' if pd.notna(time) else 'unresolved';parent=None
        if matches:
            parent=matches[-1];kind='event_reprint' if parent['hash']==text_hash else 'event_update'
        elif exact:
            parent=exact[-1];kind='event_reprint' if (time-parent['time']).total_seconds()<=3*86400 else 'old_news_restatement'
        elif similar:
            # Similar wording is evidence for a candidate connection, never proof of identical fact.
            kind='possible_event_update'
        cluster=parent['cluster'] if parent else stable_hash([actor,row['source'],row.get('source_event_id'),row['event_uid']])
        role=row.get('mapping_role')
        relevance=role if role in ('direct_subject','materially_related','incidental_mention') else 'unresolved'
        labels[row['event_uid']]=dict(diffusion_class=kind,cluster_id=cluster,content_hash=text_hash,
           relevance_label=relevance,indirect_mention=relevance=='incidental_mention',
           history_1d_count=len(one),history_3d_count=len(three),history_last10_count=len(last10),
           insufficient_history=len(last10)<10,similarity_candidate_count=len(similar),historical_similarity_max=max([SequenceMatcher(None,p['text'],text).ratio() for p in last10] or [0.]) if text.strip() and last10 else None,
           unique_information=kind not in ('event_reprint','old_news_restatement'))
        history.append(dict(time=time,text=text,hash=text_hash,event=str(row.get('source_event_id')),source=row['source'],cluster=cluster))
    for col in next(iter(labels.values()),{}):x[col]=x.event_uid.map(lambda k:labels[k][col])
    # Multi-entity is descriptive only; it never permits duplicating an entity's signed sentiment.
    x['multi_entity_event']=[
        bool(x.loc[(x.source==r.source)&(x.source_event_id==r.source_event_id)&
                   (x.processing_time_utc<=r.processing_time_utc),'source_entity_id'].nunique()>1)
        if pd.notna(r.processing_time_utc) else None for r in x.itertuples()]
    return x,removed


def layer_classification(events):
    x=events.copy();themes=[];layers=[];evidence=[]
    for row in x.to_dict('records'):
        text=' '.join(str(row.get(k) or '') for k in ('event_type','headline','body_or_summary')).lower()
        matched=tuple(k for k,words in THEMES.items() if any(w in text for w in words))
        layer=set(row.get('information_layers') or ())
        if 'macro_policy' in matched:layer.add('Macro')
        if any(s in text for s in ('industry','sector','industry-wide')):layer.add('Industry')
        themes.append(matched or ('unclassified',));layers.append(tuple(sorted(layer)))
        evidence.append({'rule':'explicit source layer plus declared lexical candidates v1','themes':matched})
    x['economic_themes']=themes;x['information_layers']=layers;x['classification_evidence']=evidence
    x['orthogonalization']='not_fitted_raw_layers_only'
    return x


def purify_text(text, rules=()):
    """Return text and exact raw offsets; no financial boilerplate removed by default."""
    if text is None or pd.isna(text):return None,[]
    raw=str(text);spans=[]
    for match in re.finditer(r'</?(?:html|head|body|p|div|span|br|hr|b|i|u|strong|em|table|thead|tbody|tr|td|th|ul|ol|li|h[1-6]|a|font)(?:\s+[a-zA-Z_:][\w:.-]*\s*=\s*(?:"[^"]*"|\'[^\']*\'|[^\s<>]+))*\s*/?>',raw,re.IGNORECASE):
        spans.append(dict(start=match.start(),end=match.end(),reason='html_markup',rule='html_tags_v1'))
    for rule in rules:
        for match in re.finditer(rule['pattern'],raw,re.MULTILINE):
            spans.append(dict(start=match.start(),end=match.end(),reason=rule['reason'],rule=rule['id']))
    mask=[False]*len(raw)
    for span in spans:
        mask[span['start']:span['end']]=[True]*(span['end']-span['start'])
    # Preserve negation, digits, tables' contents, line boundaries and economic conditions.
    semantic=unescape(''.join(' ' if mask[i] else ch for i,ch in enumerate(raw)))
    for match in re.finditer(r'&(?:#[0-9]+|#x[0-9a-fA-F]+|[a-zA-Z]+);',raw):
        spans.append(dict(start=match.start(),end=match.end(),reason='html_entity_decode',rule='html_unescape_v1',replacement=unescape(match.group())))
    semantic='\n'.join(re.sub(r'[ \t]+',' ',line).strip() for line in semantic.splitlines())
    return semantic,spans


def text_branches(events, template_rules=None):
    x=events.copy();template_rules=template_rules or {};values=[]
    for row in x.to_dict('records'):
        text=row.get('body_or_summary') or row.get('headline');raw=row.get('raw_fields') or {}
        rules=template_rules.get((row['source'],row.get('event_type')),())
        semantic,spans=purify_text(text,rules)
        # Number-bearing phrases are traceable candidates, not independently verified facts.
        numeric=[dict(value=m.group(),start=m.start(),end=m.end()) for m in re.finditer(r'(?<!\w)[+-]?\d+(?:[.,]\d+)*(?:\s?(?:%|bps|million|billion|shares))?',str(text or ''))]
        values.append(dict(semantic_text=semantic,text_hash=stable_hash(text),text_transform_spans=spans,
          text_transform_operations=('source_scoped_removals','html_tags_to_spaces','decode_html_entities','horizontal_whitespace_normalization'),
          numeric_mentions=numeric,numerical_branch_available=bool(row.get('structured_numeric')),
          semantic_branch_available=bool(semantic),representation='Hybrid' if numeric or row.get('structured_numeric') else ('Text' if semantic else 'Structured'),
          structured_numeric=row.get('structured_numeric') or {},surprise_missing_reason='no_verified_PIT_matched_expectation_currency_unit_basis',
          semantic_segments=(row.get('component_segments') if isinstance(row.get('component_segments'),list) else [{'text':p,'speaker':raw.get('transcriptpersonid'),'section':raw.get('transcriptcomponenttypeid'),'item':raw.get('form')} for p in (semantic or '').split('\n') if p])))
    for col in (values[0] if values else {}):x[col]=[v[col] for v in values]
    return x


def information_features(events, clock):
    x=events.copy();history={};features={}
    for row in x.drop_duplicates('event_uid').sort_values(['processing_time_utc','event_uid'],na_position='last').to_dict('records'):
        key=row.get('cluster_id');t=row.get('processing_time_utc',row.get('available_at_utc'));past=history.setdefault(key,[])
        seen=[p for p in past if pd.notna(t) and pd.notna(p.get('processing_time_utc',p.get('available_at_utc'))) and p.get('processing_time_utc',p.get('available_at_utc'))<=t]
        elapsed=clock.elapsed(seen[0].get('processing_time_utc',seen[0]['available_at_utc']),t) if seen else {'elapsed_calendar_seconds':0. if pd.notna(t) else None,'elapsed_trading_seconds':0. if pd.notna(t) else None}
        sources={str(p.get('source_provenance') or (p.get('raw_fields') or {}).get('rp_source_id') or p['source']) for p in seen+[row]}
        facts=len({v['value'] for v in row.get('numeric_mentions',[])})
        # Proxy is distinct numeric mentions per nonempty paragraph, not word/report count.
        density=facts/max(1,len(row.get('semantic_segments',[]))) if row.get('semantic_branch_available') else None
        features[row['event_uid']]=dict(novelty_continuous=None,novelty_missing_reason='vendor_scale_not_verified; raw retained',
          independent_fact_count=None,information_density_proxy=density,density_proxy_rule='distinct_numeric_mentions_per_paragraph_v1',
          source_provenance=row.get('source_provenance') or row['source'],source_credibility_metadata={'verified_predictive_weight':False},
          reprint_count=sum(p.get('diffusion_class')=='event_reprint' for p in seen)+(row.get('diffusion_class')=='event_reprint'),
          distinct_source_count=len(sources),diffusion_speed=len(seen)/elapsed['elapsed_calendar_seconds'] if elapsed['elapsed_calendar_seconds'] else None,
          event_update_count=sum(p.get('diffusion_class') in ('event_update','possible_event_update') for p in seen)+(row.get('diffusion_class') in ('event_update','possible_event_update')),
          company_relevance=row.get('relevance_label'),first_disclosure_basis='first_observed_in_query_sample',time_since_first_disclosure=elapsed['elapsed_calendar_seconds'],**elapsed)
        past.append(row)
    for col in next(iter(features.values()),{}):x[col]=x.event_uid.map(lambda k:features[k][col])
    return x
