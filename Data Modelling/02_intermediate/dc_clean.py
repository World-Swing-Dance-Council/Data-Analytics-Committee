"""Normalize the danceconvention.net JSON cache into one tidy results CSV.

Reads every cached event under "01_raw/danceconvention"
(written by dc_scrape.py) and writes:

  dc_results.csv         one row per competitor per round
  dc_event_editions.csv  one row per distinct event instance (grouped by
                         the numeric eventId embedded in every source_url)
                         -- same idea as wsdc_event_editions.csv, one level
                         up: this is "every time this event ran," per this
                         platform.
  dc_dancer_locations    each named dancer's home city and country as the
                         page gives them (DECISIONS.md [228])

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
    advanced past it) is carried forward here with `place=1` (DECISIONS.md
    [51]) -- but only to match that round's scoresheet lines to the page's
    names: dc_clean_sheets.py ranks every scoresheet line by its own score
    and doesn't output a carried row no sheet line takes, since no source
    prints it ([164]).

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

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))  # the repo root: config.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))  # Data Modelling: catalog.py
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
#     matched row carries its judges' marks as judge_marks JSON;
#   - sheet lines are matched to page dancers by name across scripts and
#     spellings (Cyrillic transliterated; one-to-one; callback must agree), and a
#     sheet that omits dancers with no Yes/Alternate marks gives the page dancers
#     it left out every judge's NO mark (DECISIONS.md [124]).
# Names already on the page are kept as they are -- sheets fill only hidden or
# missing dancers. A round without a cleanly parsed sheet is left as before.
SHEETS = {}  # round_id -> [section dicts]
ADDED = Counter()  # competitors added from scoresheets
FILLED = Counter()  # hidden prelim names filled from a sheet
ZEROED = Counter()  # page dancers given NO marks by a sheet that leaves them out
# Where a row comes from when it isn't simply on the page (DECISIONS.md [148]), per
# standing entry (elim round idx, role, name key, rank); reset for each contest.
ORIGIN = {}
SHEET_ONLY = "from the round's scoresheet only; the page doesn't list them ([121])"
SHEET_NAMED = "name from the round's scoresheet; the page hides it ([121])"
CARRIED = "not on the page for this round: carried forward from the round they reached ([51]/[65])"


def origin_of(elim, role, name, rank, partner=None):
    """The ORIGIN note for a standing entry, or its partner's, or ""."""
    other = {"LEADER": "FOLLOWER", "FOLLOWER": "LEADER"}.get(role)
    return (ORIGIN.get((elim, role, _key(name or ""), rank)) or
            (ORIGIN.get((elim, other, _key(partner), rank)) if partner and other else None) or "")


HIDDEN_CALLBACK = Counter()  # a round's one hidden called-back dancer given the sheet's one hidden callback's marks ([147])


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


# Russian-language sheets print names in Cyrillic while the results page prints
# them in Latin letters ("Владимир Протасов" / "Vladimir Protasov"), so names are
# compared transliterated (DECISIONS.md [124])
CYRILLIC = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюяіїєґ",
                    ["a", "b", "v", "g", "d", "e", "e", "zh", "z", "i", "y", "k", "l", "m", "n", "o", "p",
                     "r", "s", "t", "u", "f", "kh", "ts", "ch", "sh", "shch", "", "y", "", "e", "yu", "ya",
                     "i", "yi", "ye", "g"]))


def _is_cyrillic(name):
    return bool(re.search(r"[Ѐ-ӿ]", str(name or "")))


def _plain(name):
    """Name in plain Latin letters: accents, apostrophes and transliteration marks
    dropped ("Olʹga" -> "olga"), Cyrillic transliterated ("Ольга" -> "olga")."""
    s = str(name or "").lower()
    if _is_cyrillic(s):
        s = "".join(CYRILLIC.get(ch, ch) for ch in s)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"[ʹʼ'`’]", "", s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _skeleton(plain):
    """Spelling-insensitive form: transliteration choices (y/j/i, kh/h, ks/x) and
    doubled letters folded together ("yuriy lyubomirskiy" ~ "yuri lubomirski")."""
    s = re.sub(r"kh", "h", plain)
    s = re.sub(r"ks", "x", s)
    s = re.sub(r"[yji]+", "i", s)
    s = re.sub(r"iu", "u", s)
    return re.sub(r"(\w)\1+", r"\1", s)


