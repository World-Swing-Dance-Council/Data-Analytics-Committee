"""Scans every file in the local copy of the WSDC shared drive's "WSDC
Results Form" folder (530 files across "2023 Events".."2026 Events"
subfolders -- 526 .xlsx, 4 .numbers; run fetch_wsdc_results_forms.py
first, in 01_raw/, to sync it) for the "Scoring Software:" field on its
"Info Summary" sheet, matches each file to a wsdc_event_id via its own
"Event Name:" field (compared against wsdc_event_editions.csv -- the
same event_id space used throughout this whole pipeline, e.g.
merged_results.csv's own wsdc_event_id column), and writes:

  scoring_software.csv            wsdc_event_id, scoring_software -- one
                                  row per confidently-matched file (per
                                  Todd's own request, exactly these two
                                  columns)
  results_form_officials.csv      the chief judge, scoreperson and judging
                                  panel of every matched form, whether or
                                  not it names its scoring software
                                  (DECISIONS.md [200])
  results_form_divisions.csv      per WSDC division held and role: the
                                  entrant count and round format from the
                                  Info Summary's contestants recap, and the
                                  tier the event declared on the division's
                                  own tab (DECISIONS.md [211])
  scoring_software_unmatched.csv  filename, extracted event name,
                                  extracted scoring_software, reason --
                                  every file that couldn't be confidently
                                  resolved to a single wsdc_event_id,
                                  logged rather than silently dropped or
                                  guessed (same discipline this whole
                                  pipeline already follows elsewhere)

Why "search for the label text" rather than a fixed cell reference:
confirmed live across a sample spanning all four years that this form
has at least two real template variants with the "Scoring Software:"
label at a DIFFERENT row (row 6 in one, row 8 in another, depending on
whether an extra title row is present) -- a fixed-cell read would
silently misread or miss it depending on which template a given file
used. The label->value pattern itself (blank cell(s), then the real
value) is consistent throughout, so this scans every cell of every row
for a label match and takes the first non-empty cell after it on the
SAME row.

Two file formats needed two different readers: `python_calamine` for
.xlsx (also handles a real malformed-XML file found live in the corpus
-- "Swing In Bloom wsdc-surcharge-report (22).xlsx" has a numeric-typed
cell literally containing the text "(None)", which openpyxl's stricter
parser refuses outright but calamine reads through fine) and
`numbers_parser` for the 4 native Apple Numbers files.

Usage: py fetch_wsdc_results_forms.py && py extract_scoring_software.py
"""
import csv
import difflib
import os
import re
import sys

from numbers_parser import Document
from python_calamine import CalamineWorkbook

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))  # the repo root: config.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))  # Data Modelling: catalog.py
import config  # noqa: E402
import catalog  # noqa: E402

FORMS_DIR = config.dest_dir("01_raw", "wsdc_results_forms")
OUT_DIR = config.dest_dir("02_intermediate", "wsdc_results_forms")
OUT_MATCHED = catalog.path("scoring_software")
OUT_UNMATCHED = catalog.path("scoring_software_unmatched")

INFO_SHEET = "Info Summary"
NAME_LABELS = ("event name:", "event name")
# The 2023-era form template calls the field "Scoring System:" (row 48 of
# Info Summary) -- 64 forms were "no label found" until this was added
# (DECISIONS.md [99]).
SOFTWARE_LABELS = ("scoring software:", "scoring software", "scoring system:", "scoring system")

CHIEF_JUDGE_LABELS = ("chief judge:", "chief judge")
SCOREPERSON_LABELS = ("scoreperson:", "scoreperson", "score person:", "score person", "scorekeeper:", "scorekeeper")
# A judge cell: "👑 Charles Brown (38 rounds)" (the crown marks the chief judge, on forms written by
# scoring software) or just "Kylie Davey" on hand-filled forms ([200])
JUDGE_CELL = re.compile(r"^(?P<crown>\W*\U0001F451\W*)?(?P<name>[^()\d]+?)\s*(?:\((?P<rounds>\d+)\s*rounds?\))?$")


