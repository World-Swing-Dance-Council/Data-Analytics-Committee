"""Normalize the danceconvention.net JSON cache into one tidy results CSV.

Reads every cached event under "01_raw/danceconvention"
(written by dc_scrape.py) and writes:

  dc_results.csv         one row per competitor per round
  dc_event_editions.csv  one row per distinct event instance (grouped by
                         the numeric eventId embedded in every source_url)
                         -- same idea as wsdc_event_editions.csv, one level
                         up: this is "every time this event ran," per this
                         platform.

No judge marks are extracted here -- this page never carries them (only a
separate per-round PDF scoresheet does, on a different endpoint), so
judge_marks ships empty for every row rather than partially/incorrectly
filled in. See ../../DECISIONS.md for why that PDF layer was not built.

`callback` (DECISIONS.md [59]) is a plain advanced-or-not flag derived
from the own_round/carried_forward split above -- "Y" if this row was
carried forward (they advanced out of this round), "N" if it's their own
elimination round, blank for the final (no "next round" to advance out
of). Never the real Y/A1/A2/A3/N vocabulary the other three sources get
from actual judge marks -- there are none here to derive it from.

How rounds map to a field, verified by hand on a couple of events:
  - A contest's `rounds` list is ordered LAST round first (final, semi,
    prelims). Each non-final round's `rankings` hold only the competitors
    ELIMINATED in that round, carrying their overall final standing rank.
  - So the field for round k = everyone eliminated at k or later. We emit
    one row per participant per round danced. A competitor's OWN
    elimination round gets their real overall standing rank as `place`
    (genuine site data). Every EARLIER round they also danced (i.e. they
    advanced past it) gets `place=1` instead of that same standing rank
    (DECISIONS.md [51], per Todd's direction) -- the raw data never gives
    a real per-round rank for these rows, only "did they advance," so
    reusing the eventual standing number implied precision this source
    never actually has; everyone who advanced out of a given round is
    equally the best that round could show for them, so they're all tied
    for 1st in THAT round's row, not spread across their final placement.

Every divisionType is captured, not just RANDOM_PARTNER (Jack & Jill) --
per Todd's direction (DECISIONS.md [38]), this page's own OPEN_COUPLE
(Strictly), PROAM_*, RANDOM_COUPLE, PERM_COUPLE, SWITCH_JNJ and TEAM
contests are all real results too; scoping to WCS-pointed J&J happens
downstream (extract_level()/EXCLUSION_TERMS, and ultimately the
"wsdc_pointed_*" competition_bucket values in
03_primary/merge/calculated_fields.py), not here. Each row carries its
contest's own `division_type` (DC's divisionType, verbatim) so that
downstream scoping can key on the platform's structural J&J fact
(RANDOM_PARTNER) rather than on division-name text alone -- the name
alone can't tell "AM Intermediate" (PROAM_JNJ) from a real Intermediate
J&J (DECISIONS.md [73]).

A ranking entry carries `partnerName` whenever its pairing for THAT round
is a stable, meaningful fact -- always true for RANDOM_PARTNER's own final
round (a couple, even though every other round of that format rotates
partners each heat and isn't captured with one), and true for every round
of the fixed-couple formats (OPEN_COUPLE/PERM_COUPLE/RANDOM_COUPLE/...) --
verified against the whole cache: of 1,106 non-RANDOM_PARTNER rounds, only
7 (all Pro-Am) mix partnered and unpartnered entries within one round, so
checking `partnerName` per entry is both correct and safe. An entry newly
introduced AT its own round (round_idx == elim_round_idx) becomes a
"couple" row when partnered, an individual "leaders"/"followers" row
otherwise; an entry merely CARRIED FORWARD into a later (broader) round's
cumulative field is always emitted as an individual row regardless of
partner info -- same rule RANDOM_PARTNER's finalists always followed, now
applied uniformly instead of hardcoded to round_idx == 0 only.

Usage: py dc_clean.py
"""
import datetime
import difflib
import html
import json
import os
import re
import sys
import unicodedata
from collections import Counter, OrderedDict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import config  # noqa: E402
import catalog  # noqa: E402