def _name_sim(a, b):
    """0..1 likeness of two names, in either script and either name order."""
    pa, pb = _plain(a), _plain(b)
    if not pa or not pb:
        return 0.0
    if pa == pb:
        return 1.0
    best = 0.0
    sa, sb = _skeleton(pa), _skeleton(pb)
    for x, y in ((pa, pb), (sa, sb), (" ".join(sorted(sa.split())), " ".join(sorted(sb.split())))):
        sm = difflib.SequenceMatcher(None, x, y)
        if sm.real_quick_ratio() > best and sm.quick_ratio() > best:
            best = max(best, sm.ratio())
    return best


def _similar(a, b, cutoff=0.85):
    return _name_sim(a, b) >= cutoff


def _parts_alike(a, b, cutoff=0.65):
    """Every part of the shorter name resembles some part of the other -- so a
    shared first name alone can't pair "Mikhail Popov" with "Mikhail Petrov"."""
    ta, tb = _skeleton(_plain(a)).split(), _skeleton(_plain(b)).split()
    if not ta or not tb:
        return False
    if len(ta) > len(tb):
        ta, tb = tb, ta
    return all(max(difflib.SequenceMatcher(None, x, y).ratio() for y in tb) >= cutoff for x in ta)


def _alt(sheet_name, page_name):
    """The sheet's spelling as an alternate for the page's -- only a Latin-letter
    one that differs (a Cyrillic spelling doesn't help identity matching)."""
    if _is_cyrillic(sheet_name) or _plain(sheet_name) == _plain(page_name):
        return None
    return sheet_name


def _status_ok(result, advanced):
    """Can a sheet line with this result be the page dancer who did (not) advance?"""
    if result == "callback":
        return advanced
    if result == "none":
        return not advanced
    return True  # alternates (sometimes promoted) and anything unrecognised


def _pair(comps, field, idx, cutoff=0.8):
    """Sheet lines -> the page dancers they are, one-to-one: exact names first,
    then the most alike remaining pairs (>= cutoff) whose callback agrees with the
    page. `comps` are (key, name, result); returns {key: standing entry}."""
    out, used = {}, set()
    by_key = {}
    for i, s in enumerate(field):
        by_key.setdefault(_key(s[2]), []).append(i)
    for k, name, _ in comps:
        for i in by_key.get(_key(name), []):
            if i not in used:
                out[k] = field[i]
                used.add(i)
                break
    cands = []
    for k, name, result in comps:
        if k in out or not name:
            continue
        for i, s in enumerate(field):
            if i not in used and _status_ok(result, s[0] < idx):
                sc = _name_sim(name, s[2])
                if sc >= cutoff and _parts_alike(name, s[2]):
                    cands.append((sc, k, i))
    for sc, k, i in sorted(cands, key=lambda c: -c[0]):
        if k not in out and i not in used:
            out[k] = field[i]
            used.add(i)
    return out


def _no_mark(section):
    """{judge: the legend's NO mark} for a sheet that leaves out dancers with no
    Yes/Alternate marks, or None when the legend doesn't say what NO is."""
    m = re.search(r"(\d+)\s*=\s*NO\b", section.get("score_legend") or "", re.I)
    judges = [j.split("=", 1) for j in (section.get("judges") or "").split("|") if j]
    if not m or not judges:
        return None
    return {(j[1] if len(j) == 2 and j[1] else j[0]): m.group(1) for j in judges}


def _orient(sections, standing, idx=0):
    """A sheet that lists couples FOLLOWER first (some events do), turned
    leader-first: if more of its couples match the page's couple at the same place
    (in this round) swapped than straight, swap every couple in it."""
    page = {}
    for s in standing:
        if s[0] == idx and s[4]:
            page.setdefault(s[3], []).append((s[1], s[2]))
    for sec in sections:
        straight = swapped = 0
        for c in sec["competitors"]:
            p = page.get(int(c["result"]) if str(c["result"] or "").isdigit() else None, [])
            lead, follow = c["leader_name"], c["follower_name"]

            def on_page(role, name):
                return any(r == role and _similar(n, name, 0.9) for r, n in p)
            straight += on_page("LEADER", lead) or on_page("FOLLOWER", follow)
            swapped += on_page("LEADER", follow) or on_page("FOLLOWER", lead)
        if swapped > straight:
            for c in sec["competitors"]:
                c["leader_name"], c["follower_name"] = c["follower_name"], c["leader_name"]


