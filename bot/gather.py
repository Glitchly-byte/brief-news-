"""Collect recent headlines from GDELT and the news feeds into one list (the dump)."""
import io, json, re, time, zipfile
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode
from xml.etree import ElementTree
from .net import Refused, check_url, fetch, site

GDELT = "https://api.gdeltproject.org/api/v2/doc/doc?"
BULK = "https://storage.googleapis.com/data.gdeltproject.org/gdeltv2/"
HARD = re.compile("ARMEDCONFLICT|NATURAL_DISASTER|ELECTION|LEADER|KILL|PROTEST|TERROR|MILITARY|DIPLOMACY|DISPLACED|EPIDEMIC|CRISISLEX")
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


def read_bulk(raw, now, limit=120_000_000):
    """GDELT's own 15-minute files: a zip holding one tab-separated table of every article it saw."""
    out = []
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
        info = z.infolist()[0]
        if info.file_size > limit:
            raise Refused("too big")
        with z.open(info) as f:
            table = f.read(limit)
    except (zipfile.BadZipFile, IndexError, RuntimeError, NotImplementedError, EOFError, OSError):
        raise Refused("broken file")
    for line in table.split(b"\n")[:20_000]:
        cols = line.split(b"\t")
        if len(cols) < 27 or cols[2] != b"1":
            continue
        m = re.search(rb"<PAGE_TITLE>(.{10,600}?)</PAGE_TITLE>", cols[26])
        t = when(cols[1].decode("ascii", "replace")[:8] + "T" + cols[1].decode("ascii", "replace")[8:14] + "Z")
        if not m or not t:
            continue
        url = https(cols[4].decode("utf-8", "replace"))
        themes = cols[7].decode("ascii", "replace")
        home = cols[3].decode("ascii", "replace").lower()
        section = "cyber" if "CYBER_ATTACK" in themes else "australia" if home.endswith(".au") else "world"
        out.append({"section": section, "url": url, "title": m.group(1).decode("utf-8", "replace"), "time": t, "country": "", "feed": False, "summary": "", "hard": bool(HARD.search(themes))})
    return out


def bulk(sources, now, get, report):
    """Sample files spread over the last few hours."""
    dump, misses = [], 0
    step = now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0) - timedelta(minutes=30)
    for i in range(sources["bulk_files"]):
        t = step - timedelta(minutes=sources["bulk_gap_minutes"] * i)
        began, result = time.monotonic(), "skipped"
        if misses < 3:
            try:
                found = [s for s in read_bulk(get(BULK + t.strftime("%Y%m%d%H%M%S") + ".gkg.csv.zip", limit=40_000_000, seconds=40), now) if s["hard"] or s["section"] != "world"]
                dump += found
                result, misses = str(len(found)), 0
            except Refused as e:
                result, misses = str(e), misses + 1
            except ODD:
                result, misses = "not the expected file", misses + 1
        report.append((f"GDELT file {t:%H:%M}", result))
        print(f"GDELT file {t:%H:%M}: {result} ({time.monotonic() - began:.0f}s)", flush=True)
    return dump


class Unsafe(Refused):
    """What arrived isn't a feed we will open. Worth asking once more, as some sites send the wrong page now and then."""


def read_feed(raw, section):
    # The reasons are fixed words, so nothing from the page reaches the public log.
    if raw.lstrip(b"\xef\xbb\xbf \t\r\n")[:14].lower().startswith((b"<!doctype html", b"<html")):
        raise Unsafe("web page, not a feed")
    for sign, name in ((b"\0", "empty bytes"), (b"<!ENTITY", "entity"), (b"<!DOCTYPE", "doctype")):
        if sign in raw.upper():
            raise Unsafe(f"unsafe feed: {name}")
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


def one_feed(f, get, dump):
    """Adds a feed's stories to the dump. Returns what to report, and whether it was refused as unsafe."""
    try:
        found = read_feed(get(f["url"], limit=5_000_000), f["section"])
    except Refused as e:
        return str(e), isinstance(e, Unsafe)
    except ODD:
        return "not the expected reply", False
    dump += found
    return str(len(found)), False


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
    if sources.get("bulk_files"):
        dump += bulk(sources, now, get, report)
    results, again = {}, []
    for f in sources["feeds"]:
        results[f["url"]], unsafe = one_feed(f, get, dump)
        if unsafe:
            again.append(f)
    if again:
        sleep(60)
    for f in again:
        first = results[f["url"]]
        results[f["url"]] = f"{one_feed(f, get, dump)[0]} (second try, first was {first})"
    report += [(f"Feed {f['outlet']}", results[f["url"]]) for f in sources["feeds"]]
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
