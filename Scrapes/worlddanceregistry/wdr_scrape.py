"""World Dance Registry harvester: fetch the full results payload per event.

One request per event. events.csv (from wdr_discover.py) is the queue;
raw/<uuid>.json is the cache and the memo -- resume-safe, a re-run only
fetches uuids not already cached.

The site publishes no robots.txt permission signal (the bucket 403s it), so
the rate stays conservative: single worker, >=0.8s between requests, a
truthful contact User-Agent.

Usage:
  py wdr_scrape.py plan       # what would be fetched
  py wdr_scrape.py harvest    # fetch everything not already cached
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
import csv

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import config  # noqa: E402

UA = "data-analytics-committee-research/1.0 (contact: t2coulth@gmail.com)"
BASE = "https://scores.worlddanceregistry.com"
DEST = config.dest_dir("raw", "scrapes", "worlddanceregistry")
CACHE = config.dest_dir("raw", "scrapes", "worlddanceregistry")
EVENTS = os.path.join(DEST, "events.csv")
DELAY = 0.8
BLOCK_STATUSES = (401, 403, 429)
MAX_CONSEC_BLOCKS = 5
_consec = 0


def fetch(url, timeout=120):
    global _consec
    backoff = 5.0
    while True:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                _consec = 0
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in BLOCK_STATUSES:
                _consec += 1
                print("  BLOCK %d/%d: HTTP %d %s" % (
                    _consec, MAX_CONSEC_BLOCKS, e.code, url), flush=True)
                if _consec >= MAX_CONSEC_BLOCKS:
                    raise SystemExit("STOP: %d consecutive blocks" % MAX_CONSEC_BLOCKS)
                time.sleep(min(backoff, 300))
                backoff *= 2
                continue
            raise


def queue():
    if not os.path.exists(EVENTS):
        raise SystemExit("no %s -- run wdr_discover.py first" % EVENTS)
    with open(EVENTS, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def cache_path(uuid):
    return os.path.join(CACHE, "%s.json" % uuid)


def plan():
    q = queue()
    todo = [r for r in q if not os.path.exists(cache_path(r["uuid"]))]
    print("queue: %d events, cached: %d, to fetch: %d" % (
        len(q), len(q) - len(todo), len(todo)))
    for r in todo:
        print("  %s  %s" % (r["uuid"], r["event_name"]))


def harvest():
    q = queue()
    todo = [r for r in q if not os.path.exists(cache_path(r["uuid"]))]
    print("queue %d events, %d already cached, fetching %d" % (
        len(q), len(q) - len(todo), len(todo)), flush=True)
    stats = {"fetched": 0, "errors": 0}
    errors = []
    for n, r in enumerate(todo):
        u, name = r["uuid"], r["event_name"]
        try:
            body = fetch("%s/%s/rounds/routeInfo.json" % (BASE, u))
            # re-serialize pretty-printed rather than writing the API's own
            # (minified) bytes verbatim, so every cached file is readable
            # straight off disk in any editor
            doc = json.loads(body.decode("utf-8", errors="replace"))
            with open(cache_path(u), "w", encoding="utf-8") as f:
                json.dump(doc, f, ensure_ascii=False, indent=2)
            stats["fetched"] += 1
            print("  [%d/%d] %-42s %6.0f KB" % (
                n + 1, len(todo), name[:42], len(body) / 1024.0), flush=True)
            time.sleep(DELAY)
        except SystemExit:
            raise
        except Exception as ex:
            stats["errors"] += 1
            errors.append({"uuid": u, "event_name": name, "error": repr(ex)[:300]})
            print("  ERROR %s (%s): %s" % (name, u, repr(ex)[:160]), flush=True)
    print("DONE: %s into %s" % (json.dumps(stats), CACHE), flush=True)
    if errors:
        json.dump(errors, open(os.path.join(DEST, "harvest_errors.json"), "w"), indent=1)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "plan"
    {"plan": plan, "harvest": harvest}[cmd]()
