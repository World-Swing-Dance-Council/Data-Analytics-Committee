"""Normalize the WSDC registry JSON cache into tidy CSVs.

Reads every cached record under "raw/scrapes/wsdc" (written by
wsdc_scrape.py) and writes:

  wsdc_dancers.csv         one row per dancer -- profile summary
  wsdc_placements.csv      one row per (dancer, role, event) result
  wsdc_rejections.csv      placements skipped and why (DECISIONS.md [36] --
                           this file had no rejection-tracking at all before,
                           unlike every other *_clean.py in this repo)
  wsdc_event_editions.csv  one row per time an event was actually run --
                           i.e. one row per distinct (event_id, event_date)
                           pair seen across every placement, carrying every
                           field the registry gives us about that event
                           (name, location, url) plus how many placement
                           rows reference it. The same event_id recurs
                           across years (it identifies the FRANCHISE, e.g.
                           "Canadian Swing Championships"), so deduping on
                           event_id alone would collapse distinct editions
                           into one row; keying on (event_id, event_date)
                           keeps one row per actual running of the event.

Record anatomy (verified against a live record before writing this):
    {
      "leader": {dancer: {id, first_name, last_name, wscid}, level?,
                 placements: {<dance_style>: {<division_abbr>: {
                     division: {id, name, abbreviation}, total_points, wscid,
                     competitions: [{role, points, result,
                         event: {id, name, location, url, date}}, ...]
                 }, ...}, ...}, recent_year},
      "follower": <same shape>,
      "dancer_first", "dancer_last", "dancer_wsdcid",
      "dominate_role", "non_dominate_role",
      "dominate_required", "dominate_allowed",
      "dominate_role_highest_level", "non_dominate_role_highest_level",
      "is_pro", "recent_year", "points_message", ...
    }

Both "leader" and "follower" blocks are always present, but a dancer who
has never competed in a role has an empty `placements` dict there -- that
role is simply skipped when exploding to placement rows, not treated as
missing data.

`event.date` is registry-native month/year text ("May 2026"), kept as-is --
resolving it to a day-precision date isn't this source's job.

Usage: py wsdc_clean.py
"""
import csv
import json
import os
import re
import sys
from collections import Counter, OrderedDict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import config  # noqa: E402

DEST = config.dest_dir("raw", "scrapes", "wsdc")
CACHE = DEST  # raw cache and cleaned output now share one folder
DANCERS_OUT = os.path.join(DEST, "wsdc_dancers.csv")
PLACEMENTS_OUT = os.path.join(DEST, "wsdc_placements.csv")
EDITIONS_OUT = os.path.join(DEST, "wsdc_event_editions.csv")
REJECTS = os.path.join(DEST, "wsdc_rejections.csv")

LOOKUP_URL = "https://points.worldsdc.com/lookup2020/"

ROLE_BLOCKS = ("leader", "follower")


def explode_placements(wscid, role, block, rows_out, rej):
    for style, divisions in (block.get("placements") or {}).items():
        if not isinstance(divisions, dict):
            # Never observed in 27,820 cached records as of DECISIONS.md
            # [36] -- but this file previously had NO rejection-tracking
            # at all (every other *_clean.py does), so a future malformed
            # record would have had zero trace. Logged now for the same
            # reason [32]'s eepro fix logs its own unrecognized case.
            # `source_url` is the lookup FORM, not a deep link to this
            # wscid specifically -- unlike the other four sources, WSDC's
            # data comes from a POST to an API endpoint, not a fetchable
            # per-record page, so there is no real URL to point at beyond
            # "here's where you'd search for it." The `wscid` column is
            # already the precise pointer into the local raw cache.
            rej[(wscid, style, "placements value is not a dict", LOOKUP_URL)] += 1
            continue
        for div_abbr, div in divisions.items():
            division = div.get("division") or {}
            for comp in div.get("competitions") or []:
                event = comp.get("event") or {}
                rows_out.append({
                    "wscid": wscid,
                    "role": role,
                    "dance_style": style,
                    "division_abbr": division.get("abbreviation", div_abbr),
                    "division_name": division.get("name", ""),
                    "event_id": event.get("id", ""),
                    "event_name": event.get("name", ""),
                    "event_location": event.get("location", ""),
                    "event_date": event.get("date", ""),
                    "points": comp.get("points", ""),
                    "result": comp.get("result", ""),
                    "event_url": event.get("url", ""),
                })


