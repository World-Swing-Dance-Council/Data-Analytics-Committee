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
     comparison needed -- EXCEPT that the id is typed in by the event, per
     registration, and can be wrong: BTO Open 2025 printed Jamie Singley's
     7758 beside Jean-Paul Marchand (7762) on all 8 of his rows. So where
     WSDC's own placement record for the same final slot at the same event
     names someone else, that printed id is dropped for that name at that
     whole event (contradicted_sd_ids(), DECISIONS.md [96]).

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

  3b. SPELLING VARIANT -- an unresolved name one letter from exactly one
     registration, under guards (spelling_variants(), DECISIONS.md [140]).

  4. LOOSE END -- in a final where, after 1-3, exactly one scraped name is
     unresolved and exactly one WSDC finalist is unclaimed, the two are one
     dancer when places, partners and names fit (loose_end_votes(),
     DECISIONS.md [129]). Reaches WSDC's 'F' finalists, which 2 can't.

Divisions are normalized to WSDC's own controlled vocabulary of
RECOGNIZED divisions -- NEW/NOV/INT/ADV/ALS/CHMP (the point ladder) plus
MSTR/SPH (Masters/Sophisticated -- real WSDC divisions, confirmed
directly by Todd they do NOT count toward the point ladder, but they ARE
real, WSDC-joinable divisions, given their own competition_bucket value
downstream rather than excluded outright; see calculated_fields.py,
DECISIONS.md [39]/[49]/[72]) -- by keyword search: unlike event names, division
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
import difflib
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))  # the repo root: config.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))  # Data Modelling: catalog.py
import config  # noqa: E402
import catalog  # noqa: E402

OUT = catalog.path("dancer_aliases")
CONFLICTS_OUT = catalog.path("dancer_aliases_conflicts")

# source -> its catalog dataset of cleaned results
RESULTS = {
    "eepro": "eepro_results",
    "danceconvention": "dc_results",
    "scoringdance": "sd_results",
    "worlddanceregistry": "wdr_results",
}

# A name with conflicting wscid votes is still resolved if one candidate
# holds this fraction of votes or more, PROVIDED there are at least this
# many total votes (so "1 vote for A, 0 for B" doesn't count as a
# supermajority by accident -- that's just an unresolved single vote,
# handled separately). Verified by analysis before adopting, not assumed:
# 346 of the original 451 conflicts were exactly this shape (a dominant
# majority plus 1-2 stray noise votes), not genuine ambiguity.
SUPERMAJORITY_FRACTION = 0.8
SUPERMAJORITY_MIN_VOTES = 5

# Name checks on printed-id and triangulation votes (DECISIONS.md [126]/[127]):
# a vote only stands when the scraped name could be that WSDC dancer's name --
# see name_relation(). Nicknames come from carltonnorthern/nicknames, refreshed
# into the data folder at the start of every run (refresh_nicknames(), [166]);
# confirmed decisions Todd makes about the rest live in CONFIRMED_PATH, in the
# "Data Modelling/Manual Inputs" folder -- hand-made, so versioned with the code ([166]);
# calculated_fields.py appends new pairs.
NICKNAMES_URL = "https://raw.githubusercontent.com/carltonnorthern/nicknames/master/names.csv"
NICKNAMES_PATH = os.path.join(config.dest_dir("01_raw", "reference"), "nicknames.csv")
MANUAL_INPUTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "Manual Inputs")
CONFIRMED_PATH = os.path.normpath(os.path.join(MANUAL_INPUTS, "confirmed_name_changes.csv"))
CONFIRMED_COLUMNS = ["scraped_name", "wscid", "wsdc_name", "decision", "note"]  # decision: "same person" / "different people"

# Every WSDC-recognized division this project's four scraped sources ever
# spell out in division text -- the six point-ladder levels PLUS Masters
# and Sophisticated (real WSDC-tracked divisions, own division_abbr
# "MSTR"/"SPH" in wsdc_placements.csv, real nonzero points on WSDC's own
# site -- confirmed directly by Todd they do NOT count toward the point
# ladder, but they ARE still genuine WSDC divisions worth recognizing and
# WSDC-joining, just given a separate competition_bucket value downstream
# -- "wsdc_pointed_other" vs "wsdc_pointed_leveled" in
# calculated_fields.py, DECISIONS.md [39]/[49]/[72]). Recognition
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
    # "johnvitational" removed (DECISIONS.md [79]): it's Liberty Swing's own
    # name for its Champions J&J FINAL ("Jack & Jill Champions
    # (Johnvitational) Finals", 2023-2026), fed by ordinary "Champions
    # Prelims" -- excluding it orphaned the finals from their own prelims.
    # "invitational" stays: "johnvitational" doesn't contain it.
    "junior", "invitational",
    "lindy", "shag", "hustle", "country", "two-step", "two step",
    "zouk", "salsa", "bachata", "cha cha",
    "ctst", "c2st", "stage", "show", "vintage", "retro", "contemporary",
    "criss cross", "criss-cross", "routine", "rising star",
    "strictly", "classic", "showcase", "legends", "switch",
    "non_wsdc", "non-wsdc",
    # Parallel finals placed for a DIFFERENT points body alongside the
    # real WSDC final of the same division (DECISIONS.md [74]): eepro's
    # Capital Swing 2026 "Jack & Jill Advanced Finals (CSDC)" next to
    # "... (WSDC)", worlddanceregistry's Meet Me in St. Louis 2023
    # "Jack & Jill - AANCE Final - Intermediate - Final" next to the plain
    # Intermediate final. Same dancers, different placings -- left in, they
    # share the WSDC final's division code and claim its WSDC results too.
    "csdc", "aance",
]
# "pro[\s-]*am" catches ProAm/Pro-Am/Pro Am; "\bpro\b.*\bam\b" separately
# catches eepro's own "Pro Lead/Am Follow J&J ..." / "Pro Follow/Am Lead
# J&J ..." phrasing, where "Pro" and "Am" aren't adjacent (2,028 rows that
# the first pattern alone missed -- verified against live data: every
# distinct division string the second pattern newly catches is one of
# these two phrasings, no false positives).
PRO_AM_RE = re.compile(r"pro[\s-]*am|\bpro\b.*\bam\b", re.I)

# Events that split Masters in two run a lower contest WSDC doesn't record
# beside the real Masters: "Masters Novice" (already left out -- two level
# keywords), "Masters-Nov" (MADjam 2020/2022, Swing Fling 2022) and
# "Masters Level 1" (Palm Springs, 2019). Checked against WSDC's own Masters
# placements at those 5 events: not one of the lower contest's finalists is
# there, while the "Masters-Open"/"Level 2" final matches it. So a Masters
# division marked Novice/Nov/Level 1 gets no WSDC division (Todd's call,
# DECISIONS.md [115]).
LOWER_MASTERS_RE = re.compile(r"\bnov(ice)?\b|\blevel\s*(1|i)\b")


def is_excluded_division(d):
    """True when division text (already lowercased) signals a
    non-WSDC-pointed contest -- Pro-Am, a non-J&J format, or a non-WCS
    dance style -- regardless of any level keyword also present."""
    if PRO_AM_RE.search(d):
        return True
    return any(t in d for t in EXCLUSION_TERMS)


