"""Normalize the scoring.dance HTML cache into one tidy results CSV.

Reads every cached contest page under "01_raw/scoringdance"
(written by sd_scrape.py) and writes:

  sd_results.csv         one row per competitor per table
  sd_event_editions.csv  one row per distinct event instance (grouped by
                         the numeric event id embedded in every
                         source_url -- shared across that event's several
                         contest pages) -- same idea as
                         wsdc_event_editions.csv, one level up: this is
                         "every time this event ran," per this platform.
                         Also carries every WSDC id this source already
                         linked for that edition (data-wsdc) -- a free,
                         ready-made head start on event matching wherever
                         it's present, since it needs no name comparison
                         at all.

Page anatomy:
  - <title>: "<division> results - <event>"
  - a sentence "... in <country> at MM/DD/YYYY." -> the event date
  - judges: <th TITLE="Full Name">; a chief judge whose column is empty for
    a row is simply absent from that row's marks dict
  - rows: <tr data-rownum="N"> with <td> cells; competitor names are cells
    with no TITLE attribute that aren't pure numbers; some competitor cells
    carry <a data-wsdc="12345">, a direct link to a WSDC registry id
  - finals: judge cells hold ordinals, placement cell holds "1st"/"2nd" in <b>
  - prelims: judge cells hold Yes/No/Alt1-3 (normalized to Y/N/A1-3); a
    bolded "Sum of marks" (Σ) cell holds each row's total, and placement
    is a dense rank off that total, computed here (DECISIONS.md [43]) --
    not something the page states directly, and not row order either
    (row order is only the last-resort fallback if a table somehow has no
    Sum cell at all, which the live corpus never actually does)
  - scratched rows (class contains is_scratched) are skipped

IMPORTANT structural fact, confirmed by fetching a live prelim page before
writing this: a Jack & Jill PRELIM round can render as TWO SEPARATE <table>
blocks on one page (one per role), with no distinguishing label between
them anywhere in the markup. Parsing only the page's first <thead>/<tbody>
(as a naive regex search would) silently drops the second table's rows --
half the field. This walks every <table>...</table> block on the page, not
just the first, and tags rows with table_index rather than guessing a
"leaders"/"followers" label the HTML doesn't actually provide.

Since neither table says which role it is, `resolve_roles()` (DECISIONS.md
[41]) fills in `role` after the fact by cross-referencing each
(event, division, table_index) group's wsdc_ids against that same
event+division's FINAL round, where role is explicit -- see its docstring.
This resolves the large majority of prelim/semi rows; a table where no one
reached finals is left with role="" exactly as before.

No WCS filter here: scoring.dance also hosts non-WCS events (bachata,
zouk, ...), and this used to drop an entire event if fewer than 10% of its
rows linked a WSDC registry id (data-wsdc) -- removed per Todd's direction
(DECISIONS.md [38]): capture everything at this stage, let the crosswalk
and the "wsdc_pointed_*" competition_bucket values
(03_primary/merge/calculated_fields.py) do the actual WCS-vs-other-style
split downstream, on stronger evidence (a real WSDC placement) than an
event-level link-density heuristic ever had access to.

Usage: py sd_clean.py
"""
import datetime
import html as html_lib
import json
import os
import re
import sys
from collections import Counter, OrderedDict, defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))  # the repo root: config.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))  # Data Modelling: catalog.py
import config  # noqa: E402
import catalog  # noqa: E402

CACHE = config.dest_dir("01_raw", "scoringdance")
DEST = config.dest_dir("02_intermediate", "scoringdance")
OUT = catalog.path("sd_results")
REJECTS = catalog.path("sd_rejections")
EDITIONS_OUT = catalog.path("sd_event_editions")

MARK_MAP = {"yes": "Y", "no": "N", "alt1": "A1", "alt2": "A2", "alt3": "A3",
            "y": "Y", "n": "N", "a1": "A1", "a2": "A2", "a3": "A3"}

# Stands in for a competitor whose name cell the source page itself left
# empty -- confirmed live (DECISIONS.md [57]): Boogie By the Bay 2025's
# "Strictly Intermediate final" has <td class=""></td> for the partner in
# 2 of its 10 rows, with everything else about the row (bib #, judge
# marks, wsdc_id, placement) present and real. A distinct, greppable
# marker rather than silently dropping the slot (which made these rows
# look solo and left `role` unresolved) or leaving it blank (which reads
# as "no one was here" instead of "someone was, unnamed").
MISSING_NAME = "(name not provided)"

