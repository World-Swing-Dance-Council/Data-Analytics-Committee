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
import datetime
import json
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))  # the repo root: config.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))  # Data Modelling: catalog.py
import config  # noqa: E402
import catalog  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "crosswalks"))
from dancer_identity import (  # noqa: E402
    level_for, drop_censored, extract_role, split_couple, norm_name, is_redacted, NATIVE_ID_FN, clean_name)
from event_crosswalk import HIGH_CONFIDENCE_RECALL, date_window_ok  # noqa: E402
from dancer_identity import (  # noqa: E402
    NICKNAMES, load_nicknames, load_confirmed, build_wsdc_name_parts, name_relation, names_alike,
    fix_sd_couple_order, eepro_round, contradicted_sd_ids, build_wsdc_slot_index, sd_division_root,
    build_wsdc_dancers, build_wsdc_display_names, name_matches, load_crosswalk as load_identity_crosswalk)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import identity_info as II  # noqa: E402

# source -> its catalog dataset of cleaned results
RESULTS = {
    "eepro": "eepro_results",
    "danceconvention": "dc_results",
    "scoringdance": "sd_results",
    "worlddanceregistry": "wdr_results",
}
OUT = catalog.path("normalized_results")


def slugify(name):
    ascii_only = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "_", ascii_only.lower()).strip("_") or "unknown"


def load_crosswalk():
    """(source, native_event_id) -> (wsdc_event_id, wsdc_event_date) or None"""
    out = {}
    for r in catalog.load("event_crosswalk"):
        out[(r["source"], r["native_event_id"])] = (
            r["matched_wsdc_event_id"], r["matched_wsdc_event_date"])
    return out


def load_aliases():
    return {r["scraped_name"]: r["wscid"] for r in catalog.load("dancer_aliases")}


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
    """prelim / quarter / semi / final from a division or round label.
    Competitions name rounds counting back from the final: the first
    round is always "prelims", and "quarters"/"semis" only appear when the
    field is big enough to need them (DECISIONS.md [77]). "quarter" and
    "semi" are checked BEFORE "final" so a "Quarter Final"/"Semi Final"
    label is never mistaken for the final itself."""
    if re.search(r"\bquarter", text, re.I):
        return "quarter"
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


PRO_AM_RE = re.compile(r"\bpro[\s-]?am\b", re.I)
HI_LO_RE = re.compile(r"\bhi[\s-]?low?\b", re.I)
# The amateur's role in a Pro-Am division name: "AM Leader", "Am F", "(AmL)"
# (checked first -- "AM Leader PRO Follower" names both roles), then a
# shorthand "F"/"L"/"lowF"/"[f]"/a trailing "f" (scoring.dance,
# danceconvention), then a
# lone "lead"/"follow" word ("Novice Am Followers", "| follows").
AM_ROLE_RE = re.compile(r"\bam\s*-?\s*(lead|follow|l\b|f\b)", re.I)
SHORT_ROLE_RE = re.compile(r"\b(?:low)?([FL])\b|\[([fl])\]|\s([fl])$")
ROLE_WORD_RE = re.compile(r"\b(lead|follow)", re.I)
OPPOSITE = {"leader": "follower", "follower": "leader"}

# Filled by main() before any rows are built (DECISIONS.md [90]):
KNOWN_PROS = {}    # norm_name -> the role that pro dances in Pro-Am
ROLE_HISTORY = {}  # wscid -> the role they hold most WSDC placements in
STRONG_ROLE = {}   # wscid -> that role, when it's >= 3/4 of 3+ placements
ALIASES = {}


def proam_am_role(division):
    """The amateur's role as a Pro-Am division names it, or None."""
    m = AM_ROLE_RE.search(division)
    if m:
        return "leader" if m.group(1).lower().startswith("l") else "follower"
    m = SHORT_ROLE_RE.search(division)
    if m:
        return "leader" if next(g for g in m.groups() if g).lower() == "l" else "follower"
    words = {w.lower() for w in ROLE_WORD_RE.findall(division)}
    if len(words) == 1:
        return "leader" if words.pop() == "lead" else "follower"
    return None


def proam_pair(source, division, couple, order_known=False, am_pos=None):
    """(amateur, pro, amateur's role) for a Pro-Am couple. Both get a row,
    tagged `proam_side` (DECISIONS.md [94]; [89]/[90] kept the amateur only).
    Role named in the division: eepro, scoring.dance and worlddanceregistry
    list the amateur first; danceconvention lists the LEADER first, so its
    amateur is whichever side the named role is. A scoring.dance contest
    whose own couples show which side its amateurs are on (am_pos, [161])
    starts every couple from that side; a couple's own evidence (a known pro,
    both WSDC role histories) still turns it. No role named: the
    partner on KNOWN_PROS is the pro, and the amateur dances the other
    role. Neither or both known: eepro/scoring.dance/WDR take the first
    name as the amateur, role from their WSDC history (else blank);
    danceconvention returns None -- order says nothing there, so the
    caller keeps both rows as a plain couple.
    order_known: the page itself labels the amateur (WDR's "Am"/"Pro"
    columns, DECISIONS.md [93]) -- the first name is the amateur, except
    that a known pro labelled "Am" next to a "Pro" who isn't one swaps
    (WDR routines sometimes put the pro in the Am column, [95]); the role
    is still worked out."""
    a, b = couple
    am_role = proam_am_role(division)
    if order_known:
        if KNOWN_PROS.get(norm_name(a)) and not KNOWN_PROS.get(norm_name(b)):
            a, b = b, a
        if not am_role:
            b_pro = KNOWN_PROS.get(norm_name(b))
            am_role = OPPOSITE[b_pro] if b_pro else ROLE_HISTORY.get(resolve_identity(a, ALIASES))
        return a, b, am_role
    if am_role:
        if am_pos is not None:  # the side the contest's couples show ([161])
            am, pro = (a, b) if am_pos == 0 else (b, a)
        else:
            am, pro = (b, a) if source == "danceconvention" and am_role == "follower" else (a, b)
        # some scoring.dance events list the leader first, pro or not: a
        # known pro in the amateur's slot next to someone who isn't, or a
        # pair whose WSDC histories BOTH say they're the wrong way round
        # (amateur's slot usually dances the other role, partner usually
        # the named one), swaps. Both must agree, so an amateur leader who
        # usually follows, partnered with a pro who also follows, stays.
        if KNOWN_PROS.get(norm_name(am)) and not KNOWN_PROS.get(norm_name(pro)):
            am, pro = pro, am
        elif (STRONG_ROLE.get(resolve_identity(am, ALIASES)) == OPPOSITE[am_role]
              and STRONG_ROLE.get(resolve_identity(pro, ALIASES)) == am_role):
            am, pro = pro, am
        return am, pro, am_role
    a_pro, b_pro = KNOWN_PROS.get(norm_name(a)), KNOWN_PROS.get(norm_name(b))
    if b_pro and not a_pro:
        return a, b, OPPOSITE[b_pro]
    if a_pro and not b_pro:
        return b, a, OPPOSITE[a_pro]
    if source == "danceconvention":
        return None
    return a, b, ROLE_HISTORY.get(resolve_identity(a, ALIASES))


CHOICE_RE = re.compile(r"\bchoice\b", re.I)  # a "Masters Choice": the dancer brings a partner ([162])
CONTEST_AM_POS = {}  # scoring.dance Pro-Am contest -> the side (0/1) its couples list the amateur on ([161])


def sd_contest(row):
    """A scoring.dance contest: its event and its division without the round."""
    return (NATIVE_ID_FN["scoringdance"](row.get("source_url") or ""),
            " ".join(ROUND_WORD_RE.sub(" ", row.get("division") or "").lower().split()))


