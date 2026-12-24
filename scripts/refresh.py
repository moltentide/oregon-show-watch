#!/usr/bin/env python3
"""Daily event collector for Oregon Show Watch.
Existing venue feeds cover the chosen venues; optional artist feed covers Oregon.
"""
import json, os, re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup
from icalendar import Calendar

ROOT = Path(__file__).resolve().parents[1]
VENUES = json.loads((ROOT / "data/venues.json").read_text())
HEADERS = {"User-Agent": "OregonShowWatch/0.1 (personal event calendar; contact: site owner)"}
events, statuses = [], []

def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()

def match_venue(raw, city=None):
    n = norm(raw)
    if not n:
        return None
    candidates = [v for v in VENUES if (not city or v["city"] == city)]
    aliases = {
      ("Portland","McMenamins Crystal Ballroom"): "Crystal Ballroom",
      ("Portland","The Get Down Music Venue"): "The Get Down",
      ("Bend","Midtown Music Hall"): "Midtown Ballroom / Domino Room",
      ("Bend","Midtown Ballroom"): "Midtown Ballroom / Domino Room",
      ("Bend","Domino Room"): "Midtown Ballroom / Domino Room",
      ("Bend","Volcanic Theatre"): "Volcanic Theatre Pub",
      ("Eugene","Cuthbert Amphitheater"): "Cuthbert Amphitheater",
      ("Eugene","Olsen Run Comedy Club and Lounge"): "Olsen Run Comedy Club & Lounge",
      ("Eugene","Olsen Run Comedy Club"): "Olsen Run Comedy Club & Lounge",
    }

    # Match complete normalized venue-name phrases, never arbitrary words or
    # substrings. Otherwise "down" in Showdown or Downtown matches The Get Down.
    # Exact names/aliases win; a unique complete phrase can also match a
    # location with appended address or description (e.g. the Bend iCalendar).
    exact, embedded = [], []
    for v in candidates:
        vn = norm(v["name"])
        names = {vn} if vn else set()
        if vn.startswith("the "):
            names.add(vn[4:])
        names.update(norm(a) for (c, a), target in aliases.items()
                     if c == v["city"] and target == v["name"])
        if n in names:
            exact.append(v)
        elif any(f" {name} " in f" {n} " for name in names):
            embedded.append(v)

    matches = exact or embedded
    return matches[0] if len(matches) == 1 else None

def add_event(title, start, venue, url="", category="", status="scheduled", source=""):
    if not title or not start or not venue: return
    try:
        dt = datetime.fromisoformat(str(start).replace("Z","+00:00"))
        if dt.tzinfo is None: dt = dt.replace(tzinfo=timezone.utc)
        if dt < datetime.now(timezone.utc): return
    except Exception:
        return
    events.append({"title":str(title).strip(),"startsAt":dt.isoformat(),"city":venue["city"],
                   "venue":venue["name"],"url":url or venue.get("source",""),
                   "category":category or "","status":status or "scheduled","source":source})

def get(url):
    r=requests.get(url,headers=HEADERS,timeout=25); r.raise_for_status(); return r

def collect_portland():
    name="Portland Has Things JSON"
    try:
        data=get("https://portland.hasthings.com/feeds/events.json").json()
        rows=data if isinstance(data, list) else data.get("items", [])
        for x in rows:
            vn=(x.get("venue") or {})
            vname=vn.get("name") if isinstance(vn,dict) else vn
            venue=match_venue(vname,"Portland")
            if not venue: continue
            add_event(x.get("title"),x.get("startsAt") or x.get("starts_at"),venue,
                      x.get("ticketUrl") or x.get("url"),x.get("category"),x.get("status"),name)
        statuses.append({"name":name,"ok":True,"count":sum(e["source"]==name for e in events)})
    except Exception as e: statuses.append({"name":name,"ok":False,"error":str(e)[:180]})