CACHE = config.dest_dir("01_raw", "danceconvention")
DEST = config.dest_dir("02_intermediate", "danceconvention")
OUT = catalog.path("dc_results")
REJECTS = catalog.path("dc_rejections")
EDITIONS_OUT = catalog.path("dc_event_editions")

ROLE_WORD = {"LEADER": "leaders", "FOLLOWER": "followers"}


def parse_date(mdyy):
    try:
        return datetime.datetime.strptime(mdyy, "%m/%d/%y").strftime("%Y-%m-%d")
    except (ValueError, TypeError):
        return None


def norm_division_name(name):
    """'Novice JnJ' -> 'novice jack and jill' (spell out J&J consistently)."""
    s = str(name).lower()
    s = re.sub(r"j\s*[&n]\s*j\b", "jack and jill", s)
    s = re.sub(r"jack\s*&\s*jill", "jack and jill", s)
    return re.sub(r"\s+", " ", s).strip()


def round_labels(n):
    """Labels for a rounds list of length n, ordered final-first."""
    if n == 1:
        return ["final"]
    labels = ["final"] + ["semis", "quarters"][:n - 2] + ["prelims"]
    while len(labels) < n:
        labels.insert(-1, "prelims")
    return labels


def is_redacted(name):
    return bool(re.match(r"^[*\s]+$", str(name)))


def event_name_date(rec):
    arch = rec["archive_row"]
    # the API's own JSON carries HTML-entity-escaped text in the name field
    # ("Swing &amp; Snow") even though it's not markup -- found via a crosswalk
    # miss, confirmed by inspecting the raw field directly
    event_name = html.unescape(str(arch.get("name", "")).strip())
    event_date = parse_date(arch.get("startDate"))
    if event_date and event_date[:4] not in event_name:
        event_name = "%s %s" % (event_name, event_date[:4])
    return event_name, event_date


# ------------------------------------------------ scoresheets (DECISIONS.md [121])
# The results page is not the whole record: each round links a scoresheet PDF
# listing every competitor with every judge's mark, and the page leaves people
# out (Odyssey West Coast Swing 2024 Novice: 5 of 10 final couples, and some
# prelim dancers who weren't called back). 01_raw/dc_scores_scrape.py fetches
# the PDFs and dc_scores_clean.py parses them; here a parsed sheet COMPLETES its
# round's `standing` before rows are emitted -- so added finalists are carried
# into the earlier rounds by the code below exactly as page finalists are:
#   - finals: a sheet couple missing from the page is added at its place; a
#     hidden-name page entry at that place takes the sheet's names;
#   - prelims/semis (Jack & Jill only -- one dancer per line, one section per
#     role): a dancer the sheet has NOT called back and the page lacks is added,
#     ranked the page's own way: everyone who advanced, plus their position by
#     judges' total among those cut, ties shared (reproduces the page's ranks);
#   - alternates' callback becomes A1/A2.. (the page only says N), and every
#     matched row carries its judges' marks as judge_marks JSON.
# Names already on the page are kept as they are -- sheets fill only hidden or
# missing dancers. A round without a cleanly parsed sheet is left as before.
SHEETS = {}  # round_id -> [section dicts]
ADDED = Counter()  # competitors added from scoresheets


def load_sheets():
    """round_id -> sections parsed cleanly from its scoresheet, each with its
    competitors and their marks. Empty when the scoresheet datasets don't exist."""
    if not catalog.exists("dc_score_sections"):
        return {}
    marks = {}
    for m in catalog.load("dc_score_marks"):
        marks.setdefault((m["pdf_id"], m["section_index"], m["bib"]), {})[m["judge_name"] or m["judge_initials"]] = m["mark_raw"]
    comps = {}
    for c in catalog.load("dc_score_competitors"):
        c["marks"] = marks.get((c["pdf_id"], c["section_index"], c["bib"]), {})
        comps.setdefault((c["pdf_id"], c["section_index"]), []).append(c)
    out = {}
    for s in catalog.load("dc_score_sections"):
        if s["parse_status"] == "ok" and s["round_id"]:
            s["competitors"] = comps.get((s["pdf_id"], s["section_index"]), [])
            out.setdefault(s["round_id"], []).append(s)
    return out