def form_officials(rows):
    """(chief judge, scoreperson, [(judge, rounds or None), ...]) from a form's Info Summary. The
    judges sit under the "Judges" heading, in the columns left of "Competitions / Divisions Offered",
    one per cell, down to the form's closing lines; most judged rounds first where counts exist."""
    clean = lambda v: re.sub(r"[ \t]+", " ", re.sub(r"[\u200b-\u200d\ufeff]", "", v)).strip() if v else v  # keeps line breaks
    chief = clean(find_label_value(rows, CHIEF_JUDGE_LABELS))
    scoreperson = clean(find_label_value(rows, SCOREPERSON_LABELS))
    judges, start = [], None
    for i, row in enumerate(rows):
        cells = [str(c).strip() if c is not None else "" for c in row]
        if start is None:
            j = next((k for k, c in enumerate(cells) if c.lower() == "judges"), None)
            if j is not None:
                k = next((k for k, c in enumerate(cells) if k > j and c.lower().startswith("competitions")),
                         len(cells))
                start = (i, j, k)
            continue
        if any(c.lower().startswith(("thank you", "wsdc j&j scores", "send this")) for c in cells):
            break
        # a cell may hold several judges, one per line ([207]): each line is one
        for c in (line for cell in cells[start[1]:start[2]] for line in cell.splitlines()):
            c = re.sub(r"\s+-\s+.*$", "", re.sub(r"[\u200b-\u200d\ufeff]", "", c)).strip()  # "Name - CJ for ..."
            if not c or c.startswith("(") or len(c) > 45 or "," in c:
                continue
            m = JUDGE_CELL.match(c)
            if m and len(m.group("name").split()) >= 2:
                name = re.sub(r"\s+", " ", m.group("name")).strip()
                judges.append((name, int(m.group("rounds")) if m.group("rounds") else None, bool(m.group("crown"))))
    # co-chiefs, one per line in the "Chief Judge:" cell: the first is the chief judge, the others join
    # the panel if the form didn't list them there ([207])
    chiefs = [c.strip() for c in (chief or "").splitlines() if c.strip()]
    chief = chiefs[0] if chiefs else None
    listed = {n.lower() for n, _, _ in judges}
    judges += [(c, None, False) for c in chiefs[1:] if c.lower() not in listed]
    if not chief:
        crowned = [n for n, _, crown in judges if crown]
        chief = crowned[0] if crowned else None
    judges.sort(key=lambda j: -(j[1] or 0))  # stable: forms without counts keep their order
    return (chief if chief and chief.lower() not in ("n/a", "none", "-") else None,
            scoreperson if scoreperson and scoreperson.lower() not in ("n/a", "none", "-") else None,
            [(n, r) for n, r, _ in judges])


# Below this ratio, or too close to the runner-up, a name match isn't
# trusted -- left unmatched rather than guessed (see match_event()).
MIN_RATIO = 0.55
MIN_MARGIN = 0.05


def read_info_sheet(path):
    """List-of-rows (list-of-cells) for the file's "Info Summary" sheet,
    or None if it can't be read/found at all."""
    if path.lower().endswith(".numbers"):
        try:
            doc = Document(path)
        except Exception:
            return None
        for sheet in doc.sheets:
            if sheet.name == INFO_SHEET:
                if not sheet.tables:
                    return None
                return [list(r) for r in sheet.tables[0].rows(values_only=True)]
        return None
    try:
        wb = CalamineWorkbook.from_path(path)
    except Exception:
        return None
    sheet_name = INFO_SHEET if INFO_SHEET in wb.sheet_names else wb.sheet_names[0]
    return wb.get_sheet_by_name(sheet_name).to_python()


def find_label_value(rows, label_prefixes):
    """First non-empty cell to the right of a cell whose (lowercased,
    stripped) text starts with one of label_prefixes, scanning the same
    row -- the label/value pattern is consistent even though which ROW
    it lands on varies by template version. Stops (returns None) if it
    hits ANOTHER label-shaped cell (ends with ":") before a real value --
    confirmed live: a genuinely blank "Scoring Software:" value (a
    paper-scored event with no software at all) was otherwise misread as
    the value of the NEXT field over, "Paper/Tablet:", since that's the
    first non-empty cell scanning would otherwise land on."""
    for row in rows:
        for i, cell in enumerate(row):
            text = str(cell).strip().lower() if cell is not None else ""
            if any(text.startswith(p) for p in label_prefixes):
                for v in row[i + 1:]:
                    v_str = str(v).strip() if v is not None else ""
                    if not v_str:
                        continue
                    if v_str.endswith(":"):
                        return None
                    return v_str
    return None