def load_contest_am_pos(sd_rows):
    """Which side of a scoring.dance Pro-Am contest's couples the amateur is on ([161]).
    Events differ -- Finnfest 2025 lists the leader first, Swing Creation Hamburg the
    amateur -- and the page labels neither, so each contest's final couples are the
    evidence: a dancer in 2+ of them is a pro (a pro partners several amateurs), and a
    pair whose strong WSDC role histories both fit one order. The majority of its
    couples sets the side for all of them; none, or a tie: the default rules."""
    couples = defaultdict(set)
    for r in sd_rows:
        division = r.get("division") or ""
        # the final only: an amateur dances prelim heats with several pros, so a
        # repeated name there is no pro; and a final naming one amateur role
        if (r.get("role") == "couple" and PRO_AM_RE.search(division) and proam_am_role(division)
                and round_bucket_from_text(division) == "final"):
            c = split_couple(r.get("competitors") or "")
            if c and not any(is_redacted(x) for x in c):
                couples[sd_contest(r)].add((norm_name(c[0]), norm_name(c[1]), proam_am_role(division)))
    out = {}
    for key, pairs in couples.items():
        seen = Counter(n for a, b, _ in pairs for n in {a, b})
        votes = Counter()
        for a, b, am_role in pairs:
            if seen[a] > 1 and seen[b] == 1:
                votes[1] += 1  # a partners several: a is the pro, the amateur second
            elif seen[b] > 1 and seen[a] == 1:
                votes[0] += 1
            else:
                ra, rb = STRONG_ROLE.get(resolve_identity(a, ALIASES)), STRONG_ROLE.get(resolve_identity(b, ALIASES))
                if ra == am_role and rb == OPPOSITE[am_role]:
                    votes[0] += 1
                elif rb == am_role and ra == OPPOSITE[am_role]:
                    votes[1] += 1
        if votes and (len(votes) == 1 or votes[0] != votes[1]):
            out[key] = votes.most_common(1)[0][0]
    return out


def proam_both(bucket, level, place, callback, am, pro, am_role):
    """The amateur's slot and the pro's (DECISIONS.md [94]), each tagged with
    its side; the pro dances the other role (blank if the amateur's is)."""
    return [(bucket, level, am_role, place, am, callback, partner_of(am, pro), "amateur"),
            (bucket, level, OPPOSITE.get(am_role), place, pro, callback, partner_of(pro, am), "pro")]


def proam_slots(source, division, couple, bucket, level, place, callback, order_known=False, am_pos=None):
    """Amateur and pro slots, or None to treat the entry as a plain couple."""
    pair = proam_pair(source, division, couple, order_known, am_pos)
    if not pair:
        return None
    am, pro, role = pair
    return proam_both(bucket, level, place, callback, am, pro, role)


def dc_proam_pair(row, couple):
    """(amateur, pro, amateur's role) straight from danceconvention's own
    Leaders/Followers header for a PROAM_* contest (dc_clean's
    `proam_amateur`, DECISIONS.md [92]), or None when it isn't there."""
    side = row.get("proam_amateur")
    if not couple or side not in OPPOSITE:
        return None
    am, pro = couple if side == "leader" else (couple[1], couple[0])
    return am, pro, side


def load_known_pros(rows_by_source):
    """Every pro from a Pro-Am contest that names the amateur's role, with
    the role they danced -- so contests that don't name one ("Pro-Am
    Routines") can still tell the pro from the amateur. Built fresh from
    the scraped data every run, not a hand-kept list."""
    roles = defaultdict(Counter)
    for source, rows in rows_by_source.items():
        for row in rows:
            division, competitors = row.get("division") or "", row.get("competitors")
            if source == "danceconvention" and row.get("proam_amateur") and competitors:
                pair = dc_proam_pair(row, split_couple(competitors))
                if pair and not is_redacted(pair[1]):
                    roles[norm_name(pair[1])][OPPOSITE[pair[2]]] += 1
                continue
            if not competitors or not PRO_AM_RE.search(division) or not proam_am_role(division):
                continue
            if source == "danceconvention" and row.get("role") != "couple":
                continue
            couple = split_couple(competitors)
            if not couple:
                continue
            _, pro, am_role = proam_pair(source, division, couple,
                                         order_known=bool(row.get("proam_labelled")),
                                         am_pos=CONTEST_AM_POS.get(sd_contest(row)) if source == "scoringdance" else None)
            if not is_redacted(pro):
                roles[norm_name(pro)][OPPOSITE[am_role]] += 1
    return {name: c.most_common(1)[0][0] for name, c in roles.items()}


def load_role_history(strong=False):
    """wscid -> the role holding most of their WSDC placements (ties: none);
    strong=True keeps only a role holding >= 3/4 of 3+ placements."""
    counts = defaultdict(Counter)
    for r in catalog.load("wsdc_placements"):
        counts[r["wscid"]][r["role"]] += 1
    if strong:
        return {w: c.most_common(1)[0][0] for w, c in counts.items()
                if sum(c.values()) >= 3 and c.most_common(1)[0][1] >= 0.75 * sum(c.values())}
    return {w: c.most_common(1)[0][0] for w, c in counts.items()
            if len(c) == 1 or c.most_common(2)[0][1] != c.most_common(2)[1][1]}


def eepro_slots(row):
    division = row["division"]
    bucket = eepro_round(division, row.get("source_url"))  # DECISIONS.md [108]
    place = row["place"]  # already an integer (or None) -- cast in 02_intermediate
    level = level_for("eepro", row)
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
    couple = split_couple(row["competitors"]) if row["competitors"] else None  # blank = redacted
    # A role in the division name usually means one dancer per entry, but
    # two contest types name a role AND list couples (DECISIONS.md [89]):
    #  - Hi-Low ("Jack & Jill Hi-Low (Adv AS Ch Leader)"): the role says
    #    which side is the higher level; both dance and compete, listed
    #    leader first like any eepro couple -- split as usual.
    #  - Pro-Am: amateur and pro rows, tagged by side -- see proam_pair().
    if couple and HI_LO_RE.search(division):
        return [(bucket, level, "leader", place, couple[0], callback, partner_of(couple[0], couple[1])),
                (bucket, level, "follower", place, couple[1], callback, partner_of(couple[1], couple[0]))]
    if not couple and row["competitors"] and PRO_AM_RE.search(division):
        # some eepro Pro-Am pages write "Amateur with Pro" (647 rows, DECISIONS.md [91])
        parts = re.split(r"\s+with\s+", row["competitors"], maxsplit=1, flags=re.I)
        couple = (norm_name(parts[0]), norm_name(parts[1])) if len(parts) == 2 else None
    if couple and PRO_AM_RE.search(division):
        slots = proam_slots("eepro", division, couple, bucket, level, place, callback)
        if slots:
            return slots
    if not couple and PRO_AM_RE.search(division):
        # a lone name in a Pro-Am contest: eepro prelims list amateurs only
        return [(bucket, level, role, place, row["competitors"], callback, None, "amateur")]
    if role:
        return [(bucket, level, role, place, row["competitors"], callback, None)]
    if couple:
        return [(bucket, level, "leader", place, couple[0], callback, partner_of(couple[0], couple[1])),
                (bucket, level, "follower", place, couple[1], callback, partner_of(couple[1], couple[0]))]
    return [(bucket, level, None, place, row["competitors"], callback, None)]


def dc_slots(row):
    round_ = row.get("round", "")
    bucket = {"final": "final", "semis": "semi", "quarters": "quarter"}.get(round_, "prelim")
    place = row["place"]  # already an integer (or None) -- cast in 02_intermediate
    level = level_for("danceconvention", row)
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
        pair = dc_proam_pair(row, couple)
        if pair:
            return proam_both(bucket, level, place, callback, *pair)
        if couple and PRO_AM_RE.search(row["division"]):
            slots = proam_slots("danceconvention", row["division"], couple, bucket, level, place, callback)
            if slots:
                return slots
        if couple:
            return [(bucket, level, "leader", place, couple[0], callback, partner_of(couple[0], couple[1])),
                    (bucket, level, "follower", place, couple[1], callback, partner_of(couple[1], couple[0]))]
        return []
    if role in ("leaders", "followers"):
        # an unpartnered entry in a PROAM_* contest is the amateur ([92])
        side = "amateur" if (row.get("division_type") or "").startswith("PROAM_") else ""
        return [(bucket, level, role[:-1], place, row["competitors"], callback, None, side)]
    return []


