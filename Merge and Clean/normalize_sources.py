"""Stage 1 of the merge/clean pipeline (DECISIONS.md [49] -- split out of
what used to be one file, Modelling/merge_sources.py): normalize each of
the four scraped platforms' results into one common per-competitor-per-
round schema, with identity resolved and a WSDC event match attached
where the crosswalk found one. Nothing here is cross-source logic -- no
identity-conflict resolution between platforms, no WSDC placement join --
see merge_wsdc.py (this folder) for that.

Reads eepro/danceconvention/scoringdance/worlddanceregistry's *_results.csv
plus Crosswalks/event_crosswalk.csv and Crosswalks/dancer_aliases.csv, and
writes:

  normalized_results.csv   one row per individual competitor per round per
                           source -- couples split into leader+follower
                           (or tagged role="switch" where applicable,
                           DECISIONS.md [48]), identity resolved via
                           dancer_aliases.csv, WSDC event match attached
                           via event_crosswalk.csv.

## Identity attached to every row

`event_edition_id`: the matched WSDC edition's (event_id, event_date) when
event_crosswalk.py found one -- so danceconvention's and scoring.dance's
separate scrapes of the SAME real event collapse onto the same id -- else
a per-source id ("<source>:<native_event_id>") for events with no WSDC
match. Unmatched events are kept, never dropped.

`identity`: a wscid from dancer_aliases.csv where resolved, else a
provisional `n:<name-slug>` -- an unresolved dancer still counts as a real
opponent for whoever they competed against, they just don't have a
permanent cross-source identity yet (same convention wcs_elo uses).

`raw_division` / `division`: `raw_division` is always the untouched,
as-scraped division string. `division` is the WSDC-recognized abbreviation
ONLY (NEW/NOV/INT/ADV/ALS/CHMP/MSTR/SPH/INV/JRS/PRO/TCH) when the division
TEXT normalizes to one WSDC actually uses, else blank -- a division that
doesn't map to a WSDC division WSDC actually uses (All American, Strictly
Open, Switch, ...) isn't a lesser version of the same field, it's a
different kind of division entirely, so it's left blank rather than
backfilled with raw text. `division` is translated to WSDC's own full
name ("Advanced," "Masters," ...) only at the very final write step
(Modelling/route_competitions.py), since every join key, slot key and
routing lookup downstream compares on the abbreviation. `is_recognized`
(bool(division)) is only a text-match candidate signal, used downstream to
gate which rows attempt a WSDC join -- which of the four final files a
competition lands in is decided later, from confirmed WSDC evidence only,
never from this flag.

`judge_marks`: each source's own judge_marks JSON blob, passed through
verbatim when the source has it (eepro, scoring.dance, worlddanceregistry)
and empty when it doesn't -- danceconvention never carries judge marks on
the page it scrapes (see ../DECISIONS.md entry [2]).

Usage: py normalize_sources.py
"""
import csv
import os
import re
import sys
import unicodedata

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import config  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Crosswalks"))
from dancer_identity import (  # noqa: E402
    extract_level, extract_role, split_couple, norm_name, is_redacted, NATIVE_ID_FN)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from constants import read_csv  # noqa: E402

DATA_ROOT = config.data_root()
SCRAPES = os.path.join(DATA_ROOT, "raw", "scrapes")
CROSSWALKS = config.dest_dir("Crosswalks")
DEST = config.dest_dir("Merge and Clean")

RESULTS = {
    "eepro": os.path.join(SCRAPES, "eepro", "eepro_results.csv"),
    "danceconvention": os.path.join(SCRAPES, "danceconvention", "dc_results.csv"),
    "scoringdance": os.path.join(SCRAPES, "scoringdance", "sd_results.csv"),
    "worlddanceregistry": os.path.join(SCRAPES, "worlddanceregistry", "wdr_results.csv"),
}
CROSSWALK_PATH = os.path.join(CROSSWALKS, "event_crosswalk.csv")
ALIASES_PATH = os.path.join(CROSSWALKS, "dancer_aliases.csv")
OUT = os.path.join(DEST, "normalized_results.csv")


