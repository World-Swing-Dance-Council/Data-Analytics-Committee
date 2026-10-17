"""scoring.dance harvester: discover events, cache their results pages as HTML.

Discovery is a live fetch of https://www.scoring.dance/enUS/recent, which
lists event ids as /enUS/events/<id>/results/ links. This is a ROLLING
window -- an id can fall off the listing over time -- so discovered ids are
UNIONED into a persisted list (raw/_discovered_ids.json) rather than
replaced on every run, and nothing already known is ever forgotten.
An event can still drop off the listing between two runs and never be
seen (City of Angels 2026, id 315 -- DECISIONS.md [91]), so every run also
probes the ids missing from the known range (~80 requests: most answer 404
or have no results yet) and adds any with contest links.

Per event: fetch /enUS/events/<id>/results/ (the contest index, listing
every /enUS/events/<id>/results/<cid>.html link), then fetch every linked
contest page. Cached under the configured data destination (config.py --
"01_raw/scoringdance").

scoring.dance also hosts non-WCS events (bachata, zouk, ...); this script
does not filter them -- that happens in sd_clean.py, where it can be
decided per-row rather than thrown away during the fetch.

Usage:
  py sd_scrape.py                # refresh discovery, harvest everything pending
  py sd_scrape.py discover       # refresh + print the discovered id count, fetch nothing
  py sd_scrape.py --limit N      # harvest at most N pending events (for a quick test run)
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import config  # noqa: E402

UA = "data-analytics-committee-research/1.0 (contact: t2coulth@gmail.com)"
BASE = "https://www.scoring.dance"
CACHE = config.dest_dir("01_raw", "scoringdance")
IDS_PATH = os.path.join(CACHE, "_discovered_ids.json")

BLOCK_STATUSES = (401, 403, 429)
MAX_CONSEC_BLOCKS = 5
_consec = 0


def fetch(url, timeout=60):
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


def discover():
    """Union today's /enUS/recent listing into the persisted id set."""
    if os.path.exists(IDS_PATH):
        known = set(json.load(open(IDS_PATH, encoding="utf-8")))
    else:
        known = set()
    html = fetch(BASE + "/enUS/recent").decode("utf-8", errors="replace")
    seen = {int(m) for m in re.findall(r"/enUS/events/(\d+)/results/", html)}
    union = known | seen
    gaps = sorted(set(range(min(union), max(union) + 1)) - union) if union else []
    found = []
    for eid in gaps:
        try:
            idx = fetch(BASE + "/enUS/events/%d/results/" % eid).decode("utf-8", errors="replace")
        except Exception:  # a 404 is the normal answer for an unused id; a block still stops (SystemExit)
            idx = ""
        if re.search(r"/enUS/events/%d/results/\d+\.html" % eid, idx):
            found.append(eid)
        time.sleep(1)
    print("gap probe: %d ids checked, %d events found %s" % (len(gaps), len(found), found), flush=True)
    union = sorted(union | set(found))
    with open(IDS_PATH, "w", encoding="utf-8") as f:
        json.dump(union, f)
    print("recent listing: %d ids, previously known: %d, union: %d" % (
        len(seen), len(known), len(union)), flush=True)
    return union


def harvest(limit=None):
    ids = discover()
    pending = [eid for eid in ids
               if not os.path.exists(os.path.join(CACHE, "%d_index.html" % eid))]
    if limit is not None:
        pending = pending[:limit]
    print("harvest: %d total ids, %d pending" % (len(ids), len(pending)), flush=True)

    stats = {"events": 0, "contests": 0, "errors": 0, "no_results": 0}
    errors = []
    for n, eid in enumerate(pending):
        idx_path = os.path.join(CACHE, "%d_index.html" % eid)
        try:
            idx = fetch(BASE + "/enUS/events/%d/results/" % eid).decode(
                "utf-8", errors="replace")
            open(idx_path, "w", encoding="utf-8").write(idx)
            time.sleep(1)
            cids = sorted({int(m) for m in re.findall(
                r"/enUS/events/%d/results/(\d+)\.html" % eid, idx)})
            if not cids:
                stats["no_results"] += 1
                print("  event %d: no contest links" % eid, flush=True)
                continue
            for cid in cids:
                cpath = os.path.join(CACHE, "%d_%d.html" % (eid, cid))
                if os.path.exists(cpath):
                    continue
                body = fetch(BASE + "/enUS/events/%d/results/%d.html" % (eid, cid))
                open(cpath, "wb").write(body)
                stats["contests"] += 1
                time.sleep(1)
            stats["events"] += 1
        except SystemExit:
            raise
        except Exception as ex:
            stats["errors"] += 1
            errors.append((eid, repr(ex)[:200]))
            print("  ERROR event %d: %s" % (eid, repr(ex)[:200]), flush=True)
        if (n + 1) % 10 == 0:
            print("  %d/%d events, %d contest pages, %d errors" % (
                n + 1, len(pending), stats["contests"], stats["errors"]), flush=True)
    print("DONE:", json.dumps(stats), flush=True)
    if errors:
        json.dump(errors, open(os.path.join(CACHE, "harvest_errors.json"), "w"), indent=1)


if __name__ == "__main__":
    args = sys.argv[1:]
    only_discover = False
    limit = None
    while args:
        a = args.pop(0)
        if a == "discover":
            only_discover = True
        elif a == "--limit":
            limit = int(args.pop(0))
        else:
            raise SystemExit("unknown argument: %s" % a)
    if only_discover:
        discover()
    else:
        harvest(limit=limit)
