"""danceconvention.net per-round SCORESHEET PDF harvester (DECISIONS.md [121]).

danceconvention's results page is not the whole record. For each round it
links a scoresheet PDF (/eventdirector/en/roundscores/<roundId>.pdf) holding
every competitor with every judge's mark -- and the results page leaves
people out: Odyssey West Coast Swing 2024's Novice final shows 5 ranked
couples where its scoresheet has all 10, and its prelim lists only some of
the dancers who were not called back. This fetches those PDFs.

Ported from wcs_elo's tools/dc_scores_scrape.py (its DECISIONS [37]/[43]),
which harvested the same PDFs for research; adapted to this repo's data
destination (config.py) and contact details. Behaviour kept as it was:

  - The queue is built from the event caches dc_scrape.py already holds
    (01_raw/danceconvention/*.json): every round's `scoresLink`.
  - Resume-safe: a PDF already cached is never re-fetched.
  - Polite: sequential, 1 s after each request, contact User-Agent,
    exponential backoff on 429/5xx (capped at 300 s).
  - 401/403 are PER-RESOURCE, not a block: 2013-era scoresheets 403 while
    newer ones load in the same minute (wcs_elo measured 14 of 3,230). They
    are recorded and skipped. A real site-wide block would deny everything,
    so after every 25 CONSECUTIVE denials a known-good canary PDF is
    fetched: canary fine -> keep going; canary denied -> stop the run.

Cached as <roundId>.pdf under the configured data destination
("01_raw/danceconvention_scores"), with queue.json and harvest_errors.json
beside them.

Usage:
  py dc_scores_scrape.py inventory          # scan event caches -> queue.json
  py dc_scores_scrape.py harvest [--limit N]  # fetch pending PDFs
  py dc_scores_scrape.py status             # cache stats (no network)
"""
import glob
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
BASE = "https://danceconvention.net"
EVENT_CACHE = config.dest_dir("01_raw", "danceconvention")
SCORES_CACHE = config.dest_dir("01_raw", "danceconvention_scores")
QUEUE_PATH = os.path.join(SCORES_CACHE, "queue.json")
ERRORS_PATH = os.path.join(SCORES_CACHE, "harvest_errors.json")
DELAY = 1.0                      # seconds after each request completes
RETRY_STATUSES = (429,)          # plus all 5xx -- backoff and retry
DENIED_STATUSES = (401, 403)     # per-resource denial -- record, move on
MAX_RETRIES = 3
CANARY_ID = 7845298              # known-good PDF (WWW 2023 All-Star J&J final)
CANARY_EVERY = 25                # consecutive denials before a canary probe
MIN_PDF_BYTES = 1000


def _pdf_path(pdf_id):
    return os.path.join(SCORES_CACHE, "%d.pdf" % pdf_id)


