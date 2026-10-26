"""danceconvention.net SCORESHEET PDF parser (DECISIONS.md [121]).

Parses the PDFs dc_scores_scrape.py (01_raw/) cached under
01_raw/danceconvention_scores/ into three typed datasets:

  dc_score_sections     one row per scoresheet section (a PDF can hold more
                        than one -- e.g. a prelim's Leaders and Followers),
                        with its parse status; only "ok" sections feed the
                        other two
  dc_score_competitors  one row per competitor (finals: per couple) -- bib,
                        name(s), result (place, or Callback/Alt/none), field
  dc_score_marks        one row per competitor per judge -- the judge's raw
                        mark and its number

The parsing itself is wcs_elo's tools/dc_scores_parse.py (its DECISIONS
[37]/[43]), ported UNCHANGED from `LINE_TOL` through `parse_pdf()` -- the
layout rules were hard-won and are documented in its own comments below.
Since changed here, each marked [122]/[124] where it is: sheets with no judge
legend kept; Russian/French result words, dotted or numeric judge initials,
"- 59" non-callbacks, and wrapped names in one-dancer-per-line sections.
In short: the PDFs carry no table structure, so columns are rebuilt by
binning every word to the nearest header x-position; finals print each
couple across 3 lines (leader / data / follower) and prelims one line per
dancer; the layout is told structurally (finals have "N-N" placement-matrix
columns), never from the title, which is localized. Only the input/output
around it is new: queue.json (written by the scraper) supplies each PDF's
event/contest/round, and results are saved through catalog.py.

Usage: py dc_scores_clean.py
"""
import json
import os
import re
import sys
import warnings
from collections import Counter

warnings.filterwarnings("ignore")

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))  # the repo root: config.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))  # Data Modelling: catalog.py
import config  # noqa: E402
import catalog  # noqa: E402

SCORES_CACHE = config.dest_dir("01_raw", "danceconvention_scores")
QUEUE_PATH = os.path.join(SCORES_CACHE, "queue.json")

LINE_TOL = 3.0            # points: words within this of the running line-top are one physical line
JUDGE_TOKEN_MAX_LEN = 5   # judge-initials header tokens are short: CA, MSN, RCd, MMt, ...
MATRIX_RE = re.compile(r"^\d+-\d+$")
FOOTER_EXACT = {"danceconvention.net"}  # matched case-insensitively; both cases observed in the cache

RESULT_NORM_PREFIXES = {
    "callback": "callback", "rappel": "callback", "richiamo": "callback",
    "alternate": "alt", "alt": "alt",
    # Russian sheets (DECISIONS.md [124]): "-> след.тур" = to the next round,
    # "альт. 2" / "альтер." = alternate
    "-> след": "callback", "->след": "callback", "альт": "alt",
    "remplaçant": "alt",  # French
}


# ------------------------------------------------------------- low-level

def group_lines(words):
    """Cluster words into physical text lines by `top`, x-sorted within."""
    lines = []
    cur = []
    cur_top = None
    for w in sorted(words, key=lambda w: (w["top"], w["x0"])):
        if cur and abs(w["top"] - cur_top) > LINE_TOL:
            lines.append(cur)
            cur = []
            cur_top = None
        cur.append(w)
        cur_top = w["top"] if cur_top is None else (cur_top * (len(cur) - 1) + w["top"]) / len(cur)
    if cur:
        lines.append(cur)
    return [sorted(l, key=lambda w: w["x0"]) for l in lines]


def _line_text(line):
    if not line:
        return ""
    return " ".join(w["text"] for w in line["words"])


def parse_header_line(words):
    """Structurally decode a '# Name <judges...> [matrix...] <trailing>' row."""
    if not words or words[0]["text"] != "#":
        return None
    if len(words) < 2:
        return None
    bib_x0 = words[0]["x0"]
    name_x0 = words[1]["x0"]
    idx = 2
    judge_tokens = []
    while idx < len(words):
        t = words[idx]["text"]
        if MATRIX_RE.match(t):
            break
        # judge initials are short (<=5 chars) and letter-bearing, but can
        # mix in digits to disambiguate ("J0" alongside "J6") -- a pure
        # isalpha() test wrongly stops the scan at the first such token.
        # This port also takes dotted initials ("K.A.C.", Capital Swing 2023)
        # and a bare judge number ("5", Shakedown Swing 2019): stopping there
        # shifted every later column one place left (DECISIONS.md [124]).
        bare = t.replace(".", "")
        if len(bare) <= JUDGE_TOKEN_MAX_LEN and bare.isalnum() and (
                any(c.isalpha() for c in bare) or (bare.isdigit() and len(bare) <= 2)):
            judge_tokens.append((t, words[idx]["x0"]))
            idx += 1
        else:
            break
    matrix_tokens = []
    while idx < len(words) and MATRIX_RE.match(words[idx]["text"]):
        matrix_tokens.append((words[idx]["text"], words[idx]["x0"]))
        idx += 1
    trailing = [(w["text"], w["x0"]) for w in words[idx:]]
    layout = "finals" if matrix_tokens else "prelim"

    info = {
        "bib_x0": bib_x0, "name_x0": name_x0,
        "judge_tokens": judge_tokens, "matrix_tokens": matrix_tokens,
        "layout": layout,
    }
    if layout == "finals":
        if trailing:
            info["result_label"] = "result"
            info["result_x0"] = trailing[0][1]
        if len(trailing) > 1:
            info["remarks_label"] = "remarks"
            info["remarks_x0"] = trailing[1][1]
    else:
        if len(trailing) == 1:
            info["result_label"] = "result"
            info["result_x0"] = trailing[0][1]
        elif len(trailing) >= 2:
            info["sum_label"] = "sum"
            info["sum_x0"] = trailing[0][1]
            info["result_label"] = "result"
            info["result_x0"] = trailing[-1][1]
    return info