# A name the page blurs (class "blured", on the cell or a span inside it) is a
# scrambled stand-in -- "Becazoon Dexflaas" at SwingTime Denver 2024's Champions
# final -- not a name: kept as the shared hidden-name placeholder every source's
# hidden names use, so it's `redacted` downstream; its blurred marks are dropped
# (DECISIONS.md [137]).
BLURRED_NAME = "******* *******"
BLURRED_RE = re.compile(r'class="[^"]*\bblured\b')

# Internal-only placeholder for a blank name-slot cell, used while a
# table's rows are still being collected -- only resolved to MISSING_NAME
# (a real missing partner) or dropped (a solo-format table whose template
# always renders an empty 2nd column) once every row in the table has
# been seen. See parse_table()'s `saw_real_pair` check.
BLANK_SLOT = object()


def strip_tags(html_str):
    return html_lib.unescape(re.sub(r"<[^>]+>", "", html_str))


def cell_text(cell):
    return re.sub(r"\s+", " ", strip_tags(cell)).strip()


def cell_title(cell):
    m = re.search(r'TITLE="([^"]+)"', cell, re.I)
    return m.group(1) if m else None


def cell_wsdc(cell):
    m = re.search(r'data-wsdc="(\d+)"', cell)
    return m.group(1) if m else None


def ordinal_to_int(s):
    m = re.match(r"^(\d+)(st|nd|rd|th)?$", s.strip())
    return int(m.group(1)) if m else None


def parse_rows(tbody_html):
    """Yield (row_class, cell_htmls) for each <tr> in a <tbody> block."""
    for tr in re.findall(r"<tr([^>]*)>(.*?)</tr>", tbody_html, re.S):
        attrs, inner = tr
        m = re.search(r'class="([^"]*)"', attrs)
        cls = m.group(1) if m else ""
        cells = re.findall(r"(<td[^>]*>.*?</td>)", inner, re.S)
        yield cls, cells


