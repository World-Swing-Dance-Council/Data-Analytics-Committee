"""Stage 3 of the merge/clean/model pipeline (DECISIONS.md [72] --
replaces 05_model_input/route_competitions.py, which used to split
merged_results.csv into four separate files by the same evidence this
computes; Todd's own correction, that a competition's category is a
per-row fact, not a reason to fragment the table): adds ONE computed
column, competition_bucket, to every row -- Todd's redesign (DECISIONS.md
[39]/[49]) still applies to how it's decided: the crosswalk match and
WSDC's own placement evidence, not division-text guessing.

Reads merged_results.csv (this folder, produced by merge_wsdc.py) plus
wsdc_placements.csv, and writes competitions.csv: every merged_results.csv
column, unchanged, plus competition_bucket, one of:

  wsdc_pointed_leveled  WSDC-matched event, WSDC has a confirmed
                        placement for this competition, and it's one of
                        the six point-ladder divisions (Newcomer ->
                        Champion).
  wsdc_pointed_other    same as above but for WSDC's other real,
                        tracked-but-not-laddered divisions (Masters,
                        Sophisticated, Invitational, Juniors,
                        Professional, Teacher).
  wsdc_event_other      WSDC-matched event, but THIS competition
                        (division) has no WSDC placement evidence at all
                        (Strictly, Routine, Pro-Am, ...). Scraped data
                        only.
  non_wsdc_event        the event itself never crosswalk-matched to a
                        WSDC edition at all. Scraped data only.

## How competition_bucket is decided

Computed from confirmed WSDC evidence only -- never from `is_recognized`/
the join outcome, so a prelim row or a finalist whose own identity never
resolved (neither has a WSDC placement of their own) still gets the right
bucket by way of ANY other record in the same (WSDC event, division)
competition that does. `wsdc_competition_kind`, built directly from
wsdc_index (independent of which rows happened to join or end up
WSDC-only), maps every (event, division) WSDC has real placement evidence
for to "wsdc_pointed_leveled" or "wsdc_pointed_other"; every row's
(wsdc_event_id, wsdc_event_date, division) is looked up in it -- an
uncrosswalked event (blank wsdc_event_id) can never be a hit, so
non_wsdc_event falls out of this same mechanism rather than needing a
separate check.

merged_results.csv already carries `wsdc_division` (division's WSDC full
name, e.g. "ADV" -> "Advanced" -- DECISIONS.md [63], added by
merge_wsdc.py) alongside the `division` abbreviation everything here
still joins on, so this file does no column renaming or translation of
its own -- it only adds competition_bucket, on top of whatever
merged_results.csv already has.

Usage: py calculated_fields.py
"""
import csv
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
import config  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from constants import read_csv, load_wsdc_index, WSDC_POINTED_DIVISIONS  # noqa: E402

DATA_ROOT = config.data_root()
SCRAPES = os.path.join(DATA_ROOT, "02_intermediate")
DEST = config.dest_dir("03_primary", "merge")

MERGED_PATH = os.path.join(DEST, "merged_results.csv")
WSDC_PLACEMENTS = os.path.join(SCRAPES, "wsdc_registry", "wsdc_placements.csv")
OUT = os.path.join(DEST, "competitions.csv")


def main():
    print("loading merged rows, WSDC index...", flush=True)
    merged_rows = read_csv(MERGED_PATH)
    fieldnames = list(merged_rows[0].keys()) if merged_rows else []
    wsdc_index = load_wsdc_index(WSDC_PLACEMENTS)
    print("  %d merged rows, %d WSDC placement (event,division,role,wscid) keys"
          % (len(merged_rows), len(wsdc_index)), flush=True)

    wsdc_competition_kind = {}
    for (event_id, event_date, division_abbr, role, wscid) in wsdc_index:
        kind = "wsdc_pointed_leveled" if division_abbr in WSDC_POINTED_DIVISIONS else "wsdc_pointed_other"
        wsdc_competition_kind[(event_id, event_date, division_abbr)] = kind

    counts = {}
    for r in merged_rows:
        if not r["event_edition_id"].startswith("wsdc:"):
            bucket = "non_wsdc_event"
        else:
            bucket = wsdc_competition_kind.get(
                (r["wsdc_event_id"], r["wsdc_event_date"], r["division"]), "wsdc_event_other")
        r["competition_bucket"] = bucket
        counts[bucket] = counts.get(bucket, 0) + 1
    print("  " + ", ".join("%s: %d" % (k, counts[k]) for k in
          ("wsdc_pointed_leveled", "wsdc_pointed_other", "wsdc_event_other", "non_wsdc_event")), flush=True)

    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames + ["competition_bucket"])
        w.writeheader()
        w.writerows(merged_rows)

    print("wrote %s" % OUT)


if __name__ == "__main__":
    main()
