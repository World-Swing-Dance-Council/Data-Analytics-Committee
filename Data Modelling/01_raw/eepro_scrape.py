"""eepro.com harvester: discover events, cache their results pages as HTML.

eepro has no sitemap and its homepage is a dead "under revision" page. The
only working discovery route is the per-year index:

    https://eepro.com/results/<year>/

which lists every event's result pages as ../<slug>/<page>.html links. This
fetches that index for each requested year, then for every discovered event
slug fetches its own /results/<slug>/ index and every linked .html page,
caching everything as raw HTML under the configured data destination
(see config.py -- "01_raw/eepro").

History starts in 2018 (earlier years 404 across the board).

A few events never appear on any year index (atlanta2018, dcsx2018 --
found by comparing with wcs_elo's data, DECISIONS.md [91]); their slugs
go in known_slugs.txt next to this script and are always harvested.

Usage:
  py eepro_scrape.py                  # discover + fetch the last 2 years
  py eepro_scrape.py --years 2018-2026
  py eepro_scrape.py discover --years 2026   # print slugs only, fetch nothing
"""
import os
import re
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import config  # noqa: E402

UA = "data-analytics-committee-research/1.0 (contact: t2coulth@gmail.com)"
CACHE = config.dest_dir("01_raw", "eepro")

BLOCK_STATUSES = (401, 403, 429)
MAX_CONSEC = 5
_consec = 0

DEFAULT_YEARS = (2026, 2025)
ALL_YEARS = tuple(range(2026, 2017, -1))  # eepro's confirmed floor is 2018


def fetch(url):
    global _consec
    backoff = 5.0
    while True:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                _consec = 0
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in BLOCK_STATUSES:
                _consec += 1
                if _consec >= MAX_CONSEC:
                    raise SystemExit("STOP: %d consecutive blocks" % MAX_CONSEC)
                time.sleep(min(backoff, 300))
                backoff *= 2
                continue
            raise


def discover(years):
    """Slugs listed by https://eepro.com/results/<year>/, per year."""
    found = {}
    for y in years:
        url = "https://eepro.com/results/%d/" % y
        try:
            html = fetch(url).decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            print("  index %d: HTTP %d (skipped)" % (y, e.code), flush=True)
            continue
        # kept in the raw cache too: it's the only place eepro states each
        # event's actual dates ("Dec 30-Jan 3, 2026 - Spotlight New Year's
        # Celebration"), read by eepro_clean.py (DECISIONS.md [83]). The
        # "_index.html" ending keeps eepro_clean.py's results loop off it.
        open(os.path.join(CACHE, "year%d_index.html" % y), "w", encoding="utf-8").write(html)
        slugs = sorted(set(re.findall(r'href="\.\./([a-zA-Z0-9_\-]+)/', html)))
        found[y] = slugs
        print("  index %d: %d slugs" % (y, len(slugs)), flush=True)
        time.sleep(1)
    return found


def known_slugs():
    """Slugs from known_slugs.txt (one per line, '#' comments)."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "known_slugs.txt")
    if not os.path.exists(path):
        return []
    return [l.split("#")[0].strip() for l in open(path, encoding="utf-8") if l.split("#")[0].strip()]


def harvest(years):
    queue = []
    for y, slugs in sorted(discover(years).items()):
        for s in slugs:
            if s not in queue:
                queue.append(s)
    for s in known_slugs():
        if s not in queue:
            queue.append(s)
    print("queue: %d event slugs" % len(queue), flush=True)

    npages = 0
    for slug in queue:
        idx_path = os.path.join(CACHE, "%s_index.html" % slug)
        if os.path.exists(idx_path):
            idx = open(idx_path, encoding="utf-8", errors="replace").read()
        else:
            idx = fetch("https://eepro.com/results/%s/" % slug).decode(
                "utf-8", errors="replace")
            open(idx_path, "w", encoding="utf-8").write(idx)
            time.sleep(1)
        # some indexes link pages as "./page.html" (theopen2018, DECISIONS.md [91])
        pages = sorted(set(re.findall(r'href="(?:\./)?([a-zA-Z0-9_\-]+\.html)"', idx)))
        for p in pages:
            path = os.path.join(CACHE, "%s_%s" % (slug, p))
            if os.path.exists(path):
                continue
            body = fetch("https://eepro.com/results/%s/%s" % (slug, p))
            open(path, "wb").write(body)
            npages += 1
            time.sleep(1)
        print("%s: %d pages" % (slug, len(pages)), flush=True)
    print("done, %d new pages fetched into %s" % (npages, CACHE), flush=True)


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
    only_discover = False
    while args:
        a = args.pop(0)
        if a == "discover":
            only_discover = True
        elif a == "--years":
            years = parse_years(args.pop(0))
        else:
            raise SystemExit("unknown argument: %s" % a)
    if only_discover:
        for y, slugs in sorted(discover(years).items()):
            print("%d: %s" % (y, " ".join(slugs)))
    else:
        harvest(years)