def parse_table(thead_html, tbody_html, is_final, event=None, division=None, url=None, rej=None):
    """Yield row dicts for one table block (one role's field). `event`/
    `division`/`url`/`rej` exist only so a row with no usable
    competitor-name cell gets logged rather than silently dropped
    (DECISIONS.md [36])."""
    judges = []
    if thead_html:
        for th in re.findall(r"<th[^>]*TITLE=\"([^\"]+)\"[^>]*>", thead_html):
            judges.append(re.sub(r"\s*\(Chiefjudge\)\s*", "", th).strip())

    raw_rows = []  # (names, wsdcs, marks, place, sum_score, callback) per
    # row, names possibly containing BLANK_SLOT -- finalized into
    # block_rows below, once every row in this table has been seen
    # (DECISIONS.md [57])
    alt_num = 0  # numbers "alternate"-classed rows in the order they
    # appear -- verified live (DECISIONS.md [59]): a table's rows are
    # already in score order, so the first "alternate" row really is the
    # 1st alternate, the next the 2nd, etc.
    for cls, cells in parse_rows(tbody_html):
        if "is_scratched" in cls or not cells:
            continue
        cls_norm = cls.strip()
        # The page itself color-codes each row by outcome (green/yellow/
        # grey via these classes) -- confirmed live: "callback" (Y),
        # "alternate" (numbered by appearance order), or no class at all
        # (N). Finals never carry a meaningful class here (there's no
        # "next round" to advance out of) -- one stray mislabeled-as-final
        # page aside (DECISIONS.md [59]), gated on `is_final` rather than
        # trusted from class alone.
        if is_final:
            callback = ""
        elif cls_norm == "callback":
            callback = "Y"
        elif cls_norm == "alternate":
            alt_num += 1
            callback = "A%d" % alt_num
        else:
            callback = "N"
        names, wsdcs, marks, place, sum_score = [], [], {}, None, None
        seen_title = False  # name cells always precede the first
        # TITLE-bearing (judge) cell in a row -- verified live across the
        # whole page structure -- so this cleanly scopes the blank-name
        # handling below to the name-cell region only, and never to the
        # unrelated trailing empty action cell every row also has (after
        # the placement cell, well past any TITLE cell).
        for cell in cells:
            title = cell_title(cell)
            text = cell_text(cell)
            if title:
                seen_title = True
                if text and not BLURRED_RE.search(cell):  # a blurred mark is scrambled too ([137])
                    marks[title.replace(" (Chiefjudge)", "").strip()] = \
                        MARK_MAP.get(text.lower(), text)
                continue
            if re.search(r"<b>", cell) and re.match(r"^\d+(\.\d+)?(st|nd|rd|th)?$", text):
                # finals have a genuine bolded ordinal placement cell (e.g.
                # "1st"); prelim/semi tables instead have a bolded, numeric
                # (sometimes fractional, e.g. "24.5") "Sum of marks" (Σ)
                # cell -- which this same <b>+digits check used to mistake
                # for a placement (DECISIONS.md [41]) before is_final
                # gating was added. Now captured properly either way: as
                # the real placement for finals, or as the sort key for a
                # dense rank computed below for prelim/semi (DECISIONS.md
                # [43]).
                if is_final:
                    place = ordinal_to_int(text)
                else:
                    sum_score = float(text)
                continue
            # not a name: a bib number -- or a drawn couple's two, "657/661"
            # (Aloha Open 2026 "All Aloha J&J final", DECISIONS.md [131])
            # and only before the judges' marks: a cell after them is a score --
            # Valentine Swing 2024's Newcomer prelim has a "+0.1" adjustment
            # cell, which made its table look paired ([132])
            if text and not seen_title and not re.match(r"^[\d.\-/\s]+$", text):
                names.append(BLURRED_NAME if BLURRED_RE.search(cell) else text)
                wsdcs.append(cell_wsdc(cell) or "")
            elif not text and not seen_title and names:
                # a blank name-slot cell, but only once this row has
                # already captured a real name -- i.e. a candidate partner
                # slot, not the row's only (possibly just-not-yet-reached)
                # name cell. Whether it's really a missing partner (vs.
                # e.g. a solo-format division whose page template still
                # renders an empty second column for every row) can't be
                # told from this one row alone -- resolved once every row
                # in the table has been seen, below.
                names.append(BLANK_SLOT)
                wsdcs.append("")
        if not any(n and n is not BLANK_SLOT for n in names):
            if rej is not None:
                rej[(event, division, "row with no usable competitor-name cell", url)] += 1
            continue
        raw_rows.append((names, wsdcs, marks, place, sum_score, callback))

    # A blank slot only means "a real partner whose name wasn't entered"
    # if SOME row in this same table proves it's actually a paired
    # format -- i.e. has a genuine 2nd name. Verified live (DECISIONS.md
    # [57]): "Line Dance" final tables render an empty 2nd-name column on
    # EVERY row (a solo format; the site's table template isn't format-
    # specific), vs. Boogie By the Bay 2025's "Strictly Intermediate
    # final", where 8 of 10 rows have a real partner and only 2 are
    # blank -- real evidence a name was left out. Only the latter shape
    # gets MISSING_NAME; the former is left exactly as it always was
    # (solo row, blank slot silently dropped).
    # a prelim/semi table the page colours no row of says nothing about who advanced:
    # its callbacks are blank, not "N" ([158]; Arousa Westie Fest 2026's leaders)
    if not is_final and raw_rows and all(cb == "N" for *_, cb in raw_rows):
        raw_rows = [(*x[:5], "") for x in raw_rows]
    n_pairs = sum(1 for names, _, _, _, _, _ in raw_rows
                  if sum(1 for n in names if n and n is not BLANK_SLOT) >= 2)
    saw_real_pair = n_pairs > 0
    # A prelim/semi table is a couples' table only when at least half its rows
    # name two dancers (DECISIONS.md [132]); a few partners shown beside mostly
    # single dancers (a Jackpot & Jill draw, a Pro-Am J&J's one listed pro) keep
    # the one-dancer rows they always had.
    paired_round = is_final or (raw_rows and n_pairs * 2 >= len(raw_rows))

    block_rows = []  # collected first, so a prelim/semi table can be dense-
    # ranked off the WHOLE table's Sum-of-marks column before place is set
    for names, wsdcs, marks, place, sum_score, callback in raw_rows:
        if saw_real_pair and paired_round:
            names = [MISSING_NAME if n is BLANK_SLOT else n for n in names]
        else:
            names, wsdcs = zip(*[(n, w) for n, w in zip(names, wsdcs) if n is not BLANK_SLOT]) \
                if any(n is not BLANK_SLOT for n in names) else ([], [])
            names, wsdcs = list(names), list(wsdcs)
        # a couple keeps both names in every round of a paired table -- a
        # strictly or drawn-couple prelim lists "leader, follower" on each row
        # just as its final does; before DECISIONS.md [132] a prelim/semi row
        # kept only the first, dropping every follower
        if len(names) >= 2 and paired_round:
            competitors = "%s and %s" % (names[0], names[1])
            wsdc_ids = "|".join(wsdcs[:2])
        else:
            competitors = names[0]
            wsdc_ids = wsdcs[0] if wsdcs else ""
        block_rows.append({
            "competitors": competitors, "wsdc_ids": wsdc_ids,
            "marks": marks, "place": place, "sum_score": sum_score,
            "callback": callback,
        })

    # Standard competition rank (RANK(), gaps -- 1,2,2,4, not dense rank's
    # 1,2,2,3) by Sum-of-marks for prelim/semi tables -- verified against
    # the whole corpus before shipping: every prelim/semi row (148,942 of
    # them) carries exactly one bolded numeric cell, so this always has a
    # sort key to work with; ties share the rank of the first (best) tied
    # row, the next distinct score's rank skipping ahead by the tie
    # group's size.
    rank_by_score = {}
    if not is_final:
        sorted_scores = sorted((r["sum_score"] for r in block_rows
                                 if r["sum_score"] is not None), reverse=True)
        for i, score in enumerate(sorted_scores):
            rank_by_score.setdefault(score, i + 1)

    for rownum, r in enumerate(block_rows, start=1):
        if r["place"] is not None:
            place = r["place"]
        elif r["sum_score"] is not None and rank_by_score:
            place = rank_by_score[r["sum_score"]]
        else:
            place = rownum
        yield {
            "place": place,
            "competitors": r["competitors"],
            "wsdc_ids": r["wsdc_ids"],
            "callback": r["callback"],
            "judge_marks": json.dumps(r["marks"]) if r["marks"] else "",
        }


