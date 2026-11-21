"""Exchange-calendar alignment; no hardcoded close hour or DST offsets."""
import pandas as pd
import exchange_calendars as xc


class MarketClock:
    def __init__(self, start, end):
        self.schedule = xc.get_calendar('XNYS', start=str(pd.Timestamp(start).date()),
                                        end=str(pd.Timestamp(end).date())).schedule
        self.opens = pd.DatetimeIndex(pd.to_datetime(self.schedule.open, utc=True))
        self.closes = pd.DatetimeIndex(pd.to_datetime(self.schedule.close, utc=True))
        self.sessions = pd.DatetimeIndex(self.schedule.index).tz_localize(None)

    def align(self, timestamp):
        if pd.isna(timestamp):
            return dict(session_label='availability_unknown', signal_session=pd.NaT, earliest_execution_session=pd.NaT,
                        available_at_et=pd.NaT, minutes_to_signal_close=None)
        t = pd.Timestamp(timestamp)
        if t.tzinfo is None: raise ValueError('Timestamp must have timezone')
        t = t.tz_convert('UTC'); local = t.tz_convert('America/New_York'); date = local.tz_localize(None).normalize()
        if date in self.sessions:
            i = self.sessions.get_loc(date)
            label = 'pre_market' if t < self.opens[i] else ('intraday' if t < self.closes[i] else 'after_hours')
        else: label = 'non_trading'
        i = self.closes.searchsorted(t, side='right')  # At-close arrivals conservatively use next signal.
        signal = self.sessions[i] if i < len(self.sessions) else pd.NaT
        execution = self.sessions[i+1] if i+1 < len(self.sessions) else pd.NaT
        return dict(session_label=label, signal_session=signal, earliest_execution_session=execution,
                    available_at_et=local, minutes_to_signal_close=(self.closes[i]-t).total_seconds()/60 if i<len(self.closes) else None)

    def elapsed(self, first, last):
        if pd.isna(first) or pd.isna(last) or last < first:
            return {'elapsed_calendar_seconds': None, 'elapsed_trading_seconds': None}
        a,b = pd.Timestamp(first),pd.Timestamp(last)
        seconds = sum(max(0., (min(b,c)-max(a,o)).total_seconds()) for o,c in zip(self.opens,self.closes))
        return {'elapsed_calendar_seconds': (b-a).total_seconds(), 'elapsed_trading_seconds': seconds}