def _sums(comps, sec, couples=False):
    """bib -> judges' total for each line not called back (None when unreadable),
    scored so that HIGHER is better: sheets marking "1 = YES, 3 = NO" rank by the
    lowest total, so theirs are negated."""
    legend = sec.get("score_legend") or ""
    yes, no = re.search(r"(\d+)\s*=\s*YES", legend, re.I), re.search(r"(\d+)\s*=\s*NO\b", legend, re.I)
    sign = -1 if yes and no and float(yes.group(1)) < float(no.group(1)) else 1
    out = {}
    for c in comps:
        if c["result"] not in ("none", "alt"):
            continue
        m = re.match(r"^\d+(?:\.\d+)?", str(c["sum"] or ""))
        out[c["bib"]] = sign * float(m.group(0)) if m else None
    return out


def _extra(c):
    """A sheet line's judge marks, plus A1/A2.. for an alternate (the page only says N)."""
    extra = {"judge_marks": json.dumps(c["marks"], ensure_ascii=False) if c["marks"] else ""}
    if c["result"] == "alt":
        m = re.search(r"(\d+)", c["result_raw"] or "")
        extra["callback"] = "A%s" % (m.group(1) if m else "")
    return extra


def _couple_prelim(idx, sec, standing, known, extras, am):
    """A prelim/semi sheet of COUPLES (Strictly, Pro-Am, fixed couples). Each sheet
    couple is matched to the page's couple by either partner's name (transliterated,
    spelling variants allowed -- _pair) and both partners get the couple's marks.
    Couples the page lacks that weren't called back are added, ranked the page's
    way (couples who advanced + their position by judges' total, ties shared).
    Returns how many dancers were added."""
    _orient([sec], standing, idx)
    advanced = sum(1 for s in standing if s[1] == "LEADER" and s[0] < idx)
    comps = [c for c in sec["competitors"] if c["leader_name"] and c["follower_name"]]
    sums = _sums(comps, sec)
    field = {r: [s for s in standing if s[0] <= idx and s[1] == r and not is_redacted(s[2])]
             for r in ("LEADER", "FOLLOWER")}
    # prelim lines carry no place for _orient to go by, so orient by names: a sheet
    # whose first-named partners are mostly the page's followers is follower-first
    names = {r: {_plain(s[2]) for s in field[r]} for r in field}
    straight = sum(_plain(c["leader_name"]) in names["LEADER"] or _plain(c["follower_name"]) in names["FOLLOWER"] for c in comps)
    swapped = sum(_plain(c["leader_name"]) in names["FOLLOWER"] or _plain(c["follower_name"]) in names["LEADER"] for c in comps)
    if swapped > straight:
        for c in comps:
            c["leader_name"], c["follower_name"] = c["follower_name"], c["leader_name"]
    lp = _pair([(j, c["leader_name"], c["result"]) for j, c in enumerate(comps)], field["LEADER"], idx)
    fp = _pair([(j, c["follower_name"], c["result"]) for j, c in enumerate(comps)], field["FOLLOWER"], idx)
    matched = {(s[1], _key(s[2])) for s in list(lp.values()) + list(fp.values())}
    added = 0
    for j, c in enumerate(comps):
        lead, follow = c["leader_name"], c["follower_name"]
        extra = _extra(c)
        if j in lp or j in fp:
            for role, p, sheet in (("LEADER", lp.get(j), lead), ("FOLLOWER", fp.get(j), follow)):
                if p:
                    extras[(idx, role, _key(p[2]))] = dict(extra, alt_name=_alt(sheet, p[2]))
            continue
        if sums.get(c["bib"]) is None:
            continue  # called back but not on the page: a page/sheet mismatch -- leave it
        rank = advanced + 1 + sum(1 for v in sums.values() if v is not None and v > sums[c["bib"]])
        page_at = [s for s in field["LEADER"] if s[0] == idx and s[3] == rank and ("LEADER", _key(s[2])) not in matched]
        if page_at:  # the page has an unmatched couple at this rank: same couple spelled differently, or a mismatch
            p = page_at[0]
            if len(page_at) == 1 and (_similar(p[2], lead, 0.6) or _similar(p[4], follow, 0.6)):
                extras[(idx, "LEADER", _key(p[2]))] = dict(extra, alt_name=_alt(lead, p[2]))
                if p[4]:
                    extras[(idx, "FOLLOWER", _key(p[4]))] = dict(extra, alt_name=_alt(follow, p[4]))
                matched.add(("LEADER", _key(p[2])))
            continue
        if ("LEADER", _key(lead)) in known or ("FOLLOWER", _key(follow)) in known:
            continue  # danced an earlier round on the page but not this one: a mismatch
        for role, name, partner in (("LEADER", lead, follow), ("FOLLOWER", follow, lead)):
            standing.append((idx, role, name, rank, partner, am))
            ORIGIN[(idx, role, _key(name), rank)] = SHEET_ONLY
            known.add((role, _key(name)))
            # a hidden name's marks by place, as [147] does for one-dancer prelims -- by name
            # alone one hidden couple's marks would land on every hidden couple
            extras[(idx, role, _key(name), rank) if is_redacted(name) else (idx, role, _key(name))] = extra
        added += 2
    return added


