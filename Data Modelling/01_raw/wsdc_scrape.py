"""WSDC points-registry scraper: brute-force sweep of every WSCID.

Unlike the other four sources, the WSDC registry (points.worldsdc.com) has
no name-seeded search dependency here -- this iterates WSCIDs from 1
upward, POSTing each to the lookup endpoint directly. It needs no input
from the other scrapers and no name list; it discovers every record on its
own. Stops automatically after NULL_STREAK consecutive MISSES.

IMPORTANT, found the hard way on the first run: the id space is NOT dense.
A real gap of >=100 consecutive unassigned ids exists around wscid 5900
(confirmed against an independent reference scrape of this same registry),
so an earlier version of this script with NULL_STREAK=50 stopped there,
5,600 records in, thinking it had reached the end at ~1/5 of the true
total (~28,800+). NULL_STREAK is now 500 -- comfortably above the observed
gap -- plus a hard MAX_WSCID ceiling as a backstop. If a future run stops
early again, don't just lower the threshold back down -- re-verify against
the site directly (a 404 IS the expected "no such dancer" answer, not an
error; see `fetch()`) before trusting any stop point.

Access pattern (verified live before writing this):
  GET  https://points.worldsdc.com/lookup2020/        -> page HTML carrying
       a CSRF token in a hidden <input name="_token">
  POST https://points.worldsdc.com/lookup2020/find
       data: num=<wscid>, _token=<token>  -> 200 + the dancer's full record,
       or 404 + {"message": "No query results for model [...]"} if that id
       isn't assigned to anyone (this is the registry's normal answer for a
       miss, not a failure -- verified against ids 11/23/44 live).

A full record carries two role blocks (leader, follower), each broken out
by dance style -> division -> a list of competitions (event, points,
result) -- see wsdc_clean.py's docstring for the exact shape.

This is the one scraper in this repo that needs a third-party dependency
(`requests`, for its session/CSRF handling) -- pip install requests if it's
not already available.

Cached one file per wscid under the configured data destination
(config.py -- "01_raw/wsdc_registry"), pretty-printed JSON.
Resume-safe: _checked.json (in that same folder) remembers every id attempted (hit or miss)
so a re-run only spends requests on genuinely new ids.

A cached dancer's record goes stale as they earn new results, so a normal
run first re-downloads the dancers likely to have changed (DECISIONS.md
[205]) -- before, a plain run only swept for new ids and every existing
dancer's new results waited for a full --refresh, which left late-October
2026 events with 10-20% of their WSDC placements. Likely to have changed:
  - every dancer WSDC's own MySQL backup (02_intermediate/wsdc_mysql_backup,
    from the last pipeline run) shows with more placements than our cached
    record holds -- exact, up to the backup's date;
  - every WSDC id in a scraped final of a WSDC division in the last
    RECENT_DAYS days that has no WSDC record of that final yet (the previous
    run's `results`) -- events too new for the backup.
Then the normal sweep for new ids. Run the other sources and the backup load
before this, so both lists are as fresh as possible.

`--refresh` re-downloads every cached dancer (rewriting a record only if it
changed), then continues the normal sweep. It takes hours (one request per
dancer, ~29k), so it checkpoints its position in _refresh_progress.json and
resumes from there if interrupted; the run warns when the last full refresh
is over FULL_REFRESH_DAYS old (_last_full_refresh.json). A dancer who no
longer answers (hidden or merged by WSDC since) keeps their existing record
and is counted in the summary rather than deleted. DECISIONS.md [85].

Usage:
  py wsdc_scrape.py             # refresh dancers likely to have changed, then sweep for new ids
  py wsdc_scrape.py --refresh   # re-fetch every cached dancer, then sweep for new ids
  py wsdc_scrape.py --no-refresh  # sweep for new ids only
  py wsdc_scrape.py --id 8870   # fetch one id directly (debugging)
The registry datasets combine this scrape with WSDC's MySQL backup ([206], wsdc_clean.py): the
scrape supplies what the backup doesn't have yet, so keep running it.
"""
import datetime
import json
import os
import re
import sys
import time

import requests

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import config  # noqa: E402

BASE = "https://points.worldsdc.com/lookup2020"
CACHE = config.dest_dir("01_raw", "wsdc_registry")
CHECKED_PATH = os.path.join(CACHE, "_checked.json")
REFRESH_PATH = os.path.join(CACHE, "_refresh_progress.json")
FULL_REFRESH_PATH = os.path.join(CACHE, "_last_full_refresh.json")
BACKUP_DB = os.path.join(config.dest_dir("02_intermediate", "wsdc_mysql_backup"), "wsdc_clone_backup.duckdb")
RECENT_DAYS = 90         # scraped finals this recent may not be in WSDC's backup yet
FULL_REFRESH_DAYS = 30   # warn when the last full --refresh is older than this

