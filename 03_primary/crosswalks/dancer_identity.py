"""Resolve scraped competitor names to WSDC dancer ids (wscid).

Reads event_crosswalk.csv (this repo's own, from event_crosswalk.py) plus
each platform's *_results.csv and wsdc_placements.csv/wsdc_dancers.csv, and
writes:

  dancer_aliases.csv            one row per distinct scraped name with a
                                resolved wscid
  dancer_aliases_conflicts.csv  names where different evidence pointed at
                                DIFFERENT wscids -- left unresolved rather
                                than guessed

Method, in precedence order (same playbook as wcs_elo's dancer_aliases.py):

  1. SCRAPED ID -- scoring.dance already links some rows straight to a
     wscid (wsdc_ids column, a data-wsdc attribute on the live page). No
     comparison needed; this is ground truth wherever it exists.

  2. PLACEMENT TRIANGULATION -- name-blind, and the main workhorse. For
     every event instance event_crosswalk.py already matched to a WSDC
     edition, build two independent pictures of "who was in the final at
     which rank": the scraped rows (division/role/place/name) and WSDC's
     own placement rows (division_abbr/role/result/wscid) for that same
     edition. Where EXACTLY ONE scraped name and EXACTLY ONE WSDC dancer
     occupy the identical (division, role, place) slot, they are bound --
     never by comparing the names themselves, only by the slot they both
     independently occupy. A slot with more than one occupant on either
     side is left unresolved, per the same rule wcs_elo's own mission
     found necessary (DECISIONS.md [56], in the source project): an
     order-derived or tied slot is not enough evidence on its own.
     Restricted to FINALS rows, since WSDC's own placement records are
     points-earning results, not prelim rankings -- there is nothing on
     the WSDC side to triangulate a prelim placement against.

  3. NAME MATCHING -- whatever's left is matched by plain normalized name
     against WSDC's own dancer list. Lowest confidence, last resort, and
     the only method that ever looks at the name string.

Divisions are normalized to WSDC's own controlled vocabulary of
RECOGNIZED divisions -- NEW/NOV/INT/ADV/ALS/CHMP (the point ladder) plus
MSTR/SPH (Masters/Sophisticated -- real WSDC divisions, confirmed
directly by Todd they do NOT count toward the point ladder, but they ARE
real, WSDC-joinable divisions, routed to their own output bucket
downstream rather than excluded outright; see 05_model_input/route_competitions.py,
DECISIONS.md [39]/[49]) -- by keyword search: unlike event names, division
strings are NOT free-form branding, they're built from a small fixed set
of level words every platform uses somewhere in the string, so this needed
far less
special-casing than the event crosswalk.

A scraped name that gets conflicting wscid votes from different evidence
(different events triangulating it to different people) is written to
dancer_aliases_conflicts.csv UNLESS one wscid holds a SUPERMAJORITY of the
votes (>= SUPERMAJORITY_FRACTION, with >= SUPERMAJORITY_MIN_VOTES total) --
a dominant majority with a little noise is resolved (method
"supermajority", minority votes kept in the evidence column so nothing is
hidden), never silently merged into a "real" match. This tier was added
after analysis, not assumed: of the first run's 451 conflicts, 346 had one
candidate holding 80%+ of the votes -- not genuine ambiguity, just this
rule being too strict. Only genuinely close splits stay in the conflicts
file now.

Usage: py dancer_identity.py
"""
import csv
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import config  # noqa: E402

DATA_ROOT = config.data_root()
SCRAPES = os.path.join(DATA_ROOT, "02_intermediate")
DEST = config.dest_dir("03_primary", "crosswalks")

CROSSWALK_PATH = os.path.join(DEST, "event_crosswalk.csv")
OUT = os.path.join(DEST, "dancer_aliases.csv")
CONFLICTS_OUT = os.path.join(DEST, "dancer_aliases_conflicts.csv")

