"""Stage 1 of the merge/clean pipeline (DECISIONS.md [49] -- split out of
what used to be one file, Modelling/merge_sources.py): normalize each of
the four scraped platforms' results into one common per-competitor-per-
round schema, with identity resolved and a WSDC event match attached
where the crosswalk found one. Nothing here is cross-source logic -- no
identity-conflict resolution between platforms, no WSDC placement join --
see merge_wsdc.py (this folder) for that.

Reads eepro/danceconvention/scoringdance/worlddanceregistry's *_results.csv
plus 03_primary/crosswalks/event_crosswalk.csv and dancer_aliases.csv, and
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
name ("Advanced," "Masters," ...) only in `wsdc_division`, a separate
column merge_wsdc.py adds alongside it (DECISIONS.md [63]), since every
join key, slot key and competition_bucket lookup downstream compares on
the abbreviation. `is_recognized` (bool(division)) is only a text-match
candidate signal, used downstream to gate which rows attempt a WSDC join
-- a competition's competition_bucket value is decided later, from
confirmed WSDC evidence only, never from this flag.

`judge_marks`: each source's own judge_marks JSON blob, passed through
verbatim when the source has it (eepro, scoring.dance, worlddanceregistry)
and empty when it doesn't -- danceconvention never carries judge marks on
the page it scrapes (see ../../../DECISIONS.md entry [2]).

`total_competitors` (DECISIONS.md [61]): how many individuals of THIS
ROLE competed in this exact round -- e.g. 50 leaders vs 62 followers if
the field's uneven, not a couple count. Grouped by (source,
event_edition_id, raw_division, round, role): within one source's own
scrape of one division/round, never across sources (merge_wsdc.py never
deduplicates prelim/semi rows between platforms, so counting after that
merge could double a field two platforms both scraped), and keyed on
`raw_division` rather than the normalized `division`, which is blank for
any WSDC-unrecognized division and would otherwise lump unrelated
divisions together.

`partner_name` / `partner_identity` (DECISIONS.md [65]): whoever this
row's own `split_couple()` call paired them with, and that name's
resolved identity (same `resolve_identity()` machinery as `identity`
itself). Blank whenever `split_couple()` didn't apply at all -- a J&J
prelim/semi round (randomly redrawn partners each heat, no fixed pairing
to capture on any source) or danceconvention's switch divisions (never
ran through `split_couple()` to begin with, DECISIONS.md [48]) -- or
when the "partner" would be the same person as the row itself (a data
bug, or two different people who both carry the source's own identical
redaction placeholder). merge_wsdc.py backfills this from WSDC's own
placement records for rows with no scraped partner at all.

Usage: py normalize_sources.py
"""
import csv
import os
import re
import sys
import unicodedata
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
import config  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "crosswalks"))
from dancer_identity import (  # noqa: E402
    extract_level, extract_role, split_couple, norm_name, is_redacted, NATIVE_ID_FN)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from constants import read_csv  # noqa: E402

DATA_ROOT = config.data_root()
SCRAPES = os.path.join(DATA_ROOT, "02_intermediate")
CROSSWALKS = config.dest_dir("03_primary", "crosswalks")
DEST = config.dest_dir("03_primary", "merge")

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
# raw_name, callback, partner_raw_name) -- one entry per individual
# competitor (couples split into leader+follower), covering EVERY row, not
# just finals. `callback` (DECISIONS.md [59]) is each source's own
# advancement signal -- Y/A1/A2/A3/N, or blank for a final round (no "next
# round" to advance out of). `partner_raw_name` (DECISIONS.md [65]) is
# whoever `split_couple()` paired this slot with, straight from the
# source's own "X and Y" text -- captured HERE, at the one point every
# source's own real pairing is still intact, rather than reconstructed
# later from place/role alone (which breaks down under ties, and can't see
# danceconvention's carried-forward rows at all -- see [65] for the full
# comparison against the Flask app's place-based approach it replaces).

def round_bucket_from_text(text):
    if re.search(r"\bsemi", text, re.I):
        return "semi"
    if re.search(r"\bfinals?\b", text, re.I):
        return "final"
    return "prelim"