# Results pages sometimes put more than a name in the name cell (DECISIONS.md [217]): a judging note
# ("bonnie cannon v-switched roles more than 8 beats", "chloe ourties v(2x) - breakaway"), a stray
# number glued to the name ("Daric Lion2", "monika smorag-maksymiak40"), a bib-style prefix
# ("sv1-pavel katunin"), a WSDC id in brackets ("hayley patton (18203)"), pronouns, or the whole name
# twice ("Inga Lisa Axman Sara Inga Lisa Axman Sara").
NOTE_RE = re.compile(r"\s+v(?:-|\s*\(\d+x\)).*$", re.I)
PREFIX_RE = re.compile(r"^sv\d+-", re.I)
GLUED_DIGITS_RE = re.compile(r"(?<=[^\W\d_]{3})\d+\b")  # after 3+ letters: "Lion2", not "R2D2"
BRACKETED_ID_RE = re.compile(r"\(\s*\d{3,6}\s*\)")
PRONOUNS_RE = re.compile(r"\(\s*(?:they|she|he|ze|xe)\s*/\s*\w+\s*\)", re.I)
BRACKETS_RE = re.compile(r"\([^)]*\)?")


def clean_name(name):
    """A name cell with the non-name parts taken out, case kept: the name as results show it."""
    if name is None:
        return None
    s = str(name)
    s = NOTE_RE.sub("", s)
    s = PREFIX_RE.sub("", s.strip())
    s = BRACKETED_ID_RE.sub(" ", s)
    s = PRONOUNS_RE.sub(" ", s)
    s = GLUED_DIGITS_RE.sub("", s)
    s = re.sub(r"\s+", " ", s).strip()
    # a name, or its last 2+ words, typed twice: keep one ("Pilar Lopez de Luzuriaga Lopez de Luzuriaga")
    words = s.split(" ")
    low = [w.lower() for w in words]
    for k in range(len(words) // 2, 1, -1):
        if low[-k:] == low[-2 * k:-k]:
            words = words[:-k]
            break
    return " ".join(words)


def norm_name(name):
    """The matching form of a name: clean_name(), bracketed nicknames and maiden names dropped
    ("Bor-Kuan (BK) Song" -> "bor-kuan song"; a name that is all brackets keeps what's inside),
    accents folded, lower case."""
    s = clean_name(name) or ""
    unbracketed = re.sub(r"\s+", " ", BRACKETS_RE.sub(" ", s)).strip()
    s = unbracketed or s.replace("(", " ").replace(")", " ")
    norm = unicodedata.normalize("NFKD", s)
    ascii_only = norm.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", ascii_only.lower()).strip()


def is_redacted(name):
    """danceconvention's privacy placeholder ('******* *******') is kept in
    the raw results (it carries a real placement even though the name is
    withheld -- see dc_clean.py), but it is the SAME literal string at
    every redacted slot across every event, so triangulating it directly
    would silently bind hundreds of unrelated people to one fake 'name' --
    found by inspecting a conflict with hundreds of votes before trusting
    the output. Same check dc_clean.py itself already uses. A missing name
    (None -- e.g. eepro's 260 rows whose name cell is just a non-breaking
    space, nulled when 02_intermediate is typed) is just as anonymous, so it
    counts too (DECISIONS.md [82])."""
    return name is None or bool(re.match(r"^[*\s]+$", str(name))) or \
        "name not provided" in str(name).lower()  # scoringdance's placeholder ([217])


def extract_level(division, source=None, division_type=None):
    """WSDC division abbreviation for a recognized Jack & Jill division
    (point-ladder OR Masters/Sophisticated -- see LEVEL_KEYWORDS), or None.
    Beyond matching a level keyword: (1) not an excluded format/style
    (Pro-Am, Strictly, Routine, a non-WCS dance style, ...) -- checked
    first, unconditionally; (2) an explicit Jack & Jill marker (JNJ_MARKERS)
    must be present -- UNLESS source == "danceconvention", which instead
    requires its own structural divisionType (`division_type`, carried
    through by dc_clean.py) to be RANDOM_PARTNER (Jack & Jill). DC's bare
    level-only labels ("novice", "wsdc newcomer", ...) carry no text marker
    at all, so the text test can't be used there; and since dc_clean.py
    keeps every divisionType (DECISIONS.md [38]), the text alone also can't
    tell a real J&J from a same-named Pro-Am ("AM Intermediate",
    PROAM_JNJ) or couples contest ("WSDC SS Novice", OPEN_COUPLE) -- the
    gap DECISIONS.md [73] closes. The other three sources carry no such
    structural field, so for them a bare "Advanced"-looking label with no
    J&J marker is left unresolved rather than assumed. A division matching
    more than one level keyword (e.g. "Advanced/All-Star") is an unratable
    mixture UNLESS it's
    specifically the All-Star/Champion equivalence WSDC treats as one
    division -- same rule wcs_elo's clean.py uses."""
    d = str(division).lower()
    if is_excluded_division(d):
        return None
    if source == "danceconvention":
        if division_type != "RANDOM_PARTNER":
            return None
    elif not any(m in d for m in JNJ_MARKERS):
        return None
    found = {abbr for kw, abbr in LEVEL_KEYWORDS if kw in d}
    if "MSTR" in found and LOWER_MASTERS_RE.search(d):
        return None
    if len(found) > 1:
        return "ALS" if found == {"ALS", "CHMP"} else None
    return found.pop() if found else None


LEADER_TIER_RE = re.compile(r"\b(?:leader|follower)s?\s+tier\s*\d+", re.I)


def extract_role(division):
    """"leader"/"follower" when the division name says the page holds only
    one role, else None. "Leader Tier N"/"Follower Tier N" phrases are
    stripped first: they're WSDC tier metadata on two-role pages (eepro's
    "Jack & Jill Advanced Finals (WSDC) - Leader Tier 4, Follower Tier 4"),
    not the page's role -- read as a role, every "A and B" couple on the
    page became one "follower" (DECISIONS.md [81])."""
    d = LEADER_TIER_RE.sub("", str(division)).lower()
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


# Hand-verified corrections where a division's own text maps to the WRONG
# WSDC division (or none) and no general rule can tell -- keyed on
# (source, native_event_id, raw division text exactly as the source's
# *_clean.py writes it) -> WSDC division abbreviation. Applied by
# level_for(), so both this file's triangulation and normalize_sources.py
# see the same answer. Each entry needs its own evidence and DECISIONS.md
# reference.
DIVISION_OVERRIDES = {
    # By-Town Ontario Open (BTO Open) 2023 -> WSDC 324 April 2023. "pre-novice
    # ... (wsdc nc)" is WSDC's NEWCOMER division (Todd's correction), not
    # Novice: WSDC has 5 leader / 10 follower Newcomer placements here that
    # matched nothing, while this 11-per-role final matched 0 of WSDC's
    # Novice placements as NOV. DECISIONS.md [75].
    ("danceconvention", "7252340", "pre-novice jack and jill (wsdc nc)"): "NEW",
}


# Contests whose scraped results are too irregular to use at all --
# same (source, native_event_id, raw division) key as DIVISION_OVERRIDES.
# Their rows are dropped by drop_censored() before identity triangulation
# AND normalization, so they neither appear in normalized_results.csv nor
# vote on anyone's wscid. WSDC's own placements for the same competition
# are untouched: they still arrive in merge_wsdc.py as WSDC-only rows.
CENSORED_CONTESTS = {
    # (Simply Adelaide West Coast Swing 2024's Novice J&J was here, [76]: its page
    # publishes only prelim standings, which were labelled a final. Its final,
    # semis and prelims are built from the scoresheets now, [152].)
}


def drop_censored(source, rows):
    """`rows` minus any belonging to a CENSORED_CONTESTS entry."""
    native_id_fn = NATIVE_ID_FN[source]
    return [r for r in rows
            if (source, native_id_fn(r.get("source_url", "") or ""), r["division"])
            not in CENSORED_CONTESTS]


def level_for(source, row):
    """WSDC division abbreviation for one cleaned results row, or None:
    a DIVISION_OVERRIDES entry when one matches, else extract_level() with
    the source-specific inputs it needs."""
    native_id = NATIVE_ID_FN[source](row.get("source_url", "") or "")
    override = DIVISION_OVERRIDES.get((source, native_id, row["division"]))
    if override:
        return override
    if source == "danceconvention":
        return extract_level(row["division"], source="danceconvention",
                             division_type=row["division_type"])
    return extract_level(row["division"])


# --------------------------------------------------- per-source finals rows

def eepro_round(division, source_url=""):
    """prelim / quarter / semi / final for an eepro row (DECISIONS.md [108]).
    From the division text -- quarter and semi checked before final, and
    "final" also caught when stuck to the previous word ("Jack & Jill
    AdvancedFinals", SwingCouver 2026); when the text names no round at all
    ("Jack & Jill All Stars (WSDC)", Swingover 2022), from the page's own
    file name instead (jackjillfinals.html). Both had been read as prelims."""
    text = division or ""
    if re.search(r"quarter", text, re.I):
        return "quarter"
    if re.search(r"semi", text, re.I):
        return "semi"
    if re.search(r"finals?\b", text, re.I):
        return "final"
    if re.search(r"prelim", text, re.I):
        return "prelim"
    page = (source_url or "").rsplit("/", 1)[-1].lower()
    for word, bucket in (("quarter", "quarter"), ("semi", "semi"), ("final", "final")):
        if word in page:
            return bucket
    return "prelim"


def eepro_final_slots(row):
    division = row["division"]
    if eepro_round(division, row.get("source_url")) != "final":
        return []
    place = row["place"]
    if place is None:
        return []
    level = level_for("eepro", row)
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
    place = row["place"]
    if place is None:
        return []
    level = level_for("danceconvention", row)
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
    if not re.search(r"\bfinals?\b", division, re.I) or re.search(r"\b(semi|quarter)", division, re.I):
        return []
    place = row["place"]
    if place is None:
        return []
    level = level_for("scoringdance", row)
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
    if not re.search(r"\bfinals?\b", last, re.I) or re.search(r"\b(semi|quarter)", division, re.I):
        return []
    place = row["place"]
    if place is None:
        return []
    level = level_for("worlddanceregistry", row)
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

def build_wsdc_name_parts():
    """wscid -> (first name, last name), each norm_name()d."""
    return {r["wscid"]: (norm_name(r["first_name"] or ""), norm_name(r["last_name"] or ""))
            for r in catalog.load("wsdc_dancers")}


def build_wsdc_dancers():
    return {r["wscid"]: norm_name("%s %s" % (r["first_name"], r["last_name"]))
            for r in catalog.load("wsdc_dancers")}


def build_wsdc_display_names():
    """wscid -> "First Last" as WSDC writes it, for reports."""
    return {r["wscid"]: " ".join(p for p in (r["first_name"], r["last_name"]) if p).strip()
            for r in catalog.load("wsdc_dancers")}


def name_matches(name, wsdc_name):
    """Whether a WSDC-registered name is this scraped name: near-identical
    (ratio >= 0.85), the same first and last name with a middle name on
    either side ("tony nguyen" / "tony ezio nguyen"), or the two swapped
    ("lyudmila karpova" / "karpova lyudmila")."""
    if not wsdc_name:
        return False
    if difflib.SequenceMatcher(None, name, wsdc_name).ratio() >= 0.85:
        return True
    a, b = name.split(), wsdc_name.split()
    return len(a) >= 2 and len(b) >= 2 and ((a[0] == b[0] and a[-1] == b[-1]) or (a[0] == b[-1] and a[-1] == b[0]))


def refresh_nicknames():
    """Download the nickname list afresh into the data folder ([166]): run at the start
    of every dancer_identity.py run, and on first use when there's no copy yet. A failed
    download keeps the copy there is; with none, nicknames don't match (said so)."""
    import urllib.request
    try:
        with urllib.request.urlopen(NICKNAMES_URL, timeout=30) as resp:
            data = resp.read()
        if not data.startswith(b"name1,") and b"," not in data[:200]:
            raise ValueError("not the nickname list")
        tmp = NICKNAMES_PATH + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, NICKNAMES_PATH)
        return True
    except Exception as ex:
        have = os.path.exists(NICKNAMES_PATH)
        print("  nickname list not refreshed (%s) -- %s" % (
            type(ex).__name__, "using the copy from the last run" if have else "nicknames won't match"), flush=True)
        return False


