"""Read the "Competitors List" sheet of every WSDC results form (DECISIONS.md [225]).

Each form's "Competitors List - NEW!" sheet asks the event for "all unique competitors who registered
in WSDC Jack and Jill contests" -- the whole field, not only the finalists WSDC points. Events fill it
in their own way; the layouts found (526 forms, 2023-26):

  - names only, one per row (about half): "Yevgeniya Akhmadeyeva"; sometimes a WSDC id in the next
    cell, sometimes "Last, First", sometimes the contest name first ("WSDC Leveled Jack & Jill",
    "competition", <name>, <role>, <level>);
  - danceconvention's export (about 200): Bib# | Competitor | WSDC ID | Internal ID, the dancer's
    divisions on the rows below their name;
  - a header naming the columns: Competitor | WSDC #, First Name | Last Name | WSDC ID, ...;
  - registration exports, one row per registration, with several "Name" columns (the contest's
    and the dancer's): the dancer's is the one with the most distinct values.

Seven forms left the sheet empty. Rows are kept one per name per form (a registration export lists a
dancer once per contest); the divisions and the WSDC id given are carried over.

The form's edition comes from results_form_officials (extract_scoring_software.py: one form per
edition, the latest saved). Matching names to WSDC ids is done later, by 04_feature/edition_competitors.py.

Sixty forms (the "wsdc-surcharge-report" export, 2023-26) give each first name as an initial, with
zero-width characters around it ("S Troy"); a few give first names only. `name_style` says which,
per form, so matching can treat them apart.

Writes results_form_competitors: filename, wsdc_event_id, wsdc_event_date, layout, name_style,
raw_name, wsdc_id_given, divisions.

Usage: py extract_scoring_software.py && py extract_competitor_lists.py
"""
import html
import os
import re
import sys
from collections import Counter

from python_calamine import CalamineWorkbook

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))  # the repo root: config.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))  # Data Modelling: catalog.py
import config  # noqa: E402
import catalog  # noqa: E402

FORMS_DIR = config.dest_dir("01_raw", "wsdc_results_forms")

# a cell naming a contest or level, not a person
DIVISION_WORDS = re.compile(
    r"jack\s*(&|and|n|'?n'?)\s*jill|\bj\s*&\s*j\b|newcomer|novice|intermediate|advanced|all[- ]?stars?|"
    r"champion|masters|sophisticated|juniors?|invitational|all[- ]american|strictly|pro[- ]?am|competition|contest|"
    r"division|\swith\s",  # "Kama'aina with <name>": a pairing, not one dancer
    re.I)
INVISIBLE = re.compile("[\u200b-\u200f\u2060\ufeff\u00ad]")  # zero-width spaces and joiners (the surcharge reports)
NOT_A_NAME = re.compile(r"^(total|count|leaders?|followers?|competitors?|names?|bib|role|lead|follow|n/?a|none|"
                        r"complete|completed|paid|yes|no|-+)$", re.I)


def cell(v):
    """A cell as clean text: whole floats without their .0, entities unescaped."""
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = INVISIBLE.sub("", unmangle(html.unescape(str(v)))).strip()
    return s[:-2] if re.fullmatch(r"\d+\.0", s) else s


def unmangle(s):
    """UTF-8 read as Windows-1252 somewhere along the way: "Carlie Oâ€™Brien" -> "Carlie O’Brien",
    "JosÃ©" -> "José". Left alone unless the round trip works."""
    if not re.search("[ÃÂâ][\u0080-\u00bf\u2018-\u203a\u20ac\u0152-\u0178]", s):
        return s
    try:
        return s.encode("cp1252").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return s


def wsdc_id(v):
    s = cell(v)
    return s if re.fullmatch(r"\d{1,6}", s) and int(s) > 0 else None


def person_name(v, min_words=1):
    """The cell as a person's name, else None. "Last, First" is turned round."""
    s = re.sub(r"\s+", " ", cell(v)).strip(" ,.;*")
    if not s or re.search(r"\d|@|https?:", s) or NOT_A_NAME.match(s) or DIVISION_WORDS.search(s):
        return None
    if s.count(",") == 1:
        last, _, first = s.partition(",")
        s = (first.strip() + " " + last.strip()).strip()
    if len(s.split()) < min_words or len(s) < 3:
        return None
    return s


def header_map(row, body):
    """Column roles from a header row, or None when it isn't one."""
    cols = {"name": [], "first": None, "last": None, "id": None, "division": None}
    for i, h in enumerate(cell(x).lower() for x in row):
        if not h:
            continue
        if re.search(r"ws[dc][dc]|wsdc", h) and "name" not in h:
            cols["id"] = cols["id"] if cols["id"] is not None else i
        elif re.search(r"first\s*name|^first$", h):
            cols["first"] = i
        elif re.search(r"last\s*name|^last$|surname", h):
            cols["last"] = i
        elif re.search(r"competitor|full\s*name|^names?$|^dancer$", h):
            cols["name"].append(i)
        elif re.search(r"division|contest|^type$", h):
            cols["division"] = cols["division"] if cols["division"] is not None else i
    if not cols["name"] and cols["first"] is None:
        return None
    if len(cols["name"]) > 1:  # registration exports: the dancer's column has the most distinct values
        cols["name"] = [max(cols["name"], key=lambda i: len({cell(r[i]) for r in body if i < len(r)}))]
    return cols


