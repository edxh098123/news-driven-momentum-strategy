"""Method A — Academic Return Ledger. Economic value is not an executable price.

The frozen generic engine is reused through a terminal-event adapter. Ordinary MP/P1
handling remains in MissingReturnHandler. No terminal row can be counted twice.
"""
from dataclasses import dataclass,field,asdict
import hashlib,json,math
import numpy as np
import pandas as pd
from .missing_returns import MissingReturnHandler,Observation,UnresolvedReturn
from .engine import run as original_run,PathIncomplete


class DelistingUnresolved(UnresolvedReturn):pass


def day(x):
    return pd.Timestamp(x).normalize() if x is not None and pd.notna(x) else pd.NaT


def number(x):
    return float(x) if x is not None and pd.notna(x) else float('nan')


def valid_return(x):return math.isfinite(number(x)) and number(x)>=-1


@dataclass(frozen=True)
class DelistingEvent:
    permno:int
    last_regular_trading_date:pd.Timestamp
    last_regular_price:float
    delisting_effective_date:pd.Timestamp
    delisting_return_period_start:pd.Timestamp
    delisting_return_period_end:pd.Timestamp
    subsequent_price_date:pd.Timestamp
    subsequent_price:float
    economic_recognition_date:pd.Timestamp
    source_record_available_at:pd.Timestamp
    source_storage_date:pd.Timestamp
    economic_return:float
    price_return:float
    valuation_method:str
    verified:bool
    evidence:str
    is_executable_price:bool=False
    format:str='CIZ'
    ciz_already_inclusive:bool=True
    status:str='verified_economic_return'
    stock_deliveries:dict=field(default_factory=dict)
    cash_per_share:float|None=None

    @property
    def event_id(self):
        raw=(self.permno,str(self.delisting_return_period_start),str(self.delisting_return_period_end),self.format)
        return hashlib.sha256(json.dumps(raw).encode()).hexdigest()[:24]

    def record(self):return {**asdict(self),'event_id':self.event_id,'economic_not_execution':True}


def compose_legacy(regular,delisting,regular_start,regular_end,delisting_start,delisting_end,*,regular_already_booked=False):
    """Composite ONLY explicitly contiguous, nonoverlapping, unbooked intervals."""
    if not valid_return(regular) or not valid_return(delisting):raise DelistingUnresolved('Legacy return missing/invalid')
    a,b,c,d=map(day,(regular_start,regular_end,delisting_start,delisting_end))
    if any(pd.isna(x) for x in (a,b,c,d)) or not a<b==c<d:raise DelistingUnresolved('Legacy periods not verified contiguous/nonoverlapping')
    if regular_already_booked:raise DelistingUnresolved('Regular interval already booked; do not compound it twice')
    return (1+regular)*(1+delisting)-1


class AcademicReturnLedger:
    """Independent value/cash/inventory journal; supports cash and verified stock terms."""
    def __init__(self,cash=0.,positions=None):
        self.cash=float(cash);self.positions=dict(positions or {});self.recognized=set();self.journal=[]

    def settle(self,event,date,*,cash_value=None,stock_values=None):
        if not event.verified or not valid_return(event.economic_return):raise DelistingUnresolved('No verified terminal outcome')
        if day(date)!=event.economic_recognition_date:raise DelistingUnresolved('Wrong economic recognition date')
        if event.event_id in self.recognized:raise DelistingUnresolved('Duplicate economic event')
        if event.permno not in self.positions:raise DelistingUnresolved('No historically held economic position')
        old=float(self.positions[event.permno]);pnl=old*event.economic_return;remaining=old+pnl
        stock_values=dict(stock_values or {})
        if event.stock_deliveries and not stock_values:raise DelistingUnresolved('Verified stock terms require stock inventory, not automatic cash conversion')
        cash_value=remaining-sum(stock_values.values()) if cash_value is None else float(cash_value)
        if not np.isclose(cash_value+sum(stock_values.values()),remaining,atol=1e-10):raise DelistingUnresolved('Consideration does not reconcile')
        before=self.cash+sum(self.positions.values());self.positions.pop(event.permno)
        for p,v in stock_values.items():self.positions[int(p)]=self.positions.get(int(p),0.)+float(v)
        self.cash+=cash_value;after=self.cash+sum(self.positions.values())
        if not np.isclose(after-before,pnl,atol=1e-10):raise DelistingUnresolved('Cash/equity reconciliation failed')
        self.recognized.add(event.event_id)
        row={**event.record(),'date':day(date),'position_value':old,'economic_pnl':pnl,'cash_value':cash_value,
             'stock_values':stock_values,'nav_before':before,'nav_after':after,'execution_feasibility':'unverified'}
        self.journal.append(row);return row


