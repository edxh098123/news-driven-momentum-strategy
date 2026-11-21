"""Bounded metadata reads for after-the-fact news evaluation, never signal inputs."""
import pandas as pd
from .adapters import SourceSpec,WRDSAdapter,quoted


def historical_evaluation_groups(access,permnos,dates,start,end,members=None):
    names=WRDSAdapter(access,SourceSpec('historical_names','crsp','stocknames_v2','namedt','permno'))
    columns=set(names.inspect_schema().column_name)
    company=next((c for c in ('comnam','companyname','issuernm','securitynm') if c in columns),None)
    industry=next((c for c in ('siccd','sic','siccode') if c in columns),None)
    fields=['permno','namedt','nameenddt']+[c for c in (company,industry) if c]
    selection=names._validate_columns(fields)
    n=access.query(f'select {selection} from {names.table_sql} where permno=any(%(ids)s) and namedt<=%(end)s and nameenddt>=%(start)s',{'ids':list(map(int,permnos)),'start':start,'end':end})
    n['namedt']=pd.to_datetime(n.namedt);n['nameenddt']=pd.to_datetime(n.nameenddt)
    cap=WRDSAdapter(access,SourceSpec('diagnostic_size','crsp','dsf_v2','dlycaldt','permno'))
    fields_cap=set(cap.inspect_schema().column_name)
    cap_field='dlycap' if 'dlycap' in fields_cap else None
    if cap_field:
        size=access.query('select permno,dlycaldt,dlycap from crsp.dsf_v2 where dlycaldt=any(%(dates)s) and permno=any(%(ids)s)',{'dates':[pd.Timestamp(d).date() for d in dates],'ids':list(map(int,permnos))})
        size['date']=pd.to_datetime(size.dlycaldt);size=size.set_index(['date','permno']).dlycap.astype(float)
    else:size=pd.Series(dtype=float)
    rows=[]
    for date in dates:
        active=n[(n.namedt<=date)&(n.nameenddt>=date)]
        if members is not None:
            eligible=members.loc[(members.mbrstartdt<=date)&(members.mbrenddt>=date),'permno']
            active=active[active.permno.isin(eligible)]
        for permno,g in active.groupby('permno'):
            # Conflicting names or industries are retained as unresolved, never first matched.
            label=g[company].dropna().unique() if company else []
            codes=g[industry].dropna().unique() if industry else []
            rawcode=str(codes[0]).split('.')[0].zfill(4) if len(codes)==1 else ''
            rows.append(dict(date=date,permno=int(permno),company=str(label[0]) if len(label)==1 else None,
              industry_group='SIC_'+rawcode[:2] if rawcode.isdigit() and int(rawcode)>0 else None,
              market_cap=size.get((date,int(permno)),float('nan'))))
    result=pd.DataFrame(rows,columns=['date','permno','company','industry_group','market_cap'])
    if len(result):
        result['size_group']=result.groupby('date').market_cap.transform(lambda s:pd.cut(s.where(s>0).rank(method='average',pct=True),bins=[0,1/3,2/3,1],labels=['small','middle','large'],include_lowest=True))
    return result.drop(columns='market_cap'),n,{'company_field':company,'industry_field':industry,'market_cap_field':cap_field,'purpose':'posthoc grouping only; not available to signal/selector','ambiguous_names_not_first_matched':True}


def directional_field_census(access,links,start_year=2010,end_year=2025):
    """Server-side actual null/physical-duplicate census for fields that can drive trades.

    Metadata-only sources remain explicitly unmeasured rather than assigned fake zero
    missingness. Native RP projection matches its exhausted sufficient-statistic query.
    """
    from .history import source_profile,selected_columns
    from .adapters import error_evidence
    rows=[]
    rpcols=['timestamp_utc','rp_story_id','rp_story_event_index','rp_entity_id','event_sentiment_score',
            'event_similarity_days','rp_source_id','category','relevance','nip','provider_story_id']
    for year in range(start_year,end_year+1):
        for source in ('ravenpack','sec_insiders'):
            spec=source_profile(source,year);a=WRDSAdapter(access,spec)
            lo,hi=pd.Timestamp(year,1,1),pd.Timestamp(year+1,1,1)
            ids=links.loc[links.source.eq(source)&(links.valid_from<hi)&(links.valid_to>=lo),'source_entity_id'].dropna().unique().tolist()
            row=dict(source=source,year=year,status='pending',scope='complete targeted archive physical rows; not independent economic events')
            try:
                cols=rpcols if source=='ravenpack' else selected_columns(spec)
                selection=a._validate_columns(cols)
                checked=['rp_story_id','event_sentiment_score','event_similarity_days','relevance'] if source=='ravenpack' else ['accession','secadate','secatime']
                a._validate_columns(checked)
                nulls=','.join(f'sum(case when {quoted(c)} is null then 1 else 0 end) as {quoted("missing_"+c)}' for c in checked)
                filters=" and documenttype in ('4','4/A')" if source=='sec_insiders' else ''
                params={'start':lo,'stop':hi}
                clauses=[]
                # Match the exact per-month targeted-ID cohort used by extraction;
                # using every identifier active anywhere in the year would overcount.
                for number,month in enumerate(pd.date_range(lo,hi-pd.Timedelta(days=1),freq='MS')):
                    next_month=month+pd.offsets.MonthBegin()
                    selected=links.loc[links.source.eq(source)&(links.valid_from<next_month)&(links.valid_to>=month),'source_entity_id'].dropna().unique().tolist()
                    params.update({f'm{number}':month,f'e{number}':next_month,f'ids{number}':selected})
                    clauses.append(f'({quoted(spec.date_column)}>=%(m{number})s and {quoted(spec.date_column)}<%(e{number})s and {quoted(spec.entity_column)}=any(%(ids{number})s))')
                cohort=' or '.join(clauses)
                sql=f'''select count(*) as physical_rows,count(distinct row({selection})) as unique_selected_rows,{nulls}
                  from {a.table_sql} where {quoted(spec.date_column)}>=%(start)s and {quoted(spec.date_column)}<%(stop)s
                  and ({cohort}){filters}'''
                values=access.query(sql,params).iloc[0].to_dict()
                row.update(values,status='measured');row['technical_duplicates_removed']=int(values['physical_rows']-values['unique_selected_rows'])
            except Exception as exc:row.update(status='unavailable',**error_evidence(exc))
            rows.append(row)
    return pd.DataFrame(rows)