def collect_bend():
    name="All Things Bend iCalendar"
    try:
        cal=Calendar.from_ical(get("https://allthingsbend.org/events/calendar/all.ics").content)
        for c in cal.walk("VEVENT"):
            loc=str(c.get("LOCATION",""))
            venue=match_venue(loc,"Bend")
            if not venue: venue=match_venue(str(c.get("SUMMARY",""))+" "+loc,"Bend")
            if not venue: continue
            start=c.get("DTSTART").dt
            if not isinstance(start,datetime): start=datetime.combine(start,datetime.min.time(),tzinfo=timezone.utc)
            add_event(str(c.get("SUMMARY","")),start.isoformat(),venue,str(c.get("URL","")),"","scheduled",name)
        statuses.append({"name":name,"ok":True,"count":sum(e["source"]==name for e in events)})
    except Exception as e: statuses.append({"name":name,"ok":False,"error":str(e)[:180]})

def collect_eugene_rainorshows():
    from zoneinfo import ZoneInfo
    name = "Rain Or Shows Eugene"
    tz = ZoneInfo("America/Los_Angeles")
    now = datetime.now(tz)
    before = len(events)
    slugs = {"wow-hall": "WOW Hall", "mcdonald-theatre": "McDonald Theatre",
             "cuthbert-amphitheater": "Cuthbert Amphitheater"}
    for slug, venue_name in slugs.items():
        count = len(events)
        try:
            url = f"https://rainorshows.com/venue/{slug}/"
            soup = BeautifulSoup(get(url).text, "html.parser")
            venue = next(v for v in VENUES if v["city"] == "Eugene" and v["name"] == venue_name)
            for li in soup.find_all("li"):
                text = li.get_text(" ", strip=True)
                match = re.search(r"\b(\d{1,2})/(\d{1,2})\s+(\d{1,2}:\d{2})\s*(AM|PM)\b", text, re.I)
                if not match:
                    continue
                link = li.find("a", href=True)
                if not link:
                    continue
                month, day = map(int, match.groups()[:2])
                clock = datetime.strptime(" ".join(match.groups()[2:]).upper(), "%I:%M %p")
                year = now.year + ((month, day) < (now.month, now.day))
                try:
                    start = datetime(year, month, day, clock.hour, clock.minute, tzinfo=tz)
                except ValueError:
                    continue
                add_event(link.get_text(" ", strip=True), start.isoformat(), venue,
                          urljoin(url, link["href"]), "music", "scheduled", name)
            print(venue_name, "events:", len(events) - count)
        except Exception as e:
            print(venue_name, "error:", str(e))
    statuses.append({"name": name, "ok": len(events) > before, "count": len(events) - before})


def collect_eugene_tonight():
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("America/Los_Angeles")
    now = datetime.now(tz)
    targets = [v for v in VENUES if v["city"] == "Eugene" and v["name"] in {
        "Blairally Vintage Arcade", "Hult Center", "The Jazz Station",
        "Whirled Pies", "The Shedd Institute", "John Henry's", "Mac's Restaurant & Nightclub"}]
    name = "Eugene Tonight"
    counts = {v["name"]: 0 for v in targets}
    for path in ("live-music", "dj-nights"):
        url = "https://eugenetonight.com/" + path
        try:
            soup = BeautifulSoup(get(url).text, "html.parser")
            day = None
            for tag in soup.find_all(["h2", "h3", "a"]):
                if tag.name != "a":
                    m = re.fullmatch(r"(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),\s+([A-Za-z]+)\s+(\d{1,2})", tag.get_text(" ", strip=True))
                    if m:
                        d = datetime.strptime(f"{m[1]} {m[2]} {now.year}", "%B %d %Y")
                        if (now.date() - d.date()).days > 180:
                            d = d.replace(year=now.year + 1)
                        day = d
                    continue
                if day is None or not tag.get("href"):
                    continue
                text = tag.get_text(" ", strip=True)
                m = re.match(r"^(?:[A-Z]\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)\s+(.+)$", text, re.I)
                if not m: continue
                for v in targets:
                    loc = re.search(r"\b" + re.escape(v["name"]) + r"\b", m[4], re.I)
                    if not loc: continue
                    title = m[4][:loc.start()].strip()
                    hour = int(m[1]) % 12 + (12 if m[3].lower() == "pm" else 0)
                    start = day.replace(hour=hour, minute=int(m[2] or 0), tzinfo=tz)
                    before = len(events)
                    add_event(title, start.isoformat(), v, urljoin(url, tag["href"]), "music", "scheduled", name)
                    counts[v["name"]] += len(events) - before
                    break
        except Exception as e:
            print(name, path, "error:", str(e))
    for venue, count in counts.items():
        print(venue, "events:", count)
    statuses.append({"name": name, "ok": all(counts.values()), "count": sum(counts.values()), "venues": counts})