def _individual_prelim(idx, sec, role, standing, known, extras, am):
    """A prelim/semi section of one role, one dancer per line (Jack & Jill). Each
    sheet dancer is matched to the page dancer they are (_pair: exact name, else
    transliterated / spelling variant whose callback agrees) and that page row gets
    their marks. A dancer the page lacks who wasn't called back is added, ranked the
    page's way -- unless an unmatched page dancer already holds that rank, who then
    takes the sheet's marks when the names are alike (else neither is touched), or
    a hidden page dancer at that rank, who takes the sheet's name.
    A sheet that leaves out dancers with no Yes/Alternate marks, once every one of
    its lines not called back is accounted for, gives each page dancer cut here that it left out the
    NO mark from every judge (DECISIONS.md [124]). Returns how many were added."""
    advanced = sum(1 for s in standing if s[1] == role and s[0] < idx)
    comps = [c for c in sec["competitors"] if c["name"] and not c["leader_name"] and not c["follower_name"]]
    sums = _sums(comps, sec)
    field = [s for s in standing if s[0] <= idx and s[1] == role and not is_redacted(s[2])]
    pairs = _pair([(j, c["name"], c["result"]) for j, c in enumerate(comps)], field, idx)
    matched = {_key(p[2]) for p in pairs.values()}
    added = unresolved = 0
    for j, c in enumerate(comps):
        name, extra = c["name"], _extra(c)
        p = pairs.get(j)
        if p:
            extras[(idx, role, _key(p[2]))] = dict(extra, alt_name=_alt(name, p[2]))
            continue
        if sums.get(c["bib"]) is None:
            # called back (or no total) but not on the page: a mismatch. Only a line NOT
            # called back could be a cut page dancer spelled beyond recognition
            unresolved += c["result"] != "callback"
            continue
        rank = advanced + 1 + sum(1 for v in sums.values() if v is not None and v > sums[c["bib"]])
        page_at = [s for s in field if s[0] == idx and s[3] == rank and _key(s[2]) not in matched]
        if page_at:
            if len(page_at) == 1 and _similar(page_at[0][2], name, 0.6):
                extras[(idx, role, _key(page_at[0][2]))] = dict(extra, alt_name=_alt(name, page_at[0][2]))
                matched.add(_key(page_at[0][2]))
            else:
                unresolved += 1  # can't tell which page dancer this is: touch neither
            continue
        if (role, _key(name)) in known:
            unresolved += 1  # on the page, but not in this round's field: a mismatch
            continue
        hidden = [i for i, s in enumerate(standing) if s[0] == idx and s[1] == role and s[3] == rank and is_redacted(s[2])]
        if hidden:  # the page hides a dancer at this rank: that's them -- take the sheet's name, as finals do
            e = standing[hidden[0]]
            standing[hidden[0]] = (e[0], e[1], name, e[3], e[4], e[5])
            ORIGIN[(e[0], e[1], _key(name), e[3])] = SHEET_NAMED
            FILLED[role] += 1
        else:
            standing.append((idx, role, name, rank, None, role.lower() if am else ""))
            ORIGIN[(idx, role, _key(name), rank)] = SHEET_ONLY
            added += 1
        known.add((role, _key(name)))
        extras[(idx, role, _key(name), rank) if is_redacted(name) else (idx, role, _key(name))] = extra
    # the one hidden dancer called back on the sheet and the one on the page are the same
    # dancer; with two or more there's no telling which is which, so none get marks ([147])
    sheet_hidden = [c for c in comps if is_redacted(c["name"]) and c["result"] == "callback"]
    # a dancer called back here is one eliminated in a LATER round (standing is cumulative);
    # their row for this round is carried forward with place 1 ([51])
    page_hidden = [s for s in standing if s[0] < idx and s[1] == role and is_redacted(s[2])]
    if len(sheet_hidden) == 1 and len(page_hidden) == 1:
        extras[(idx, role, _key(page_hidden[0][2]), 1)] = _extra(sheet_hidden[0])
        HIDDEN_CALLBACK[role] += 1
    no = _no_mark(sec) if sec.get("omits_no_marks") and not unresolved else None
    if no:  # every line not called back is accounted for: the dancers cut here still unmatched were left off
        zero = json.dumps(no, ensure_ascii=False)
        for s in standing:
            if (s[0] == idx and s[1] == role and _key(s[2]) not in matched and (idx, role, _key(s[2])) not in extras
                    and not is_redacted(s[2])):  # a hidden page dancer can't be matched by name -- not "left off" ([147])
                extras[(idx, role, _key(s[2]))] = {"judge_marks": zero}
                ZEROED[role] += 1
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
                        # matched by name AND place: with uneven numbers a dancer can
                        # dance twice in one final (Old Town Swing 2016's Newcomer final:
                        # Simo Kankaanpää 3rd and 5th), so a name already placed
                        # elsewhere doesn't make this place's entry known (DECISIONS.md [125])
                        if any(_key(standing[i][2]) == _key(name) for i in at):
                            pass
                        elif len(at) == 1 and hidden and not is_redacted(name):
                            e = standing[hidden[0]]   # hidden name at this place: take the sheet's
                            standing[hidden[0]] = (e[0], e[1], name, e[3], e[4] if not is_redacted(e[4] or "x") else partner, e[5])
                            ORIGIN[(e[0], e[1], _key(name), e[3])] = SHEET_NAMED
                            other = "FOLLOWER" if role == "LEADER" else "LEADER"
                            for i in by_place.get((0, other, place), []):  # the partner's entry names them too
                                o = standing[i]
                                if o[4] and is_redacted(o[4]):
                                    standing[i] = (o[0], o[1], o[2], o[3], name, o[5])
                        elif not at:
                            standing.append((0, role, name, place, partner, am))
                            ORIGIN[(0, role, _key(name), place)] = SHEET_ONLY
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
                                extras[(0, role, _key(page_name), place)] = {"judge_marks": marks, "alt_name": name}
                            continue
                        else:
                            continue
                        known.add((role, _key(name)))
                        extras[(0, role, _key(name), place)] = {"judge_marks": marks}
            continue
        for sec in sections:  # prelim/semi
            lines = [c for c in sec["competitors"] if c["name"] or c["leader_name"]]
            if sum(1 for c in lines if c["leader_name"] and c["follower_name"]) * 2 > len(lines):
                added += _couple_prelim(idx, sec, standing, known, extras, am)
                continue
            role = _sheet_role(sec)
            if not role:  # title in another language: the role most of its dancers have on the page
                names = {_plain(c["name"]) for c in sec["competitors"]}
                votes = Counter(s[1] for s in standing if _plain(s[2]) in names)
                top = votes.most_common(2)
                if top and top[0][1] >= 3 and (len(top) == 1 or top[0][1] >= 3 * top[1][1]):
                    role = top[0][0]
            if not role:
                continue
            added += _individual_prelim(idx, sec, role, standing, known, extras, am)
    return added


