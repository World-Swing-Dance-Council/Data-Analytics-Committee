"""Stage 2 of the merge/clean pipeline (DECISIONS.md [49] -- split out of
what used to be one file, Modelling/merge_sources.py): resolve identity
conflicts BETWEEN the four scraped platforms, then merge in WSDC's own
placement records as a genuine fifth source. Reads normalized_results.csv
(this folder, produced by normalize_sources.py) plus wsdc_placements.csv/
wsdc_dancers.csv, and writes:

  merged_results.csv   every row after cross-source conflict resolution
                       and the WSDC merge -- not yet carrying
                       competition_bucket (see calculated_fields.py, this
                       folder, for that last step).
  merge_conflicts.csv  finals slots where two sources name a DIFFERENT
                       dancer and WSDC has no placement record to settle
                       it, OR WSDC and a scraped source both gave a
                       specific, DIFFERENT numeric place.

## Cross-source overlap: Todd's rule -- WSDC is the one source of truth

Since the crosswalk already proved some events were scraped by more than
one platform, rows are grouped into "slots" -- (event_edition_id,
division, round, role, place) for finals, where WSDC's own placement
records exist to adjudicate -- but ONLY for rows whose division is a real,
WSDC-recognized one (WSDC_RECOGNIZED_DIVISIONS in constants.py); a
Strictly or Pro-Am final with two sources disagreeing is simply never
checked, both rows kept as-is, since there both is no WSDC data to
adjudicate with and no confirmed-WSDC file for such a row to belong to in
the first place. Restricted to finals for the same reason
dancer_identity.py's triangulation was: WSDC's placements are
points-earning results, not prelim rankings. Per Todd's explicit rule
("the only source of truth is wsdc... otherwise let me look at the
conflicts"):
  - If only one source covers a slot, or every source covering it agrees
    on the identity, keep it -- no conflict.
  - If sources DISAGREE on who occupies a slot, and WSDC has a placement
    record for that exact (event, division, role, place), WSDC's own
    wscid wins outright -- not a vote, not a majority, the registry says
    who was there.
  - If sources disagree and WSDC has no record for that slot, it is
    written to merge_conflicts.csv and excluded from merged_results.csv
    rather than guessed.

Prelim/semi rows are never deduplicated by place at all (several sources
use raw row order rather than a judged rank for non-final rounds) -- kept
as-is, one row per source per prelim appearance.

## WSDC as a fifth source

WSDC's own placement records (wsdc_placements.csv) are joined in as a
genuine fifth source -- both flagging overlap with scraped rows AND
adding brand-new rows for placements no scraper ever captured (including
whole events with zero scraped coverage). `result_from_wsdc` /
`result_from_other_source` mark which side(s) actually produced a row.

The join key is (wsdc_event_id, wsdc_event_date, division_abbr, role,
wscid) -- identity, NOT place. This matters: WSDC records a "finalist,
no numeric rank" result as "F", while a scraped source for the very same
final often has an actual number. Joining on identity means those two
are correctly recognized as the SAME result rather than a mismatch; place
then prefers whichever side is actually numeric (Todd's explicit rule:
"if wsdc has f and the other source has 11, keep 11"). `points` comes
from WSDC only.

Only final-round rows whose division TEXT is WSDC-recognized
(`is_recognized`, an intermediate candidate signal, not proof of
confirmation) with a resolved REAL wscid (not a provisional `n:<slug>` or
the `redacted` placeholder) on an already WSDC-crosswalked event are
eligible to attempt the join at all. wsdc_placements.csv also carries
1,551 Lindy results (of 198,939) mixed in with West Coast Swing; those
are filtered out before the join.

`callback` (DECISIONS.md [59], a scraped-source concept -- each round's
own advancement signal, Y/A1/A2/A3/N) passes through unchanged from
normalized_results.csv for every row that came from a scraped source, and
is blank for a brand-new WSDC-only row appended below -- WSDC's own
placement records carry no such thing, only a final standing.
`total_competitors` (DECISIONS.md [61], field size for this role/round)
is the same story -- passed through unchanged, blank for a WSDC-only row.

`wsdc_result` (DECISIONS.md [62]): WSDC's own raw `result` value
(wsdc_placements.csv's own column, e.g. a number or `"F"`), verbatim,
whenever this row matched a WSDC finals record -- blank otherwise
(including for an eligible row with no WSDC match, same as `points`).
Distinct from `place` on purpose: `place` follows the "keep whichever
side is more specific" rule above (an `"F"` vs `11` slot ends up showing
`11` in `place`), so `wsdc_result` is the only column that always shows
literally what WSDC itself recorded, even when `place` shows something
else.

`wsdc_division` (DECISIONS.md [63]): `division`'s own abbreviation
(`ADV`, ...) translated to WSDC's full name (`"Advanced"`, ...), added
alongside `division` rather than replacing it -- `division` itself stays
the abbreviation here on purpose, since calculated_fields.py's
competition_bucket lookup compares on it, and translating it this early
would break that.

`partner_name` / `partner_identity` (DECISIONS.md [65]): normalize_sources.py
already captures these from a scraped source's own pairing text where one
exists, passed through unchanged here. For a row with NO scraped partner
at all -- most commonly a brand-new WSDC-only row, which has no scraped
page to have captured one from in the first place -- this file backfills
both from WSDC's own placement records instead, matching
(wsdc_event_id, wsdc_event_date, division, OPPOSITE role, place) against
`wsdc_finals` (the same unambiguous-only index `load_wsdc_finals_index()`
already builds for the identity-conflict tiebreak above). Verified live
against the whole WSDC placements corpus before shipping: 97.7% of
finals rows have exactly one opposite-role person at that same slot (a
real, confident partner); the rest are either a genuinely asymmetric
field (no one on the other side placed at that exact number -- 2.1%) or
a real tie (more than one candidate, can't tell which pairs with which
from place alone -- 0.3%) -- both left blank rather than guessed, same
principle as every other ambiguous case in this pipeline.

Usage: py merge_wsdc.py
"""
import os
import re
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))  # the repo root: config.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))  # Data Modelling: catalog.py
import config  # noqa: E402
import catalog  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "crosswalks"))  # dancer_identity
from constants import (  # noqa: E402
    load_wsdc_index, load_division_names, WSDC_RECOGNIZED_DIVISIONS)
import identity_info as II  # noqa: E402

MERGED_OUT = catalog.path("merged_results")
CONFLICTS_OUT = catalog.path("merge_conflicts")