def slugify(name):
    ascii_only = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "_", ascii_only.lower()).strip("_") or "unknown"


def load_crosswalk():
    """(source, native_event_id) -> (wsdc_event_id, wsdc_event_date) or None"""
    out = {}
    for r in read_csv(CROSSWALK_PATH):
        out[(r["source"], r["native_event_id"])] = (
            r["matched_wsdc_event_id"], r["matched_wsdc_event_date"])
    return out


def load_aliases():
    return {r["scraped_name"]: r["wscid"] for r in read_csv(ALIASES_PATH)}


# --------------------------------------------------------- per-source rows
# Each returns a list of (round_bucket, division_level, role, place_or_None,
# raw_name) -- one entry per individual competitor (couples split into
# leader+follower), covering EVERY row, not just finals.

def round_bucket_from_text(text):
    if re.search(r"\bsemi", text, re.I):
        return "semi"
    if re.search(r"\bfinals?\b", text, re.I):
        return "final"
    return "prelim"


def eepro_slots(row):
    division = row["division"]
    bucket = round_bucket_from_text(division)
    try:
        place = int(row["place"])
    except (TypeError, ValueError):
        place = None
    level = extract_level(division)
    # "Switch"/"Switchly"/"Switch It Up"/"Switch Role" divisions
    # (DECISIONS.md [48]): leader/follower swaps dynamically within the
    # dance, so there's no real leader/follower distinction to assign --
    # every row (paired or solo) is role="switch" instead. Checked before
    # the couple-split below, which would otherwise force a leader/
    # follower label onto a switch final's "name1 and name2" pairing.
    if "switch" in division.lower():
        couple = split_couple(row["competitors"])
        if couple:
            return [(bucket, level, "switch", place, couple[0]),
                    (bucket, level, "switch", place, couple[1])]
        return [(bucket, level, "switch", place, row["competitors"])]
    role = extract_role(division)
    if role:
        return [(bucket, level, role, place, row["competitors"])]
    couple = split_couple(row["competitors"])
    if couple:
        return [(bucket, level, "leader", place, couple[0]),
                (bucket, level, "follower", place, couple[1])]
    return [(bucket, level, None, place, row["competitors"])]


def dc_slots(row):
    round_ = row.get("round", "")
    bucket = "final" if round_ == "final" else ("semi" if round_ == "semis" else "prelim")
    try:
        place = int(row["place"])
    except (TypeError, ValueError):
        place = None
    level = extract_level(row["division"], source="danceconvention")
    role = row.get("role")
    # dc_clean.py already tags every row of a switch contest role="switch"
    # (DECISIONS.md [48]), one row per person (no couple-merging -- DC's
    # own competitorRole is always "LEADER" for these, real information or
    # not, so there was never a leader/follower fact to preserve here).
    if role == "switch":
        return [(bucket, level, "switch", place, row["competitors"])]
    if role == "couple":
        couple = split_couple(row["competitors"])
        if couple:
            return [(bucket, level, "leader", place, couple[0]),
                    (bucket, level, "follower", place, couple[1])]
        return []
    if role in ("leaders", "followers"):
        return [(bucket, level, role[:-1], place, row["competitors"])]
    return []


def sd_slots(row):
    division = row["division"]
    bucket = round_bucket_from_text(division)
    try:
        place = int(row["place"])
    except (TypeError, ValueError):
        place = None
    level = extract_level(division)
    # sd_clean.py already tags every row (final or not) of a switch
    # division role="switch" (DECISIONS.md [48]) -- checked before the
    # couple-split below, which would otherwise force a leader/follower
    # label onto a switch final's "name1 and name2" pairing.
    if row.get("role") == "switch":
        couple = split_couple(row["competitors"])
        if couple:
            return [(bucket, level, "switch", place, couple[0]),
                    (bucket, level, "switch", place, couple[1])]
        return [(bucket, level, "switch", place, row["competitors"])]
    couple = split_couple(row["competitors"])
    if couple:
        return [(bucket, level, "leader", place, couple[0]),
                (bucket, level, "follower", place, couple[1])]
    # sd_clean.py's resolve_roles() (DECISIONS.md [41]) already backfills
    # role for non-final rows by cross-referencing the event's own final --
    # prefer it, falling back to the division-text guess only if it's blank
    # (no one from that table reached finals, so nothing to cross-reference).
    role = row.get("role") or extract_role(division)
    return [(bucket, level, role, place, row["competitors"])]


