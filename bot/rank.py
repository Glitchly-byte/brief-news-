"""Group headlines about the same event, sort them into sections and put the biggest first."""
import math, re
from collections import Counter, defaultdict

STOP = set("a an and are as at be been by for from has have he her his how in into is it its more new not of on or our out over says say said she "
           "than that the their them they this to up was we were what when where who why will with you your after amid before about against could "
           "would should may might can just now first two three one day days year years week today live update updates latest news report reports video watch".split())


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
    return groups


def has(text, phrases):
    return any(re.search(r"\b" + re.escape(p.lower()) + r"s?\b", text) for p in phrases)


def describe(group, rules, names, now):
    text = " ".join(s["title"] for s in group[:12]).lower()
    # Copies of one agency story carry the same headline, so they count once towards "confirmed".
    outlets = {s["site"] for s in group}
    versions = {" ".join(sorted(s["words"])): s["site"] for s in group}
    newest = max(s["time"] for s in group)
    age = max((now - newest).total_seconds() / 3600, 0)
    known = len({names[s["site"]] for s in group if s["site"] in names})
    first = group[0]["title"].lower()
    if any(s["section"] == "cyber" and s["feed"] for s in group) or has(first, rules["cyber_words"]):
        section = "cyber"
    elif has(first, rules["australia_words"]) or sum(s["section"] == "australia" for s in group) > len(group) / 2:
        section = "australia"
    else:
        section = "world"
    # Anyone can register 60 websites, so unknown outlets only count in proportion to well-known ones.
    weight = known + min(len(outlets) - known, 2 + 4 * known)
    score = math.log2(1 + weight) + 0.8 * math.log2(1 + known) + (0.6 if any(s["feed"] for s in group) else 0) - age / 10
    if has(text, rules["always_show"]):
        score += 100
    return {"stories": group, "section": section, "score": score, "outlets": len(outlets), "known": known, "newest": newest,
            "confirmed": known >= 1 and len(outlets) >= 2 and len(set(versions.values())) >= 2 and len(versions) >= 2,
            "hide": has(text, rules["never_show"]) or age > rules["max_age_hours"]}


def rank(stories, rules, names, now):
    events = [describe(g, rules, names, now) for g in group(stories)]
    return sorted((e for e in events if not e["hide"]), key=lambda e: -e["score"])
