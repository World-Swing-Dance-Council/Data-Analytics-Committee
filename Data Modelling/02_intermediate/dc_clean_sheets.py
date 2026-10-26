"""danceconvention results built from the round scoresheets first, the results page
second (DECISIONS.md [149]). dc_clean.py runs it: its main() writes dc_results with
each contest built by process_contest() here.

dc_clean.py's process_contest() builds a contest from the results PAGE -- which lists each dancer
once, in the round they were eliminated in -- and uses the scoresheet PDFs to add
marks and fill gaps. But every danceconvention event in the cache has scoresheets,
each round's sheet lists everyone who danced that round with every judge's mark,
callbacks and alternates, and it comes from the scoring system by bib number; the
page is where the hand-made errors were (Wild Wild Westie 2022's All-Stars final).

Here, per contest round:
  - a round with a cleanly parsed sheet is built FROM THE SHEET: one row per sheet
    line -- name, bib, callback (Y / A1.. / N), the judges' marks, and a place: a
    final's from the sheet; a prelim/semi's EVERY dancer's rank by the sheet's own
    score -- its printed Sum (or vector norm), else the judges' marks totalled --
    among all the round's dancers of that role, ties shared (1, 1, 3), callbacks
    included (DECISIONS.md [164]; this replaced [51]'s 1 for everyone who advanced).
    Each sheet row is matched to the page's row for the same dancer -- by bib from a
    later round, then by name across scripts and spellings, then by a final's place,
    then hidden dancers in turn. A matched row keeps the PAGE's name ([124]; the
    sheet's spelling, where it differs, in `sheet_competitors`); where the page's
    callback or place differs, the page's is kept beside it: `page_callback`,
    `page_place`.
  - dancers the page has in that round and the sheet doesn't are added from the
    page (a sheet that leaves out dancers with no marks, [124]; a sheet that
    lists fewer), marked as such in `origin`.
  - a round without a parsed sheet is what dc_clean.py makes of it -- the page's own
    rows only.
No row is generated: dc_clean.py carries a dancer who advanced back into the rounds
they advanced out of (the page lists them only where they went out), and those rows
only bridge a sheet line to the page's name; one no sheet line takes is dropped
([164]: a round the page and the sheet both leave them out of may not have happened
for them -- a role straight to the semi).
Bibs link a dancer's rounds within one contest only -- they hold within a contest
(4 of 33,602 dancers had two; 1 bib carried two names, a typo) but are not relied
on across contests. A couple's single bib in a final is one partner's own.

dc_results carries `bib`, `sheet_competitors`, `page_place`, `page_callback` for
this. Usage: py dc_clean.py (or py dc_clean_sheets.py)
"""
import json
import os
import re
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dc_clean as dc  # noqa: E402
from dc_clean import _key, _similar, _parts_alike, _sheet_role, is_redacted  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))  # the repo root: config.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))  # Data Modelling: catalog.py
import catalog  # noqa: E402

BOTH = ""  # on the page and the sheet
SHEET_ONLY = "on the round's scoresheet only; the page doesn't list them"
SHEET_CARRIED = "on the round's scoresheet; the page lists them only in a later round"
PAGE_ONLY = "on the page only; not on the round's scoresheet"
PAGE_NONE = "on the round's scoresheet only; the page publishes no results for this round"
# build rounds the page publishes no results for from their sheets ([152]; Todd: yes)
UNPUBLISHED_ROUNDS = os.environ.get("DC_UNPUBLISHED_ROUNDS", "1") == "1"
PAGE_LAST = "on the page only, tied for the round's last place; not on the round's scoresheet (registered, likely didn't dance)"
PAGE_NO_MARKS = "on the page only; the round's scoresheet leaves out dancers with no marks ([124])"
PAGE_NAMED = "name from the page; the scoresheet hides it"
SHEET_NAMED = "name from the round's scoresheet; the page hides it"
PARTNER_DIFFERS = "the page and the round's scoresheet name different partners (the page's shown; the sheet's in sheet_competitors)"
NUM = re.compile(r"^\d+(?:\.\d+)?$")
STATS = Counter()