def is_final_page(division):
    """True for a final's own results page. A "quarterfinal" page also
    contains the word "final" but is an earlier round (DECISIONS.md [77])
    -- not seen live yet (scoring.dance labels them "quarter"), guarded
    so it can't silently become a final if it ever is."""
    d = division.lower()
    return "final" in d and "quarter" not in d


def division_root(division):
    """Division text with the trailing round word stripped, so a
    prelim/semi page can be matched back to its own final (e.g. "Novice
    Jack&Jill semi" -> "Novice Jack&Jill", same root as "...final")."""
    return re.sub(r"\s*(prelim|semi|quarter|final)s?\s*$", "", division, flags=re.I).strip()


MAJORITY_MIN_MATCHES = 3
MAJORITY_MIN_SHARE = 0.75


def majority_role(leader_overlap, follower_overlap):
    """(role, ambiguous) for one prelim/semi/quarter table, from how many of
    its competitors appear as a leader vs. a follower in the same
    division's final. One side only -> that side. Both sides -> the
    majority, but only when it's clear: at least MAJORITY_MIN_MATCHES
    matches and MAJORITY_MIN_SHARE of all of them (DECISIONS.md [78]).
    Found live: Bavarian Open 2024's Newcomer leaders' table matched 10
    final leaders and 1 final follower -- one dancer entered both roles --
    and the old any-overlap-on-both-sides rule left all 19 leaders
    role-less. A genuine split (the "Role Rotation" contests, 4-5 vs 4-5,
    where dancers swap roles by design) is still rejected as ambiguous
    rather than guessed."""
    if not leader_overlap and not follower_overlap:
        return None, False
    if not follower_overlap:
        return "leader", False
    if not leader_overlap:
        return "follower", False
    top = max(leader_overlap, follower_overlap)
    if top >= MAJORITY_MIN_MATCHES and top >= MAJORITY_MIN_SHARE * (leader_overlap + follower_overlap):
        return ("leader" if leader_overlap > follower_overlap else "follower"), False
    return None, True