def collect_midtown():
    from zoneinfo import ZoneInfo
    tz = ZoneInfo('America/Los_Angeles')
    now = datetime.now(tz)
    name = 'Midtown official calendar'
    url = 'https://midtownballroom.com/calendar'
    before = len(events)
    try:
        venue = next(v for v in VENUES if v['city'] == 'Bend' and v['name'] == 'Midtown Ballroom / Domino Room')
        soup = BeautifulSoup(get(url).text, 'html.parser')
        for heading in soup.find_all(['h2', 'h3', 'h4']):
            title = heading.get_text(' ', strip=True)
            if not title or re.search(r'\bannex\b|moonlight market|celebration of life|Nicole Aimee Schreiber', title, re.I):
                continue
            for parent in list(heading.parents)[:7]:
                text = parent.get_text(' ', strip=True)
                dates = re.findall(r'\b(\d{1,2})/(\d{1,2})\b', text)
                times = re.findall(r'\b(\d{1,2}):(\d{2})\s*(am|pm)\b', text, re.I)
                if len(set(dates)) != 1 or len(set(times)) != 1:
                    continue
                month, day = map(int, dates[0])
                h, minute, ap = times[0]
                year = now.year + ((month, day) < (now.month, now.day) and now.month - month > 6)
                try:
                    start = datetime(year, month, day, int(h)%12 + (12 if ap.lower() == 'pm' else 0), int(minute), tzinfo=tz)
                except ValueError:
                    break
                link = heading.find('a', href=True) or parent.find('a', href=True, string=re.compile(r'Buy|Box Office', re.I))
                if link is None:
                    link = next((a for a in parent.find_all('a', href=True) if a.get_text(' ', strip=True) == title), None)
                add_event(title, start.isoformat(), venue, urljoin(url, link['href']) if link else url, 'music', 'scheduled', name)
                break
        statuses.append({'name': name, 'ok': len(events)>before, 'count': len(events)-before})
    except Exception as e:
        statuses.append({'name': name, 'ok': False, 'error': str(e)[:180]})
    print(name, 'events:', len(events)-before)