def wdr_slots(row):
    division = row["division"]
    last = division.split(" - ")[-1]
    bucket = round_bucket_from_text(last if round_bucket_from_text(last) != "prelim"
                                     else division)
    try:
        place = int(row["place"])
    except (TypeError, ValueError):
        place = None
    level = extract_level(division)
    # See eepro_slots()/sd_slots() -- same "switch" convention (DECISIONS.md
    # [48]), checked before the couple-split below for the same reason.
    if "switch" in division.lower():
        couple = split_couple(row["competitors"])
        if couple:
            return [(bucket, level, "switch", place, couple[0]),
                    (bucket, level, "switch", place, couple[1])]
        return [(bucket, level, "switch", place, row["competitors"])]
    couple = split_couple(row["competitors"])
    if couple:
        return [(bucket, level, "leader", place, couple[0]),
                (bucket, level, "follower", place, couple[1])]
    role = extract_role(division)
    return [(bucket, level, role, place, row["competitors"])]


SLOTS_FN = {
    "eepro": eepro_slots,
    "danceconvention": dc_slots,
    "scoringdance": sd_slots,
    "worlddanceregistry": wdr_slots,
}


def resolve_identity(raw_name, aliases):
    name = norm_name(raw_name)
    if is_redacted(raw_name):
        return "redacted"
    wscid = aliases.get(name)
    return wscid if wscid else "n:%s" % slugify(name)


def main():
    print("loading crosswalk, aliases...", flush=True)
    crosswalk = load_crosswalk()
    aliases = load_aliases()
    print("  %d crosswalked instances, %d resolved names" % (len(crosswalk), len(aliases)), flush=True)

    all_rows = []
    for source, path in RESULTS.items():
        rows = read_csv(path)
        print("%s: %d raw rows" % (source, len(rows)), flush=True)
        native_id_fn = NATIVE_ID_FN[source]
        slots_fn = SLOTS_FN[source]
        for row in rows:
            native_id = native_id_fn(row.get("source_url", "") or "")
            wsdc_key = crosswalk.get((source, native_id))
            if wsdc_key and wsdc_key[0]:
                event_edition_id = "wsdc:%s:%s" % wsdc_key
                wsdc_event_id, wsdc_event_date = wsdc_key
            else:
                event_edition_id = "%s:%s" % (source, native_id)
                wsdc_event_id, wsdc_event_date = "", ""
            for bucket, level, role, place, raw_name in slots_fn(row):
                identity = resolve_identity(raw_name, aliases)
                all_rows.append({
                    "event_edition_id": event_edition_id,
                    "wsdc_event_id": wsdc_event_id, "wsdc_event_date": wsdc_event_date,
                    "event": row.get("event", ""),
                    "raw_division": row.get("division", ""),
                    "division": level or "",
                    "is_recognized": bool(level),
                    "round": bucket, "role": role or "",
                    "place": place if place is not None else "",
                    "identity": identity, "raw_name": raw_name,
                    "judge_marks": row.get("judge_marks", ""),
                    "source": source, "source_url": row.get("source_url", ""),
                })

    fieldnames = ["event_edition_id", "wsdc_event_id", "wsdc_event_date", "event",
                  "raw_division", "division", "is_recognized", "round", "role",
                  "place", "identity", "raw_name", "judge_marks", "source", "source_url"]
    os.makedirs(DEST, exist_ok=True)
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(all_rows)
    print("normalized rows: %d" % len(all_rows))
    print("wrote %s" % OUT)


if __name__ == "__main__":
    main()