# Forms spell the same system many ways ("danceConvention.net",
# "DanceConvention", "Dance Convention"...). First pattern that matches
# wins; anything unmatched is kept as written. Each merge was checked
# against the platform we actually scraped the event from where there was
# doubt -- "Event Pro" is Event Express Pro (its event's results are on
# eepro). SwingDancer.net (Paul Stoddard), Net2Order and GNDC's "Non
# Professional Shag" are all eepro under the hood (Todd, DECISIONS.md
# [106]). None means the value is a placeholder, not a system ("-").
# DECISIONS.md [100].
SOFTWARE_NAMES = [
    (r"^-+$", None),
    (r"scoring\.?\s*dance", "scoring.dance"),
    (r"dance\s*convention", "danceConvention.net"),
    (r"event\s*express|^event\s*pro$", "Event Express Pro"),
    (r"^event\s*(management|mgmt)$", "Event Management"),
    (r"world\s*dance\s*registry", "World Dance Registry"),
    (r"country\s*dance\s*director|^cdd$", "CountryDanceDirector"),
    (r"step\s*right", "Step Right Solutions"),
    (r"^srsr?dance\.com$", "srsdance.com"),
    (r"swing\s*dancer", "Event Express Pro"),
    (r"^net\s*2\s*order$", "Event Express Pro"),
    (r"^non\s*professional\s*shag$", "Event Express Pro"),
    (r"dance\s*place", "DancePlace"),
    (r"swing\s*wars", "SwingWars"),
    (r"swing\s*director", "SwingDirector"),
    (r"^call\s*back$", "CallBack"),
    (r"swing\s*challenge\s*scoring", "Swing Challenge Scoring"),
]


def software_name(raw):
    """One name per scoring system (see SOFTWARE_NAMES), or None for a placeholder."""
    for pattern, name in SOFTWARE_NAMES:
        if re.search(pattern, raw.strip(), re.I):
            return name
    return raw.strip()


# When the form gives no software, "Form Completed by:" often does: forms a
# scoring system generates are signed by it, with its own support address
# ("World Dance Registry Pro Score ™ ... support@worlddanceregistry.com",
# "Scoreboard Software ... software@scoring.dance"). A system's own name or
# email domain counts; a person only when Todd has confirmed their system
# (SYSTEM_PEOPLE) -- Mark Slater's other forms say "Mark Slater-Step Right
# Solutions"; Paul Stoddard's say both SwingDancer.net and Net2Order, so he
# is left out on purpose. DECISIONS.md [101].
COMPLETED_BY_LABELS = ("form completed by:", "form completed by")
SYSTEM_DOMAINS = {
    "worlddanceregistry.com": "World Dance Registry",
    "scoring.dance": "scoring.dance",
    "countrydancedirector.com": "CountryDanceDirector",
    "immediate.pl": "Immediate Scoring",
    "danceconvention.net": "danceConvention.net",
    "eepro.com": "Event Express Pro",
}
SYSTEM_PEOPLE = {"mark slater": "Step Right Solutions"}


def software_from_completed_by(rows):
    """(system, how) from the form's "Form Completed by:" row -- its name
    (a SOFTWARE_NAMES pattern), its email domain, or a SYSTEM_PEOPLE
    person -- or (None, None)."""
    for row in rows:
        for i, cell in enumerate(row):
            if not str(cell or "").strip().lower().startswith(COMPLETED_BY_LABELS):
                continue
            rest = [str(v).strip() for v in row[i + 1:] if v is not None and str(v).strip()]
            for v in rest:
                m = re.search(r"@([\w.-]+)", v)
                if m:
                    domain = m.group(1).lower()
                    for d, name in SYSTEM_DOMAINS.items():
                        if domain == d or domain.endswith("." + d):
                            return name, "form completed by"
            by = next((v for v in rest if not v.endswith(":")), "")
            if by and any(re.search(p, by, re.I) for p, name in SOFTWARE_NAMES if name):
                return software_name(by), "form completed by"
            if by.lower() in SYSTEM_PEOPLE:
                return SYSTEM_PEOPLE[by.lower()], "form completed by: person"
    return None, None


