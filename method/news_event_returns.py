"""Event labels only: academic economic returns, no portfolio or predictive feature fit."""
import math
import numpy as np
import pandas as pd
from method.delisting_accounting import DelistingAccountingPolicy,AcademicMissingReturnHandler
from method.missing_returns import UnresolvedReturn
from data.collect import build_crsp_flags

WINDOWS={'pre':(-5,-1),'initial':(0,1),'early':(2,5),'medium':(6,21),'late':(22,63)}


def align_events(times,clock):
    times=pd.to_datetime(times,utc=True,errors='coerce');ns=times.astype('int64').to_numpy();valid=times.notna().to_numpy()
    idx=np.searchsorted(clock.closes.asi8,ns,side='right');idx[~valid]=len(clock.sessions)
    good=idx<len(clock.sessions);reaction=np.full(len(times),np.datetime64('NaT'),dtype='datetime64[ns]');reaction[good]=clock.sessions.values[idx[good]]
    execution=np.full(len(times),np.datetime64('NaT'),dtype='datetime64[ns]');ex=idx+1;okay=ex<len(clock.sessions);execution[okay]=clock.sessions.values[ex[okay]]
    local=times.dt.tz_convert('America/New_York').dt.tz_localize(None).dt.normalize().to_numpy();label=np.full(len(times),'availability_unknown',dtype=object)
    for i in np.flatnonzero(good):
        k=idx[i]
        label[i]='non_trading_or_after_market' if local[i]!=reaction[i] else ('pre_market' if ns[i]<clock.opens.asi8[k] else 'intraday_daily_mixed_response')
    observable=pd.DatetimeIndex([clock.closes[k] if ok else pd.NaT for k,ok in zip(np.minimum(idx,len(clock.closes)-1),good)])
    return pd.DataFrame({'first_reaction_trading_day':reaction,'first_fully_observable_close':observable,'first_eligible_execution_day':execution,'reaction_index':np.where(good,idx,-1),'reaction_timing':label})


def prefix(values):return np.vstack([np.zeros((1,values.shape[1])),np.cumsum(values,axis=0)])


def focused_context(db,start,end):
    """Rebuild only a missing-label interval; never persist source price records."""
    from data.news.event_diagnostics import read_label_prices
    from data.news.timestamps import MarketClock
    lo=pd.Timestamp(start);hi=pd.Timestamp(end);members=db.membership(str(lo.date()),str(hi.date()))
    prices=read_label_prices(db,lo,hi,members.permno.unique());rows=len(prices)
    dl=db.delistings(str(lo.date()),str(hi.date()),prices.permno.unique().astype(int).tolist())
    b=db.benchmark(str((lo-pd.Timedelta(days=7)).date()),str(hi.date()));b.datadate=pd.to_datetime(b.datadate)
    market=b.set_index('datadate').prccddiv.astype(float).pct_change(fill_method=None)
    clock=MarketClock(lo,hi+pd.Timedelta(days=40));cal=clock.sessions[clock.sessions<=hi]
    return EventReturnContext(prices,dl,members,cal,market),clock,rows