def _key(name):
    return re.sub(r"\s+", " ", str(name or "").strip().lower())


def _plain(name):
    """Name with accents, apostrophes and transliteration marks dropped ("Olʹga" -> "olga")."""
    s = unicodedata.normalize("NFKD", str(name or ""))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"[\u02b9\u02bc'`’]", "", s.lower())
    return re.sub(r"[^a-z0-9\u0400-\u04ff]+", " ", s).strip()


def _similar(a, b, cutoff=0.85):
    pa, pb = _plain(a), _plain(b)
    return bool(pa and pb) and (pa == pb or difflib.SequenceMatcher(None, pa, pb).ratio() >= cutoff)


def _orient(sections, standing, idx=0):
    """A sheet that lists couples FOLLOWER first (some events do), turned
    leader-first: if more of its couples match the page's couple at the same place
    (in this round) swapped than straight, swap every couple in it."""
    page = {}
    for s in standing:
        if s[0] == idx and s[4]:
            page.setdefault(s[3], set()).add((s[1], _plain(s[2])))
    for sec in sections:
        straight = swapped = 0
        for c in sec["competitors"]:
            p = page.get(int(c["result"]) if str(c["result"] or "").isdigit() else None, set())
            lead, follow = _plain(c["leader_name"]), _plain(c["follower_name"])
            straight += ("LEADER", lead) in p or ("FOLLOWER", follow) in p
            swapped += ("LEADER", follow) in p or ("FOLLOWER", lead) in p
        if swapped > straight:
            for c in sec["competitors"]:
                c["leader_name"], c["follower_name"] = c["follower_name"], c["leader_name"]


def _couple_prelim(idx, sec, standing, known, extras, am):
    """A prelim/semi sheet of COUPLES (Strictly, Pro-Am, fixed couples): add the
    couples the page lacks that weren't called back, ranked the page's way (couples
    who advanced + their position by judges' total, ties shared), and give both
    partners the couple's marks. Returns how many dancers were added."""
    _orient([sec], standing, idx)
    advanced = sum(1 for s in standing if s[1] == "LEADER" and s[0] < idx)
    sums = {}
    for c in sec["competitors"]:
        m = re.match(r"^\d+(?:\.\d+)?", str(c["sum"] or ""))
        sums[c["bib"]] = float(m.group(0)) if m and c["result"] in ("none", "alt") else None
    sheet_names = {_plain(n) for c in sec["competitors"] for n in (c["leader_name"], c["follower_name"]) if n}
    added = 0
    for c in sec["competitors"]:
        lead, follow = c["leader_name"], c["follower_name"]
        if not lead or not follow:
            continue
        marks = json.dumps(c["marks"], ensure_ascii=False) if c["marks"] else ""
        extra = {"judge_marks": marks}
        if c["result"] == "alt":
            m = re.search(r"(\d+)", c["result_raw"] or "")
            extra["callback"] = "A%s" % (m.group(1) if m else "")
        if ("LEADER", _key(lead)) in known or ("FOLLOWER", _key(follow)) in known:
            for role, name in (("LEADER", lead), ("FOLLOWER", follow)):
                extras[(idx, role, _key(name))] = extra
            continue
        if sums.get(c["bib"]) is None:
            continue  # called back but not on the page: a page/sheet mismatch -- leave it
        rank = advanced + 1 + sum(1 for v in sums.values() if v is not None and v > sums[c["bib"]])
        page_at = [s for s in standing if s[0] == idx and s[1] == "LEADER" and s[3] == rank
                   and _plain(s[2]) not in sheet_names and not is_redacted(s[2])]
        if page_at:  # the page has an unmatched couple at this rank: same couple spelled differently, or a mismatch
            p = page_at[0]
            if len(page_at) == 1 and (_similar(p[2], lead, 0.6) or _similar(p[4], follow, 0.6)):
                extras[(idx, "LEADER", _key(p[2]))] = dict(extra, alt_name=lead)
                extras[(idx, "FOLLOWER", _key(p[4]))] = dict(extra, alt_name=follow)
            continue
        for role, name, partner in (("LEADER", lead, follow), ("FOLLOWER", follow, lead)):
            standing.append((idx, role, name, rank, partner, am))
            known.add((role, _key(name)))
            extras[(idx, role, _key(name))] = extra
        added += 2
    return added