def parse(rows):
    """-> (layout, [{raw_name, wsdc_id_given, divisions}]) for one Competitors List sheet."""
    rows = [[cell(c) for c in r] for r in rows]
    start = 0
    for i, r in enumerate(rows[:8]):  # below the sheet's own instructions
        if any("petition" in c.lower() or "please list" in c.lower() for c in r):
            start = i + 1
    body = [r for r in rows[start:] if any(r)]
    cols, at = None, None
    for i, r in enumerate(body[:6]):
        cols = header_map(r, body[i + 1:])
        if cols:
            at = i
            break
    out = []
    if cols:
        layout = "header"
        for r in body[at + 1:]:
            r = r + [""] * 30
            filled = [c for c in r if c]
            if len(filled) == 1 and DIVISION_WORDS.search(filled[0]):
                if out:  # danceconvention: the dancer's divisions on the rows below
                    out[-1]["divisions"].append(filled[0])
                continue
            if cols["name"]:
                name = person_name(r[cols["name"][0]])
            else:
                name = person_name(r[cols["first"]] + " " + (r[cols["last"]] if cols["last"] is not None else ""))
            if name:
                out.append({"raw_name": name, "wsdc_id_given": wsdc_id(r[cols["id"]]) if cols["id"] is not None else None,
                            "divisions": [r[cols["division"]]] if cols["division"] is not None and r[cols["division"]] else []})
    else:
        layout = "names only"
        for r in body:
            filled = [c for c in r if c]
            names = [n for n in (person_name(c, min_words=2) for c in filled) if n]
            if not names and len(filled) <= 2:  # a one-word name alone on its row
                names = [n for n in (person_name(c) for c in filled) if n]
            ids = [i for i in (wsdc_id(c) for c in filled) if i]
            if names:
                out.append({"raw_name": names[0], "wsdc_id_given": ids[0] if len(ids) == 1 else None,
                            "divisions": [c for c in filled if DIVISION_WORDS.search(c)][:1]})
    # one row per name: a registration export repeats a dancer per contest
    merged = {}
    for c in out:
        key = re.sub(r"\s+", " ", c["raw_name"].lower())
        if key in merged:
            m = merged[key]
            m["wsdc_id_given"] = m["wsdc_id_given"] or c["wsdc_id_given"]
            m["divisions"] += [d for d in c["divisions"] if d not in m["divisions"]]
        else:
            merged[key] = dict(c, divisions=list(c["divisions"]))
    return layout, list(merged.values())


def name_style(names):
    """How the form writes names: "full names", "initials" (the surcharge reports: "S Troy") or
    "first names only" (one word each: matchable only by a WSDC id given)."""
    words = [n.split() for n in names]
    if sum(len(w) == 1 for w in words) > 0.5 * len(words):
        return "first names only"
    if sum(len(w) >= 2 and len(w[0].rstrip(".")) == 1 for w in words) > 0.5 * len(words):
        return "initials"
    return "full names"


def main():
    paths = {}  # file name -> {year folder: path}: four names recur across year folders ("Detonation Dance.xlsx")
    for root, _, files in os.walk(FORMS_DIR):
        m = re.search(r"(\d{4}) Events", root)
        for fn in files:
            if fn.lower().endswith(".xlsx"):
                paths.setdefault(fn, {})[int(m.group(1)) if m else 0] = os.path.join(root, fn)
    rows, stats, sizes = [], Counter(), []
    for form in sorted(catalog.load("results_form_officials"), key=lambda r: r["filename"]):
        by_year = paths.get(form["filename"], {})
        # the copy in the edition's year folder, else the nearest year's (one Swing Fiction file name is in
        # both 2023 and 2024: read by name alone, both editions got one list) ([225])
        path = by_year[min(by_year, key=lambda y: abs(y - form["wsdc_event_date"].year))] if by_year else None
        if not path:
            stats["not an .xlsx (Numbers file)"] += 1
            continue
        wb = CalamineWorkbook.from_path(path)
        sheets = [s for s in wb.sheet_names if s.lower().startswith("competitors list")]
        if not sheets:
            stats["no Competitors List sheet"] += 1
            continue
        layout, comps = parse(wb.get_sheet_by_name(sheets[0]).to_python())
        if not comps:
            stats["sheet left empty"] += 1
            continue
        stats[layout] += 1
        sizes.append(len(comps))
        style = name_style([c["raw_name"] for c in comps])
        stats[style] += 1
        for c in comps:
            rows.append({"filename": form["filename"], "wsdc_event_id": form["wsdc_event_id"],
                         "wsdc_event_date": form["wsdc_event_date"], "layout": layout, "name_style": style, **c})
    catalog.save("results_form_competitors", rows)
    sizes.sort()
    print("forms: " + ", ".join("%s %d" % kv for kv in stats.most_common()), flush=True)
    print("competitors: %d names on %d forms (median %d a form), %d with a WSDC id given -> %s" % (
        len(rows), len(sizes), sizes[len(sizes) // 2] if sizes else 0, sum(1 for r in rows if r["wsdc_id_given"]),
        catalog.path("results_form_competitors")), flush=True)


if __name__ == "__main__":
    main()
