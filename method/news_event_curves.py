"""Daily -5..+63 CAR curves, reusing cached one-session HPRs before sparse WRDS reads.

No signals or portfolios. Full-window cohorts, firm/month conservative union-cluster
simultaneous bands; verified terminal cash is separate from nonexistent stock prices.
"""
from pathlib import Path
import json,logging,hashlib
import numpy as np
import pandas as pd
from scipy.stats import t as student_t
from data.collect import DataAccess
from data.news.timestamps import MarketClock
from data.news.event_diagnostics import CATEGORIES


def daily_curves(con,out,cfg):
    out=Path(out);marker=out/'daily_curve_audit.json'
    signature=hashlib.sha256(json.dumps({'curve_policy':2,'parts':[(str(p.relative_to(out)),p.stat().st_size) for d in ('event_master.parquet','event_return_panel.parquet') for p in sorted((out/d).glob('*.parquet'))]}).encode()).hexdigest()
    if marker.exists() and marker.stat().st_size and (out/'event_time_car_daily_curves.csv').exists() and json.loads(marker.read_text()).get('dataset_signature')==signature:
        plot_daily_curves(out,pd.read_csv(out/'event_time_car_daily_curves.csv'));return
    clock=MarketClock(cfg['price_warm_start'],'2026-01-10');cal=clock.sessions[clock.sessions<=cfg['end']];n=len(cal)
    targets=con.execute('select distinct permno,first_reaction_trading_day from raw_panel where first_reaction_trading_day is not null').df()
    permnos=np.sort(targets.permno.unique().astype(int));lookup={int(p):i for i,p in enumerate(permnos)};shape=(n,len(permnos))
    r=np.full(shape,np.nan);needed=np.zeros(shape,dtype=bool);known_bad=np.zeros(shape,dtype=bool);cash=np.zeros(shape,dtype=bool)
    idx=cal.get_indexer(pd.to_datetime(targets.first_reaction_trading_day));cols=targets.permno.map(lookup).to_numpy(int)
    for j in np.unique(cols):
        t=idx[(cols==j)&(idx>=0)];delta=np.zeros(n+1,dtype=np.int32);np.add.at(delta,np.maximum(0,t-5),1);np.add.at(delta,np.minimum(n,t+64),-1);needed[:,j]=np.cumsum(delta[:-1])>0
    columns=set(con.execute('describe raw_panel').df().column_name)
    legacy_boundary='future1_end_date' not in columns
    if legacy_boundary:
        daymap=pd.DataFrame({'first_reaction_trading_day':clock.sessions[:-2],'derived_return_date':clock.sessions[2:]});con.register('curve_daymap',daymap)
        cache_from='raw_panel join curve_daymap using(first_reaction_trading_day)';end_date='derived_return_date'
    else:cache_from='raw_panel';end_date='future1_end_date'
    cached=con.execute(f"select permno,{end_date} as date,min(future1_hpr) as low,max(future1_hpr) as high from {cache_from} where isfinite(future1_hpr) and {end_date} is not null group by permno,{end_date}").df()
    # A one-session compounded return is the same economic observation, within fp roundoff.
    di=cal.get_indexer(pd.to_datetime(cached.date));cj=cached.permno.map(lookup).to_numpy(int);valid=(di>=0)&(cached.high-cached.low<=1e-12)
    r[di[valid],cj[valid]]=cached.loc[valid,'low'].to_numpy();conflict=(di>=0)&~valid;known_bad[di[conflict],cj[conflict]]=True
    dl=pd.read_csv(out/'delisting_economic_events.csv')
    for e in dl.itertuples():
        j=lookup.get(int(e.permno))
        if j is None:continue
        stored=pd.to_datetime(e.source_storage_date,errors='coerce');end=pd.to_datetime(e.economic_recognition_date,errors='coerce');start=pd.to_datetime(e.delisting_return_period_start,errors='coerce')
        if not bool(e.verified):known_bad[cal>=stored,j]=True
        elif pd.notna(end):
            period=(cal>start)&(cal<=end)
            if period.sum()>1:known_bad[period,j]=True
            if float(e.economic_return)>-1:cash[cal>end,j]=True
            else:known_bad[cal>end,j]=True
    failures=pd.read_csv(out/'price_missing_events.csv')
    for e in failures[failures.status.eq('unresolved')].itertuples():
        i=cal.get_indexer([pd.Timestamp(e.date)])[0];j=lookup.get(int(e.permno))
        if i>=0 and j is not None:known_bad[i,j]=True
    missing=needed&~np.isfinite(r)&~known_bad&~cash
    ii,jj=np.nonzero(missing);db=DataAccess('edxh');query_count=0;fetched=0
    market=pd.read_csv(Path(cfg['original_run'])/'sp500_total_return.csv',index_col=0,parse_dates=True).iloc[:,0].reindex(cal)
    try:
        # Only the small pre-2010 market prefix is absent from the archived market series.
        if (needed.any(axis=1)&market.isna().to_numpy()&(cal<pd.Timestamp(cfg['start']))).any():
            b=db.benchmark('2009-12-01','2009-12-31');b.datadate=pd.to_datetime(b.datadate);warm=b.set_index('datadate').prccddiv.astype(float).pct_change(fill_method=None);market=market.combine_first(warm).reindex(cal)
        for begin in range(0,len(ii),20000):
            si=ii[begin:begin+20000];sj=jj[begin:begin+20000];pairs=json.dumps([{'p':int(permnos[j]),'d':str(cal[i].date())} for i,j in zip(si,sj)])
            raw=db.query('''select d.permno,d.dlycaldt,d.dlyret,d.dlyretmissflg,d.dlyretdurflg,d.dlydelflg
             from jsonb_to_recordset(%(pairs)s::jsonb) as q(p integer,d date)
             join crsp.dsf_v2 d on d.permno=q.p and d.dlycaldt=q.d''',{'pairs':pairs});query_count+=1;fetched+=len(raw)
            if len(raw):
                okay=raw.dlyret.notna()&raw.dlyret.ge(-1)&raw.dlyretmissflg.eq('NA')&~raw.dlyretdurflg.fillna('').astype(str).str.startswith('P')&raw.dlydelflg.ne('Y');raw=raw[okay]
                a=cal.get_indexer(pd.to_datetime(raw.dlycaldt));b=raw.permno.map(lookup).to_numpy(int);r[a,b]=raw.dlyret.to_numpy(float)
            logging.info('Daily curve sparse price audit %d/%d pairs',min(begin+20000,len(ii)),len(ii))
        pd.DataFrame(db.query_stats).to_csv(out/'daily_curve_query_timings.csv',index=False)
    finally:db.close()
    m=market.to_numpy(float);r[cash]=0.;r[known_bad]=np.nan
    ar=r-m[:,None];bad=np.vstack([np.zeros((1,len(permnos)),dtype=np.int32),np.cumsum(~np.isfinite(ar),axis=0)])
    cumulative=np.vstack([np.zeros((1,len(permnos))),np.cumsum(np.nan_to_num(ar),axis=0)])
    cashprefix=np.vstack([np.zeros((1,len(permnos)),dtype=np.int32),np.cumsum(cash,axis=0)])
    months=cal.to_period('M');month_values=pd.Index(months.unique());monthidx=month_values.get_indexer(months)
    ng=26;nf=len(permnos);nm=len(month_values);firm_y=np.zeros((ng,nf,69));firm_n=np.zeros((ng,nf));month_y=np.zeros((ng,nm,69));month_n=np.zeros((ng,nm));cash_n=np.zeros(ng)
    directions=['Positive','Negative','Neutral','Unknown'];all_native=0;eligible_native=0
    reader=con.execute('''select version,event_type,direction_evidence,permno,first_reaction_trading_day,count(*) as weight
      from admitted where first_reaction_trading_day is not null group by all''').fetch_record_batch(rows_per_batch=50000)
    for record in reader:
        a=record.to_pandas();t=cal.get_indexer(pd.to_datetime(a.first_reaction_trading_day));j=a.permno.map(lookup).to_numpy(int);w=a.weight.to_numpy(float);all_native+=int(w.sum());lo=t-5;hi=t+64
        l=np.clip(lo,0,n);h=np.clip(hi,0,n);okay=(t>=0)&(lo>=0)&(hi<=n)&((bad[h,j]-bad[l,j])==0)&((cashprefix[h,j]-cashprefix[l,j])==0)
        if not okay.any():continue
        a=a[okay];t=t[okay];j=j[okay];w=w[okay];l=l[okay];eligible_native+=int(w.sum());mi=monthidx[t]
        values=np.column_stack([cumulative[t+k+1,j]-cumulative[l,j] for k in range(-5,64)])
        base=np.where(a.version.eq('B'),13,0);types=a.event_type.map({x:i for i,x in enumerate(CATEGORIES)}).to_numpy(int);direc=a.direction_evidence.map({x:i for i,x in enumerate(directions)}).to_numpy(int)+9
        for group in (base+types,base+direc):
            fc=group*nf+j;mc=group*nm+mi;firm_n+=np.bincount(fc,weights=w,minlength=ng*nf).reshape(ng,nf);month_n+=np.bincount(mc,weights=w,minlength=ng*nm).reshape(ng,nm)
            cash_n+=np.bincount(group,weights=w*((cashprefix[t+64,j]-cashprefix[l,j])>0),minlength=ng)
            for k in range(69):
                firm_y[:,:,k]+=np.bincount(fc,weights=w*values[:,k],minlength=ng*nf).reshape(ng,nf);month_y[:,:,k]+=np.bincount(mc,weights=w*values[:,k],minlength=ng*nm).reshape(ng,nm)
    rows=[]
    for g in range(ng):
        count=firm_n[g].sum()
        if not count:continue
        mean=firm_y[g].sum(axis=0)/count;nf_valid=int((firm_n[g]>0).sum());nm_valid=int((month_n[g]>0).sum())
        sf=firm_y[g]-firm_n[g,:,None]*mean;sm=month_y[g]-month_n[g,:,None]*mean
        variance=((sf*sf).sum(axis=0)*nf_valid/max(1,nf_valid-1)+(sm*sm).sum(axis=0)*nm_valid/max(1,nm_valid-1))/count**2
        se=np.sqrt(variance);df=min(nf_valid,nm_valid)-1;critical=student_t.ppf(1-.05/(2*69*26),df) if df>0 else np.nan
        for k,point in enumerate(range(-5,64)):
            rows.append(dict(version='B' if g>=13 else 'A',curve_group='event_type' if g%13<9 else 'direction_evidence',label=(CATEGORIES+directions)[g%13],point=point,n=int(count),companies=nf_valid,date_blocks=nm_valid,mean=mean[k],standard_error=se[k],ci_low=mean[k]-critical*se[k],ci_high=mean[k]+critical*se[k],cash_continuation_candidates=int(cash_n[g]),inference='conservative company+month union variance; Bonferroni simultaneous 69x26 bands; fixed full-window cohort'))
    curves=pd.DataFrame(rows);curves.to_csv(out/'event_time_car_daily_curves.csv',index=False)
    plot_daily_curves(out,curves)
    marker.write_text(json.dumps(dict(dataset_signature=signature,legacy_boundary_derived_from_executed_next_close_rule=legacy_boundary,cached_daily_observations=int(valid.sum()),conflicting_cached_days=int(conflict.sum()),sparse_pairs_requested=len(ii),sparse_rows_returned=fetched,queries=len(db.query_stats),native_candidates_across_A_B=all_native,full_window_eligible_across_A_B=eligible_native,raw_prices_saved=False,daily_points=69,cohort='complete -5..+63 observed daily path; modeled post-terminal cash continuation excluded from primary curve and retained separately',bands='simultaneous 95% Bonferroni 69x26; conservative company/month union variance; descriptive, no new p-values'),indent=2))