def build_anchors(info):
    anchors = [("bib", info["bib_x0"]), ("name", info["name_x0"])]
    for k, (jt, jx) in enumerate(info["judge_tokens"]):
        anchors.append(("j%d" % k, jx))
    for k, (mt, mx) in enumerate(info["matrix_tokens"]):
        anchors.append(("m%d" % k, mx))
    for label in ("sum_label", "result_label", "remarks_label"):
        if info.get(label):
            anchors.append((info[label], info[label.replace("_label", "_x0")]))
    anchors.sort(key=lambda a: a[1])
    return anchors


def nearest_anchor(x0, anchors):
    return min(anchors, key=lambda a: abs(a[1] - x0))[0]


def classify_word(x0, anchors):
    """Bin a word into its column.

    A plain nearest-x0 match mis-binds long names: a leader/follower name
    that overruns the Name column (e.g. "Maarten Van Der Bruggen") can land
    a trailing word's x0 closer to the first judge column than to the Name
    anchor. Since real mark/matrix/result tokens are short and print flush
    against their own column's x0 (never drifting 10+ points left of it),
    anything left of (first data column x0 - 10) is unambiguously bib/name
    territory and is matched against only those two anchors; everything
    else is matched against only the data columns.
    """
    data_anchors = [a for a in anchors if a[0] not in ("bib", "name")]
    first_data_x0 = min((a[1] for a in data_anchors), default=None)
    if first_data_x0 is not None and x0 < first_data_x0 - 10:
        name_anchors = [a for a in anchors if a[0] in ("bib", "name")]
        return min(name_anchors, key=lambda a: abs(a[1] - x0))[0]
    if data_anchors:
        return min(data_anchors, key=lambda a: abs(a[1] - x0))[0]
    return nearest_anchor(x0, anchors)


def _mark_num(raw):
    if raw is None:
        return ""
    raw = raw.strip()
    if raw in ("", "-"):
        return ""
    m = re.match(r"^(\d+(?:\.\d+)?)", raw)
    return m.group(1) if m else ""


def _classify_mark(v):
    if v in (1.0, 2.0, 3.0) or (2.0 < v < 3.0):
        return "old"
    if v in (0.0, 10.0) or (4.0 <= v < 5.0):
        return "new"
    return None


def _norm_prelim_result(raw):
    low = raw.strip().lower()
    if low in ("", "-"):
        return "none"
    for prefix, norm in RESULT_NORM_PREFIXES.items():
        if low.startswith(prefix):
            return norm
    if re.match(r"^-\s+\d+$", low):  # "- 59": not called back, with a ranking beside it
        return "none"
    return low


# ------------------------------------------------------------ row parsing

def _line_name(line, anchors):
    words = sorted(line["words"], key=lambda w: w["x0"])
    named = [w["text"] for w in words if classify_word(w["x0"], anchors) == "name"]
    return " ".join(named) if named else " ".join(w["text"] for w in words)