def collect_amphitheaters():
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("America/Los_Angeles")
    date_pattern = r"\b(January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+\d{4}\b"
    for city, venue_name, url in (("Eugene", "Cuthbert Amphitheater", "https://thecuthbert.com/events/"), ("Bend", "Hayden Homes Amphitheater", "https://www.bendconcerts.com/events")):
        name = venue_name + " official calendar"
        before = len(events)
        try:
            venue = next(v for v in VENUES if v["city"] == city and v["name"] == venue_name)
            soup = BeautifulSoup(get(url).text, "html.parser")
            for heading in soup.find_all(["h2", "h3", "h4"]):
                title = heading.get_text(" ", strip=True)
                if not title: continue
                date = re.search(date_pattern, title)
                card = heading
                if date:
                    title = title[date.end():].strip(" –—-:")
                else:
                    for parent in list(heading.parents)[:6]:
                        matches = list(re.finditer(date_pattern, parent.get_text(" ", strip=True)))
                        if len(matches) == 1:
                            date = matches[0]
                            card = parent
                            break
                        if len(matches) > 1: break
                if not date or not title: continue
                if card is heading:
                    for parent in list(heading.parents)[:5]:
                        if len(list(re.finditer(date_pattern, parent.get_text(" ", strip=True)))) != 1: break
                        card = parent
                        if parent.find("a", href=True): break
                start = datetime.strptime(date.group(), "%B %d, %Y").replace(tzinfo=tz)
                if start.date() < datetime.now(tz).date(): continue
                link = next((a for a in card.find_all("a", href=True) if a.get_text(" ", strip=True) in (title, "Event Info", "View Event")), None)
                if link is None: link = card.find("a", href=True)
                event_url = urljoin(url, link["href"]) if link else url
                # Midnight is a date-only placeholder, not a confirmed show time.
                add_event(title, start.isoformat(), venue, event_url, "music", "scheduled", name)
                if events and events[-1]["source"] == name and events[-1]["title"] == title:
                    events[-1]["startTimeKnown"] = False
            statuses.append({"name": name, "ok": len(events)>before, "count": len(events)-before})
        except Exception as e:
            statuses.append({"name": name, "ok": False, "error": str(e)[:180]})
        print(name, "events:", len(events)-before)


OLSEN_VENUE = "Olsen Run Comedy Club & Lounge"
OLSEN_SOURCE = "Olsen Run official calendar"
OLSEN_URL = "https://olsenrun.com/products.json"


def parse_olsen_products(products, venue):
    """Use the venue's published ticket variants, not door times or guessed dates."""
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("America/Los_Angeles")
    performances = {}
    for product in products:
        tags = product.get("tags") or []
        if isinstance(tags, str):
            tags = tags.split(",")
        if "upcoming" not in {str(t).strip().lower() for t in tags}:
            continue
        if product.get("vendor") != "Olsen Run Comedy Club and Lounge":
            continue
        handle, title = product.get("handle"), str(product.get("title") or "").strip()
        if not title or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", handle or ""):
            continue
        # The feed labels ticket products as upcoming, but does not supply a genre.
        # Classify recognizable music/other show titles; the venue's core is comedy.
        category = ("music" if re.search(r"dueling pianos|\btribute\b", title, re.I)
                    else "entertainment" if re.search(r"life afterlife|heated rivalry", title, re.I)
                    else "comedy")
        for variant in product.get("variants", []):
            date_text = str(variant.get("option1") or "")
            time_text = str(variant.get("option2") or "")
            date_match = re.fullmatch(
                r"([A-Za-z]+)\s*-\s*([A-Za-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?\s*(?:-\s*)?(\d{4})",
                date_text, re.I)
            time_match = re.match(r"^(\d{1,2})(?::(\d{2}))?\s*(AM|PM)\b", time_text.strip(), re.I)
            if not date_match or not time_match:
                continue
            weekday, month, day, year = date_match.groups()
            hour, minute, meridiem = time_match.groups()
            try:
                start = datetime.strptime(
                    f"{month} {day} {year} {hour}:{minute or '00'} {meridiem.upper()}",
                    "%B %d %Y %I:%M %p").replace(tzinfo=tz)
            except ValueError:
                continue
            if start.strftime("%A").lower() != weekday.lower():
                continue
            key = (handle, start)
            # Seating and meet-and-greet tiers are the same performance.
            available = variant.get("available")
            if key not in performances:
                performances[key] = [title, category, available is False]
            elif available is not False:
                performances[key][2] = False
    return [(title, start, venue, f"https://olsenrun.com/products/{handle}",
             category, "sold out" if sold_out else "scheduled", OLSEN_SOURCE)
            for (handle, start), (title, category, sold_out) in performances.items()]