RESULTS = {
    "eepro": os.path.join(SCRAPES, "eepro", "eepro_results.csv"),
    "danceconvention": os.path.join(SCRAPES, "danceconvention", "dc_results.csv"),
    "scoringdance": os.path.join(SCRAPES, "scoringdance", "sd_results.csv"),
    "worlddanceregistry": os.path.join(SCRAPES, "worlddanceregistry", "wdr_results.csv"),
}
WSDC_PLACEMENTS = os.path.join(SCRAPES, "wsdc_registry", "wsdc_placements.csv")
WSDC_DANCERS = os.path.join(SCRAPES, "wsdc_registry", "wsdc_dancers.csv")

# A name with conflicting wscid votes is still resolved if one candidate
# holds this fraction of votes or more, PROVIDED there are at least this
# many total votes (so "1 vote for A, 0 for B" doesn't count as a
# supermajority by accident -- that's just an unresolved single vote,
# handled separately). Verified by analysis before adopting, not assumed:
# 346 of the original 451 conflicts were exactly this shape (a dominant
# majority plus 1-2 stray noise votes), not genuine ambiguity.
SUPERMAJORITY_FRACTION = 0.8
SUPERMAJORITY_MIN_VOTES = 5

# Every WSDC-recognized division this project's four scraped sources ever
# spell out in division text -- the six point-ladder levels PLUS Masters
# and Sophisticated (real WSDC-tracked divisions, own division_abbr
# "MSTR"/"SPH" in wsdc_placements.csv, real nonzero points on WSDC's own
# site -- confirmed directly by Todd they do NOT count toward the point
# ladder, but they ARE still genuine WSDC divisions worth recognizing and
# WSDC-joining, just routed to a separate output bucket downstream --
# wsdc_event_pointed_OTHER_competitions vs ...LEVELED_competitions in
# Modelling/route_competitions.py, DECISIONS.md [39]/[49]). Recognition
# (does this text correspond to a real WSDC division abbreviation) and
# pointedness (does that abbreviation sit on the point ladder) are
# deliberately two separate questions now -- WSDC_POINTED_DIVISIONS in
# 03_primary/merge/constants.py answers the second one; this list only
# answers the first. Order
# matters: check multi-word phrases before any word that could be a
# substring of another level's name.
LEVEL_KEYWORDS = [
    ("all star", "ALS"), ("all-star", "ALS"), ("allstar", "ALS"),
    ("champion", "CHMP"),
    ("newcomer", "NEW"),
    ("novice", "NOV"),
    ("intermediate", "INT"),
    ("advanced", "ADV"),
    ("sophisticated", "SPH"),
    ("master", "MSTR"),
]

# Every observed spelling of "Jack & Jill" -- the core list is wcs_elo's own
# JNJ_MARKERS (wcs/config.py), vetted against real data there (that repo's
# DECISIONS [37]: the hyphen/apostrophe family was originally missing and
# silently dropped 26K rows). One site-specific addition verified against
# THIS project's own live data: worlddanceregistry uses "Mix & Match West
# Coast Swing" as its own name for the identical random-partner format at
# some events (same "- Level - Prelim Round N - Leaders/Followers" / "-
# Level - Final" structure as its "Jack & Jill" rows, 171 rows) -- checked
# structurally before being added, same discipline as event_crosswalk.py's
# franchise aliases.
JNJ_MARKERS = ["jack and jill", "j&j", "jack & jill", "jack&jill",
               "jack an jill", "jack-n-jill", "jack n jill", "jack n' jill",
               "jack'n'jill", "jack'njill", "jack 'n' jill", "jack 'n jill",
               "jack’n’jill", "jack ’n’ jill",
               "mix & match west coast swing", "mix & match wcs"]