def _parse_prelim_rows(row_lines, anchors, info):
    """One row per dancer/couple.

    Most prelim/semi PDFs print one physical line per dancer (bib + name +
    marks on that one line). But some couple-division prelims/semis print
    the SAME 3-line layout as finals (leader-name line / data line /
    follower-name line) with prelim-style Callback/Alternate results
    instead of a placement matrix -- e.g. Strictly Novice prelims,
    8337977.pdf. A data line there carries no name of its own; the name is
    on the bare line immediately before and/or after it. Absorb those
    adjacent name-only lines into the row when present; when a data line
    has no adjacent name line at all (the ordinary single-line layout),
    fall back to the name embedded in that same line, unchanged.
    """
    omits = False
    for l in row_lines:
        words = l["words"]
        if words and not re.match(r"^\d+$", words[0]["text"]):
            low = " ".join(w["text"] for w in words).lower()
            if "omit" in low or "omis" in low or "omess" in low:
                omits = True

    classified = []
    for l in row_lines:
        words = l["words"]
        if not words:
            continue
        w0 = words[0]
        if classify_word(w0["x0"], anchors) == "bib" and re.match(r"^\d+$", w0["text"]):
            classified.append(("data", l))
        else:
            classified.append(("name", l))

    rows = []
    used_name = set()
    n = len(classified)
    for i, (tag, line) in enumerate(classified):
        if tag != "data":
            continue
        words = line["words"]
        cols = {}
        for w in words:
            cols.setdefault(classify_word(w["x0"], anchors), []).append(w)
        bib = int(words[0]["text"])
        inline_name = " ".join(w["text"] for w in sorted(cols.get("name") or [], key=lambda w: w["x0"]))

        # Only look to adjacent name-only lines when THIS data line carries
        # no name of its own -- that emptiness is the couple-prelim
        # signature (bib + marks + result only, name on the bracketing
        # lines). An ordinary single-line-prelim row already has its name
        # right here; leaving it alone keeps that path byte-identical and,
        # crucially, immune to unrelated junk lines nearby (the "Dancers
        # without any Yes or Alternate marks are omitted ..." footer
        # sentence is itself untagged as "name" and sits right after the
        # last real row in some PDFs -- without this guard it got absorbed
        # as that row's name).
        before_name = ""
        after_name = ""
        if not inline_name:
            if i - 1 >= 0 and classified[i - 1][0] == "name" and (i - 1) not in used_name:
                before_name = _line_name(classified[i - 1][1], anchors)
                used_name.add(i - 1)
            if i + 1 < n and classified[i + 1][0] == "name" and (i + 1) not in used_name:
                after_name = _line_name(classified[i + 1][1], anchors)
                used_name.add(i + 1)

        judge_vals = []
        for k in range(len(info["judge_tokens"])):
            toks = sorted(cols.get("j%d" % k) or [], key=lambda w: w["x0"])
            judge_vals.append(" ".join(w["text"] for w in toks))
        sum_raw = ""
        if info.get("sum_label"):
            sum_raw = " ".join(w["text"] for w in sorted(cols.get("sum") or [], key=lambda w: w["x0"]))
        result_raw = " ".join(w["text"] for w in sorted(cols.get("result") or [], key=lambda w: w["x0"]))

        if before_name and after_name:
            row = {"bib": bib, "name": "", "leader_name": before_name, "follower_name": after_name}
        elif before_name or after_name:
            row = {"bib": bib, "name": before_name or after_name, "leader_name": "", "follower_name": ""}
        else:
            row = {"bib": bib, "name": inline_name, "leader_name": "", "follower_name": ""}
        row.update({"judge_vals": judge_vals, "sum_raw": sum_raw, "result_raw": result_raw})
        rows.append(row)
    # In a one-dancer-per-line section, a long name wrapped above and below its
    # data line ("ANDRE LUIZ LEITE DA" / "SILVA") reads like a couple -- join it
    # back into one name (DECISIONS.md [124])
    if sum(1 for r in rows if r["name"] and not r["leader_name"]) * 2 > len(rows):
        for r in rows:
            if r["leader_name"] and r["follower_name"]:
                r["name"] = "%s %s" % (r["leader_name"], r["follower_name"])
                r["leader_name"] = r["follower_name"] = ""
    return rows, omits


def _parse_finals_rows(row_lines, anchors, info):
    classified = []
    for l in row_lines:
        words = l["words"]
        if not words or words[0]["text"].lower() in FOOTER_EXACT:
            continue
        w0 = words[0]
        if classify_word(w0["x0"], anchors) == "bib" and re.match(r"^\d+$", w0["text"]):
            classified.append(("data", l))
        else:
            classified.append(("name", l))

    field_size = len(info["matrix_tokens"])
    couples = []
    i = 0
    err = None
    while len(couples) < field_size:
        if i + 2 >= len(classified):
            err = "incomplete-rows"
            break
        tags = (classified[i][0], classified[i + 1][0], classified[i + 2][0])
        if tags != ("name", "data", "name"):
            err = "row-pattern"
            break
        leader_l, data_l, follower_l = classified[i][1], classified[i + 1][1], classified[i + 2][1]
        bib_word = next((w for w in data_l["words"] if classify_word(w["x0"], anchors) == "bib"), None)
        if bib_word is None or not re.match(r"^\d+$", bib_word["text"]):
            err = "bad-bib"
            break
        bib = int(bib_word["text"])
        leader_name = " ".join(w["text"] for w in leader_l["words"] if classify_word(w["x0"], anchors) == "name")
        follower_name = " ".join(w["text"] for w in follower_l["words"] if classify_word(w["x0"], anchors) == "name")

        cols = {}
        for w in leader_l["words"] + data_l["words"] + follower_l["words"]:
            label = classify_word(w["x0"], anchors)
            if label in ("bib", "name"):
                continue
            cols.setdefault(label, []).append(w)

        judge_vals = []
        for k in range(len(info["judge_tokens"])):
            toks = sorted(cols.get("j%d" % k) or [], key=lambda w: (w["top"], w["x0"]))
            judge_vals.append(" ".join(w["text"] for w in toks))
        matrix_vals = []
        for k in range(field_size):
            toks = sorted(cols.get("m%d" % k) or [], key=lambda w: (w["top"], w["x0"]))
            matrix_vals.append(" ".join(w["text"] for w in toks))
        result_raw = " ".join(w["text"] for w in sorted(cols.get("result") or [], key=lambda w: (w["top"], w["x0"])))
        remarks_raw = " ".join(w["text"] for w in sorted(cols.get("remarks") or [], key=lambda w: (w["top"], w["x0"])))

        couples.append({
            "bib": bib, "leader_name": leader_name, "follower_name": follower_name,
            "judge_vals": judge_vals, "matrix_vals": matrix_vals,
            "result_raw": result_raw, "remarks_raw": remarks_raw,
        })
        i += 3
    return couples, err


# ------------------------------------------------------------- validation

def _validate_prelim(rows, info):
    K = len(info["judge_tokens"])
    vocabs = set()
    for r in rows:
        if len(r["judge_vals"]) != K or any(v == "" for v in r["judge_vals"]):
            return "missing-judge-mark"
        for raw in r["judge_vals"]:
            num = _mark_num(raw)
            if num == "":
                return "unparseable-mark"
            if info.get("raw_scores"):  # "raw scores from 1 to 100" ([151])
                if not 0 <= float(num) <= 100:
                    return "bad-mark-vocab"
                vocabs.add("raw")
                continue
            cls = _classify_mark(float(num))
            if cls is None:
                return "bad-mark-vocab"
            vocabs.add(cls)
    if len(vocabs) > 1:
        return "mixed-mark-vocab"
    return None