def collect_olsen_run():
    before = len(events)
    try:
        venue = next(v for v in VENUES if v["city"] == "Eugene" and v["name"] == OLSEN_VENUE)
        products = []
        page = 1
        while True:
            payload = get(f"{OLSEN_URL}?limit=250&page={page}").json()
            batch = payload["products"]
            if not isinstance(batch, list):
                raise ValueError("Unexpected Olsen Run product format")
            products.extend(batch)
            if len(batch) < 250:
                break
            page += 1
            if page > 10:
                raise RuntimeError("Olsen Run pagination exceeded expected limit")
        rows = parse_olsen_products(products, venue)
        if not rows and products:
            raise RuntimeError("No recognizable Olsen Run showtimes")
        for row in rows:
            add_event(*row)
        statuses.append({"name": OLSEN_SOURCE, "ok": True, "count": len(events)-before})
    except Exception as e:
        statuses.append({"name": OLSEN_SOURCE, "ok": False, "error": str(e)[:180]})


def event_dedupe_key(e):
    key = (norm(e["city"]), norm(e["venue"]), norm(e["title"]), e["startsAt"][:10])
    if e["city"] == "Eugene" and norm(e["venue"]) == norm(OLSEN_VENUE):
        # Olsen Run often has an early and a late show on the same day.
        # Compare full instants for this venue only; leave other feeds unchanged.
        try:
            dt = datetime.fromisoformat(e["startsAt"].replace("Z", "+00:00"))
            key = key[:3] + (dt.astimezone(timezone.utc).isoformat(),)
        except ValueError:
            key = key[:3] + (e["startsAt"],)
    return key


def collect_ticketmaster_artists():
    from zoneinfo import ZoneInfo
    name = 'Ticketmaster playlist artists'
    api_key = os.environ.get('TICKETMASTER_API_KEY', '').strip()
    if not api_key:
        statuses.append({'name': name, 'ok': True, 'skipped': True, 'reason': 'API key not configured'})
        return
    before = len(events)
    try:
        import unicodedata
        def artist_key(s):
            return ' '.join(unicodedata.normalize('NFKC', s).casefold().split())
        artists = {artist_key(a) for a in json.loads((ROOT / 'data/artists.json').read_text()) if isinstance(a, str) and a.strip()}
        # Monthly windows avoid the Discovery API deep paging limit.
        from dateutil.relativedelta import relativedelta
        now = datetime.now(timezone.utc).replace(microsecond=0)
        pending = []
        for month in range(12):
            start = now + relativedelta(months=month)
            end = now + relativedelta(months=month+1)
            page = 0
            while True:
                response = requests.get('https://app.ticketmaster.com/discovery/v2/events.json', params={
                    'apikey': api_key, 'countryCode': 'US', 'stateCode': 'OR',
                    'classificationName': 'music', 'size': 100, 'page': page,
                    'startDateTime': start.strftime('%Y-%m-%dT%H:%M:%SZ'),
                    'endDateTime': end.strftime('%Y-%m-%dT%H:%M:%SZ')}, timeout=25)
                if response.status_code != 200:
                    raise RuntimeError(f'Ticketmaster HTTP {response.status_code}')
                payload = response.json()
                for item in payload.get('_embedded', {}).get('events', []):
                    embedded = item.get('_embedded', {})
                    matched = [a['name'] for a in embedded.get('attractions', []) if a.get('name') and artist_key(a['name']) in artists]
                    if not matched: continue
                    dates = item.get('dates', {})
                    status = dates.get('status', {}).get('code', 'scheduled')
                    if status in ('cancelled', 'canceled', 'postponed'): continue
                    d = dates.get('start', {})
                    for v in embedded.get('venues', [])[:1]:
                        if v.get('state', {}).get('stateCode') != 'OR': continue
                        city, venue_name = v.get('city', {}).get('name'), v.get('name')
                        if not city or not venue_name or not d.get('localDate'): continue
                        tz = ZoneInfo(v.get('timezone') or dates.get('timezone') or 'America/Los_Angeles')
                        local_date = d['localDate']
                        if local_date < datetime.now(tz).date(): continue
                        known = bool(d.get('localTime')) and not d.get('timeTBA') and not d.get('noSpecificTime')
                        if d.get('dateTBA') or d.get('dateTBD'): continue
                        dt = datetime.fromisoformat(local_date + 'T' + (d['localTime'] if known else '00:00:00')).replace(tzinfo=tz)
                        if known and dt < now: continue
                        venue = match_venue(venue_name, city) or {'city': city, 'name': venue_name}
                        pending.append({'title': item.get('name') or ', '.join(matched), 'startsAt': dt.isoformat(), 'city': venue['city'], 'venue': venue['name'], 'url': item.get('url', ''), 'category': 'music', 'status': status, 'source': name, 'playlistArtists': matched, 'startTimeKnown': known})
                page += 1
                total = payload.get('page', {}).get('totalPages', 0)
                if page >= total: break
                if page >= 10: raise RuntimeError('Ticketmaster monthly paging limit reached')
        for new in pending:
            duplicate = next((e for e in events if norm(e['city']) == norm(new['city']) and norm(e['venue']) == norm(new['venue']) and e['startsAt'][:10] == new['startsAt'][:10] and norm(e['title']) == norm(new['title'])), None)
            if duplicate is not None:
                duplicate['playlistArtists'] = sorted(set(duplicate.get('playlistArtists', []) + new['playlistArtists']))
            else:
                events.append(new)
        statuses.append({'name': name, 'ok': True, 'count': len(events)-before, 'matchedArtists': len(artists)})
    except Exception as e:
        # Do not log exception URLs, which may contain the API key.
        statuses.append({'name': name, 'ok': False, 'error': type(e).__name__ + (': ' + str(e) if isinstance(e, RuntimeError) else '')})