# Division-text terms that mean "this is NOT a real WSDC division"
# regardless of any level keyword also present -- adapted from wcs_elo's
# own EXCLUSION_TERMS (wcs/config.py). "master"/"sophisticated" are
# deliberately NOT here (see LEVEL_KEYWORDS above -- they're real,
# recognized WSDC divisions, just not point-ladder ones; wcs_elo excluded
# them only because its ELO model scoped to the main ladder, not because
# they're not real WSDC divisions). Added beyond wcs_elo's list, found in
# this project's own live data: "zouk"/"salsa"/"bachata"/"cha cha"
# (non-WCS dance styles sharing pages with WCS on eepro/danceconvention --
# e.g. "bzdc novice zouk jack-n-jill", 130 rows, carries a J&J marker but
# is the wrong dance), "non_wsdc"/"non-wsdc" (danceconvention's own
# explicit marker that a division, while genuinely Jack & Jill format,
# isn't WSDC-point-eligible at all), and "switch" (DECISIONS.md [48] --
# leader/follower swaps dynamically within the dance in these divisions,
# so there's no real level/role assignment to place-triangulate against
# even where a level word also appears in the division text; none of the
# live corpus's switch divisions currently do, but this closes that gap
# defensively rather than relying on it staying that way).
EXCLUSION_TERMS = [
    "junior", "invitational", "johnvitational",
    "lindy", "shag", "hustle", "country", "two-step", "two step",
    "zouk", "salsa", "bachata", "cha cha",
    "ctst", "c2st", "stage", "show", "vintage", "retro", "contemporary",
    "criss cross", "criss-cross", "routine", "rising star",
    "strictly", "classic", "showcase", "legends", "switch",
    "non_wsdc", "non-wsdc",
]
# "pro[\s-]*am" catches ProAm/Pro-Am/Pro Am; "\bpro\b.*\bam\b" separately
# catches eepro's own "Pro Lead/Am Follow J&J ..." / "Pro Follow/Am Lead
# J&J ..." phrasing, where "Pro" and "Am" aren't adjacent (2,028 rows that
# the first pattern alone missed -- verified against live data: every
# distinct division string the second pattern newly catches is one of
# these two phrasings, no false positives).
PRO_AM_RE = re.compile(r"pro[\s-]*am|\bpro\b.*\bam\b", re.I)


def is_excluded_division(d):
    """True when division text (already lowercased) signals a
    non-WSDC-pointed contest -- Pro-Am, a non-J&J format, or a non-WCS
    dance style -- regardless of any level keyword also present."""
    if PRO_AM_RE.search(d):
        return True
    return any(t in d for t in EXCLUSION_TERMS)


def read_csv(path):
    if not os.path.exists(path):
        print("  missing %s -- skipping" % path, flush=True)
        return []
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def norm_name(name):
    norm = unicodedata.normalize("NFKD", str(name))
    ascii_only = norm.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", ascii_only.lower()).strip()


def is_redacted(name):
    """danceconvention's privacy placeholder ('******* *******') is kept in
    the raw results (it carries a real placement even though the name is
    withheld -- see dc_clean.py), but it is the SAME literal string at
    every redacted slot across every event, so triangulating it directly
    would silently bind hundreds of unrelated people to one fake 'name' --
    found by inspecting a conflict with hundreds of votes before trusting
    the output. Same check dc_clean.py itself already uses."""
    return bool(re.match(r"^[*\s]+$", str(name)))


def extract_level(division, source=None):
    """WSDC division abbreviation for a recognized Jack & Jill division
    (point-ladder OR Masters/Sophisticated -- see LEVEL_KEYWORDS), or None.
    Beyond matching a level keyword: (1) not an excluded format/style
    (Pro-Am, Strictly, Routine, a non-WCS dance style, ...) -- checked
    first, unconditionally; (2) an explicit Jack & Jill marker (JNJ_MARKERS)
    must be present -- UNLESS source == "danceconvention", whose own
    dc_clean.py already filters to divisionType == RANDOM_PARTNER (Jack &
    Jill) before any row reaches this file, so its bare level-only labels
    ("novice", "wsdc newcomer", ...) are guaranteed J&J already and don't
    need the text marker repeated (verified against live data: every one of
    danceconvention's 802 marker-less rows is a bare level word or a
    "wsdc <level>"/"non_wsdc <level>" prefix, never a competing format --
    the other three sources carry no such structural guarantee, so for them
    a bare "Advanced"-looking label with no J&J marker is left unresolved
    rather than assumed). A division matching more than one level keyword
    (e.g. "Advanced/All-Star") is an unratable mixture UNLESS it's
    specifically the All-Star/Champion equivalence WSDC treats as one
    division -- same rule wcs_elo's clean.py uses."""
    d = str(division).lower()
    if is_excluded_division(d):
        return None
    if source != "danceconvention" and not any(m in d for m in JNJ_MARKERS):
        return None
    found = {abbr for kw, abbr in LEVEL_KEYWORDS if kw in d}
    if len(found) > 1:
        return "ALS" if found == {"ALS", "CHMP"} else None
    return found.pop() if found else None