def latinize_sheets(results):
    """Russian sheets print names in Cyrillic; the same people are usually on the
    event's results page in Latin letters. Before matching, give each Cyrillic sheet
    name the page's spelling when exactly one name anywhere on the event's page is
    clearly it (transliterated likeness >= 0.9, every part alike, no runner-up within
    0.05) -- so a dancer the sheet adds or a hidden name it fills reads as the page
    would print it (DECISIONS.md [124]). Others keep the sheet's spelling."""
    pool = set()
    for contest in results:
        for rnd in contest.get("rounds") or []:
            for rk in rnd.get("rankings") or []:
                for n in (rk.get("competitorName"), rk.get("partnerName")):
                    n = str(n or "").strip()
                    if n and not _is_cyrillic(n) and not is_redacted(n):
                        pool.add(n)
    if not pool:
        return
    cache = {}

    def initials(n):
        return frozenset(t[0] for t in _skeleton(_plain(n)).split())
    by_initials = {}
    for p in pool:
        by_initials.setdefault(initials(p), []).append(p)

    def latin(name):
        if name not in cache:
            scored = sorted(((_name_sim(name, p), p) for p in by_initials.get(initials(name), [])), reverse=True)[:2]
            best = scored[0] if scored and scored[0][0] >= 0.9 and _parts_alike(name, scored[0][1]) else None
            if best and len(scored) > 1 and scored[1][0] >= best[0] - 0.05 and _plain(scored[1][1]) != _plain(best[1]):
                best = None
            cache[name] = best[1] if best else name
        return cache[name]
    for contest in results:
        for rnd in contest.get("rounds") or []:
            for sec in SHEETS.get(str(rnd.get("roundId")), []):
                for c in sec["competitors"]:
                    for k in ("name", "leader_name", "follower_name"):
                        if c[k] and _is_cyrillic(c[k]):
                            c[k] = latin(c[k])