HEADERS = {
    "Referer": BASE + "/",
    "X-Requested-With": "XMLHttpRequest",
    "User-Agent": "data-analytics-committee-research/1.0 (contact: t2coulth@gmail.com)",
}
NULL_STREAK = 500  # consecutive MISSES (not errors) before the sweep stops
MAX_WSCID = 50000  # hard ceiling, in case something upstream breaks silently
DELAY = 0.15       # seconds between requests
SAVE_EVERY = 250   # checkpoint the _checked.json memo every N requests
TRANSIENT_RETRIES = 5

TOKEN_PATTERNS = [
    r'<meta\s+name=["\']csrf-token["\'][^>]+content=["\']([^"\']+)["\']',
    r'name=["\']_token["\'][^>]+value=["\']([^"\']{20,})["\']',
    r'["\']_token["\']\s*:\s*["\']([^"\']{20,})["\']',
]


def get_token(session):
    r = session.get(BASE + "/", timeout=15)
    for pat in TOKEN_PATTERNS:
        m = re.search(pat, r.text)
        if m:
            return m.group(1)
    raise RuntimeError("could not find a CSRF token on the lookup page")


class TransientError(Exception):
    """A real request failure (timeout, 5xx, connection error) -- distinct
    from a 404, which is this API's normal "no such dancer" answer and must
    never be confused with a technical failure (see module docstring)."""


def fetch(session, wscid, token):
    """POST num=<wscid>; returns the record dict, or None if unassigned.

    A 404 with body {"message": "No query results for model [...]"} is the
    registry's own, EXPECTED answer for an unassigned id -- verified live
    before writing this (ids 11/23/44 all answer this way while a real
    dancer answers 200). It counts as a miss. Anything else that goes wrong
    (timeout, connection error, 5xx, an unexpected status) is a real
    TransientError and must NOT be silently counted as a miss -- doing so
    would let a network hiccup masquerade as "this id doesn't exist" and
    could trip the empty-streak stop condition on pure bad luck.
    """
    try:
        r = session.post(BASE + "/find", data={"num": wscid, "_token": token}, timeout=15)
    except requests.RequestException as ex:
        raise TransientError(repr(ex))
    if r.status_code == 404:
        return None
    if not r.ok:
        raise TransientError("HTTP %d" % r.status_code)
    data = r.json()
    if isinstance(data, list):
        return data[0] if data else None
    return data if data else None


def record_path(wscid):
    return os.path.join(CACHE, "%d.json" % wscid)


def load_checked():
    if os.path.exists(CHECKED_PATH):
        return set(json.load(open(CHECKED_PATH, encoding="utf-8")))
    return set()


def save_checked(checked):
    with open(CHECKED_PATH, "w", encoding="utf-8") as f:
        json.dump(sorted(checked), f)


def fetch_with_retries(session, wscid, token):
    """(record or None, token): fetch() with backoff, re-reading the CSRF token
    after a failure -- an hours-long --refresh outlives a single token."""
    for attempt in range(TRANSIENT_RETRIES):
        try:
            return fetch(session, wscid, token), token
        except TransientError as ex:
            wait = 2.0 * (2 ** attempt)
            print("  transient error wscid=%d (attempt %d/%d): %s -- retrying in %.0fs"
                  % (wscid, attempt + 1, TRANSIENT_RETRIES, ex, wait), flush=True)
            time.sleep(wait)
            try:
                token = get_token(session)
            except Exception:  # the retry itself will surface a persistent problem
                pass
    raise SystemExit("STOP: wscid %d failed %d times in a row -- the endpoint may be down. "
                     "Re-run with --refresh to resume from the last checkpoint." % (wscid, TRANSIENT_RETRIES))


def cached_placement_counts():
    """wscid -> placements in our cached record (both roles, every style)."""
    counts = {}
    for f in os.listdir(CACHE):
        if not (f.endswith(".json") and f[:-5].isdigit()):
            continue
        rec = json.load(open(os.path.join(CACHE, f), encoding="utf-8"))
        n = 0
        for role in ("leader", "follower"):
            for divisions in ((rec.get(role) or {}).get("placements") or {}).values():
                if isinstance(divisions, dict):
                    for div in divisions.values():
                        n += len((div or {}).get("competitions") or [])
        counts[int(f[:-5])] = n
    return counts