def _callback(c):
    if c["result"] == "callback":
        return "Y"
    if c["result"] == "alt":
        m = re.search(r"(\d+)", c["result_raw"] or "")
        return "A%s" % (m.group(1) if m else "")
    return "N"


def _marks(c):
    return json.dumps(c["marks"], ensure_ascii=False) if c["marks"] else ""


def _scores(sec, lines):
    """({id(line): score}, basis, higher_is_better) for ranking a prelim/semi section
    ([164]): its printed Sum -- or vector norm -- where it prints one for at least half
    its lines (a line without one goes unranked), else each line's judges' marks
    totalled. "10 = YES, 4.x = ALT, 0 = NO" sheets and raw 1-100 scores rank highest
    first; "1 = YES, 2.x = ALT, 3 = NO" sheets (in any language) lowest first; a legend
    that says neither goes by its marks (none above 3: lowest first)."""
    legend = sec.get("score_legend") or ""
    marks = [str(v or "").strip() for c in lines for v in (c["marks"] or {}).values()]
    if re.search(r"(^|\D)10\s*=|1 to 100", legend):
        higher = True
    elif re.search(r"(^|\D)3\s*=", legend):
        higher = False
    else:
        nums = [float(v) for v in marks if NUM.match(v)]
        higher = not nums or max(nums) > 3
    printed = {}
    for c in lines:
        m = re.match(r"^\d+(?:\.\d+)?", str(c.get("sum") or "").strip())
        if m:
            printed[id(c)] = float(m.group(0))
    if lines and len(printed) * 2 >= len(lines):
        return printed, ("score" if re.search(r"vector|вектор|norm", legend, re.I) else "sum"), higher
    totals = {}
    for c in lines:
        vals = [str(v or "").strip() for v in (c["marks"] or {}).values()]
        if vals and all(NUM.match(v) for v in vals):
            totals[id(c)] = sum(float(v) for v in vals)
    return totals, "marks", higher


def _rank(value, values, higher):
    """Standard competition rank ([44]): 1 + how many score strictly better."""
    return 1 + sum(1 for v in values if (v > value if higher else v < value))


def _alike(a, b):
    return bool(a and b) and (_key(a) == _key(b) or (_similar(a, b) and _parts_alike(a, b)))


def _names(row):
    parts = re.split(r"\s+and\s+", row["competitors"] or "", maxsplit=1)
    return parts if len(parts) == 2 else [row["competitors"] or ""]


def _latin(name):
    """A Cyrillic name transliterated ("Анастасия Южакова" -> "Anastasiya Yuzhakova")."""
    return " ".join(w.capitalize() for w in dc._plain(name).split()) if dc._is_cyrillic(name) else name


def _hidden_row(names):
    return any(is_redacted(n) for n in names)