def sd_slots(row):
    division = row["division"]
    bucket = round_bucket_from_text(division)
    place = row["place"]  # already an integer (or None) -- cast in 02_intermediate
    level = level_for("scoringdance", row)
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
    if couple and PRO_AM_RE.search(division):
        slots = proam_slots("scoringdance", division, couple, bucket, level, place, callback,
                            am_pos=CONTEST_AM_POS.get(sd_contest(row)))
        if slots:
            return slots
    if couple and CHOICE_RE.search(division):
        # a "Masters Choice": each dancer brings a partner -- scoring.dance lists the
        # dancer first, whichever role they dance (SwingTime Denver 2024: "Laura J.
        # Thompson and Sean McKeever", "Tom Cochran and Torri Zzaoui"). A known Pro-Am
        # pro takes the role they dance as one, their partner the other; with no one
        # pro, both partners' strong WSDC role histories agreeing turns it ([162])
        a_pro, b_pro = KNOWN_PROS.get(norm_name(couple[0])), KNOWN_PROS.get(norm_name(couple[1]))
        if bool(a_pro) != bool(b_pro):
            if ((a_pro or b_pro) == "follower") == bool(a_pro):
                couple = (couple[1], couple[0])
        elif (STRONG_ROLE.get(resolve_identity(couple[0], ALIASES)) == "follower"
              and STRONG_ROLE.get(resolve_identity(couple[1], ALIASES)) == "leader"):
            couple = (couple[1], couple[0])  # no one pro: both partners' WSDC histories agree it's reversed
    if couple:
        return [(bucket, level, "leader", place, couple[0], callback, partner_of(couple[0], couple[1])),
                (bucket, level, "follower", place, couple[1], callback, partner_of(couple[1], couple[0]))]
    # Pro-Am prelims list each dancer on their own row, pros included: in a
    # contest naming the amateur's role, a known pro of the other role is
    # the pro ([90]/[94]); anyone else is an amateur in the named role --
    # resolve_roles() below would copy the final's leader-first split instead.
    am_role = proam_am_role(division) if PRO_AM_RE.search(division) else None
    if am_role and not couple:
        if KNOWN_PROS.get(norm_name(row["competitors"] or "")) == OPPOSITE[am_role]:
            return [(bucket, level, OPPOSITE[am_role], place, row["competitors"], callback, None, "pro")]
        return [(bucket, level, am_role, place, row["competitors"], callback, None, "amateur")]
    # sd_clean.py's resolve_roles() (DECISIONS.md [41]) already backfills
    # role for non-final rows by cross-referencing the event's own final --
    # prefer it, falling back to the division-text guess only if it's blank
    # (no one from that table reached finals, so nothing to cross-reference).
    role = row.get("role") or extract_role(division)
    return [(bucket, level, role, place, row["competitors"], callback, None)]


def rescue_unmatched_events(rows):
    """Second chance for scraped events the crosswalk left unmatched
    (DECISIONS.md [91]). event_crosswalk.py scores candidates by NAME
    overlap, before any dancer is resolved -- so an event whose platform
    spells names differently from WSDC (Cyrillic-transliterated Russian
    events: "Shooba Dooba Swing 2017" is WSDC's Moscow Xmas Dance Camp
    January 2017, 51 of its 54 WSDC placements among the page's finalists)
    can score under the floor despite near-total overlap. Here, with
    identities resolved, an unmatched event's FINALISTS' WSDC ids are scored
    against every WSDC edition within its year +/-1, same recall as the
    crosswalk (shared / edition's roster). The best candidate is taken only
    at the crosswalk's own HIGH_CONFIDENCE_RECALL, and only if no event from
    the same source already holds that edition (one-to-one, as [74]);
    between two rescues of one edition the higher recall wins. Rows are
    re-keyed in place; returns the rescued matches."""
    by_event = defaultdict(set)
    for r in rows:
        if (not r["event_edition_id"].startswith("wsdc:") and r["round"] == "final"
                and r["identity"].isdigit()):
            by_event[r["event_edition_id"]].add(r["identity"])
    taken = {(r["source"], r["wsdc_event_id"], r["wsdc_event_date"]) for r in rows if r["wsdc_event_id"]}
    rosters, names = defaultdict(set), {}
    for p in catalog.load("wsdc_placements"):
        rosters[(p["event_id"], p["event_date"])].add(p["wscid"])
        names[(p["event_id"], p["event_date"])] = p["event_name"]
    unmatched = {"%s:%s" % (u["source"], u["native_event_id"]): u
                 for u in catalog.load("event_crosswalk_unmatched")}
    best = {}
    for eid, ids in by_event.items():
        u = unmatched.get(eid)
        year = int(str(u["scraped_date"])[:4]) if u and u["scraped_date"] else None
        if year is None:
            continue
        full_date = (datetime.date.fromisoformat(u["scraped_date"])
                     if len(str(u["scraped_date"])) == 10 else None)  # else just a year
        scored = [(len(ids & roster) / float(len(roster)), key) for key, roster in rosters.items()
                  if roster and abs(key[1].year - year) <= 1 and date_window_ok(full_date, key[1])]
        if not scored:
            continue
        recall, key = max(scored)
        if recall >= HIGH_CONFIDENCE_RECALL and (u["source"], key[0], key[1]) not in taken:
            if key not in best or recall > best[key][0]:
                best[key] = (recall, eid, u, len(ids & rosters[key]))
    rescued, rekey = [], {}
    for (wsdc_id, wsdc_date), (recall, eid, u, shared) in best.items():
        rekey[eid] = (wsdc_id, wsdc_date)
        rescued.append({"source": u["source"], "native_event_id": u["native_event_id"],
                        "scraped_event_name": u["scraped_event_name"], "scraped_date": u["scraped_date"],
                        "matched_wsdc_event_id": wsdc_id, "matched_wsdc_event_name": names[(wsdc_id, wsdc_date)],
                        "matched_wsdc_event_date": wsdc_date, "recall": round(recall, 3),
                        "n_shared": shared, "n_wsdc_roster": len(rosters[(wsdc_id, wsdc_date)])})
    for r in rows:
        if r["event_edition_id"] in rekey:
            wsdc_id, wsdc_date = rekey[r["event_edition_id"]]
            r["event_edition_id"] = "wsdc:%s:%s" % (wsdc_id, wsdc_date.strftime("%B %Y"))
            r["wsdc_event_id"], r["wsdc_event_date"] = wsdc_id, wsdc_date
    return rescued


# Row-level identities for contested names (DECISIONS.md [109]/[111]). A name
# in dancer_aliases_conflicts has no single wscid, so its rows are n:<name>
# -- but some rows say outright who they are (Jelena Breuer's scoring.dance
# rows print 21890). Any such row gets that wscid:
#   - a scoring.dance printed id that isn't contradicted ([96]), or
#   - for a final, the one WSDC dancer recorded in that exact placing,
# when it's one of the name's candidates AND registered under the dancer's
# own name (name_matches) -- so a mistyped printed id (123459 for "jon
# skelton") is never attached. Every other row of the name stays n:, its
# candidates listed in its identity_info (DECISIONS.md [133]/[136]).
ROW_LEVEL = {}  # norm_name -> set of candidate wscids registered under that name


def load_row_level_conflicts():
    dancers = build_wsdc_dancers()
    out = {}
    for r in catalog.load("dancer_aliases_conflicts"):
        ok = {w for w in (r["candidate_wscids"] or []) if name_matches(r["scraped_name"], dancers.get(w))}
        if ok:
            out[r["scraped_name"]] = ok
    return out


def explicit_id(raw_name, identity, printed, contradicted, native_id):
    """The printed wscid for a contested name's row, else the identity it has."""
    key = norm_name(raw_name) if raw_name else ""
    if identity.startswith("n:") and key in ROW_LEVEL:
        wid = printed.get(key)
        if wid in ROW_LEVEL[key] and (native_id, key, wid) not in contradicted:
            return wid
    return identity