def load_wsdc_finals_index():
    """(event_id, event_date, division_abbr, role, place) -> wscid, West
    Coast Swing numeric results only (a non-numeric 'F' result carries no
    rank to key on; Lindy shares the same division_abbr/role/place slot
    space and would otherwise be eligible as a false tiebreak answer)."""
    index = {}
    for r in catalog.load("wsdc_placements"):
        if r["dance_style"] != "West Coast Swing" or not (r["result"] or "").isdigit():
            continue
        key = (r["event_id"], r["event_date"], r["division_abbr"], r["role"], int(r["result"]))
        index.setdefault(key, set()).add(r["wscid"])
    return {k: v for k, v in index.items() if len(v) == 1}  # only unambiguous WSDC slots are useful as a tiebreak


def load_wsdc_names():
    """wscid -> 'First Last', for labeling brand-new WSDC-only rows that
    have no scraped competitor_name to fall back on."""
    return {r["wscid"]: ("%s %s" % (r["first_name"], r["last_name"])).strip()
            for r in catalog.load("wsdc_dancers")}


OPPOSITE_ROLE = {"leader": "follower", "follower": "leader"}


def wsdc_partner(wsdc_finals, wsdc_names, event_id, event_date, division_abbr, role, place, own_wscid):
    """(partner_identity, partner_name) from WSDC's own placement records
    (DECISIONS.md [65]) -- whoever `wsdc_finals` unambiguously has on the
    OPPOSITE role at this exact (event, division, place), or ("", "") when
    that's not a single, confident answer (no one on that side at all, a
    genuine tie, or no role to oppose in the first place -- role isn't
    "leader"/"follower")."""
    opp = OPPOSITE_ROLE.get(role)
    if not opp or not place or not str(place).isdigit():
        return "", ""
    candidates = wsdc_finals.get((event_id, event_date, division_abbr, opp, int(place)))
    if not candidates:
        return "", ""
    partner_id = next(iter(candidates))
    if partner_id == own_wscid:
        return "", ""  # defensive -- wsdc_finals is keyed by role, so this
        # shouldn't be reachable, but never claim someone partnered themselves
    return partner_id, wsdc_names.get(partner_id, "")


def wsdc_join_key(r):
    """This row's WSDC join key (see "WSDC as a fifth source" above), or
    None when the row isn't eligible to join at all."""
    eligible = (
        r["round"] == "final"
        and r["is_recognized"]
        and r["role"]
        and r["event_edition_id"].startswith("wsdc:")
        and II.is_wscid(r["identity"])
    )
    if not eligible:
        return None
    return (r["wsdc_event_id"], r["wsdc_event_date"], r["division"], r["role"], r["identity"])


def wsdc_displaced_rows(merged_out, wsdc_index):
    """Indices (into merged_out) of rows that must NOT take their WSDC
    placement, because another scraped competition has the better claim
    to it (DECISIONS.md [74]). The join key has no notion of WHICH scraped
    competition a row came from, only its division code, so a dancer who
    made two finals sharing one code at the same event (a real J&J final
    next to a parallel or mislabeled one) would otherwise get WSDC's result
    and points attached twice. When one placement is claimed from more than
    one competition -- (source, event_edition_id, raw_division, role) --
    only the competition that matched the most WSDC placements overall
    (i.e. the one that is demonstrably WSDC's own) keeps it; ties keep the
    first in input order. Claims from WITHIN one competition (the same
    wscid twice in one final) are not this function's business -- see
    same_dancer_join_rows().
    Upstream fixes ([73]'s divisionType check, [74]'s CSDC/AANCE exclusions
    and one-to-one event crosswalk) leave no live case for this to decide
    -- it's a backstop, and main() reports how many rows it displaced."""
    claims = defaultdict(list)
    for i, r in enumerate(merged_out):
        key = wsdc_join_key(r)
        if key and key in wsdc_index:
            claims[key].append(i)

    def competition(i):
        r = merged_out[i]
        return (r["source"], r["event_edition_id"], r["raw_division"], r["role"])

    comp_hits = defaultdict(int)
    for idxs in claims.values():
        for c in {competition(i) for i in idxs}:
            comp_hits[c] += 1
    displaced = set()
    for idxs in claims.values():
        comps = list(dict.fromkeys(competition(i) for i in idxs))
        if len(comps) < 2:
            continue
        winner = max(comps, key=lambda c: comp_hits[c])
        displaced.update(i for i in idxs if competition(i) != winner)
    return displaced


def same_dancer_join_rows(merged_out, wsdc_index, displaced):
    """{join key: the one row index that takes that WSDC placement}.

    A dancer can place twice in one final -- short of leaders, an All-Star
    or Champions final has someone dance with two partners (e.g. 1st and
    4th). Both rows share one join key, since the key is identity, not
    place. Letting every such row join gave the second row WSDC's place
    as a "place conflict" and dropped it (169 of 171 place conflicts, each
    one agreeing with the dancer's OTHER row), or, with an "F", attached
    WSDC's points twice. Only one row takes the placement: the one whose
    place matches WSDC's, else the first; the others stay plain scraped
    rows. DECISIONS.md [87]."""
    rows_by_key = defaultdict(list)
    for i, r in enumerate(merged_out):
        key = wsdc_join_key(r)
        if key and key in wsdc_index and i not in displaced:
            rows_by_key[key].append(i)
    joins = {}
    for key, idxs in rows_by_key.items():
        wsdc_place = wsdc_index[key]["result"]
        same_place = [i for i in idxs if wsdc_place.isdigit()
                      and merged_out[i]["place"] is not None
                      and int(merged_out[i]["place"]) == int(wsdc_place)]
        joins[key] = (same_place or idxs)[0]
    return joins


def _hidden(name):
    return not name or bool(re.match(r"^[*\s]+$", str(name)))