def has_label(rows, label_prefixes):
    """Whether any cell's text starts with one of label_prefixes."""
    return any(any(str(c).strip().lower().startswith(p) for p in label_prefixes)
               for row in rows for c in row if c is not None)


# A handful of confirmed real cases, not a speculative general-purpose
# dictionary -- each one only added after finding it actually broke a
# real match live (DECISIONS.md [68]): "NZ" for "New Zealand" (a form's
# own "The NZ WCS Open" vs the registry's "New Zealand Open").
ABBREVIATIONS = {"nz": "new zealand"}


def norm_name(s):
    s = s.lower().replace(".", "")  # collapse acronym periods BEFORE the
    # generic non-alnum-to-space step below, or "C.A.S.H." becomes "c a
    # s h" (each letter its own token) instead of "cash" -- confirmed
    # live, this broke a real match ("C.A.S.H. Bash" vs the registry's
    # "CASH Bash").
    s = re.sub(r"[^a-z0-9]+", " ", s)
    s = re.sub(r"\b20\d\d\b", "", s)  # inline year -- year is matched separately, via folder
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^(the|a|an)\s+", "", s)  # confirmed live: "The Waterloo
    # Ontario Open" vs the registry's own "Waterloo Ontario Open West
    # Coast Swing Championships" -- otherwise not a substring of each
    # other purely because of this one leading word, even though
    # everything after it lines up exactly
    words = [ABBREVIATIONS.get(w, w) for w in s.split()]
    return " ".join(words)


def load_editions_by_year():
    by_year = {}
    for r in catalog.load("wsdc_event_editions"):
        if r["event_date"]:
            by_year.setdefault(r["event_date"].year, []).append(r)
    return by_year


def score_match(target, candidate):
    """Blend of three signals, taking the max -- plain char-sequence
    ratio alone got real cases wrong, verified live before switching to
    this: a short/abbreviated form name (e.g. "MADjam," "DCSX") scores
    poorly against its own much longer registry name ("MADjam (Mid
    Atlantic Dance Jam)," "DC Swing eXperience (DCSX)") on ratio alone,
    even though it's an exact substring of it. And a registry name whose
    DIFFERING suffix happens to overlap more with an unrelated event's
    name can outscore the true match on ratio alone -- confirmed live,
    "Global Grand Prix Swing Dance Championships 2023" (the form's own
    text) matched "Liberty Swing Dance Championships" better than the
    real answer, "Global Grand Prix - West Coast Swing Reunion," on
    ratio alone, because "Swing Dance Championships" is a long shared
    generic suffix -- while the two events only share their actual
    distinctive brand name, "Global Grand Prix," as a common PREFIX.
    So: substring containment (favors short/abbreviated names), word-set
    overlap (handles reordering/partial matches), and shared-word-prefix
    length (favors a matching brand name at the start over a matching
    generic phrase anywhere) are all computed, and the best of the three
    wins.

    Plain ratio is only trusted when BOTH strings are reasonably long
    (>=12 normalized characters) -- found live, short strings give ratio
    a lot of coincidental credit for a handful of shared letters in no
    real relationship: "Flowstate" vs "Westy Nantes" (two completely
    unrelated events) scored 0.57 on ratio alone, both under 12
    characters, well past this function's own 0.55 pass threshold. Long
    strings don't have this problem -- there's more text for random
    overlap to get diluted by -- so the cutoff only excludes the
    genuinely unreliable short-vs-short case."""
    if not target or not candidate:
        return 0.0
    scores = []
    if len(target) >= 12 and len(candidate) >= 12:
        scores.append(difflib.SequenceMatcher(None, target, candidate).ratio())
    if target in candidate or candidate in target:
        containment = min(len(target), len(candidate)) / max(len(target), len(candidate))
        scores.append(0.8 + 0.2 * containment)
    tw, cw = target.split(), candidate.split()
    tset, cset = set(tw), set(cw)
    if tset or cset:
        scores.append(len(tset & cset) / len(tset | cset))
        # word-level superset -- every one of the SHORTER name's words
        # appears somewhere in the longer one, just not as one unbroken
        # character run (character containment above requires that).
        # Confirmed live: "BTO Open" vs the registry's "By-Town Open
        # (BTO)" -- both words are there, just not contiguously, since
        # "BTO" sits at the end in parentheses.
        smaller, larger = (tset, cset) if len(tset) <= len(cset) else (cset, tset)
        if smaller and smaller <= larger:
            scores.append(0.75 + 0.25 * (len(smaller) / len(larger)))
    prefix_words = 0
    for a, b in zip(tw, cw):
        if a != b:
            break
        prefix_words += 1
    if prefix_words >= 2:
        scores.append(0.75 + 0.25 * (prefix_words / max(len(tw), len(cw))))
    return max(scores)