def _validate_finals(couples, info):
    K = len(info["judge_tokens"])
    fs = len(info["matrix_tokens"])
    results = []
    for c in couples:
        if len(c["judge_vals"]) != K or any(v == "" for v in c["judge_vals"]):
            return "missing-judge-mark"
        for raw in c["judge_vals"]:
            num = _mark_num(raw)
            if num == "":
                return "unparseable-mark"
            fv = float(num)
            # a mark up to 3 past the field: couples who scratched after the judges
            # marked (Korea Westival 2024: an 8 in a final of 7) ([151])
            if not (fv == int(fv) and 1 <= fv <= fs + 3):
                return "mark-out-of-range"
        rn = _mark_num(c["result_raw"])
        if rn == "":
            return "unparseable-result"
        # a tie the relative placement couldn't break prints as a range, "5-6":
        # every couple in it holds the range ([151])
        tie = re.match(r"^(\d+)\s*-\s*(\d+)", (c["result_raw"] or "").strip())
        results.extend([(int(tie.group(1)), int(tie.group(2)))] if tie else [(int(float(rn)), int(float(rn)))])
    expected, n = [], 1
    for lo, hi in sorted(set(results)):
        if lo != n or results.count((lo, hi)) != hi - lo + 1:
            return "results-not-dense"
        n = hi + 1
    if n != fs + 1:
        return "results-not-dense"
    return None


# --------------------------------------------------------------- output

def _build_prelim_output(pdf_id, si, meta, rows, info, judge_names, field_size):
    comp_rows, mark_rows = [], []
    for r in rows:
        if r["leader_name"] or r["follower_name"]:
            name_raw = "%s|%s" % (r["leader_name"], r["follower_name"])
        else:
            name_raw = r["name"]
        comp_rows.append({
            "pdf_id": pdf_id, "section_index": si, "event_id": meta["event_id"], "bib": r["bib"],
            "name_raw": name_raw, "leader_name": r["leader_name"], "follower_name": r["follower_name"],
            "sum_raw": r["sum_raw"], "result_raw": r["result_raw"],
            "result_norm": _norm_prelim_result(r["result_raw"]), "matrix_raw": "",
            "field_size": field_size,
        })
        for k, (jt, jx) in enumerate(info["judge_tokens"]):
            raw = r["judge_vals"][k]
            mark_rows.append({
                "pdf_id": pdf_id, "section_index": si, "event_id": meta["event_id"], "bib": r["bib"],
                "judge_initials": jt, "judge_name": judge_names[k],
                "mark_raw": raw, "mark_num": _mark_num(raw),
            })
    return comp_rows, mark_rows


def _build_finals_output(pdf_id, si, meta, couples, info, judge_names):
    comp_rows, mark_rows = [], []
    fs = len(couples)
    for c in couples:
        comp_rows.append({
            "pdf_id": pdf_id, "section_index": si, "event_id": meta["event_id"], "bib": c["bib"],
            "name_raw": "%s|%s" % (c["leader_name"], c["follower_name"]),
            "leader_name": c["leader_name"], "follower_name": c["follower_name"],
            "sum_raw": "", "result_raw": c["result_raw"],
            "result_norm": int(float(_mark_num(c["result_raw"]))),
            "matrix_raw": "|".join(c["matrix_vals"]), "field_size": fs,
        })
        for k, (jt, jx) in enumerate(info["judge_tokens"]):
            raw = c["judge_vals"][k]
            mark_rows.append({
                "pdf_id": pdf_id, "section_index": si, "event_id": meta["event_id"], "bib": c["bib"],
                "judge_initials": jt, "judge_name": judge_names[k],
                "mark_raw": raw, "mark_num": _mark_num(raw),
            })
    return comp_rows, mark_rows


def _fail_section(pdf_id, si, meta, reason):
    round_row = dict(meta)
    round_row.update({
        "pdf_id": pdf_id, "section_index": si, "section_title_raw": "", "event_name_raw": "",
        "score_legend_raw": "", "judge_count": 0, "judges": "", "n_competitors": 0,
        "n_pages": 0, "omits_no_marks": 0, "parse_status": "fail", "fail_reason": reason,
    })
    return {"round_row": round_row, "comp_rows": [], "mark_rows": []}


# ------------------------------------------------------------- per-pdf

def round_meta(qentry):
    rounds = qentry.get("rounds") or []
    if not rounds:
        return {"event_id": "", "contest_id": "", "contest_name": "", "division_type": "",
                "nuxt_round_ids": "", "nuxt_round_name": "", "is_final": ""}
    ids = []
    for r in rounds:
        rid = r.get("round_id")
        if rid is not None and rid not in ids:
            ids.append(rid)
    first = rounds[0]
    event_id = next((r.get("event_id") for r in rounds if r.get("event_id") is not None), "")
    return {
        "event_id": event_id, "contest_id": first.get("contest_id", ""),
        "contest_name": first.get("contest_name", ""), "division_type": first.get("division_type", ""),
        "nuxt_round_ids": "|".join(str(x) for x in ids),
        "nuxt_round_name": first.get("round_name", ""),
        "is_final": int(bool(first.get("is_final"))),
    }