def merge_evidenced_spellings(rows, wsdc_names):
    """A name key that is a spelling of a WSDC dancer whose own explicit rows carry its exact name joins
    that dancer (DECISIONS.md [236]). [234]'s name-variant merge (normalize_sources.py) never folds two
    identities seen at the same event -- but where WSDC's record of a final, or the id the page printed,
    puts the id on a row named "Chris Pirkle", that name's prelims under `n:chris_pirkle` at the same
    event are the same dancer. Folded when: exactly one WSDC id's explicit rows (basis explicit_page or
    explicit_wsdc) carry the key's name; the name is names_alike() the id's registered name, middle names
    not differing; the two never danced in the same round; their main roles (80%+ of rows) agree where
    both have one; and Todd hasn't said they're different people. A name that isn't a spelling (a married
    or chosen name) is queued for Todd instead (calculated_fields.append_evidence_name_candidates).
    In place; returns the keys folded."""
    from dancer_identity import NICKNAMES, load_nicknames, load_confirmed, names_alike, norm_name
    if not NICKNAMES:
        NICKNAMES.update(load_nicknames())
    confirmed = load_confirmed()
    skey = lambda n: " ".join(sorted(norm_name(n or "").split()))  # noqa: E731
    reg = {w: norm_name(n) for w, n in wsdc_names.items()}
    evidence = defaultdict(set)   # sorted name -> WSDC ids whose explicit scraped rows carry it
    rounds, roles, key_names = defaultdict(set), defaultdict(Counter), defaultdict(Counter)
    for r in rows:
        ident = r["identity"] or ""
        rounds[ident].add((r["event_edition_id"], r["source"], r["raw_division"], r["division"], r["round"], r["role"]))
        if r["role"] in ("leader", "follower"):
            roles[ident][r["role"]] += 1
        if ident.startswith("n:"):
            key_names[ident][norm_name(r["raw_name"] or "")] += 1
        elif ident.isdigit() and r["source"] and r["row_info"].get("identity", {}).get("basis") in ("explicit_page", "explicit_wsdc"):
            k = skey(r["raw_name"])
            if k and k != skey(reg.get(ident)):
                evidence[k].add(ident)

    def main_role(ident):
        c = roles.get(ident)
        if not c:
            return None
        role, n = c.most_common(1)[0]
        return role if n >= 0.8 * sum(c.values()) else None

    def middles_differ(a, b):
        ma, mb = [x for x in a[1:-1] if len(x) > 1], [x for x in b[1:-1] if len(x) > 1]
        return bool(ma and mb and not set(ma) & set(mb))

    target = {}
    for key, ns in key_names.items():
        name = ns.most_common(1)[0][0]
        ids = evidence.get(skey(name), set())
        if len(ids) != 1:
            continue
        w = next(iter(ids))
        a, b = name.split(), (reg.get(w) or "").split()
        if len(a) < 2 or len(b) < 2 or not names_alike(a, b) or middles_differ(a, b):
            continue
        if rounds[key] & rounds[w] or (main_role(key) and main_role(w) and main_role(key) != main_role(w)):
            continue
        if confirmed.get((name, w)) == "different people":
            continue
        target[key] = w
    for r in rows:
        new = target.get(r["identity"])
        if new:
            info = r["row_info"].setdefault("identity", {})
            info.update(method="name_variant", basis="inferred",
                        detail="'%s' here; WSDC %s's own rows carry this name (its id printed, or WSDC's "
                               "record), and it is a spelling of %s ([236])" % (r["raw_name"], new, wsdc_names.get(new) or new))
            r["identity"] = new
        if r.get("partner_identity") in target:
            r["partner_identity"] = target[r["partner_identity"]]
    return target


def merge_hidden_finalists(rows):
    """A scraped final row whose name the platform hid ("******* *******") and
    WSDC's record of the same placing were two rows for one result (DECISIONS.md
    [120]): Odyssey West Coast Swing 2024 Novice had a hidden 3rd and 5th beside
    WSDC-only Stephanie Wray (3rd) and Aimee Vulinovich (5th). Hidden names are
    kept out of name matching (the placeholder is one shared string), so the
    merge never joined them. Merged when, for one WSDC-pointed final (edition,
    division, role, place): the hidden row is the ONLY scraped row in that
    placing, WSDC has exactly one record there not already on a scraped row, and
    -- if both name a partner -- the partners agree. The hidden row takes WSDC's
    id, name, points and result; the WSDC-only row is dropped; a scraped partner
    row that pointed at the hidden name points at this dancer. In place; returns
    how many merged."""
    scraped, wsdc = defaultdict(list), defaultdict(list)
    for i, r in enumerate(rows):
        if r["round"] != "final" or not r["division"] or r["role"] not in ("leader", "follower") \
                or not str(r["place"] or "").isdigit():
            continue
        key = (r["event_edition_id"], r["division"], r["role"], int(r["place"]))
        (scraped if r["source"] else wsdc)[key].append(i)
    other = {"leader": "follower", "follower": "leader"}
    drop, merged = set(), 0
    for key, w in wsdc.items():
        s = scraped.get(key, [])
        if len(w) != 1 or len(s) != 1 or rows[s[0]]["identity"] != "redacted":
            continue
        sr, wr = rows[s[0]], rows[w[0]]
        sp, wp = sr.get("partner_name"), wr.get("partner_name")
        if not _hidden(sp) and wp and sp.strip().lower() != wp.strip().lower():
            continue
        sr["identity"], sr["raw_name"] = wr["identity"], wr["raw_name"]
        sr["row_info"]["identity"] = II.new("hidden_finalist", "explicit_wsdc",
                                     "hidden name; WSDC's one record in this final placing")
        sr["points"], sr["wsdc_result"], sr["result_from_wsdc"] = wr["points"], wr["wsdc_result"], True
        if _hidden(sp) and wr.get("partner_name"):
            sr["partner_name"], sr["partner_identity"] = wr["partner_name"], wr["partner_identity"]
        partners = [rows[i] for i in scraped.get(key[:2] + (other[key[2]], key[3]), [])
                    if _hidden(rows[i].get("partner_name")) and rows[i].get("partner_name")]
        if len(partners) == 1:
            partners[0]["partner_name"], partners[0]["partner_identity"] = sr["raw_name"], sr["identity"]
        drop.add(w[0])
        merged += 1
    rows[:] = [r for i, r in enumerate(rows) if i not in drop]
    return merged