class DelistingAccountingPolicy:
    name='Method A — Academic Return Ledger'
    def __init__(self,events=()):
        self.events={}
        for e in events:
            if e.permno in self.events:raise DelistingUnresolved('Multiple terminal episodes require explicit security-identity review')
            self.events[e.permno]=e

    @classmethod
    def from_ciz(cls,terminal_rows,delistings):
        """Verify return inclusion and price/amount dates, never assume that an index date
        is a quote date. PRCF date/price reconciliation is a sufficient verified case;
        unknown/stock-only consideration remains unresolved without separate terms.
        """
        events=[]
        for r in terminal_rows.to_dict('records'):
            p=int(r['permno']);stored=day(r['dlycaldt']);start=day(r.get('dlyprevdt'))
            matches=delistings[delistings.permno.eq(p)&pd.to_datetime(delistings.deldlydt).eq(stored)] if len(delistings) else pd.DataFrame()
            dl=matches.iloc[0].to_dict() if len(matches)==1 else {}
            last=number(dl.get('deldtprc'));sub=number(dl.get('delnextprc'));amtdate=day(dl.get('delamtdt'));nextdate=day(dl.get('delnextdt'))
            ret=number(r.get('dlyret'));retx=number(r.get('dlyretx'));dlret=number(dl.get('delret'))
            effect=day(dl.get('delistingdt'));end=pd.NaT;verified=False
            fallback=not valid_return(ret) and valid_return(dlret) and not valid_return(retx)
            if fallback:ret=dlret;retx=dlret
            reason='unverified_terminal_period_or_consideration'
            included=not fallback and valid_return(ret) and valid_return(dlret) and np.isclose(ret,dlret,rtol=0,atol=5.1e-7)
            if len(matches)==1 and (included or fallback) and dl.get('delretmisstype')=='NA' and valid_return(retx):
                if dl.get('delpaymenttype')=='PRCF' and pd.notna(nextdate) and nextdate==amtdate and pd.notna(start) and nextdate>start and last>0 and sub>=0 and number(dl.get('deldivamt'))==0:
                    # delamt date denotes the value date; deldlydt is only the storage convention.
                    ratio=sub/last-1
                    if np.isclose(ret,ratio,rtol=0,atol=5.1e-7) and np.isclose(retx,ret,rtol=0,atol=5.1e-7):
                        end=amtdate;verified=True;reason='CIZ dlyret=delret; PRCF amount/next-price dates agree; price ratio reconciles, no extra dividends'
            # Do not guess dates, classify valid but unresolved returns as missing outcomes,
            # or replace a known actual return with an empirical loss haircut.
            if fallback and verified:reason=reason.replace('CIZ dlyret=delret','Missing daily return: verified CRSP delret fallback')
            status='verified_economic_return' if verified else ('missing_terminal_value' if not valid_return(ret) and not valid_return(dlret) else 'unresolved_period_or_terms')
            events.append(DelistingEvent(p,start,last,effect,start,end,nextdate,sub,end,pd.NaT,stored,ret,retx,
              ('verified_CRSP_delret_fallback' if fallback else 'verified_CIZ_terminal_return') if verified else 'unresolved',verified,
              reason+'; source=crsp.dsf_v2 + crsp.stkdelists; source availability timestamp not supplied',
              ciz_already_inclusive=included,status=status))
        return cls(events)

    def prepare_panels(self,returns,price_returns,tradable,terminal,flags,calendar):
        """Return copies; reroute included economic returns once to verified period end.
        Pending book valuations are NOT confirmed zero market returns or executions.
        """
        ret=returns.copy();rx=price_returns.copy();trade=tradable.copy();term=terminal.copy();audit={k:dict(v) for k,v in flags.items()}
        for p,e in self.events.items():
            if p not in ret.columns:continue
            stopped=calendar[calendar>=e.source_storage_date];trade.loc[stopped,p]=False;term.loc[stopped,p]=False
            if not e.verified:
                if e.status=='missing_terminal_value':term.at[e.source_storage_date,p]=True
                continue
            if e.stock_deliveries:raise DelistingUnresolved('Stock delivery needs explicit inventory-transfer adapter; cannot cash-convert')
            i=calendar.searchsorted(e.economic_recognition_date)
            if i>=len(calendar):continue
            posting=calendar[i]
            if e.economic_recognition_date<e.source_storage_date:raise DelistingUnresolved('Economic end precedes terminal storage: explicit retrospective ledger revision required')
            if not e.ciz_already_inclusive and e.format=='CIZ' and e.valuation_method!='verified_CRSP_delret_fallback':raise DelistingUnresolved('CIZ inclusion not verified')
            # Preserve input raw evidence in e; never multiply its delret onto dlyret again.
            for d in calendar[(calendar>=e.source_storage_date)&(calendar<=posting)]:
                ret.at[d,p]=np.nan;rx.at[d,p]=np.nan
                audit[(d,p)]={**audit.get((d,p),{}),'academic_event_id':e.event_id,'academic_posting_date':posting}
            ret.at[posting,p]=e.economic_return;rx.at[posting,p]=e.price_return;term.at[posting,p]=True
        return ret,rx,trade,term,audit