def placing_ids(rows, slots):
    """Contested names in a WSDC final take the one WSDC dancer recorded in
    that placing, when it's one of their candidates (partners: the other
    role's placing). Returns how many identities were set."""
    other = {"leader": "follower", "follower": "leader"}
    n = 0
    for r in rows:
        if r["round"] != "final" or not r["wsdc_event_id"] or r["place"] is None:
            continue
        slot_map = slots.get((r["wsdc_event_id"], r["wsdc_event_date"]))
        if not slot_map:
            continue
        for id_col, name_col, role in (("identity", "raw_name", r["role"]),
                                        ("partner_identity", "partner_name", other.get(r["role"]))):
            key = norm_name(r[name_col]) if r.get(name_col) else ""
            if not r[id_col].startswith("n:") or key not in ROW_LEVEL or not role:
                continue
            holders = slot_map.get((r["division"], role, r["place"]))
            if holders and len(holders) == 1 and next(iter(holders)) in ROW_LEVEL[key]:
                r[id_col] = next(iter(holders))
                if id_col == "identity":
                    old = r["row_info"]["identity"]
                    r["row_info"]["identity"] = II.new("wsdc_placing", "explicit_wsdc",
                                                "contested name; WSDC's one dancer in this final placing")
                    II.carry_alternatives(old, r["row_info"]["identity"], r["identity"])
                n += 1
    return n


ROUND_WORD_RE = re.compile(r"\b(prelim\w*|heats?|round|qualif\w*|quarter\w*|semi\w*|finals?)\b", re.I)


def round_note(source, row, bucket):
    """How a row's round was inferred when the page doesn't name it ([145]):
    eepro's file-name fallback or default ([108]), worlddanceregistry's
    numbered prelim rounds counted back from the final ([77]). None when the
    division names its round."""
    division = row.get("division") or ""
    if source == "eepro" and not re.search(r"quarter|semi|finals?\b|prelim", division, re.I):
        page = (row.get("source_url") or "").rsplit("/", 1)[-1].lower()
        if any(w in page for w in ("quarter", "semi", "final")):
            return "round from the page's file name ([108])"
        return "no round named: prelim by default ([108])"
    if source == "worlddanceregistry" and WDR_PRELIM_ROUND_RE.search(division) and bucket in ("semi", "quarter"):
        return "numbered prelim round counted back from the final ([77])"
    return None


def ranked_single_rounds_are_finals(rows):
    """A contest with one round that ranks everyone and calls nobody back is a
    final (DECISIONS.md [130]). A prelim always carries callbacks (Y/N/alternates);
    a round whose name says nothing about which round it is fell back to "prelim"
    -- MADjam 2026's "ProAm Spotlight Int/Adv", "ProAm Spotlight New/Nov" and
    "Rising Star", from eepro's routines.html, each ranked 1..N with judges'
    marks. Per (source, event_edition_id, raw_division): every row a prelim with
    a place and no callback, no round word in the division's name, and no other
    division at the event that is this contest's other round (the same name
    without its round words). Returns how many rows changed."""
    groups, contests = defaultdict(list), defaultdict(set)
    for r in rows:
        name = r.get("raw_division") or ""
        groups[(r["source"], r["event_edition_id"], name)].append(r)
        contests[(r["source"], r["event_edition_id"], " ".join(ROUND_WORD_RE.sub(" ", name.lower()).split()))].add(name)
    n = 0
    for (source, event, name), members in groups.items():
        if (not name or ROUND_WORD_RE.search(name)
                or len(contests[(source, event, " ".join(name.lower().split()))]) > 1
                or any(r["round"] != "prelim" or r.get("callback") or r["place"] is None for r in members)):
            continue
        for r in members:
            r["round"] = "final"
            II.section(r, "round", method="one round ranking everyone, no callbacks: a final ([130])")
        n += len(members)
    return n


def relabel_missing_prelims(rows):
    """The first round of a competition is always a prelim (DECISIONS.md
    [77]/[80]), so a competition with no `prelim` at all had its first
    round mislabeled by the site -- e.g. Capital Swing 2019's two-round
    Intermediate/Advanced, where the first round's page says "Semis".
    Per (source, event_edition_id, division, role), with `division` set:
    when no prelim exists, the non-final rounds are relabeled counting
    back from the final (semi -> prelim; quarter, semi -> prelim, semi).
    Grouped by division code, not raw_division, because eepro/scoringdance
    name every round's page differently. Prints each relabel."""
    rounds = defaultdict(set)
    for r in rows:
        if r["division"] and r["round"] != "final":
            rounds[(r["source"], r["event_edition_id"], r["division"], r["role"])].add(r["round"])
    relabel = {}
    for key, present in rounds.items():
        if "prelim" in present:
            continue
        ordered = [x for x in ("quarter", "semi") if x in present]
        target = ["prelim"] if len(ordered) == 1 else ["prelim", "semi"]
        relabel[key] = dict(zip(ordered, target))
    n = 0
    for r in rows:
        m = relabel.get((r["source"], r["event_edition_id"], r["division"], r["role"]))
        if m and r["round"] in m:
            II.section(r, "round", method="no prelim in this competition: relabelled counting back from the "
                                           "final ([77]/[80])", page_round=r["round"])
            r["round"] = m[r["round"]]
            n += 1
    print("relabeled %d rows in %d competition(s) with no prelim:" % (n, len(relabel)), flush=True)
    for (source, ed, division, role), m in sorted(relabel.items()):
        print("  %s %s %s %s: %s" % (source, ed, division, role,
              ", ".join("%s -> %s" % kv for kv in m.items())), flush=True)


WDR_PRELIM_ROUND_RE = re.compile(r" - Prelim Round (\d+)\b")


def wdr_prelim_rounds(rows):
    """(source_url, contest) -> how many "Prelim Round N" rounds that
    contest ran, where contest is the division text before " - Prelim
    Round N". worlddanceregistry never labels semis or quarters, only
    numbered prelim rounds before the final -- see wdr_round()."""
    out = {}
    for r in rows:
        m = WDR_PRELIM_ROUND_RE.search(r["division"])
        if m:
            key = (r.get("source_url", ""), r["division"][:m.start()])
            out[key] = max(out.get(key, 0), int(m.group(1)))
    return out


def wdr_round(row, prelim_rounds):
    """worlddanceregistry's round, counting back from the final the way
    competitions name rounds (DECISIONS.md [77]): the LAST numbered prelim
    round is the semi when there are 2+, the one before it the quarter
    when there are 3+, and the rest stay prelim -- e.g. Prelim Round 1/2/3
    -> prelim/quarter/semi. Anything else (the final, a single prelim
    round) reads straight off the label."""
    division = row["division"]
    m = WDR_PRELIM_ROUND_RE.search(division)
    if m:
        n = prelim_rounds[(row.get("source_url", ""), division[:m.start()])]
        rounds_from_end = n - int(m.group(1))
        if rounds_from_end == 0 and n >= 2:
            return "semi"
        if rounds_from_end == 1 and n >= 3:
            return "quarter"
        return "prelim"
    last = division.split(" - ")[-1]
    return round_bucket_from_text(last if round_bucket_from_text(last) != "prelim"
                                  else division)


def wdr_slots(row):
    division = row["division"]
    bucket = row["round_bucket"]  # set by main() via wdr_round()
    place = row["place"]  # already an integer (or None) -- cast in 02_intermediate
    level = level_for("worlddanceregistry", row)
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
    if couple and PRO_AM_RE.search(division):
        slots = proam_slots("worlddanceregistry", division, couple, bucket, level, place, callback,
                            order_known=bool(row.get("proam_labelled")))
        if slots:
            return slots
    if couple:
        return [(bucket, level, "leader", place, couple[0], callback, partner_of(couple[0], couple[1])),
                (bucket, level, "follower", place, couple[1], callback, partner_of(couple[1], couple[0]))]
    role = extract_role(division)
    side = "amateur" if row.get("proam_labelled") else ""  # a prelim's lone "Am" column ([93])
    return [(bucket, level, role, place, row["competitors"], callback, None, side)]


SLOTS_FN = {
    "eepro": eepro_slots,
    "danceconvention": dc_slots,
    "scoringdance": sd_slots,
    "worlddanceregistry": wdr_slots,
}


def alt_fallback(identity, raw_name, alt, aliases):
    """A provisional n: identity tries the scoresheet's alternate spelling
    (DECISIONS.md [121]); kept when that spelling resolves to a wscid."""
    if identity.startswith("n:") and alt.get(norm_name(raw_name or "")):
        alt_identity = resolve_identity(alt[norm_name(raw_name)], aliases)
        if not alt_identity.startswith("n:") and alt_identity != "redacted":
            return alt_identity
    return identity