def merge_loose_ends(rows):
    """The one loose end left on each side of a final are one result (DECISIONS.md
    [129]). For one WSDC-pointed final (edition, division, role): exactly ONE
    scraped row still has no wscid (an n: name, hidden or unreadable), WSDC has
    exactly ONE record not on any scraped row, and no other scraped row with a
    wscid WSDC doesn't place could be this record's (a name not "nothing alike" --
    [126]'s couple listed the other way round). Merged when the
    places fit (the same, or WSDC's 'F' with the scraped place below every place
    WSDC ranked), the partners don't disagree where both are wscids, the names
    aren't "nothing alike" (a hidden or unreadable name has none to compare) and
    Todd hasn't said they're different people. MADjam 2026 Novice: "lane mattox"
    1st beside WSDC's Carolin Mattox 1st, both partnered by Sayan Chattopadhyay.
    The scraped row takes WSDC's id, points and result (and WSDC's name and
    partner when it had none); the WSDC-only row is dropped; a scraped partner row
    at that place pointing at the old identity points at this dancer. Unlike
    dancer_identity.loose_end_votes(), which credits the name everywhere when the
    names are alike, this reaches only the final row. Every candidate final is
    recorded in identity_info (loose_end / loose_end_skipped). In place; returns how many
    merged."""
    from dancer_identity import NICKNAMES, load_nicknames, load_confirmed, build_wsdc_name_parts, \
        name_relation, norm_name
    if not NICKNAMES:
        NICKNAMES.update(load_nicknames())
    name_parts, confirmed = build_wsdc_name_parts(), load_confirmed()

    finals = defaultdict(lambda: {"loose": [], "wsdc": [], "unjoined": [], "ranked": []})
    for i, r in enumerate(rows):
        if (r["round"] != "final" or r["role"] not in ("leader", "follower")
                or r["division"] not in WSDC_RECOGNIZED_DIVISIONS or not r["event_edition_id"].startswith("wsdc:")):
            continue
        f = finals[(r["event_edition_id"], r["division"], r["role"])]
        if r["result_from_wsdc"] and str(r.get("wsdc_result") or "").isdigit():
            f["ranked"].append(int(r["wsdc_result"]))
        if not r["source"]:
            f["wsdc"].append(i)
        elif not r.get("is_recognized"):
            continue
        elif r["identity"] == "redacted" or II.unresolved(r["identity"]):  # n: or ambiguous: ([159])
            f["loose"].append(i)
        elif not r["result_from_wsdc"]:
            f["unjoined"].append(norm_name(r["raw_name"] or ""))
    other = {"leader": "follower", "follower": "leader"}
    by_slot = defaultdict(list)  # (edition, division, role, place) -> scraped row indices
    for i, r in enumerate(rows):
        if r["source"] and r["round"] == "final" and r["place"] is not None:
            by_slot[(r["event_edition_id"], r["division"], r["role"], str(r["place"]))].append(i)

    drop = set()
    for (edition, division, role), f in finals.items():
        if len(f["loose"]) != 1 or len(f["wsdc"]) != 1:
            continue
        sr, wr = rows[f["loose"][0]], rows[f["wsdc"][0]]
        w, place, result = wr["identity"], sr["place"], str(wr["place"] or "")
        hidden = sr["identity"] in ("redacted", "n:unknown") or _hidden(sr["raw_name"])
        relation = "hidden name" if hidden else (
            name_relation(norm_name(sr["raw_name"]), *name_parts[w]) if w in name_parts else "not a WSDC id")
        decision = confirmed.get((norm_name(sr["raw_name"] or ""), w))
        sp, wp = sr.get("partner_identity") or "", wr.get("partner_identity") or ""
        if w not in name_parts or any(name_relation(n, *name_parts[w]) != "nothing alike" for n in f["unjoined"]):
            outcome = "skipped: a dancer here with a wscid WSDC doesn't place could be this record's"
        elif place is None or not (result.isdigit() and int(result) == int(place)
                                   or result == "F" and int(place) > max(f["ranked"] or [0])):
            outcome = "skipped: places don't fit"
        elif sp and wp and II.is_wscid(sp) and sp != wp:
            outcome = "skipped: partners disagree"
        elif decision == "different people":
            outcome = "skipped: confirmed different people"
        elif relation in ("nothing alike", "not a WSDC id") and decision != "same person":
            outcome = "skipped: %s" % relation
        else:
            outcome = "merged"
        if outcome != "merged":
            II.add_alternative(sr["row_info"]["identity"], w, "loose_end_skipped", "%s (%s)" % (outcome[9:], relation),
                               sr["identity"])
            II.add_alternative(wr["row_info"]["identity"], sr["identity"], "loose_end_skipped",
                               "%s (%s)" % (outcome[9:], relation), w)
            continue
        old = sr["identity"]
        info = II.new("loose_end", "explicit_wsdc", "the final's one unresolved row beside WSDC's one unmatched "
                      "record; names: %s" % relation)
        II.carry_alternatives(sr["row_info"]["identity"], info, w)
        sr["row_info"]["identity"] = info
        sr["identity"], sr["points"], sr["wsdc_result"], sr["result_from_wsdc"] = w, wr["points"], wr["wsdc_result"], True
        if hidden:
            sr["raw_name"] = wr["raw_name"]
        if (not sr.get("partner_name") or _hidden(sr.get("partner_name"))) and wr.get("partner_name"):
            sr["partner_name"], sr["partner_identity"] = wr["partner_name"], wr["partner_identity"]
        partners = [rows[i] for i in by_slot.get((edition, division, other[role], str(place)), [])
                    if rows[i].get("partner_identity") == old or (hidden and _hidden(rows[i].get("partner_name"))
                                                                    and rows[i].get("partner_name"))]
        if len(partners) == 1:
            partners[0]["partner_identity"], partners[0]["partner_name"] = w, sr["raw_name"]
        drop.add(f["wsdc"][0])
    rows[:] = [r for i, r in enumerate(rows) if i not in drop]
    return len(drop)


SAME_SLOT_MAX_F = 2  # 'F' records / unmatched page rows in one final, at most, to pair them all up
SAME_SLOT_MERGE_RELATIONS = ("same", "surname differs", "first name differs", "surname only", "hidden name")


def same_slot_pairs(rows, by_name=False):
    """[(WSDC record, [page rows that could be it])] for every WSDC-pointed
    final (edition, division, role) where WSDC records someone no scraped row
    took. "Could be it": a page row that didn't take a WSDC placement, at
    WSDC's place; for an 'F' record, below every place WSDC ranked -- and only
    when the final has at most SAME_SLOT_MAX_F such records and as many such
    rows, so a big unmatched field isn't paired every way. by_name: every row
    below for an 'F' record however many there are -- merge_same_slot() then
    takes only an ambiguous row of exactly WSDC's name ([165])."""
    finals = defaultdict(lambda: {"wsdc": [], "page": [], "ranked": []})
    for r in rows:
        if (r["round"] != "final" or r["role"] not in ("leader", "follower")
                or r["division"] not in WSDC_RECOGNIZED_DIVISIONS or not r["event_edition_id"].startswith("wsdc:")):
            continue
        f = finals[(r["event_edition_id"], r["division"], r["role"])]
        if r["result_from_wsdc"] and str(r.get("wsdc_result") or "").isdigit():
            f["ranked"].append(int(r["wsdc_result"]))
        if not r["source"]:
            f["wsdc"].append(r)
        elif r.get("is_recognized") and not r["result_from_wsdc"] and r["place"] is not None:
            f["page"].append(r)
    pairs = []
    for f in finals.values():
        if not f["wsdc"] or not f["page"]:
            continue
        top = max(f["ranked"] or [0])
        unranked = [w for w in f["wsdc"] if not str(w["place"]).isdigit()]
        below = [p for p in f["page"] if int(p["place"]) > top]
        for w in f["wsdc"]:
            if str(w["place"]).isdigit():
                cands = [p for p in f["page"] if int(p["place"]) == int(w["place"])]
            elif by_name or (len(unranked) <= SAME_SLOT_MAX_F and len(below) <= SAME_SLOT_MAX_F):
                cands = below
            else:
                cands = []
            if cands:
                pairs.append((w, cands))
    return pairs


