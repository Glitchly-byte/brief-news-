"""Fetch public web pages safely. HTTPS only, never private addresses, always size and time limited."""
import http.client, ipaddress, re, socket, ssl, threading, time
from urllib.parse import urljoin, urlsplit

AGENT_TOKEN = "BriefNewsBot"
AGENT = AGENT_TOKEN + "/1.0 (personal news reader; github.com/Glitchly-byte/brief-news-)"
CTX = ssl.create_default_context()
TWO_PART = {"com.au", "net.au", "org.au", "gov.au", "edu.au", "co.uk", "org.uk", "gov.uk", "ac.uk", "co.nz", "govt.nz", "co.za",
            "com.sg", "com.my", "co.in", "com.br", "co.jp", "com.hk", "com.ph", "com.pk", "com.ng", "co.ke", "co.id", "com.tr"}


class Refused(Exception):
    """A page we will not or cannot read. The first argument is a short reason."""


def site(host):
    parts = host.lower().rstrip(".").split(".")
    return ".".join(parts[-(3 if ".".join(parts[-2:]) in TWO_PART else 2):])


def check_url(url):
    if len(url) > 2000:
        raise Refused("bad address")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise Refused("bad address")
    host = (parts.hostname or "").rstrip(".").lower()
    if parts.scheme != "https" or port not in (None, 443) or parts.username or parts.password:
        raise Refused("bad address")
    if not re.fullmatch(r"([a-z0-9-]+\.)+[a-z][a-z0-9-]+", host) or re.search(r"[\x00-\x20\x7f]", url):
        raise Refused("bad address")
    return host, parts