# A judges' or organiser's note typed into a name field (DECISIONS.md [144]): a
# disqualification ("guigo sortica (dq)", "lauren anikis *dq", "dq age - matteo
# bernardi", "hailey toro v-too many weight support moves dq - blue jeans w/o
# approval") or a placeholder ("TBD Murmylo"). Todd: the DQ isn't worth keeping --
# strip it and resolve the name; an entry with no dancer in it ("DQ", "tbd",
# "651 - DQ - Registration Error") is a hidden name.
NOTE_RE = re.compile(r"\b(dq|tbd|tba)\b", re.I)
NOT_A_NAME = {"dq", "tbd", "tba", "registration", "error", "age"}
HIDDEN_NAME = "******* *******"


def mark_ambiguous(rows):
    """A name 2+ registered WSDC dancers share, where nothing settled which one a row
    is (a printed id, WSDC's placing -- [109]/[111]), becomes `ambiguous:<name>`
    instead of `n:<name>` ([159]): not an unknown dancer, one of known ones. Every
    row of the name moves together; the candidates stay its alternatives
    (contested_name), and `method` says how many."""
    cands = {}
    for r in rows:
        if r["identity"].startswith("n:"):
            for a in r["row_info"]["identity"].get("alternatives", ()):
                if any(x["reason"] == "contested_name" for x in a["reasons"]):
                    cands.setdefault(r["identity"], set()).add(a["wscid"])
    ambiguous = {i: "ambiguous:" + i[2:] for i, c in cands.items() if len(c) >= 2}
    for r in rows:
        new = ambiguous.get(r["identity"])
        if new:
            info = r["row_info"]["identity"]
            info.update(method="ambiguous", basis="none",
                        detail="%d WSDC dancers share this name" % len(cands[r["identity"]]))
            r["identity"] = new
        if r.get("partner_identity") in ambiguous:
            r["partner_identity"] = ambiguous[r["partner_identity"]]
    print("ambiguous names (2+ WSDC dancers share them): %d names, %d rows" % (
        len(ambiguous), sum(1 for r in rows if r["identity"].startswith("ambiguous:"))), flush=True)


TEAM_RE = re.compile(r"\b(team|crew|troupe|company|swing club)\b|^the ")


def merge_name_variants(rows):
    """A name key (`n:<name>`) that is another spelling of a dancer the results already hold
    becomes that dancer ([234]): "maximilian eckel" is Max Eckel (26964), "aleksey chumak" is
    "aleksei chumak". A key joins the one identity whose name is names_alike() (the same surname
    with the same first name, a short form, a listed nickname or a one-letter variant, middle names
    ignored; or the same first name and a surname one letter off) among dancers competing within a
    year of it, and only when:
      - they were never at the same edition (two names at one event are two dancers);
      - they dance the same main role, where both have one (Dan / Danielle, Chris / Crystal);
      - their middle names don't differ, where both give one ("ting hsuan" isn't "ting wei");
      - confirmed_name_changes.csv doesn't say the name is someone else (its wscid column may
        hold a name key too, to keep two name keys apart).
    Every merge is listed in name_variant_merges (Data Quality Checks) for review.
    A WSDC id is matched on its registry name only (its rows' names can be a partner's mistyped).
    Two name keys join only when each is the other's only match (no chains), the one with more rows
    keeping its key. Team names are left alone. Activity and roles come from these rows and WSDC's
    placings."""
    years = defaultdict(lambda: defaultdict(set))  # identity -> year -> editions
    names = defaultdict(set)
    roles = defaultdict(Counter)
    n_rows = Counter()
    for r in rows:
        ident = r["identity"]
        if not ident or ident == "redacted" or ident.startswith("ambiguous:"):
            continue
        n_rows[ident] += 1
        if r["role"] in ("leader", "follower"):
            roles[ident][r["role"]] += 1
        if r["wsdc_event_date"]:
            years[ident][r["wsdc_event_date"].year].add(r["event_edition_id"])
        n = norm_name(r["raw_name"] or "")
        if n and ident.startswith("n:") and not TEAM_RE.search(n):
            names[ident].add(n)
    for p in catalog.load("wsdc_placements"):
        if p["wscid"] and p["event_date"]:
            years[p["wscid"]][p["event_date"].year].add(
                "wsdc:%s:%s" % (p["event_id"], p["event_date"].strftime("%B %Y")))
            if p["role"] in ("leader", "follower"):
                roles[p["wscid"]][p["role"]] += 1
    for wscid, display in WSDC_NAMES.items():
        if wscid in years and norm_name(display):
            names[wscid].add(norm_name(display))
    by_surname = defaultdict(set)
    for ident, ns in names.items():
        for n in ns:
            w = n.split()
            if len(w) >= 2 and len(w[0]) > 1:
                by_surname[w[-1][:4]].add(ident)

    def main_role(ident):
        c = roles.get(ident)
        if not c:
            return None
        role, n = c.most_common(1)[0]
        return role if n >= 0.8 * sum(c.values()) else None

    def middles_differ(a, b):
        ma, mb = [x for x in a[1:-1] if len(x) > 1], [x for x in b[1:-1] if len(x) > 1]
        return bool(ma and mb and not set(ma) & set(mb))

    def matches(key):
        mine = years[key]
        near = {y + d for y in mine for d in (-1, 0, 1)}
        role = main_role(key)
        found = set()
        for n in names[key]:
            w = n.split()
            if len(w) < 2 or len(w[0]) == 1:
                continue
            for other in by_surname.get(w[-1][:4], ()):
                if other == key or other in found or not near & set(years[other]):
                    continue
                if any(mine[y] & years[other].get(y, set()) for y in mine):
                    continue
                if role and main_role(other) and role != main_role(other):
                    continue
                if any(CONFIRMED.get((x, other)) == "different people" for x in names[key]):
                    continue  # Todd's call, as a WSDC id or a name key in the wscid column
                if any(len(m.split()) >= 2 and names_alike(w, m.split()) and not middles_differ(w, m.split())
                       for m in names[other]):
                    found.add(other)
        return found

    found = {k: matches(k) for k in names if k.startswith("n:") and years[k]}
    target = {}
    for k, f in found.items():
        if len(f) != 1:
            continue
        other = next(iter(f))
        if not other.startswith("n:"):
            target[k] = other
        elif found.get(other) == {k} and (n_rows[other], other) > (n_rows[k], k):
            target[k] = other  # each the other's only match: the bigger key stays
    for r in rows:
        new = target.get(r["identity"])
        if new:
            info = r["row_info"]["identity"]
            info.update(method="name_variant", basis="inferred",
                        detail="'%s' here; the same dancer as %s elsewhere (a spelling of the name, [234])"
                               % (r["raw_name"], WSDC_NAMES.get(new) or new))
            r["identity"] = new
        if r.get("partner_identity") in target:
            r["partner_identity"] = target[r["partner_identity"]]
    catalog.save("name_variant_merges", sorted(({
        "name_key": k, "names": "; ".join(sorted(names[k])), "merged_into": v,
        "merged_into_names": "; ".join(sorted(names[v])), "rows": n_rows[k],
        "years": ", ".join(str(y) for y in sorted(years[k])),
        "how": "into a WSDC id" if not v.startswith("n:") else "two name keys, each the other's only match",
    } for k, v in target.items()), key=lambda r: (r["merged_into_names"], r["name_key"])))
    to_id = sum(1 for v in target.values() if not v.startswith("n:"))
    print("name variants merged ([234]): %d name keys into a WSDC id, %d into another name key; %d rows" % (
        to_id, len(target) - to_id, sum(n_rows[k] for k in target)), flush=True)
    return target

ROUND_RANK = {"prelim": 0, "quarter": 1, "semi": 2, "final": 3}
_ROUND_WORDS = re.compile(r"\b(prelim\w*|quarter[- ]?\w*|semi[- ]?\w*|final\w*|round \d+)\b", re.I)
_ROLE_WORDS = re.compile(r"\b(leaders?|followers?)\b", re.I)


