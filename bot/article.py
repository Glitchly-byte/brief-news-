"""Pull the opening sentences out of a news page. Nothing on the page is ever run."""
import json, re, time
from html.parser import HTMLParser
from .net import Refused

SKIP = {"script", "style", "noscript", "nav", "aside", "footer", "header", "form", "figure", "button", "svg", "template", "iframe", "select"}
VOID = {"br", "img", "meta", "link", "input", "hr", "source", "wbr", "area", "base", "col", "embed", "track"}
JUNK = re.compile(r"(?i)cookie|subscribe|sign up|newsletter|advertis|all rights reserved|follow us|click here|read more|^share\b|javascript|log ?in to|your browser|copyright|getty images|^published|^updated|^by [A-Z]|support independent|download (the|our) app|whatsapp")
ABBR = re.compile(r"(?:\b(?:Mr|Mrs|Ms|Dr|Prof|Sen|Rep|Gov|Gen|Lt|Sgt|Col|St|Jr|Sr|No|vs|Inc|Ltd|Co|Corp|Jan|Feb|Aug|Sept|Oct|Nov|Dec)|\b[A-Z]|\b[ap]\.m|\be\.g|\bi\.e)\.$")


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip, self.in_article, self.p, self.ld = 0, 0, None, None
        self.article, self.other, self.json, self.meta = [], [], [], {}

    def end_p(self):
        if self.p is not None:
            text = re.sub(r"\s+", " ", "".join(self.p)[:20_000]).strip()[:5000]
            if text and len(self.article) + len(self.other) < 2000:
                (self.article if self.in_article else self.other).append(text)
            self.p = None

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag == "meta":
            key = (a.get("property") or a.get("name") or "").lower()
            self.meta.setdefault(key, a.get("content", ""))
        elif tag == "script" and a.get("type", "").lower() == "application/ld+json":
            self.ld = []
        if tag in SKIP:
            self.skip += 1
        elif tag in ("article", "main"):
            self.in_article += 1
        elif tag == "p" and not self.skip:
            self.end_p()
            self.p = []
        elif tag == "br" and self.p is not None:
            self.p.append(" ")

    def handle_endtag(self, tag):
        if tag == "script" and self.ld is not None:
            self.json.append("".join(self.ld))
            self.ld = None
        if tag in SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag == "p":
            self.end_p()
        elif tag in ("article", "main"):
            self.end_p()
            self.in_article = max(0, self.in_article - 1)

    def handle_data(self, data):
        if self.ld is not None:
            self.ld.append(data)
        elif self.p is not None and not self.skip:
            self.p.append(data)


def ld_items(blocks):
    stack, seen = [], 0
    for b in blocks[:10]:
        try:
            stack.append(json.loads(b))
        except (ValueError, RecursionError):
            pass
    while stack and seen < 3000:
        seen += 1
        x = stack.pop()
        if isinstance(x, dict):
            yield x
            stack.extend(x.values())
        elif isinstance(x, list):
            stack.extend(x)


def sentences(text):
    out, start = [], 0
    for m in re.finditer(r"[.!?][\"')\u201d\u2019]*\s+(?=[\"'(\u201c\u2018]?[A-Z0-9])", text):
        piece = text[start:m.end()].strip()
        if ABBR.search(piece[-12:]):
            continue
        out.append(piece)
        start = m.end()
    if text[start:].strip():
        out.append(text[start:].strip())
    return out


def opening(raw, count, chars):
    text = raw.decode("utf-8", "replace")
    m = re.search(rb"(?i)charset=[\"']?([a-z0-9_-]+)", raw[:4000])
    if m and m.group(1).lower() not in (b"utf-8", b"utf8"):
        try:
            text = raw.decode(m.group(1).decode(), "replace")
        except LookupError:
            pass
    page = Page()
    try:
        stop = time.monotonic() + 5
        for i in range(0, len(text), 50_000):
            page.feed(text[i:i + 50_000])
            if time.monotonic() > stop:
                raise Refused("page too messy")
            if len(page.rawdata) > 1_000_000:
                raise Refused("page too messy")
        page.close()
    except (AssertionError, RecursionError):
        raise Refused("broken page")
    page.end_p()
    robots = (page.meta.get("robots", "") + "," + page.meta.get("briefnewsbot", "")).lower().replace(" ", "")
    if "nosnippet" in robots or re.search(r"max-snippet:0\b", robots):
        raise Refused("site says no excerpts")
    body = ""
    for item in ld_items(page.json):
        if str(item.get("isAccessibleForFree", "")).lower() == "false":
            raise Refused("paywall")
        if isinstance(item.get("articleBody"), str) and len(item["articleBody"]) > len(body):
            body = item["articleBody"][:20_000]
    if page.meta.get("article:content_tier", "").lower() in ("locked", "metered"):
        raise Refused("paywall")
    paras = page.article if sum(map(len, page.article)) > 300 else page.article + page.other
    good = [p for p in paras if len(p) >= 60 and not JUNK.search(p[:160])]
    if sum(map(len, good)) < 300 and len(body) > 300:
        good = [p for p in re.split(r"\n+", body) if len(p) >= 60 and not JUNK.search(p[:160])]
    if sum(map(len, good)) < 300:
        raise Refused("no article text")
    picked, total = [], 0
    for s in (s for p in good[:6] for s in sentences(p)):
        if len(picked) >= count or (picked and total + len(s) > chars):
            break
        picked.append(s)
        total += len(s) + 1
    return " ".join(picked)
