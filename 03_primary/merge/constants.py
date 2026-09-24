"""Shared constants and small loader helpers used by more than one stage
of the merge/clean/model pipeline (normalize_sources.py and merge_wsdc.py
in this folder, plus 05_model_input/route_competitions.py) -- centralized
here per Todd's direction, rather than duplicated across every file that
needs them (DECISIONS.md [49], which split what used to be one file,
Modelling/merge_sources.py, into these three).

Nothing here reads config.py or builds its own file paths -- every loader
below takes the path(s) it needs as an argument, so this module stays
free of any assumption about where a caller's data root is, or which
stage is calling it.
"""
import csv
import os


def read_csv(path):
    if not os.path.exists(path):
        print("  missing %s -- skipping" % path, flush=True)
        return []
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _points_num(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return -1.0


def load_wsdc_index(wsdc_placements_path):
    """(wsdc_event_id, wsdc_event_date, division_abbr, role, wscid) -> WSDC
    placement row. West Coast Swing only -- wsdc_placements.csv also
    carries 1,551 Lindy results (of 198,939) that no scraped source in
    this pipeline could ever reach. 373 keys have more than one WSDC row
    (an apparent double-entry in the registry itself -- same result
    recorded twice, sometimes 0 points vs the real value); the row with
    the higher points value wins, ties keep the first seen. Used both to
    do the actual WSDC merge (merge_wsdc.py) and to decide which of the
    four final files a competition belongs in (05_model_input/
    route_competitions.py) -- both stages read wsdc_placements.csv
    independently rather than pass this index between processes."""
    index = {}
    for r in read_csv(wsdc_placements_path):
        if r["dance_style"] != "West Coast Swing":
            continue
        key = (r["event_id"], r["event_date"], r["division_abbr"], r["role"], r["wscid"])
        prev = index.get(key)
        if prev is None or _points_num(r["points"]) > _points_num(prev["points"]):
            index[key] = r
    return index


def load_division_names(wsdc_placements_path):
    """division_abbr -> WSDC's own full division_name (each abbreviation
    maps to exactly one name in the live data -- e.g. ADV -> "Advanced" --
    verified before relying on "first seen wins" here). Used ONLY at
    output time (both merge_wsdc.py's merge_conflicts.csv and
    route_competitions.py's four competition files) to make `division`
    human-readable; every join key, slot key and routing lookup upstream
    still compares on the abbreviation."""
    names = {}
    for r in read_csv(wsdc_placements_path):
        names.setdefault(r["division_abbr"], r["division_name"])
    return names


# The six WSDC point-ladder division abbreviations -- confirmed directly
# by Todd. Used to route a confirmed-WSDC competition to the "leveled" vs
# "other" output.
WSDC_POINTED_DIVISIONS = {"NEW", "NOV", "INT", "ADV", "ALS", "CHMP"}

# wsdc_placements.csv's own division_abbr also carries these six -- real
# WSDC-tracked divisions with their own nonzero "points" values on WSDC's
# site, but none count toward the point ladder. Still real, still
# WSDC-joinable, just routed to wsdc_event_pointed_OTHER_competitions.csv
# instead of ...LEVELED_competitions.csv.
WSDC_OTHER_DIVISIONS = {"MSTR", "SPH", "INV", "JRS", "PRO", "TCH"}

WSDC_RECOGNIZED_DIVISIONS = WSDC_POINTED_DIVISIONS | WSDC_OTHER_DIVISIONS
