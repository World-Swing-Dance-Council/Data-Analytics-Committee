"""World Dance Registry event discovery.

scores.worlddanceregistry.com has no sitemap, no directory listing and no
search -- the bucket root and /events both 403. There is no single URL that
lists "every event." Discovery is instead the union of several imperfect
channels, each of which finds a different subset of event UUIDs:

  1. Wayback Machine CDX API (http://web.archive.org/cdx/search/cdx) --
     public, free, no key needed. Measured live before writing this: it
     already holds real event UUIDs for this exact domain.
  2. Common Crawl index API (https://index.commoncrawl.org) -- same idea,
     queried per-snapshot across a spread of crawls. MEASURED, recorded
     honestly: across 6 crawls spanning 2022-2026 it found this domain's
     robots.txt and NOTHING else. Common Crawl discovers pages by following
     links between crawled sites, and nothing public links to these
     UUID-addressed S3 pages, so this channel is expected to contribute
     close to zero here. Kept anyway because it is cheap, harmless, and
     costs nothing when it comes back empty -- see ../../DECISIONS.md.
  3. Local-cache grep -- zero network cost. Event organizers sometimes
     cross-post results across platforms, so this greps the HTML already
     harvested by the eepro/danceconvention/scoringdance scrapers (under
     the shared data destination) for stray worlddanceregistry.com links.
  4. known_uuids.txt (the "Data Modelling/Manual Inputs" folder -- not the
     DATA-side 01_raw/worlddanceregistry/ raw cache) --
     a plain manual escape hatch. One UUID per line (# comments allowed).
     Paste in anything you find by hand that the automated channels missed.

Every candidate UUID is probed with the cheap existence check
(GET /<uuid>/routeInfo.json -> {eventName}) before being trusted, and
already-known events are never re-probed. Output: events.csv (uuid,
event_name, discovery_channel, first_seen) under the configured data
destination.

Usage:
  py wdr_discover.py            # run all channels, probe new candidates
  py wdr_discover.py candidates # print candidate counts per channel, probe nothing
"""
import csv
import datetime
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
BASE = "https://scores.worlddanceregistry.com"
DEST = config.dest_dir("01_raw", "worlddanceregistry")
EVENTS = os.path.join(DEST, "events.csv")
KNOWN_UUIDS_FILE = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                                                 "Manual Inputs", "known_uuids.txt"))  # hand-maintained ([166])

# WDR event UUIDs are version 1 with a shared node id -- the discriminator
# against the main site's unrelated v4 ids.
V1_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-1[0-9a-f]{3}-[0-9a-f]{4}-0aa72bbce9ea")

# A spread of Common Crawl snapshots across the site's plausible lifetime.
# Measured to add ~nothing (see module docstring); kept small on purpose.
CC_CRAWL_IDS = ["CC-MAIN-2022-05", "CC-MAIN-2023-06", "CC-MAIN-2023-50",
                "CC-MAIN-2024-33", "CC-MAIN-2024-51", "CC-MAIN-2025-21"]


def fetch(url, timeout=90):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


# --------------------------------------------------------------- channels

def wayback_candidates():
    url = ("http://web.archive.org/cdx/search/cdx?url=%s*&output=json"
           "&collapse=urlkey" % BASE.replace("https://", ""))
    try:
        body = fetch(url).decode("utf-8", errors="replace")
    except Exception as ex:
        print("  wayback channel failed: %s" % repr(ex)[:150], flush=True)
        return set()
    return set(V1_RE.findall(body))


def commoncrawl_candidates():
    found = set()
    for cid in CC_CRAWL_IDS:
        url = ("https://index.commoncrawl.org/%s-index?url=%s*&output=json"
               % (cid, BASE.replace("https://", "")))
        try:
            body = fetch(url, timeout=90).decode("utf-8", errors="replace")
            found |= set(V1_RE.findall(body))
        except urllib.error.HTTPError as e:
            if e.code != 404:  # 404 = "nothing in this snapshot", not an error
                print("  commoncrawl %s: HTTP %d" % (cid, e.code), flush=True)
        except Exception as ex:
            print("  commoncrawl %s failed: %s" % (cid, repr(ex)[:150]), flush=True)
        time.sleep(1)
    return found


