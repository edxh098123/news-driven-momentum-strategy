"""News Impact v1.2 pre-Stage-B audits (mapping failures, non-earnings 8-K trend). Read-only."""
import numpy as np
import pandas as pd
from data.news.mapping import map_aggregate_intervals
from method.news_impact_events import ITEMS_FIXED, parse_items


def _member_any(cand, members):
    """cand: rows (_row, permno, date). True per _row if any candidate PERMNO is a PIT member on date."""
    if cand.empty:
        return pd.Series(dtype=bool)
    x = cand.merge(members[['permno', 'mbrstartdt', 'mbrenddt']], on='permno', how='left')
    x['member'] = (x.date >= x.mbrstartdt) & (x.date <= x.mbrenddt)
    return x.groupby('_row').member.any()


def _classify(frame, success, ambiguous, cand, members):
    member = _member_any(cand, members)
    f = frame.copy()
    f['candidate_found'] = f._row.isin(cand._row)
    f['member_at_event'] = f._row.map(member).fillna(False).astype(bool)
    f['failure_class'] = np.select(
        [success, ambiguous & f.member_at_event, ambiguous, f.member_at_event, f.candidate_found],
        ['mapped', 'member_ambiguous_link', 'nonmember_ambiguous_link', 'member_link_failed', 'nonmember_at_event'],
        'no_candidate_permno')
    return f


def summarize(f, threshold):
    """Stop rule counts genuine link failures of member events; dual-class ambiguity is reported separately.

    member_ambiguous_link means the registered link resolved to more than one PIT member PERMNO (e.g. both
    share classes are S&P 500 members). Stage A excludes such events instead of choosing a security; this
    is a coverage decision reported with its own share, not a failed link.
    """
    counts = f.failure_class.value_counts().to_dict()
    member_events = sum(counts.get(k, 0) for k in ('mapped', 'member_link_failed', 'member_ambiguous_link'))
    failed = counts.get('member_link_failed', 0)
    ambiguous = counts.get('member_ambiguous_link', 0)
    share = failed / member_events if member_events else None
    amb_share = ambiguous / member_events if member_events else None
    return dict(counts=counts, member_events=member_events, member_link_failures=failed, member_failure_share=share,
                member_ambiguous=ambiguous, member_ambiguous_share=amb_share, threshold=threshold,
                stop=bool(share is not None and share > threshold),
                ambiguous_decision_flag=bool(amb_share is not None and amb_share > threshold))


def ibes_mapping_failures(actuals, links, ibes_hist, names, members):
    a = actuals.drop_duplicates(['ticker', 'pends', 'anndats', 'value', 'curr_act'])
    a = a[~a.duplicated(['ticker', 'pends'], keep=False)].copy()
    a['identity_date'] = a.anndats
    m = map_aggregate_intervals(a, links, 'ibes', entity_column='ticker').reset_index(drop=True)
    m['_row'] = range(len(m))
    m['date'] = m.anndats
    # Route 1: I/B/E/S-CRSP link rows for the ticker covering the date, else any row for the ticker.
    h = m[['_row', 'ticker', 'date']].merge(ibes_hist[['ticker', 'permno', 'sdate', 'edate']], on='ticker')
    cover = h[(h.date >= h.sdate) & (h.date <= h.edate)]
    anyrow = h[~h._row.isin(cover._row)]
    # Route 2: the I/B/E/S historical CUSIP against dated CRSP stock names of S&P PERMNOs.
    n = names.assign(cusip8=names.cusip.astype(str).str[:8])
    c = m[['_row', 'cusip', 'date']].dropna().merge(n[['cusip8', 'permno', 'namedt', 'nameenddt']], left_on='cusip', right_on='cusip8')
    c = c[(c.date >= c.namedt) & (c.date <= c.nameenddt)]
    cand = pd.concat([cover[['_row', 'permno', 'date']], anyrow[['_row', 'permno', 'date']], c[['_row', 'permno', 'date']]])
    cand = cand.astype({'permno': 'int64'})
    ok = m.mapping_classification.eq('successful_unique_mapping').to_numpy()
    amb = m.mapping_classification.eq('ambiguous_mapping').to_numpy()
    out = _classify(m, ok, amb, cand, members)
    out['year'] = out.anndats.dt.year
    return out[['ticker', 'pends', 'anndats', 'year', 'mapping_classification', 'candidate_found', 'member_at_event', 'failure_class']]