def merge_same_slot(rows):
    """A WSDC record no row took and the page's row in the same final slot are
    one result when each is the other's only candidate (same_slot_pairs()) and
    the names relate or the page's is hidden (DECISIONS.md [134]; Todd's
    choice) -- MADjam 2022 Newcomer: WSDC's Helene Horowitz 20361 ('F') and the
    page's helene horowitz, 10th, whose name had resolved to 3478. WSDC's id
    wins: the row takes WSDC's id, points and result, and keeps the id the page
    had as an alternative (page_resolved_id); the WSDC-only row is dropped.
    Partners that are both wscids must agree. Pairs whose names have nothing
    alike stay two rows, cross-linked by same_slot_alternatives(). In place;
    returns how many merged."""
    from dancer_identity import NICKNAMES, load_nicknames, load_confirmed, build_wsdc_name_parts, \
        name_relation, norm_name
    if not NICKNAMES:
        NICKNAMES.update(load_nicknames())
    name_parts, confirmed = build_wsdc_name_parts(), load_confirmed()

    def exact(w, p):  # the page row is exactly WSDC's name for this dancer
        return (w["identity"] in name_parts and not _hidden(p["raw_name"])
                and name_relation(norm_name(p["raw_name"] or ""), *name_parts[w["identity"]]) == "same")
    # each record's candidates: its one page row in the slot; else, of several (two 'F' records
    # and two rows below, or a bigger field), the one AMBIGUOUS row ([159]) of exactly its name ([165])
    slot = {id(w): cands for w, cands in same_slot_pairs(rows)}
    pairs = []
    for w, cands in same_slot_pairs(rows, by_name=True):
        named = [p for p in cands if p["identity"].startswith("ambiguous:") and exact(w, p)]
        pairs.append((w, slot[id(w)] if len(slot.get(id(w), ())) == 1 else named if len(named) == 1 else []))
    claims = Counter(id(p) for _, cands in pairs for p in cands)
    drop = set()
    for w, cands in pairs:
        if len(cands) != 1 or claims[id(cands[0])] != 1 or w["identity"] not in name_parts:
            continue
        p = cands[0]
        key = norm_name(p["raw_name"] or "")
        hidden = p["identity"] in ("redacted", "n:unknown") or _hidden(p["raw_name"])
        relation = "hidden name" if hidden else name_relation(key, *name_parts[w["identity"]])
        decision = confirmed.get((key, w["identity"]))
        sp, wp = p.get("partner_identity") or "", w.get("partner_identity") or ""
        if (decision == "different people" or (relation not in SAME_SLOT_MERGE_RELATIONS and decision != "same person")
                or (sp and wp and II.is_wscid(sp) and sp != wp)):
            continue
        old_id, old_info = p["identity"], p["row_info"]["identity"]
        by_name = len(slot.get(id(w), ())) != 1
        info = II.new("wsdc_record", "explicit_wsdc", (
            "WSDC's record of this final, the page's one row of exactly its name (%s, %s)" if by_name else
            "WSDC's record in this final slot (%s, %s); names: %s") % ((w["raw_name"], w["place"]) + (() if by_name else (relation,))))
        if II.is_wscid(old_id):
            II.add_alternative(info, old_id, "page_resolved_id", "the page's name resolved to this id", w["identity"])
        II.carry_alternatives(old_info, info, w["identity"])
        p["identity"], p["row_info"]["identity"] = w["identity"], info
        p["points"], p["wsdc_result"], p["result_from_wsdc"] = w["points"], w["wsdc_result"], True
        if hidden:
            p["raw_name"] = w["raw_name"]
        if not p.get("partner_name") and w.get("partner_name"):
            p["partner_name"], p["partner_identity"] = w["partner_name"], w["partner_identity"]
        drop.add(id(w))
    rows[:] = [r for r in rows if id(r) not in drop]
    return len(drop)


def spread_in_competition(rows):
    """A name WSDC's record settles in a final (wsdc_record, [134]/[165]; wsdc_placing, [111])
    is the same dancer in that competition's earlier rounds: its ambiguous rows ([159])
    at the same event, source, division and role take the final's id ([165]; Todd: Go
    West Swingfest 2026's james knight -- only ambiguous names). Only when the name has
    one row in each round there and the final gives it one id. In place; returns how
    many rows took an id."""
    from dancer_identity import norm_name
    key = lambda r: (r["event_edition_id"], r["source"], r["division"], r["role"], norm_name(r["raw_name"] or ""))
    settled, seen = defaultdict(set), Counter()
    for r in rows:
        if not r["source"] or not r["division"] or _hidden(r["raw_name"]):
            continue
        seen[key(r) + (r["round"],)] += 1
        info = r["row_info"].get("identity", {})
        if r["round"] == "final" and II.is_wscid(r["identity"]) and info.get("basis") == "explicit_wsdc" \
                and info.get("method") in ("wsdc_record", "wsdc_placing"):
            settled[key(r)].add(r["identity"])
    n = 0
    for r in rows:
        if not r["source"] or r["round"] == "final" or _hidden(r["raw_name"]):
            continue
        old = r["identity"]
        if not old.startswith("ambiguous:"):
            continue
        k = key(r)
        ids = settled.get(k)
        if not ids or len(ids) != 1 or seen[k + (r["round"],)] != 1 or old in ids:
            continue
        w = next(iter(ids))
        info = II.new("same_competition", "inferred", "the same name's final in this competition is WSDC's record of %s" % w)
        II.carry_alternatives(r["row_info"]["identity"], info, w)
        r["identity"], r["row_info"]["identity"] = w, info
        n += 1
    return n


def same_slot_alternatives(rows):
    """Each WSDC record no row took and the page's rows that could be it
    (same_slot_pairs()) name each other as alternatives (DECISIONS.md [133]) --
    wsdc_record_same_slot on the page's row, scraped_row_same_slot on WSDC's.
    Returns how many rows gained one."""
    touched = set()
    for w, cands in same_slot_pairs(rows):
        for p in cands:
            II.add_alternative(p["row_info"]["identity"], w["identity"], "wsdc_record_same_slot",
                               "WSDC: %s, %s %s" % (w["raw_name"], w["role"], w["place"]), p["identity"])
            II.add_alternative(w["row_info"]["identity"], p["identity"], "scraped_row_same_slot",
                               "page: %s, %s %s" % (p["raw_name"], p["role"], p["place"]), w["identity"])
            touched.update((id(p), id(w)))
    return len(touched)