def resolve_roles(rows_out, rej):
    """Fill in `role` ("leader"/"follower") for prelim/semi/quarter rows.
    Rows already tagged role="switch" (set in main(), DECISIONS.md [48])
    are skipped entirely here, on both sides: they never contribute to the
    leader/follower reference sets built below (a switch dancer's wsdc_id
    genuinely belongs on both sides across a division, which would only
    pollute the sets for divisions that DO have a real leader/follower
    split), and their own group is never re-examined, since "switch" is
    already the correct, final answer for them.

    Confirmed live (DECISIONS.md [41]): a J&J prelim/semi round renders as
    two separate <table> blocks (tagged `table_index` 0/1, one per role)
    with no role label anywhere in the markup -- checked both tables'
    <thead>s, the page heading above the table, and the event index
    page's round links. So this can't be read off the page directly.

    The one reliable in-corpus signal: a final round's row IS explicit
    about role (parse_table's is_final branch keeps leader/follower
    position, and sd_slots() downstream splits it that way). So for each
    (event, division_root, table_index) group of non-final rows, check
    whether any wsdc_id in that group also appears as a leader or
    follower in that same event+division's final -- whichever side
    matches, tag the WHOLE table (one table = one role, consistently).
    Verified against the full corpus before shipping: resolves 135,880 of
    140,133 non-final rows (97%); the remainder (no one from that table
    reached finals) is left with role="" exactly as before -- not a
    regression, just genuinely unresolvable without a final to compare
    against.

    Falls back to matching on `competitors` text when a group has NO
    wsdc_id overlap with its final at all (Todd's direction, DECISIONS.md
    [56]) -- common for newcomer divisions specifically, since a wsdc_id
    is only issued after a dancer's first WSDC point, so an entire
    newcomer field can go through scoring.dance with none of its own
    rows ever linking one, even when a real final with real names to
    compare against exists right there on the site. Same tied-overlap
    guard as the id path: if a table's names match BOTH the final's
    leader names and its follower names without a clear majority
    (majority_role()), it's rejected as ambiguous rather than guessed at, so a same-name collision (small odds in a
    single division's field, but not zero) fails safe instead of
    silently mislabeling a whole table.
    """
    finals_leader = defaultdict(set)
    finals_follower = defaultdict(set)
    finals_leader_names = defaultdict(set)
    finals_follower_names = defaultdict(set)
    for r in rows_out:
        if not is_final_page(r["division"]) or r["role"] == "switch":
            continue
        key = (r["event"], division_root(r["division"]))
        # positional, NOT `[w for w in ... if w]` -- filtering blanks
        # before indexing loses which SIDE was blank. Found live
        # (DECISIONS.md [47]): "|16570" (leader has no WSDC link on the
        # page, follower does) filters down to a single-element list, so
        # `ids[0]` silently became the FOLLOWER's id under the old code --
        # 1,300 final rows across the corpus hit this exact shape.
        parts = r["wsdc_ids"].split("|")
        # A row where BOTH slots carry the same wsdc_id carries no role
        # signal at all -- found live (DECISIONS.md [50]), 3 Pro-Am finals
        # at SwingCouver 2025 where the page itself duplicates the
        # amateur's own name/id into the pro's cell (pro info not
        # entered), e.g. "Henry Phan and Henry Phan" both linking wsdc_id
        # 17223. Left in, that one id would land in BOTH finals_leader and
        # finals_follower, poisoning the ambiguity check for every
        # prelim/semi table that competitor appears in -- not just their
        # own entry, the WHOLE table, even competitors with no such issue.
        same_person = len(parts) >= 2 and parts[0] and parts[0] == parts[1]
        if len(parts) >= 1 and parts[0] and not same_person:
            finals_leader[key].add(parts[0])
        if len(parts) >= 2 and parts[1] and not same_person:
            finals_follower[key].add(parts[1])
        # competitors is always "<leader> and <follower>" for a paired
        # final row (parse_table's is_final/2-name branch, same position
        # convention split_couple()/sd_slots() rely on downstream) --
        # same same-person guard as above, by name instead of id, so a
        # duplicated-name row can't poison both name sets either.
        name_parts = r["competitors"].split(" and ", 1)
        if len(name_parts) == 2:
            lname, fname = name_parts[0].strip().casefold(), name_parts[1].strip().casefold()
            if lname and fname and lname != fname:
                finals_leader_names[key].add(lname)
                finals_follower_names[key].add(fname)

    no_final = defaultdict(list)  # (event, root) -> tables with no final to compare against
    groups = defaultdict(list)
    for r in rows_out:
        # a couple row already names both roles, in leader-first order ([132])
        if is_final_page(r["division"]) or r["role"] in ("switch", "couple"):
            continue
        key = (r["event"], division_root(r["division"]), r["table_index"])
        groups[key].append(r)

    for (event, root, t_idx), group_rows in groups.items():
        lset = finals_leader.get((event, root), set())
        fset = finals_follower.get((event, root), set())
        wids = set()
        for r in group_rows:
            wids.update(w for w in r["wsdc_ids"].split("|") if w)
        lov, fov = len(wids & lset), len(wids & fset)
        role, ambiguous = majority_role(lov, fov)
        how = "table matched to the contest's final by WSDC ids ([41])"
        if ambiguous:
            # this group can span more than one page (a division's prelim
            # AND semi round share a table_index group -- see the grouping
            # above), so there's no single url; list every distinct one.
            urls = "|".join(sorted({r["source_url"] for r in group_rows}))
            rej[(event, root, "prelim/semi table role ambiguous (tied leader/follower overlap)", urls)] += 1
            continue
        if not role:
            lname_set = finals_leader_names.get((event, root), set())
            fname_set = finals_follower_names.get((event, root), set())
            names = {r["competitors"].strip().casefold() for r in group_rows}
            lnov, fnov = len(names & lname_set), len(names & fname_set)
            role, ambiguous = majority_role(lnov, fnov)
            how = "table matched to the contest's final by names ([56])"
            if ambiguous:
                urls = "|".join(sorted({r["source_url"] for r in group_rows}))
                rej[(event, root, "prelim/semi table role ambiguous by name (tied leader/follower overlap)", urls)] += 1
                continue
        if role:
            for r in group_rows:
                r["role"], r["role_source"] = role, how
        elif not (lset or fset or finals_leader_names.get((event, root)) or finals_follower_names.get((event, root))):
            no_final[(event, root)].append((t_idx, group_rows, wids))

    roles_from_history(no_final, rej)


