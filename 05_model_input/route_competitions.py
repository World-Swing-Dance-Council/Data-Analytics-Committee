"""Stage 3 of the merge/clean/model pipeline (DECISIONS.md [49] -- split
out of what used to be one file, Modelling/merge_sources.py, into
03_primary/merge/normalize_sources.py + merge_wsdc.py + this file): route
every merged competition into ONE of four final output files, by what's
actually confirmed about it -- Todd's redesign (DECISIONS.md [39]): the
crosswalk match and WSDC's own placement evidence are what decide where a
competition belongs, not division-text guessing.

Reads 03_primary/merge/merged_results.csv (produced by merge_wsdc.py) plus
wsdc_placements.csv, and writes:

  wsdc_event_pointed_leveled_competitions.csv  WSDC-matched event, WSDC has
                                               a confirmed placement for
                                               this competition, and it's
                                               one of the six point-ladder
                                               divisions (Newcomer ->
                                               Champion).
  wsdc_event_pointed_other_competitions.csv    same as above but for WSDC's
                                               other real, tracked-but-not-
                                               laddered divisions (Masters,
                                               Sophisticated, Invitational,
                                               Juniors, Professional,
                                               Teacher).
  wsdc_event_other_competitions.csv            WSDC-matched event, but THIS
                                               competition (division) has no
                                               WSDC placement evidence at
                                               all (Strictly, Routine,
                                               Pro-Am, ...). Scraped data
                                               only.
  non_wsdc_event_competitions.csv              the event itself never
                                               crosswalk-matched to a WSDC
                                               edition at all. Scraped data
                                               only.

All four files share the identical column schema -- a competition
determines which ONE file its rows land in; there is no row-level split
within a competition and no column encodes which file a row came from
(the filename already says that). Merge conflicts are NOT this file's
concern -- they're a byproduct of merge_wsdc.py's cross-source resolution,
already written to 03_primary/merge/merge_conflicts.csv before this stage
ever runs.

## Which of the four files a competition lands in

Computed from confirmed WSDC evidence only -- never from `is_recognized`/
the join outcome, so a prelim row or a finalist whose own identity never
resolved (neither has a WSDC placement of their own) still lands in the
right file by way of ANY other record in the same (WSDC event, division)
competition that does. `wsdc_competition_kind`, built directly from
wsdc_index (independent of which rows happened to join or end up
WSDC-only), maps every (event, division) WSDC has real placement evidence
for to "leveled" or "other"; every row's (wsdc_event_id, wsdc_event_date,
division) is looked up in it -- an uncrosswalked event (blank
wsdc_event_id) can never be a hit, so non_wsdc_event_competitions falls
out of this same mechanism rather than needing a separate check.

`division` is translated to WSDC's own full name ("Advanced," "Masters,"
...) here, at write time -- see DECISIONS.md [42]/[49] -- since every join
key and routing lookup upstream (here and in merge_wsdc.py) compares on
the abbreviation.

Usage: py route_competitions.py
"""
import csv
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import config  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "03_primary", "merge"))
from constants import (  # noqa: E402
    read_csv, load_wsdc_index, load_division_names,
    WSDC_POINTED_DIVISIONS)

DATA_ROOT = config.data_root()
SCRAPES = os.path.join(DATA_ROOT, "02_intermediate")
MERGE_DEST = config.dest_dir("03_primary", "merge")
DEST = config.dest_dir("05_model_input")

MERGED_PATH = os.path.join(MERGE_DEST, "merged_results.csv")
WSDC_PLACEMENTS = os.path.join(SCRAPES, "wsdc_registry", "wsdc_placements.csv")

OUT_LEVELED = os.path.join(DEST, "wsdc_event_pointed_leveled_competitions.csv")
OUT_OTHER_POINTED = os.path.join(DEST, "wsdc_event_pointed_other_competitions.csv")
OUT_WSDC_EVENT_OTHER = os.path.join(DEST, "wsdc_event_other_competitions.csv")
OUT_NON_WSDC = os.path.join(DEST, "non_wsdc_event_competitions.csv")