def _apply_extras(row, round_idx, role_word, name, extras, fallback=None):
    role_key = {"leaders": "LEADER", "followers": "FOLLOWER"}.get(role_word, role_word)

    def get(role, who):  # a final's marks are per place: one dancer can place twice
        # -- and so are a hidden dancer's in any round: every hidden name is the same
        # placeholder, so by name alone one's marks would land on all of them ([147])
        return extras.get((round_idx, role, _key(who), row["place"]) if round_idx == 0 or is_redacted(who) else
                          (round_idx, role, _key(who)))
    e = get(role_key, name)
    if fallback:  # a couple row: alternate spellings for both partners, "leader and follower"
        f = get(fallback[0], fallback[1])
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
    ORIGIN.clear()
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
        seen_couples, seen_dancers = set(), set()
        for elim, role, name, rank, partner, am_side in own_round:
            if is_switch:
                rows_out.append({
                    "event": event_name, "event_date": event_date,
                    "division": base_div, "division_type": div_type, "round": label,
                    "role": "switch", "place": rank, "competitors": name,
                    "callback": own_callback,
                    "judge_marks": "", "source_url": url,
                    "origin": origin_of(elim, role, name, rank, partner),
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
                    "origin": origin_of(elim, role, name, rank, partner),
                }, round_idx, "LEADER", leader, extras, ("FOLLOWER", follower)))
            else:
                rows_out.append(_apply_extras({
                    "event": event_name, "event_date": event_date,
                    "division": base_div, "division_type": div_type, "round": label,
                    "role": ROLE_WORD[role], "place": rank, "competitors": name,
                    "callback": own_callback,
                    "judge_marks": "", "source_url": url,
                    "origin": origin_of(elim, role, name, rank, partner),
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
                    "origin": "; ".join(x for x in (CARRIED, origin_of(elim, role, name, rank, partner)) if x),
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
                    "origin": "; ".join(x for x in (CARRIED, origin_of(elim, role, name, rank, partner)) if x),
                }, round_idx, "LEADER", leader, extras, ("FOLLOWER", follower)))
            else:
                if (role, _key(name)) in seen_dancers and not is_redacted(name):
                    continue  # placed twice in a later round: still one row here
                seen_dancers.add((role, _key(name)))
                rows_out.append(_apply_extras({
                    "event": event_name, "event_date": event_date,
                    "division": base_div, "division_type": div_type, "round": label,
                    "role": ROLE_WORD[role], "place": 1, "competitors": name,
                    "callback": "Y",
                    "judge_marks": "", "source_url": url,
                    "origin": "; ".join(x for x in (CARRIED, origin_of(elim, role, name, rank, partner)) if x),
                }, round_idx, ROLE_WORD[role], name, extras))


