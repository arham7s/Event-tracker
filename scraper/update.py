"""Refresh data/events.json with upcoming startup events in Mumbai and Bengaluru.

Standard library only. Each source runs on its own: if one fails, its stored
events stay and the failure is recorded in the "sources" block of the file.
"""
import json
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from html import unescape
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
NOW = datetime.now(IST)
DATA = Path(__file__).resolve().parent.parent / "data" / "events.json"
UA = "Mozilla/5.0 (compatible; StartupEventTracker/1.0; +https://github.com/arham7s/Event-tracker)"

CITY = {
    "Mumbai": re.compile(r"mumbai|thane|bombay", re.I),
    "Bengaluru": re.compile(r"bengaluru|bangalore", re.I),
}
KEEP = re.compile(
    r"start-?\s?ups?|founders?\b|investors?|\bvcs?\b|venture|pitch|demo (day|night|room)|entrepreneur|fundrais|"
    r"\bangels?\b|accelerator|incubat|hackathon|build day|\bai\b|\bagents?\b|agentic|\bllms?\b|gen ?ai|\bgpt|claude|"
    r"gemini|\bsaas\b|builders?\b|product manage|\bd2c\b|deep-?\s?tech|fintech|web3|bitcoin|robotic|open ?source|"
    r"observability|kubernetes|developers?\b|semiconductor|space ?tech|newspace|business network|nasscom|\btie\b",
    re.I,
)
DROP = re.compile(
    r"property|plot expo|real estate|parliament|yoga|\bdance|\bdj\b|pool party|open mic|\bart walk|\bhaat\b|craft|"
    r"poetry|bible|church|stand-?up|comedy|speed dating|singles|school teach|teaching for|\bkids\b|visa |"
    r"study abroad|wedding|lingerie|intimasia|\bpune\b|online\)|\(online|virtual|webinar|invite only|business development|certification|\bcourse\b",
    re.I,
)
KEEP_HOST = re.compile(r"venture|capital|\bvc\b|startup|founder", re.I)
INVESTORS = re.compile(r"investors?|\bvcs?\b|venture capital|\bangels?\b|pitch circuit|fundrais|\bcapital\b", re.I)
RANK = {"Added by you": 9, "Organiser site": 4, "Luma": 3, "Eventbrite": 3, "Meetup": 3, "AllEvents": 2}