def extract_role(division):
    d = str(division).lower()
    if "follower" in d:
        return "follower"
    if "leader" in d:
        return "leader"
    return None


def split_couple(competitors):
    parts = re.split(r"\s+and\s+", competitors, maxsplit=1, flags=re.I)
    if len(parts) == 2:
        return norm_name(parts[0]), norm_name(parts[1])
    return None


# --------------------------------------------------------- native event ids
# Same regexes each platform's own _clean.py uses to build its editions
# table, reapplied here to the row-level results (which don't carry the id
# as its own column).

def eepro_native_id(url):
    m = re.search(r"/results/([^/]+)/", url)
    return m.group(1) if m else None


def dc_native_id(url):
    m = re.search(r"/eventpage/(\d+)/", url)
    return m.group(1) if m else None


def sd_native_id(url):
    m = re.search(r"/events/(\d+)/results/", url)
    return m.group(1) if m else None


def wdr_native_id(url):
    m = re.search(r"/([0-9a-f-]{36})/rounds", url)
    return m.group(1) if m else None


NATIVE_ID_FN = {
    "eepro": eepro_native_id,
    "danceconvention": dc_native_id,
    "scoringdance": sd_native_id,
    "worlddanceregistry": wdr_native_id,
}


# --------------------------------------------------- per-source finals rows

def eepro_final_slots(row):
    division = row["division"]
    if not re.search(r"\bfinals?\b", division, re.I) or re.search(r"\bsemi", division, re.I):
        return []
    try:
        place = int(row["place"])
    except (TypeError, ValueError):
        return []
    level = extract_level(division)
    if not level:
        return []
    role = extract_role(division)
    if role:
        return [(level, role, place, norm_name(row["competitors"]))]
    couple = split_couple(row["competitors"])
    if couple:
        return [(level, "leader", place, couple[0]), (level, "follower", place, couple[1])]
    return []


def dc_final_slots(row):
    if row.get("round") != "final":
        return []
    try:
        place = int(row["place"])
    except (TypeError, ValueError):
        return []
    level = extract_level(row["division"], source="danceconvention")
    if not level:
        return []
    role = row.get("role")
    if role == "couple":
        couple = split_couple(row["competitors"])
        if not couple:
            return []
        return [(level, "leader", place, couple[0]), (level, "follower", place, couple[1])]
    if role in ("leaders", "followers"):
        return [(level, role[:-1], place, norm_name(row["competitors"]))]
    return []


def sd_final_slots(row):
    division = row["division"]
    if not re.search(r"\bfinals?\b", division, re.I) or re.search(r"\bsemi", division, re.I):
        return []
    try:
        place = int(row["place"])
    except (TypeError, ValueError):
        return []
    level = extract_level(division)
    if not level:
        return []
    couple = split_couple(row["competitors"])
    if couple:
        return [(level, "leader", place, couple[0]), (level, "follower", place, couple[1])]
    role = extract_role(division)
    if role:
        return [(level, role, place, norm_name(row["competitors"]))]
    return []


def wdr_final_slots(row):
    division = row["division"]
    last = division.split(" - ")[-1]
    if not re.search(r"\bfinals?\b", last, re.I) or re.search(r"\bsemi", division, re.I):
        return []
    try:
        place = int(row["place"])
    except (TypeError, ValueError):
        return []
    level = extract_level(division)
    if not level:
        return []
    couple = split_couple(row["competitors"])
    if couple:
        return [(level, "leader", place, couple[0]), (level, "follower", place, couple[1])]
    role = extract_role(division)
    if role:
        return [(level, role, place, norm_name(row["competitors"]))]
    return []