def eightk_mapping_failures(items, item_list, links, cik_gvkey, ccm, members, start, end):
    x = parse_items(items, item_list)
    f = x.groupby('accession').agg(form=('form', 'first'), cik=('cik', 'first'), fdate=('fdate', 'first'),
                                   secadate=('secadate', 'first'),
                                   items_fixed=('nitem_s', lambda v: ';'.join(sorted(set(v) & set(ITEMS_FIXED))))).reset_index()
    f = f[f.form.eq('8-K') & f.items_fixed.ne('')].copy()
    f['identity_date'] = pd.to_datetime(f.secadate).fillna(f.fdate)
    f = f[f.identity_date.between(pd.Timestamp(start), pd.Timestamp(end))]
    m = map_aggregate_intervals(f, links, 'sec', entity_column='cik').reset_index(drop=True)
    m['_row'] = range(len(m))
    m['date'] = m.identity_date
    g = m[['_row', 'cik', 'date']].merge(cik_gvkey[['cik', 'gvkey']].drop_duplicates(), on='cik')
    g = g.merge(ccm[['gvkey', 'permno', 'linkdt', 'linkenddt']], on='gvkey')
    cover = g[(g.date >= g.linkdt) & (g.date <= g.linkenddt)]
    anyrow = g[~g._row.isin(cover._row)]
    cand = pd.concat([cover[['_row', 'permno', 'date']], anyrow[['_row', 'permno', 'date']]]).astype({'permno': 'int64'})
    ok = m.mapping_classification.eq('successful_unique_mapping').to_numpy()
    amb = m.mapping_classification.eq('ambiguous_mapping').to_numpy()
    out = _classify(m, ok, amb, cand, members)
    out['year'] = out.identity_date.dt.year
    return out[['accession', 'cik', 'identity_date', 'year', 'items_fixed', 'mapping_classification', 'candidate_found',
                'member_at_event', 'failure_class']]


def nonearnings_year_item(master, filings, members, market_counts, failures_8k):
    """Year x Item counts of non-earnings 8-K events plus the evidence used to explain the trend."""
    other = master[master.event_kind.eq('8k_other')].copy()
    other['year'] = other.day0.dt.year
    ex = other.assign(item=other.items_fixed.str.split(';')).explode('item')
    table = ex.pivot_table(index='year', columns='item', values='event_id', aggfunc='count', fill_value=0)
    table['events'] = other.groupby('year').size()
    years = sorted(other.year.unique())
    rows = []
    f8 = filings[filings.form.eq('8-K')].copy()
    f8['year'] = f8.day0.dt.year
    for y in years:
        lo, hi = pd.Timestamp(f'{y}-01-01'), pd.Timestamp(f'{y}-12-31')
        mem = members[(members.mbrstartdt <= hi) & (members.mbrenddt >= lo)].permno.nunique()
        fy = f8[f8.year.eq(y)]
        fail = failures_8k[failures_8k.year.eq(y)]
        mem_ev = fail.failure_class.isin(['mapped', 'member_link_failed', 'member_ambiguous_link']).sum()
        rows.append(dict(year=y, member_permnos=int(mem), mapped_firms_with_8k=int(fy.permno.nunique()),
                         mapped_8k_filings=int(len(fy)), filings_per_mapped_firm=len(fy) / max(fy.permno.nunique(), 1),
                         nonearnings_events=int(len(other[other.year.eq(y)])),
                         nonearnings_events_per_mapped_firm=len(other[other.year.eq(y)]) / max(fy.permno.nunique(), 1),
                         member_event_link_failure_share=float(fail.failure_class.isin(['member_link_failed', 'member_ambiguous_link']).sum() / mem_ev) if mem_ev else None))
    evidence = pd.DataFrame(rows)
    mk = market_counts[market_counts.nitem.isin(ITEMS_FIXED)].pivot_table(index='year', columns='nitem', values='filings', fill_value=0)
    mk['all_8k_filings'] = market_counts[market_counts.nitem.eq('ALL')].set_index('year').filings
    return table, evidence, mk