def likely_changed():
    """{wscid: why} for cached dancers likely to have results we don't ([205])."""
    import duckdb  # only needed here
    cached = cached_placement_counts()
    why = {}
    if os.path.exists(BACKUP_DB):
        con = duckdb.connect(BACKUP_DB, read_only=True)
        rows = con.execute("""
            WITH
                people AS (
                    SELECT leader_id AS dancer_pk FROM placements WHERE leader_id IS NOT NULL
                    UNION ALL
                    SELECT follower_id FROM placements WHERE follower_id IS NOT NULL
                )
            SELECT
                d.wscid,
                count(*) AS n
            FROM people
                JOIN dancers d ON d.id = people.dancer_pk
            WHERE d.wscid IS NOT NULL
            GROUP BY ALL
        """).fetchall()
        for wscid, n in rows:
            if int(wscid) in cached and n > cached[int(wscid)]:
                why[int(wscid)] = "backup has %d placements, cache %d" % (n, cached[int(wscid)])
    else:
        print("  no WSDC backup at %s -- backup check skipped" % BACKUP_DB, flush=True)
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))  # catalog.py
    import catalog
    if catalog.exists("primary_results"):
        con = duckdb.connect()
        rows = con.execute("""
            SELECT DISTINCT
                identity
            FROM read_parquet(?)
            WHERE source IS NOT NULL
                AND round = 'final'
                AND wsdc_division IS NOT NULL         -- a WSDC-pointed division
                AND wsdc_place IS NULL                -- ... but no WSDC record of this final yet
                AND regexp_full_match(identity, '[0-9]+')
                AND event_edition_date >= current_date - INTERVAL (?) DAY
        """, [catalog.path("primary_results"), RECENT_DAYS]).fetchall()
        for (wscid,) in rows:
            if int(wscid) in cached:
                why.setdefault(int(wscid), "in a scraped WSDC final of the last %d days with no WSDC record" % RECENT_DAYS)
    return why


def refresh(only=None):
    """Re-download dancers already cached, in id order: every one (resuming from
    _refresh_progress.json if a previous full refresh was interrupted), or only the
    ids in `only` ([205])."""
    session = requests.Session()
    session.headers.update(HEADERS)
    print("fetching CSRF token...", flush=True)
    token = get_token(session)

    ids = sorted(int(f[:-5]) for f in os.listdir(CACHE) if f.endswith(".json") and f[:-5].isdigit())
    if only is not None:
        ids = sorted(set(ids) & set(only))
    done_through = 0
    if only is None and os.path.exists(REFRESH_PATH):
        done_through = json.load(open(REFRESH_PATH, encoding="utf-8"))["done_through"]
    todo = [w for w in ids if w > done_through]
    print("refresh: %d cached dancers, %d to re-fetch%s" % (
        len(ids), len(todo), " (resuming after wscid %d)" % done_through if done_through else ""), flush=True)

    changed = unchanged = gone = 0
    t0 = time.time()
    for n, wscid in enumerate(todo, 1):
        rec, token = fetch_with_retries(session, wscid, token)
        if rec is None:
            gone += 1  # no longer answers -- keep the record we have
        else:
            with open(record_path(wscid), encoding="utf-8") as f:
                old = json.load(f)
            if rec != old:
                with open(record_path(wscid), "w", encoding="utf-8") as f:
                    json.dump(rec, f, ensure_ascii=False, indent=2)
                changed += 1
            else:
                unchanged += 1
        time.sleep(DELAY)
        if n % SAVE_EVERY == 0:
            if only is None:
                with open(REFRESH_PATH, "w", encoding="utf-8") as f:
                    json.dump({"done_through": wscid}, f)
            rate = n / (time.time() - t0)
            print("  refresh wscid %6d -- %d/%d (%.1f/s, ~%.0f min left), %d changed, %d no longer answer"
                  % (wscid, n, len(todo), rate, (len(todo) - n) / rate / 60, changed, gone), flush=True)
    if only is None:
        if os.path.exists(REFRESH_PATH):
            os.remove(REFRESH_PATH)
        with open(FULL_REFRESH_PATH, "w", encoding="utf-8") as f:
            json.dump({"date": datetime.date.today().isoformat()}, f)
    print("refresh done: %d changed, %d unchanged, %d no longer answer (kept as-is)"
          % (changed, unchanged, gone), flush=True)