def sheet_rows(rnd, idx, label, sections, next_bibs, old_round, template, bib_names):
    """Rows for one round built from its sheet sections, each matched to the page's
    row (old_round: dc_clean.py's rows for this round). bib_names: (role, bib) -> the page
    name a later round's sheet line with that bib was matched to; updated with this round's.
    Returns (rows, matched old ids)."""
    entries = []  # (row dict, sheet names)
    seen_bibs = set()
    scored = {}  # role -> [(entry index, score)], a prelim/semi's lines ranked together per role ([164])
    direction = {}  # role -> (higher_is_better, basis, the score of a dancer every judge marked NO)
    for si, sec in enumerate(sections):
        # a section whose every bib another section of the round already has is a
        # re-print of some of its lines -- a final's "Total Tie Break" table ([154])
        others = {c["bib"] for sj, o in enumerate(sections) if sj != si for c in o["competitors"]}
        if si and sec["competitors"] and all(c["bib"] in others for c in sec["competitors"]):
            STATS["sections re-printing another's lines (tie-break tables): skipped"] += 1
            continue
        lines = [c for c in sec["competitors"] if c["name"] or c["leader_name"]]
        couples = sum(1 for c in lines if c["leader_name"] and c["follower_name"]) * 2 > len(lines)
        if couples:
            role = "couple"
            lines = [c for c in lines if c["leader_name"] and c["follower_name"]]
            # follower-first sheets: orient by the page's couples (dc_clean's _orient
            # already did finals; prelims by names, as _couple_prelim does)
            page_first = {_key(_names(r)[0]) for r in old_round if r["role"] == "couple"}
            page_second = {_key(_names(r)[-1]) for r in old_round if r["role"] == "couple"}
            straight = sum(_key(c["leader_name"]) in page_first or _key(c["follower_name"]) in page_second for c in lines)
            swapped = sum(_key(c["leader_name"]) in page_second or _key(c["follower_name"]) in page_first for c in lines)
            if swapped > straight:
                for c in lines:
                    c["leader_name"], c["follower_name"] = c["follower_name"], c["leader_name"]
        else:
            role = {"LEADER": "leaders", "FOLLOWER": "followers"}.get(_sheet_role(sec))
            if not role:  # a title in another language: the role most of its names have on the page
                votes = Counter(r["role"] for r in old_round for c in lines if _alike(c["name"], r["competitors"]))
                top = votes.most_common(2)
                if top and top[0][1] >= 3 and (len(top) == 1 or top[0][1] >= 3 * top[1][1]):
                    role = top[0][0]
            if not role:
                STATS["sections with no role, left to the page"] += 1
                continue
        # a bib printed twice in one round (a final's tie-break page repeats the tied
        # couples, without places): its first line only
        lines = [c for c in lines if (role, c["bib"]) not in seen_bibs and not seen_bibs.add((role, c["bib"]))]
        # advanced: on the next round's sheet (by bib) or called back -- a couple's single bib
        # in a final is one partner's own, so the bib alone misses the other
        advanced = [c for c in lines if c["result"] == "callback" or (next_bibs and c["bib"] in next_bibs)]
        if idx:
            scores, basis, higher = _scores(sec, lines)
            no = dc._no_mark(sec)
            direction.setdefault(role, (higher, basis, sum(float(v) for v in no.values()) if no and basis != "score" else None))
        for c in lines:
            place_range = None
            if idx == 0:
                place = int(c["result"]) if str(c["result"] or "").isdigit() else None
                callback = ""
                # a tie the sheet prints as a range ("5-6"): the better place, as ties are
                # everywhere; the range goes in the notes ([151])
                tie = re.match(r"^(\d+)\s*-\s*(\d+)", (c.get("result_raw") or "").strip())
                if tie:
                    place_range = "%s-%s" % tie.groups()
            else:  # ranked below, with the round's other lines of this role
                place = None
                callback = "Y" if c in advanced and c["result"] != "alt" else _callback(c)
            names = [c["leader_name"], c["follower_name"]] if couples else [c["name"]]
            row = dict(template, round=label, role=role, place=place, callback=callback, judge_marks=_marks(c),
                       bib=c["bib"], sheet_competitors="", page_place=None, page_callback=None,
                       place_range=place_range, place_basis=None, _adv=bool(idx) and c in advanced)
            if idx and id(c) in scores:
                scored.setdefault(role, []).append((len(entries), scores[id(c)]))
                row["place_basis"] = basis
            entries.append((row, names))
    for role, items in scored.items():
        values = [v for _, v in items]
        for e, v in items:
            entries[e][0]["place"] = _rank(v, values, direction[role][0])

    # match each sheet entry to the page's row for the same dancer, one-to-one, per role:
    # 0. its bib (or, from a couple final, its sheet name) was matched to a page dancer
    # in a later round: that dancer (a bib is stable within a contest, and it bridges a
    # changed surname or a name hidden on one side); 1. the same name(s); 2. the most
    # alike names (>= 0.8, every part alike) whose advanced-or-not agrees; 2b/2c. below;
    # 3. a final: the one page row at that place; 4. hidden dancers on both sides,
    # advanced alike: paired in turn (names hidden either way)
    match, used = {}, set()
    partner_differs = set()
    # advanced: a sheet line by the sheet; a page row by its callback (dc_clean.py carries an
    # advanced dancer back as Y, place 1)
    adv = lambda row: row["_adv"] if "_adv" in row else (
        row["callback"] in ("Y",) or (row["callback"] or "").startswith("A") and row["place"] == 1)
    for e, (row, names) in enumerate(entries):
        target = bib_names.get((row["role"], row["bib"]))
        if target is None and len(names) == 1:  # a couple final's partner: by the sheet name
            target = bib_names.get((row["role"], _key(names[0])))
        if target is None or is_redacted(target):  # every hidden name is one placeholder: by name it's anyone
            continue
        for i, r in enumerate(old_round):
            if i not in used and r["role"] == row["role"] and _key(r["competitors"]) == _key(target):
                match[e] = i
                used.add(i)
                STATS["matched by bib to a later round's page dancer"] += 1
                break
    for e, (row, names) in enumerate(entries):
        for i, r in enumerate(old_round):
            if i in used or r["role"] != row["role"] or (idx == 0 and r["place"] != row["place"]):
                continue
            pn = _names(r)
            same = [_key(a) == _key(b) for a, b in zip(names, pn) if not is_redacted(a) and not is_redacted(b)]
            if len(pn) == len(names) and same and all(same):  # a couple: both partners
                match[e] = i
                used.add(i)
                break
    cands = []
    for e, (row, names) in enumerate(entries):
        if e in match:
            continue
        for i, r in enumerate(old_round):
            if i in used or r["role"] != row["role"] or (idx and adv(r) != adv(row)):
                continue
            pn = _names(r)
            if len(pn) != len(names):
                continue
            # every named partner alike (a couple: the less alike of the two)
            sims = [dc._name_sim(a, b) if _parts_alike(a, b) else 0 for a, b in zip(names, pn)
                    if not is_redacted(a) and not is_redacted(b)]
            score = min(sims) if sims else 0
            if score >= 0.8:
                cands.append((score, e, i))
    for score, e, i in sorted(cands, key=lambda t: -t[0]):
        if e not in match and i not in used:
            match[e] = i
            used.add(i)
    # 2b. a couple sharing one partner with exactly one page couple (and that page couple
    # with exactly one sheet couple), advanced alike: the page and sheet disagree on the
    # other partner -- one row, the page's names, the sheet's in sheet_competitors
    def share(names, r):
        pn = _names(r)
        return len(pn) == 2 == len(names) and any(
            not is_redacted(a) and not is_redacted(b) and _alike(a, b) for a, b in zip(names, pn))
    open_e = [e for e, (row, names) in enumerate(entries) if e not in match and row["role"] == "couple"]
    open_i = [i for i, r in enumerate(old_round) if i not in used and r["role"] == "couple"]
    for e in open_e:
        row, names = entries[e]
        cs = [i for i in open_i if i not in used and share(names, old_round[i])
              and (idx == 0 and old_round[i]["place"] == row["place"] or idx and adv(old_round[i]) == adv(row))]
        if len(cs) == 1 and sum(1 for f in open_e if f not in match and share(entries[f][1], old_round[cs[0]])) == 1:
            match[e] = cs[0]
            used.add(cs[0])
            STATS["couples matched on one partner (the other differs)"] += 1
            # the other partner's names not alike at all (not a spelling or a script):
            # the page and the sheet name different partners ([154])
            pn = _names(old_round[cs[0]])
            other = [(a, b) for a, b in zip(names, pn) if not (not is_redacted(a) and not is_redacted(b) and _alike(a, b))]
            if other and all(not is_redacted(a) and not is_redacted(b) and dc._name_sim(a, b) < 0.6 for a, b in other):
                partner_differs.add(e)
                STATS["... of which the page and sheet name different partners"] += 1
    # 2c. one dancer a line, a changed surname (Jade Ruiz / Jade Bryan): the one
    # unmatched sheet line and the one unmatched page row of a role whose first names
    # are alike, advanced alike, each the other's only such candidate
    def first(n):
        return (dc._plain(n).split() or [""])[0]
    def same_first(names, r):
        pn = _names(r)
        return len(pn) == 1 == len(names) and not is_redacted(names[0]) and not is_redacted(pn[0]) and (
            first(names[0]) == first(pn[0]) or dc._similar(first(names[0]), first(pn[0])))
    open_e = [e for e, (row, names) in enumerate(entries) if e not in match and len(names) == 1]
    for e in open_e:
        row, names = entries[e]
        cs = [i for i, r in enumerate(old_round) if i not in used and r["role"] == row["role"] and same_first(names, r)
              and (idx == 0 and r["place"] == row["place"] or idx and adv(r) == adv(row))]
        if len(cs) == 1 and sum(1 for f in open_e if f not in match and entries[f][0]["role"] == row["role"]
                                and same_first(entries[f][1], old_round[cs[0]])) == 1:
            match[e] = cs[0]
            used.add(cs[0])
            STATS["dancers matched on first name (surname differs)"] += 1
    if idx == 0:
        for e, (row, names) in enumerate(entries):
            if e in match:
                continue
            at = [i for i, r in enumerate(old_round) if i not in used and r["role"] == row["role"] and r["place"] == row["place"]]
            if len(at) == 1:
                match[e] = at[0]
                used.add(at[0])
    for role in {row["role"] for row, _ in entries}:
        for status in (True, False):
            hs = [e for e, (row, names) in enumerate(entries) if e not in match and row["role"] == role
                  and _hidden_row(names) and adv(row) == status]
            hp = [i for i, r in enumerate(old_round) if i not in used and r["role"] == role
                  and _hidden_row(_names(r)) and adv(r) == status]
            if hs and hp:  # indistinguishable: pair as many as both sides have
                for e, i in zip(hs, hp):
                    match[e] = i
                    used.add(i)
                STATS["hidden dancers matched as a group"] += min(len(hs), len(hp))

    out = []
    for e, (row, names) in enumerate(entries):
        sheet_names = list(names)
        if e in match:
            r = old_round[match[e]]
            if row["bib"] is not None:
                bib_names[(row["role"], row["bib"])] = r["competitors"]
            pn0 = _names(r)
            if row["role"] == "couple" and len(pn0) == 2 and len(names) == 2:
                # a couple's bib is one partner's: carry each partner's sheet name -> page name
                for role_, sn, pn_ in (("leaders", names[0], pn0[0]), ("followers", names[1], pn0[1])):
                    if not is_redacted(sn) and not is_redacted(pn_):
                        bib_names.setdefault((role_, _key(sn)), pn_)
            row["proam_amateur"] = r.get("proam_amateur")
            pn = _names(r)
            if len(pn) != len(names):
                pn = [r["competitors"]] * len(names) if len(names) == 1 else names
            # the page's name for each dancer it names ([124]: names on the page are kept);
            # the sheet's only where the page hides it
            names = [n if is_redacted(p) else p for n, p in zip(names, pn)]
            competitors = " and ".join(names)
            sheet_comp = " and ".join(sheet_names)
            if _key(sheet_comp) != _key(competitors) and not _hidden_row(sheet_names):
                row["sheet_competitors"] = sheet_comp
                row["alt_competitors"] = r.get("alt_competitors") or dc._alt(sheet_comp, competitors)
            else:
                row["alt_competitors"] = r.get("alt_competitors")
            carried_page = (r.get("origin") or "").startswith("not on the page")
            if idx and row["place"] is None and not carried_page and r["place"] is not None:
                row["place"] = r["place"]  # the sheet gives this line no score: the page's place
            elif idx and not carried_page and r["place"] is not None and r["place"] != row["place"]:
                row["page_place"] = r["place"]  # the page's own place, where the sheet's rank differs
            elif not idx and r["place"] is not None and r["place"] != row["place"]:
                row["page_place"] = r["place"]
            if idx and not carried_page and (r["callback"] or "") != (row["callback"] or ""):
                row["page_callback"] = r["callback"]
            origin = SHEET_CARRIED if carried_page else BOTH
            if e in partner_differs:
                origin = "; ".join(x for x in (origin, PARTNER_DIFFERS) if x)
            if any(is_redacted(n) and not is_redacted(p) for n, p in zip(sheet_names, names)):
                origin = "; ".join(x for x in (origin, PAGE_NAMED) if x)
            if any(is_redacted(p) and not is_redacted(n) for n, p in zip(sheet_names, pn)) or \
                    "name from the round's scoresheet" in (r.get("origin") or ""):  # dc_clean.py named it from the sheet ([121])
                origin = "; ".join(x for x in (origin, SHEET_NAMED) if x)
        else:
            competitors, origin = " and ".join(names), SHEET_ONLY
        if dc._is_cyrillic(competitors):
            # a name only the sheet gives, in Cyrillic: shown transliterated (nothing
            # downstream reads Cyrillic), the sheet's text kept in sheet_competitors
            row["sheet_competitors"] = row.get("sheet_competitors") or competitors
            competitors = " and ".join(_latin(n) for n in re.split(r"\s+and\s+", competitors))
        row["competitors"], row["origin"] = competitors, origin
        row.pop("_adv", None)
        out.append(row)
        STATS["sheet rows"] += 1
        if row["place_basis"]:
            STATS["prelim/semi rows ranked from the sheet's %s" % row["place_basis"]] += 1
    # a page dancer the sheet leaves out for having no marks ([124]) ranks where every
    # judge's NO puts them: role -> (higher_is_better, all-NO score, the role's scores)
    ranking = {role: (direction[role][0], direction[role][2], [v for _, v in items])
               for role, items in scored.items() if direction[role][2] is not None}
    return out, used, ranking


