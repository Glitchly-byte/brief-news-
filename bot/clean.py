"""Turn anything from the web into short, plain, harmless text."""
import html, re, unicodedata

TLDS = set("com net org edu gov mil int info biz name pro xyz top site online shop store app dev io ai co me tv zip mov "
           "news media live link click world today tech cloud page web blog club space website press agency digital".split())
OK_PUNCT = set(" .,;:!?'\"()-/&%$@#+*=_[]")
SWAP = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-", "\u2212": "-",
                      "\u2010": "-", "\u2011": "-", "\u00a0": " ", "\u2026": "...", "\u2022": "-"})


def accented(c):
    """Accented Latin letters, in exactly the ranges the app accepts."""
    return unicodedata.category(c)[0] == "L" and (0xC0 <= ord(c) <= 0x2AF or 0x1E00 <= ord(c) <= 0x1EFF)


def untag(text):
    """Remove markup, including markup hidden as &lt;script&gt; one or more layers deep."""
    text = str(text)[:20_000]
    for _ in range(4):
        before = text
        text = re.sub(r"(?is)<(script|style)\b.*?(</\1\s*>|$)", " ", text)
        text = re.sub(r"(?s)<!--.*?(-->|$)", " ", text)
        text = re.sub(r"<[/!?a-zA-Z][^<>]*>", " ", text)
        text = html.unescape(text)
        if text == before:
            break
    return text


def mixed_letters(text):
    """True when one word mixes alphabets, like a Cyrillic 'a' inside 'paypal'."""
    for word in re.findall(r"[^\W\d_]{2,}", text):
        kinds = {unicodedata.name(c, "?").split()[0] for c in word}
        if "LATIN" in kinds and kinds & {"CYRILLIC", "GREEK", "ARMENIAN", "CHEROKEE", "COPTIC"}:
            return True
    return False


ADDRESS = re.compile(r"(?i):\s?/|www\.|[a-z0-9-]+\.[a-z]{2,}|@\S+\.|&#|&[a-z0-9]+;|(?:javascript|vbscript|intent)\s*:|data\s*:\s*text")


def _dot(m):
    label, suffix = m.group(1), m.group(2)
    if suffix[0].isupper() and not suffix.isupper():
        return f"{label}. {suffix}"
    if suffix.lower() in TLDS or len(suffix) == 2:
        return f"{label} dot {suffix}"
    return f"{label}. {suffix}"


def no_addresses(text):
    text = re.sub(r"(?i)\b[a-z][a-z0-9+.-]{1,20}:/{1,}\S*", " ", text)
    text = re.sub(r"(?i)\bwww\.\S+", " ", text)
    text = re.sub(r"(?i)\S+@\S+\.\S+", " ", text)
    text = re.sub(r"(?i)\b(?:[a-z0-9-]+\.)+[a-z]{2,}/\S*", " ", text)
    text = re.sub(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", " ", text)
    for _ in range(6):
        after = re.sub(r"([A-Za-z0-9-]+)\.([A-Za-z]{2,})\b", _dot, text)
        if after == text:
            break
        text = after
    return text


def plain(text, limit):
    # Shorten first, so no headline can be long enough to slow the checks down.
    text = unicodedata.normalize("NFKC", untag(text)[:max(1500, limit * 4)].translate(SWAP)).translate(SWAP)[:6000]
    text = "".join(" " if c in "\r\n\t" else c for c in text if c in "\r\n\t" or unicodedata.category(c)[0] != "C")
    text = no_addresses(text)
    kept = []
    for c in text:
        if c.isascii():
            kept.append(c if c.isalnum() or c in OK_PUNCT else " ")
        elif c in "£€¥°½¼¾" or accented(c):
            kept.append(c)
        elif unicodedata.category(c)[0] != "M":
            kept.append(" ")
    text = re.sub(r"\s+", " ", "".join(kept))
    text = re.sub(r"\s+([,.;:!?])", r"\1", text).strip()
    text = re.sub(r"\b ' s\b", "'s", text)
    # Last resort: break up anything that could still be read as an address, a live link or a hidden character code.
    while ADDRESS.search(text):
        text = re.sub(r"\s+", " ", ADDRESS.sub(lambda m: re.sub(r"[.:/@&;]", " ", m.group()), text)).strip()
    if len(text) > limit:
        text = text[:limit - 3].rsplit(" ", 1)[0].rstrip(" ,;:-") + "..."
    return text


NOISE = re.compile(r"(?i)^\s*(?:(?:live(?: updates?| blog)?|watch(?: live)?|video|breaking(?: news)?|exclusive|listen|photos?|gallery|in pictures)\s*[:|-]\s*)+")
BAIT = re.compile(r"(?i)you won'?t believe|here'?s (?:why|what|how)|this is (?:why|what|how)|what happened next|\bshocking\b|goes viral|everything you need to know|\?$|^\d+ (?:things|reasons|ways)")


def title(text, limit):
    text = NOISE.sub("", untag(text))
    head, cut, tail = re.sub(r"\s+", " ", text).strip().rpartition(" | ")
    if cut and len(head) > 20:
        text = head.split(" | ")[0]
    head, cut, tail = text.rpartition(" - ")
    if cut and len(head) > 20 and len(tail) < 40 and len(tail.split()) <= 5 and tail[:1].isupper():
        text = head
    return plain(text, limit)


def bait(text):
    return bool(BAIT.search(text))