def _contests(obj):
    """Every contest dict (one with `rounds`) anywhere in an event cache."""
    if isinstance(obj, dict):
        if "contestName" in obj and "rounds" in obj:
            yield obj
        for v in obj.values():
            yield from _contests(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _contests(v)


def inventory():
    by_pdf = {}   # pdf_id -> {"pdf_id", "url", "rounds": [...]}
    n_rounds = 0
    files = sorted(glob.glob(os.path.join(EVENT_CACHE, "*.json")))
    for fp in files:
        record = json.load(open(fp, encoding="utf-8"))
        event_id = record.get("eventId")
        for contest in _contests(record.get("data")):
            for rnd in contest.get("rounds") or []:
                link = rnd.get("scoresLink")
                m = re.search(r"/roundscores/(\d+)\.pdf", link or "")
                if not m:
                    continue
                n_rounds += 1
                pdf_id = int(m.group(1))
                entry = by_pdf.setdefault(pdf_id, {"pdf_id": pdf_id, "url": BASE + link, "rounds": []})
                entry["rounds"].append({
                    "event_id": event_id,
                    "contest_id": contest.get("contestId"),
                    "contest_name": contest.get("contestName"),
                    "division_type": contest.get("divisionType"),
                    "round_id": rnd.get("roundId"),
                    "round_name": rnd.get("roundName"),
                    "is_final": rnd.get("isFinal"),
                    "scores_available": rnd.get("scoresAvailable"),
                })
    queue = [by_pdf[pid] for pid in sorted(by_pdf)]
    with open(QUEUE_PATH, "w", encoding="utf-8") as f:
        json.dump(queue, f, ensure_ascii=False, indent=1)
    print("event files scanned: %d" % len(files))
    print("rounds with a scoresheet link: %d" % n_rounds)
    print("distinct pdfs: %d (%d serve more than one round)"
          % (len(queue), sum(1 for e in queue if len(e["rounds"]) > 1)))
    print("wrote %s" % QUEUE_PATH)


def fetch(url, timeout=90):
    """GET with backoff. Returns (bytes, Content-Length or None); raises on failure.
    429/5xx back off and retry; 401/403 raise at once (the caller decides
    whether the run is blocked, via the canary)."""
    backoff, retries = 5.0, 0
    while True:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = resp.read()
                clen = resp.headers.get("Content-Length")
                return data, (int(clen) if clen is not None else None)
        except urllib.error.HTTPError as e:
            if (e.code in RETRY_STATUSES or 500 <= e.code < 600) and retries < MAX_RETRIES:
                retries += 1
                print("  RETRY %d/%d: HTTP %d on %s (backoff %.0fs)"
                      % (retries, MAX_RETRIES, e.code, url, min(backoff, 300)), flush=True)
                time.sleep(min(backoff, 300))
                backoff *= 4
                continue
            raise


def _sanity_check(data, content_length):
    """None if the bytes look like a whole PDF, else why not."""
    if len(data) < MIN_PDF_BYTES:
        return "too small (%d bytes)" % len(data)
    if not data.startswith(b"%PDF-"):
        return "missing %PDF- header"
    if b"%%EOF" not in data[-1024:]:
        return "missing %%EOF trailer"
    if content_length is not None and len(data) != content_length:
        return "size mismatch (got %d, Content-Length %d)" % (len(data), content_length)
    return None


def harvest(argv):
    limit = int(argv[argv.index("--limit") + 1]) if "--limit" in argv else None
    if not os.path.exists(QUEUE_PATH):
        raise SystemExit("no queue.json -- run `inventory` first")
    queue = json.load(open(QUEUE_PATH, encoding="utf-8"))
    pending = [e for e in queue if not os.path.exists(_pdf_path(e["pdf_id"]))]
    if limit is not None:
        pending = pending[:limit]
    print("harvest: %d queued, %d pending" % (len(queue), len(pending)), flush=True)

    t0, errors, nbytes, consec_denied = time.time(), [], 0, 0
    for i, e in enumerate(pending):
        pid = e["pdf_id"]
        tmp = _pdf_path(pid) + ".tmp"
        try:
            data, clen = fetch(e["url"])
            consec_denied = 0
            reason = _sanity_check(data, clen)
            if reason:
                errors.append({"pdf_id": pid, "reason": reason})
                print("  SANITY FAIL %d: %s" % (pid, reason), flush=True)
            else:
                with open(tmp, "wb") as f:
                    f.write(data)
                os.replace(tmp, _pdf_path(pid))
                nbytes += len(data)
        except SystemExit:
            raise
        except urllib.error.HTTPError as ex:
            errors.append({"pdf_id": pid, "reason": "HTTP %d" % ex.code})
            print("  ERROR %d: HTTP %d" % (pid, ex.code), flush=True)
            if ex.code in DENIED_STATUSES:
                consec_denied += 1
                if consec_denied % CANARY_EVERY == 0:
                    time.sleep(DELAY)
                    try:
                        cdata, _ = fetch(BASE + "/eventdirector/en/roundscores/%d.pdf" % CANARY_ID)
                        assert cdata.startswith(b"%PDF-")
                        print("  CANARY OK after %d denials -- they are per-resource" % consec_denied, flush=True)
                    except Exception as cex:
                        raise SystemExit("STOP: canary %d failed (%s) after %d consecutive denials "
                                         "-- the source looks blocked" % (CANARY_ID, repr(cex)[:120], consec_denied))
        except Exception as ex:
            errors.append({"pdf_id": pid, "reason": repr(ex)[:200]})
            print("  ERROR %d: %s" % (pid, repr(ex)[:200]), flush=True)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        if (i + 1) % 100 == 0:
            print("  %d/%d, %d errors, %.0fs" % (i + 1, len(pending), len(errors), time.time() - t0), flush=True)
        time.sleep(DELAY)
    print("DONE: %d fetched, %d errors, %.1f MB, %.0fs"
          % (len(pending) - len(errors), len(errors), nbytes / 1e6, time.time() - t0), flush=True)
    with open(ERRORS_PATH, "w", encoding="utf-8") as f:
        json.dump(errors, f, ensure_ascii=False, indent=1)


def status():
    cached = glob.glob(os.path.join(SCORES_CACHE, "*.pdf"))
    queued = len(json.load(open(QUEUE_PATH, encoding="utf-8"))) if os.path.exists(QUEUE_PATH) else None
    print("queued: %s, cached: %d (%.1f MB)" % (queued, len(cached), sum(map(os.path.getsize, cached)) / 1e6))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "inventory":
        inventory()
    elif cmd == "harvest":
        harvest(sys.argv[2:])
    elif cmd == "status":
        status()
    else:
        raise SystemExit("unknown command: %s" % cmd)