def get(url, tries=2):
    for n in range(tries):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": UA, "Accept": "text/html,*/*", "Accept-Language": "en-IN,en"}
            )
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read().decode("utf-8", "replace")
            time.sleep(1)
            return body
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 404, 410, 429) or n == tries - 1:
                raise
        except (urllib.error.URLError, TimeoutError):
            if n == tries - 1:
                raise
        time.sleep(4)


def next_data(html):
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        raise ValueError("page data not found")
    return json.loads(m.group(1))


def json_ld(html):
    out = []
    for block in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', html, re.S):
        try:
            d = json.loads(block)
        except ValueError:
            continue
        for x in d if isinstance(d, list) else [d]:
            if isinstance(x, dict):
                out += x.get("@graph") or [x]
    return [x for x in out if isinstance(x, dict) and "Event" in str(x.get("@type"))]


def ist(value):
    """ISO string -> (date, HH:MM) in India time."""
    d = datetime.fromisoformat(re.sub(r"\.\d+", "", value).replace("Z", "+00:00"))
    d = d.replace(tzinfo=IST) if d.tzinfo is None else d.astimezone(IST)
    return d.strftime("%Y-%m-%d"), d.strftime("%H:%M")


def city_of(*parts):
    text = " ".join(str(p) for p in parts if p)
    return next((c for c, rx in CITY.items() if rx.search(text)), None)


def clean_url(u):
    u = unescape(u or "").split("?")[0].split("#")[0].replace("http://", "https://")
    return re.sub(r"^https://(www\.)?lu\.ma/", "https://luma.com/", u).rstrip("/")


def kind(title):
    for name, rx in (
        ("Pitch and demo", r"pitch|demo (day|night|room)|graduation"),
        ("Summit", r"summit|conference|expo\b|forum|festival"),
        ("AI and builders", r"\bai\b|agent|llm|hackathon|build|developer|claude|gemini|web3|bitcoin|robotic|"
                            r"open ?source|observability|kubernetes"),
        ("Talks", r"talk|stories|workshop|masterclass|playbook|\b101\b"),
    ):
        # A founder mixer that mentions AI is still networking.
        if re.search(rx, title, re.I) and not (name == "AI and builders" and re.search(r"mixer|founders meetup", title, re.I)):
            return name
    return "Networking"


def event(title, city, date, url, source, **extra):
    title = re.sub(r"\s+", " ", unescape(title or "")).strip()
    e = {"title": title, "city": city, "date": date, "url": clean_url(url), "source": source, "type": kind(title)}
    if INVESTORS.search(f"{title} {extra.get('host') or ''}"):
        e["investors"] = True
    e.update({k: v for k, v in extra.items() if v})
    if e.get("endDate") == date:
        del e["endDate"]
    return e


# ---------- sources ----------
def luma_event(d, city=None):
    v, geo, ticket = d["event"], d["event"].get("geo_address_info") or {}, d.get("ticket_info") or {}
    if v.get("location_type") not in (None, "offline"):
        return None
    city = city_of(geo.get("city"), geo.get("city_state")) or city
    if not city:
        return None
    date, start = ist(v["start_at"])
    end_date, end = ist(v["end_at"]) if v.get("end_at") else ("", "")
    overnight = end_date and end < start and end_date == (datetime.fromisoformat(date) + timedelta(days=1)).strftime("%Y-%m-%d")
    hosts = [h.get("name") for h in d.get("hosts") or [] if h.get("name")]
    cal = (d.get("calendar") or {}).get("name")
    access = "Sold out" if ticket.get("is_sold_out") else "Needs approval" if ticket.get("require_approval") else ""
    return event(
        v["name"], city, date, f"https://luma.com/{v['url']}", "Luma", start=start, end=end,
        endDate="" if overnight else end_date, host=cal if cal and cal != "Personal" else ", ".join(hosts[:3]),
        venue=geo.get("address") or geo.get("sublocality"), price="Free" if ticket.get("is_free") else "Paid" if ticket else "",
        access=access, guests=d.get("guest_count"),
    )


def luma_page(url):
    return luma_event(next_data(get(url))["props"]["pageProps"]["initialData"]["data"])


def luma():
    out = []
    for slug, city in (("mumbai", "Mumbai"), ("bengaluru", "Bengaluru")):
        for d in next_data(get(f"https://luma.com/{slug}"))["props"]["pageProps"]["initialData"]["data"]["events"]:
            out.append(luma_event(d, city))
    return out


def eventbrite():
    out = []
    for slug, city in (("mumbai", "Mumbai"), ("bangalore", "Bengaluru")):
        for term in ("startup", "founders"):
            html = get(f"https://www.eventbrite.com/d/india--{slug}/{term}/")
            i = html.index("window.__SERVER_DATA__")
            data, _ = json.JSONDecoder().raw_decode(html[html.index("{", i):])
            for e in data["search_data"]["events"]["results"]:
                venue = e.get("primary_venue") or {}
                area = (venue.get("address") or {}).get("localized_area_display", "")
                ok = city_of(area, e["name"]) == city or area == "Karnataka"
                if e.get("is_online_event") or not ok:
                    continue
                out.append(event(e["name"], city, e["start_date"], e["url"], "Eventbrite", start=e.get("start_time"),
                                 end=e.get("end_time"), endDate=e.get("end_date"), venue=venue.get("name")))
    return out


def meetup():
    out = []
    for loc, city in (("in--Mumbai", "Mumbai"), ("in--Bangalore", "Bengaluru")):
        for term in ("startup", "founders"):
            page = next_data(get(f"https://www.meetup.com/find/?keywords={term}&location={loc}&source=EVENTS"))
            state = page["props"]["pageProps"]["__APOLLO_STATE__"]
            for k, e in state.items():
                if not k.startswith("Event:") or e.get("eventType") != "PHYSICAL" or not e.get("dateTime"):
                    continue
                ref = lambda v: state.get(v["__ref"], {}) if isinstance(v, dict) and "__ref" in v else v or {}
                venue, group = ref(e.get("venue")), ref(e.get("group"))
                if venue.get("city") and city_of(venue["city"], venue.get("address")) != city:
                    continue
                date, start = ist(e["dateTime"])
                fee = ref(e.get("feeSettings"))
                name = venue.get("name") or ""
                out.append(event(e["title"], city, date, e["eventUrl"], "Meetup", start=start, host=group.get("name"),
                                 venue=name[:90], guests=(e.get("rsvps") or {}).get("totalCount"),
                                 price="Paid" if fee else "", access="Waitlist" if "WAIT" in str(e.get("rsvpState")) else ""))
    return out


def allevents():
    out = []
    for path, city in (("mumbai/startup", "Mumbai"), ("mumbai/investors", "Mumbai"), ("bangalore/startup", "Bengaluru")):
        html = get(f"https://allevents.in/{path}")
        times = {}
        for link, rest in re.findall(r'data-link="([^"]+)"(.*?)(?=data-link="|\Z)', html, re.S):
            m = re.search(r"\d{4}\s*-\s*(\d{1,2}:\d\d [AP]M)", rest[:6000])
            if m:
                times[clean_url(link)] = datetime.strptime(m.group(1), "%I:%M %p").strftime("%H:%M")
        for e in json_ld(html):
            place = e.get("location") or {}
            addr = place.get("address") or {}
            if "Online" in str(e.get("eventAttendanceMode")) or not e.get("startDate"):
                continue
            if city_of(addr.get("addressLocality"), addr.get("streetAddress"), e["url"].split("/")[3]) != city:
                continue
            url = clean_url(e["url"])
            out.append(event(e["name"], city, e["startDate"][:10], url, "AllEvents", start=times.get(url),
                             endDate=(e.get("endDate") or "")[:10], venue=place.get("name")))
    return out


def techsnap(known=()):
    out = []
    for slug, city in (("mumbai", "Mumbai"), ("bangalore", "Bengaluru")):
        html = get(f"https://techsnap.in/events/city/{slug}/startup-events")
        html = re.split(r"Online startup events", html)[0]
        paths = list(dict.fromkeys(re.findall(r'href="(/events/[a-z0-9-]+-[0-9a-f]{8})"', html)))
        for p in paths[:40]:
            try:
                ld = json_ld(get("https://techsnap.in" + p))
            except urllib.error.HTTPError:
                continue
            if not ld:
                continue
            e = ld[0]
            offers = e.get("offers") or {}
            offers = offers[0] if isinstance(offers, list) and offers else offers
            url = clean_url((offers or {}).get("url") or "https://techsnap.in" + p)
            if url in known:
                continue
            if url.startswith("https://luma.com/"):
                try:
                    found = luma_page(url)
                    if found:
                        out.append(found)
                    continue
                except (urllib.error.URLError, ValueError, KeyError):
                    pass
            date, start = ist(e["startDate"])
            src = next((n for n, d in (("Eventbrite", "eventbrite."), ("Meetup", "meetup.com"), ("AllEvents", "allevents.in"),
                                       ("Luma", "luma.com")) if d in url), "Techsnap")
            place = e.get("location") or {}
            out.append(event(e["name"], city, date, url, src, start="" if start == "00:00" else start,
                             host=(e.get("organizer") or {}).get("name"),
                             venue=place.get("name") if isinstance(place, dict) else ""))
    return out


# ---------- merge ----------
def norm(t):
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


def minutes(t):
    return int(t[:2]) * 60 + int(t[3:5])


def same(a, b):
    if a.get("url") and clean_url(a["url"]) == clean_url(b.get("url")):
        return True
    if a["city"] != b["city"] or a["date"] != b["date"]:
        return False
    if a.get("start") and b.get("start") and abs(minutes(a["start"]) - minutes(b["start"])) > 60:
        return False
    x, y = norm(a["title"]), norm(b["title"])
    # Same words with different numbers are different events ("Circuit 9" / "Circuit 10").
    if re.findall(r"\d+", x) != re.findall(r"\d+", y):
        return False
    short, long = sorted((x, y), key=len)
    return SequenceMatcher(None, x, y).ratio() > 0.9 or (len(short.split()) >= 4 and long.startswith(short + " "))


def dedupe(events):
    """Drop a weaker source's copy of an event that a stronger source also lists."""
    out = []
    for e in sorted(events, key=lambda e: -RANK.get(e.get("source"), 1)):
        twin = next((o for o in out if same(e, o)), None)
        if twin is None or RANK.get(e.get("source"), 1) == RANK.get(twin.get("source"), 1):
            out.append(e)
    return out


def over(e, now=NOW):
    last = e.get("endDate") or e["date"]
    return datetime.fromisoformat(last).replace(tzinfo=IST) + timedelta(days=2) < now


def merge(stored, found, now=NOW):
    stamp = now.isoformat(timespec="seconds")
    events = [dict(e) for e in stored]
    added = changed = 0
    for f in found:
        if not f or not f["title"] or over(f, now) or DROP.search(f["title"]):
            continue
        if not KEEP.search(f["title"]) and not KEEP_HOST.search(f.get("host", "")):
            continue
        old = next((e for e in events if same(f, e)), None)
        if old is None:
            slug = re.sub(r"[^a-z0-9]+", "-", f["title"].lower()).strip("-")[:50].strip("-")
            base = key = f"{slug}-{f['date'].replace('-', '')}-{f['city'][:3].lower()}"
            n = 2
            while any(e["id"] == key for e in events):
                key, n = f"{base}-{n}", n + 1
            events.append({"id": key, **f, "firstSeen": stamp, "lastSeen": stamp})
            added += 1
            continue
        better = RANK.get(f["source"], 1) >= RANK.get(old.get("source"), 1)
        before = {k: v for k, v in old.items() if k != "lastSeen"}
        for k, v in f.items():
            if k in ("type", "investors", "title") or (k == "host" and old.get("host")):
                old.setdefault(k, v)
            elif better and not (k == "price" and v == "Paid" and old.get("price")):
                old[k] = v
            else:
                old.setdefault(k, v)
        if better and f["source"] == "Luma" and "access" in old and "access" not in f:
            del old["access"]
        old["lastSeen"] = stamp
        changed += before != {k: v for k, v in old.items() if k != "lastSeen"}
    kept = dedupe([e for e in events if not over(e, now)])
    kept.sort(key=lambda e: (e["date"], e.get("start") or "99", e["title"]))
    return kept, added, changed, len(events) - len(kept)


def recheck_luma(events, seen):
    """Re-read stored Luma events the listings didn't show: catches moved dates and removed pages."""
    fresh, gone = [], set()
    limit = (NOW + timedelta(days=45)).strftime("%Y-%m-%d")
    for e in [e for e in events if str(e.get("url")).startswith("https://luma.com/") and e["url"] not in seen and e["date"] <= limit][:60]:
        try:
            fresh.append(luma_page(e["url"]))
        except urllib.error.HTTPError as err:
            if err.code in (404, 410):
                gone.add(e["id"])
        except (urllib.error.URLError, ValueError, KeyError, TypeError):
            pass
    return fresh, gone


def main():
    db = json.loads(DATA.read_text("utf-8"))
    stored, report, found = db["events"], {}, []
    for name, fn in (("Luma", luma), ("Eventbrite", eventbrite), ("Meetup", meetup), ("AllEvents", allevents)):
        try:
            got = [e for e in fn() if e]
            found += got
            report[name] = {"ok": bool(got), "found": len(got)}
        except Exception as err:  # one broken source must not stop the others
            report[name] = {"ok": False, "found": 0, "error": f"{type(err).__name__}: {err}"[:160]}
    known = {clean_url(e.get("url")) for e in stored + found}
    try:
        got = techsnap(known)
        found += got
        report["Techsnap"] = {"ok": True, "found": len(got)}
    except Exception as err:
        report["Techsnap"] = {"ok": False, "found": 0, "error": f"{type(err).__name__}: {err}"[:160]}
    gone = set()
    if report["Luma"]["ok"]:
        fresh, gone = recheck_luma(stored, {e["url"] for e in found})
        found += fresh
    print(json.dumps(report, indent=1))
    if not any(r["ok"] for r in report.values()):
        sys.exit("No source could be read; stored events were left as they are.")
    events, added, changed, removed = merge([e for e in stored if e["id"] not in gone], found)
    db = {"updated": NOW.isoformat(timespec="seconds"), "baseline": db.get("baseline"), "sources": report, "events": events}
    DATA.write_text(json.dumps(db, ensure_ascii=False, indent=1) + "\n", "utf-8")
    print(f"{added} added, {changed} changed, {removed + len(gone)} removed, {len(events)} total")


if __name__ == "__main__":
    main()
