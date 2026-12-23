"""Group headlines about the same event, sort them into sections and put the biggest first."""
import math, re
from collections import Counter, defaultdict

STOP = set("a an and are as at be been by for from has have he her his how in into is it its more new not of on or our out over says say said she "
           "than that the their them they this to up was we were what when where who why will with you your after amid before about against could "
           "would should may might can just now first two three one day days year years week today live update updates latest news report reports video watch dot com net org".split())


RARE = 4.2  # a word in fewer than about 1 in 65 headlines


def words(title):
    out = set()
    for w in re.findall(r"[a-z0-9']+", title.lower()):
        w = re.sub(r"'s?$", "", w)
        if len(w) > 2 and w not in STOP:
            out.add(re.sub(r"(ies)$", "y", w) if w.endswith("ies") else w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w)
    return out


def group(stories):
    for s in stories:
        s["words"] = words(s["title"])
    stories = [s for s in stories if len(s["words"]) >= 3]
    count = Counter(w for s in stories for w in s["words"])
    n = max(len(stories), 1)
    weight = {w: math.log(1 + n / c) for w, c in count.items()}
    groups, index = [], defaultdict(set)
    for s in sorted(stories, key=lambda s: (not s["feed"], s["time"])):
        mine = sum(weight[w] for w in s["words"])
        shared = Counter()
        for w in s["words"]:
            for g in index[w]:
                shared[g] += 1
        best, best_score = None, 0
        for g, k in shared.items():
            if k < 3 and k < len(s["words"]):
                continue
            for other in groups[g][:6]:
                both = s["words"] & other["words"]
                if len(both) < 3:
                    continue
                same = sum(weight[w] for w in both)
                theirs = sum(weight[w] for w in other["words"])
                score = 0.5 * same / (mine + theirs - same) + 0.5 * same / min(mine, theirs)
                if score > best_score:
                    best, best_score = g, score
        if best is None or best_score < 0.46:
            groups.append([])
            best = len(groups) - 1
        groups[best].append(s)
        for w in s["words"]:
            index[w].add(best)
    return merge(groups, weight, full_names(stories))


COMMON = {("white", "house"), ("middle", "east"), ("supreme", "court"), ("prime", "minister"), ("north", "korea"), ("south", "korea"), ("hong", "kong"),
          ("world", "cup"), ("social", "media"), ("high", "court"), ("united", "states"), ("saudi", "arabia"), ("south", "africa"), ("sri", "lanka"), ("premier", "league"),
          ("gold", "coast"), ("los", "angeles"), ("human", "right"), ("climate", "change"), ("air", "force"), ("elon", "musk"), ("christmas", "eve"), ("santa", "claus")}


def full_names(stories):
    """Pairs of words that nearly always appear together, like 'clint eastwood'. A shared one means the same subject."""
    single, pair = Counter(), Counter()
    # Each wording once, so one story printed by a chain of papers doesn't invent a name.
    for s in {frozenset(s["words"]): s for s in stories}.values():
        order = [w for w in (next(iter(words(t)), None) for t in re.findall(r"[A-Za-z0-9']+", s["title"])) if w]
        single.update(set(order))
        pair.update({p for p in zip(order, order[1:]) if p[0] != p[1]})
    return {p for p, c in pair.items() if c >= 40 and c >= 0.65 * max(single[p[0]], single[p[1]]) and p not in COMMON}


def merge(groups, weight, names):
    """Join groups about one event that were worded differently, like 'Eastwood dies' and 'Eastwood dead at 96'."""
    def core(g):
        count = Counter(w for s in g for w in s["words"])
        return {w for w, c in count.items() if c >= 0.5 * len(g)}
    groups = sorted(groups, key=len, reverse=True)
    cores, index, out = [], defaultdict(set), []
    for g in groups:
        mine = core(g)
        total = sum(weight[w] for w in mine)
        best, best_score = None, 0
        for i in {i for w in mine for i in index[w]}:
            both = mine & cores[i]
            rare = [w for w in both if weight[w] > RARE]
            if len(both) < 2 or not rare or (len(both) < 3 and len(rare) < 2):
                continue
            score = sum(weight[w] for w in both) / min(total, sum(weight[w] for w in cores[i]))
            if score > best_score:
                best, best_score = i, score
        for a, b in names:
            if a in mine and b in mine:
                same = [i for i in index[a] & index[b]]
                if same and best_score < 0.95:
                    best, best_score = min(same), 1
        if best is not None and best_score >= 0.5:
            out[best] += g
        else:
            out.append(list(g))
            cores.append(mine)
            for w in mine:
                index[w].add(len(out) - 1)
    return out