def warn_if_stale():
    """Say when the last full --refresh is over FULL_REFRESH_DAYS old (or unknown)."""
    last = None
    if os.path.exists(FULL_REFRESH_PATH):
        last = datetime.date.fromisoformat(json.load(open(FULL_REFRESH_PATH, encoding="utf-8"))["date"])
    if last is None or (datetime.date.today() - last).days > FULL_REFRESH_DAYS:
        print("NOTE: last full --refresh %s -- run `py wsdc_scrape.py --refresh` now and then; the targeted "
              "refresh only catches what WSDC's backup and recent scraped finals point to"
              % (last.isoformat() if last else "not recorded"), flush=True)


def sweep():
    session = requests.Session()
    session.headers.update(HEADERS)
    print("fetching CSRF token...", flush=True)
    token = get_token(session)

    checked = load_checked()
    n_have = len(list(f for f in os.listdir(CACHE) if f[:-5].isdigit()))
    print("already checked: %d ids, %d cached records" % (len(checked), n_have), flush=True)

    # Resume just past the highest REAL dancer, not the highest id ever tried:
    # the 500-miss stop tail beyond the last dancer is where WSDC assigns new
    # ids next, so those misses are never final -- treating them as checked
    # silently skipped every dancer registered since the previous run
    # (DECISIONS.md [85]). Misses below that point (real gaps, like the one
    # near wscid 5900) stay checked.
    have = [int(f[:-5]) for f in os.listdir(CACHE) if f.endswith(".json") and f[:-5].isdigit()]
    frontier = max(have) if have else 0
    stale = {w for w in checked if w > frontier}
    if stale:
        print("re-checking %d ids past the highest cached dancer (%d) -- new dancers get these"
              % (len(stale), frontier), flush=True)
        checked -= stale
    start_id = frontier + 1
    print("starting from wscid %d, stopping after %d consecutive misses "
          "(or at wscid %d, whichever comes first)"
          % (start_id, NULL_STREAK, MAX_WSCID), flush=True)

    null_streak = 0
    wscid = start_id - 1
    i = 0
    t0 = time.time()
    while null_streak < NULL_STREAK and wscid < MAX_WSCID:
        wscid += 1
        if wscid in checked:
            continue

        # A persistent failure stops the whole run loudly (fetch_with_retries
        # raises) WITHOUT marking this id checked or counting it toward
        # null_streak -- either would silently corrupt the sweep's stop
        # condition. Save the memo first so a re-run resumes cleanly.
        try:
            rec, token = fetch_with_retries(session, wscid, token)
        except SystemExit:
            save_checked(checked)
            raise

        checked.add(wscid)
        i += 1
        if rec:
            with open(record_path(wscid), "w", encoding="utf-8") as f:
                json.dump(rec, f, ensure_ascii=False, indent=2)
            null_streak = 0
        else:
            null_streak += 1
        time.sleep(DELAY)
        if i % SAVE_EVERY == 0:
            save_checked(checked)
            rate = i / (time.time() - t0)
            print("  wscid %6d -- %d requests this run (%.1f/s), streak %d/%d"
                  % (wscid, i, rate, null_streak, NULL_STREAK), flush=True)
    save_checked(checked)
    reason = ("%d consecutive misses" % NULL_STREAK if null_streak >= NULL_STREAK
              else "reached the MAX_WSCID ceiling (%d)" % MAX_WSCID)
    print("done: stopped at wscid %d (%s). "
          "%d ids checked, %d records cached in %s"
          % (wscid, reason, len(checked),
             len(list(f for f in os.listdir(CACHE) if f[:-5].isdigit())), CACHE),
          flush=True)


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] == "--id":
        session = requests.Session()
        session.headers.update(HEADERS)
        token = get_token(session)
        rec = fetch(session, int(args[1]), token)
        print(json.dumps(rec, indent=2) if rec else "no record for that id")
    elif args and args[0] == "--refresh":
        refresh()
        sweep()
    elif args and args[0] == "--no-refresh":
        sweep()
        warn_if_stale()
    else:
        print("finding cached dancers likely to have new results ([205])...", flush=True)
        changed = likely_changed()
        reasons = {}
        for r in changed.values():
            reasons[r.split(",")[0].split(" has ")[0]] = reasons.get(r.split(",")[0].split(" has ")[0], 0) + 1
        print("  %d dancers to refresh -- %s" % (len(changed), ", ".join("%s: %d" % kv for kv in reasons.items())),
              flush=True)
        if changed:
            refresh(only=changed)
        sweep()
        warn_if_stale()