# Finalist-id matching (DECISIONS.md [103]): every division tab lists each
# finalist's WSDC ID, so the form can be matched to the WSDC edition whose
# own placements hold most of those ids -- far stronger than the event name.
# Checked against name matching before switching: of 511 forms both could
# place, 508 agreed (median share 1.0, runner-up ~0.35); the other 3 were
# D-Town Swing, which the NAME sent to UpTown Swing (Stockholm). Accepted at
# ID_SHARE (the lowest agreeing form: 0.83) and ID_MARGIN over the
# runner-up (lowest agreeing: 0.32); otherwise the name decides.
DIVISION_TABS = ("newcomer", "novice", "intermediate", "advanced", "all-stars", "champions",
                 "masters", "sophisticated", "juniors")
ID_SHARE = 0.8
ID_MARGIN = 0.25


def division_tabs(path):
    """Each division tab's rows (lists of cells), from an .xlsx or a .numbers
    form -- same template either way."""
    if path.lower().endswith(".numbers"):
        try:
            doc = Document(path)
        except Exception:
            return []
        return [[list(r) for r in s.tables[0].rows(values_only=True)]
                for s in doc.sheets if s.name.lower().startswith(DIVISION_TABS) and s.tables]
    try:
        wb = CalamineWorkbook.from_path(path)
    except Exception:
        return []
    return [wb.get_sheet_by_name(n).to_python() for n in wb.sheet_names
            if n.lower().startswith(DIVISION_TABS)]


def finalist_ids(path):
    """Every WSDC id in the form's division tabs' "WSDC ID" columns."""
    ids = set()
    for rows in division_tabs(path):
        cols = None
        for row in rows:
            cells = [str(c).strip().lower() if c is not None else "" for c in row]
            if cols is None:
                if "wsdc id" in cells:
                    cols = [i for i, c in enumerate(cells) if c == "wsdc id"]
                continue
            for i in cols:
                v = row[i] if i < len(row) else None
                if isinstance(v, (int, float)) and v > 0 and float(v).is_integer():
                    ids.add(str(int(v)))
                elif isinstance(v, str) and v.strip().isdigit():
                    ids.add(v.strip())
    return ids


FORM_DIVISIONS = {"newcomer": "Newcomer", "novice": "Novice", "intermediate": "Intermediate",
                  "advanced": "Advanced", "all-stars": "All-Stars", "all stars": "All-Stars", "allstars": "All-Stars",
                  "champions": "Champions", "masters": "Masters", "juniors": "Juniors",
                  "sophisticated": "Sophisticated"}


def _cell(v):
    return "" if v is None else str(v).strip()


def _number(v):
    """An entrant or couples count: 43.0 / "43" -> 43; blank or text -> None."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return int(v) if float(v).is_integer() and v >= 0 else None
    m = re.match(r"^\s*(\d+)(?:\.0+)?\s*$", _cell(v))
    return int(m.group(1)) if m else None


def _yes_no(v):
    s = _cell(v).lower()
    return True if s in ("yes", "y", "x", "true") else False if s in ("no", "n", "false") else None


def _tier(v):
    """"Tier 4" / 4.0 / "4" -> 4; anything else -> None."""
    m = re.match(r"^\s*(?:tier\s*)?([1-6])(?:\.0+)?\s*$", _cell(v), re.I)
    return int(m.group(1)) if m else None


def form_division(name):
    """A recap row's or a division tab's division name -> WSDC's ("All-Stars"), or None."""
    s = _cell(name).lower().rstrip(":").strip()
    for k, v in FORM_DIVISIONS.items():
        if s.startswith(k):
            return v
    return None