class AcademicMissingReturnHandler(MissingReturnHandler):
    """Reuse ordinary missing-return processing; terminal receivables have separate state."""
    require_action_audit=True
    record_positions=True
    def __init__(self,scenario=None,max_stale_sessions=10,policy=None):
        super().__init__(scenario,max_stale_sessions);self.policy=policy or DelistingAccountingPolicy()
        self.terminal_pending={};self.recognized=set();self.terminal_marks=[];self.daily_snapshots={}

    def process(self,permno,date,previous_date,total,ex_dividend,missing_flag,duration,delisted,previous_price_date=None,settlement_return=None,settlement_known_at=None):
        e=self.policy.events.get(int(permno));date=day(date)
        if date not in self.daily_snapshots:
            self.daily_snapshots[date]={'terminal_pending':dict(self.terminal_pending),'recognized':set(self.recognized),'terminal_marks':list(self.terminal_marks)}
        if e and date>=e.source_storage_date:
            if not e.verified:
                if e.status=='missing_terminal_value':
                    if e.event_id in self.recognized:raise DelistingUnresolved('Duplicate economic event')
                    obs=super().process(permno,date,previous_date,total,ex_dividend,missing_flag,duration,delisted,previous_price_date,settlement_return,settlement_known_at)
                    if obs.settlement:self.recognized.add(e.event_id)
                    return obs
                raise DelistingUnresolved(f'{date.date()} unresolved economic period/terms for {permno}; no haircut of an existing actual return')
            if e.event_id in self.recognized:raise DelistingUnresolved('Duplicate delisting return recognition')
            if permno in self.pending:raise DelistingUnresolved('Terminal interval overlaps unresolved ordinary price gap')
            if pd.Timestamp(previous_date)<e.delisting_return_period_start:raise DelistingUnresolved('Terminal position not valued through period start')
            base={**e.record(),'date':date,'scenario':self.scenario,'assumed':False,'is_executable_price':False,'execution_feasibility':'unverified'}
            if date<e.economic_recognition_date:
                self.terminal_pending[permno]=e.event_id;self.terminal_marks.append(date)
                self.events.append({**base,'kind':'academic_terminal_pending','confirmed_return':None})
                return Observation(0.,0.,'stale_valuation')
            self.terminal_pending.pop(permno,None);self.recognized.add(e.event_id)
            self.events.append({**base,'kind':'academic_terminal_recognition','confirmed_return':e.economic_return})
            return Observation(e.economic_return,e.price_return,'academic_terminal_recognition',True,False)
        if delisted:
            # A terminal return cannot silently bypass Method A just because it is finite.
            raise DelistingUnresolved(f'{date.date()} Method A requires verified terminal period evidence for {permno}')
        return super().process(permno,date,previous_date,total,ex_dividend,missing_flag,duration,delisted,previous_price_date,settlement_return,settlement_known_at)