def metadata_mapping_census(access,links,start_year=2010,end_year=2025):
    """Complete weighted event-identity audit for the four metadata-only sources.

    No semantic/forecast direction, current ticker, original text or numerical forecast
    is stored. Candidate identity days are not certified public/trading availability.
    """
    from .history import source_profile,selected_columns
    from .mapping import map_aggregate_intervals
    from .adapters import error_evidence
    totals=[];feature_parts=[]
    for year in range(start_year,end_year+1):
        lo,hi=pd.Timestamp(year,1,1),pd.Timestamp(year+1,1,1)
        for source in ('ciq_keydev','ciq_transcripts','sec','ibes'):
            report=dict(source=source,year=year,status='pending',known_at_certified=False)
            try:
                spec=source_profile(source,year);adapter=WRDSAdapter(access,spec)
                selection=adapter._validate_columns(selected_columns(spec));date=quoted(spec.date_column);entity=quoted(spec.entity_column)
                params={'lo':lo,'hi':hi};clauses=[]
                for number,month in enumerate(pd.date_range(lo,hi-pd.Timedelta(days=1),freq='MS')):
                    following=month+pd.offsets.MonthBegin()
                    ids=links.loc[links.source.eq(source)&(links.valid_from<following)&(links.valid_to>=month),'source_entity_id'].dropna().unique().tolist()
                    if source.startswith('ciq'):ids=[int(float(x)) for x in ids]
                    params.update({f'a{number}':month,f'b{number}':following,f'ids{number}':ids})
                    clauses.append(f'({date}>=%(a{number})s and {date}<%(b{number})s and {entity}=any(%(ids{number})s))')
                if source=='ciq_transcripts':
                    raw="(transcriptcreationdate_utc::date + transcriptcreationtime_utc::time)"
                    day=f"({raw} at time zone 'UTC' at time zone 'America/New_York')::date"
                elif source=='ciq_keydev':
                    dtype=adapter.columns.set_index('column_name').data_type[spec.date_column]
                    day=(f"({date} at time zone 'America/New_York')::date" if 'with time zone' in dtype and 'without' not in dtype else f"({date} at time zone 'UTC' at time zone 'America/New_York')::date")
                else:day=f'{date}::date'
                forms=" and form in ('8-K','8-K/A')" if source=='sec' else ''
                sql=f'''select {entity} as source_entity_id,{day} as identity_date,count(*) as total
                  from (select distinct {selection} from {adapter.table_sql} where {date}>=%(lo)s and {date}<%(hi)s and ({' or '.join(clauses)}){forms}) observations
                  group by {entity},{day}'''
                groups=access.query(sql,params)
                mapped=map_aggregate_intervals(groups,links,source,entity_column='source_entity_id')
                byclass=mapped.groupby('mapping_classification').total.sum()
                report.update(status='measured',selected_archive_rows=int(mapped.total.sum()),successful_unique_mapping=int(byclass.get('successful_unique_mapping',0)),ambiguous_mapping=int(byclass.get('ambiguous_mapping',0)),mapping_unresolved=int(byclass.get('mapping_unresolved',0)))
                report['unique_mapping_rate']=report['successful_unique_mapping']/report['selected_archive_rows'] if report['selected_archive_rows'] else None
                good=mapped[mapped.mapping_classification.eq('successful_unique_mapping')][['permno','identity_date','total']].copy()
                good['source']=source;good['identity_day_scope']='historical interval candidate, not a certified trading usable time';good['direction']='UNKNOWN';good['no_news_certified']=False
                feature_parts.append(good)
            except Exception as exc:report.update(status='unavailable',**error_evidence(exc))
            totals.append(report)
    return pd.DataFrame(totals),pd.concat(feature_parts,ignore_index=True) if feature_parts else pd.DataFrame()