def local_cache_candidates():
    """Grep the HTML this repo has already scraped from the other sources
    for stray links to worlddanceregistry.com -- zero extra network cost."""
    found = set()
    root = config.data_root()
    for source in ("eepro", "danceconvention", "scoringdance"):
        raw_dir = os.path.join(root, "01_raw", source)
        if not os.path.isdir(raw_dir):
            continue
        for fn in os.listdir(raw_dir):
            path = os.path.join(raw_dir, fn)
            if not os.path.isfile(path):
                continue
            try:
                text = open(path, encoding="utf-8", errors="replace").read()
            except OSError:
                continue
            found |= set(V1_RE.findall(text))
    return found


def manual_candidates():
    if not os.path.exists(KNOWN_UUIDS_FILE):
        open(KNOWN_UUIDS_FILE, "w", encoding="utf-8").write(
            "# one WDR event UUID per line, '#' comments allowed\n")
        return set()
    found = set()
    for line in open(KNOWN_UUIDS_FILE, encoding="utf-8"):
        line = line.split("#", 1)[0].strip()
        if line:
            found |= set(V1_RE.findall(line))
    return found


# ----------------------------------------------------------------- probe

def probe_name(uuid):
    """Cheap existence check. Returns event_name, or None if not live."""
    try:
        body = fetch("%s/%s/routeInfo.json" % (BASE, uuid), timeout=30)
    except Exception:
        return None
    try:
        doc = json.loads(body.decode("utf-8", errors="replace"))
    except ValueError:
        return None
    name = ((doc.get("data") or {}).get("eventName") or "").strip()
    return name or None


def load_events():
    rows = {}
    if os.path.exists(EVENTS):
        with open(EVENTS, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                rows[r["uuid"]] = r
    return rows


def write_events(rows):
    cols = ["uuid", "event_name", "discovery_channel", "first_seen"]
    with open(EVENTS, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for u in sorted(rows, key=lambda x: rows[x]["event_name"]):
            w.writerow({c: rows[u].get(c, "") for c in cols})


def gather_candidates():
    channels = {
        "wayback": wayback_candidates(),
        "commoncrawl": commoncrawl_candidates(),
        "local_cache": local_cache_candidates(),
        "manual": manual_candidates(),
    }
    for ch, uus in channels.items():
        print("  channel %-12s %d candidates" % (ch, len(uus)), flush=True)
    seen_in = {}
    for ch, uus in channels.items():
        for u in uus:
            seen_in.setdefault(u, []).append(ch)
    return seen_in


def main():
    seen_in = gather_candidates()
    known = load_events()
    todo = [u for u in sorted(seen_in) if u not in known]
    print("candidates: %d distinct, already known: %d, to probe: %d"
          % (len(seen_in), len(known), len(todo)), flush=True)
    now = datetime.datetime.now().strftime("%Y-%m-%d")
    ok = miss = 0
    for n, u in enumerate(todo):
        name = probe_name(u)
        if name:
            ok += 1
            known[u] = {"uuid": u, "event_name": name,
                        "discovery_channel": "|".join(sorted(seen_in[u])),
                        "first_seen": now}
            print("  OK   %s  %s" % (u, name), flush=True)
        else:
            miss += 1
            print("  MISS %s" % u, flush=True)
        time.sleep(0.7)
        if (n + 1) % 25 == 0:
            write_events(known)
            print("  ...%d/%d probed (checkpoint written)" % (n + 1, len(todo)), flush=True)
    write_events(known)
    print("probed %d: %d live, %d dead. events.csv now holds %d events."
          % (len(todo), ok, miss, len(known)), flush=True)


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] == "candidates":
        gather_candidates()
    else:
        main()