def process_contest(event_name, event_date, url, contest, rows_out, rej):
    old = []
    dc.process_contest(event_name, event_date, url, contest, old, rej)
    for r in old:
        r.update(bib=None, sheet_competitors="", page_place=None, page_callback=None, place_range=None, place_basis=None)
    generated = lambda r: (r.get("origin") or "").startswith("not on the page")  # carried forward ([51]): no source prints it
    cname = contest.get("contestName", "")
    div_type = contest.get("divisionType", "")
    rounds = [r for r in (contest.get("rounds") or []) if r.get("rankings")]
    if not old or not rounds or "switch" in cname.lower() or div_type in ("SWITCH_JNJ", "TEAM"):
        keep = [r for r in old if not generated(r)]
        STATS["carried-forward rows not output (no source prints them, [164])"] += len(old) - len(keep)
        rows_out.extend(keep)
        STATS["contests left to the page (switch / team / none)"] += 1
        return
    # the page's rows are labelled by the rounds it ranks; a round it publishes no
    # results for but whose sheet exists (WesterOz 2025: finals only on the page) is
    # a round too, built from the sheet alone -- and labels count it
    page_label = {id(r): l for r, l in zip(rounds, dc.round_labels(len(rounds)))}
    if UNPUBLISHED_ROUNDS:
        rounds = [r for r in (contest.get("rounds") or [])
                  if r.get("rankings") or dc.SHEETS.get(str(r.get("roundId")))]
    labels = dc.round_labels(len(rounds))
    bib_names = {}
    sheets = [dc.SHEETS.get(str(r.get("roundId")), []) for r in rounds]
    template = {k: old[0][k] for k in ("event", "event_date", "division", "division_type", "source_url")}
    template.update(proam_amateur=None, alt_competitors=None)
    for idx, label in enumerate(labels):
        published = id(rounds[idx]) in page_label
        if sheets[idx] and any(sec.get("is_final") is not None and bool(sec["is_final"]) != (idx == 0) for sec in sheets[idx]):
            STATS["rounds whose sheet's final flag disagrees with their position"] += 1
            print("  final flag disagrees: %s | %s | %s" % (event_name, cname, label))
        old_round = [dict(r, round=label) for r in old if published and r["round"] == page_label[id(rounds[idx])]]
        if published and page_label[id(rounds[idx])] != label:
            STATS["page rounds relabelled (a round the page doesn't publish counted)"] += 1
        if not published:
            rows, used, _ = sheet_rows(rounds[idx], idx, label, sheets[idx],
                                       {c["bib"] for sec in sheets[idx - 1] for c in sec["competitors"]} if idx and sheets[idx - 1] else set(),
                                       [], template, bib_names)
            if idx == 0 and rows and all(r["place"] is None for r in rows):
                STATS["unpublished finals whose sheet gives no places: skipped"] += 1
                continue
            for r in rows:
                r["origin"] = PAGE_NONE
            rows_out.extend(rows)
            STATS["rounds the page doesn't publish, built from the sheet"] += 1
            STATS["rows from rounds the page doesn't publish"] += len(rows)
            continue
        if not sheets[idx]:
            keep = [r for r in old_round if not generated(r)]
            STATS["carried-forward rows not output (no source prints them, [164])"] += len(old_round) - len(keep)
            rows_out.extend(keep)
            STATS["rounds with no parsed sheet: page"] += 1
            continue
        next_bibs = ({c["bib"] for sec in sheets[idx - 1] for c in sec["competitors"]} if idx > 0 and sheets[idx - 1]
                     else set())
        rows, used, ranking = sheet_rows(rounds[idx], idx, label, sheets[idx], next_bibs, old_round, template, bib_names)
        if idx == 0 and rows and all(r["place"] is None for r in rows):
            # the page's final linked to a sheet that places no one -- a prelim's callback
            # sheet (Simply Adelaide 2024: the page's lone round is really a prelim): keep the page's
            rows_out.extend(old_round)
            STATS["finals whose sheet gives no places (not a final sheet): page"] += 1
            print("  final's sheet gives no places: %s | %s | round %s" % (event_name, cname, rounds[idx].get("roundId")))
            continue
        if old_round and not {r["role"] for r in rows} & {r["role"] for r in old_round}:
            # the page splits the round by role, the sheet scores couples (Pro-Am finals,
            # superfinals) or the other way round: no row pairs up, so keep the page's
            keep = [r for r in old_round if not generated(r)]
            STATS["carried-forward rows not output (no source prints them, [164])"] += len(old_round) - len(keep)
            rows_out.extend(keep)
            STATS["rounds the page and sheet group differently: page"] += 1
            continue
        rows_out.extend(rows)
        last = {}
        for r in old_round:
            if r["place"] is not None:
                last[r["role"]] = max(last.get(r["role"], 0), r["place"])
        for i, r in enumerate(old_round):  # on the page, not on the sheet: backfill
            if i in used:
                continue
            from_sheet = "scoresheet" in (r.get("origin") or "")
            if from_sheet:
                continue  # dc_clean.py's own sheet additions -- the sheet rows above cover them
            if generated(r):  # carried forward, and no sheet line is them: no source prints this row
                STATS["carried-forward rows not output (no source prints them, [164])"] += 1
                continue
            omits = any(sec.get("omits_no_marks") for sec in sheets[idx])
            origin = (PAGE_NO_MARKS if omits and r["callback"] == "N" else
                      PAGE_LAST if idx and r["callback"] == "N" and r["place"] == last.get(r["role"]) else PAGE_ONLY)
            r = dict(r, origin=origin)
            if origin == PAGE_NO_MARKS and r["role"] in ranking:
                # every judge's NO: ranked with the sheet's dancers ([164])
                higher, none_score, values = ranking[r["role"]]
                place = _rank(none_score, values, higher)
                if r["place"] is not None and r["place"] != place:
                    r["page_place"] = r["place"]
                r.update(place=place, place_basis="marks")
            rows_out.append(r)
            STATS["page rows backfilled"] += 1
        STATS["rounds built from the sheet"] += 1


def main():
    """Writes dc_results (and dc_rejections, dc_event_editions) through dc_clean.main(),
    each contest built here."""
    dc.CONTEST_BUILDER = process_contest
    dc.main()
    for k, n in STATS.most_common():
        print("  %s: %d" % (k, n))


if __name__ == "__main__":
    main()
