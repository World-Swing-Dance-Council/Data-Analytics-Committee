"""The WSDC registry datasets, from both of its sources (DECISIONS.md [206]).

main() combines WSDC's MySQL backup (wsdc_from_backup.build()) with the public lookup's scrape
(build() below): per edition, the backup's placements, unless the scrape has more -- an event newer
than the backup, or only partly in it -- when the scrape's are used; dancers from the backup, plus
those registered since. Either source alone when the other is missing. `record_source` on each
placement says which. Run after load_wsdc_clone_backup.py.

build() normalizes the registry scrape's JSON cache:

Reads every cached record under "01_raw/wsdc_registry" (written by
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
import json
import os
import re
import sys
from collections import Counter, OrderedDict, defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))  # the repo root: config.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))  # Data Modelling: catalog.py
import config  # noqa: E402
import catalog  # noqa: E402

CACHE = config.dest_dir("01_raw", "wsdc_registry")
DEST = config.dest_dir("02_intermediate", "wsdc_registry")
DANCERS_OUT = catalog.path("wsdc_dancers")
PLACEMENTS_OUT = catalog.path("wsdc_placements")
EDITIONS_OUT = catalog.path("wsdc_event_editions")
REJECTS = catalog.path("wsdc_rejections")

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
    """Write the WSDC registry datasets from both sources ([206]): WSDC's MySQL backup where it has
    an edition, the scrape where the backup doesn't (yet) -- or the scrape alone with no backup."""
    import wsdc_from_backup
    scrape = build() if os.path.isdir(CACHE) else None
    backup = wsdc_from_backup.build() if os.path.exists(wsdc_from_backup.BACKUP_DB) else None
    if scrape is None and backup is None:
        raise SystemExit("neither a registry scrape (%s) nor a WSDC backup (%s) -- run wsdc_scrape.py, or "
                         "fetch_wsdc_mysql_backup.py and load_wsdc_clone_backup.py" % (CACHE, wsdc_from_backup.BACKUP_DB))
    data = combine(scrape, backup)
    os.makedirs(DEST, exist_ok=True)
    for name in ("wsdc_rejections", "wsdc_dancers", "wsdc_placements", "wsdc_event_editions"):
        catalog.save(name, data[name])
    by = Counter(r["record_source"] for r in data["wsdc_placements"])
    print("dancers: %d -> %s" % (len(data["wsdc_dancers"]), DANCERS_OUT))
    print("placements: %d (%s) -> %s, rejected: %d -> %s"
          % (len(data["wsdc_placements"]), ", ".join("%s %d" % kv for kv in sorted(by.items())), PLACEMENTS_OUT,
             sum(r["count"] for r in data["wsdc_rejections"]), REJECTS))
    print("event editions: %d -> %s" % (len(data["wsdc_event_editions"]), EDITIONS_OUT))