def collect_approved_submissions():
    """Read approved Tally rows from a private Sheet; publish no personal fields."""
    from zoneinfo import ZoneInfo
    from google.oauth2 import service_account
    from google.auth.transport.requests import AuthorizedSession

    name = "Approved community submissions"
    credentials_json = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
    sheet_id = os.environ.get("GOOGLE_SHEET_ID", "").strip()
    if not credentials_json or not sheet_id:
        statuses.append({"name": name, "ok": True, "skipped": True,
                         "reason": "Google Sheets credentials or spreadsheet ID not configured"})
        return

    # A failed Sheets fetch must not silently wipe previously published submissions.
    credentials = service_account.Credentials.from_service_account_info(
        json.loads(credentials_json),
        scopes=["https://www.googleapis.com/auth/spreadsheets.readonly"],
    )
    session = AuthorizedSession(credentials)
    base = f"https://sheets.googleapis.com/v4/spreadsheets/{sheet_id}"
    meta = session.get(base, params={"fields": "sheets.properties.title"}, timeout=30)
    meta.raise_for_status()
    tz = ZoneInfo("America/Los_Angeles")
    today = datetime.now(tz).date()
    count = 0
    found_tab = False

    for sheet in meta.json().get("sheets", []):
        tab = sheet["properties"]["title"]
        # Escape worksheet names in A1 notation, including apostrophes.
        a1 = "'" + tab.replace("'", "''") + "'!A:O"
        response = session.get(base + "/values/" + requests.utils.quote(a1, safe=""), timeout=30)
        response.raise_for_status()
        rows = response.json().get("values", [])
        if not rows:
            continue
        headers = [re.sub(r"\s+", " ", str(h).strip()).casefold() for h in rows[0]]
        needed = {"artist / band name", "venue name", "city", "show date", "approval status"}
        # Tally may truncate the display of headers, but not the actual values.
        def index_of(*names):
            for label in names:
                if label in headers:
                    return headers.index(label)
            return None
        artist_col = index_of("artist / band name", "artist / band name(s)")
        venue_col = index_of("venue name")
        city_col = index_of("city")
        date_col = index_of("show date")
        approval_col = index_of("approval status")
        if None in (artist_col, venue_col, city_col, date_col, approval_col):
            continue
        found_tab = True
        time_col = index_of("time", "show time")
        link_col = next((i for i, h in enumerate(headers) if h.startswith("ticket / event li")), None)
        lineup_col = next((i for i, h in enumerate(headers) if h.startswith("other bands / a")), None)
        for row_number, row in enumerate(rows[1:], start=2):
            def cell(i):
                return str(row[i]).strip() if i is not None and i < len(row) else ""
            if cell(approval_col).casefold() != "approved":
                continue
            artist, venue_name, city, date_text = (cell(artist_col), cell(venue_col), cell(city_col), cell(date_col))
            if not all((artist, venue_name, city, date_text)):
                print(f"Approved submission row {row_number}: missing required event data; skipped")
                continue
            try:
                show_date = datetime.strptime(date_text[:10], "%Y-%m-%d").date()
            except ValueError:
                print(f"Approved submission row {row_number}: invalid show date; skipped")
                continue
            if show_date < today:
                continue
            time_text = cell(time_col)
            time_known = False
            hour, minute = 0, 0
            if time_text:
                parsed = None
                for fmt in ("%H:%M", "%H:%M:%S", "%I:%M %p", "%I %p", "%I:%M%p"):
                    try:
                        parsed = datetime.strptime(time_text.upper(), fmt)
                        break
                    except ValueError:
                        pass
                if parsed is None:
                    print(f"Approved submission row {row_number}: unrecognized time; skipped")
                    continue
                hour, minute, time_known = parsed.hour, parsed.minute, True
            start = datetime(show_date.year, show_date.month, show_date.day, hour, minute, tzinfo=tz)
            if time_known and start < datetime.now(tz):
                continue
            title = artist
            # Lineup is public event information; do not include private notes or email.
            lineup = cell(lineup_col)
            if lineup:
                title += " + " + lineup
            url = cell(link_col)
            try:
                parsed_url = requests.utils.urlparse(url)
                if parsed_url.scheme not in ("http", "https") or not parsed_url.netloc:
                    url = ""
            except ValueError:
                url = ""
            event = {"title": title, "startsAt": start.isoformat(), "city": city,
                     "venue": venue_name, "url": url,
                     "category": "music", "status": "scheduled", "source": name,
                     "startTimeKnown": time_known}
            events.append(event)
            count += 1
    if not found_tab:
        raise RuntimeError("No spreadsheet tab has the required submission headers, including Approval Status")
    statuses.append({"name": name, "ok": True, "count": count})
    print(name, "events:", count)