HISTORY_MIN, HISTORY_SHARE = 3, 0.8
FLIP_MIN_VOTES, FLIP_MIN_SHARE = 5, 0.9


def couples_follower_first(rows_out):
    """Put a couples table listed follower first back in leader-first order,
    in place; returns the (url, division) tables flipped (DECISIONS.md [132]).
    scoring.dance usually lists a couple leader first, but not always, and not
    per contest: Monterey Swingfest 2025/2026 list their All-American prelims
    follower first and their finals leader first; Berlin Swing Revolution
    2025's "History Jack&Jill" the other way round. The evidence is the WSDC
    ids the page prints: per table, a first name who usually leads (WSDC
    placements) and a second who usually follows vote leader-first, and the
    reverse votes follower-first; the table flips on a clear follower-first
    majority (>= FLIP_MIN_VOTES votes, >= FLIP_MIN_SHARE). Only a settled
    history counts (>= HISTORY_MIN placements, >= HISTORY_SHARE in one role):
    a newcomer's later WSDC record says little about the role they danced
    here -- Ava Schwartz led Rose City Swing 2026's Newcomer final, then
    mostly followed (1 lead, 4 follows), and a looser first version flipped
    23 Newcomer finals the wrong way. So Newcomer tables are skipped (WSDC's
    own Newcomer finals are still checked by [97]), and both sides of the
    couple must vote (>= 2 follower-first votes each from the first and the
    second name): at SwingVester 2025/26 and Westie Spring Thing 2024 only the
    Newcomer leaders' ids were printed, women who led then and follow now.
    Except a table whose other column has no printed ids at all, so nothing
    there can disagree (DECISIONS.md [139]): D-Town Swing 2024's All-European
    semi and final, and Boogie by the Bay 2024's Next Generational (JunF)
    final -- junior followers listed first, unlinked, beside their leaders.
    And a small final with 4 votes, none against and both sides voting
    (DECISIONS.md [142]): Bavarian Open 2019's six-couple Jack&Jill Juniors
    final, listed follower first -- the only table that changes.
    Checked against WSDC's placements at the
    event itself on the 20 pages where both apply: 20 agree, none disagree.
    Switch and Pro-Am tables
    are left alone -- no fixed roles, and Pro-Am pairs are sorted out from the
    division text downstream. [97]'s WSDC-placement check (dancer_identity.py)
    then sees these tables leader first and leaves them alone."""
    counts = defaultdict(Counter)
    for p in catalog.load("wsdc_placements"):
        counts[p["wscid"]][p["role"]] += 1
    usual = {}
    for w, c in counts.items():
        top = "leader" if c["leader"] > c["follower"] else "follower"
        if c["leader"] + c["follower"] >= HISTORY_MIN and c[top] >= HISTORY_SHARE * (c["leader"] + c["follower"]):
            usual[w] = top
    # (url, division, table) -> [leader first, follower first, follower-first votes
    # from the first name, from the second name]
    votes = defaultdict(lambda: [0, 0, 0, 0, 0, 0])  # ... + rows with a printed first / second id
    for r in rows_out:
        ids = (r["wsdc_ids"] or "").split("|")
        if (r["role"] != "couple" or len(ids) != 2 or re.search(r"pro[\s-]*am", r["division"], re.I)
                or re.search(r"newcomer", r["division"], re.I)):
            continue
        v = votes[(r["source_url"], r["division"], r["table_index"])]
        v[0] += (usual.get(ids[0]) == "leader") + (usual.get(ids[1]) == "follower")
        v[1] += (usual.get(ids[0]) == "follower") + (usual.get(ids[1]) == "leader")
        v[2] += usual.get(ids[0]) == "follower"
        v[3] += usual.get(ids[1]) == "leader"
        v[4] += bool(ids[0])
        v[5] += bool(ids[1])
    flip = {k for k, (lead_first, follow_first, by_first, by_second, n_first, n_second) in votes.items()
            if follow_first >= FLIP_MIN_SHARE * (lead_first + follow_first)
            and ((follow_first >= FLIP_MIN_VOTES and ((by_first >= 2 and by_second >= 2) or not n_first or not n_second))
                 # a small final: 4 votes, none against, both sides of the couple voting ([142])
                 or (follow_first >= FLIP_MIN_VOTES - 1 and not lead_first and by_first >= 2 and by_second >= 2))}
    for r in rows_out:
        if r["role"] == "couple" and (r["source_url"], r["division"], r["table_index"]) in flip:
            a, b = r["competitors"].split(" and ", 1)
            r["competitors"] = "%s and %s" % (b, a)
            r["wsdc_ids"] = "|".join(reversed((r["wsdc_ids"] or "|").split("|")))
            r["role_source"] = "couples listed follower first; put leader first by WSDC role histories ([132])"
    return {(u, d) for u, d, _ in flip}


