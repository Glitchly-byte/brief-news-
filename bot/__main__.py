"""python -m bot trial | keys | collect OUT | publish IN OUT"""
import base64, json, os, sys, zlib
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from .build import SECTIONS, build, check, prepare
from .gather import gather
from .net import Reader
from .rank import rank

HEADLINES = []  # for the locked preview only
HERE = Path(__file__).resolve().parent.parent


def load(name):
    return json.loads((HERE / "settings" / name).read_text())


def run():
    sources, rules, now = load("sources.json"), load("rules.json"), datetime.now(timezone.utc).replace(microsecond=0)
    dump, report = gather(sources, now)
    print(f"Gathered {len(dump)} headlines", flush=True)
    HEADLINES.extend([s["section"], s["url"], s["title"], int(s["time"].timestamp()), s["feed"], s["summary"][:300]] for s in dump)
    good, dropped = prepare(dump, rules)
    events = rank(good, rules, sources["names"], now)
    print(f"Found {len(events)} events, now reading", flush=True)
    news, tally = build(events, rules, sources["names"], Reader(names=sources["names"]).page, now)
    check(news, rules, now)
    return news, tally, report, dropped, len(dump), len(events)


def show(tally, report, dropped, found, events, news):
    """Counts and site names only. This repo's logs are public, so no story text is ever printed."""
    lines = ["# News bot report", "", "| Source | Headlines |", "| --- | --- |", *(f"| {a} | {b} |" for a, b in report), "",
             f"- Headlines found: {found}", f"- Separate events: {events}", f"- Dropped by the scan: {dict(dropped)}"]
    results = Counter(r for _, r in tally)
    lines += [f"- Pages tried: {len(tally)}, read: {results['read']} ({100 * results['read'] // max(len(tally), 1)}%)",
              "- Stories in the file: " + ", ".join(f"{s} {len(news[s])}" for s in ("major",) + SECTIONS + ("more",)), "",
              "| Result | Pages |", "| --- | --- |", *(f"| {r} | {n} |" for r, n in results.most_common()), "", "| Site | Results |", "| --- | --- |"]
    sites = defaultdict(Counter)
    for s, r in tally:
        sites[s][r] += 1
    lines += [f"| {s} | {', '.join(f'{r} {n}' for r, n in c.most_common())} |" for s, c in sorted(sites.items())]
    text = "\n".join(lines)
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(text + "\n")


def main(args):
    if args[:1] == ["trial"]:
        from .build import BINNED
        from .seal import b64, hand_over
        news, *rest = run()
        show(*rest, news)
        # Locked, so the public log shows nothing readable.
        locked = hand_over(zlib.compress(json.dumps({"news": news, "binned": BINNED, "raw": HEADLINES}).encode(), 9), b64((HERE / "settings" / "preview.pub").read_text()))
        Path("preview.bin").write_bytes(locked)
        text = base64.b64encode(locked).decode()
        for i in range(0, len(text), 30_000):
            print("PREVIEW " + text[i:i + 30_000])
    elif args[:1] == ["keys"]:
        # Prints public halves only. They are safe for anyone to see.
        from .seal import POINT, RAW as FLAT, X25519PrivateKey, keys_from
        if not os.environ.get("NEWS_PASSWORD"):
            return print("No NEWS_PASSWORD secret yet, so there is nothing to do.")
        sign, box = keys_from(os.environ["NEWS_PASSWORD"])
        handover = base64.b64encode(X25519PrivateKey.from_private_bytes(box).public_key().public_bytes(*FLAT)).decode()
        print("CHECK KEY " + base64.b64encode(sign.public_key().public_bytes(*POINT)).decode())
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a") as f:
                f.write(f"handover={handover}\n")
    elif args[:1] == ["collect"] and len(args) == 2:
        from .seal import b64, hand_over
        news, *rest = run()
        show(*rest, news)
        Path(args[1]).write_bytes(hand_over(json.dumps(news).encode(), b64(os.environ["HANDOVER_PUB"])))
    elif args[:1] == ["publish"] and len(args) == 3:
        from .seal import b64, keys_from, seal, take_over
        sign, box = keys_from(os.environ["NEWS_PASSWORD"])
        news = json.loads(take_over(Path(args[1]).read_bytes(), box))
        check(news, load("rules.json"), datetime.now(timezone.utc))
        app_key = b64((HERE / "settings" / "app.pub").read_text(), (65,))
        Path(args[2]).write_bytes(seal(json.dumps(news, separators=(",", ":"), ensure_ascii=False).encode(), app_key, sign))
        print("Signed and locked.")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