def has(text, phrases):
    return any(re.search(r"\b" + re.escape(p.lower()) + r"s?\b", text) for p in phrases)


# Features, columns, quizzes and how-tos. Good reads, but not the main news.
SOFT = re.compile(r"\b(?:I|I'm|I've|my|me)\b(?!.{0,3}['’\"])|\b(?:here's|here is|how to|what to know|key takeaways|best time to|explained|quiz|podcast|opinion|analysis|in pictures|gallery|recipe|christmas questions|for pete's sake|it's a different story|is one of them)\b|^(?:the|why|how|what|who|when|where) [^:?]{2,20}:|^(?:why|how|what|who|should|can)\b|\?$", re.I)


def soft(title):
    """True for headlines that read like a feature. Quoted words are ignored, since news quotes people."""
    bare = re.sub(r"(?<!\w)['‘\"“].*?['’\"”](?!\w)", "", title)
    return len(title) > 115 or bool(SOFT.search(bare))


def describe(group, rules, names, now):
    text = " ".join(s["title"] for s in group[:12]).lower()
    # Copies of one agency story carry the same headline, so they count once towards "confirmed".
    outlets = {s["site"] for s in group}
    versions = {" ".join(sorted(s["words"])): s["site"] for s in sorted(group, key=lambda s: s["site"] in names)}
    newest = max(s["time"] for s in group)
    age = max((now - newest).total_seconds() / 3600, 0)
    known = len({names[s["site"]] for s in group if s["site"] in names})
    first = group[0]["title"].lower()
    local = sum(has(s["title"].lower(), rules["australia_words"]) for s in group)
    abroad = any(s["feed"] and s["section"] == "world" for s in group) or any(s["site"] in names and not s["site"].endswith(".au") and s["site"] != "theguardian.com" for s in group)
    cyber = sum(has(s["title"].lower(), rules["cyber_words"]) for s in group)
    if any(s["section"] == "cyber" and s["feed"] for s in group) or cyber >= max(1, len(group) * 0.34):
        section = "cyber"
    elif local >= max(1, len(group) * 0.34) or (not abroad and not has(text, rules["overseas_words"]) and sum(s["site"].endswith(".au") or s["section"] == "australia" and s["feed"] for s in group) > len(group) / 2):
        section = "australia"
    else:
        section = "world"
    # Anyone can register 60 websites, so unknown outlets only count in proportion to well-known ones.
    # Chains print one story on dozens of sites, so count different wordings, not sites.
    unknown = len({v for v in versions.values() if v not in names})
    weight = known + min(unknown, 2 + 4 * known)
    score = math.log2(1 + weight) + 0.8 * math.log2(1 + known) + (0.6 if any(s["feed"] for s in group) else 0) - age / 16
    # Australian papers share stories word for word. That isn't confirmation, but being run all over the country does mean it's a main story.
    reach = len({s["site"] for s in group if s["site"].endswith(".au")})
    if section == "australia":
        score += 0.45 * math.log2(max(reach, 1))
    if sum(soft(s["title"]) for s in group) > len(group) / 2:
        score -= 1.5
    if has(text, rules["always_show"]):
        score += 100
    return {"stories": group, "section": section, "score": score, "outlets": len(set(versions.values())), "known": known, "newest": newest,
            "confirmed": len(versions) >= 2 and (known >= 2 or (known == 1 and unknown >= 3)),
            "hide": has(text, rules["never_show"]) or age > rules["max_age_hours"]}


def rank(stories, rules, names, now):
    events = [describe(g, rules, names, now) for g in group(stories)]
    return sorted((e for e in events if not e["hide"]), key=lambda e: -e["score"])