class EventReturnContext:
    def __init__(self,prices,delistings,members,calendar,market):
        self.calendar=calendar;self.permnos=np.array(sorted(prices.permno.astype(int).unique()));self.lookup={int(p):i for i,p in enumerate(self.permnos)}
        shape=(len(calendar),len(self.permnos));self.shape=shape
        def matrix(c):return prices.pivot(index='dlycaldt',columns='permno',values=c).reindex(index=calendar,columns=self.permnos)
        ret=matrix('dlyret').astype(float);rx=matrix('dlyretx').astype(float);trade=matrix('dlyprc').gt(0)&matrix('tradingstatusflg').eq('A')&matrix('dlydelflg').ne('Y');term=matrix('dlydelflg').eq('Y')
        policy=DelistingAccountingPolicy.from_ciz(prices[prices.dlydelflg.eq('Y')],delistings);flags=build_crsp_flags(prices,delistings)
        r,rx,prepared_trade,term,flags=policy.prepare_panels(ret,rx,trade,term,flags,calendar)
        self.policy=policy;self.audit=[];self.tradable=prepared_trade.fillna(False).astype(bool).to_numpy(dtype=bool)
        values=r.to_numpy(copy=True);bad=(~np.isfinite(values))|(values<-1);credits=np.zeros(shape,dtype=np.int16);owner=np.full(shape,-1,dtype=np.int32);self.cash=np.zeros(shape,dtype=bool);delayed=np.zeros(shape,dtype=bool)
        rawflag=matrix('dlyretmissflg').fillna('').to_numpy();duration=matrix('dlyretdurflg').fillna('').to_numpy()
        for j,p in enumerate(self.permnos):
            handler=AcademicMissingReturnHandler(policy=policy);gap=[];failed=False
            raw_present=prices.loc[prices.permno.eq(p),'dlycaldt'];first=calendar.searchsorted(raw_present.min()) if len(raw_present) else 0
            for i in range(first,len(calendar)):
                d=calendar[i];v=values[i,j]
                special=bool(handler.pending or handler.terminal_pending) or not np.isfinite(v) or str(duration[i,j]).startswith('P') or rawflag[i,j] not in ('','NA') or (int(p) in policy.events and d>=policy.events[int(p)].source_storage_date)
                if not special:continue
                e=policy.events.get(int(p));info=flags.get((d,int(p)),{})
                if not np.isfinite(v) and not handler.pending and not handler.terminal_pending and not (e and d>=e.source_storage_date) and rawflag[i,j]!='MP':continue
                try:
                    if handler.pending or rawflag[i,j]=='MP':
                        a=info.get('action_audit',{})
                        if any(pd.isna(a.get(k)) for k in ('dlyorddivamt','dlynonorddivamt','dlyfacprc','dlydistretflg')) or a.get('dlyorddivamt')!=0 or a.get('dlynonorddivamt')!=0 or a.get('dlyfacprc')!=1 or a.get('dlydistretflg')!='NO':raise UnresolvedReturn('corporate-action evidence missing/nontrivial during ordinary pending mark')
                    obs=handler.process(int(p),d,calendar[max(0,i-1)],v,rx.iloc[i,j],info.get('dlyretmissflg'),info.get('dlyretdurflg'),info.get('dlydelflg')=='Y',info.get('dlyprevdt'),info.get('settlement_return'),info.get('settlement_known_at'))
                    if obs.kind=='stale_valuation':
                        values[i,j]=0.;bad[i,j]=True;gap.append(i);delayed[i,j]=True
                    else:
                        values[i,j]=obs.total;bad[i,j]=False
                        if gap:
                            credits[i,j]=len(gap);owner[gap[0]:i+1,j]=gap[0];delayed[i,j]=True;gap=[]
                        if obs.settlement:
                            values[i+1:,j]=0.;bad[i+1:,j]=False;self.cash[i+1:,j]=True
                            self.audit.append(dict(permno=int(p),date=d,status='verified_terminal_value_then_assumed_zero_interest_cash',event_id=e.event_id if e else None));break
                except UnresolvedReturn as exc:
                    self.audit.append(dict(permno=int(p),date=d,status='unresolved',reason=str(exc)))
                    bad[i,j]=True;values[i,j]=0.
                    if e and d>=e.source_storage_date:bad[i:,j]=True;values[i:,j]=0.;break
                    # Ordinary unverified intervals remain invalid; do not infer a recovery.
                    handler.pending.clear();gap=[]
        clean=np.where(np.isfinite(values),values,0.)
        self.owner=owner;self.bad=prefix(bad.astype(np.int32)-credits);self.delayed=prefix(delayed.astype(np.int32));self.cash_prefix=prefix(self.cash.astype(np.int32))
        self.log=prefix(np.log1p(np.maximum(clean,-1+1e-15)));self.zero=prefix((clean==-1).astype(np.int32));self.sum=prefix(clean)
        self.market=market.reindex(calendar).to_numpy(float);self.market_bad=prefix(np.repeat((~np.isfinite(self.market))[:,None],shape[1],axis=1).astype(np.int32));self.market_prefix=np.r_[0,np.cumsum(np.nan_to_num(self.market))]
        self.ar=prefix(clean-np.nan_to_num(self.market)[:,None])
        # Lagged point-in-time daily SIC/capitalization, never current identifier backfill.
        sic=(matrix('siccd').astype(float)//100).shift(1);self.sic=sic.to_numpy();self.size=matrix('dlycap').astype(float).shift(1).to_numpy();self.permco=matrix('permco').to_numpy()
        member=np.zeros(shape,dtype=bool)
        for row in members.itertuples():
            j=self.lookup.get(int(row.permno))
            if j is not None:member[(calendar>=row.mbrstartdt)&(calendar<=row.mbrenddt),j]=True
        # Industry label is a known-before-session SIC2. Peers use daily historical membership.
        raw=ret.mask(matrix('dlyretdurflg').fillna('').apply(lambda c:c.astype(str).str.startswith('P'))).to_numpy();peer_good=member&np.isfinite(raw)&~bad
        industry=np.full(shape,np.nan)
        for code in np.unique(self.sic[np.isfinite(self.sic)]):
            g=(self.sic==code);valid=peer_good&g;tot=np.where(valid,raw,0).sum(axis=1);n=valid.sum(axis=1)
            den=n[:,None]-valid.astype(int);num=tot[:,None]-np.where(valid,raw,0.)
            with np.errstate(divide='ignore',invalid='ignore'):bench=num/den
            industry=np.where(g&(den>=5),bench,industry)
        self.industry_ar=prefix(clean-np.nan_to_num(industry));self.industry_bad=prefix((~np.isfinite(industry)).astype(np.int32))
        vol=pd.DataFrame(ret.to_numpy()-self.market[:,None],index=calendar).mask(matrix('dlyretdurflg').fillna('').apply(lambda c:c.astype(str).str.startswith('P')).to_numpy()).rolling(60,min_periods=40).std().shift(1)
        self.vol=vol.to_numpy()

    def windows(self,events,clock):
        out=events[['event_id','permno','event_type','direction_evidence','first_source','ravenpack_ess','ess_missing','relevance','novelty','pit_grade','metadata_pit_grade','event_type_pit_grade']].copy()
        a=align_events(events.first_available_at,clock);out=pd.concat([out.reset_index(drop=True),a],axis=1)
        idx=a.reaction_index.to_numpy();col=events.permno.map(self.lookup).fillna(-1).astype(int).to_numpy();good=(idx>=0)&(idx<len(self.calendar))&(col>=0)
        safeidx=np.clip(idx,0,len(self.calendar)-1);c=np.clip(col,0,len(self.permnos)-1)
        out['pre_event_volatility']=np.where(good,self.vol[safeidx,c],np.nan);out['industry']=np.where(good,self.sic[safeidx,c],np.nan);out['company_size']=np.where(good,self.size[safeidx,c],np.nan);out['permco']=np.where(good,self.permco[safeidx,c],np.nan)
        def label(name,left,right):
            lo=idx+left;hi=idx+right;valid=good&(lo>=0)&(hi<len(self.calendar));l=np.clip(lo,0,len(self.calendar)-1);h=np.clip(hi+1,0,len(self.calendar))
            count=self.bad[h,c]-self.bad[l,c];boundary=self.owner[l,c];valid&=(count==0)&((boundary<0)|(boundary>=l))
            if name.startswith('future'):
                entry=np.clip(idx+1,0,len(self.calendar)-1);valid&=(idx+1<len(self.calendar))&self.tradable[entry,c]
            valid&=~self.cash[l,c]
            marketbad=self.market_bad[h,c]-self.market_bad[l,c]
            delaydays=self.delayed[h,c]-self.delayed[l,c]
            validmarket=valid&(marketbad==0)&(delaydays==0)
            out[f'{name}_status']=np.where(~good,'timestamp_or_mapping_unresolved',np.where((lo<0)|(hi>=len(self.calendar)),'boundary_censored',np.where(~valid,'return_interval_unresolved',np.where(delaydays>0,'economic_HPR_only_daily_CAR_unresolved',np.where(~validmarket,'market_benchmark_missing','complete_economic_window')))))
            wealth=np.exp(self.log[h,c]-self.log[l,c])-1;wealth=np.where((self.zero[h,c]-self.zero[l,c])>0,-1.,wealth)
            out[f'{name}_end_date']=pd.to_datetime(np.where((hi>=0)&(hi<len(self.calendar)),self.calendar.values[np.clip(hi,0,len(self.calendar)-1)],np.datetime64('NaT')))
            out[f'{name}_hpr']=np.where(valid,wealth,np.nan);out[f'{name}_economic_ledger_market_car']=np.where(valid&(marketbad==0),self.ar[h,c]-self.ar[l,c],np.nan); out[f'{name}_market_car']=np.where(validmarket,self.ar[h,c]-self.ar[l,c],np.nan)
            ibad=self.industry_bad[h,c]-self.industry_bad[l,c];out[f'{name}_industry_car']=np.where(valid&(delaydays==0)&(ibad==0),self.industry_ar[h,c]-self.industry_ar[l,c],np.nan)
            out[f'{name}_delayed_valuation_days']=self.delayed[h,c]-self.delayed[l,c];out[f'{name}_cash_days']=self.cash_prefix[h,c]-self.cash_prefix[l,c]
        for name,(left,right) in WINDOWS.items():label(name,left,right)
        # First eligible execution is t+1 close: forward P&L starts t+2, not announcement close.
        for horizon in (1,5,21,63):label(f'future{horizon}',2,1+horizon)
        for point in (-5,-1,1,5,21,63):
            lo=idx-5;hi=idx+point;l=np.clip(lo,0,len(self.calendar)-1);h=np.clip(hi+1,0,len(self.calendar))
            valid=good&(lo>=0)&(hi<len(self.calendar))&((self.bad[h,c]-self.bad[l,c])==0)&((self.owner[l,c]<0)|(self.owner[l,c]>=l))&((self.market_bad[h,c]-self.market_bad[l,c])==0)&((self.delayed[h,c]-self.delayed[l,c])==0)&~self.cash[l,c]
            out['curve_'+str(point).replace('-','m')]=np.where(valid,self.ar[h,c]-self.ar[l,c],np.nan)
        out['initial_reaction_z']=out.initial_market_car/(out.pre_event_volatility*np.sqrt(2))
        z=out.initial_reaction_z;out['initial_reaction_group']=np.select([z.gt(1),z.lt(-1),z.notna()],['Strong Positive','Strong Negative','Weak'],default='Unknown')
        out['year']=pd.to_datetime(events.first_seen_date.reset_index(drop=True)).dt.year.astype('Int64') if 'first_seen_date' in events else pd.to_datetime(events.get('first_seen_at',events.first_available_at).reset_index(drop=True),utc=True).dt.tz_convert('America/New_York').dt.year.astype('Int64');out['split']=np.where(out.year.le(2021).fillna(False),'2010_2021','2022_2025_previously_observed')
        return out