def load_nicknames():
    """first name -> every name it's a nickname of or has as a nickname
    ("betty" -> {"elizabeth", ...}, "elizabeth" -> {"betty", "beth", ...}).
    Downloaded once into the data folder; empty (no nickname matching) if that
    fails."""
    if not os.path.exists(NICKNAMES_PATH) and not refresh_nicknames():
        return {}
    groups = defaultdict(set)
    with open(NICKNAMES_PATH, encoding="utf-8") as f:
        next(f, None)
        for line in f:
            parts = line.strip().split(",")
            if len(parts) == 3:
                groups[parts[0]].add(parts[2])
                groups[parts[2]].add(parts[0])
    for full, shorts in EXTRA_NICKNAMES.items():
        for short in shorts.split():
            groups[full].add(short)
            groups[short].add(full)
    return groups


NICKNAMES = {}
_NICK_CACHE = {}

# Short forms the (English) list lacks, seen among WCS dancers -- mostly Slavic and
# Polish diminutives (DECISIONS.md [128]). Spelling variants of each full name
# ("evgeniya" / "eugeniya") are covered by _nick_group()'s nearest-name lookup.
EXTRA_NICKNAMES = {
    "katarzyna": "kasia kasha kate", "agnieszka": "aga aggie agi", "malgorzata": "gosia malgosia",
    "joanna": "asia", "barbara": "basia", "zofia": "zosia", "jakub": "kuba", "tomasz": "tomek",
    "aleksandra": "ola sasha sasza alex", "alexandra": "alyx alex sasha sandra", "anna": "ania anya",
    "evgeniya": "zhenya jenya", "eugeniya": "zhenya", "evgeny": "zhenya", "yevgeniya": "zhenya",
    "irina": "ira", "ekaterina": "katya katia katja", "elena": "lena", "olga": "olya",
    "anastasia": "nastya nastia", "natalia": "natasha", "maria": "masha", "daria": "dasha",
    "mikhail": "misha", "dmitry": "dima", "dmitrii": "dima", "sergey": "seryozha", "nikolai": "kolya",
    "ivan": "vanya", "aleksandr": "sasha", "alexander": "sasha alex xander", "vladimir": "vova volodya",
    "svetlana": "sveta", "tatiana": "tanya tanja", "yulia": "yulya julia", "ksenia": "ksyusha",
    "michelle": "mel shelly", "melissa": "mel", "melanie": "mel", "charlotte": "carly lottie charlie",
    "john": "trey", "rebecca": "becca beck becky",
}


def _nick_group(name):
    """The name with its nicknames -- a spelling not in the list takes the
    nearest one that is ("elisabeth" -> "elizabeth")."""
    if name not in _NICK_CACHE:
        key = name
        if name not in NICKNAMES and len(name) >= 4:
            close = difflib.get_close_matches(name, [k for k in NICKNAMES if k[:1] == name[:1]], n=1, cutoff=0.88)
            key = close[0] if close else name
        _NICK_CACHE[name] = {name, key} | NICKNAMES.get(key, set())
    return _NICK_CACHE[name]


# listed as nicknames of each other, but two different names among dancers ([234])
NOT_NICKNAMES = {frozenset(("aaron", "erin")), frozenset(("hannah", "susan"))}


FEMININE_ENDINGS = ("a", "e", "le", "la", "ne", "na", "ine", "ette", "elle", "ella")