def recap_table(rows):
    """The Info Summary's "WSDC Jack & Jill Contestants Recap": {division: {leaders, followers,
    prelims, quarters, semis, finals_couples}}. Found by its header labels, not fixed cells -- the
    templates put it on different rows -- and read by the header's columns."""
    out = {}
    for h, row in enumerate(rows):
        cells = [_cell(c).lower() for c in row]
        if not any(c.startswith("division") for c in cells) or not any("number of contestants" in c for c in cells):
            continue
        sub = [_cell(c).lower() for c in rows[h + 1]] if h + 1 < len(rows) else []
        if "leaders" not in sub or "followers" not in sub:
            continue
        col = {"leaders": sub.index("leaders"), "followers": sub.index("followers")}
        yes_no = [i for i, c in enumerate(sub) if c.startswith("(yes")]
        couples = [i for i, c in enumerate(sub) if "couples" in c]
        name_col = next(i for i, c in enumerate(cells) if c.startswith("division"))
        for row in rows[h + 2:]:
            div = form_division(row[name_col] if name_col < len(row) else None)
            if div is None:
                if _cell(row[name_col] if name_col < len(row) else "").lower().startswith("total"):
                    break
                continue
            get = lambda i: row[i] if i is not None and i < len(row) else None
            rounds = [_yes_no(get(i)) for i in yes_no[:3]] + [None] * (3 - len(yes_no[:3]))
            out[div] = {"leaders": _number(get(col["leaders"])), "followers": _number(get(col["followers"])),
                        "prelims": rounds[0], "quarters": rounds[1], "semis": rounds[2],
                        "finals_couples": _number(get(couples[0] if couples else None))}
        break
    return out


def _after_label(row, label):
    """The first non-blank cell after the cell reading `label` ("Leader:") on a row."""
    cells = [_cell(c).lower() for c in row]
    for i, c in enumerate(cells):
        if c.startswith(label):
            return next((row[j] for j in range(i + 1, len(row)) if _cell(row[j])), None)
    return None


def division_sheet(rows):
    """A division tab: (division, {leaders, followers, tier_leader, tier_follower, finals_couples})."""
    div, info = None, {}
    for row in rows:
        cells = [_cell(c) for c in row]
        first = next((c for c in cells if c), "").lower()
        if first.startswith("contest / division"):
            div = form_division(next((c for c in cells[1:] if c), None) or "")
        elif "how many initial competitors" in first:
            info["leaders"], info["followers"] = _number(_after_label(row, "leader")), _number(_after_label(row, "follower"))
        elif first.startswith("which tier"):
            info["tier_leader"], info["tier_follower"] = _tier(_after_label(row, "leader")), _tier(_after_label(row, "follower"))
        elif "couples danced in a finals" in first:
            info["finals_couples"] = next((_number(c) for c in row[1:] if _number(c) is not None), None)
    return div, info


def form_divisions(info_rows, path, event_id, event_date, filename):
    """results_form_divisions rows for one form: per WSDC division held and role, the recap's counts
    and round format, and the division tab's declared tier (tab counts where the recap has none)."""
    recap = recap_table(info_rows or [])
    tabs = {}
    for rows in division_tabs(path):
        div, info = division_sheet(rows)
        if div:
            tabs[div] = info
    out = []
    for div in [d for d in dict.fromkeys(FORM_DIVISIONS.values()) if d in recap or d in tabs]:
        r, t = recap.get(div, {}), tabs.get(div, {})
        for role, plural in (("leader", "leaders"), ("follower", "followers")):
            entrants = r.get(plural) if r.get(plural) is not None else t.get(plural)
            if not entrants:  # a division not held: 0 or blank on both
                continue
            out.append({"filename": filename, "wsdc_event_id": event_id, "wsdc_event_date": event_date,
                        "division": div, "role": role, "entrants": entrants,
                        "entrants_from": "recap" if r.get(plural) is not None else "division tab",
                        "entrants_tab": t.get(plural),
                        "tier_declared": t.get("tier_" + role),
                        "prelims": r.get("prelims"), "quarters": r.get("quarters"), "semis": r.get("semis"),
                        "finals_couples": r.get("finals_couples") if r.get("finals_couples") is not None
                        else t.get("finals_couples")})
    return out