def combine(scrape, backup):
    """The registry datasets from both sources ([206]). Placements: per edition (event_id, event_date),
    the backup's rows, unless the scrape has more for that edition -- an event newer than the backup,
    or one only partly in it -- when the scrape's are used. Dancers: the backup's, plus scraped dancers
    the backup doesn't have (registered since). Dancers hidden in the backup stay out, even if an
    older scrape cached them. With only one source, that source."""
    if backup is None:
        print("  no WSDC backup -- the registry is the scrape alone", flush=True)
        for r in scrape["wsdc_placements"]:
            r["record_source"] = "scrape"
        return scrape
    if scrape is None:
        print("  no registry scrape -- the registry is WSDC's backup alone", flush=True)
        for r in backup["wsdc_placements"]:
            r["record_source"] = "backup"
        return backup
    hidden = {str(r["wscid"]) for r in backup["wsdc_rejections"] if r["reason"].startswith("hidden")}
    hidden |= backup.get("hidden_wscids", set())

    def edition(r):  # the same key whichever source: the scrape's ids are numbers, the backup's text
        return str(r["event_id"]), catalog._to_date(r["event_date"]) if r["event_date"] else None

    count_b, count_s = Counter(), Counter()
    for r in backup["wsdc_placements"]:
        count_b[edition(r)] += 1
    for r in scrape["wsdc_placements"]:
        if str(r["wscid"]) not in hidden:
            count_s[edition(r)] += 1
    from_scrape = {k for k, n in count_s.items() if n > count_b.get(k, 0)}
    # An edition WSDC has refiled under another event id (the 2019 Russian Open, 170 -> 416, and the 2018
    # Paris Westie Fest, 272 -> 307, in the 2026-11-19 backup): registry pages cached before the move still
    # carry the old id. A scrape edition the backup lacks whose dancers' results the backup has that month
    # under other ids is the old copy -- skipped, or the results would be doubled ([224]).
    def result(r):
        return str(r["wscid"]), r["role"], r["division_abbr"], r["points"], str(r["result"])
    bk_month = defaultdict(set)
    for r in backup["wsdc_placements"]:
        k = edition(r)
        bk_month[k[1]].add(result(r))
    moved = set()
    for k in from_scrape:
        if count_b.get(k):
            continue
        rows = [result(r) for r in scrape["wsdc_placements"] if edition(r) == k and str(r["wscid"]) not in hidden]
        if rows and sum(x in bk_month.get(k[1], ()) for x in rows) >= 0.8 * len(rows):
            moved.add(k)
    if moved:
        print("  skipped %d scraped editions WSDC has since refiled under another id: %s"
              % (len(moved), ", ".join("%s %s" % k for k in sorted(moved))), flush=True)
    from_scrape -= moved
    placements = [dict(r, record_source="backup") for r in backup["wsdc_placements"] if edition(r) not in from_scrape]
    placements += [dict(r, record_source="scrape", wscid=str(r["wscid"]), event_id=str(r["event_id"]))
                   for r in scrape["wsdc_placements"]
                   if edition(r) in from_scrape and str(r["wscid"]) not in hidden]
    known = {str(d["wscid"]) for d in backup["wsdc_dancers"]}
    dancers = list(backup["wsdc_dancers"]) + [dict(d, wscid=str(d["wscid"])) for d in scrape["wsdc_dancers"]
                                              if str(d["wscid"]) not in known and str(d["wscid"]) not in hidden]
    assert len(placements) <= len(backup["wsdc_placements"]) + len(scrape["wsdc_placements"]) / 2 + 50000, \
        "combined placements look doubled -- edition keys not matching across the two sources"
    print("  combined: %d editions from the backup, %d from the scrape (newer than the backup, or more complete "
          "there); %d dancers from the backup, %d added from the scrape"
          % (len(set(count_b) - from_scrape), len(from_scrape), len(known), len(dancers) - len(known)), flush=True)
    return {"wsdc_dancers": dancers, "wsdc_placements": placements, "wsdc_event_editions": editions_from(placements),
            "wsdc_rejections": backup["wsdc_rejections"] + scrape["wsdc_rejections"]}


def editions_from(placements):
    """One row per (event_id, event_date) -- one row per time the event ran, not per franchise."""
    editions = OrderedDict()
    for r in placements:
        key = (r["event_id"], r["event_date"])
        ed = editions.get(key)
        if ed is None:
            editions[key] = {"event_id": r["event_id"], "event_name": r["event_name"], "event_date": r["event_date"],
                             "event_location": r["event_location"], "event_url": r["event_url"],
                             "n_placements": 1, "divisions": {r["division_abbr"]}}
        else:
            ed["n_placements"] += 1
            ed["divisions"].add(r["division_abbr"])
    out = []
    for ed in editions.values():
        ed["divisions_awarded"] = sorted(d for d in ed.pop("divisions") if d)
        out.append(ed)
    return out


def build():
    """{dataset name: rows} from the registry scrape's cache (01_raw/wsdc_registry)."""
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

    rejections = [{"wscid": wscid, "dance_style": style, "reason": why, "source_url": u, "count": c}
                  for (wscid, style, why, u), c in sorted(rej.items())]
    for r in placements_out:  # as catalog.save() will store it: "June 2024" -> date(2024, 6, 1)
        r["event_date"] = catalog._to_date(r["event_date"]) if r["event_date"] else None

    editions_out = editions_from(placements_out)

    return {"wsdc_dancers": dancers_out, "wsdc_placements": placements_out, "wsdc_event_editions": editions_out,
            "wsdc_rejections": rejections}


if __name__ == "__main__":
    main()