FINAL_SLOTS_FN = {
    "eepro": eepro_final_slots,
    "danceconvention": dc_final_slots,
    "scoringdance": sd_final_slots,
    "worlddanceregistry": wdr_final_slots,
}


# --------------------------------------------------------------- WSDC side

def build_wsdc_dancers():
    return {r["wscid"]: norm_name("%s %s" % (r["first_name"], r["last_name"]))
            for r in read_csv(WSDC_DANCERS)}


def build_wsdc_slot_index():
    """(event_id, event_date) -> {(level, role, place): set(wscid)} --
    numeric `result` rows only; 'F' (finalist, no recorded rank) carries no
    placement to triangulate against. West Coast Swing only --
    wsdc_placements.csv also carries a small number of Lindy results, which
    would otherwise sit in the very same (division_abbr, role, place) slot
    space and could triangulate a scraped WCS name onto the wrong wscid."""
    index = defaultdict(lambda: defaultdict(set))
    for r in read_csv(WSDC_PLACEMENTS):
        if r["dance_style"] != "West Coast Swing" or not r["result"].isdigit():
            continue
        key = (r["event_id"], r["event_date"])
        slot = (r["division_abbr"], r["role"], int(r["result"]))
        index[key][slot].add(r["wscid"])
    return index


def load_crosswalk():
    """(source, native_event_id) -> (wsdc_event_id, wsdc_event_date)"""
    out = {}
    for r in read_csv(CROSSWALK_PATH):
        out[(r["source"], r["native_event_id"])] = (
            r["matched_wsdc_event_id"], r["matched_wsdc_event_date"])
    return out


