"""Official FOMC / Employment Situation release calendar (News Impact v1.1, Stage A).

Dates come only from official pages: Federal Reserve meeting calendars and statement
pages, and BLS archive links that are verified against ALFRED PAYEMS vintages.
A missing or contradictory item stays unverified. No date is inferred from rules.
"""
import csv
import hashlib
import io
import logging
import re
import subprocess
import time
from pathlib import Path
import pandas as pd

FED = 'https://www.federalreserve.gov'
CURRENT_CALENDAR = FED + '/monetarypolicy/fomccalendars.htm'
HISTORICAL_CALENDAR = FED + '/monetarypolicy/fomchistorical{year}.htm'
ALFRED_CSV = 'https://alfred.stlouisfed.org/graph/alfredgraph.csv?id=PAYEMS&vintage_date={date}'
MONTHS = {m: i for i, m in enumerate(['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
                                      'September', 'October', 'November', 'December'], 1)}


def fetch_url(url, pause=0.4, attempts=2):
    """Plain public GET. Returns (status, text); status 0 = network timeout/error.

    curl's default client identification; one retry for network errors only. HTTP refusals are
    returned as-is, never worked around.
    """
    status, body = 0, ''
    for attempt in range(attempts):
        # curl --max-time bounds the whole transfer; a slowly dripping response cannot hang the build.
        done = subprocess.run(['curl', '-sS', '-L', '--max-time', '45', '-w', '\n%{http_code}', url],
                              capture_output=True, text=True, errors='replace')
        text, _, code = done.stdout.rpartition('\n')
        status = int(code) if code.strip().isdigit() else 0
        if done.returncode == 0 and status:
            body = text if status == 200 else ''
            break
        status, body = 0, ''
        time.sleep(3 * (attempt + 1))
    logging.info('fetch %s status=%s bytes=%d', url, status, len(body))
    time.sleep(pause)
    return status, body


def _statement_links(block):
    return sorted(set(re.findall(r'/newsevents/pressreleases/monetary(\d{8})a\.htm', block)))


def _flags(block):
    return dict(has_sep=bool(re.search(r'(?i)SEPcompilation|fomcprojtabl|Projection Materials', block)),
                has_press_conference=bool(re.search(r'fomcpresconf\d{8}', block)))


def parse_current_calendar(html, url=CURRENT_CALENDAR):
    """Meeting blocks of fomccalendars.htm. '*' marks a Summary of Economic Projections."""
    rows = []
    parts = re.split(r'(\d{4}) FOMC Meetings</a>', html)
    for year, body in zip(parts[1::2], parts[2::2]):
        for block in re.split(r'<div class="[^"]*fomc-meeting"', body)[1:]:
            month = re.search(r'fomc-meeting__month[^>]*><strong>([^<]+)</strong>', block)
            dates = re.search(r'fomc-meeting__date[^>]*>([^<]+)<', block)
            if not month or not dates:
                continue
            label = dates.group(1).strip()
            links = _statement_links(block)
            flags = _flags(block)
            flags['has_sep'] = flags['has_sep'] or label.endswith('*')
            rows.append(dict(calendar_year=int(year), meeting_label=f'{month.group(1).strip()} {label}',
                             scheduled=not re.search(r'(?i)unscheduled|notation vote', label),
                             cancelled=bool(re.search(r'(?i)cancel', label)),
                             statement_dates=';'.join(links), calendar_url=url, **flags))
    return pd.DataFrame(rows)


def parse_historical_calendar(html, year, url=None):
    """Panels of fomchistorical<year>.htm, e.g. 'March 14-15 Meeting - 2017'."""
    url = url or HISTORICAL_CALENDAR.format(year=year)
    rows = []
    pieces = re.split(r'<h5 class="panel-heading[^"]*">', html)
    for piece in pieces[1:]:
        heading = piece.split('<', 1)[0].strip()
        if not heading.endswith(f'- {year}'):
            continue
        block = piece.split('<h5 class="panel-heading', 1)[0]
        rows.append(dict(calendar_year=int(year), meeting_label=heading,
                         scheduled=not re.search(r'(?i)unscheduled|notation vote|conference call', heading),
                         cancelled=bool(re.search(r'(?i)cancel', heading)),
                         statement_dates=';'.join(_statement_links(block)), calendar_url=url, **_flags(block)))
    return pd.DataFrame(rows)