def note_missing_from_next_round(rows):
    """A dancer called back who isn't in the next round's results gets a note ([158]):
    usually a scratch -- common, and shown as the source has it, not inferred away.
    Rounds belong together by source, event, and the WSDC level (else the division's
    name without its round and role words -- a Pro-Am keeps its role words); the
    dancer is found by WSDC id, else name. Called back = Y (a danceconvention
    alternate placed 1 advanced too). Hidden names aren't checked."""
    def key(r):
        if r["division"]:
            return r["division"]
        name = _ROUND_WORDS.sub(" ", r["raw_division"] or "")
        if not re.search(r"pro[\s-]*am", name, re.I):
            name = _ROLE_WORDS.sub(" ", name)
        return " ".join(re.findall(r"[a-z0-9]+", name.lower()))
    groups = {}
    for r in rows:
        if r["round"] in ROUND_RANK and r["role"]:
            groups.setdefault((r["source"], r["event_edition_id"], key(r), r["role"]), {}).setdefault(r["round"], []).append(r)
    n = 0
    for rounds in groups.values():
        order = sorted(rounds, key=ROUND_RANK.get)
        for this, nxt in zip(order, order[1:]):
            there = {x["identity"] for x in rounds[nxt]} | {norm_name(x["raw_name"] or "") for x in rounds[nxt]}
            hidden = sum(1 for x in rounds[nxt] if x["identity"] == "redacted" or is_redacted(x["raw_name"] or ""))
            missing = [r for r in rounds[this]
                       if (r["callback"] == "Y" or (r["source"] == "danceconvention"
                                                    and (r["callback"] or "").startswith("A") and r["place"] == 1))
                       and r["identity"] != "redacted" and not is_redacted(r["raw_name"] or "")
                       and r["identity"] not in there and norm_name(r["raw_name"] or "") not in there]
            # the next round hides some names (worlddanceregistry often does): the missing
            # may be among them -- noted only when there are more missing than hidden
            if len(missing) <= hidden:
                continue
            for r in missing:
                II.section(r, "result", next_round="called back, but not in the %s's results (scratched?)%s"
                           % (nxt, "; or one of its %d hidden names" % hidden if hidden else ""))
                n += 1
    print("called back, not in the next round's results (noted): %d" % n, flush=True)


def place_source(source, bucket, callback, place, row):
    """Where a row's place comes from ([155]): printed by the results page or the
    round's scoresheet, or ranked by the pipeline from the page's or the
    scoresheet's scores; None when there's no place."""
    if place in (None, ""):
        return None
    if source == "danceconvention":
        if bucket == "final":
            return "scoresheet" if row.get("bib") is not None else "results page"
        # a prelim/semi: every dancer ranked from the round's scoresheet ([164])
        return {"sum": "ranked from the scoresheet's Sum", "score": "ranked from the scoresheet's score",
                "marks": "ranked from the scoresheet's marks"}.get(row.get("place_basis"), "results page")
    if bucket == "final":
        return "results page"
    if source == "eepro" and callback != "N":  # a called-back dancer: the page's own count ([60])
        return "results page"
    return "ranked from the page's scores ([43]/[44])"


def strip_name_note(name):
    """The dancer's name without a DQ/TBD note; HIDDEN_NAME when no dancer is
    left; the name unchanged when it carries no note."""
    if not name or not NOTE_RE.search(name):
        return name
    for part in re.split(r"\s+-\s+|\s+v-|[()*]", name):
        words = [w for w in re.findall(r"[^\W\d_][\w'.-]*", part) if w.lower() not in NOT_A_NAME]
        if words and not re.search(r"\d", part) and len(words) <= 4 and \
                len(words) == len(part.split()) - sum(1 for w in part.split() if w.lower() in NOT_A_NAME):
            return " ".join(words)
    return HIDDEN_NAME


ALIAS_INFO = {}   # norm_name -> (method, n_votes), from dancer_aliases
EVENT_VOTES = {}  # (source, native_id, norm_name) -> [identity_votes rows]
CANDIDATES = {}   # contested norm_name -> its candidate wscids, from dancer_aliases_conflicts
VOTE_REASON = {"outvoted": "outvoted", "contested": "contested_name"}


SHEET_NAMES = {}  # (source_url, division, page's norm_name) -> the scoresheet's name, when it wins ([141])
SHEET_MARKS = {}  # (source_url, division, scoresheet's norm_name, round) -> that round's judge_marks JSON ([146])


def scoresheet_backed_names(dc_rows, crosswalk, aliases):
    """{(source_url, division, page name): scoresheet name} for a danceconvention
    final where the round's scoresheet names someone the page doesn't, and only
    the scoresheet's dancer is backed by other evidence (DECISIONS.md [141]):
    they're on an earlier round's scoresheet of the same contest, or among
    WSDC's finalists for that final, and the page's dancer is neither. Wild Wild
    Westie 2022's All-Stars final: the page has "Mélodie Paletta" 7th leading
    Mara Flores; the scoresheet has Byron Brunerie, called back on the prelim and
    semi sheets and a finalist in WSDC's record; Mélodie is on no sheet and not
    in WSDC's final. The page's prelim/semi rows for her were carried forward
    from its final ([65]) -- the page itself lists her nowhere else -- so the
    swap holds for the whole contest. A spelling of the same name is left to
    alt_fallback() ([121])."""
    secs = {x["round_id"]: x for x in catalog.load("dc_score_sections")}
    on_sheet = defaultdict(set)
    bibs = defaultdict(set)  # (round_id, norm_name) -> {(section_index, bib)}
    for c in catalog.load("dc_score_competitors"):
        for n in (c["name"] or "").split("|"):
            if n:
                on_sheet[c["round_id"]].add(norm_name(n))
                bibs[(c["round_id"], norm_name(n))].add((c["section_index"], c["bib"]))
    marks = defaultdict(dict)  # (round_id, section_index, bib) -> {judge: mark}
    for m in catalog.load("dc_score_marks"):
        if m["mark_raw"] not in (None, ""):
            marks[(m["round_id"], m["section_index"], m["bib"])][m["judge_name"] or m["judge_initials"]] = m["mark_raw"]
    rounds_of = defaultdict(set)
    finals_of = defaultdict(list)
    for rid, x in secs.items():
        rounds_of[(x["event_id"], x["contest_id"])].add(rid)
        if x["is_final"]:
            finals_of[x["event_id"]].append(rid)
    finalists = defaultdict(set)
    for pl in catalog.load("wsdc_placements"):
        finalists[(pl["event_id"], pl["event_date"], pl["division_abbr"])].add(pl["wscid"])
    out = {}
    for r in dc_rows:
        if r.get("round") != "final" or not r.get("alt_competitors"):
            continue
        page = split_couple(r["competitors"] or "") or [norm_name(r["competitors"] or "")]
        sheet_text = split_couple(r["alt_competitors"]) and re.split(r"\s+and\s+", r["alt_competitors"], maxsplit=1, flags=re.I)
        sheet_text = sheet_text or [r["alt_competitors"]]
        sheet = [norm_name(t) for t in sheet_text]
        if len(page) != len(sheet):
            continue
        native_id = NATIVE_ID_FN["danceconvention"](r.get("source_url") or "")
        wsdc_key = crosswalk.get(("danceconvention", native_id))
        level = level_for("danceconvention", r)
        in_final = finalists.get((wsdc_key[0], wsdc_key[1], level), set()) if wsdc_key and wsdc_key[0] and level else set()
        for p, sn, st in zip(page, sheet, sheet_text):
            if not p or not sn or p == sn or is_redacted(p) or is_redacted(sn) or name_matches(p, sn):
                continue
            finals = [f for f in finals_of[native_id] if sn in on_sheet[f]]
            earlier = set().union(*(rounds_of[(native_id, secs[f]["contest_id"])] - {f} for f in finals)) if finals else set()
            sheet_ok = any(sn in on_sheet[x] for x in earlier) or aliases.get(sn) in in_final
            page_ok = any(p in on_sheet[x] for x in earlier) or aliases.get(p) in in_final
            if sheet_ok and not page_ok:
                out[(r["source_url"], r["division"], p)] = st.strip()
                # the page's earlier rows for this dancer were carried forward from its final,
                # so they have no marks; the scoresheets of those rounds do ([146])
                for x in earlier:
                    name = (secs[x]["round_name"] or "").lower()
                    rnd = "semi" if "semi" in name else "quarter" if "quarter" in name else "prelim"
                    found = [marks[(x,) + sb] for sb in bibs.get((x, sn), ()) if marks.get((x,) + sb)]
                    if len(found) == 1:
                        SHEET_MARKS[(r["source_url"], r["division"], sn, rnd)] = json.dumps(found[0], ensure_ascii=False)
    return out