def wsdc_couple_keys(rows):
    """couple_key for a WSDC-only row (DECISIONS.md [134]): normalize_sources.py
    keys the two rows of each scraped couple; a WSDC-only row's partner is
    whoever WSDC places at the same place in the other role (wsdc_partner()),
    and the two share a key when that partner is one row of this final with no
    couple of its own -- a scraped row already keyed to its page partner keeps
    that pairing. Returns how many couples were keyed."""
    other = {"leader": "follower", "follower": "leader"}
    by_final = defaultdict(list)
    for r in rows:
        if r["round"] == "final" and r["role"] in other:
            by_final[(r["event_edition_id"], r["division"], r["role"])].append(r)
    n = 0
    for (edition, division, role), members in by_final.items():
        if role != "leader":
            continue
        for r in members:
            if r["source"] or r.get("couple_key") or not r.get("partner_identity") or not str(r["place"]).isdigit():
                continue
            mates = [m for m in by_final.get((edition, division, "follower"), ())
                     if m["identity"] == r["partner_identity"] and not m.get("couple_key")]
            if len(mates) == 1:
                r["couple_key"] = mates[0]["couple_key"] = "wsdc:%s:%s:%s" % (edition, division, r["place"])
                n += 1
    return n


def break_remaining_ties(rows):
    """The rest of a scraped tie WSDC broke (DECISIONS.md [116]). [98] gives
    each tied dancer WSDC places its own place; a tied dancer WSDC doesn't
    place -- often no WSDC id at all -- then takes what's left of the tie's
    range: Holy Land Open 2016 Newcomer, danceconvention ties Nir Karkovsky
    and Ba Dang at 5th, WSDC has Nir 5th, so Ba Dang is 6th. Several left
    over stay tied with each other at the best remaining place. Only when
    WSDC placed the tied dancers it records at DIFFERENT places (it broke
    the tie); left alone if WSDC kept them tied or placed none of them.
    Returns how many rows moved."""
    groups = defaultdict(list)
    for r in rows:
        if r["source"] and r["round"] == "final" and r.get("_scraped_place") is not None:
            groups[(r["source"], r["event_edition_id"], r["raw_division"], r["role"], r["_scraped_place"])].append(r)
    moved = 0
    for (_, _, _, _, p), members in groups.items():
        if len(members) < 2:
            continue
        placed = [int(r["wsdc_result"]) for r in members
                  if r["result_from_wsdc"] and str(r.get("wsdc_result") or "").isdigit()]
        if not placed or len(set(placed)) != len(placed) or not all(p <= q < p + len(members) for q in placed):
            continue
        left = [r for r in members
                if not (r["result_from_wsdc"] and str(r.get("wsdc_result") or "").isdigit())]
        free = sorted(set(range(p, p + len(members))) - set(placed))
        for r in left:
            if free and (r["row_info"].get("result", {}).get("tie_break_place") or r["place"]) != free[0]:
                II.section(r, "result", method="tied on the page; the rest of a tie WSDC broke ([116])",
                           tie_break_place=free[0])
                moved += 1
    return moved + break_ties_by_partner(groups)


def break_ties_by_partner(groups):
    """A Jack & Jill final couple shares one placing, so a tied dancer whose
    partner holds a distinct place inside the tie's range takes it (DECISIONS.md
    [117]): Shakedown Swing 2019 Intermediate, Aneta Miskova and Brianna Want
    tied 5th -- their partners are 5th (Thomas Sturman) and 6th (Antony Hamer,
    via [116]), so Brianna is 6th. The partner must name this dancer back, and
    the tied dancers' new places must all differ, else the tie stands. Only in
    finals where no name appears twice in a role -- a final listing every couple
    twice at different places (SwingCouver 2025 "Strictly Champions final"), a
    Pro-Am pro with several amateurs, or hidden names would otherwise be
    "broken" into nonsense."""
    by_name, seen = {}, Counter()
    for members in groups.values():
        for r in members:
            k = (r["source"], r["event_edition_id"], r["raw_division"], r["role"], r["raw_name"])
            by_name[k] = r
            seen[k] += 1
    repeated = {k[:3] for k, n in seen.items() if n > 1 or not k[4] or set(k[4]) <= set("* ")}
    other = {"leader": "follower", "follower": "leader"}
    moved = 0

    def eff(x):  # a tie WSDC broke keeps the page's place; the broken one is in row_info ([148])
        return x["row_info"].get("result", {}).get("tie_break_place") or x["place"]
    for (source, event, division, role, p), members in groups.items():
        if (len(members) < 2 or role not in other or (source, event, division) in repeated
                or len({eff(r) for r in members}) == len(members)):
            continue
        new = {}
        for r in members:
            partner = by_name.get((source, event, division, other[role], r.get("partner_name")))
            if (partner and partner.get("partner_name") == r["raw_name"]
                    and eff(partner) is not None and p <= int(eff(partner)) < p + len(members)):
                new[id(r)] = int(eff(partner))
        if len(set(new.values())) != len(new):
            continue
        for r in members:
            if id(r) in new and eff(r) != new[id(r)]:
                II.section(r, "result", method="tied on the page; their partner's place breaks it ([117])",
                           tie_break_place=new[id(r)])
                moved += 1
    return moved


