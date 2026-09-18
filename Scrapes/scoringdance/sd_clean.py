"""Normalize the scoring.dance HTML cache into one tidy results CSV.

Reads every cached contest page under "raw/scrapes/scoringdance"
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
and `wsdc_pointed_competition` (Modelling/route_competitions.py) do the actual
WCS-vs-other-style split downstream, on stronger evidence (a real WSDC
placement) than an event-level link-density heuristic ever had access to.

Usage: py sd_clean.py
"""
import csv
import datetime
import html as html_lib
import json
import os
import re
import sys
from collections import Counter, OrderedDict, defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import config  # noqa: E402

DEST = config.dest_dir("raw", "scrapes", "scoringdance")
CACHE = DEST  # raw cache and cleaned output now share one folder
OUT = os.path.join(DEST, "sd_results.csv")
REJECTS = os.path.join(DEST, "sd_rejections.csv")
EDITIONS_OUT = os.path.join(DEST, "sd_event_editions.csv")

MARK_MAP = {"yes": "Y", "no": "N", "alt1": "A1", "alt2": "A2", "alt3": "A3",
            "y": "Y", "n": "N", "a1": "A1", "a2": "A2", "a3": "A3"}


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

    block_rows = []  # collected first, so a prelim/semi table can be dense-
    # ranked off the WHOLE table's Sum-of-marks column before place is set
    for cls, cells in parse_rows(tbody_html):
        if "is_scratched" in cls or not cells:
            continue
        names, wsdcs, marks, place, sum_score = [], [], {}, None, None
        for cell in cells:
            title = cell_title(cell)
            text = cell_text(cell)
            if title:
                if text:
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
            if text and not re.match(r"^[\d.\-]+$", text):
                names.append(text)
                wsdcs.append(cell_wsdc(cell) or "")
        names = [n for n in names if n]
        if not names:
            if rej is not None:
                rej[(event, division, "row with no usable competitor-name cell", url)] += 1
            continue
        if is_final and len(names) >= 2:
            competitors = "%s and %s" % (names[0], names[1])
            wsdc_ids = "|".join(wsdcs[:2])
        else:
            competitors = names[0]
            wsdc_ids = wsdcs[0] if wsdcs else ""
        block_rows.append({
            "competitors": competitors, "wsdc_ids": wsdc_ids,
            "marks": marks, "place": place, "sum_score": sum_score,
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
            "judge_marks": json.dumps(r["marks"]) if r["marks"] else "",
        }


def division_root(division):
    """Division text with the trailing round word stripped, so a
    prelim/semi page can be matched back to its own final (e.g. "Novice
    Jack&Jill semi" -> "Novice Jack&Jill", same root as "...final")."""
    return re.sub(r"\s*(prelim|semi|quarter|final)s?\s*$", "", division, flags=re.I).strip()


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
    """
    finals_leader = defaultdict(set)
    finals_follower = defaultdict(set)
    for r in rows_out:
        if "final" not in r["division"].lower() or r["role"] == "switch":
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

    groups = defaultdict(list)
    for r in rows_out:
        if "final" in r["division"].lower() or r["role"] == "switch":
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
        if lov and fov:
            # this group can span more than one page (a division's prelim
            # AND semi round share a table_index group -- see the grouping
            # above), so there's no single url; list every distinct one.
            urls = "|".join(sorted({r["source_url"] for r in group_rows}))
            rej[(event, root, "prelim/semi table role ambiguous (tied leader/follower overlap)", urls)] += 1
            continue
        role = "leader" if lov else ("follower" if fov else None)
        if role:
            for r in group_rows:
                r["role"] = role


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
        is_final = "final" in division.lower()
        # "Switch"/"Switchly"/"Switch It Up"/"Switch Roles" divisions
        # (DECISIONS.md [48]): leader/follower swaps dynamically within the
        # dance, so there's no real leader/follower distinction to resolve
        # at all -- set directly here rather than run through
        # resolve_roles()'s finals-cross-reference machinery, which is
        # built entirely around there BEING two distinct roles to tell
        # apart. Confirmed live: a switch prelim page renders as ONE table
        # (not the two leader/follower tables a regular J&J round has),
        # consistent with there being no role split to render in the
        # first place.
        role = "switch" if "switch" in division.lower() else ""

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
                rows_out.append(dict(row, event=event, event_date=event_date,
                                      division=division, table_index=t_idx,
                                      role=role, source_url=url))

    resolve_roles(rows_out, rej)

    os.makedirs(DEST, exist_ok=True)
    with open(REJECTS, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["event", "division", "reason", "source_url", "count"])
        for (ev, div, why, u), c in sorted(rej.items()):
            w.writerow([ev, div, why, u, c])

    fieldnames = ["event", "event_date", "division", "table_index", "place",
                  "competitors", "wsdc_ids", "judge_marks", "role", "source_url"]
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows_out)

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
            "divisions": "|".join(sorted(ed["divisions"])),
            "competitor_names": "|".join(sorted(ed["competitors"])),
            "wsdc_ids_seen": "|".join(sorted(ed["wsdc_ids"])),
            "source_url": ed["source_url"],
        })
    with open(EDITIONS_OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=[
            "native_event_id", "event", "event_date", "n_rows",
            "n_competitors", "divisions", "competitor_names",
            "wsdc_ids_seen", "source_url"])
        w.writeheader()
        w.writerows(editions_out)

    print("rows kept: %d" % len(rows_out))
    print("wrote %s" % OUT)
    print("event editions: %d -> %s" % (len(editions_out), EDITIONS_OUT))


if __name__ == "__main__":
    main()