def load_identity_evidence():
    for a in catalog.load("dancer_aliases"):
        ALIAS_INFO[a["scraped_name"]] = (a["method"], a["n_votes"])
    for v in catalog.load("identity_votes"):
        EVENT_VOTES.setdefault((v["source"], v["native_id"], v["scraped_name"]), []).append(v)
    for c in catalog.load("dancer_aliases_conflicts"):
        CANDIDATES[c["scraped_name"]] = c["candidate_wscids"] or []


NAME_PARTS = {}  # wscid -> (first, last), for printed_id_for_unresolved()
WSDC_NAMES = {}  # wscid -> "First Last", for a printed id's note ([163])
CONFIRMED = {}   # (norm_name, wscid) -> Todd's decision (confirmed_name_changes.csv)
PRINTED_RELATIONS = ("same", "surname differs", "first name differs", "surname only")


def printed_id_for_unresolved(identity, raw_name, wid, contradicted):
    """(wscid, relation) when an unresolved or hidden row should take the id the
    page printed on it (DECISIONS.md [134]), else (None, relation). Todd: keep
    the explicitly stated id -- but a printed id that differs from a name's
    consensus id is mostly a typo or someone else's id (of 598 such rows, 180
    print an id WSDC doesn't have, 161 one with nothing in common with the
    name), so only a row with no id of its own takes it: when the id is
    registered, WSDC's placings at the event don't contradict it, Todd hasn't
    said they're different people, and the names relate (married names, "Miss
    Gardiner" for Fiona Gardiner) or the row's name is hidden or unreadable."""
    if not wid or not (identity.startswith("n:") or identity == "redacted") or contradicted or wid not in NAME_PARTS:
        return None, ""
    key = norm_name(raw_name or "")
    hidden = identity in ("redacted", "n:unknown") or not key
    relation = "hidden name" if hidden else name_relation(key, *NAME_PARTS[wid])
    if CONFIRMED.get((key, wid)) == "different people":
        return None, relation
    if hidden or relation in PRINTED_RELATIONS or CONFIRMED.get((key, wid)) == "same person":
        return wid, relation
    return None, relation