def _reserve_targets(target,positions,nav,can_trade,cost,limits):
    """Execution fill constraint only: reserve locked economic claims without changing
    the selected names or their original target weights, or leveraging the opposite leg.
    """
    idx=positions.index.union(target.index);old=positions.reindex(idx,fill_value=0.)
    w=target.reindex(idx,fill_value=0.);fixed=~can_trade.reindex(idx,fill_value=False)
    locked=old.where(fixed,0.)
    def adjusted(equity):
        result=w.copy()
        for sign,limit in ((1,limits[0]),(-1,limits[1])):
            wanted=(w.where(~fixed,0.)*sign).clip(lower=0).sum()*equity
            reserved=(locked*sign).clip(lower=0).sum()
            scale=min(1.,max(0.,limit*equity-reserved)/wanted) if wanted else 1.
            result.loc[(w*sign>0)&~fixed]*=scale
        desired=(result*equity).where(~fixed,old)
        return result,desired
    low,high=0.,nav
    for _ in range(60):
        mid=(low+high)/2;_,desired=adjusted(mid)
        if mid+cost*(desired-old).abs().sum()>nav:high=mid
        else:low=mid
    result,_=adjusted(low)
    return result.loc[target.index]


def run_academic(returns,tradable,members,news,calendar,closes,start,end,**kwargs):
    """Compose mark and execution phases using the unchanged frozen engine.

    No pricing, fee, drift or signal-ranking formula is copied. Tiny one-session core
    calls share state. Mark phase accrues returns/borrow exactly once; execution phase
    has no second market return or borrow accrual. Only terminal-unsettled executions
    receive a disclosed capital-reservation constraint.
    """
    import copy
    from .signals import formation_dates
    if not isinstance(news,dict):raise ValueError('Method A News runner requires precomputed historical scores')
    if kwargs.get('kind','price') in ('price','covered_price'):raise ValueError('Frozen Price strategies must continue using their existing engine')
    handler=kwargs.pop('missing_handler',None)
    if not isinstance(handler,AcademicMissingReturnHandler):raise ValueError('News backtests require Method A handler')
    limits=kwargs.pop('academic_leg_limits',(1.,1.))
    checkpoint=kwargs.pop('checkpoint',None);observer=kwargs.pop('observer',None)
    transform=kwargs.pop('target_transform',None);schedule=kwargs.pop('formation_schedule',None)
    forms=set(formation_dates(calendar,kwargs.get('frequency','monthly')) if schedule is None else schedule)
    flags=kwargs.pop('crsp_flags',{});terminal=kwargs.pop('delisted',None);rx=kwargs.pop('price_returns',returns)
    kwargs.pop('frequency',None)
    dates=calendar[(calendar>=pd.Timestamp(start))&(calendar<=pd.Timestamp(end))]
    nav=1.;positions=pd.Series(dtype=float);pending=None;previous=None;rows=[];diags=[]
    if checkpoint:
        nav=checkpoint['nav'];positions=checkpoint['position'].copy();pending=copy.deepcopy(checkpoint['pending']);previous=checkpoint['prev_date']
        rows=copy.deepcopy(checkpoint['rows']);diags=copy.deepcopy(checkpoint['diagnostics'])
        handler.pending=copy.deepcopy(checkpoint['handler_pending']);handler.events=copy.deepcopy(checkpoint['handler_events'])
        state=checkpoint.get('academic_state',{})
        handler.terminal_pending=dict(state.get('terminal_pending',{}));handler.recognized=set(state.get('recognized',set()));handler.terminal_marks=list(state.get('terminal_marks',[]))
        dates=dates[dates>=checkpoint['date']]
    zeros=pd.DataFrame(0.,index=calendar,columns=returns.columns)
    def cp(date,capital,pos,order,prev,h):
        return dict(date=date,nav=capital,position=pos.copy(),pending=copy.deepcopy(order),prev_date=prev,
          rows=[],diagnostics=[],handler_pending=copy.deepcopy(h.pending),handler_events=copy.deepcopy(h.events))
    for date in dates:
        before=nav;prior=positions.copy();mark={};execution={};new_order=[None]
        saved=cp(date,nav,positions,pending,previous,handler)
        saved.update(rows=list(rows),diagnostics=list(diags),academic_state={'terminal_pending':dict(handler.terminal_pending),'recognized':set(handler.recognized),'terminal_marks':list(handler.terminal_marks)})
        one=pd.DatetimeIndex([date])
        def marked(d,old,pos,pnl,capital,initial):mark.update(position=pos,nav=capital,pnl=pnl)
        try:
            try:
                fm,dm=original_run(returns,tradable,members,news,one,closes,str(date.date()),str(date.date()),
                  **{k:v for k,v in kwargs.items() if k not in ('borrow','post_fee_targets','fully_funded')},borrow=kwargs.get('borrow',.01),
                  price_returns=rx,delisted=terminal,crsp_flags=flags,missing_handler=handler,
                  checkpoint=cp(date,nav,positions,None,previous,handler),formation_schedule=[],observer=marked)
            except PathIncomplete as exc:
                if str(exc).startswith('Unresolved stale holdings at end') and date<dates[-1] and len(exc.frame):fm,dm=exc.frame,exc.diagnostics
                else:raise
            nav=mark['nav'];positions=mark['position']
            if pending is not None:
                target,formation=pending
                if handler.pending and handler.require_action_audit:
                    idx=positions.index.union(target.index)
                    if ((target.reindex(idx,fill_value=0.)*nav-positions.reindex(idx,fill_value=0.)).abs()>1e-12).any():
                        raise UnresolvedReturn('Cannot safely rebalance during ordinary pending valuation')
                if handler.terminal_pending:
                    original=target.copy();target=_reserve_targets(target,positions,nav,tradable.loc[date],kwargs.get('cost',.001),limits)
                    if not target.equals(original):diags.append(dict(execution=date,formation=formation,reason='Method A locked-claim capital reserve; selection/original targets unchanged',original_targets=original.to_dict(),actual_fill_targets=target.to_dict()))
                pending=(target,formation)
            quote=tradable.copy(deep=False)
            if handler.pending:
                quote=tradable.copy();quote.loc[date,list(handler.pending)]=False
            def formed(d,t,r):
                t=transform(d,t,rows+r) if transform else t
                new_order[0]=(t.copy(),d);return t
            def executed(d,old,pos,pnl,capital,initial):
                execution.update(position=pos,nav=capital)
                if observer is not None:observer(d,prior,pos.copy(),mark['pnl'].copy(),capital,before)
            clean=MissingReturnHandler()
            fe,de=original_run(zeros,quote,members,news,one,closes,str(date.date()),str(date.date()),
              **{k:v for k,v in kwargs.items() if k!='borrow'},borrow=0.,price_returns=zeros,
              delisted=None,crsp_flags={},missing_handler=clean,checkpoint=cp(date,nav,positions,pending,date,clean),
              formation_schedule=[date] if date in forms else [],target_transform=formed,observer=executed)
            fee=fe.iloc[-1].trade_cost*nav;turn=fe.iloc[-1].turnover*nav/before
            nav=execution['nav'];positions=execution['position'];pending=new_order[0]
            row=fm.iloc[-1].to_dict();row.update(date=date,net=nav/before-1,trade_cost=fee/before,turnover=turn,
                gross_exposure=positions.abs().sum()/nav,net_exposure=positions.sum()/nav,
                pending_valuation=bool(handler.pending or handler.terminal_pending),terminal_pending_valuation=bool(handler.terminal_pending),accounting_policy='method_a_academic_return_ledger')
            rows.append(row);diags.extend(dm.to_dict('records'));diags.extend(de.to_dict('records'));previous=date
        except (PathIncomplete,UnresolvedReturn) as exc:
            error=PathIncomplete(str(exc),rows,diags);error.checkpoint=saved
            raise error from exc
    if handler.pending or handler.terminal_pending:raise PathIncomplete('Unresolved economic positions at study end',rows,diags)
    return pd.DataFrame(rows).set_index('date'),pd.DataFrame(diags)