def load_rosters():
    """(event_id, event_date) -> set of wscids WSDC records placements for."""
    rosters = {}
    for p in catalog.load("wsdc_placements"):
        rosters.setdefault((p["event_id"], p["event_date"]), set()).add(p["wscid"])
    return rosters


def match_by_ids(ids, year, rosters):
    """((event_id, event_date) or None, share, runner-up share)."""
    scored = sorted(((len(ids & r) / float(len(ids)), k) for k, r in rosters.items()
                     if abs(k[1].year - year) <= 1), key=lambda t: -t[0]) if ids else []
    if not scored:
        return None, 0.0, 0.0
    share, key = scored[0]
    runner = scored[1][0] if len(scored) > 1 else 0.0
    return (key if share >= ID_SHARE and share - runner >= ID_MARGIN else None), share, runner


def match_event(event_name_raw, year, editions_by_year):
    """(matched_row_or_None, score, reason_or_None)."""
    candidates = editions_by_year.get(year, [])
    if not candidates:
        return None, 0.0, "no wsdc_event_editions rows for year %d" % year
    target = norm_name(event_name_raw)
    scored = sorted(
        ((score_match(target, norm_name(c["event_name"])), c) for c in candidates),
        key=lambda t: -t[0])
    best_score, best = scored[0]
    runner_up_score = scored[1][0] if len(scored) > 1 else 0.0
    if best_score < MIN_RATIO:
        return None, best_score, "best match %r (%.2f) below threshold" % (best["event_name"], best_score)
    if best_score - runner_up_score < MIN_MARGIN:
        return None, best_score, "ambiguous: %r (%.2f) vs %r (%.2f)" % (
            best["event_name"], best_score, scored[1][1]["event_name"], runner_up_score)
    return best, best_score, None