def _sheet_role(section):
    """LEADER/FOLLOWER from a prelim section's title ("... Prelim - Leaders"; Russian
    sheets say "Партнеры" for leaders, "Партнерши" for followers; French "Cavaliers" /
    "Cavalières"), or None."""
    t = (section["section_title"] or "").lower()
    if re.search(r"партн[её]рши|cavali[eè]res", t):  # French: Cavalières = followers
        return "FOLLOWER"
    if re.search(r"\bcavaliers\b", t):
        return "LEADER"
    if re.search(r"партн[её]ры", t):
        return "LEADER"
    if re.search(r"\bleader|\bleads?\b", t) and not re.search(r"follow", t):
        return "LEADER"
    if re.search(r"follow", t) and not re.search(r"\bleader", t):
        return "FOLLOWER"
    return None


def complete_from_sheets(rounds, standing, extras):
    """Add the sheet-only competitors to `standing` and fill `extras`
    ((round_idx, role, name_key) -> {"callback", "judge_marks"}). Returns how
    many competitors were added."""
    added = 0
    am = Counter(s[5] for s in standing if s[5]).most_common(1)  # Pro-Am: the amateur's side
    am = am[0][0] if am else ""
    by_place = {}
    for i, s in enumerate(standing):
        by_place.setdefault((s[0], s[1], s[3]), []).append(i)
    known = {(s[1], _key(s[2])) for s in standing}
    for idx, rnd in enumerate(rounds):
        sections = SHEETS.get(str(rnd.get("roundId")), [])
        if idx == 0:  # final: couples
            _orient(sections, standing)
            page_names = {_plain(s[2]) for s in standing if s[0] == 0}
            sheet_names = {_plain(n) for sec in sections for c in sec["competitors"]
                           for n in (c["leader_name"], c["follower_name"]) if n}
            for sec in sections:
                for c in sec["competitors"]:
                    place = int(c["result"]) if str(c["result"] or "").isdigit() else None
                    lead, follow = c["leader_name"], c["follower_name"]
                    if not place or not lead or not follow:
                        continue
                    marks = json.dumps(c["marks"], ensure_ascii=False) if c["marks"] else ""
                    for role, name, partner in (("LEADER", lead, follow), ("FOLLOWER", follow, lead)):
                        at = by_place.get((0, role, place), [])
                        hidden = [i for i in at if is_redacted(standing[i][2])]
                        if (role, _key(name)) in known:
                            pass
                        elif len(at) == 1 and hidden and not is_redacted(name):
                            e = standing[hidden[0]]   # hidden name at this place: take the sheet's
                            standing[hidden[0]] = (e[0], e[1], name, e[3], e[4] if not is_redacted(e[4] or "x") else partner, e[5])
                            other = "FOLLOWER" if role == "LEADER" else "LEADER"
                            for i in by_place.get((0, other, place), []):  # the partner's entry names them too
                                o = standing[i]
                                if o[4] and is_redacted(o[4]):
                                    standing[i] = (o[0], o[1], o[2], o[3], name, o[5])
                        elif not at:
                            standing.append((0, role, name, place, partner, am))
                            added += 1
                        elif len(at) == 1 and not hidden:
                            # the page has one dancer at this place under another name. The
                            # same person spelled differently when the names are near-identical,
                            # or when the partner matches and neither name appears anywhere on
                            # the other source ("Jaffa -" / "David Jaffit", partner Emma Pearce);
                            # otherwise the two sources just disagree -- leave the page alone
                            page_name, page_partner = standing[at[0]][2], standing[at[0]][4]
                            if _similar(page_name, name) or (
                                    _similar(page_partner, partner, 0.999) and _plain(name) not in page_names
                                    and _plain(page_name) not in sheet_names):
                                extras[(0, role, _key(page_name))] = {"judge_marks": marks, "alt_name": name}
                            continue
                        else:
                            continue
                        known.add((role, _key(name)))
                        extras[(0, role, _key(name))] = {"judge_marks": marks}
            continue
        for sec in sections:  # prelim/semi: one dancer per line, one section per role
            if any(c["leader_name"] and c["follower_name"] for c in sec["competitors"]):
                added += _couple_prelim(idx, sec, standing, known, extras, am)
                continue
            role = _sheet_role(sec)
            if not role:  # title in another language: the role most of its dancers have on the page
                votes = Counter(s[1] for s in standing if _key(s[2]) in {_key(c["name"]) for c in sec["competitors"]})
                top = votes.most_common(2)
                if top and top[0][1] >= 3 and (len(top) == 1 or top[0][1] >= 3 * top[1][1]):
                    role = top[0][0]
            if not role:
                continue
            advanced = sum(1 for s in standing if s[1] == role and s[0] < idx)
            cut = [c for c in sec["competitors"] if c["result"] in ("none", "alt")]
            sheet_names = {_key(c["name"]) for c in sec["competitors"] if c["name"]}
            sums = {}
            for c in cut:
                m = re.match(r"^\d+(?:\.\d+)?", str(c["sum"] or ""))
                sums[c["bib"]] = float(m.group(0)) if m else None
            for c in sec["competitors"]:
                name = c["name"]
                if not name or c["leader_name"] or c["follower_name"]:
                    continue
                marks = json.dumps(c["marks"], ensure_ascii=False) if c["marks"] else ""
                cb = None
                if c["result"] == "alt":
                    m = re.search(r"(\d+)", c["result_raw"] or "")
                    cb = "A%s" % (m.group(1) if m else "")
                extra = {"judge_marks": marks, **({"callback": cb} if cb else {})}
                if (role, _key(name)) not in known and c["result"] in ("none", "alt") and sums.get(c["bib"]) is not None:
                    rank = advanced + 1 + sum(1 for b, v in sums.items() if v is not None and v > sums[c["bib"]])
                    page_at = [s for s in standing if s[0] == idx and s[1] == role and s[3] == rank
                               and _key(s[2]) not in sheet_names and not is_redacted(s[2])]
                    if len(page_at) == 1:  # the page's own dancer at this rank, spelled differently?
                        if _similar(page_at[0][2], name, 0.6):
                            extras[(idx, role, _key(page_at[0][2]))] = dict(extra, alt_name=name)
                        known.add((role, _key(name)))  # dissimilar: neither alternate nor added (no double count)
                        continue
                    standing.append((idx, role, name, rank, None, role.lower() if am else ""))
                    known.add((role, _key(name)))
                    added += 1
                extras[(idx, role, _key(name))] = extra
    return added