def roles_from_history(no_final, rej):
    """Fallback for a division with NO final to compare against (DECISIONS.md
    [118]): label each prelim/semi table from its dancers' own WSDC role
    histories, via the ids scoring.dance prints. Carnival Swing Cologne 2019
    publishes a Novice prelim but no Novice final; of its two tables, all 6
    dancers with a WSDC history in the first mostly lead, and 15 of 18 in the
    second mostly follow. Same majority_role() guard as the final-based
    paths (>= MAJORITY_MIN_MATCHES dancers, >= MAJORITY_MIN_SHARE of them),
    and a division must have exactly two tables (one per role) that come
    out as opposite roles -- else they stay role-less. Needs wsdc_placements (wsdc_clean.py); without it,
    nothing changes."""
    if not no_final:
        return
    counts = defaultdict(Counter)
    for p in catalog.load("wsdc_placements"):
        counts[p["wscid"]][p["role"]] += 1
    usual = {w: ("leader" if c["leader"] > c["follower"] else "follower")
             for w, c in counts.items() if c["leader"] != c["follower"]}
    for (event, root), tables in no_final.items():
        if len(tables) != 2:
            continue
        decided = []
        for t_idx, group_rows, wids in tables:
            leads = sum(1 for w in wids if usual.get(w) == "leader")
            follows = sum(1 for w in wids if usual.get(w) == "follower")
            role, ambiguous = majority_role(leads, follows)
            decided.append((role if not ambiguous else None, group_rows))
        roles = [role for role, _ in decided]
        if None in roles or len(set(roles)) != len(roles):
            continue  # a table undecided, or two tables claiming one role
        for role, group_rows in decided:
            for r in group_rows:
                r["role"], r["role_source"] = role, "table's dancers' WSDC role histories; no final ([118])"