def merge_wsdc_source(merged_out, wsdc_index, wsdc_names, wsdc_finals):
    """Attach WSDC's own placement records as a fifth source. See the
    module docstring's "WSDC as a fifth source" section for the join-key
    rationale (identity, not place) and the place-specificity rule.
    Returns (out_rows, place_conflicts): out_rows is every input row with
    result_from_wsdc / result_from_other_source / points added, plus
    unmatched WSDC placements appended as brand-new rows at the end;
    place_conflicts holds rows where WSDC and the scraped source both gave
    a specific numeric place for the same person/event/division/role/round
    and DISAGREED. They were once dropped from merged_results.csv entirely
    (Todd's early choice not to guess), which lost real finalists -- Best Of
    The Best 2026 Newcomer showed no 2nd or 3rd. Now the row stays with the
    page's place -- where they finished in the final; WSDC's result is its
    points placing, which can skip ineligible dancers (Festival City Swing
    Edinburgh 2026) -- and WSDC's place is in row_info.result and
    merge_conflicts.csv (DECISIONS.md [145]).

    Except a TIE (DECISIONS.md [98]): when k dancers of one role share
    scraped place p in the same final, a WSDC place from p to p+k-1 is WSDC
    breaking the tie, not disagreeing -- the row takes WSDC's place. Found
    at wsdc:340 November 2025 Intermediate: danceconvention ranks two
    couples 4th ("rank": 4, "interval": 2), WSDC has them 4th and 5th."""
    displaced = wsdc_displaced_rows(merged_out, wsdc_index)
    tie_size = Counter((r["source"], r["event_edition_id"], r["raw_division"], r["round"], r["role"], r["place"])
                       for r in merged_out if r["round"] == "final" and r["place"] is not None)
    joins = same_dancer_join_rows(merged_out, wsdc_index, displaced)
    consumed = set()
    out_rows = []
    place_conflicts = []
    for i, r in enumerate(merged_out):
        r = dict(r)
        r["_scraped_place"] = r["place"]  # before any WSDC tie-break, for break_remaining_ties()
        key = wsdc_join_key(r)
        wsdc_row = wsdc_index.get(key) if key and joins.get(key) == i else None
        if wsdc_row:
            own_place = r["place"]  # an int, or None when the scraped row has no place
            own_has_place = own_place is not None
            wsdc_place = wsdc_row["result"]
            tied = tie_size[(r["source"], r["event_edition_id"], r["raw_division"], r["round"], r["role"], own_place)]
            if (own_has_place and wsdc_place.isdigit() and tied > 1
                    and int(own_place) < int(wsdc_place) <= int(own_place) + tied - 1):
                # WSDC broke a tie on the page: the page's tie stays, WSDC's place is noted ([148])
                II.section(r, "result", method="tied on the page; WSDC breaks the tie ([98])",
                           tie_break_place=int(wsdc_place))
            elif own_has_place and wsdc_place.isdigit() and int(own_place) != int(wsdc_place):
                # the page's place stays -- it's where they finished in the final; WSDC's
                # (its points placing, which can skip ineligible dancers) goes in row_info
                # and merge_conflicts (DECISIONS.md [145])
                II.section(r, "result", method="page and WSDC disagree; place is the page's",
                           detail="WSDC places this dancer %s; points are WSDC's" % wsdc_place)
                place_conflicts.append({
                    "conflict_type": "place",
                    "event_edition_id": r["event_edition_id"],
                    "wsdc_event_id": r["wsdc_event_id"], "wsdc_event_date": r["wsdc_event_date"],
                    "raw_division": r.get("raw_division", ""),
                    "division": r["division"], "role": r["role"],
                    "wsdc_id": r["identity"], "competitor_name": r["raw_name"],
                    "wsdc_place": wsdc_place, "other_place": own_place,
                    "other_source": r["source"], "other_source_url": r.get("source_url", ""),
                })
            consumed.add(key)
            r["row_info"]["identity"]["basis"] = "explicit_wsdc"
            r["result_from_wsdc"] = True
            r["result_from_other_source"] = True
            r["points"] = wsdc_row["points"]
            r["wsdc_result"] = wsdc_place
            if not own_has_place:
                r["place"] = wsdc_place
                II.section(r, "result", method="place from WSDC; the page gives none")
            if not r.get("partner_name"):
                r["partner_identity"], r["partner_name"] = wsdc_partner(
                    wsdc_finals, wsdc_names, r["wsdc_event_id"], r["wsdc_event_date"],
                    r["division"], r["role"], r["place"], r["identity"])
        else:
            r["result_from_wsdc"] = False
            r["result_from_other_source"] = True
            r["points"] = None
            r["wsdc_result"] = None
        out_rows.append(r)

    for key, wsdc_row in wsdc_index.items():
        if key in consumed:
            continue
        event_id, event_date, division_abbr, role, wscid = key
        # every wsdc_index key's division_abbr is one of the 12 known WSDC
        # codes (ladder or other), so it's always shown as the abbreviation
        # here -- division_name is only a defensive fallback for an
        # unrecognized code this repo hasn't seen before.
        division_text = (division_abbr if division_abbr in WSDC_RECOGNIZED_DIVISIONS
                          else wsdc_row["division_name"])
        partner_identity, partner_name = wsdc_partner(
            wsdc_finals, wsdc_names, event_id, event_date, division_abbr, role,
            wsdc_row["result"], wscid)
        out_rows.append({
            "event_edition_id": "wsdc:%s:%s" % (event_id, event_date.strftime("%B %Y")),
            "wsdc_event_id": event_id, "wsdc_event_date": event_date,
            "event": wsdc_row["event_name"],
            "raw_division": None,  # WSDC-only row -- no scraped page to take raw text from
            "division": division_text,
            "round": "final", "role": role,
            "place": wsdc_row["result"], "wsdc_result": wsdc_row["result"], "scoresheet_place": None,
            "points": wsdc_row["points"],
            "identity": wscid, "raw_name": wsdc_names.get(wscid),
            "partner_identity": partner_identity, "partner_name": partner_name,
            "judge_marks": None,
            "source": None, "source_url": None,
            "result_from_wsdc": True, "result_from_other_source": False,
            "row_info": {"identity": II.new("wsdc_record", "explicit_wsdc", "WSDC-only: no scraped row took it")},
        })
    return out_rows, place_conflicts