def plot_daily_curves(out,curves):
    """Restore measured daily figures on cache reuse, after endpoint plotting."""
    out=Path(out)
    import matplotlib;matplotlib.use('Agg')
    import matplotlib.pyplot as plt,shutil
    for group,name in [('event_type','event_type_car_curve.png'),('direction_evidence','direction_car_curve.png')]:
        if (out/name).exists():shutil.copyfile(out/name,out/name.replace('.png','_endpoints.png'))
        fig,axes=plt.subplots(1,2,figsize=(16,7))
        for version,ax in zip(('A','B'),axes):
            for label,b in curves[curves.version.eq(version)&curves.curve_group.eq(group)].groupby('label'):
                ax.plot(b.point,b['mean']*100,label=f'{label} (N={b.n.iloc[0]:,})');ax.fill_between(b.point,b.ci_low*100,b.ci_high*100,alpha=.08)
            ax.axvline(0,color='gray',ls='--');ax.set_title(f'{version}: 2010–2025, market-adjusted CAR[-5,t]\nFixed full-window cohort; simultaneous conservative cluster bands');ax.set_xlabel('Actual trading days relative to metadata availability');ax.set_ylabel('CAR (%)');ax.legend(fontsize=6)
        fig.tight_layout();fig.savefig(out/name,dpi=130);plt.close(fig)
    shutil.copyfile(out/'direction_car_curve.png',out/'event_time_car_curve.png')