def main():
    if not os.path.isdir(CACHE):
        raise SystemExit("no cache at %s -- run sd_scrape.py first" % CACHE)
    files = sorted(f for f in os.listdir(CACHE) if re.match(r"^\d+_\d+\.html$", f))
    print("contest pages: %d" % len(files))

    rows_out = []
    rej = Counter()

    for fn in files:
        eid, cid = fn[:-5].split("_")
        url = "https://www.scoring.dance/enUS/events/%s/results/%s.html" % (eid, cid)
        text = open(os.path.join(CACHE, fn), encoding="utf-8", errors="replace").read()
        # non-greedy .*? rather than [^<]*? -- some division names carry a
        # literal, unescaped "<" (e.g. "Junior Jack&Jill (<18y)"), which a
        # [^<]-excluding pattern can never match past
        tm = re.search(r"<title>(.*?) results - (.*?)</title>", text)
        if not tm:
            rej[("?", fn, "no parseable title", url)] += 1
            continue
        division, event = tm.group(1).strip(), tm.group(2).strip()
        dm = re.search(r"\bat (\d{2}/\d{2}/\d{4})", text)
        if dm:
            event_date = datetime.datetime.strptime(
                dm.group(1), "%m/%d/%Y").strftime("%Y-%m-%d")
        else:
            rej[(event, division, "no date on page", url)] += 1
            event_date = ""
        is_final = is_final_page(division)
        # "Switch"/"Switchly"/"Switch It Up"/"Switch Roles" divisions
        # (DECISIONS.md [48]): leader/follower swaps dynamically within the
        # dance, so there's no real leader/follower distinction to resolve
        # at all -- set directly here rather than run through
        # resolve_roles()'s finals-cross-reference machinery, which is
        # built entirely around there BEING two distinct roles to tell
        # apart. Confirmed live: a switch prelim page renders as ONE table
        # (not the two leader/follower tables a regular J&J round has),
        # consistent with there being no role split to render in the
        # first place. "Role Rotation" contests (bachata events, e.g. Pure
        # Bachata - Role Rotation Weekend Cologne) are the same idea and get
        # the same role -- everyone dances both roles, so their prelim
        # tables matched the final's leaders and followers equally and were
        # rejected as ambiguous, while their finals were split leader/
        # follower as if roles were fixed (DECISIONS.md [107]). Unlike a
        # switch page, they do render two tables.
        role = "switch" if re.search(r"switch|role\s*rotation", division, re.I) else ""

        table_blocks = re.findall(r"<table\b.*?</table>", text, re.S)
        if not table_blocks:
            rej[(event, division, "no results table", url)] += 1
            continue
        for t_idx, block in enumerate(table_blocks):
            thead_m = re.search(r"<thead.*?</thead>", block, re.S)
            tbody_m = re.search(r"<tbody.*?</tbody>", block, re.S)
            if not tbody_m:
                rej[(event, division, "table block with no <tbody>", url)] += 1
                continue
            for row in parse_table(thead_m.group(0) if thead_m else "",
                                    tbody_m.group(0), is_final,
                                    event=event, division=division, url=url, rej=rej):
                # "X and Y"-format competitors is a fixed pair for this row
                # (parse_table's 2-name branch: any final, and since
                # DECISIONS.md [132] a paired prelim/semi table too) -- a
                # genuine role like leader/follower/switch, and resolve_roles()
                # leaves it alone. Don't override "switch": a
                # partnered switch final can also render as "X and Y", and
                # that's more specific than "couple".
                row_role = role
                if not row_role and " and " in row["competitors"]:
                    row_role = "couple"
                rows_out.append(dict(row, event=event, event_date=event_date,
                                      division=division, table_index=t_idx,
                                      role=row_role, source_url=url))

    flipped = couples_follower_first(rows_out)
    print("couples tables listed follower first, put leader first (DECISIONS.md [132]): %d (%d finals)"
          % (len(flipped), sum(1 for _, d in flipped if is_final_page(d))), flush=True)
    resolve_roles(rows_out, rej)

    os.makedirs(DEST, exist_ok=True)
    catalog.save("sd_rejections", [
        {"event": ev, "division": div, "reason": why, "source_url": u, "count": c}
        for (ev, div, why, u), c in sorted(rej.items())])

    # `table_index` stays on each row dict through resolve_roles() above (it tells a prelim/semi
    # page's two same-page tables apart -- see resolve_roles()), but nothing downstream reads it,
    # so it's dropped from the output here rather than carried as dead provenance.
    for r in rows_out:
        r.setdefault("role_source", "")
    # one division name on two results pages of an event, with different dancers, is two
    # contests (Ceroc Champs 2025's "Lucky Dip prelim", SwingCouver 2025's "Strictly
    # Champions final"): each keeps its own, the page named ([158])
    pages = {}
    for r in rows_out:
        pages.setdefault((r["event"], r["division"]), set()).add(r["source_url"])
    for r in rows_out:
        if len(pages[(r["event"], r["division"])]) > 1:
            r["division"] = "%s (page %s)" % (r["division"], re.sub(r"\.html?$", "", r["source_url"].rsplit("/", 1)[-1]))
    catalog.save("sd_results", [{k: v for k, v in r.items() if k != "table_index"} for r in rows_out])

    # one row per distinct event instance (native id = the numeric event id,
    # shared across that event's several contest pages)
    editions = OrderedDict()
    for r in rows_out:
        m = re.search(r"/events/(\d+)/results/", r["source_url"])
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
                "wsdc_ids": set(),
                "source_url": "https://www.scoring.dance/enUS/events/%s/results/" % native_id,
            }
            ed = editions[native_id]
        else:
            ed["n_rows"] += 1
            ed["competitors"].add(r["competitors"])
            ed["divisions"].add(r["division"])
        for wid in (r["wsdc_ids"] or "").split("|"):
            if wid:
                ed["wsdc_ids"].add(wid)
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
            "wsdc_ids_seen": sorted(ed["wsdc_ids"]),
            "source_url": ed["source_url"],
        })
    catalog.save("sd_event_editions", editions_out)

    print("rows kept: %d" % len(rows_out))
    print("wrote %s" % OUT)
    print("event editions: %d -> %s" % (len(editions_out), EDITIONS_OUT))


if __name__ == "__main__":
    main()
