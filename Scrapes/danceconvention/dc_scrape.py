"""danceconvention.net harvester: discover WSDC events, cache their results
payload as JSON.

danceconvention.net is a Nuxt.js app -- results aren't plain HTML, they're a
minified JS object assigned to window.__NUXT__ inside the page. This
enumerates events per year via the site's own JSON archive endpoint

    /eventdirector/en/eventsarchive:loadyear?year=<YYYY>

filters to WSDC-affiliated events that have published results, fetches each
event's results page, and shells out to dc_nuxt_extract.js (a small Node
script, run via subprocess) to evaluate the embedded payload and pull it out
as real JSON. Requires `node` on PATH.

Cached to the configured data destination (config.py --
"raw/scrapes/danceconvention"), one file per event id. Resume-safe:
an event whose cache file already exists is never re-fetched.

Usage:
  py dc_scrape.py                    # discover + fetch the last 2 years
  py dc_scrape.py --years 2018-2026
  py dc_scrape.py discover --years 2026   # print event counts only, no fetch
  py dc_scrape.py discover_and_list --years 2026   # print every event's name,
                                       # WSDC status, results status and URL
                                       # (no filtering, no fetching)
"""
import gzip
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import config  # noqa: E402

UA = "data-analytics-committee-research/1.0 (contact: t2coulth@gmail.com)"
BASE = "https://danceconvention.net"
CACHE = config.dest_dir("raw", "scrapes", "danceconvention")
NODE_EXTRACT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dc_nuxt_extract.js")

DELAY = 1.0
BLOCK_STATUSES = (401, 403, 429)
MAX_CONSEC_BLOCKS = 5
_consec_blocks = 0

DEFAULT_YEARS = (2026, 2025)
ALL_YEARS = tuple(range(2013, 2027))  # danceconvention's confirmed floor is 2013


def fetch(url, xhr=False, timeout=90):
    global _consec_blocks
    headers = {"User-Agent": UA, "Accept-Encoding": "gzip"}
    if xhr:
        headers["X-Requested-With"] = "XMLHttpRequest"
        headers["Accept"] = "application/json"
    backoff = 5.0
    while True:
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip":
                    data = gzip.GzipFile(fileobj=io.BytesIO(data)).read()
                _consec_blocks = 0
                return data
        except urllib.error.HTTPError as e:
            if e.code in BLOCK_STATUSES:
                _consec_blocks += 1
                print("  BLOCK %d/%d: HTTP %d on %s" % (
                    _consec_blocks, MAX_CONSEC_BLOCKS, e.code, url), flush=True)
                if _consec_blocks >= MAX_CONSEC_BLOCKS:
                    raise SystemExit(
                        "STOP: %d consecutive blocked responses" % _consec_blocks)
                time.sleep(min(backoff, 300))
                backoff *= 2
                continue
            raise


def extract_nuxt(html_bytes):
    """Run the Node extractor on an HTML page; return the __NUXT__ payload as a dict."""
    with tempfile.NamedTemporaryFile(suffix=".html", delete=False) as f:
        f.write(html_bytes)
        tmp = f.name
    try:
        out = subprocess.run(["node", NODE_EXTRACT, tmp],
                             capture_output=True, timeout=120)
        if out.returncode != 0:
            raise RuntimeError("node extract failed: %s" % out.stderr[:500])
        return json.loads(out.stdout.decode("utf-8"))
    finally:
        os.unlink(tmp)


def discover(years):
    """(events, wsdc_with_results) per year via the site's JSON archive endpoint."""
    index = []
    for y in years:
        data = fetch(BASE + "/eventdirector/en/eventsarchive:loadyear?year=%d" % y,
                     xhr=True)
        events = json.loads(data.decode("utf-8"))
        wsdc = [e for e in events
                if any("WSDC" in str(a) for a in e.get("affiliations", []))]
        withres = [e for e in wsdc if e.get("results")]
        index.extend(withres)
        print("%d: %3d events, %3d WSDC, %3d with results" % (
            y, len(events), len(wsdc), len(withres)), flush=True)
        time.sleep(DELAY)
    return index


def discover_and_list(years):
    """Print every event seen per year (no filtering, no fetching): name,
    WSDC affiliation, whether it has published results, and its page URL."""
    for y in years:
        data = fetch(BASE + "/eventdirector/en/eventsarchive:loadyear?year=%d" % y,
                     xhr=True)
        events = json.loads(data.decode("utf-8"))
        print("== %d: %d events ==" % (y, len(events)), flush=True)
        for e in events:
            wsdc = any("WSDC" in str(a) for a in e.get("affiliations", []))
            has_results = bool(e.get("results"))
            url = BASE + e["eventPage"] if e.get("eventPage") else \
                BASE + "/eventdirector/en/eventpage/%d/results" % e["eventId"]
            print("%-45s WSDC=%-5s results=%-5s %s" % (
                e.get("name", ""), wsdc, has_results, url), flush=True)
        time.sleep(DELAY)


def harvest(years):
    index = discover(years)
    print("queue: %d WSDC events with results" % len(index), flush=True)
    npages = 0
    errors = []
    for e in index:
        eid = e["eventId"]
        out = os.path.join(CACHE, "%d.json" % eid)
        if os.path.exists(out):
            continue
        url = BASE + "/eventdirector/en/eventpage/%d/results" % eid
        try:
            html = fetch(url)
            payload = extract_nuxt(html)
            record = {
                "eventId": eid,
                "archive_row": e,
                "fetched_url": url,
                "data": payload.get("data"),
            }
            tmp = out + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(record, f, ensure_ascii=False, indent=2)
            os.replace(tmp, out)
            npages += 1
        except SystemExit:
            raise
        except Exception as ex:
            errors.append((eid, e.get("name"), repr(ex)[:200]))
            print("  ERROR %d %s: %s" % (eid, e.get("name"), repr(ex)[:200]), flush=True)
        time.sleep(DELAY)
    print("done, %d new events fetched into %s (%d errors)" % (npages, CACHE, len(errors)),
          flush=True)


def parse_years(spec):
    """'2018-2026' or '2026,2025' or 'all' -> a tuple of years, newest first."""
    if spec in ("all", "ALL"):
        return ALL_YEARS
    out = []
    try:
        for part in spec.split(","):
            if "-" in part:
                a, b = part.split("-", 1)
                out.extend(range(int(a), int(b) + 1))
            else:
                out.append(int(part))
    except ValueError:
        raise SystemExit(
            "--years wants years, not %r (e.g. 2026, 2025,2026, 2018-2026, all)"
            % spec)
    return tuple(sorted(set(out), reverse=True))


if __name__ == "__main__":
    args = sys.argv[1:]
    years = DEFAULT_YEARS
    mode = "harvest"
    while args:
        a = args.pop(0)
        if a == "discover":
            mode = "discover"
        elif a == "discover_and_list":
            mode = "discover_and_list"
        elif a == "--years":
            years = parse_years(args.pop(0))
        else:
            raise SystemExit("unknown argument: %s" % a)
    if mode == "discover":
        discover(years)
    elif mode == "discover_and_list":
        discover_and_list(years)
    else:
        harvest(years)