def parse_statement_page(html):
    """Release date and printed release time of an FOMC statement page."""
    date = re.search(r'class="article__time"[^>]*>([^<]+)<', html)
    release = re.search(r'class="releaseTime"[^>]*>\s*([^<]+)', html)
    text = re.sub(r'\s+', ' ', release.group(1)).strip() if release else ''
    clock = re.search(r'(?i)for release at (\d{1,2}):(\d{2})\s*([ap])\.?m\.?\s*(E[SD]T)?', text)
    stated = None
    if clock:
        hour = int(clock.group(1)) % 12 + (12 if clock.group(3).lower() == 'p' else 0)
        stated = f'{hour:02d}:{clock.group(2)}'
    page_date = pd.to_datetime(date.group(1).strip(), format='%B %d, %Y', errors='coerce') if date else pd.NaT
    return dict(page_date=page_date, release_text=text, stated_time_et=stated)


def last_observation(csv_text):
    """Latest observation month in an ALFRED vintage CSV (value '.' means missing)."""
    frame = pd.read_csv(io.StringIO(csv_text))
    if frame.shape[1] < 2 or frame.empty:
        return pd.NaT
    frame = frame[pd.to_numeric(frame.iloc[:, 1], errors='coerce').notna()]
    return pd.to_datetime(frame.iloc[:, 0]).max() if len(frame) else pd.NaT


def verify_employment_release(reference_month, release_date, fetch=fetch_url):
    """The vintage at the release date must contain the reference month; the day before must not."""
    reference = pd.Period(reference_month, 'M')
    before = (pd.Timestamp(release_date) - pd.Timedelta(days=1)).date()
    urls = {k: ALFRED_CSV.format(date=d) for k, d in (('on', pd.Timestamp(release_date).date()), ('before', before))}
    observed = {}
    for key, url in urls.items():
        status, body = fetch(url)
        observed[key] = last_observation(body) if status == 200 and body else pd.NaT
    on = pd.Period(observed['on'], 'M') if pd.notna(observed['on']) else None
    prior = pd.Period(observed['before'], 'M') if pd.notna(observed['before']) else None
    ok = on is not None and prior is not None and on == reference and prior < reference
    return dict(verification_url=urls['on'], verification_prior_url=urls['before'],
                alfred_last_obs_on_release=str(on) if on else None, alfred_last_obs_day_before=str(prior) if prior else None,
                verification_status='verified_alfred_vintage' if ok else 'not_verified')


def build_fomc(years, fetch=fetch_url):
    pages, frames = [], []
    status, html = fetch(CURRENT_CALENDAR)
    pages.append(dict(url=CURRENT_CALENDAR, status=status, sha256=hashlib.sha256(html.encode()).hexdigest()))
    current = parse_current_calendar(html) if status == 200 else pd.DataFrame()
    covered = set(current.calendar_year) if len(current) else set()
    if len(current):
        frames.append(current)
    for year in years:
        if year in covered:
            continue
        url = HISTORICAL_CALENDAR.format(year=year)
        status, html = fetch(url)
        pages.append(dict(url=url, status=status, sha256=hashlib.sha256(html.encode()).hexdigest()))
        if status == 200:
            frames.append(parse_historical_calendar(html, year, url))
    meetings = pd.concat(frames, ignore_index=True)
    meetings = meetings[meetings.calendar_year.isin(years)].reset_index(drop=True)
    rows = []
    for m in meetings.to_dict('records'):
        dates = [d for d in m['statement_dates'].split(';') if d]
        if not dates:
            rows.append({**m, 'release_date': pd.NaT, 'statement_url': None, 'stated_time_et': None,
                         'release_text': None, 'page_date_matches_link': None})
            continue
        for d in dates:
            url = f'{FED}/newsevents/pressreleases/monetary{d}a.htm'
            status, html = fetch(url)
            pages.append(dict(url=url, status=status, sha256=hashlib.sha256(html.encode()).hexdigest()))
            page = parse_statement_page(html) if status == 200 else dict(page_date=pd.NaT, release_text=None, stated_time_et=None)
            link_date = pd.Timestamp(d)
            rows.append({**m, 'release_date': link_date, 'statement_url': url, 'stated_time_et': page['stated_time_et'],
                         'release_text': page['release_text'], 'page_date_matches_link': bool(page['page_date'] == link_date)})
    out = pd.DataFrame(rows)
    out['event_code'] = 'M1'
    out['event_name'] = 'FOMC statement'
    out['release_time_et'] = out.stated_time_et.fillna('14:00')
    out['release_time_evidence'] = out.stated_time_et.map(lambda t: 'statement_page_stated' if t else
                                                          'spec_default_14:00; page reads immediate release')
    return out, pages