def partner_of(name_a, name_b):
    """`name_b` as `name_a`'s partner, unless they're the same person --
    either a genuine data bug (DECISIONS.md [50]'s "Henry Phan and Henry
    Phan," one real name duplicated into both slots) or two different,
    unrelated people who both happen to carry the source's own identical
    redaction placeholder (e.g. "******* *******" on both sides). Neither
    is a real partner fact, and there's no way to tell the two apart from
    the text alone, so both are left blank rather than asserting someone
    partnered themselves."""
    return None if name_a.strip().lower() == name_b.strip().lower() else name_b


def eepro_slots(row):
    division = row["division"]
    bucket = round_bucket_from_text(division)
    try:
        place = int(row["place"])
    except (TypeError, ValueError):
        place = None
    level = extract_level(division)
    callback = row.get("callback", "")
    # "Switch"/"Switchly"/"Switch It Up"/"Switch Role" divisions
    # (DECISIONS.md [48]): leader/follower swaps dynamically within the
    # dance, so there's no real leader/follower distinction to assign --
    # every row (paired or solo) is role="switch" instead. Checked before
    # the couple-split below, which would otherwise force a leader/
    # follower label onto a switch final's "name1 and name2" pairing.
    if "switch" in division.lower():
        couple = split_couple(row["competitors"])
        if couple:
            return [(bucket, level, "switch", place, couple[0], callback, partner_of(couple[0], couple[1])),
                    (bucket, level, "switch", place, couple[1], callback, partner_of(couple[1], couple[0]))]
        return [(bucket, level, "switch", place, row["competitors"], callback, None)]
    role = extract_role(division)
    if role:
        return [(bucket, level, role, place, row["competitors"], callback, None)]
    couple = split_couple(row["competitors"])
    if couple:
        return [(bucket, level, "leader", place, couple[0], callback, partner_of(couple[0], couple[1])),
                (bucket, level, "follower", place, couple[1], callback, partner_of(couple[1], couple[0]))]
    return [(bucket, level, None, place, row["competitors"], callback, None)]


def dc_slots(row):
    round_ = row.get("round", "")
    bucket = "final" if round_ == "final" else ("semi" if round_ == "semis" else "prelim")
    try:
        place = int(row["place"])
    except (TypeError, ValueError):
        place = None
    level = extract_level(row["division"], source="danceconvention")
    role = row.get("role")
    callback = row.get("callback", "")
    # dc_clean.py already tags every row of a switch contest role="switch"
    # (DECISIONS.md [48]), one row per person (no couple-merging -- DC's
    # own competitorRole is always "LEADER" for these, real information or
    # not, so there was never a leader/follower fact to preserve here).
    if role == "switch":
        # No `partner_raw_name` here (blank, not attempted) -- unlike the
        # other three sources' switch rows, this one never went through
        # split_couple() in the first place, per the comment above: DC's
        # own competitorRole is unreliable for switch contests, so there
        # was never a real pairing fact captured to thread through.
        return [(bucket, level, "switch", place, row["competitors"], callback, None)]
    if role == "couple":
        couple = split_couple(row["competitors"])
        if couple:
            return [(bucket, level, "leader", place, couple[0], callback, partner_of(couple[0], couple[1])),
                    (bucket, level, "follower", place, couple[1], callback, partner_of(couple[1], couple[0]))]
        return []
    if role in ("leaders", "followers"):
        return [(bucket, level, role[:-1], place, row["competitors"], callback, None)]
    return []