def first_alike(a, b):
    """Two first names one dancer could use: the same; one a short form of the other, at least two
    letters shorter and not its feminine form ("max" / "maximilian", "jon" / "jonathan"; not
    "daniel" / "danielle", "kan" / "kang"); a one-letter variant of a name of 5+ letters that isn't
    just a different final vowel, or a 4-letter name with a letter added ("pawe" / "pawel": an
    accent lost) ("aleksei" / "aleksey", "brian" / "bryan"; not "maria" / "marie",
    "michele" / "michael"); or one a listed nickname of the other ("betsy" / "elizabeth"). Two
    names that only share a nickname aren't enough: "margaret" and "magdalena" are both "maggie"."""
    if a == b:
        return True
    short, long_ = sorted((a, b), key=len)
    if len(short) >= 3 and long_.startswith(short) and len(long_) - len(short) >= 2 and \
            long_[len(short):] not in FEMININE_ENDINGS:
        return True
    if len(short) >= 5 and a[0] == b[0] and one_edit(a, b) and not (
            len(a) == len(b) and a[:-1] == b[:-1] and a[-1] in "aeio" and b[-1] in "aeio"):
        return True
    if len(short) == 4 and len(long_) == 5 and a[0] == b[0] and one_edit(a, b) and \
            not (long_.startswith(short) and long_[4:] in FEMININE_ENDINGS):
        return True  # a letter lost, often to a garbled accent: "pawe" / "pawel", "kvin" / "kevin"
    if frozenset((a, b)) in NOT_NICKNAMES:
        return False
    return b in NICKNAMES.get(a, ()) or a in NICKNAMES.get(b, ())


def names_alike(a, b):
    """Two full names (word lists, norm_name()d) for one dancer, first and last words compared,
    middle names ignored: the same surname, or a shared part of a double one (Bourdo /
    Bourdo-Moulder), with first_alike() first names; or the same first name and a surname one
    letter off: 5+ letters (Mowrey / Mowery, Kirkonnell / Kirkconnell), or 4 with a letter added
    (Hage / Hager)."""
    fa, fb, la, lb = a[0], b[0], a[-1], b[-1]
    parts = lambda s: set(s.replace("-", " ").split())  # noqa: E731
    if (la == lb or (min(len(la), len(lb)) >= 4 and parts(la) & parts(lb))) and first_alike(fa, fb):
        return True
    return fa == fb and la[0] == lb[0] and one_edit(la, lb) and (
        min(len(la), len(lb)) >= 5 or (min(len(la), len(lb)) == 4 and len(la) != len(lb)))


def _translit_fold(s):
    """Transliteration choices folded together ("kyrylo" ~ "kirill")."""
    s = re.sub(r"kh", "h", s)
    s = re.sub(r"[yji]+", "i", s)
    return re.sub(r"(\w)\1+", r"\1", s)


def _first_alike(a, b):
    """Could two first names be one person's? Spelling (>= 0.8 alike, same first 3
    letters), initials ("jp" / "james", "tj" / "thomas"), a short form inside the
    long one ("slava" / "viacheslav", "liz" / "elizabeth"), or a listed nickname
    ("betty" / "elizabeth", "bobby" / "robert")."""
    a, b = a.replace(".", ""), b.replace(".", "")
    if not a or not b:
        return False
    if len(a) <= 2 or len(b) <= 2:
        return a[0] == b[0]
    if a[:3] == b[:3] or difflib.SequenceMatcher(None, a, b).ratio() >= 0.8 or \
            difflib.SequenceMatcher(None, _translit_fold(a), _translit_fold(b)).ratio() >= 0.8:
        return True
    short, long_ = sorted((a, b), key=len)
    if len(short) <= 5 and len(long_) >= len(short) + 3 and short[:3] in long_:
        return True
    return bool(_nick_group(a) & _nick_group(b))


def _last_alike(a, b):
    return len(a) > 1 and len(b) > 1 and (
        a[:4] == b[:4] or difflib.SequenceMatcher(None, a, b).ratio() >= 0.8 or
        (min(len(a), len(b)) >= 4 and (a in b or b in a)))


def name_relation(name, first, last):
    """How a scraped name relates to a WSDC registration (first, last names, both
    norm_name()d) -- in any word order, middle names ignored:
      "same"                 first and last name alike (spelling, nickname, initials)
      "surname differs"      first name alike, surname not -- a married name
      "first name differs"   surname alike, first name not -- often a partner or
                             relative ("laurel walker" / JP Walker)
      "surname only"         no first name given, surname alike ("bichon bichon")
      "nothing alike"        neither"""
    full = ("%s %s" % (first, last)).strip()
    if not full or name == full or name_matches(name, full):
        return "same"
    # a nickname WSDC gives in brackets is a first name too: "Hoang Nguyen (Jason)"
    bracketed = re.findall(r"\(([^)]*)\)", full)
    first, last = re.sub(r"\([^)]*\)", " ", first), re.sub(r"\([^)]*\)", " ", last)
    toks = [t for t in re.split(r"[^a-z0-9.]+", name) if t.strip(".")]
    firsts = [f for f in re.split(r"[^a-z0-9]+", " ".join([first] + bracketed)) if f]
    lasts = [l for l in re.split(r"[^a-z0-9]+", last) if l]
    f_hits = [t for t in toks for f in firsts if _first_alike(t, f)]
    l_ok = any(_last_alike(t, l) for t in toks for l in lasts)
    if f_hits and l_ok:
        return "same"
    # no first name given -- the surname alone, maybe twice or beside a dash
    # ("bichon bichon", "jaffa -"): the surname is all there is to check
    if l_ok and len(set(t.strip(".") for t in toks)) == 1:
        return "surname only"
    # an initial alone ("t statman") is too little to call a different surname a married
    # name -- but a short first name spelled out in full is a first name ("ju" / Ju)
    if any(len(t.replace(".", "")) > 2 or t in firsts for t in f_hits):
        return "surname differs"
    return "first name differs" if l_ok else "nothing alike"