def main():
    if not os.path.isdir(CACHE):
        raise SystemExit("no cache at %s -- run wsdc_scrape.py first" % CACHE)
    files = sorted(f for f in os.listdir(CACHE) if re.match(r"^\d+\.json$", f))
    print("cached records: %d" % len(files))

    dancers_out = []
    placements_out = []
    rej = Counter()

    for fn in files:
        wscid = int(fn[:-5])
        rec = json.load(open(os.path.join(CACHE, fn), encoding="utf-8"))
        dancers_out.append({
            "wscid": wscid,
            "first_name": rec.get("dancer_first", ""),
            "last_name": rec.get("dancer_last", ""),
            "dominate_role": rec.get("dominate_role", ""),
            "non_dominate_role": rec.get("non_dominate_role", ""),
            "dominate_required": rec.get("dominate_required", ""),
            "dominate_allowed": rec.get("dominate_allowed", ""),
            "dominate_role_highest_level": rec.get("dominate_role_highest_level", ""),
            "non_dominate_role_highest_level": rec.get("non_dominate_role_highest_level", ""),
            "is_pro": rec.get("is_pro", ""),
            "recent_year": rec.get("recent_year", ""),
        })
        for role in ROLE_BLOCKS:
            block = rec.get(role) or {}
            explode_placements(wscid, role, block, placements_out, rej)

    os.makedirs(DEST, exist_ok=True)
    with open(REJECTS, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["wscid", "dance_style", "reason", "source_url", "count"])
        for (wscid, style, why, u), c in sorted(rej.items()):
            w.writerow([wscid, style, why, u, c])

    with open(DANCERS_OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=[
            "wscid", "first_name", "last_name", "dominate_role", "non_dominate_role",
            "dominate_required", "dominate_allowed", "dominate_role_highest_level",
            "non_dominate_role_highest_level", "is_pro", "recent_year"])
        w.writeheader()
        w.writerows(dancers_out)

    with open(PLACEMENTS_OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=[
            "wscid", "role", "dance_style", "division_abbr", "division_name",
            "event_id", "event_name", "event_location", "event_date",
            "points", "result", "event_url"])
        w.writeheader()
        w.writerows(placements_out)

    # one row per (event_id, event_date) -- one row per time the event ran,
    # not one row per franchise
    editions = OrderedDict()
    for r in placements_out:
        key = (r["event_id"], r["event_date"])
        ed = editions.get(key)
        if ed is None:
            editions[key] = {
                "event_id": r["event_id"],
                "event_name": r["event_name"],
                "event_date": r["event_date"],
                "event_location": r["event_location"],
                "event_url": r["event_url"],
                "n_placements": 1,
                "divisions": {r["division_abbr"]},
            }
        else:
            ed["n_placements"] += 1
            ed["divisions"].add(r["division_abbr"])
    editions_out = []
    for ed in editions.values():
        ed["divisions_awarded"] = "|".join(sorted(d for d in ed["divisions"] if d))
        del ed["divisions"]
        editions_out.append(ed)

    with open(EDITIONS_OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=[
            "event_id", "event_name", "event_date", "event_location",
            "event_url", "n_placements", "divisions_awarded"])
        w.writeheader()
        w.writerows(editions_out)

    print("dancers: %d -> %s" % (len(dancers_out), DANCERS_OUT))
    print("placements: %d -> %s, rejected: %d -> %s"
          % (len(placements_out), PLACEMENTS_OUT, sum(rej.values()), REJECTS))
    print("event editions: %d -> %s" % (len(editions_out), EDITIONS_OUT))


if __name__ == "__main__":
    main()