def sd_slots(row):
    division = row["division"]
    bucket = round_bucket_from_text(division)
    try:
        place = int(row["place"])
    except (TypeError, ValueError):
        place = None
    level = extract_level(division)
    callback = row.get("callback", "")
    # sd_clean.py already tags every row (final or not) of a switch
    # division role="switch" (DECISIONS.md [48]) -- checked before the
    # couple-split below, which would otherwise force a leader/follower
    # label onto a switch final's "name1 and name2" pairing.
    if row.get("role") == "switch":
        couple = split_couple(row["competitors"])
        if couple:
            return [(bucket, level, "switch", place, couple[0], callback, partner_of(couple[0], couple[1])),
                    (bucket, level, "switch", place, couple[1], callback, partner_of(couple[1], couple[0]))]
        return [(bucket, level, "switch", place, row["competitors"], callback, None)]
    couple = split_couple(row["competitors"])
    if couple:
        return [(bucket, level, "leader", place, couple[0], callback, partner_of(couple[0], couple[1])),
                (bucket, level, "follower", place, couple[1], callback, partner_of(couple[1], couple[0]))]
    # sd_clean.py's resolve_roles() (DECISIONS.md [41]) already backfills
    # role for non-final rows by cross-referencing the event's own final --
    # prefer it, falling back to the division-text guess only if it's blank
    # (no one from that table reached finals, so nothing to cross-reference).
    role = row.get("role") or extract_role(division)
    return [(bucket, level, role, place, row["competitors"], callback, None)]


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
    callback = row.get("callback", "")
    # See eepro_slots()/sd_slots() -- same "switch" convention (DECISIONS.md
    # [48]), checked before the couple-split below for the same reason.
    if "switch" in division.lower():
        couple = split_couple(row["competitors"])
        if couple:
            return [(bucket, level, "switch", place, couple[0], callback, partner_of(couple[0], couple[1])),
                    (bucket, level, "switch", place, couple[1], callback, partner_of(couple[1], couple[0]))]
        return [(bucket, level, "switch", place, row["competitors"], callback, None)]
    couple = split_couple(row["competitors"])
    if couple:
        return [(bucket, level, "leader", place, couple[0], callback, partner_of(couple[0], couple[1])),
                (bucket, level, "follower", place, couple[1], callback, partner_of(couple[1], couple[0]))]
    role = extract_role(division)
    return [(bucket, level, role, place, row["competitors"], callback, None)]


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
            for bucket, level, role, place, raw_name, callback, partner_raw_name in slots_fn(row):
                identity = resolve_identity(raw_name, aliases)
                partner_identity = resolve_identity(partner_raw_name, aliases) if partner_raw_name else ""
                if partner_identity and partner_identity != "redacted" and partner_identity == identity:
                    # partner_of() already ruled out the two RAW NAME
                    # strings being identical -- this is a different,
                    # rarer case: two genuinely different names that
                    # dancer_aliases.csv resolved to the SAME wscid (a
                    # pre-existing identity-resolution collision, not
                    # something this file gets wrong -- found live via
                    # this exact guard, 5 couple-pairs, e.g. "Raven McCoy"
                    # and "Heber Jairo Lopez Zalba" both resolving to
                    # wscid 23313; flagged, not fixed here). Left blank
                    # rather than rendering as "partnered with themselves."
                    partner_raw_name, partner_identity = "", ""
                all_rows.append({
                    "event_edition_id": event_edition_id,
                    "wsdc_event_id": wsdc_event_id, "wsdc_event_date": wsdc_event_date,
                    "event": row.get("event", ""),
                    "raw_division": row.get("division", ""),
                    "division": level or "",
                    "is_recognized": bool(level),
                    "round": bucket, "role": role or "",
                    "place": place if place is not None else "",
                    "callback": callback or "",
                    "identity": identity, "raw_name": raw_name,
                    "partner_identity": partner_identity, "partner_name": partner_raw_name or "",
                    "judge_marks": row.get("judge_marks", ""),
                    "source": source, "source_url": row.get("source_url", ""),
                })

    # How many individuals (this role only, e.g. 50 leaders vs 62
    # followers if uneven -- Todd's direction) competed in this exact
    # round -- grouped by (source, event_edition_id, raw_division, round,
    # role), i.e. within ONE source's own scrape of ONE division/round,
    # not raw_division's normalized `division` (blank for any
    # WSDC-unrecognized division, which would wrongly lump unrelated
    # divisions together) and not across sources (merge_wsdc.py's own
    # docstring: prelim/semi rows are never deduplicated across sources,
    # so counting after that merge could double a field two platforms
    # both scraped).
    group_counts = Counter(
        (r["source"], r["event_edition_id"], r["raw_division"], r["round"], r["role"])
        for r in all_rows)
    for r in all_rows:
        r["total_competitors"] = group_counts[
            (r["source"], r["event_edition_id"], r["raw_division"], r["round"], r["role"])]

    fieldnames = ["event_edition_id", "wsdc_event_id", "wsdc_event_date", "event",
                  "raw_division", "division", "is_recognized", "round", "role",
                  "total_competitors", "place", "callback", "identity", "raw_name",
                  "partner_identity", "partner_name", "judge_marks", "source", "source_url"]
    os.makedirs(DEST, exist_ok=True)
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(all_rows)
    print("normalized rows: %d" % len(all_rows))
    print("wrote %s" % OUT)


if __name__ == "__main__":
    main()
