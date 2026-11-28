#!/usr/bin/env python3
"""Daily event collector for Oregon Show Watch.
Sources are intentionally conservative: only retain events tied to the 24 chosen venues.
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
    candidates = [v for v in VENUES if (not city or v["city"] == city)]
    for v in candidates:
        vn = norm(v["name"])
        parts = [p for p in vn.split() if len(p) > 3]
        if vn and (vn in n or (parts and sum(p in n for p in parts) >= min(2, len(parts)))):
            return v
    aliases = {
      ("Portland","McMenamins Crystal Ballroom"): "Crystal Ballroom",
      ("Portland","The Get Down Music Venue"): "The Get Down",
      ("Bend","Midtown Music Hall"): "Midtown Ballroom / Domino Room",
      ("Bend","Domino Room"): "Midtown Ballroom / Domino Room",
      ("Eugene","Cuthbert Amphitheater"): "Cuthbert Amphitheater",
    }
    for (c,a), target in aliases.items():
        if (not city or city == c) and norm(a) in n:
            return next(v for v in VENUES if v["city"] == c and v["name"] == target)
    return None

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
        print("PORTLAND TYPE:", type(data).__name__)
        print("PORTLAND KEYS:", list(data.keys()) if isinstance(data, dict) else "List")
        print("PORTLAND SAMPLE:", json.dumps(data)[:4000])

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
    def collect_eugene_rainorshows():
    from zoneinfo import ZoneInfo

    name = "Rain Or Shows Eugene"
    slugs = {
        "wow-hall": "WOW Hall",
        "mcdonald-theatre": "McDonald Theatre",
        "cuthbert-amphitheater": "Cuthbert Amphitheater",
        "blairally-vintage-arcade": "Blairally Vintage Arcade",
        "hult-center": "Hult Center",
        "the-jazz-station": "The Jazz Station",
        "whirled-pies": "Whirled Pies",
        "the-shedd-institute": "The Shedd Institute",
    }

    tz = ZoneInfo("America/Los_Angeles")
    now = datetime.now(tz)
    before = len(events)

    for slug, venue_name in slugs.items():
        try:
            url = f"https://rainorshows.com/venue/{slug}/"
            soup = BeautifulSoup(get(url).text, "html.parser")
            venue = match_venue(venue_name, "Eugene")
            count = len(events)

            for li in soup.find_all("li"):
                text = li.get_text(" ", strip=True)
                date_match = re.search(
                    r"\b(\d{1,2})/(\d{1,2})\b", text
                )
                time_match = re.search(
                    r"\b(\d{1,2}:\d{2})\s*(AM|PM)\b",
                    text, re.I
                )
                link = li.find("a", href=True)

                if not date_match or not time_match or not link:
                    continue

                month, day = map(int, date_match.groups())
                clock = datetime.strptime(
                    " ".join(time_match.groups()).upper(),
                    "%I:%M %p"
                )

                year = now.year
                if (month, day) < (now.month, now.day):
                    year += 1

                start = datetime(
                    year, month, day,
                    clock.hour, clock.minute,
                    tzinfo=tz
                )

                add_event(
                    link.get_text(" ", strip=True),
                    start.isoformat(),
                    venue,
                    urljoin(url, link["href"]),
                    "music", "scheduled", name
                )

            print(venue_name, "events:", len(events) - count)

        except Exception as e:
            print(venue_name, "error:", str(e))

    statuses.append({
        "name": name,
        "ok": len(events) > before,
        "count": len(events) - before
    })



collect_portland()
collect_bend()
collect_eugene_rainorshows()

# De-duplicate by venue, normalized title and local calendar date.
unique={}
for e in events:
    key=(e["city"],e["venue"],norm(e["title"]),e["startsAt"][:10])
    if key not in unique: unique[key]=e
out={"updatedAt":datetime.now(timezone.utc).isoformat(),"events":sorted(unique.values(),key=lambda x:x["startsAt"]),"sources":statuses}
(ROOT/"data/events.json").write_text(json.dumps(out,indent=2))
print(f"Wrote {len(out['events'])} events; source statuses: {statuses}")
          