def _find_legend(all_lines, h, judge_tokens, same_page):
    """Search a small window above the header for the K judge-legend lines.

    The "score legend: ..." description sits directly above the header,
    normally on one line -- but a translated description can run longer
    than the English original and wrap (observed: Russian "Обозначения: ..."
    routinely spans 2 lines). Rather than assume exactly 1 description
    line, try a small range of description-line counts and accept the
    first one whose K lines above it literally match `judge_tokens` (in
    order). Returns (legend_end, legend_start, legend_lines, event_line,
    title_line); legend_lines is [] on failure.
    """
    K = len(judge_tokens)
    for n_desc_lines in range(1, 5):
        cand_end = h - n_desc_lines
        cand_start = cand_end - K
        if cand_start < 0 or not all(all_lines[cand_start + k]["page"] == same_page for k in range(K)):
            continue
        candidate = all_lines[cand_start:cand_end]
        if all(candidate[k]["words"] and candidate[k]["words"][0]["text"] == jt
               for k, (jt, jx) in enumerate(judge_tokens)):
            event_line = title_line = None
            event_idx, title_idx = cand_start - 1, cand_start - 2
            if event_idx >= 0 and all_lines[event_idx]["page"] == same_page:
                event_line = all_lines[event_idx]
            if title_idx >= 0 and all_lines[title_idx]["page"] == same_page:
                title_line = all_lines[title_idx]
            return cand_end, cand_start, candidate, event_line, title_line
    return None, None, [], None, None


def _matrix_n(text):
    """N when `text` ends with the run-together placement-matrix header
    "1-11-21-3...1-N", else 0 (the largest such N)."""
    best, run = 0, ""
    for n in range(1, 300):
        run += "1-%d" % n
        if len(run) > len(text):
            break
        if text.endswith(run):
            best = n
    return best