# (output column name, internal dict key) -- kept distinct so the column
# names/order requested for the output don't force renaming the dict keys
# used throughout merge_wsdc.py. Identical across all four competition
# outputs -- no column encodes which file a row came from, the filename
# already says that.
OUTPUT_COLUMNS = [
    ("event_edition_id", "event_edition_id"),
    ("wsdc_event_id", "wsdc_event_id"),
    ("event_date", "wsdc_event_date"),
    ("event_name", "event"),
    ("raw_division", "raw_division"),
    ("wsdc_division", "division"),
    ("role", "role"),
    ("round", "round"),
    ("total_competitors", "total_competitors"),
    ("place", "place"),
    ("callback", "callback"),
    ("points", "points"),
    ("wsdc_id", "identity"),
    ("competitor_name", "raw_name"),
    ("result_from_wsdc", "result_from_wsdc"),
    ("result_from_other_source", "result_from_other_source"),
    ("other_source", "source"),
    ("other_source_url", "source_url"),
    ("judge_marks", "judge_marks"),
]


def main():
    print("loading merged rows, WSDC index...", flush=True)
    merged_out = read_csv(MERGED_PATH)
    wsdc_index = load_wsdc_index(WSDC_PLACEMENTS)
    division_names = load_division_names(WSDC_PLACEMENTS)
    print("  %d merged rows, %d WSDC placement (event,division,role,wscid) keys"
          % (len(merged_out), len(wsdc_index)), flush=True)

    wsdc_competition_kind = {}
    for (event_id, event_date, division_abbr, role, wscid) in wsdc_index:
        kind = "leveled" if division_abbr in WSDC_POINTED_DIVISIONS else "other"
        wsdc_competition_kind[(event_id, event_date, division_abbr)] = kind

    leveled_rows, other_pointed_rows, wsdc_other_rows, non_wsdc_rows = [], [], [], []
    for r in merged_out:
        if not r["event_edition_id"].startswith("wsdc:"):
            non_wsdc_rows.append(r)
            continue
        kind = wsdc_competition_kind.get((r["wsdc_event_id"], r["wsdc_event_date"], r["division"]))
        if kind == "leveled":
            leveled_rows.append(r)
        elif kind == "other":
            other_pointed_rows.append(r)
        else:
            wsdc_other_rows.append(r)
    print("  routed: %d leveled, %d other-pointed, %d wsdc-event-other, %d non-wsdc-event"
          % (len(leveled_rows), len(other_pointed_rows), len(wsdc_other_rows), len(non_wsdc_rows)),
          flush=True)

    def write_csv(path, rows, columns):
        # `wsdc_division` is translated to WSDC's own full name (e.g. "ADV"
        # -> "Advanced") ONLY here, at write time -- every join key, slot
        # key and routing lookup upstream (here and in merge_wsdc.py)
        # compares on the abbreviation, so translating any sooner would
        # break them. Blank (no recognized WSDC division) stays blank --
        # division_names has no "" key. `raw_division` is never touched
        # here or anywhere else; it's the one column guaranteed to still
        # say what the source page actually said.
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=[c for c, _ in columns])
            w.writeheader()
            for r in rows:
                row_out = {col: r.get(key, "") for col, key in columns}
                if "wsdc_division" in row_out:
                    row_out["wsdc_division"] = division_names.get(
                        row_out["wsdc_division"], row_out["wsdc_division"])
                w.writerow(row_out)

    os.makedirs(DEST, exist_ok=True)
    write_csv(OUT_LEVELED, leveled_rows, OUTPUT_COLUMNS)
    write_csv(OUT_OTHER_POINTED, other_pointed_rows, OUTPUT_COLUMNS)
    write_csv(OUT_WSDC_EVENT_OTHER, wsdc_other_rows, OUTPUT_COLUMNS)
    write_csv(OUT_NON_WSDC, non_wsdc_rows, OUTPUT_COLUMNS)

    print("wrote %s" % OUT_LEVELED)
    print("wrote %s" % OUT_OTHER_POINTED)
    print("wrote %s" % OUT_WSDC_EVENT_OTHER)
    print("wrote %s" % OUT_NON_WSDC)


if __name__ == "__main__":
    main()