def public_ip(host):
    try:
        found = {i[4][0] for i in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
    except OSError:
        raise Refused("no such site")
    # Every answer must be public, so a site can't mix in an internal address.
    if not found or any(not ipaddress.ip_address(a).is_global or ipaddress.ip_address(a).is_multicast for a in found):
        raise Refused("private address")
    # IPv4 only: some IPv6 ranges are a disguise for private IPv4 addresses.
    plain = sorted(a for a in found if ":" not in a)
    if not plain:
        raise Refused("no usable address")
    return plain[0]


class Pinned(http.client.HTTPSConnection):
    """Connects to the exact address that was checked, so it can't be swapped afterwards."""

    def __init__(self, host, ip, timeout):
        super().__init__(host, timeout=timeout, context=CTX)
        self.ip = ip

    def connect(self):
        raw = socket.create_connection((self.ip, 443), self.timeout)
        self.sock = raw
        self.sock = CTX.wrap_socket(raw, server_hostname=self.host)


def hang_up(conn):
    try:
        conn.sock.shutdown(socket.SHUT_RDWR)
    except (OSError, AttributeError):
        pass


def fetch_once(url, limit, kinds, deadline):
    host, parts = check_url(url)
    conn = Pinned(host, public_ip(host), timeout=8)
    # A hostile site can send one byte at a time forever, so cut the line when time is up.
    alarm = threading.Timer(max(deadline - time.monotonic(), 0.1), hang_up, [conn])
    alarm.daemon = True
    alarm.start()
    try:
        path = (parts.path or "/") + ("?" + parts.query if parts.query else "")
        conn.request("GET", path.encode("ascii", "ignore").decode(), headers={
            "User-Agent": AGENT, "Accept": ", ".join(kinds) or "*/*", "Accept-Encoding": "identity", "Connection": "close"})
        r = conn.getresponse()
        if r.status in (301, 302, 303, 307, 308):
            return r.status, urljoin(url, r.getheader("Location") or ""), b""
        if r.status != 200:
            return r.status, None, b""
        kind = (r.getheader("Content-Type") or "").split(";")[0].strip().lower()
        if kinds and kind not in kinds:
            raise Refused("not a page")
        if (r.getheader("Content-Encoding") or "identity").lower() != "identity":
            raise Refused("compressed")
        body = bytearray()
        while True:
            if time.monotonic() > deadline:
                raise Refused("too slow")
            piece = r.read1(65536)
            if not piece:
                break
            body += piece
            if len(body) > limit:
                raise Refused("too big")
        if r.length:
            raise Refused("page cut off")
        return 200, None, bytes(body)
    except Refused:
        raise
    except (OSError, http.client.HTTPException, ValueError):
        raise Refused("connection failed")
    finally:
        alarm.cancel()
        conn.close()


def fetch(url, limit=3_000_000, kinds=(), before_hop=None, seconds=20):
    deadline = time.monotonic() + seconds
    for _ in range(5):
        if before_hop:
            before_hop(url)
        status, move, body = fetch_once(url, limit, kinds, deadline)
        if status == 200:
            return body
        if move is None:
            raise Refused({401: "blocked", 402: "paywall", 403: "blocked", 429: "blocked", 451: "blocked"}.get(status, "error page"))
        url = move
    raise Refused("too many redirects")


def robots_rules(text):
    """The rules that apply to us: our own group if a site names us, otherwise the '*' group."""
    groups, agents, rules, in_rules = {}, [], None, False
    for line in text.splitlines():
        key, _, value = line.split("#")[0].partition(":")
        key, value = key.strip().lower(), value.strip()
        if key == "user-agent":
            if in_rules:
                agents, in_rules = [], False
            agents.append(value.lower())
            groups.setdefault(value.lower(), [])
        elif key in ("allow", "disallow") and agents:
            in_rules = True
            if value:
                for a in agents:
                    groups[a].append((key == "allow", value))
    return groups.get(AGENT_TOKEN.lower(), groups.get("*", []))


def matches(rule, path):
    """Match a robots.txt rule piece by piece. No regex, so no rule can be built to freeze it."""
    end = rule.endswith("$")
    pieces = rule.rstrip("$").split("*")
    if not path.startswith(pieces[0]):
        return False
    at = len(pieces[0])
    if len(pieces) == 1:
        return not end or at == len(path)
    for piece in pieces[1:-1]:
        found = path.find(piece, at)
        if found < 0:
            return False
        at = found + len(piece)
    last = pieces[-1]
    return path.endswith(last) and len(path) - len(last) >= at if end else path.find(last, at) >= 0


def robots_allows(rules, path):
    best = (-1, True)
    for allow, rule in rules:
        if matches(rule, path):
            best = max(best, (len(rule), allow))
    return best[1]


class Reader:
    """Opens article pages politely: obeys robots.txt and leaves a gap between visits to one site."""

    def __init__(self, gap=1.5, names=None):
        self.gap, self.lock, self.hosts, self.names = gap, threading.Lock(), {}, names or {}

    def before_hop(self, url):
        host, parts = check_url(url)
        with self.lock:
            state = self.hosts.setdefault(host, {"lock": threading.Lock(), "rules": None, "last": 0.0})
        with state["lock"]:
            if state["rules"] is None:
                state["rules"] = self.load(host)
            path = (parts.path or "/") + ("?" + parts.query if parts.query else "")
            if state["rules"] is False or not robots_allows(state["rules"], path):
                raise Refused("site says no bots")
            wait = state["last"] + self.gap - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            state["last"] = time.monotonic()

    def load(self, host):
        url = f"https://{host}/robots.txt"
        try:
            for _ in range(4):
                status, move, body = fetch_once(url, 500_000, (), time.monotonic() + 10)
                if status == 200:
                    return robots_rules(body.decode("utf-8", "replace"))
                if move is None:
                    return [] if status in (404, 410) else False
                url = move
        except Refused:
            pass
        return False

    def page(self, url):
        home = site(check_url(url)[0])

        def hop(to):
            # A link that bounces to another site must not be credited to the first one.
            now = site(check_url(to)[0])
            if now != home and (home not in self.names or self.names.get(now) != self.names[home]):
                raise Refused("moved to another site")
            self.before_hop(to)
        return fetch(url, kinds=("text/html", "application/xhtml+xml"), before_hop=hop)
