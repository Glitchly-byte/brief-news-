"""Turn ranked events into the finished news file, then check it strictly."""
import hashlib, re, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from .article import opening
from .clean import ADDRESS, accented, bait, plain, title, untag
from .net import Refused
from .rank import words
from .scan import suspicious

# What was dropped, for the locked preview only. Never printed.
BINNED = []
SECTIONS = ("world", "australia", "cyber")


def outlet(s, names):
    # Outlets we don't know are labelled, so "bbc-news.xyz" can't pass itself off as the BBC.
    return names.get(s["site"]) or plain(s["site"].split(".")[0].replace("-", " ").title(), 28) + " (unlisted)"


def stamp(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


SPLIT = re.compile(r"\s+[-|:\u2013\u2014\u00bb\u2022]\s+")


def drop_site_names(dump):
    """Cut endings a site puts on every headline, like ' - Graphic Online, Ghana'. Otherwise they glue its stories together."""
    for _ in range(2):
        ends = {}
        for s in dump:
            parts = SPLIT.split(s["title"])
            if len(parts) > 1:
                ends.setdefault((s["site"], parts[-1]), set()).add(s["title"])
        for s in dump:
            parts = list(SPLIT.finditer(s["title"]))
            if parts and len(ends.get((s["site"], s["title"][parts[-1].end():]), ())) >= 3:
                s["title"] = s["title"][:parts[-1].start()]


def prepare(dump, rules):
    """Scan and clean every headline before anything else looks at it."""
    good, dropped = [], Counter()
    drop_site_names(dump)
    for s in dump:
        reason = suspicious(untag(s["title"]))
        if s["summary"] and suspicious(untag(s["summary"])):
            s["summary"] = ""
        s["title"] = title(s["title"], rules["title_chars"])
        # Look again after cleaning, in case cleaning removed a disguise.
        reason = reason or suspicious(s["title"])
        if reason or len(s["title"]) < 20:
            dropped[reason or "headline too short"] += 1
            BINNED.append([reason or "headline too short", s["site"], s["title"], untag(s["summary"])[:600]])
            continue
        good.append(s)
    return good, dropped


def typical(event):
    """How closely each headline matches what everyone else is saying. Opinion pieces score low."""
    seen = {frozenset(s["words"]) for s in event["stories"]}
    count = Counter(w for v in seen for w in v)
    return lambda s: sum(count[w] for w in s["words"]) / (len(seen) * (len(s["words"]) + 2))


def headline(event, names):
    fit = typical(event)

    def cost(s):
        t = s["title"]
        return (s["site"] not in names, bait(t), t.isupper(), t.endswith("..."), -round(fit(s) * 8), max(0, len(t) - 85) + max(0, 35 - len(t)), len(t))
    return min(event["stories"], key=cost)["title"]


def read(event, rules, names, page, tally):
    """Try a few outlets until one gives us its opening sentences."""
    tried = set()
    fit = typical(event)

    def order(s):
        # Known outlets first, then whichever headline is most typical of the group, so we open the news and not an opinion piece.
        return (s["site"] in rules["paywalled"], s["site"] not in names, -round(fit(s) * 8), not s["feed"], -s["time"].timestamp())
    for s in sorted(event["stories"], key=order):
        if s["site"] in tried or len(tried) >= rules["tries_per_story"]:
            continue
        # A Texan fire warning can look just like an Australian one, so an Australian story has to come from an Australian or well-known outlet.
        if event["section"] == "australia" and not s["site"].endswith(".au") and s["site"] not in names:
            continue
        tried.add(s["site"])
        try:
            text = opening(page(s["url"]), rules["opening_sentences"], rules["opening_chars"])
            reason = suspicious(text)
            if reason:
                BINNED.append([reason, s["site"], s["title"], text])
                raise Refused("dropped: " + reason)
            text = plain(text, rules["opening_chars"])
            if suspicious(text):
                raise Refused("dropped: " + suspicious(text))
            known = [x["words"] for x in event["stories"] if x["site"] in names] or [s["words"]]
            if s["site"] not in names and len(words(text) & set().union(*known)) < 2:
                raise Refused("text doesn't match the headline")
            if len(text) < 80:
                raise Refused("no article text")
            tally.append((s["site"], "read"))
            return text, s
        except Refused as e:
            tally.append((s["site"], str(e)))
    for s in event["stories"]:
        text = plain(s["summary"], rules["opening_chars"]) if s["summary"] else ""
        if len(text) >= 60:
            return text, s
    return "", None


def refs(event, used, rules, names):
    out, seen = [], set()
    for s in sorted(event["stories"], key=lambda s: (s is not used, s["site"] not in names, not s["feed"], s["time"])):
        name = outlet(s, names)
        if name and name not in seen and len(out) < rules["refs_per_story"]:
            seen.add(name)
            out.append({"outlet": name, "title": s["title"], "time": stamp(s["time"])})
    return out


def build(events, rules, names, page, now):
    chosen, tally = {s: [] for s in SECTIONS}, []
    for e in events:
        if len(chosen[e["section"]]) < rules["stories_per_section"] * 3:
            chosen[e["section"]].append(e)
    flat = [e for s in SECTIONS for e in chosen[s]]
    stop = time.monotonic() + rules["reading_seconds"]

    def one(e):
        return read(e, rules, names, page, tally) if time.monotonic() < stop else ("", None)
    with ThreadPoolExecutor(16) as pool:
        texts = list(pool.map(one, flat))
    made = {s: [] for s in SECTIONS}
    used = set()
    for e, (text, source) in zip(flat, texts):
        if text and len(made[e["section"]]) < rules["stories_per_section"]:
            head = headline(e, names)
            made[e["section"]].append({
                "id": hashlib.sha256(min(s["url"] for s in e["stories"]).encode()).hexdigest()[:12], "title": head, "opening": text,
                "from": outlet(source, names), "outlets": e["outlets"], "time": stamp(e["newest"]),
                "status": "confirmed" if e["confirmed"] else "unconfirmed", "refs": refs(e, source, rules, names)})
            used.add(id(e))
    major = []
    top = [(e, s) for e in flat if id(e) in used for s in made[e["section"]] if e["outlets"] >= rules["major_min_outlets"] and e["confirmed"]
           and e["known"] >= 2 and s["id"] == hashlib.sha256(min(x["url"] for x in e["stories"]).encode()).hexdigest()[:12]]
    if top:
        e, s = max(top, key=lambda p: p[0]["score"])
        made[e["section"]].remove(s)
        major = [s]
    more = []
    for e in events:
        if id(e) not in used and len(more) < rules["more_headlines"] and (e["outlets"] > 1 or e["known"]):
            best = min(e["stories"], key=lambda s: (s["title"] != headline(e, names)))
            more.append({"title": best["title"], "outlet": outlet(best, names), "section": e["section"], "time": stamp(e["newest"])})
    news = {"v": 1, "made": stamp(now), "expires": stamp(now + timedelta(hours=rules["expires_hours"])), "major": major, **made, "more": more}
    return news, tally


class BadNews(Exception):
    pass


TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")


def text_ok(value, limit, where):
    if not isinstance(value, str) or not 1 <= len(value) <= limit:
        raise BadNews(where + ": length")
    for c in value:
        if not (c.isascii() and c.isprintable() or c in "£€¥°½¼¾" or accented(c)):
            raise BadNews(where + ": character")
    if re.search(r"[<>{}\\`|~^]", value) or ADDRESS.search(value):
        raise BadNews(where + ": code or address")


def exact(item, keys, where):
    if not isinstance(item, dict) or set(item) != set(keys):
        raise BadNews(where + ": shape")


def moment(value):
    if not isinstance(value, str) or not TIME.fullmatch(value):
        raise BadNews("file: time")
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        raise BadNews("file: impossible time")


def check(news, rules, now=None):
    """The last gate before signing. Anything unexpected stops the whole file."""
    exact(news, ("v", "made", "expires", "major", "more") + SECTIONS, "file")
    if news["v"] != 1 or len(news["major"]) > 1 or len(news["more"]) > rules["more_headlines"]:
        raise BadNews("file: counts")
    made = moment(news["made"])
    if moment(news["expires"]) - made != timedelta(hours=rules["expires_hours"]):
        raise BadNews("file: expiry")
    if now and not timedelta(minutes=-5) <= now - made <= timedelta(hours=2):
        raise BadNews("file: made at the wrong time")
    times = []
    ids = []
    for name in ("major",) + SECTIONS:
        if not isinstance(news[name], list) or len(news[name]) > rules["stories_per_section"]:
            raise BadNews(name + ": counts")
        for s in news[name]:
            exact(s, ("id", "title", "opening", "from", "outlets", "time", "status", "refs"), name)
            if not isinstance(s["id"], str) or not re.fullmatch(r"[0-9a-f]{12}", s["id"]) or s["status"] not in ("confirmed", "unconfirmed") or type(s["outlets"]) is not int or not 1 <= s["outlets"] <= 5000:
                raise BadNews(name + ": values")
            ids.append(s["id"])
            text_ok(s["title"], rules["title_chars"], "title")
            text_ok(s["opening"], rules["opening_chars"], "opening")
            text_ok(s["from"], 40, "outlet")
            times.append(s["time"])
            if not isinstance(s["refs"], list) or not 1 <= len(s["refs"]) <= rules["refs_per_story"]:
                raise BadNews("refs: counts")
            for r in s["refs"]:
                exact(r, ("outlet", "title", "time"), "refs")
                text_ok(r["outlet"], 40, "outlet")
                text_ok(r["title"], rules["title_chars"], "title")
                times.append(r["time"])
    for m in news["more"]:
        exact(m, ("title", "outlet", "section", "time"), "more")
        text_ok(m["title"], rules["title_chars"], "title")
        text_ok(m["outlet"], 40, "outlet")
        times.append(m["time"])
        if m["section"] not in SECTIONS:
            raise BadNews("more: section")
    if len(ids) != len(set(ids)) or any(moment(t) > made + timedelta(hours=1) for t in times):
        raise BadNews("file: ids or times")
    if not ids and not news["more"]:
        raise BadNews("file: empty")