def _apply_extras(row, round_idx, role_word, name, extras, fallback=None):
    role_key = {"leaders": "LEADER", "followers": "FOLLOWER"}.get(role_word, role_word)
    e = extras.get((round_idx, role_key, _key(name)))
    if fallback:  # a couple row: alternate spellings for both partners, "leader and follower"
        f = extras.get((round_idx, fallback[0], _key(fallback[1])))
        if (e or {}).get("alt_name") or (f or {}).get("alt_name"):
            row["alt_competitors"] = "%s and %s" % ((e or {}).get("alt_name") or name,
                                                    (f or {}).get("alt_name") or fallback[1])
        e = e or f  # the follower's name may match where the leader's doesn't
    elif e and e.get("alt_name"):
        row["alt_competitors"] = e["alt_name"]
    if e:
        row["judge_marks"] = e.get("judge_marks") or row["judge_marks"]
        if e.get("callback") and row["callback"] == "N":
            row["callback"] = e["callback"]
    return row


def process_contest(event_name, event_date, url, contest, rows_out, rej):
    """Emit every row for one contest (any divisionType) -- see module
    docstring for the partner-per-entry / carry-forward-is-always-
    individual rule."""
    cname = contest.get("contestName", "")
    base_div = norm_division_name(cname)
    div_type = contest.get("divisionType", "")
    # "Switch"/"Switchly"/"Switch Roles"/"Switch It Up" contests (DECISIONS.md
    # [48]): leader/follower swaps dynamically within the dance, so DC's own
    # `competitorRole` is meaningless for these -- confirmed live, EVERY
    # ranking row across every round of a real switch contest reads "LEADER",
    # never "FOLLOWER", meaning our own mirror-entry logic below was already
    # fabricating a "FOLLOWER" label from nothing. `role` is set to "switch"
    # for every row of one of these contests instead, individual per person
    # (no couple-merging, since leader/follower isn't a real distinction to
    # pair on here).
    is_switch = "switch" in cname.lower()
    rounds = [r for r in (contest.get("rounds") or []) if r.get("rankings")]
    if not rounds:
        rej[(event_name, cname, "contest has no rankings", url)] += 1
        return
    labels = round_labels(len(rounds))
    # PROAM_* contests (DECISIONS.md [92]): the ranked competitor is always
    # the amateur -- the page lists them under a "Leaders"/"Followers"
    # header with the pro in [brackets] (`proName`, when given, is the same
    # person as `partnerName`) -- so competitorRole IS the amateur's role.
    # PERM_COUPLE/OPEN_COUPLE "Pro-Am" contests read LEADER on every entry,
    # so they say nothing and aren't covered.
    is_proam = div_type.startswith("PROAM_")

    standing = []  # (elim_round_idx, role, name, rank, partner_or_None, amateur_side)
    for idx, rnd in enumerate(rounds):
        for rk in rnd["rankings"]:
            role = rk.get("competitorRole")
            name = str(rk.get("competitorName", "")).strip()
            rank = rk.get("rank")
            if rank is None or role not in ROLE_WORD or not name:
                rej[(event_name, cname, "ranking row missing rank/role/name", url)] += 1
                continue
            partner = str(rk.get("partnerName", "")).strip() or None
            am_side = ROLE_WORD[role][:-1] if is_proam else ""
            standing.append((idx, role, name, rank, partner, am_side))
            if partner:
                # mirror entry, same elim round/rank, from the partner's own
                # side -- without this, a partnered entry only ever carries
                # ITS OWN name forward into later (broader) cumulative
                # rounds, silently losing the partner's row there. Verified
                # against the whole cache before shipping: with this mirror,
                # RANDOM_PARTNER's own row count is byte-for-byte identical
                # (63,789) to the pre-generalization algorithm.
                other_role = "FOLLOWER" if role == "LEADER" else "LEADER"
                standing.append((idx, other_role, partner, rank, name, am_side))

    extras = {}
    if SHEETS and not is_switch and div_type not in ("SWITCH_JNJ", "TEAM"):
        n_added = complete_from_sheets(rounds, standing, extras)
        ADDED[div_type] += n_added

    for round_idx, label in enumerate(labels):
        own_round = [s for s in standing if s[0] == round_idx]
        carried_forward = [s for s in standing if s[0] < round_idx]

        # Keyed on (elim, rank, frozenset({name, partner})), i.e. couple
        # IDENTITY, not just rank -- a couple's own two mirror entries
        # (one recorded from each partner's side) share this key and the
        # second is correctly skipped, but two DIFFERENT couples who
        # genuinely tie at the same rank have different name-sets and are
        # NOT confused with each other. A previous version of this code
        # deduped on bare `rank`, which silently dropped every couple
        # beyond the first whenever more than one couple tied (verified
        # live: event 6270420 "All American Jack & Jill" prelims has a
        # real 9-couple tie at rank 30 that was collapsing to 1 row).
        # See DECISIONS.md [54].
        # No per-round scores exist here at all (module docstring), so this
        # can never be the real Y/A1/A2/A3/N vocabulary the other three
        # sources' `callback` gets from actual judge marks -- only ever a
        # plain advanced-or-not flag. Blank for the final (round_idx == 0):
        # there's no "next round" to advance out of, same convention the
        # other three sources use for their own finals. DECISIONS.md [59].
        own_callback = "" if round_idx == 0 else "N"
        seen_couples = set()
        for elim, role, name, rank, partner, am_side in own_round:
            if is_switch:
                rows_out.append({
                    "event": event_name, "event_date": event_date,
                    "division": base_div, "division_type": div_type, "round": label,
                    "role": "switch", "place": rank, "competitors": name,
                    "callback": own_callback,
                    "judge_marks": "", "source_url": url,
                })
            elif partner:
                couple_key = (elim, rank, frozenset((name, partner)))
                if couple_key in seen_couples:
                    continue
                seen_couples.add(couple_key)
                leader = name if role == "LEADER" else partner
                follower = partner if role == "LEADER" else name
                rows_out.append(_apply_extras({
                    "event": event_name, "event_date": event_date,
                    "division": base_div, "division_type": div_type, "round": label, "role": "couple",
                    "place": rank, "competitors": "%s and %s" % (leader, follower),
                    "callback": own_callback, "proam_amateur": am_side,
                    "judge_marks": "", "source_url": url,
                }, round_idx, "LEADER", leader, extras, ("FOLLOWER", follower)))
            else:
                rows_out.append(_apply_extras({
                    "event": event_name, "event_date": event_date,
                    "division": base_div, "division_type": div_type, "round": label,
                    "role": ROLE_WORD[role], "place": rank, "competitors": name,
                    "callback": own_callback,
                    "judge_marks": "", "source_url": url,
                }, round_idx, ROLE_WORD[role], name, extras))

        for elim, role, name, rank, partner, am_side in carried_forward:
            # `place=1`, not this person's eventual overall standing rank
            # (DECISIONS.md [51]) -- for a round they advanced OUT of, all
            # we actually know is that they advanced; the raw data has no
            # real per-round rank for them here, only for whoever was
            # eliminated in the round itself. Every competitor who advanced
            # past this round is equally tied for 1st in it.
            #
            # Their partner IS known (it's carried over from their own
            # elimination round), so pair them into one "couple" row here
            # too instead of emitting two disconnected individual rows
            # (DECISIONS.md [54]).
            if is_switch:
                rows_out.append({
                    "event": event_name, "event_date": event_date,
                    "division": base_div, "division_type": div_type, "round": label,
                    "role": "switch", "place": 1, "competitors": name,
                    "callback": "Y",
                    "judge_marks": "", "source_url": url,
                })
            elif partner and div_type != "RANDOM_PARTNER":
                # a fixed couple danced every round together: one couple row. A Jack
                # & Jill couple met only in the FINAL -- its earlier rounds rotate
                # partners -- so its finalists fall through to one row per dancer,
                # each with their own marks and no partner (DECISIONS.md [123])
                couple_key = (elim, rank, frozenset((name, partner)))
                if couple_key in seen_couples:
                    continue
                seen_couples.add(couple_key)
                leader = name if role == "LEADER" else partner
                follower = partner if role == "LEADER" else name
                rows_out.append(_apply_extras({
                    "event": event_name, "event_date": event_date,
                    "division": base_div, "division_type": div_type, "round": label, "role": "couple",
                    "place": 1, "competitors": "%s and %s" % (leader, follower),
                    "callback": "Y", "proam_amateur": am_side,
                    "judge_marks": "", "source_url": url,
                }, round_idx, "LEADER", leader, extras, ("FOLLOWER", follower)))
            else:
                rows_out.append(_apply_extras({
                    "event": event_name, "event_date": event_date,
                    "division": base_div, "division_type": div_type, "round": label,
                    "role": ROLE_WORD[role], "place": 1, "competitors": name,
                    "callback": "Y",
                    "judge_marks": "", "source_url": url,
                }, round_idx, ROLE_WORD[role], name, extras))