def main():
    print("loading normalized rows, WSDC finals index...", flush=True)
    all_rows = catalog.load("normalized_results")
    for r in all_rows:
        r["row_info"] = II.loads(r["row_info"])
    wsdc_finals = load_wsdc_finals_index()
    wsdc_index = load_wsdc_index()
    wsdc_names = load_wsdc_names()
    division_names = load_division_names()
    print("  %d normalized rows, %d unambiguous WSDC finals slots, "
          "%d WSDC placement (event,division,role,wscid) keys"
          % (len(all_rows), len(wsdc_finals), len(wsdc_index)), flush=True)

    # finals slot-conflict resolution -- WSDC settles disagreements where it
    # can. Grouped by SOURCE first: a slot with multiple different people at
    # the same place from ONE source is a genuine tie (real data, kept
    # as-is, never a "conflict") -- only disagreement ACROSS sources is a
    # conflict at all. Found necessary, not assumed: the first version
    # compared identities within a slot regardless of source and flagged
    # 8,571 "conflicts," of which 8,516 (99%) turned out to be single-source
    # ties being wrongly dropped, not cross-source disagreement.
    finals_by_slot = defaultdict(lambda: defaultdict(set))  # slot -> source -> {identity}
    finals_idxs_by_slot = defaultdict(list)
    for i, r in enumerate(all_rows):
        if (r["round"] != "final" or r["place"] is None or not r["division"]
                or not r["role"] or r["division"] not in WSDC_RECOGNIZED_DIVISIONS):
            continue
        slot = (r["event_edition_id"], r["division"], r["role"], r["place"])
        finals_by_slot[slot][r["source"]].add(r["identity"])
        finals_idxs_by_slot[slot].append(i)

    drop = set()
    conflicts_out = []
    for slot, per_source in finals_by_slot.items():
        if len(per_source) <= 1:
            continue  # only one source covers this slot -- ties are fine
        identities = set().union(*per_source.values())
        if len(identities) <= 1:
            continue  # every source agrees
        idxs = finals_idxs_by_slot[slot]
        event_edition_id, level, role, place = slot
        # every row in a slot shares its event, so take WSDC's event from any of them.
        # Before 02/03 were typed (DECISIONS.md [82]) `place` arrived here as text ("3")
        # while wsdc_finals is keyed by int -- this lookup could never match, so the
        # WSDC tiebreak never actually ran. (No live slot is covered by two sources
        # yet, so that changed nothing in practice.)
        wsdc_event_id = all_rows[idxs[0]]["wsdc_event_id"]
        wsdc_event_date = all_rows[idxs[0]]["wsdc_event_date"]
        wsdc_answer = None
        if wsdc_event_id:
            wsdc_answer = wsdc_finals.get(
                (wsdc_event_id, wsdc_event_date, level, role, place))
        if wsdc_answer:
            winner = next(iter(wsdc_answer))
            for i in idxs:
                if all_rows[i]["identity"] != winner:
                    drop.add(i)
                else:
                    all_rows[i]["identity_source"] = "wsdc_tiebreak"
        else:
            for i in idxs:
                drop.add(i)
            conflicting_rows = [all_rows[i] for i in idxs]
            conflicts_out.append({
                "conflict_type": "identity",
                "event_edition_id": event_edition_id,
                "wsdc_event_id": wsdc_event_id, "wsdc_event_date": wsdc_event_date,
                "raw_division": " | ".join(sorted(
                    {r["raw_division"] for r in conflicting_rows} - {None})),
                "division": level,
                "role": role, "place": place,
                "identities": sorted(identities),
                "sources": sorted({r["source"] for r in conflicting_rows}),
                "raw_names": sorted({r["raw_name"] for r in conflicting_rows} - {None}),
            })

    merged_out = [r for i, r in enumerate(all_rows) if i not in drop]

    print("merging in WSDC's own placement records as a fifth source...", flush=True)
    n_before = len(merged_out)
    n_displaced = len(wsdc_displaced_rows(merged_out, wsdc_index))
    merged_out, place_conflicts = merge_wsdc_source(merged_out, wsdc_index, wsdc_names, wsdc_finals)
    n_hidden = merge_hidden_finalists(merged_out)
    print("  hidden-name finalists merged with WSDC's record of their placing (DECISIONS.md [120]): %d"
          % n_hidden, flush=True)
    n_loose = merge_loose_ends(merged_out)
    n_merged_slot = merge_same_slot(merged_out)
    print("  WSDC records merged into the page's row in the same final slot, or its ambiguous row of exactly its name (DECISIONS.md [134]/[165]): %d"
          % n_merged_slot, flush=True)
    n_spread = spread_in_competition(merged_out)
    print("  earlier-round ambiguous rows of a name WSDC settles in the final, given its id (DECISIONS.md [165]): %d"
          % n_spread, flush=True)
    n_same_slot = same_slot_alternatives(merged_out)
    print("  rows given a same-slot alternative (WSDC record vs the page's row, DECISIONS.md [133]): %d"
          % n_same_slot, flush=True)
    print("  loose ends merged -- a final's one unresolved row with WSDC's one unmatched record (DECISIONS.md [129]): %d"
          % n_loose, flush=True)
    n_ties = break_remaining_ties(merged_out)
    folded = merge_evidenced_spellings(merged_out, wsdc_names)
    print("  name keys a WSDC id's own rows name, spellings of its registered name, folded in (DECISIONS.md [236]): %d (%s)"
          % (len(folded), ", ".join("%s -> %s" % kv for kv in sorted(folded.items())[:8])), flush=True)
    for r in merged_out:
        r.pop("_scraped_place", None)
    print("  rest of WSDC-broken ties placed (DECISIONS.md [116]): %d rows" % n_ties, flush=True)
    conflicts_out.extend(place_conflicts)
    n_both = sum(1 for r in merged_out if r["result_from_wsdc"] and r["result_from_other_source"])
    n_wsdc_only = sum(1 for r in merged_out if r["result_from_wsdc"] and not r["result_from_other_source"])
    n_other_only = sum(1 for r in merged_out if r["result_from_other_source"] and not r["result_from_wsdc"])
    print("  %d rows -> %d rows total (%d WSDC-only added)"
          % (n_before, len(merged_out), len(merged_out) - n_before), flush=True)
    print("  overlap: %d rows have both WSDC + a scraped source, %d WSDC-only, %d scraped-only"
          % (n_both, n_wsdc_only, n_other_only), flush=True)
    print("  place conflicts (page's place kept, WSDC's in row_info and merge_conflicts; DECISIONS.md [145]): %d"
          % len(place_conflicts), flush=True)
    print("  WSDC placements claimed by 2+ scraped competitions (kept on one, see wsdc_displaced_rows): %d rows displaced"
          % n_displaced, flush=True)

    # `division` itself is left as the abbreviation here (or blank) --
    # calculated_fields.py's competition_bucket lookup compares on it, so
    # translating IT any sooner would break that; merged_results.csv is
    # still an intermediate file, not a final output. `wsdc_division`
    # (DECISIONS.md [63]) is a separate, human-readable column added
    # alongside it instead of replacing it, using `load_division_names()`
    # (constants.py) -- blank wherever `division` itself is blank (an
    # unrecognized division has no WSDC name to translate to).
    for r in merged_out:
        r["wsdc_division"] = division_names.get(r["division"], r["division"])

    merged_columns = list(catalog.schema("merged_results"))
    n_wsdc_couples = wsdc_couple_keys(merged_out)
    print("  WSDC-only couples given a couple_key (DECISIONS.md [134]): %d" % n_wsdc_couples, flush=True)
    for r in merged_out:
        info = r["row_info"].get("identity", {})
        if info.get("basis") == "explicit_wsdc":  # a printed id WSDC's own record of this result overrules ([163])
            for alt in info.get("alternatives", ()):
                for x in alt["reasons"]:
                    if x["reason"] == "printed_id_differs":
                        x["detail"] = II.printed_id_note(alt["wscid"], r["identity"], wsdc_names, wsdc_confirms=True)
        r["row_info"] = II.dumps(r["row_info"])
    catalog.save("merged_results", [{k: r.get(k) for k in merged_columns} for r in merged_out])

    catalog.save("merge_conflicts", [{
        "conflict_type": c.get("conflict_type"),
        "event_edition_id": c.get("event_edition_id"),
        "wsdc_event_id": c.get("wsdc_event_id"),
        "event_date": c.get("wsdc_event_date"),
        "raw_division": c.get("raw_division"),
        "wsdc_division": division_names.get(c.get("division"), c.get("division")),
        "role": c.get("role"),
        "place": c.get("place"),
        "identities": c.get("identities", []),
        "sources": c.get("sources", []),
        "raw_names": c.get("raw_names", []),
        "wsdc_id": c.get("wsdc_id"),
        "competitor_name": c.get("competitor_name"),
        "wsdc_place": c.get("wsdc_place"),
        "other_place": c.get("other_place"),
        "other_source": c.get("other_source"),
        "other_source_url": c.get("other_source_url"),
    } for c in conflicts_out])

    print("merged rows: %d (dropped %d in unresolved finals conflicts)"
          % (len(merged_out), len(drop)))
    print("conflicts: %d slots" % len(conflicts_out))
    print("wrote %s" % MERGED_OUT)
    print("wrote %s" % CONFLICTS_OUT)


if __name__ == "__main__":
    main()