def _parse_finals_by_position(pdf_id, si, all_lines, h, end, meta):
    """A finals sheet whose header the column parser misreads ([150]): judges'
    initials run together with each other and the placement matrix
    ("KMSKMMARAS1-11-21-3...", Swing Dance Mania; "LCEMCPF EKMDSZS NW",
    Best Of The Best 2025) or a judge's "initials" are a 6-letter first name
    ("Miguel", NZ Open 2015). Rebuilt without the header's columns: the judges
    from the legend lines above it, whose first words joined spell the header's
    text before "1-1"; N from the data lines (bib under "#"; checked against the
    "1-1..1-N" header where it reads); and each data line's cells from the words
    right of the first judge column, on it and on the lines next to it (a tally
    printed over two lines), grouped where they overlap: K marks, N tally cells,
    the result. Left of that is the dancer's name (one dancer a line: a Pro-Am
    final by role), or else the couple's are the lines above and below. Returns
    None when the sheet doesn't read this way, so the caller's own result stands."""
    words = all_lines[h]["words"]
    if len(words) < 3:
        return None
    toks = [w["text"] for w in words[2:]]
    labels = 0
    while toks and not re.search(r"[\d-]", toks[-1]):
        toks.pop()
        labels += 1
    joined = "".join(toks)
    if not labels or "1-1" not in joined:
        return None
    N_header = _matrix_n(joined)  # 0 when the two-digit labels come out scrambled
    judge_text = joined[:joined.index("1-1")]
    if not judge_text:
        return None
    page = all_lines[h]["page"]
    legend = None
    for n_desc in range(1, 5):
        cand_end = h - n_desc
        for K in range(1, 16):
            start = cand_end - K
            if start < 0 or any(all_lines[i]["page"] != page or not all_lines[i]["words"] for i in range(start, cand_end)):
                break
            firsts = [all_lines[i]["words"][0]["text"] for i in range(start, cand_end)]
            if "".join(firsts) == judge_text:
                legend = (start, cand_end, firsts)
                break
            if len("".join(firsts)) > len(judge_text):
                break
        if legend:
            break
    if not legend:
        return None
    start, legend_end, initials = legend
    K = len(initials)
    judge_names = [" ".join(w["text"] for w in all_lines[i]["words"][1:]) for i in range(start, legend_end)]
    title_line = all_lines[start - 2] if start >= 2 and all_lines[start - 2]["page"] == page else None
    event_line = all_lines[start - 1] if start >= 1 and all_lines[start - 1]["page"] == page else None

    # rows: a data line starts with the bib under "#"; every other line (a couple's
    # names, or a tally cell printed over two lines -- "4" above, "(17)" below)
    # belongs to the data line nearest it. Words right of the header's first judge
    # column are cells, one per column of words whose extents overlap.
    bib_x = words[0]["x0"]
    boundary = words[2]["x0"] - 3
    body, pages_seen = [], {page}
    for i in range(h + 1, end):
        l = all_lines[i]
        pages_seen.add(l["page"])
        ws = l.get("fine") or l["words"]
        if not ws or ws[0]["text"] == "#" or ws[0]["text"].lower() in FOOTER_EXACT:
            continue
        top = sum(w["top"] for w in ws) / len(ws)
        is_data = ws[0]["text"].isdigit() and abs(ws[0]["x0"] - bib_x) < 15 and ws[0]["x1"] < boundary
        body.append({"page": l["page"], "top": top, "words": ws, "data": is_data, "rows": []})
    data = [b for b in body if b["data"]]
    N = len(data)
    if not N or (N_header and N_header != N):
        return None
    gaps = sorted(b["top"] - a["top"] for a, b in zip(data, data[1:]) if a["page"] == b["page"])
    reach = 0.6 * gaps[len(gaps) // 2] if gaps else 40
    for b in body:
        if not b["data"]:  # lines further off (the next section's title and legend) are dropped
            near = min((d for d in data if d["page"] == b["page"]), key=lambda d: abs(d["top"] - b["top"]), default=None)
            if near is not None and abs(near["top"] - b["top"]) <= reach:
                near["rows"].append(b)
    tail = K + N + 1
    entries = []
    for d in data:
        cells = []
        # words with letters right of the names are the head judge's remarks
        # ("Dropped to 5th place due to too many weight support moves"), not cells ([151])
        right = [w for l in [d] + d["rows"] for w in l["words"] if w["x0"] >= boundary
                 and re.fullmatch(r"[\d.\-]+(\(.*\))?|\(.*\)", w["text"])]  # "6(†)": a tie-break mark
        for w in sorted([w for w in right if not w["text"].startswith("(")], key=lambda w: w["x0"]):
            if cells and w["x0"] < cells[-1]["x1"]:
                cells[-1]["words"].append(w)
                cells[-1]["x1"] = max(cells[-1]["x1"], w["x1"])
            else:
                cells.append({"x0": w["x0"], "x1": w["x1"], "words": [w]})
        for w in right:  # a bracketed tie-break total, printed under its count: that cell
            if w["text"].startswith("(") and cells:
                mid = (w["x0"] + w["x1"]) / 2
                min(cells, key=lambda c: abs((c["x0"] + c["x1"]) / 2 - mid))["words"].append(w)
        if len(cells) != tail:
            return None
        vals = []
        for c in cells:
            own = [w for w in c["words"] if w in d["words"]]
            plain = [w for w in c["words"] if not w["text"].startswith("(")]
            vals.append((own or plain or c["words"])[0]["text"])
        name = " ".join(w["text"] for w in d["words"][1:] if w["x0"] < boundary)
        above = [r for r in d["rows"] if r["top"] < d["top"]]
        below = [r for r in d["rows"] if r["top"] > d["top"]]
        leader = " ".join(w["text"] for r in above for w in r["words"] if w["x0"] < boundary)
        follower = " ".join(w["text"] for r in below for w in r["words"] if w["x0"] < boundary)
        if name:
            leader = follower = ""
        elif not leader or not follower:
            return None
        entries.append({"bib": int(d["words"][0]["text"]), "name": name, "leader_name": leader, "follower_name": follower,
                        "judge_vals": vals[:K], "matrix_vals": vals[K:K + N], "result_raw": vals[-1], "remarks_raw": ""})
    info = {"judge_tokens": [(x, None) for x in initials], "matrix_tokens": [("1-%d" % n, None) for n in range(1, N + 1)]}
    if len(entries) != N or _validate_finals(entries, info):
        return None
    comp_rows, mark_rows = _build_finals_output(pdf_id, si, meta, entries, info, judge_names)
    for c, e in zip(comp_rows, entries):
        if e["name"]:  # one dancer a line
            c["name_raw"], c["leader_name"], c["follower_name"] = e["name"], "", ""
    round_row = dict(meta)
    round_row.update({
        "pdf_id": pdf_id, "section_index": si,
        "section_title_raw": _line_text(title_line), "event_name_raw": _line_text(event_line),
        "score_legend_raw": _line_text(all_lines[legend_end]),
        "judge_count": K, "judges": "|".join("%s=%s" % (jt, jn) for jt, jn in zip(initials, judge_names)),
        "n_competitors": N, "n_pages": len(pages_seen), "omits_no_marks": 0,
        "parse_status": "ok", "fail_reason": "", "judge_names_listed": True,
    })
    return {"round_row": round_row, "comp_rows": comp_rows, "mark_rows": mark_rows}


def _parse_section(pdf_id, si, all_lines, h, end, meta):
    info = parse_header_line(all_lines[h]["words"])
    if info is None:
        return _fail_section(pdf_id, si, meta, "bad-header")

    same_page = all_lines[h]["page"]
    legend_end, legend_start, legend_lines, event_line, title_line = _find_legend(
        all_lines, h, info["judge_tokens"], same_page)

    # The commonest false positive in the judge-token scan: a trailing
    # newer-era "Sum" (WSDC prelim ranking-by-sum layout: "... TS SW Sum
    # Result") is short and alphanumeric like a real judge initial, so it
    # gets swallowed as one extra judge column, which then can never find
    # a matching legend entry. If the full-K search failed, retry once
    # treating the LAST judge token as that Sum column instead.
    if not legend_lines and info["layout"] == "prelim" and len(info["judge_tokens"]) > 1 and not info.get("sum_label"):
        retry_tokens = info["judge_tokens"][:-1]
        legend_end, legend_start, legend_lines, event_line, title_line = _find_legend(
            all_lines, h, retry_tokens, same_page)
        if legend_lines:
            info["sum_label"] = "sum"
            info["sum_x0"] = info["judge_tokens"][-1][1]
            info["judge_tokens"] = retry_tokens

    if legend_end is None:
        legend_end = h - 1

    fail_reason = None
    K = len(info["judge_tokens"])
    # Older sheets print the judges' initials as column headers and no legend of
    # full names at all (e.g. Shooba Dooba Swing 2018). wcs_elo failed these
    # "no-legend"; the table itself reads fine, so this port keeps them, judges
    # by initials only, flagged judge_names_listed=False (DECISIONS.md [122]).
    # The row checks below still apply, so a mis-read header still fails.
    names_listed = not (K > 0 and not legend_lines)

    judge_names = []
    for k, (jt, jx) in enumerate(info["judge_tokens"]):
        full = ""
        if legend_lines:
            full = " ".join(w["text"] for w in legend_lines[k]["words"][1:])
        judge_names.append(full)
    judges_field = "|".join("%s=%s" % (jt, judge_names[k]) for k, (jt, jx) in enumerate(info["judge_tokens"]))

    row_lines = []
    pages_seen = {all_lines[h]["page"]}
    for i in range(h + 1, end):
        l = all_lines[i]
        pages_seen.add(l["page"])
        words = l["words"]
        if not words or words[0]["text"] == "#" or words[0]["text"].lower() in FOOTER_EXACT:
            continue
        row_lines.append(l)

    anchors = build_anchors(info)
    n_comp = 0
    omits_no_marks = 0
    comp_rows, mark_rows = [], []

    if info["layout"] == "finals":
        couples, err = _parse_finals_rows(row_lines, anchors, info)
        n_comp = len(couples)
        if fail_reason is None:
            fail_reason = err or (_validate_finals(couples, info) if couples else "zero-rows")
        if fail_reason is None:
            comp_rows, mark_rows = _build_finals_output(pdf_id, si, meta, couples, info, judge_names)
    else:
        rows, omits_no_marks = _parse_prelim_rows(row_lines, anchors, info)
        # a line read as a dancer with no mark and no result isn't one: the next
        # section's event name ("2018 Fall, Fall in Swing") or a judge legend line
        # whose initials are a number ("5 Kylie Davey") ([151])
        if info["judge_tokens"]:
            rows = [r for r in rows if any(v for v in r["judge_vals"]) or (r["result_raw"] or "").strip()]
        legend_text = _line_text(all_lines[legend_end]) if legend_end >= 0 else ""
        info["raw_scores"] = bool(re.search(r"raw scores", legend_text, re.I))
        n_comp = len(rows)
        if fail_reason is None:
            fail_reason = "zero-rows" if not rows else _validate_prelim(rows, info)
        if fail_reason is None:
            comp_rows, mark_rows = _build_prelim_output(pdf_id, si, meta, rows, info, judge_names, n_comp)

    header_text = "".join(w["text"] for w in all_lines[h]["words"])
    if "1-1" in header_text and (fail_reason is not None or K == 0 or info["layout"] != "finals"):
        by_position = _parse_finals_by_position(pdf_id, si, all_lines, h, end, meta)
        if by_position:
            return by_position
    # a header the judge scan stopped short on leaves its other columns as a run of
    # "trailing" labels: never a clean read, though with no judges nothing else fails it
    if fail_reason is None and K == 0 and info["layout"] == "prelim" and info.get("sum_label"):
        fail_reason = "header-misread"
        comp_rows, mark_rows = [], []

    round_row = dict(meta)
    round_row.update({
        "pdf_id": pdf_id, "section_index": si,
        "section_title_raw": _line_text(title_line), "event_name_raw": _line_text(event_line),
        "score_legend_raw": _line_text(all_lines[legend_end]) if legend_end >= 0 else "",
        "judge_count": K, "judges": judges_field, "n_competitors": n_comp,
        "n_pages": len(pages_seen), "omits_no_marks": int(bool(omits_no_marks)),
        "parse_status": "ok" if fail_reason is None else "fail", "fail_reason": fail_reason or "",
        "judge_names_listed": names_listed,
    })
    return {"round_row": round_row, "comp_rows": comp_rows, "mark_rows": mark_rows}


def parse_pdf(path, pdf_id, qentry):
    import pdfplumber
    meta = round_meta(qentry)
    all_lines = []
    try:
        with pdfplumber.open(path) as pdf:
            for pno, page in enumerate(pdf.pages):
                words = page.extract_words(use_text_flow=False, keep_blank_chars=False)
                # the same line split at narrower gaps -- for the by-position finals
                # read, where two marks print close enough to join ("1619") ([150])
                fine = group_lines(page.extract_words(use_text_flow=False, keep_blank_chars=False, x_tolerance=1.5))
                fine_tops = [(sum(w["top"] for w in g) / len(g), g) for g in fine]
                for grp in group_lines(words):
                    top = sum(w["top"] for w in grp) / len(grp)
                    near = min(fine_tops, key=lambda t: abs(t[0] - top), default=None)
                    all_lines.append({"page": pno, "words": grp,
                                      "fine": near[1] if near and abs(near[0] - top) <= LINE_TOL else grp})
    except Exception as ex:
        return [_fail_section(pdf_id, 0, meta, "pdf-open-error:%s" % type(ex).__name__)]

    header_idx = [i for i, l in enumerate(all_lines) if l["words"] and l["words"][0]["text"] == "#"]
    if not header_idx:
        return [_fail_section(pdf_id, 0, meta, "no-header")]

    def _is_continuation(h):
        return h > 0 and all_lines[h - 1]["page"] != all_lines[h]["page"]

    new_starts = [h for h in header_idx if not _is_continuation(h)]
    if not new_starts:
        new_starts = [header_idx[0]]

    sections = []
    for si, h in enumerate(new_starts):
        end = new_starts[si + 1] if si + 1 < len(new_starts) else len(all_lines)
        sections.append(_parse_section(pdf_id, si, all_lines, h, end, meta))
    return sections


# ------------------------------------------------------------------ main

def _blank(v):
    return None if v in ("", None) else v


def failures(sections, queue):
    """The data quality list (DECISIONS.md [122]): every scoresheet section that
    didn't parse, and every sheet the site refused to serve (harvest_errors.json)
    -- each a round that keeps only what the results page shows."""
    out = []
    for s in sections:
        if s["parse_status"] != "ok":
            out.append({"pdf_id": s["pdf_id"], "section_index": s["section_index"], "event_id": s["event_id"],
                        "event_name": s["event_name"], "contest_name": s["contest_name"],
                        "round_name": s["round_name"], "division_type": s["division_type"],
                        "problem": "did not parse: %s" % s["fail_reason"]})
    errors_path = os.path.join(SCORES_CACHE, "harvest_errors.json")
    for e in (json.load(open(errors_path, encoding="utf-8")) if os.path.exists(errors_path) else []):
        r = (queue.get(e["pdf_id"]) or {}).get("rounds") or [{}]
        out.append({"pdf_id": e["pdf_id"], "section_index": None, "event_id": str(r[0].get("event_id") or "") or None,
                    "event_name": None, "contest_name": r[0].get("contest_name"), "round_name": r[0].get("round_name"),
                    "division_type": r[0].get("division_type"), "problem": "not downloaded: %s" % e["reason"]})
    for o in out:
        o["pdf_url"] = "https://danceconvention.net/eventdirector/en/roundscores/%d.pdf" % o["pdf_id"]
        o["results_url"] = ("https://danceconvention.net/eventdirector/en/eventpage/%s/results" % o["event_id"]
                            if o["event_id"] else None)
    return sorted(out, key=lambda o: (o["problem"], o["event_id"] or "", o["pdf_id"]))


def main():
    if not os.path.exists(QUEUE_PATH):
        raise SystemExit("no %s -- run 01_raw/dc_scores_scrape.py inventory first" % QUEUE_PATH)
    queue = {e["pdf_id"]: e for e in json.load(open(QUEUE_PATH, encoding="utf-8"))}
    pdf_ids = sorted(int(f[:-4]) for f in os.listdir(SCORES_CACHE) if f.endswith(".pdf") and f[:-4].isdigit())
    sections, competitors, marks = [], [], []
    for n, pdf_id in enumerate(pdf_ids, 1):
        qentry = queue.get(pdf_id, {"rounds": []})
        round_id = str(qentry["rounds"][0]["round_id"]) if qentry["rounds"] else None
        for sec in parse_pdf(os.path.join(SCORES_CACHE, "%d.pdf" % pdf_id), pdf_id, qentry):
            r = sec["round_row"]
            sections.append({
                "pdf_id": pdf_id, "section_index": r["section_index"], "event_id": _blank(str(r["event_id"])),
                "contest_id": _blank(str(r["contest_id"])), "contest_name": _blank(r["contest_name"]),
                "division_type": _blank(r["division_type"]), "round_id": round_id,
                "round_name": _blank(r["nuxt_round_name"]), "is_final": bool(r["is_final"]) if r["is_final"] != "" else None,
                "section_title": _blank(r["section_title_raw"]), "event_name": _blank(r["event_name_raw"]),
                "score_legend": _blank(r["score_legend_raw"]), "judge_count": r["judge_count"],
                "judges": _blank(r["judges"]), "n_competitors": r["n_competitors"], "n_pages": r["n_pages"],
                "omits_no_marks": bool(r["omits_no_marks"]), "judge_names_listed": r.get("judge_names_listed", True),
                "parse_status": r["parse_status"],
                "fail_reason": _blank(r["fail_reason"]),
            })
            if r["parse_status"] != "ok":
                continue
            for c in sec["comp_rows"]:
                competitors.append({
                    "pdf_id": pdf_id, "section_index": c["section_index"], "event_id": _blank(str(c["event_id"])),
                    "round_id": round_id, "bib": c["bib"], "name": _blank(c["name_raw"]),
                    "leader_name": _blank(c["leader_name"]), "follower_name": _blank(c["follower_name"]),
                    "sum": _blank(c["sum_raw"]), "result_raw": _blank(c["result_raw"]),
                    "result": _blank(str(c["result_norm"])), "matrix": _blank(c["matrix_raw"]),
                    "field_size": c["field_size"],
                })
            for m in sec["mark_rows"]:
                marks.append({
                    "pdf_id": pdf_id, "section_index": m["section_index"], "event_id": _blank(str(m["event_id"])),
                    "round_id": round_id, "bib": m["bib"], "judge_initials": m["judge_initials"],
                    "judge_name": _blank(m["judge_name"]), "mark_raw": _blank(m["mark_raw"]),
                    "mark_num": float(m["mark_num"]) if m["mark_num"] != "" else None,
                })
        if n % 250 == 0:
            print("  %d/%d pdfs" % (n, len(pdf_ids)), flush=True)
    catalog.save("dc_score_sections", sections)
    catalog.save("dc_score_failures", failures(sections, queue))
    catalog.save("dc_score_competitors", competitors)
    catalog.save("dc_score_marks", marks)
    ok = sum(1 for s in sections if s["parse_status"] == "ok")
    print("parsed %d pdfs -> %d sections (%d ok, %d failed: %s)"
          % (len(pdf_ids), len(sections), ok, len(sections) - ok,
             dict(Counter((s["fail_reason"] or "").split(":")[0] for s in sections if s["parse_status"] != "ok"))))
    print("competitors: %d, marks: %d" % (len(competitors), len(marks)))


if __name__ == "__main__":
    main()