def main():
    editions_by_year = load_editions_by_year()
    rosters = load_rosters()
    print("wsdc_event_editions.csv: %d rows across %d distinct years"
          % (sum(len(v) for v in editions_by_year.values()), len(editions_by_year)), flush=True)

    files = []
    for year_dir in sorted(os.listdir(FORMS_DIR)):
        m = re.match(r"(\d{4}) Events$", year_dir)
        if not m:
            continue
        year = int(m.group(1))
        full = os.path.join(FORMS_DIR, year_dir)
        for fn in sorted(os.listdir(full)):
            if fn.lower().endswith((".xlsx", ".numbers")):
                files.append((year, os.path.join(full, fn), fn))
    print("found %d spreadsheets across %d year folders" % (len(files), len(set(y for y, _, _ in files))), flush=True)

    matched, unmatched, officials, divisions = [], [], [], []
    for year, path, fn in files:
        rows = read_info_sheet(path)
        if rows is None:
            unmatched.append({"filename": fn, "event_name": "", "scoring_software": "",
                               "reason": "could not read Info Summary sheet"})
            continue
        event_name = find_label_value(rows, NAME_LABELS)
        software_raw = find_label_value(rows, SOFTWARE_LABELS)
        scoring_software = software_name(software_raw) if software_raw else None
        software_from = "label" if scoring_software else None
        if not scoring_software:
            scoring_software, software_from = software_from_completed_by(rows)
        no_software = None
        if not scoring_software:
            no_software = ("'Scoring Software:'/'Scoring System:' left blank" if has_label(rows, SOFTWARE_LABELS)
                           else "no 'Scoring Software:'/'Scoring System:' label found")
        ids = finalist_ids(path)
        by_ids, share, runner = match_by_ids(ids, year, rosters)
        if by_ids:
            event_id, event_date, matched_by = by_ids[0], by_ids[1], "finalist ids"
        elif not event_name:  # only the name fallback needs it
            unmatched.append({"filename": fn, "event_name": "", "scoring_software": scoring_software or "",
                               "reason": no_software or "no 'Event Name:' label found, finalist ids inconclusive"})
            continue
        else:
            edition, ratio, reason = match_event(event_name, year, editions_by_year)
            if edition is None:
                if ids:
                    reason = "finalist ids inconclusive (%d ids, best %.2f, runner-up %.2f); name: %s" % (
                        len(ids), share, runner, reason)
                unmatched.append({"filename": fn, "event_name": event_name, "scoring_software": scoring_software or "",
                                   "reason": no_software or reason})
                continue
            event_id, event_date, matched_by = edition["event_id"], edition["event_date"], "event name"
        chief, scoreperson, judges = form_officials(rows)
        officials.append({"filename": fn, "_mtime": os.path.getmtime(path),
                          "wsdc_event_id": event_id, "wsdc_event_date": event_date,
                          "chief_judge": chief, "scoreperson": scoreperson,
                          "judges": [n for n, _ in judges],
                          "judge_rounds": [None if r is None else str(r) for _, r in judges]})
        divisions.extend(form_divisions(rows, path, event_id, event_date, fn))
        if no_software:
            unmatched.append({"filename": fn, "event_name": event_name, "scoring_software": "",
                               "reason": no_software})
            continue
        matched.append({"filename": fn, "_mtime": os.path.getmtime(path),
                        "wsdc_event_id": event_id, "wsdc_event_date": event_date, "matched_by": matched_by,
                        "scoring_software": scoring_software,
                        "scoring_software_raw": software_raw, "scoring_software_from": software_from})

    # One form per WSDC edition (DECISIONS.md [105]): an event sometimes
    # files twice -- a corrected "(Updated)" form, or the same file saved
    # under two names. Keep the most recently saved (the shared drive's own
    # modified time, kept by the sync's copy2); list the rest as superseded.
    latest = {}
    for m in matched:
        key = (m["wsdc_event_id"], m["wsdc_event_date"])
        if key not in latest or m["_mtime"] > latest[key]["_mtime"]:
            latest[key] = m
    for m in matched:
        keep = latest[(m["wsdc_event_id"], m["wsdc_event_date"])]
        if keep is not m:
            unmatched.append({"filename": m["filename"], "event_name": "", "scoring_software": m["scoring_software"],
                               "reason": "superseded by a later form for the same edition: %s" % keep["filename"]})
    matched = [{k: v for k, v in m.items() if k != "_mtime"} for m in latest.values()]
    catalog.save("scoring_software", matched)
    latest = {}
    for o in officials:  # the same one-form-per-edition rule
        key = (o["wsdc_event_id"], o["wsdc_event_date"])
        if key not in latest or o["_mtime"] > latest[key]["_mtime"]:
            latest[key] = o
    officials = [{k: v for k, v in o.items() if k != "_mtime"} for o in latest.values()]
    catalog.save("results_form_officials", officials)
    kept = {o["filename"] for o in officials}  # the same form per edition as the officials
    divisions = [d for d in divisions if d["filename"] in kept]
    catalog.save("results_form_divisions", divisions)
    print("divisions: %d division-role rows from %d forms; declared tier on %d, round format on %d" % (
        len(divisions), len({d["filename"] for d in divisions}), sum(1 for d in divisions if d["tier_declared"]),
        sum(1 for d in divisions if d["prelims"] is not None)), flush=True)
    print("officials: %d editions; chief judge %d, scoreperson %d, judges listed %d (with round counts %d)" % (
        len(officials), sum(1 for o in officials if o["chief_judge"]), sum(1 for o in officials if o["scoreperson"]),
        sum(1 for o in officials if o["judges"]), sum(1 for o in officials if any(o["judge_rounds"]))), flush=True)
    catalog.save("scoring_software_unmatched", unmatched)

    print("matched: %d, unmatched: %d" % (len(matched), len(unmatched)), flush=True)
    print("wrote %s" % OUT_MATCHED)
    print("wrote %s" % OUT_UNMATCHED)


if __name__ == "__main__":
    main()