def load_confirmed():
    """(scraped name, wscid) -> "same person" / "different people", from Todd's
    confirmed list -- created empty, with its header, the first time."""
    if not os.path.exists(CONFIRMED_PATH):
        with open(CONFIRMED_PATH, "w", encoding="utf-8", newline="") as f:
            f.write(",".join(CONFIRMED_COLUMNS) + "\n")
        return {}
    import csv
    out = {}
    with open(CONFIRMED_PATH, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            decision = (r.get("decision") or "").strip().lower()
            if r.get("scraped_name") and r.get("wscid") and decision in ("same person", "different people"):
                out[(norm_name(r["scraped_name"]), r["wscid"].strip())] = decision
    return out


def classify_conflict(name, candidates, dancers, n_placements, appearances):
    """(conflict_type, likely_duplicate_registration) for a contested name
    (DECISIONS.md [109]):
      - "id belongs to someone else": some candidate's WSDC name isn't this
        name (ratio < 0.85) or isn't in WSDC's registry at all -- a mistyped
        or misattributed id (e.g. 16952, Minttu Raudasoja, for "anthony
        lipscomb"; 2147483647, a software overflow). Left unresolved.
      - "different people, same name": every candidate carries this name,
        and two of them placed in the SAME role at the same event, so they
        are two people (the two Anastasia Andreevas). normalize_sources.py
        gives such rows a wscid when the row itself says which.
      - "possible duplicate registration": every candidate carries this
        name and none ever placed in the same role at one event -- one
        dancer registered twice (Jelena Breuer: a leader id and a follower
        id, both at D-Town Swing 2023) or two people who never met. Todd
        asked only to highlight these; the hint says why."""
    names = [dancers.get(w) for w in candidates]
    if not all(name_matches(name, n) for n in names):
        return "id belongs to someone else", ""
    for i, a in enumerate(candidates):
        for b in candidates[i + 1:]:
            if appearances.get(a, set()) & appearances.get(b, set()):
                return "different people, same name", ""
    return "possible duplicate registration", "%s WSDC name on %s; never placed in the same role at one event" % (
        "same" if len(set(names)) == 1 and names[0] == name else "near-identical",
        ", ".join("%s (%d placement%s)" % (w, n_placements.get(w, 0), "" if n_placements.get(w, 0) == 1 else "s")
                  for w in candidates))


def build_wsdc_slot_index():
    """(event_id, event_date) -> {(level, role, place): set(wscid)} --
    numeric `result` rows only; 'F' (finalist, no recorded rank) carries no
    placement to triangulate against. West Coast Swing only --
    wsdc_placements.csv also carries a small number of Lindy results, which
    would otherwise sit in the very same (division_abbr, role, place) slot
    space and could triangulate a scraped WCS name onto the wrong wscid."""
    index = defaultdict(lambda: defaultdict(set))
    for r in catalog.load("wsdc_placements"):
        if r["dance_style"] != "West Coast Swing" or not (r["result"] or "").isdigit():
            continue
        key = (r["event_id"], r["event_date"])
        slot = (r["division_abbr"], r["role"], int(r["result"]))
        index[key][slot].add(r["wscid"])
    return index


def one_edit(a, b):
    """True when two strings are at most one edit apart: a letter added,
    dropped, changed, or two neighbours swapped (Damerau-Levenshtein <= 1)."""
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        d = [i for i in range(len(a)) if a[i] != b[i]]
        return len(d) == 1 or (len(d) == 2 and d[1] == d[0] + 1 and a[d[0]] == b[d[1]] and a[d[1]] == b[d[0]])
    if len(a) > len(b):
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return a[i:] == b[i + 1:]


def spelling_variants(unresolved, dancers, name_parts, name_years, name_comps, comp_names, confirmed):
    """{name: (wscid, None)} for an unresolved name that is a one-letter
    misspelling of exactly one WSDC registration, or {name: (wscid, why)} when
    such a match was held back (DECISIONS.md [140]). "melodie palletta" for
    Melodie Paletta (Global Grand Prix WCS 2025): no printed id, no WSDC record
    to triangulate, and plain name matching needs the exact name. Held back
    when: the surname is under 3 letters ("lina h"); the name is also, by
    nickname, initial or middle name, another registration's ("david kahn" is
    one letter from David Hahn but is Dave Kahn) -- the guard that took the
    rule from 433 of 438 to 321 of 321 right on names evidence had already
    resolved; both names appear in one competition round; or the name's years
    miss the dancer's WSDC placement years by more than 2."""
    by_name, by_len, by_last = defaultdict(set), defaultdict(list), defaultdict(set)
    for w, n in dancers.items():
        by_name[n].add(w)
    for n in by_name:
        by_len[len(n)].append(n)
    for w, (_, last) in name_parts.items():
        for t in (last or "").split():
            by_last[t[:3]].add(w)
    years = defaultdict(set)
    for p in catalog.load("wsdc_placements"):
        years[p["wscid"]].add(p["event_date"].year)
    out = {}
    for n in unresolved:
        toks = n.split()
        if len(toks) < 2 or n in by_name:
            continue
        hits = {m for size in (len(n) - 1, len(n), len(n) + 1) for m in by_len.get(size, ())
                if m[:1] == n[:1] and one_edit(n, m)}
        ids = set().union(*(by_name[m] for m in hits)) if hits else set()
        if len(ids) != 1:
            continue
        w = next(iter(ids))
        others = {x for t in toks for x in by_last.get(t[:3], ())} - {w}
        ny, wy = name_years.get(n, set()), years.get(w, set())
        why = None
        if confirmed.get((n, w)) == "different people":
            why = "confirmed different people"
        elif confirmed.get((n, w)) == "same person":
            why = None
        elif len(toks[-1].strip(".")) < 3:
            why = "surname too short to judge"
        elif any(name_relation(n, *name_parts[x]) == "same" for x in others if x in name_parts):
            why = "also another registration's name"
        elif any(m in comp_names[c] for c in name_comps.get(n, ()) for m in hits):
            why = "both names in one competition"
        elif ny and wy and not any(min(wy) - 2 <= y <= max(wy) + 2 for y in ny):
            why = "years don't overlap the dancer's WSDC years"
        out[n] = (w, why)
    return out


def build_wsdc_finalists():
    """(event_id, event_date) -> {(level, role): {wscid: result}} -- every West
    Coast Swing finalist WSDC records, its 'F' (unranked) finalists too, for
    loose_end_votes()."""
    index = defaultdict(lambda: defaultdict(dict))
    for r in catalog.load("wsdc_placements"):
        if r["dance_style"] == "West Coast Swing" and r["result"]:
            index[(r["event_id"], r["event_date"])][(r["division_abbr"], r["role"])][r["wscid"]] = r["result"]
    return index


# The name relations a loose-end match may vote with -- the same names the
# printed-id / triangulation name check keeps (DECISIONS.md [127]). A loose end
# whose names relate less closely is still merged for that final row alone, by
# merge_wsdc.merge_loose_ends() (DECISIONS.md [129]).
LOOSE_END_VOTE_RELATIONS = ("same", "surname differs", "surname only")


def loose_end_votes(finals, finalists, votes, name_parts, confirmed, comp_names, name_comps):
    """[(name, wscid, note, event)]: the "only one issue" rule (DECISIONS.md
    [129]). In one scraped final matched to a WSDC edition (level, role), when
    exactly ONE scraped name is still unresolved and exactly ONE of WSDC's
    finalists there is claimed by no scraped name in that final (either role),
    they are one dancer -- provided the places fit (the same, or WSDC's 'F' with
    the scraped place below every place WSDC ranked), the partners don't
    disagree where both are known, no resolved name in that role that WSDC
    doesn't place could be this finalist's (a name not "nothing alike" -- two
    loose ends, e.g. [126]'s couple listed the other way round), and the
    names are alike (LOOSE_END_VOTE_RELATIONS) or Todd confirmed them. Found at
    MADjam 2026: "karen schafer da silva", 8th, beside WSDC's Karen Silva 'F'
    (triangulation can't use an 'F'), and "lane mattox", 1st, beside WSDC's
    Carolin Mattox 1st -- the second only merged row by row, its first names
    differing."""
    out = []
    for (source, native_id), (wsdc_key, slots) in finals.items():
        by_final = finalists.get(wsdc_key)
        if not by_final:
            continue
        roles = defaultdict(lambda: defaultdict(list))  # level -> role -> [(name, place)]
        for level, role, place, name in slots:
            roles[level][role].append((name, place))
        for level, by_role in roles.items():
            in_final = {n for occupants in by_role.values() for n, _ in occupants}
            claimed = {w for n in in_final for w in votes.get(n, ())}
            for role, occupants in by_role.items():
                wsdc_here = by_final.get((level, role), {})
                names = [n for n, _ in occupants]
                if not wsdc_here or len(names) != len(set(names)):
                    continue  # a name twice in one role: a Pro-Am pro, or a page listing couples twice
                unplaced = [n for n in names if any(w not in wsdc_here for w in votes.get(n, ()))]
                loose_s = [(n, p) for n, p in occupants if n not in votes and n and not is_redacted(n)]
                loose_w = [w for w in wsdc_here if w not in claimed]
                if len(loose_s) != 1 or len(loose_w) != 1:
                    continue
                (name, place), w = loose_s[0], loose_w[0]
                if w not in name_parts or any(name_relation(n, *name_parts[w]) != "nothing alike" for n in unplaced):
                    continue  # a resolved name WSDC doesn't place here could be this record's -- two loose ends
                result = wsdc_here[w]
                ranked = [int(x) for x in wsdc_here.values() if x.isdigit()]
                if not (result.isdigit() and int(result) == place
                        or result == "F" and (not ranked or place > max(ranked))):
                    continue
                opp = {"leader": "follower", "follower": "leader"}.get(role)
                s_partner = [n for n, p in by_role.get(opp, []) if p == place]
                s_partner_ids = set(votes.get(s_partner[0], ())) if len(s_partner) == 1 else set()
                w_partner = {x for x, res in by_final.get((level, opp), {}).items() if res == result} \
                    if result.isdigit() else set()
                if len(s_partner_ids) == 1 and len(w_partner) == 1 and s_partner_ids != w_partner:
                    continue
                decision = confirmed.get((name, w))
                relation = name_relation(name, *name_parts[w]) if w in name_parts else "not a WSDC id"
                shared = any(b != name and name_relation(b, *name_parts[w]) == "same"
                             for c in name_comps.get(name, ()) for b in comp_names[c]) if w in name_parts else True
                if decision == "same person" or (
                        decision != "different people" and relation in LOOSE_END_VOTE_RELATIONS and not shared):
                    out.append((name, w, "%s/%s loose end %s" % (source, native_id, (level, role, place)),
                                (source, native_id)))
    return out


def load_crosswalk():
    """(source, native_event_id) -> (wsdc_event_id, wsdc_event_date)"""
    out = {}
    for r in catalog.load("event_crosswalk"):
        out[(r["source"], r["native_event_id"])] = (
            r["matched_wsdc_event_id"], r["matched_wsdc_event_date"])
    return out


def sd_division_root(division):
    """sd_clean.py's division_root(): the division without its round word,
    so a prelim/semi page groups with its own final."""
    return re.sub(r"\s*(prelim|semi|quarter|final)s?\s*$", "", division, flags=re.I).strip()


def fix_sd_couple_order(rows, crosswalk=None, wsdc_slots=None):
    """Put scoring.dance's follower-first finals back in leader-first order,
    in place; returns the (event, division root) contests it fixed.

    scoring.dance lists a final's couples leader first -- except some
    contests that list EVERY couple follower first (23 found: mostly
    All-Stars finals, e.g. Westie Pink City 2024, SaunaSwing 2025). The
    page says nothing; the evidence is the ids it prints beside each name:
    where WSDC's placement for that final's leader slot holds the
    SECOND printed id and its follower slot the FIRST, the couple is
    reversed. A contest with at least one such couple and none the right
    way round is reversed as a whole (never mixed, checked across the
    corpus). Fixed for every round of it: final rows get their two names
    (and printed ids) swapped back; prelim/semi rows get leader<->follower
    swapped, because sd_clean.py's resolve_roles() labels each of those
    tables by matching it against the final, and so inherited the
    reversal. DECISIONS.md [97]."""
    if crosswalk is None:
        crosswalk = load_crosswalk()
    if wsdc_slots is None:
        wsdc_slots = build_wsdc_slot_index()
    verdicts = defaultdict(Counter)
    for row in rows:
        native_id = sd_native_id(row.get("source_url", "") or "")
        wsdc_key = crosswalk.get(("scoringdance", native_id))
        slot_map = wsdc_slots.get(wsdc_key) if wsdc_key else None
        ids = row.get("wsdc_ids") or []
        slots = sd_final_slots(row)
        if not slot_map or len(slots) != 2 or len(ids) != 2 or not all(ids):
            continue
        level, _, place, _ = slots[0]
        lead, follow = slot_map.get((level, "leader", place)), slot_map.get((level, "follower", place))
        if not lead or not follow or len(lead) != 1 or len(follow) != 1:
            continue
        key = (row["event"], sd_division_root(row["division"]))
        if ids[0] in lead and ids[1] in follow:
            verdicts[key]["leader_first"] += 1
        elif ids[0] in follow and ids[1] in lead:
            verdicts[key]["follower_first"] += 1
    reversed_contests = {k for k, c in verdicts.items() if c["follower_first"] and not c["leader_first"]}
    for row in rows:
        if (row["event"], sd_division_root(row["division"])) not in reversed_contests:
            continue
        parts = re.split(r"\s+and\s+", row["competitors"] or "", maxsplit=1, flags=re.I)
        if len(parts) == 2:
            row["competitors"] = "%s and %s" % (parts[1], parts[0])
            ids = row.get("wsdc_ids") or []
            row["wsdc_ids"] = list(reversed(ids)) if len(ids) == 2 else []
        elif row.get("role") in ("leader", "follower"):
            row["role"] = "follower" if row["role"] == "leader" else "leader"
    return reversed_contests


def contradicted_sd_ids(rows, crosswalk, wsdc_slots):
    """{(native_id, name, printed wscid): the WSDC dancer in that slot}: scoring.dance printed ids that
    WSDC's own placement record contradicts -- in some final at that event,
    the slot this name occupies is held by exactly one WSDC dancer, it's
    not the printed one, and WSDC doesn't place the printed id at that
    level and place in the OTHER role either. That last check matters:
    scoring.dance sometimes lists a final's couple follower-first, so the
    leader-first split puts each name in the other's slot while the printed
    ids are right (136 of the first 177 "contradictions" were exactly
    that). The id is per registration, so one contradiction discredits it
    on every row of that name at that event."""
    out = {}
    for row in rows:
        native_id = sd_native_id(row.get("source_url", "") or "")
        wsdc_key = crosswalk.get(("scoringdance", native_id))
        slot_map = wsdc_slots.get(wsdc_key) if wsdc_key else None
        if not slot_map:
            continue
        couple = split_couple(row["competitors"])
        names = couple if couple else [norm_name(row["competitors"])]
        printed = {n: w for n, w in zip(names, row.get("wsdc_ids") or []) if w}
        for level, role, place, name in sd_final_slots(row):
            wscids = slot_map.get((level, role, place))
            either_role = (slot_map.get((level, "leader", place), set())
                           | slot_map.get((level, "follower", place), set()))
            if (printed.get(name) and wscids and len(wscids) == 1
                    and printed[name] not in either_role):
                out[(native_id, name, printed[name])] = next(iter(wscids))
    return out


def main():
    print("refreshing the nickname list...", flush=True)
    refresh_nicknames()
    print("building WSDC dancer list + placement slot index...", flush=True)
    dancers = build_wsdc_dancers()
    dancer_names = {v: k for k, v in dancers.items()}  # last-writer wins; fine for method 3 only
    wsdc_slots = build_wsdc_slot_index()
    wsdc_finalists = build_wsdc_finalists()
    crosswalk = load_crosswalk()
    print("  %d dancers, %d WSDC editions with a slot index, %d crosswalked instances"
          % (len(dancers), len(wsdc_slots), len(crosswalk)), flush=True)

    votes = defaultdict(Counter)     # norm_name -> Counter(wscid -> n_votes)
    methods = defaultdict(Counter)   # norm_name -> Counter(method -> n_votes)
    evidence = defaultdict(list)     # norm_name -> [str, ...] (first few, for the report)

    cast = defaultdict(list)         # (norm_name, wscid) -> [(method, note), ...]
    display_names = build_wsdc_display_names()
    counted = set()                  # (norm_name, wscid, event) already voted
    name_comps = defaultdict(set)    # norm_name -> {(source, native_id, division, round)}: where each name appears
    comp_names = defaultdict(set)    # (source, native_id, division, round) -> {norm_name}
    name_years = defaultdict(set)    # norm_name -> {year}
    finals = {}                      # (source, native_id) -> (wsdc_key, [(level, role, place, name)]), for loose_end_votes()

    ledger = []                      # every vote, for identity_votes (DECISIONS.md [133])
    dropped = {}                     # (norm_name, wscid) -> why the name check dropped it

    def record(name, wscid, method, note, event):
        # one vote per name, dancer and EVENT (DECISIONS.md [127]): a printed id on
        # every row of one event is one organizer's entry, not many confirmations
        if not name or not wscid or is_redacted(name) or (name, wscid, event) in counted:
            return
        counted.add((name, wscid, event))
        ledger.append({"scraped_name": name, "wscid": wscid, "method": method,
                       "source": event[0], "native_id": event[1], "note": note})
        votes[name][wscid] += 1
        methods[name][method] += 1
        cast[(name, wscid)].append((method, note))
        if len(evidence[name]) < 5:
            evidence[name].append(note)

    for source, dataset in RESULTS.items():
        rows = drop_censored(source, catalog.load(dataset))
        print("%s: %d rows" % (source, len(rows)), flush=True)
        native_id_fn = NATIVE_ID_FN[source]
        final_slots_fn = FINAL_SLOTS_FN[source]
        for row in rows:
            native_id = native_id_fn(row.get("source_url", "") or "")
            couple = split_couple(row.get("competitors") or "")
            year = str(row.get("event_date") or row.get("event_year") or "")[:4]
            comp = (source, native_id, row.get("division"), row.get("round"))
            # a danceconvention row only the round's scoresheet has can be a page dancer
            # under another name (a changed surname the build couldn't pair), so it
            # isn't evidence that two names are two people ([149])
            sheet_only = "scoresheet only" in (row.get("origin") or "")
            for name in (couple if couple else [norm_name(row.get("competitors") or "")]):
                if name and not is_redacted(name):
                    if not sheet_only:
                        name_comps[name].add(comp)
                        comp_names[comp].add(name)
                    if year.isdigit():
                        name_years[name].add(int(year))

        # method 1: scoring.dance's already-published ids, every row
        if source == "scoringdance":
            fixed = fix_sd_couple_order(rows, crosswalk, wsdc_slots)
            print("  scoring.dance follower-first contests put back in leader-first order: %d" % len(fixed), flush=True)
            contradicted = contradicted_sd_ids(rows, crosswalk, wsdc_slots)
            print("  scoring.dance printed ids contradicted by WSDC's own placements (dropped at that event): %d"
                  % len(contradicted), flush=True)
            for row in rows:
                native_id = native_id_fn(row.get("source_url", "") or "")
                ids = row.get("wsdc_ids") or []  # positional: [leader id, follower id]
                couple = split_couple(row["competitors"])
                names = couple if couple else [norm_name(row["competitors"])]
                for name, wid in zip(names, ids):
                    if wid and (native_id, name, wid) not in contradicted:
                        record(name, wid, "scraped_id", "%s/%s printed id" % (source, native_id), (source, native_id))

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
            slots = []
            for row in event_rows:
                for level, role, place, name in final_slots_fn(row):
                    scraped_slot_occupants[(level, role, place)].add(name)
                    slots.append((level, role, place, name))
            finals[(source, native_id)] = (wsdc_key, slots)
            for slot, names in scraped_slot_occupants.items():
                wscids = wsdc_slot_map.get(slot)
                if not wscids or len(names) != 1 or len(wscids) != 1:
                    continue
                name = next(iter(names))
                wscid = next(iter(wscids))
                record(name, wscid, "placement_triangulation",
                       "%s/%s slot %s" % (source, native_id, slot), (source, native_id))

    # Name check on every printed-id / triangulation vote (DECISIONS.md [126]/[127]).
    # Kept: the names are alike, or only the surname differs (a married name). Dropped
    # unless Todd confirmed them the same person: a different first name with the same
    # surname (often a partner or relative), names with nothing alike, and any name
    # listed in the same competition round as that dancer under their own name -- two
    # people (one person can be listed under two names at one event, in different
    # divisions -- Alyssa Glanville/McKeever -- but not twice in one round). Todd's
    # "different people" always drops. Dropped before method 3, so the name can still
    # match a WSDC dancer of exactly that name. Every vote that isn't "same" is listed.
    NICKNAMES.update(load_nicknames())
    name_parts = build_wsdc_name_parts()
    confirmed = load_confirmed()
    review = []
    event_methods = defaultdict(lambda: defaultdict(set))  # (name, wscid) -> event -> {method}
    for v in ledger:
        event_methods[(v["scraped_name"], v["wscid"])][(v["source"], v["native_id"])].add(v["method"])

    both = {"scraped_id", "placement_triangulation"}

    def alias_backed(name, w, relation):
        """A name unlike the WSDC dancer's is their alias when independent events
        back it (DECISIONS.md [135]): 2+ events, or one where the printed id and
        WSDC's own placement in that slot both name them -- one triangulation vote
        alone is how [126]'s couple listed the other way round got through. A name
        with nothing alike needs 3+ events or both kinds of evidence: "jason abner"
        -> Hana Titania had 2 events, both triangulation, a couple reversed twice."""
        events = event_methods[(name, w)]
        kinds = set().union(*events.values()) if events else set()
        if relation == "nothing alike":
            return len(events) >= 3 or (len(events) >= 2 and both <= kinds) or any(both <= m for m in events.values())
        return len(events) >= 2 or any(both <= m for m in events.values())
    for name in list(votes):
        for w, n in list(votes[name].items()):
            # an id WSDC's registry doesn't have is a typo (an organizer's "135775" for
            # 13575, "38137394") -- none of the 12 seen has a single WSDC placement
            relation = name_relation(name, *name_parts[w]) if w in name_parts else "not a WSDC id"
            decision = confirmed.get((name, w))
            if relation == "same" and decision != "different people":
                continue
            own = dancers.get(w)
            shared = [c for c in name_comps.get(name, ()) if w in name_parts and any(
                b != name and name_relation(b, *name_parts[w]) == "same" for b in comp_names[c])]
            if decision == "same person":
                outcome = "kept: confirmed same person"
            elif decision == "different people":
                outcome = "dropped: confirmed different people"
            elif shared:
                outcome = "dropped: both names in one competition"
            elif relation in ("surname differs", "surname only"):
                outcome = "kept: %s" % relation
            elif relation == "not a WSDC id":
                outcome = "dropped: not a WSDC id"
            elif dancer_names.get(name) not in (None, w):
                outcome = "dropped: %s; the name is registered to %s" % (relation, dancer_names[name])
            elif alias_backed(name, w, relation):
                outcome = "kept: alias (%s)" % relation
            else:
                outcome = "dropped: %s; too little evidence" % relation
            a_years, b_years = name_years.get(name, set()), name_years.get(own, set())
            timeline = ""
            if a_years and b_years:
                timeline = "one after the other" if max(a_years) < min(b_years) or max(b_years) < min(a_years) \
                    else "overlapping"
            notes = cast[(name, w)]
            review.append({
                "scraped_name": name, "wscid": w, "wsdc_name": display_names.get(w) or own,
                "relation": relation, "outcome": outcome, "n_events": n,
                "methods": ", ".join(sorted({m for m, _ in notes})),
                "scraped_name_years": "%d-%d" % (min(a_years), max(a_years)) if a_years else "",
                "wsdc_name_years": "%d-%d" % (min(b_years), max(b_years)) if b_years else "",
                "timeline": timeline,
                "competitions_with_both": len(shared),
                "evidence": " | ".join(note for _, note in notes[:5])})
            if outcome.startswith("kept"):
                continue
            dropped[(name, w)] = outcome
            del votes[name][w]
            for m, note in notes:
                methods[name][m] -= 1
                if note in evidence[name]:
                    evidence[name].remove(note)
            methods[name] += Counter()  # drop zero counts
        if not votes[name]:
            del votes[name], methods[name], evidence[name]
    print("name check on votes: %s" % dict(Counter(re.sub(r" registered to \d+", " registered to another dancer",
                                                             r["outcome"]) for r in review)), flush=True)

    # method 3: plain name match for anything still unresolved
    resolved_names = set(votes)
    for source, dataset in RESULTS.items():
        rows = drop_censored(source, catalog.load(dataset))
        for row in rows:
            competitors = row.get("competitors") or ""
            couple = split_couple(competitors)
            names = couple if couple else [norm_name(competitors)]
            for name in names:
                if name and name not in resolved_names and name in dancer_names:
                    record(name, dancer_names[name], "name_match", "%s exact name" % source, (source, "name_match"))

    # method 3b: a one-letter misspelling of exactly one registration (DECISIONS.md [140])
    variants = spelling_variants([n for n in name_comps if n not in votes and not is_redacted(n)],
                                 dancers, name_parts, name_years, name_comps, comp_names, confirmed)
    for name, (w, why) in variants.items():
        events = {(c[0], c[1]) for c in name_comps.get(name, ())}
        if why is None:
            record(name, w, "spelling_variant", "one letter from %s's registered name" % (display_names.get(w) or w),
                   ("spelling_variant", "spelling_variant"))
            continue
        for event in events:  # held back: listed on each of the name's events, never a vote
            ledger.append({"scraped_name": name, "wscid": w, "method": "spelling_variant",
                           "source": event[0], "native_id": event[1],
                           "note": "one letter from %s's registered name" % (display_names.get(w) or w)})
        dropped[(name, w)] = "dropped: %s" % why
    print("spelling variants: %d resolved, %d held back"
          % (sum(1 for w, why in variants.values() if why is None), sum(1 for w, why in variants.values() if why)),
          flush=True)

    # method 4: the one loose end left on each side of a final (DECISIONS.md [129])
    loose = loose_end_votes(finals, wsdc_finalists, votes, name_parts, confirmed, comp_names, name_comps)
    for name, w, note, event in loose:
        record(name, w, "loose_end", note, event)
    for (name, w), notes in cast.items():
        if not any(m == "loose_end" for m, _ in notes):
            continue
        relation = name_relation(name, *name_parts[w])
        if relation != "same":
            review.append({
                "scraped_name": name, "wscid": w, "wsdc_name": display_names.get(w) or dancers.get(w),
                "relation": relation, "outcome": "kept: %s" % (
                    "confirmed same person" if confirmed.get((name, w)) == "same person" else relation),
                "n_events": votes[name][w], "methods": "loose_end",
                "scraped_name_years": "", "wsdc_name_years": "", "timeline": "", "competitions_with_both": 0,
                "evidence": " | ".join(note for _, note in notes[:5])})
    print("loose-end votes (one unresolved name beside one unclaimed WSDC finalist): %d for %d names"
          % (len(loose), len({n for n, _, _, _ in loose})), flush=True)

    # method 5: a name Todd confirmed is a dancer, where no evidence above named anyone --
    # a changed surname too far from the registered one to match ([162])
    n_confirmed = 0
    for (name, w), decision in sorted(confirmed.items()):
        if decision == "same person" and name not in votes and name in name_comps and w in dancers:
            record(name, w, "confirmed", "confirmed the same person as %s" % (display_names.get(w) or w),
                   ("confirmed", "confirmed"))
            n_confirmed += 1
    print("confirmed names with no other evidence: %d" % n_confirmed, flush=True)

    aliases_out, conflicts_out = [], []
    placements = catalog.load("wsdc_placements")
    n_placements = Counter(p["wscid"] for p in placements)
    appearances = defaultdict(set)  # wscid -> {(event_id, event_date, role)}
    for p in placements:
        appearances[p["wscid"]].add((p["event_id"], p["event_date"], p["role"]))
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
        elif len([w for w in wscid_votes if name_matches(name, dancers.get(w))]) == 1:
            # Exactly one candidate's WSDC name is this name; every other
            # candidate is someone else's id or an unregistered one -- a
            # mistyped or misattributed printed id ("pj turner": 4152 PJ
            # Turner vs 1982, not in WSDC's registry). Resolved to the one
            # whose name matches, the others kept in evidence (Todd,
            # DECISIONS.md [110]).
            keep = next(w for w in wscid_votes if name_matches(name, dancers.get(w)))
            aliases_out.append({
                "scraped_name": name, "wscid": keep,
                "method": "name_verified", "n_votes": total,
                "evidence": "%d/%d votes; WSDC name matches %s; dropped: %s | %s" % (
                    wscid_votes[keep], total, keep,
                    ", ".join("%s (%s):%d" % (w, display_names.get(w) or "not in WSDC registry", n)
                              for w, n in wscid_votes.most_common() if w != keep),
                    " | ".join(evidence[name])),
            })
        else:
            conflicts_out.append({
                "scraped_name": name,
                "n_votes": total,  # every contested record, all candidates together
                # e.g. "7758 (Jamie Singley):8 | 7762 (Jean Paul Marchand):6"
                "wscid_votes": " | ".join("%s (%s):%d" % (w, display_names.get(w) or "not in WSDC registry", n)
                                          for w, n in wscid_votes.most_common()),
                "evidence": " | ".join(evidence[name]),
                "candidate_wscids": [w for w, _ in wscid_votes.most_common()],
            })
            conflicts_out[-1]["conflict_type"], conflicts_out[-1]["likely_duplicate_registration"] = \
                classify_conflict(name, conflicts_out[-1]["candidate_wscids"], dancers, n_placements, appearances)

    catalog.save("dancer_aliases", sorted(aliases_out, key=lambda r: r["scraped_name"]))
    # most contested first, so the conflicts touching the most records are
    # reviewed first (Todd's request)
    catalog.save("dancer_aliases_conflicts", sorted(conflicts_out, key=lambda r: (-r["n_votes"], r["scraped_name"])))

    # every vote and what became of it -- normalize_sources.py attaches a row's own
    # event's votes to its identity_info, so a dropped or outvoted id stays visible
    chosen = {a["scraped_name"]: a["wscid"] for a in aliases_out}
    contested = {c["scraped_name"] for c in conflicts_out}
    for v in ledger:
        key = (v["scraped_name"], v["wscid"])
        v["outcome"] = (dropped[key] if key in dropped else
                        "contested" if v["scraped_name"] in contested else
                        "kept" if chosen.get(v["scraped_name"]) == v["wscid"] else "outvoted")
    catalog.save("identity_votes", ledger)

    # every name a WSDC dancer is listed under that isn't plainly their own, and
    # whether it's in use (DECISIONS.md [135])
    aliases_table = []
    for r in review:
        name, w = r["scraped_name"], r["wscid"]
        events = event_methods[(name, w)]
        years = sorted(name_years.get(name, ()))
        status = (r["outcome"].replace("dropped", "rejected", 1) if r["outcome"].startswith("dropped") else
                  "alias" if chosen.get(name) == w else
                  "lost tie-break: contested" if name in contested else
                  "lost tie-break: resolves to %s" % chosen.get(name, "?"))
        aliases_table.append({
            "wscid": w, "wsdc_name": r["wsdc_name"], "alias": name, "relation": r["relation"],
            "n_events": len(events),
            "n_wsdc_backed": sum(1 for m in events.values() if "placement_triangulation" in m),
            "n_printed": sum(1 for m in events.values() if "scraped_id" in m),
            "first_year": years[0] if years else None, "last_year": years[-1] if years else None,
            "status": status, "evidence": r["evidence"]})
    catalog.save("wsdc_aliases", sorted(aliases_table, key=lambda a: (a["status"] != "alias", a["wscid"], a["alias"])))
    print("wsdc_aliases: %s" % dict(Counter(a["status"].split(":")[0] for a in aliases_table)), flush=True)
    print("identity votes: %s" % dict(Counter(v["outcome"].split(":")[0] for v in ledger)), flush=True)

    print("resolved: %d distinct names (%d by supermajority, %d name-verified), conflicts: %d"
          % (len(aliases_out), n_supermajority, sum(a["method"] == "name_verified" for a in aliases_out),
             len(conflicts_out)))
    print("wrote %s and %s" % (OUT, CONFLICTS_OUT))


if __name__ == "__main__":
    main()