def build_employment(links_csv, start, end, fetch=fetch_url):
    rows = []
    with open(links_csv, newline='') as f:
        for r in csv.DictReader(f):
            href = r['archive_href']
            match = re.search(r'empsit_(\d{2})(\d{2})(\d{4})\.htm', href or '')
            release = pd.Timestamp(f'{match.group(3)}-{match.group(1)}-{match.group(2)}') if match else pd.NaT
            row = dict(event_code='M2', event_name='Employment Situation', reference_period=r['reference_month'],
                       release_date=release, release_time_et='08:30', release_time_evidence='spec_default_08:30 (BLS standard)',
                       source_url=href or r['transcription_source'], bls_archive_status=r['bls_archive_status'],
                       scheduled=True)
            if pd.notna(release) and pd.Timestamp(start) <= release <= pd.Timestamp(end):
                row.update(verify_employment_release(r['reference_month'], release, fetch))
            elif pd.isna(release):
                row.update(verification_status='not_published_per_bls_archive')
            else:
                continue
            rows.append(row)
    return pd.DataFrame(rows)


CALENDAR_COLUMNS = ['event_code', 'event_name', 'release_date', 'release_time_et', 'release_time_evidence', 'scheduled', 'cancelled',
                    'meeting_label', 'reference_period', 'has_sep', 'has_press_conference', 'statement_url', 'source_url',
                    'calendar_url', 'verification_url', 'verification_status', 'notes']


def assemble(fomc, employment):
    f = fomc.copy()
    f['cancelled'] = f.cancelled.fillna(False).astype(bool)
    f['source_url'] = f.statement_url.fillna(f.calendar_url)
    f['verification_url'] = f.statement_url
    f['verification_status'] = f.apply(lambda r: 'statement_page_date_matches_link' if r.page_date_matches_link else
                                       ('no_statement' if pd.isna(r.statement_url) else 'statement_page_mismatch'), axis=1)
    f['notes'] = f.release_text.fillna('')
    e = employment.copy()
    e['cancelled'] = e.bls_archive_status.ne('listed')
    e['notes'] = e.get('alfred_last_obs_on_release', pd.Series(index=e.index, dtype=object)).map(
        lambda v: f'ALFRED last obs on release date: {v}' if isinstance(v, str) else '')
    out = pd.concat([f, e], ignore_index=True)
    for c in CALENDAR_COLUMNS:
        if c not in out:
            out[c] = None
    out = out[CALENDAR_COLUMNS].sort_values(['release_date', 'event_code'], na_position='last').reset_index(drop=True)
    out['release_date'] = pd.to_datetime(out.release_date).dt.strftime('%Y-%m-%d')
    return out


def overlap_flags(calendar):
    """Same-day other major release among the two calendared series only (v1 limitation)."""
    c = calendar.copy()
    counts = c[c.scheduled.astype(bool) & ~c.cancelled.astype(bool) & c.release_date.notna()].groupby('release_date').event_code.nunique()
    c['same_day_other_major_release'] = c.release_date.map(counts).fillna(0).gt(1)
    return c


def write_calendar(calendar, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    calendar.to_csv(path, index=False)
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


FRED_CSV = 'https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}'


def build_treasury_yields(path, start='2013-01-01', fetch=fetch_url):
    """FRED DGS2/DGS10 (H.15 constant-maturity, percent) as a static input with provenance."""
    frames, pages = [], []
    for series in ('DGS2', 'DGS10'):
        url = FRED_CSV.format(series=series)
        status, body = fetch(url)
        pages.append(dict(url=url, status=status, sha256=hashlib.sha256(body.encode()).hexdigest()))
        if status != 200:
            raise RuntimeError(f'FRED {series} unavailable: HTTP {status}')
        f = pd.read_csv(io.StringIO(body))
        f.columns = ['date', series.lower()]
        f['date'] = pd.to_datetime(f.date)
        f[series.lower()] = pd.to_numeric(f[series.lower()], errors='coerce')
        frames.append(f.set_index('date'))
    out = pd.concat(frames, axis=1).reset_index()
    out = out[out.date >= pd.Timestamp(start)]
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(path, index=False, date_format='%Y-%m-%d')
    return hashlib.sha256(Path(path).read_bytes()).hexdigest(), pages