def dancer_locations(native_id, event_name, event_date, url, results, out):
    """Each named dancer's home as the event's results page gives it: every ranking
    entry carries `competitorCityAndState` / `competitorCountry` (and the partner's),
    as the dancer registered it. One row per event, name and location, counting the
    entries that gave it: the dancer's own (`n_own_entries`) and those where they
    were listed as someone's partner (`n_partner_entries`), so a disagreement can be
    settled in the dancer's favour. A dancer who hid their name hid their location
    too (`*******`): hidden names are left out, along with the few that still show
    a location, and so are entries that give no location. Text is kept as given
    ("Moskva", "Moscow, Moscow"); tidying it is downstream's job."""
    seen = {}
    for contest in results:
        for rnd in contest.get("rounds") or []:
            for rk in rnd.get("rankings") or []:
                for who in ("competitor", "partner"):
                    name = str(rk.get(who + "Name") or "").strip()
                    if not name or is_redacted(name):
                        continue
                    city = html.unescape(str(rk.get(who + "CityAndState") or "")).strip()
                    country = str(rk.get(who + "Country") or "").strip().upper()
                    if is_redacted(city):
                        city = ""
                    if is_redacted(country):
                        country = ""
                    if not city and not country:
                        continue  # nothing given (mostly a partner entry the page leaves bare)
                    counts = seen.setdefault((name, city, country), {"competitor": 0, "partner": 0})
                    counts[who] += 1
    for (name, city, country), n in seen.items():
        out.append({"native_event_id": native_id, "event": event_name, "event_date": event_date,
                    "name": name, "city_state": city or None, "country": country or None,
                    "n_own_entries": n["competitor"], "n_partner_entries": n["partner"],
                    "source_url": url})


# builds one contest's rows: dc_clean_sheets.py's scoresheet-first builder, which reads
# the page through process_contest() above and then rebuilds each round from its
# sheet (DECISIONS.md [149]); process_contest() alone is the page-first build
CONTEST_BUILDER = None


def main():
    if not os.path.isdir(CACHE):
        raise SystemExit("no cache at %s -- run dc_scrape.py first" % CACHE)
    files = [f for f in os.listdir(CACHE) if re.match(r"^\d+\.json$", f)]
    print("cache files: %d" % len(files))

    rows_out = []
    locations_out = []  # dc_dancer_locations: each dancer's home as the results page gives it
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

        m = re.search(r"/eventpage/(\d+)/", url)
        dancer_locations(m.group(1) if m else url, event_name, event_date, url, results, locations_out)
        latinize_sheets(results)
        for contest in results:
            (CONTEST_BUILDER or process_contest)(event_name, event_date, url, contest, rows_out, rej)

    os.makedirs(DEST, exist_ok=True)
    catalog.save("dc_rejections", [
        {"event": ev, "division": div, "reason": why, "source_url": u, "count": c}
        for (ev, div, why, u), c in sorted(rej.items())])

    for r in rows_out:
        r.setdefault("origin", "")
        for k in ("bib", "sheet_competitors", "page_place", "page_callback", "place_range"):
            r.setdefault(k, None)
    catalog.save("dc_results", rows_out)
    catalog.save("dc_dancer_locations", locations_out)
    print("dancer locations: %d (event, name, place) rows" % len(locations_out), flush=True)
    print("competitors added from round scoresheets: %d" % sum(ADDED.values()), flush=True)
    print("hidden prelim names filled from sheets: %d" % sum(FILLED.values()), flush=True)
    print("dancers given NO marks (left off a no-votes sheet): %d" % sum(ZEROED.values()), flush=True)
    print("hidden called-back dancers given their sheet line's marks (DECISIONS.md [147]): %d"
          % sum(HIDDEN_CALLBACK.values()), flush=True)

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
    # dc_results is the scoresheet-first build ([149])
    import dc_clean_sheets
    dc_clean_sheets.main()