def main():
    print("building WSDC dancer list + placement slot index...", flush=True)
    dancers = build_wsdc_dancers()
    dancer_names = {v: k for k, v in dancers.items()}  # last-writer wins; fine for method 3 only
    wsdc_slots = build_wsdc_slot_index()
    crosswalk = load_crosswalk()
    print("  %d dancers, %d WSDC editions with a slot index, %d crosswalked instances"
          % (len(dancers), len(wsdc_slots), len(crosswalk)), flush=True)

    votes = defaultdict(Counter)     # norm_name -> Counter(wscid -> n_votes)
    methods = defaultdict(Counter)   # norm_name -> Counter(method -> n_votes)
    evidence = defaultdict(list)     # norm_name -> [str, ...] (first few, for the report)

    def record(name, wscid, method, note):
        if not name or not wscid or is_redacted(name):
            return
        votes[name][wscid] += 1
        methods[name][method] += 1
        if len(evidence[name]) < 5:
            evidence[name].append(note)

    for source, path in RESULTS.items():
        rows = read_csv(path)
        print("%s: %d rows" % (source, len(rows)), flush=True)
        native_id_fn = NATIVE_ID_FN[source]
        final_slots_fn = FINAL_SLOTS_FN[source]

        # method 1: scoring.dance's already-published ids, every row
        if source == "scoringdance":
            for row in rows:
                ids = (row.get("wsdc_ids") or "").split("|")
                couple = split_couple(row["competitors"])
                names = couple if couple else [norm_name(row["competitors"])]
                for name, wid in zip(names, ids):
                    if wid:
                        record(name, wid, "scraped_id", "%s row" % source)

        # method 2: placement triangulation, grouped per scraped event instance
        by_event = defaultdict(list)
        for row in rows:
            native_id = native_id_fn(row.get("source_url", "") or "")
            if native_id:
                by_event[native_id].append(row)

        for native_id, event_rows in by_event.items():
            wsdc_key = crosswalk.get((source, native_id))
            if not wsdc_key:
                continue
            wsdc_slot_map = wsdc_slots.get(wsdc_key)
            if not wsdc_slot_map:
                continue
            scraped_slot_occupants = defaultdict(set)
            for row in event_rows:
                for level, role, place, name in final_slots_fn(row):
                    scraped_slot_occupants[(level, role, place)].add(name)
            for slot, names in scraped_slot_occupants.items():
                wscids = wsdc_slot_map.get(slot)
                if not wscids or len(names) != 1 or len(wscids) != 1:
                    continue
                name = next(iter(names))
                wscid = next(iter(wscids))
                record(name, wscid, "placement_triangulation",
                       "%s/%s slot %s" % (source, native_id, slot))

    # method 3: plain name match for anything still unresolved
    resolved_names = set(votes)
    for source, path in RESULTS.items():
        rows = read_csv(path)
        for row in rows:
            couple = split_couple(row.get("competitors", ""))
            names = couple if couple else [norm_name(row.get("competitors", ""))]
            for name in names:
                if name and name not in resolved_names and name in dancer_names:
                    record(name, dancer_names[name], "name_match", "%s exact name" % source)

    aliases_out, conflicts_out = [], []
    n_supermajority = 0
    for name, wscid_votes in votes.items():
        top_wscid, top_n = wscid_votes.most_common(1)[0]
        total = sum(wscid_votes.values())
        top_method = methods[name].most_common(1)[0][0]
        if len(wscid_votes) == 1:
            aliases_out.append({
                "scraped_name": name, "wscid": top_wscid,
                "method": top_method, "n_votes": total,
                "evidence": " | ".join(evidence[name]),
            })
        elif (total >= SUPERMAJORITY_MIN_VOTES
              and top_n / float(total) >= SUPERMAJORITY_FRACTION
              and not any(dancers.get(w) == name
                          for w, _ in wscid_votes.most_common()[1:])):
            # a dominant majority with a little noise -- e.g. one name with
            # 331 votes for one wscid against 1-2 stray votes for others.
            # Found by analysis (not assumed): 346 of 451 original conflicts
            # were exactly this shape, not genuine ambiguity. Resolved with
            # its own method tag (never silently merged into a "real"
            # triangulation/scraped_id match) and the minority votes kept
            # in evidence so a consumer can always see what was overridden.
            #
            # The `dancers.get(w) == name` guard exists because "dominant
            # majority" is not always "noise" -- Todd asked directly whether
            # two real people sharing a common name (e.g. two different
            # "John Smith"s) could be silently merged, and checking found
            # real cases: 15 of the first 346 supermajority resolutions had
            # a minority wscid whose OWN WSDC-registered name was an EXACT
            # match to the scraped name too (both really are "John Santos",
            # different people, different wscids) -- collapsing those to
            # one identity would misattribute one real person's results to
            # the other. Any candidate this is true for is excluded from
            # the vote-share numerator/denominator check entirely and falls
            # through to the conflicts file instead, regardless of how
            # lopsided the vote count looks.
            n_supermajority += 1
            aliases_out.append({
                "scraped_name": name, "wscid": top_wscid,
                "method": "supermajority", "n_votes": total,
                "evidence": "%d/%d votes (minority: %s) | %s" % (
                    top_n, total,
                    ", ".join("%s:%d" % (w, n) for w, n in wscid_votes.most_common()[1:]),
                    " | ".join(evidence[name])),
            })
        else:
            conflicts_out.append({
                "scraped_name": name,
                "wscid_votes": " | ".join("%s:%d" % (w, n) for w, n in wscid_votes.most_common()),
                "evidence": " | ".join(evidence[name]),
            })

    os.makedirs(DEST, exist_ok=True)
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["scraped_name", "wscid", "method", "n_votes", "evidence"])
        w.writeheader()
        w.writerows(sorted(aliases_out, key=lambda r: r["scraped_name"]))

    with open(CONFLICTS_OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["scraped_name", "wscid_votes", "evidence"])
        w.writeheader()
        w.writerows(sorted(conflicts_out, key=lambda r: r["scraped_name"]))

    print("resolved: %d distinct names (%d by supermajority), conflicts: %d"
          % (len(aliases_out), n_supermajority, len(conflicts_out)))
    print("wrote %s and %s" % (OUT, CONFLICTS_OUT))


if __name__ == "__main__":
    main()