def main():
    if not os.path.isdir(CACHE):
        raise SystemExit("no cache at %s -- run dc_scrape.py first" % CACHE)
    files = [f for f in os.listdir(CACHE) if re.match(r"^\d+\.json$", f)]
    print("cache files: %d" % len(files))

    rows_out = []
    rej = Counter()
    events_no_date = 0
    SHEETS.update(load_sheets())
    print("round scoresheets loaded: %d rounds" % len(SHEETS), flush=True)

    for fn in sorted(files, key=lambda s: int(s.split(".")[0])):
        rec = json.load(open(os.path.join(CACHE, fn), encoding="utf-8"))
        url = rec.get("fetched_url", "")
        event_name, event_date = event_name_date(rec)
        if not event_date:
            events_no_date += 1
            rej[(event_name, "-", "unrecoverable event date", url)] += 1
            continue

        results = None
        for d in rec.get("data") or []:
            if isinstance(d, dict) and "renderData" in d and \
                    isinstance(d["renderData"], dict) and d["renderData"].get("results"):
                results = d["renderData"]["results"]
        if not results:
            rej[(event_name, "-", "no results payload on page", url)] += 1
            continue

        for contest in results:
            process_contest(event_name, event_date, url, contest, rows_out, rej)

    os.makedirs(DEST, exist_ok=True)
    catalog.save("dc_rejections", [
        {"event": ev, "division": div, "reason": why, "source_url": u, "count": c}
        for (ev, div, why, u), c in sorted(rej.items())])

    catalog.save("dc_results", rows_out)
    print("competitors added from round scoresheets: %d" % sum(ADDED.values()), flush=True)

    # one row per distinct event instance (native id = the numeric eventId)
    editions = OrderedDict()
    for r in rows_out:
        m = re.search(r"/eventpage/(\d+)/", r["source_url"])
        native_id = m.group(1) if m else r["source_url"]
        ed = editions.get(native_id)
        if ed is None:
            editions[native_id] = {
                "native_event_id": native_id,
                "event": r["event"],
                "event_date": r["event_date"],
                "n_rows": 1,
                "competitors": {r["competitors"]},
                "divisions": {r["division"]},
                "source_url": r["source_url"],
            }
        else:
            ed["n_rows"] += 1
            ed["competitors"].add(r["competitors"])
            ed["divisions"].add(r["division"])
    editions_out = []
    for ed in editions.values():
        editions_out.append({
            "native_event_id": ed["native_event_id"],
            "event": ed["event"],
            "event_date": ed["event_date"],
            "n_rows": ed["n_rows"],
            "n_competitors": len(ed["competitors"]),
            "divisions": sorted(ed["divisions"]),
            "competitor_names": sorted(ed["competitors"]),
            "source_url": ed["source_url"],
        })
    catalog.save("dc_event_editions", editions_out)

    dropped = sum(rej.values())
    print("rows kept: %d, tables rejected: %d, events with no date: %d" % (
        len(rows_out), dropped, events_no_date))
    print("wrote %s" % OUT)
    print("event editions: %d -> %s" % (len(editions_out), EDITIONS_OUT))


if __name__ == "__main__":
    main()