def main():
    collect_midtown()
    collect_portland()
    collect_bend()
    collect_eugene_rainorshows()
    collect_eugene_tonight()
    collect_amphitheaters()
    collect_olsen_run()

    collect_ticketmaster_artists()
    collect_approved_submissions()

    # De-duplicate by venue, normalized title and local calendar date.
    # If a community-approved show matches an automated listing, keep the
    # approved version so it appears in Local Music Spotlight rather than
    # under All Other Upcoming Events.
    unique={}
    for e in events:
        key=event_dedupe_key(e)
        existing=unique.get(key)
        if existing is None or (e.get("source") == "Approved community submissions" and existing.get("source") != "Approved community submissions"):
            unique[key]=e
    out={"updatedAt":datetime.now(timezone.utc).isoformat(),"events":sorted(unique.values(),key=lambda x:x["startsAt"]),"sources":statuses}
    (ROOT/"data/events.json").write_text(json.dumps(out,indent=2))
    print(f"Wrote {len(out['events'])} events; source statuses: {statuses}")

    print("VENUE AUDIT (unique listings):")
    for v in VENUES:
        count = sum(e["city"] == v["city"] and e["venue"] == v["name"] for e in out["events"])
        print(f"{v['city']} | {v['name']} | {count}")


if __name__ == "__main__":
    main()
