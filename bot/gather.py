"""Collect recent headlines from GDELT and the news feeds into one list (the dump)."""
import json, time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode
from xml.etree import ElementTree
from .net import Refused, check_url, fetch, site

GDELT = "https://api.gdeltproject.org/api/v2/doc/doc?"
ODD = (ValueError, AttributeError, TypeError, KeyError, RecursionError, OverflowError)

def when(text):
    try:
        return datetime.strptime(text, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        pass
    for parse in (parsedate_to_datetime, lambda t: datetime.fromisoformat(t.replace("Z", "+00:00"))):
        try:
            t = parse(text.strip())
            return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
        except ODD + (IndexError,):
            pass
    return None


def https(url):
    url = (url or "").strip()
    return "https://" + url[7:] if url.lower().startswith("http://") else url


def read_gdelt(raw, section):
    out = []
    articles = json.loads(raw.decode("utf-8", "replace"), strict=False).get("articles", [])
    if not isinstance(articles, list):
        raise Refused("not the expected reply")
    for a in articles[:250]:
        if not isinstance(a, dict) or not all(isinstance(a.get(k), str) for k in ("url", "title", "seendate")):
            continue
        url, t = https(a.get("url")), when(a.get("seendate"))
        if url and t and a.get("title"):
            out.append({"section": section, "url": url, "title": str(a["title"]), "time": t, "country": str(a.get("sourcecountry", "")), "feed": False, "summary": ""})
    return out


def read_feed(raw, section):
    if b"\0" in raw or b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise Refused("unsafe feed")
    try:
        root = ElementTree.fromstring(raw)
    except ElementTree.ParseError:
        raise Refused("broken feed")
    out = []
    for item in [e for e in root.iter() if e.tag.split("}")[-1] in ("item", "entry")][:80]:
        got = {}
        for e in item:
            name = e.tag.split("}")[-1].lower()
            value = (e.text or "") if name != "link" else (e.text or "").strip() or (e.get("href", "") if e.get("rel", "alternate") == "alternate" else "")
            if value.strip():
                got.setdefault(name, value)
        t = when(got.get("pubdate") or got.get("published") or got.get("updated") or got.get("date"))
        if got.get("link") and got.get("title") and t:
            out.append({"section": section, "url": https(got["link"]), "title": got["title"], "time": t, "country": "", "feed": True,
                        "summary": got.get("description") or got.get("summary") or ""})
    return out


def gather(sources, now, get=fetch, sleep=time.sleep, gdelt_seconds=240):
    dump, report = [], []
    give_up, misses = time.monotonic() + gdelt_seconds, 0
    hours = sources["gdelt_hours"]
    first = True
    for q in sources["gdelt"]:
        width = timedelta(hours=hours) / q["slices"]
        for i in range(q["slices"]):
            end = now - width * i
            url = GDELT + urlencode({"query": q["query"], "mode": "artlist", "format": "json", "maxrecords": 250, "sort": "hybridrel",
                                     "startdatetime": (end - width).strftime("%Y%m%d%H%M%S"), "enddatetime": end.strftime("%Y%m%d%H%M%S")})
            result = "failed"
            began = time.monotonic()
            for attempt in range(2):
                if misses >= 4 or time.monotonic() > give_up:
                    result = "skipped, GDELT not answering" if result == "failed" else result
                    break
                if not first:
                    sleep(6 + 10 * attempt)
                first = False
                try:
                    found = read_gdelt(get(url, limit=5_000_000, seconds=25), q["section"])
                    dump += found
                    result, misses = str(len(found)), 0
                    break
                except Refused as e:
                    result = str(e)
                except ODD:
                    result = "not the expected reply"
                misses += 1
            report.append((f"GDELT {q['section']} {i + 1}", result))
            print(f"GDELT {q['section']} {i + 1}: {result} ({time.monotonic() - began:.0f}s)", flush=True)
    for f in sources["feeds"]:
        try:
            found = read_feed(get(f["url"], limit=5_000_000), f["section"])
            dump += found
            report.append((f"Feed {f['outlet']}", str(len(found))))
        except Refused as e:
            report.append((f"Feed {f['outlet']}", str(e)))
        except ODD:
            report.append((f"Feed {f['outlet']}", "not the expected reply"))
    seen, unique = set(), []
    for s in dump:
        try:
            host, parts = check_url(s["url"])
        except Refused:
            continue
        if s["time"] > now + timedelta(hours=1):
            continue
        s["title"], s["summary"] = s["title"][:2000], s["summary"][:5000]
        key = (parts.netloc.lower(), parts.path.rstrip("/"), parts.query if len(parts.path) < 3 else "")
        if key not in seen:
            seen.add(key)
            s["site"] = site(host)
            unique.append(s)
    return unique, report