def row_identity_info(identity, raw_name, how, alt_name, source, native_id, printed, holder):
    """identity_info for one scraped row (DECISIONS.md [133]): how its identity
    was chosen -- `how` is "explicit" when a contested name's row took its
    printed id ([111]), "alt" when the scoresheet's spelling resolved it
    ([121]), else "alias" -- plus the other ids this event's evidence names.
    `holder`: when WSDC's placings contradict the printed id, the WSDC dancer in its slot."""
    key = norm_name(raw_name) if raw_name else ""
    if identity == "redacted":
        info = II.new("hidden_name", "none")
    elif identity.startswith("n:"):
        info = II.new("unresolved", "none")
    elif how == "explicit":
        info = II.new("printed_id", "explicit_page", "contested name; the page printed this id")
    elif how.startswith("printed:"):
        info = II.new("printed_id", "explicit_page", "unresolved name; the page printed this id (names: %s)" % how[8:])
    else:
        method, n = ALIAS_INFO.get(norm_name(alt_name) if how == "alt" else key, ("", 0))
        info = II.new(method or "unknown", "explicit_page" if printed == identity else "inferred",
                      "%d vote%s%s" % (n, "" if n == 1 else "s",
                                       "; scoresheet spelling '%s'" % alt_name if how == "alt" else ""))
    if printed and printed != identity:
        II.add_alternative(info, printed, "printed_id_contradicted" if holder else "printed_id_differs",
                           II.printed_id_note(printed, identity, WSDC_NAMES, holder), identity)
    for v in EVENT_VOTES.get((source, native_id, key), ()):
        if v["outcome"].startswith("dropped") and v["method"] == "spelling_variant":
            II.add_alternative(info, v["wscid"], "spelling_variant", v["outcome"][9:], identity)
        elif v["outcome"].startswith("dropped"):
            II.add_alternative(info, v["wscid"], "name_check_dropped", "%s (%s)" % (v["outcome"][9:], v["method"]),
                               identity)
        elif v["outcome"] in VOTE_REASON:
            II.add_alternative(info, v["wscid"], VOTE_REASON[v["outcome"]], v["method"], identity)
    if identity.startswith("n:"):
        for w in CANDIDATES.get(key, ()):
            II.add_alternative(info, w, "contested_name", "a candidate for this name", identity)
    return info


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

    rows_by_source = {source: drop_censored(source, catalog.load(dataset))
                      for source, dataset in RESULTS.items()}
    id_crosswalk, wsdc_slots = load_identity_crosswalk(), build_wsdc_slot_index()
    fixed = fix_sd_couple_order(rows_by_source["scoringdance"], id_crosswalk, wsdc_slots)  # DECISIONS.md [97]
    for row in rows_by_source["scoringdance"]:
        if (row["event"], sd_division_root(row["division"])) in fixed:
            row["role_source"] = "contest listed follower first, per WSDC's placings at the event; flipped ([97])"
    contradicted = contradicted_sd_ids(rows_by_source["scoringdance"], id_crosswalk, wsdc_slots)
    ROW_LEVEL.update(load_row_level_conflicts())
    load_identity_evidence()
    SHEET_NAMES.update(scoresheet_backed_names(rows_by_source["danceconvention"], crosswalk, aliases))
    print("  danceconvention names the scoresheet corrects (DECISIONS.md [141]): %d" % len(SHEET_NAMES), flush=True)
    NICKNAMES.update(load_nicknames())
    NAME_PARTS.update(build_wsdc_name_parts())
    WSDC_NAMES.update(build_wsdc_display_names())
    CONFIRMED.update(load_confirmed())
    print("  scoring.dance follower-first contests put back in leader-first order: %d" % len(fixed), flush=True)
    ALIASES.update(aliases)
    ROLE_HISTORY.update(load_role_history())
    STRONG_ROLE.update(load_role_history(strong=True))
    CONTEST_AM_POS.update(load_contest_am_pos(rows_by_source["scoringdance"]))
    print("  scoring.dance Pro-Am contests whose couples show the amateur's side: %d (amateur first: %d)"
          % (len(CONTEST_AM_POS), sum(1 for v in CONTEST_AM_POS.values() if v == 0)), flush=True)
    KNOWN_PROS.update(load_known_pros(rows_by_source))
    print("  %d known Pro-Am pros, %d dancers with a WSDC role history"
          % (len(KNOWN_PROS), len(ROLE_HISTORY)), flush=True)

    all_rows = []
    n_couples = 0  # numbers couple_key: the two rows one scraped couple entry split into ([134])
    for source, rows in rows_by_source.items():
        print("%s: %d raw rows" % (source, len(rows)), flush=True)
        if source == "worlddanceregistry":
            prelim_rounds = wdr_prelim_rounds(rows)
            for row in rows:
                row["round_bucket"] = wdr_round(row, prelim_rounds)
        native_id_fn = NATIVE_ID_FN[source]
        slots_fn = SLOTS_FN[source]
        for row in rows:
            native_id = native_id_fn(row.get("source_url", "") or "")
            wsdc_key = crosswalk.get((source, native_id))
            if wsdc_key and wsdc_key[0]:
                wsdc_event_id, wsdc_event_date = wsdc_key
                # the id keeps WSDC's own "Month YYYY" wording, e.g. "wsdc:96:June 2024"
                event_edition_id = "wsdc:%s:%s" % (wsdc_event_id, wsdc_event_date.strftime("%B %Y"))
            else:
                event_edition_id = "%s:%s" % (source, native_id)
                wsdc_event_id, wsdc_event_date = None, None
            # scoring.dance's printed ids, by name -- for contested names ([109])
            printed, printed_pos, collide = {}, [], False
            if source == "scoringdance" and row.get("wsdc_ids"):
                couple = split_couple(row["competitors"] or "")
                slot_names = couple or [norm_name(row["competitors"] or "")]
                printed = {n: w for n, w in zip(slot_names, row["wsdc_ids"]) if w}
                # by position too: two unreadable names share one key ([134])
                printed_pos, collide = list(row["wsdc_ids"]), len(set(slot_names)) < len(slot_names)
            # danceconvention: the round scoresheet's spelling of a name the page
            # spells differently -- tried only when the page's spelling doesn't
            # resolve to a wscid (DECISIONS.md [121])
            alt = {}
            if row.get("alt_competitors"):
                page, sheet = split_couple(row["competitors"] or ""), split_couple(row["alt_competitors"])
                pairs = zip(page, sheet) if page and sheet else [(norm_name(row["competitors"] or ""),
                                                                   norm_name(row["alt_competitors"]))]
                alt = {p: s for p, s in pairs if p != s}
            # an optional 8th field is `proam_side` (DECISIONS.md [94])
            slots = slots_fn(row)
            n_couples += 1
            couple_key = "%s:%d" % (source, n_couples)
            positional = collide and len(slots) == len(printed_pos) and not PRO_AM_RE.search(row.get("division") or "")
            for idx, (bucket, level, role, place, raw_name, callback, partner_raw_name, *side) in enumerate(slots):
                page_raw = raw_name
                raw_name, partner_raw_name = strip_name_note(raw_name), strip_name_note(partner_raw_name)  # [144]
                page_name = None
                if source == "danceconvention":  # the scoresheet's dancer, where only they are backed ([141])
                    def sheet_for(name):
                        # never trade a page name that resolves for a scoresheet spelling that doesn't
                        # ("fadzli jumahat" / "muhamad fadzli bin jumahat")
                        sn = SHEET_NAMES.get((row.get("source_url"), row.get("division"), norm_name(name or "")))
                        if sn and resolve_identity(sn, aliases).startswith("n:") and \
                                not resolve_identity(name, aliases).startswith("n:"):
                            return None
                        return sn
                    sheet_name = sheet_for(raw_name)
                    if sheet_name:
                        page_name, raw_name = raw_name, sheet_name
                    partner_raw_name = sheet_for(partner_raw_name) or partner_raw_name
                base = resolve_identity(raw_name, aliases)
                stated = explicit_id(raw_name, base, printed, contradicted, native_id)
                identity = alt_fallback(stated, raw_name, alt, aliases)
                name_key = norm_name(raw_name) if raw_name else ""
                wid = printed_pos[idx] if positional else printed.get(name_key)
                seen = (wid, contradicted.get((native_id, name_key, wid)))  # the printed id, WSDC's dancer in its slot if contradicted
                how = "explicit" if stated != base else "alt" if identity != stated else "alias"
                taken, relation = printed_id_for_unresolved(identity, raw_name, *seen)
                if taken:
                    identity, how = taken, "printed:" + relation
                info = row_identity_info(identity, raw_name, how, alt.get(name_key, ""), source, native_id, *seen)
                if page_name:
                    info["detail"] = ((info.get("detail") + "; ") if info.get("detail") else "") + \
                        "the page names %s here; its scoresheet, backed by the contest's earlier sheets or WSDC, names %s" \
                        % (page_name, raw_name)
                    II.add_alternative(info, resolve_identity(page_name, aliases), "page_name_differs",
                                       "the page names %s" % page_name, identity)
                partner_identity = (explicit_id(partner_raw_name, resolve_identity(partner_raw_name, aliases),
                                                printed, contradicted, native_id) if partner_raw_name else "")
                if partner_raw_name:
                    partner_identity = alt_fallback(partner_identity, partner_raw_name, alt, aliases)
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
                    # the place as the scoring source gives it ([153]): a danceconvention
                    # final's tie as its scoresheet prints it ("5-6"), else the place
                    "scoresheet_place": (row.get("place_range") if source == "danceconvention" and bucket == "final"
                                         and row.get("place_range") else
                                         str(place) if place not in (None, "") else ""),
                    "callback": callback or "",
                    # the name as results show it, notes and stray digits taken out ([217])
                    "identity": identity, "raw_name": clean_name(raw_name) if raw_name else raw_name,
                    "row_info": {"identity": info},
                    "partner_identity": partner_identity, "partner_name": clean_name(partner_raw_name) or "",
                    "couple_key": couple_key if partner_raw_name else "",
                    "judge_marks": row.get("judge_marks", "") or (SHEET_MARKS.get(
                        (row.get("source_url"), row.get("division"), norm_name(raw_name or ""), bucket), "")
                        if page_name else ""),
                    "source": source, "source_url": row.get("source_url", ""),
                    "proam_side": side[0] if side else "",
                })
                rec = all_rows[-1]  # how role and round were inferred, when they were ([145])
                # what the page itself says, where we show something else ([148])
                if row.get("origin"):
                    II.section(rec, "source", method=row["origin"])
                if row.get("page_competitors"):
                    II.section(rec, "source", page_text=row["page_competitors"])
                # danceconvention, scoresheet-first ([149]): where the page says otherwise
                if row.get("sheet_competitors"):
                    II.section(rec, "source", sheet_text=row["sheet_competitors"])
                if row.get("page_place") is not None:
                    II.section(rec, "result", page_place=row["page_place"])
                ps = place_source(source, bucket, callback, place, row)
                if ps:
                    II.section(rec, "result", place_source=ps)
                if row.get("place_range"):  # a tie the scoresheet prints as a range ([151])
                    II.section(rec, "result", place_range=row["place_range"])
                if row.get("page_callback") is not None:
                    II.section(rec, "result", page_callback=row["page_callback"] or "(blank)")
                if page_raw != raw_name and not page_name:
                    if re.search(r"\bdq\b", page_raw or "", re.I):  # a disqualification is about the result ([148])
                        II.section(rec, "result", method="disqualified: the page notes a DQ ([144])", page_note=page_raw)
                    else:
                        II.section(rec, "source", page_name=page_raw)
                if page_name:
                    II.section(rec, "source", page_name=page_name)
                if source == "scoringdance" and is_redacted(page_raw or ""):
                    II.section(rec, "source", method="blurred on the page ([137])")
                if row.get("role_source") and rec["role"]:
                    II.section(rec, "role", method=row["role_source"])
                elif side and side[0] and not proam_am_role(row.get("division") or ""):
                    II.section(rec, "role", method="Pro-Am with no role named: from known pros and WSDC role "
                                                   "histories ([90]-[94])")
                note = round_note(source, row, bucket)
                if note:
                    II.section(rec, "round", method=note, page_label=row.get("division"))

    n_finals = ranked_single_rounds_are_finals(all_rows)
    print("one-round contests ranking everyone with no callbacks, now finals (DECISIONS.md [130]): %d rows"
          % n_finals, flush=True)
    rescued = rescue_unmatched_events(all_rows)
    n_placing = placing_ids(all_rows, wsdc_slots)
    print("contested names: %d, %d identities from WSDC placings" % (len(ROW_LEVEL), n_placing), flush=True)
    catalog.save("event_crosswalk_rescued", rescued)
    print("crosswalk second chance: %d events matched by WSDC-id overlap -- %s"
          % (len(rescued), ", ".join("%s -> WSDC %s %s" % (x["scraped_event_name"], x["matched_wsdc_event_id"],
                                                          x["matched_wsdc_event_date"].strftime("%B %Y")) for x in rescued)),
          flush=True)

    relabel_missing_prelims(all_rows)
    note_missing_from_next_round(all_rows)
    mark_ambiguous(all_rows)
    merge_name_variants(all_rows)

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
    # Every row counts, Pro-Am pros too ([156], Todd: rows match intuition better than
    # distinct competitors) -- it was amateurs only, each pro taking its partners' count ([94]).
    group_counts = Counter(
        (r["source"], r["event_edition_id"], r["raw_division"], r["round"], r["role"]) for r in all_rows)
    for r in all_rows:
        r["total_competitors"] = group_counts[
            (r["source"], r["event_edition_id"], r["raw_division"], r["round"], r["role"])]

    for r in all_rows:
        r["row_info"] = II.dumps(r["row_info"])
    catalog.save("normalized_results", all_rows)
    print("normalized rows: %d" % len(all_rows))
    print("wrote %s" % OUT)


if __name__ == "__main__":
    main()
