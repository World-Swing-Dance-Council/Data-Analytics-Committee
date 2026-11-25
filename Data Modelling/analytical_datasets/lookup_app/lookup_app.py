"""Small local Flask app for looking up a dancer's history or an event's
competitions round by round, linked both ways (it replaced the separate
wsdc_lookup_app.py and competition_lookup_app.py): one search box takes an event name OR a dancer's name / WSDC id
(live, fuzzy suggestions for both, labelled), and every page links onward --
a dancer's history to each event and competition, a competition's tables to
each dancer and partner.

Views:
  /dancer?id=8870            every result for one identity (a WSDC id, or a
                             provisional n:<name> -- searchable too, since
                             unresolved names are often the edge case)
  /event?id=<edition id>     every competition at one event edition, with
                             the counts that flag edge cases (rows without
                             marks, unresolved/hidden names, a dancer twice
                             in one round)
  /competition?event=..&source=..&division=..
                             each round as a table -- place, callback,
                             dancer, partner, points, one column per judge
                             (set-couple rounds one row per couple) -- with
                             WSDC's record of that final alongside (collapsed),
                             and each round's full results rows and SQL

Needs Python 3.9+ and `pip install -r requirements.txt` (flask, duckdb). Loads
the data ONCE at startup (a few seconds), then queries it per request --
local, single-user use; it listens on this machine only.

Data -- the Competition Results export (export.py) holds all of it:
  results.parquet (or results.csv)   required
  dancers.parquet                    required (in the Dancers folder): one row per person --
                                     name, other names, WSDC id -- so search finds every
                                     dancer by any name they go by
  competitions.parquet               optional (in the Competitions folder): which
                                     competition each scraped division belongs to,
                                     and its name; without it, each division is its own
  judge_alignment.parquet            optional: each judge's agreement with the rest of
                                     the panel, per round (the Judging section)
  results_form_competitor_lists.parquet  optional (in the Results Form Competitor Lists folder):
                                     the names on WSDC results forms' competitor lists -- a
                                     dancer's page lists the events only a list places them at
Looked for in --data (default: this file's folder, then the sibling dataset
folders -- Competition Results, Dancers, ... -- (the app is its own "Lookup App"
folder beside them, DECISIONS.md [204]), the folder above, then the current folder);
--results points at the results file directly. Run inside the repo with no
data alongside, it reads the pipeline's own outputs (catalog.py).

Usage:
  python lookup_app.py                          # data here or in ../Competition Results
  python lookup_app.py --data "/path/to/Competition Results"
  python lookup_app.py --results /path/to/results.parquet
  options: --port 8050 (a free one if taken), --no-browser, --debug
"""
import datetime
import difflib
import json
import os
import re
import socket
import sys
from collections import Counter, OrderedDict

import argparse
import threading
import webbrowser

import duckdb
from flask import Flask, jsonify, redirect, render_template_string, request, send_file, url_for

HERE = os.path.dirname(os.path.abspath(__file__))


def is_wscid(identity):
    """A real WSDC id (digits) -- not n:<name>, ambiguous:<name> (2+ WSDC dancers
    share the name, [159]) or redacted."""
    return bool(identity) and str(identity).isdigit()


def unresolved(identity):
    return str(identity or "").startswith(("n:", "ambiguous:"))


def parse_args():
    ap = argparse.ArgumentParser(description="Competition Results lookup app")
    ap.add_argument("--data", help="folder holding results.parquet and dancers.parquet")
    ap.add_argument("--results", help="the results file itself (.parquet or .csv)")
    ap.add_argument("--port", type=int, default=8050, help="port to serve on (default 8050; a free one if taken)")
    ap.add_argument("--no-browser", action="store_true", help="don't open a browser tab")
    ap.add_argument("--debug", action="store_true", help="Flask debug mode (never with others able to reach the app)")
    return ap.parse_args() if __name__ == "__main__" else ap.parse_args([])


ARGS = parse_args()


def find_data(name, required=False):
    """`name`.parquet or .csv in --data, this file's folder or the current folder;
    else, inside the repo, the pipeline's own dataset (catalog.py)."""
    if name == "results" and ARGS.results:
        if not os.path.exists(ARGS.results):
            raise SystemExit("no file at %s" % ARGS.results)
        return ARGS.results
    # the app is its own "Lookup App" folder beside the dataset folders ([204]): its own folder
    # (judge alignment), then the sibling dataset folders; the folder above and the current folder
    # for older layouts
    folders = [ARGS.data] if ARGS.data else [HERE, os.path.join(os.path.dirname(HERE), "Competition Results"),
                                             os.path.join(os.path.dirname(HERE), "Event Editions"),
                                             os.path.join(os.path.dirname(HERE), "Competitions"),
                                             os.path.join(os.path.dirname(HERE), "Dancers"),
                                             os.path.join(os.path.dirname(HERE), "Results Form Competitor Lists"),
                                             os.path.dirname(HERE), os.getcwd()]
    for folder in folders:
        for ext in ("parquet", "csv"):
            p = os.path.join(folder, "%s.%s" % (name, ext))
            if os.path.exists(p):
                return p
    try:  # inside the repo: the pipeline's outputs
        sys.path.insert(0, os.path.join(HERE, "..", "..", ".."))  # the repo root: config.py
        sys.path.insert(0, os.path.join(HERE, "..", ".."))  # Data Modelling: catalog.py
        import catalog
        if catalog.exists(name):
            return catalog.path(name)
    except (ImportError, KeyError, SystemExit):
        pass
    if required:
        raise SystemExit("can't find %s.parquet or %s.csv in %s -- point --data at the folder holding it"
                         % (name, name, " or ".join(f for f in folders if f)))
    return None


def read_sql(path):
    """A DuckDB table expression for a parquet or csv file."""
    quoted = path.replace("'", "''")
    if path.endswith(".parquet"):
        return "read_parquet('%s')" % quoted
    return "read_csv('%s', header = true, sample_size = -1)" % quoted  # types from the whole file, not a sample


def load(name, required=False):
    """A dataset's rows as dicts, or [] when an optional one isn't there."""
    path = find_data(name, required)
    if not path:
        print("  (no %s found -- optional, skipped)" % name)
        return []
    res = duckdb.sql("SELECT * FROM %s" % read_sql(path))
    cols = res.columns
    return [dict(zip(cols, r)) for r in res.fetchall()]


app = Flask(__name__)

CON = duckdb.connect()
RESULTS_PATH = find_data("results", required=True)
print("results: %s" % RESULTS_PATH, flush=True)
# a partner is the other row sharing the couple_key (DECISIONS.md [134]/[157]) -- results
# carries no partner name or id of its own, so it can never disagree with that row; the
# place shown is the scoresheet's, else WSDC's
CON.execute("CREATE TABLE base AS SELECT *, row_number() OVER () AS _rn FROM %s" % read_sql(RESULTS_PATH))
CON.execute("""CREATE TABLE results AS
    SELECT b.* EXCLUDE (_rn), COALESCE(NULLIF(b.scoresheet_place, ''), b.wsdc_place) AS place,
           p.identity AS partner_identity, p.competitor_name AS partner_name FROM base b
    LEFT JOIN (SELECT couple_key, _rn, identity, competitor_name FROM base WHERE couple_key <> '') p
      ON p.couple_key = NULLIF(b.couple_key, '') AND p._rn <> b._rn""")
CON.execute("DROP TABLE base")
# irregularities worth a look, shown as a dot beside a row and rolled up to its competition and
# event: "bad" (red) -- the sources disagree: the page and WSDC, the page and its scoresheet on a
# place or callback, a WSDC record unmatched to results (dotted in the "Only in WSDC's record"
# table), or an id the page printed that nothing settles; "doubt" (grey) -- worth knowing: a
# likely scratch, a DQ, the page and scoresheet naming different dancers, who a dancer is.
# (severity, reason, condition on a results row[, SQL for text added to the reason])
FLAG_RULES = [
    ("bad", "The page and WSDC give different places",
     "json_extract_string(row_info, '$.result.method') LIKE 'page and WSDC disagree%'"),
    # the page and its scoresheet (which results follows) differ: the page shows an alternate as out --
    # no dot, the page just doesn't print alternates; a callback the page shows as out, the dancer not
    # in the next round -- most likely a scratch after the callback; otherwise a real disagreement
    ("doubt", "Called back on the scoresheet, but the page shows them out (scratched?)",
     "_page_cb = 'N' AND callback = 'Y' AND NOT _in_next"),
    ("bad", "The page shows them out, but the scoresheet called them back and they danced the next round",
     "_page_cb = 'N' AND callback = 'Y' AND _in_next"),
    ("bad", "The page and its scoresheet differ on the callback",
     "_page_cb IS NOT NULL AND NOT (_page_cb = 'N' AND (callback = 'Y' OR callback LIKE 'A%'))"),
    # a final's place only: a prelim/semi place is ranked from the sheet's scores ([164]), and the
    # page ranks those cut after everyone who advanced -- a different method, not a disagreement
    ("bad", "The page and its scoresheet differ on the place",
     "_page_cb IS NULL AND round = 'final' AND json_extract(row_info, '$.result.page_place') IS NOT NULL"),
    ("doubt", "The page and its scoresheet name different dancers",
     "row_info LIKE '%page_name_differs%' OR json_extract_string(row_info, '$.source.method') LIKE '%name different partners%'"),
    ("doubt", "Called back, but not in the next round's results (scratched?)",
     "json_extract(row_info, '$.result.next_round') IS NOT NULL"),
    ("bad", "In WSDC's record, unmatched to results", "source IS NULL AND _page_final"),
    ("doubt", "Disqualified (noted on the page)", "json_extract_string(row_info, '$.result.method') LIKE 'disqualified%'"),
    # only in a leveled final above Novice: a Newcomer or Novice finalist often has no WSDC id yet (one
    # is issued with a first point), and Masters, Sophisticated and the like are open to anyone
    ("doubt", "Not matched to one WSDC dancer",
     "round = 'final' AND competition_bucket = 'wsdc_pointed_leveled' "
     "AND wsdc_division IN ('Intermediate', 'Advanced', 'All-Stars', 'Champions') "
     "AND (identity LIKE 'n:%' OR identity LIKE 'ambiguous:%')"),
    # the page printed another dancer's id and nothing at the event settles which is right ([163]); a
    # printed id WSDC's placings contradict, WSDC's record of this result overrules, or no one holds
    # (a typo) is settled -- no dot
    ("bad", "The page printed a different WSDC id: ",
     "row_info LIKE '%Nothing at this event settles which is right%'",
     "regexp_extract(row_info, 'The page printed WSDC id (.*?)\\. The row uses', 1)"),
]
CON.execute("""CREATE TABLE flagged AS
    SELECT * EXCLUDE (_page_final, _page_cb, _in_next), list_filter([%s], lambda x: x IS NOT NULL) AS flags FROM (
        SELECT r.*, COALESCE(round = 'final' AND wsdc_division IS NOT NULL AND bool_or(source IS NOT NULL AND raw_division IS NOT NULL)
                  OVER (PARTITION BY event_edition_id, wsdc_division, round), false) AS _page_final,  -- a final with a page
               json_extract_string(row_info, '$.result.page_callback') AS _page_cb,
               COALESCE(json_extract_string(row_info, '$.result.page_callback') IS NOT NULL AND identity <> 'redacted' AND EXISTS (
                   SELECT 1 FROM results x WHERE x.event_edition_id = r.event_edition_id AND x.source IS NOT DISTINCT FROM r.source
                     AND x.wsdc_division IS NOT DISTINCT FROM r.wsdc_division AND x.role IS NOT DISTINCT FROM r.role
                     AND x.identity = r.identity
                     AND list_position(['prelim', 'quarter', 'semi', 'final'], x.round) > list_position(['prelim', 'quarter', 'semi', 'final'], r.round)),
                   false) AS _in_next  -- danced a later round
        FROM results r)""" % ", ".join("CASE WHEN %s THEN %s || '|%s'%s END" % (
            rule[2],
            # a disagreement is red only on a row with WSDC data (a WSDC-only record, or a page row
            # that took WSDC's result); elsewhere yellow ("warn")
            "CASE WHEN source IS NULL OR COALESCE(result_from_wsdc, false) THEN 'bad' ELSE 'warn' END"
            if rule[0] == "bad" else "'%s'" % rule[0],
            rule[1].replace("'", "''"), (" || " + rule[3]) if len(rule) > 3 else "")
            for rule in FLAG_RULES))
CON.execute("DROP TABLE results")
CON.execute("ALTER TABLE flagged RENAME TO results")
# every id a row's row_info.identity names as an alternative (DECISIONS.md [133]/[145]), so a
# dancer's page can list the rows that might be theirs too
ALTERNATIVES = []
for rowid, info in CON.execute("SELECT rowid, row_info FROM results WHERE row_info LIKE '%alternatives%'").fetchall():
    for alt in json.loads(info).get("identity", {}).get("alternatives", ()):
        ALTERNATIVES.append((rowid, alt["wscid"], "; ".join(
            x["reason"].replace("_", " ") + (" (%s)" % x["detail"] if x.get("detail") else "") for x in alt["reasons"])))
CON.execute("CREATE TABLE alternatives (row_id BIGINT, alt_id VARCHAR, reasons VARCHAR)")
CON.executemany("INSERT INTO alternatives VALUES (?, ?, ?)", ALTERNATIVES)

# ------------------------------------------------------------------ judges (DECISIONS.md [207])
# who judged what: from the scoresheets (results.judge_wsdc_ids, {judge name: WSDC id}), one row per
# judge per round of a competition; and from each edition's WSDC results form (event_editions: its
# panel, rounds judged, chief judge). Either may be missing (an older export, no Event Editions):
# then there's no judging to show and judges' names stay plain text.
HAS_JUDGE_IDS = "judge_wsdc_ids" in [c[0] for c in CON.execute("DESCRIBE results").fetchall()]
CON.execute("""CREATE TABLE judged (judge_name VARCHAR, wscid VARCHAR, event_edition_id VARCHAR, source VARCHAR,
               division VARCHAR, wsdc_division VARCHAR, round VARCHAR, marks BIGINT)""")
if HAS_JUDGE_IDS:
    CON.execute("""INSERT INTO judged
        SELECT j.key, json_extract_string(j.value, '$'), r.event_edition_id, COALESCE(r.source, 'wsdc'),
               COALESCE(r.raw_division, r.wsdc_division), r.wsdc_division, r.round, COUNT(*)
        FROM results r, json_each(r.judge_wsdc_ids) j
        WHERE r.judge_wsdc_ids IS NOT NULL
        GROUP BY ALL""")
PANELS, CHIEFS, FORM_JUDGING = {}, {}, {}   # edition -> [(name, wscid, rounds)]; -> (name, wscid); wscid -> {edition: info}
EDITION_INFO, SERIES = {}, {}  # edition -> its event_editions row; series id -> its editions' rows
for e in load("event_editions"):
    EDITION_INFO[e["event_edition_id"]] = e
    if e.get("event_series_id"):
        SERIES.setdefault(e["event_series_id"], []).append(e)
    names, ids = e.get("judges") or [], e.get("judge_wsdc_ids") or []
    rounds = e.get("judge_rounds") or []
    if names:
        PANELS[e["event_edition_id"]] = [(n, ids[i] if i < len(ids) else None, rounds[i] if i < len(rounds) else None)
                                         for i, n in enumerate(names)]
    if e.get("chief_judge"):
        CHIEFS[e["event_edition_id"]] = (e["chief_judge"], e.get("chief_judge_wsdc_id"))
    for n, w, rd in PANELS.get(e["event_edition_id"], []):
        if w:
            FORM_JUDGING.setdefault(w, {})[e["event_edition_id"]] = {
                "rounds": int(rd) if rd and str(rd).isdigit() else None,
                "name": e.get("event_edition_name"), "date": e.get("start_date")}
    w = e.get("chief_judge_wsdc_id")
    if w:
        FORM_JUDGING.setdefault(w, {}).setdefault(e["event_edition_id"], {
            "rounds": None, "name": e.get("event_edition_name"), "date": e.get("start_date")})["chief"] = True
print("judges: %d scoresheet judgings, %d results-form panels" % (
    CON.execute("SELECT COUNT(*) FROM judged").fetchone()[0], len(PANELS)), flush=True)
# how closely each judge's marks agreed with the rest of the panel's, per round (judge_alignment,
# DECISIONS.md [210]): head-to-head pairs ordered as the other judges' consensus did. Optional.
CON.execute("""CREATE TABLE alignment (wscid VARCHAR, event_edition_id VARCHAR, source VARCHAR, division VARCHAR,
               round VARCHAR, pairs BIGINT, agreed BIGINT, rel_x_pairs DOUBLE, panel_x_pairs DOUBLE)""")
ALIGNMENT_PATH = find_data("judge_alignment")
CON.execute("""CREATE TABLE alignment_by_name (judge_name VARCHAR, event_edition_id VARCHAR, source VARCHAR,
               division VARCHAR, round VARCHAR, pairs BIGINT, agreed BIGINT, rel_x_pairs DOUBLE, panel_x_pairs DOUBLE)""")
if ALIGNMENT_PATH:
    # every judge by name, matched or not: the competition page's judge headers
    CON.execute("""INSERT INTO alignment_by_name
        SELECT judge_name, event_edition_id, source, division, round, SUM(pairs), SUM(agreed),
               SUM(relative * pairs), SUM(panel_alignment * pairs)
        FROM %s GROUP BY ALL""" % read_sql(ALIGNMENT_PATH))
    # a round's panels (a Jack & Jill prelim's leaders and followers) pooled, weighted by pairs
    CON.execute("""INSERT INTO alignment
        SELECT judge_wsdc_id, event_edition_id, source, division, round, SUM(pairs), SUM(agreed),
               SUM(relative * pairs), SUM(panel_alignment * pairs)
        FROM %s WHERE judge_wsdc_id IS NOT NULL GROUP BY ALL""" % read_sql(ALIGNMENT_PATH))
else:
    print("  (no judge_alignment found -- optional, skipped)")


def alignment_score(pairs, agreed, rel_x_pairs, panel_x_pairs):
    """{raw, rel, ...} for display, pooled over rounds by pairs; None without pairs."""
    if not pairs:
        return None
    return {"raw": agreed / pairs, "rel": rel_x_pairs / pairs, "panel": panel_x_pairs / pairs,
            "pairs": pairs, "agreed": agreed}

# ------------------------------------------------------------------ search

EVENTS = []
for eid, name, date, sources in CON.execute("""
    SELECT event_edition_id, ANY_VALUE(event_edition_name), MIN(event_edition_date),
           -- a source per pill; "wsdc" for any WSDC data: a WSDC-only row or a page row that took WSDC's result
           array_to_string(list_sort(list_distinct(flatten(LIST([COALESCE(source, 'wsdc')]
               || CASE WHEN result_from_wsdc THEN ['wsdc'] ELSE [] END)))), ', ')
    FROM results GROUP BY 1""").fetchall():
    name = name or eid
    EVENTS.append({"id": eid, "name": name, "name_lower": name.lower(), "ord": date.toordinal() if date else 0,
                   "date": date.strftime("%B %Y") if date else "", "sources": sources})
EVENTS_BY_ID = {e["id"]: e for e in EVENTS}

# every person (the dancers dataset, [218]): WSDC dancers and the provisional n: identities results
# still carries -- those are often what's being hunted -- with every other name they go by
DANCERS = []
for r in load("dancers", required=True):
    if r["identity_type"] == "wsdc_id":
        detail = "WSDC %s" % r["identity"]
    elif r["identity_type"] == "ambiguous":
        detail = "ambiguous: several WSDC dancers share this name"
    elif '"results_form_competitor_list"' in (r["row_info"] or ""):  # on a competitor list, no result ([235])
        detail = "no results, on %d event%s' competitor lists" % (r["events"] or 0, "" if r["events"] == 1 else "s")
    else:
        detail = "no WSDC id, %d event%s" % (r["events"] or 0, "" if r["events"] == 1 else "s")
    name = r["name"] or r["identity"]
    DANCERS.append({"id": r["identity"], "name": name, "name_lower": name.lower(), "detail": detail,
                    "other_names": [a for a in (r["other_names"] or []) if a.lower() != name.lower()],
                    "home_region": r.get("home_region"), "home_subregion": r.get("home_subregion")})
    DANCERS[-1]["aliases"] = [a.lower() for a in DANCERS[-1]["other_names"]]
DANCERS_BY_ID = {d["id"]: d for d in DANCERS}

# the events only a results form's competitor list places a dancer at ([235]): the list names them,
# the results don't (knocked out in a round we don't have, or entered only outside the Jack & Jills)
LISTS_PATH = find_data("results_form_competitor_lists")
if LISTS_PATH:
    CON.execute("""CREATE TABLE form_lists AS SELECT event_edition_id, identity, form_name, form_match
                   FROM %s WHERE NOT in_results""" % read_sql(LISTS_PATH))
else:
    print("  (no results_form_competitor_lists found -- optional, skipped)")
    CON.execute("CREATE TABLE form_lists (event_edition_id VARCHAR, identity VARCHAR, form_name VARCHAR, form_match VARCHAR)")
# matched by the name alone, not a printed id or a registered name: said so on the row
NAME_MATCHES = {"results_name": "the name their results use",
                "nearby_name": "a spelling of their name, competing within a year",
                "nearby_initial": "initial and surname, competing within a year",
                "series_initial": "initial and surname, at the event's other years",
                "series_name": "a spelling of their name, at the event's other years"}

# "Might be another WSDC dancer", spelled out: one line per other id the row's evidence names
# and why, naming the dancer. A flag is "severity|summary|detail lines" -- a row's dot shows the
# detail, a competition's or event's counts the summary. Settled or shown elsewhere, no line: a
# printed id (its own rules above), a name Todd confirmed is someone else, an id WSDC's record
# overruled, a name the page and scoresheet give differently (its own rule), a name several
# WSDC dancers share on a row that is ambiguous (labelled so) or WSDC's record settles.
WSDC_NAME = {d["id"]: d["name"] for d in DANCERS if is_wscid(d["id"])}
EVIDENCE = {"placement_triangulation": "Placings at this event", "scraped_id": "The id the page printed",
            "name_match": "The name", "loose_end": "The final's one unmatched pair", "spelling_variant": "A near-miss spelling"}
ANOTHER = "Might be another WSDC dancer: "


def _who(w):
    if is_wscid(w):
        return "WSDC %s %s" % (w, WSDC_NAME[w]) if WSDC_NAME.get(w) else "WSDC %s" % w
    return "'%s'" % (w.split(":", 1)[-1].replace("_", " "))


def _place_words(p):
    p = str(p or "")
    if p == "F":
        return "a finalist (F)"
    if p.isdigit():
        n = int(p)
        return "%d%s" % (n, "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th"))
    return p


def _why(text, identity=""):
    """A reason's detail as plain words. "The name is registered to" the row's own id
    says nothing on that row, so it's left out."""
    text = re.sub(r"[;,] the name is registered to %s\b" % re.escape(identity), "", text or "") if identity else (text or "")
    text = re.sub(r"the name is registered to (\d+)", lambda m: "this name is registered to " + _who(m.group(1)), text)
    return (text.replace("nothing alike", "the names have nothing in common")
                .replace("first name differs", "the first names differ").replace("surname differs", "the surnames differ")
                .replace("too little evidence", "there's too little evidence")
                .replace("also another registration's name", "another registration also has this name")
                .replace("years don't overlap the dancer's WSDC years", "their years don't overlap the dancer's WSDC years")
                .replace("both names in one competition", "both names danced in one competition")
                .replace("; ", ", and "))


# the reasons a row might be another dancer, most telling first: the line's category
ALT_ORDER = ["an unmatched WSDC finalist", "evidence dropped by the name check", "outvoted evidence",
             "near-miss spelling", "an unmatched pair not merged", "shared name"]


def alternative_lines(identity, info, printed=None):
    """{other id: [(category, clause)]} for a row's identity alternatives -- every reason
    the evidence gives for one dancer, so the tooltip names each dancer once -- and the
    WSDC-only row's page rows that could be it, [line]. `printed`: the id the page printed
    that has its own flag; a clause about it drops "the id the page printed pointed to them"."""
    by_id, page_rows = OrderedDict(), []
    basis = info.get("basis")
    for alt in info.get("alternatives", ()):
        w = alt["wscid"]
        for x in alt.get("reasons", ()):
            reason, detail = x["reason"], x.get("detail") or ""
            clause = None
            if reason == "contested_name":
                if identity.startswith("ambiguous:") or basis == "explicit_wsdc":
                    continue
                how = "" if detail == "a candidate for this name" else ", and %s point to them elsewhere" % (
                    EVIDENCE.get(detail, detail).lower())
                clause = ("shared name", "another WSDC dancer with this name%s" % how)
            elif reason == "spelling_variant":
                clause = ("near-miss spelling", "one letter from their registered name, but not matched: %s" % _why(detail, identity))
            elif reason == "name_check_dropped":
                if detail.startswith(("not a WSDC id", "confirmed different people")):
                    continue
                m = re.match(r"^(.*) \((\w+)\)$", detail)
                why, method = (m.group(1), m.group(2)) if m else (detail, "")
                if w == printed and method == "scraped_id":
                    clause = ("evidence dropped by the name check", _why(why, identity))
                else:
                    clause = ("evidence dropped by the name check", "%s pointed to them, but %s"
                              % (EVIDENCE.get(method, "evidence").lower(), _why(why, identity)))
            elif reason == "wsdc_record_same_slot":
                m = re.match(r"^WSDC: .*, (\w+) (\S+)$", detail)
                role, place = (m.group(1), m.group(2)) if m else ("", "")
                clause = ("an unmatched WSDC finalist", "WSDC's record of this final has them (%s, %s), unmatched to "
                          "results -- it could be this row"
                          % (role, "an unplaced finalist" if place == "F" else _place_words(place)))
            elif reason == "scraped_row_same_slot":
                m = re.match(r"^page: (.*), (\w+) (\S+)$", detail)
                if m:
                    page_rows.append("The page's '%s' (%s, %s) could be this record."
                                     % (m.group(1), m.group(2), _place_words(m.group(3))))
            elif reason == "loose_end_skipped":
                if detail.startswith("confirmed different people"):
                    continue
                why = re.sub(r" \([^)]*\)$", "", detail)
                why = ("another dancer here could be WSDC's record" if why.startswith("a dancer here with a wscid")
                       else _why(why, identity))
                clause = ("an unmatched pair not merged", "the final's other unmatched name, but not paired: %s" % why)
            elif reason == "outvoted":
                clause = ("outvoted evidence", "%s pointed to them, but most evidence points to %s"
                          % (EVIDENCE.get(detail, detail).lower(), _who(identity)))
            if clause and clause not in by_id.setdefault(w, []):
                by_id[w].append(clause)
    return OrderedDict((w, cs) for w, cs in by_id.items() if cs), page_rows


def _sentence(clauses):
    """Clauses about one dancer, joined by "; ", as one sentence's end."""
    return "; ".join(c for _, c in clauses) + "."


WSDC_ONLY_FLAG = next("bad|" + r[1] for r in FLAG_RULES if r[1].startswith("In WSDC's record"))
_updates = []
PRINTED_FLAG = re.compile(r"^(\w+)\|(The page printed a different WSDC id: (\d+)[^|]*)$")
for rowid, ident, info, rnd, flags in CON.execute(
        "SELECT rowid, identity, row_info, round, flags FROM results WHERE row_info LIKE '%alternatives%'").fetchall():
    new = list(flags or [])
    printed = next((m for m in map(PRINTED_FLAG.match, new) if m), None)
    by_id, page_rows = alternative_lines(ident or "", json.loads(info).get("identity", {}), printed and printed.group(3))
    if not by_id and not page_rows:
        continue
    if page_rows and WSDC_ONLY_FLAG in new:  # into the row's red dot: WSDC's record unmatched to results
        new[new.index(WSDC_ONLY_FLAG)] = "%s|%s.\n%s" % (WSDC_ONLY_FLAG, WSDC_ONLY_FLAG.split("|", 1)[1], "\n".join(page_rows))
    groups = OrderedDict()  # category -> lines, one line per dancer
    for w, clauses in by_id.items():
        clauses = sorted(clauses, key=lambda c: ALT_ORDER.index(c[0]))
        if printed and w == printed.group(3):  # the printed id's own flag says the rest about them, its name check first
            clauses = sorted(clauses, key=lambda c: c[0] != "evidence dropped by the name check")
            new[new.index(printed.group(0))] = "%s|%s|%s; %s" % (printed.group(1), printed.group(2), printed.group(2),
                                                                 _sentence(clauses))
            continue
        groups.setdefault(clauses[0][0], []).append("%s: %s" % (_who(w), _sentence(clauses)))
    for category, ls in groups.items():
        new.append("doubt|%s%s|%s" % (ANOTHER, category, "\n".join(ls)))
    if new != list(flags or []):
        _updates.append((new, rowid))
if _updates:
    CON.execute("CREATE TEMP TABLE flag_updates (flags VARCHAR[], rid BIGINT)")
    CON.executemany("INSERT INTO flag_updates VALUES (?, ?)", _updates)
    CON.execute("UPDATE results SET flags = u.flags FROM flag_updates u WHERE results.rowid = u.rid")
EVENT_FLAGS = dict(CON.execute("SELECT event_edition_id, flatten(LIST(flags)) FROM results WHERE len(flags) > 0 GROUP BY 1").fetchall())


def _prefix_index(items):
    """2-letter word prefix -> items, so typo matching compares against the
    names that share a word start with the query, not all ~48k."""
    idx = {}
    for x in items:
        for w in {w for n in [x["name_lower"]] + x.get("aliases", []) for w in n.split()}:
            idx.setdefault(w[:2], []).append(x)
    return idx


def _names(x):
    return [x["name_lower"]] + x.get("aliases", [])


def _exact(items, q):
    """Every word of `q` in the name -- or in one alias -- in any order."""
    tokens = q.split()
    return [x for x in items if any(all(t in n for t in tokens) for n in _names(x))]


def _fuzzy(index, q, limit):
    """difflib's typo-tolerant matches, closest first, among the names that
    share a word start with the query."""
    cands = {id(x): x for t in q.split() for x in index.get(t[:2], [])}
    scored = []
    for x in cands.values():
        best = 0
        for n in _names(x):
            sm = difflib.SequenceMatcher(None, q, n)
            if sm.real_quick_ratio() >= 0.6 and sm.quick_ratio() >= 0.6:
                best = max(best, sm.ratio())
        if best >= 0.6:
            scored.append((best, x))
    scored.sort(key=lambda t: -t[0])
    return [x for _, x in scored[:limit]]


EVENT_INDEX, DANCER_INDEX = _prefix_index(EVENTS), _prefix_index(DANCERS)


def search(q, limit=8):
    q = q.strip().lower()
    if not q:
        return []
    if q.isdigit():  # a WSDC id
        ds = sorted((d for d in DANCERS if d["id"].startswith(q)), key=lambda d: (len(d["id"]), d["id"]))
        return [("dancer", d) for d in ds[:limit]]
    events, dancers = _exact(EVENTS, q), _exact(DANCERS, q)
    events.sort(key=lambda e: -e["ord"])
    dancers.sort(key=lambda d: (not is_wscid(d["id"]), len(d["name"])))
    if not events and not dancers:  # nothing contains the words: allow for typos
        events, dancers = _fuzzy(EVENT_INDEX, q, limit), _fuzzy(DANCER_INDEX, q, limit)
    return [("event", e) for e in events[:limit]] + [("dancer", d) for d in dancers[:limit]]


def dancer_detail(x, q):
    """A dancer suggestion's detail, and the alias it matched when the query isn't in their name."""
    tokens = q.strip().lower().split()
    if tokens and not all(t in x["name_lower"] for t in tokens):
        hit = next((n for n in x.get("aliases", []) if all(t in n for t in tokens)), None) or next(
            (n for n in x.get("aliases", []) if difflib.SequenceMatcher(None, q.strip().lower(), n).ratio() >= 0.6), None)
        if hit:
            return "%s · also competes as %s" % (x["detail"], hit.title())
    return x["detail"]


@app.route("/api/search")
def api_search():
    out = []
    for kind, x in search(request.args.get("q", "")):
        if kind == "event":
            out.append({"kind": "event", "label": x["name"], "detail": "%s · %s" % (x["date"], x["sources"]),
                        "url": url_for("event", id=x["id"])})
        else:
            out.append({"kind": "dancer", "label": x["name"], "detail": dancer_detail(x, request.args.get("q", "")),
                        "url": url_for("dancer", id=x["id"])})
    return jsonify(out)


@app.route("/go")
def go():
    """The search box submitted without picking a suggestion: take the best match."""
    hits = search(request.args.get("q", ""), limit=1)
    hits.sort(key=lambda h: h[0] != "dancer" if request.args.get("q", "").strip().isdigit() else 0)
    if not hits:
        return render_page(None, body="<p>No event or dancer matches that.</p>")
    kind, x = hits[0]
    return redirect(url_for(kind, id=x["id"]))


# ------------------------------------------------------------------ dancer

DANCER_QUERY = """
    SELECT
        strftime(event_edition_date, '%b %Y') AS date,
        event_edition_id, event_edition_name AS event,
        COALESCE(source, 'wsdc') AS source,
        COALESCE(raw_division, wsdc_division) AS division,
        wsdc_division, round, role, competitor_name,
        COALESCE(callback, place) AS result, callback, points, total_competitors,
        place || ' of ' || total_competitors AS place,
        partner_name, partner_identity, judge_marks, source_url, results.place AS _place, wsdc_place, proam_side,
        event_edition_date AS _date, competition_bucket AS bucket,
        identity, row_info, flags{extra}
    FROM results{join}
    WHERE {where}
"""


def judging_history(ident):
    """The events a dancer judged, newest first, from the scoresheets and the WSDC results forms:
    per event, the rounds the form says they judged, whether chief judge, and the competitions
    whose scoresheets carry their marks (each with its rounds). Plus a summary. ([207])"""
    by_event = OrderedDict()
    scores = {}  # (edition, source, division, round) -> pooled sums
    for eid, source, division, rnd, *sums in CON.execute("""
            SELECT event_edition_id, source, division, round, SUM(pairs), SUM(agreed), SUM(rel_x_pairs),
                   SUM(panel_x_pairs)
            FROM alignment WHERE wscid = ? GROUP BY ALL""", [ident]).fetchall():
        scores[(eid, source, division, rnd)] = sums
    for eid, source, division, wsdc_division, rounds, marks in CON.execute("""
            SELECT event_edition_id, source, division, ANY_VALUE(wsdc_division),
                   LIST(DISTINCT round ORDER BY round), SUM(marks)
            FROM judged WHERE wscid = ?
            GROUP BY ALL""", [ident]).fetchall():
        ev = by_event.setdefault(eid, {"comps": [], "form_rounds": None, "chief": False})
        rounds = sorted(rounds, key=lambda r: -ROUND_ORDER.get(r, 9))
        ev["comps"].append({"source": source, "division": division, "wsdc_division": wsdc_division,
                            "rounds": rounds, "marks": marks,
                            "scores": [(r, alignment_score(*scores[(eid, source, division, r)])
                                        if (eid, source, division, r) in scores else None) for r in rounds]})
    for eid, info in FORM_JUDGING.get(ident, {}).items():
        ev = by_event.setdefault(eid, {"comps": [], "form_rounds": None, "chief": False})
        ev["form_rounds"], ev["chief"] = info.get("rounds"), bool(info.get("chief"))
        ev.setdefault("_name", info.get("name"))
        ev.setdefault("_date", info.get("date"))
    out = []
    for eid, ev in by_event.items():
        known = EVENTS_BY_ID.get(eid)
        date = (datetime.date.fromordinal(known["ord"]) if known and known["ord"] else ev.get("_date"))
        ev["comps"].sort(key=lambda c: (LEVEL_ORDER.get(c["wsdc_division"], 99), c["division"] or ""))
        # the WSDC divisions judged, ladder order, as pills; competitions outside them counted
        ev["divisions"] = sorted({c["wsdc_division"] for c in ev["comps"] if c["wsdc_division"]},
                                 key=lambda d: (LEVEL_ORDER.get(d, 99), d))
        ev["other_comps"] = len({c["division"] for c in ev["comps"] if not c["wsdc_division"]})
        mine = [v for k, v in scores.items() if k[0] == eid]
        ev["alignment"] = alignment_score(*[sum(v[i] for v in mine) for i in range(4)]) if mine else None
        ev["scored_rounds"] = len(mine)
        out.append(dict(ev, event_edition_id=eid, event=(known or {}).get("name") or ev.get("_name") or eid,
                        _date=date, date=date.strftime("%b %Y") if date else "", linked=bool(known)))
    out.sort(key=lambda e: -(e["_date"].toordinal() if e["_date"] else 0))
    dates = [e["_date"] for e in out if e["_date"]]
    summary = {"events": len(out), "chief": sum(1 for e in out if e["chief"]),
               "competitions": sum(len(e["comps"]) for e in out),
               "alignment": alignment_score(*[sum(v[i] for v in scores.values()) for i in range(4)])
                            if scores else None,
               "scored_rounds": len(scores),
               "timeframe": "%s – %s" % (_month(min(dates)), _month(max(dates))) if dates else ""}
    return out, summary


@app.route("/dancer")
def dancer():
    ident = request.args.get("id", "").strip()
    rows = dancer_rows(DANCER_QUERY.format(extra="", join="", where="identity = ?"), ident)
    possible = dancer_rows(DANCER_QUERY.format(
        extra=", a.reasons", join=" JOIN alternatives a ON a.row_id = results.rowid", where="a.alt_id = ?"), ident)
    for r in rows + possible:
        row_info = with_wsdc_place(json.loads(r["row_info"]) if r["row_info"] else {}, r)
        info = row_info.get("identity", {})
        r["_notes"] = row_notes(row_info)
        r["_how"] = "%s, %s" % (info.get("method", ""), info.get("basis", "")) if info else ""
        r["_n_alts"] = len(info.get("alternatives", ()))
    for r in rows + possible:
        try:
            r["_marks"] = json.loads(r["judge_marks"]) if r["judge_marks"] else {}
        except ValueError:
            r["_marks"] = {}
    entries = competition_entries(rows)
    possible_entries = competition_entries(possible, extra_key=lambda r: r["identity"])
    listed = list_entries(ident)
    history = sorted(entries + listed, key=lambda e: -(e["_date"].toordinal() if e["_date"] else 0))  # stable
    restripe(history)
    d = DANCERS_BY_ID.get(ident)
    # the other names they go by (a maiden or married name, [135]/[168], or another spelling), with
    # the years and events their results rows use each
    used = {n: (e, y0, y1) for n, e, y0, y1 in CON.execute("""
        SELECT lower(competitor_name), COUNT(DISTINCT event_edition_id), min(year(event_edition_date)),
               max(year(event_edition_date))
        FROM results WHERE identity = ? GROUP BY 1""", [ident]).fetchall()}
    aliases = [{"alias": a.title() if a in (a.lower(), a.upper()) else a, "n_events": used.get(a.lower(), (0,))[0],
                "first_year": used.get(a.lower(), (0, None))[1], "last_year": used.get(a.lower(), (0, None, None))[2]}
               for a in (d["other_names"] if d else [])]
    names = CON.execute("""SELECT competitor_name, COUNT(*) FROM results WHERE identity = ?
                           GROUP BY 1 ORDER BY 2 DESC""", [ident]).fetchall()
    judging, judging_summary = judging_history(ident) if is_wscid(ident) else ([], None)
    summary = dancer_summary(rows, entries, listed)
    home = dancer_home(ident, d, entries + listed)
    subregions = subregion_counts(entries + listed)
    if judging:
        summary["stats"].append(("Events judged", judging_summary["events"]))
    return render_page((d["name"] if d else ident), DANCER_BODY, ident=ident, dancer=d, rows=rows, names=names,
                       judging=judging, judging_summary=judging_summary,
                       entries=entries, listed=listed, history=history,
                       possible=possible, possible_entries=possible_entries,
                       summary=summary, is_wscid=is_wscid,
                       aliases=aliases, candidates=ambiguous_candidates(ident), home=home, subregions=subregions)


# WSDC's point-ladder levels: short label and colour (chart lines, chips)
LEVELS = [("Newcomer", "NEW", "#c0623a"), ("Novice", "NOV", "#e86fa3"), ("Intermediate", "INT", "#9a7bf2"),
          ("Advanced", "ADV", "#3fb96b"), ("All-Stars", "ALS", "#3d8bfd"), ("Champions", "CHMP", "#e0a526")]
LEVEL = {name: (abbr, colour) for name, abbr, colour in LEVELS}
# WSDC's other divisions, for their pills
DIVISION_COLOUR = dict({name: colour for name, _, colour in LEVELS},
                       Masters="#0e9f9a", Sophisticated="#b07d3a", Juniors="#5b8def", Invitational="#c2577a",
                       Professional="#6b7a90", Teacher="#6b7a90")


def division_pill(name):
    """A WSDC division as a coloured pill (the chart's level colours)."""
    from markupsafe import Markup, escape
    if not name:
        return ""
    return Markup('<span class="chip" style="--c: %s">%s</span>') % (DIVISION_COLOUR.get(name, "#8b93a7"), escape(name))


ALIGN_STEPS = (0.02, 0.05, 0.10, 0.15)  # |relative| bin edges: neutral below 0.02, darkest at 0.15+


def pts(rel):
    """A relative alignment (a share, e.g. 0.049) in percentage points: "+4.9 pts", "−4.9 pts", "+0.0 pts"."""
    v = round(100 * rel, 1)
    return "%s%.1f pts" % ("−" if v < 0 else "+", abs(v))


def alignment_chip(score, label=""):
    """Agreement with the panel as "label 75% (+4.9 pts)", shaded by the relative part: blue above the
    other judges, orange below, grey about level ([210])."""
    from markupsafe import Markup, escape
    if not score:
        return Markup('<span class="align-none">%s</span>') % label if label else ""
    raw, rel = score["raw"], score["rel"]
    step = sum(abs(rel) >= s for s in ALIGN_STEPS)
    cls = "al-0" if step == 0 else ("al-p%d" if rel > 0 else "al-n%d") % step
    raw_s = "%.0f%%" % (100 * raw)
    rel_s = pts(rel)
    tip = ("Ordered %d of %d head-to-head pairs as the other judges' average did (%.1f%%); the other judges "
           "averaged %.1f%%, so %s." % (score["agreed"], score["pairs"], 100 * raw, 100 * score["panel"], pts(rel)))
    return Markup('<span class="align %s" title="%s">%s%s <span class="align-rel">(%s)</span></span>') % (
        cls, tip, Markup('<b>%s</b> ' % escape(label)) if label else "", raw_s, rel_s)


def _month(d):
    return d.strftime("%b '%y") if d else ""


def _nice_max(v):
    for step in (5, 10, 20, 25, 50, 100, 200, 250, 500, 1000):
        if v <= step * 5:
            return step * max(1, -(-v // step)), step
    return v, max(1, v // 5)


def points_chart(series):
    """Inline SVG: cumulative WSDC points per level over time, one line each.
    series: [(level, [(date, cumulative, event, points)])]."""
    from markupsafe import Markup, escape
    pts = [p for _, ps in series for p in ps]
    if not pts:
        return Markup("")
    W, H, L, R, T, B = 1160, 300, 44, 18, 16, 30
    d0, d1 = min(p[0] for p in pts), max(p[0] for p in pts)
    span = max((d1 - d0).days, 1)
    top, step = _nice_max(max(p[1] for p in pts))
    x = lambda d: L + (W - L - R) * ((d - d0).days / span if span else 0.5)
    y = lambda v: T + (H - T - B) * (1 - v / top)
    out = ['<svg class="chart" viewBox="0 0 %d %d" role="img" aria-label="cumulative WSDC points by level">' % (W, H)]
    for v in range(0, top + 1, step):
        out.append('<line class="grid" x1="%d" x2="%d" y1="%.1f" y2="%.1f"/>' % (L, W - R, y(v), y(v)))
        out.append('<text class="axis" x="%d" y="%.1f" text-anchor="end">%d</text>' % (L - 8, y(v) + 4, v))
    years = sorted({p[0].year for p in pts})
    every = max(1, -(-len(years) // 6))
    for yr in years[::every]:
        d = datetime.date(yr, 1, 1)
        if d0 <= d <= d1 or len(years) == 1:
            xd = x(max(d, d0))
            out.append('<text class="axis" x="%.1f" y="%d" text-anchor="middle">%s</text>' % (xd, H - 8, yr))
    for level, ps in series:
        colour = LEVEL.get(level, ("", "#888"))[1]
        if len(ps) > 1:
            out.append('<polyline fill="none" stroke="%s" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round" points="%s"/>'
                       % (colour, " ".join("%.1f,%.1f" % (x(d), y(c)) for d, c, _, _ in ps)))
        for d, c, ev, n in ps:
            out.append('<circle cx="%.1f" cy="%.1f" r="4" fill="var(--surface)" stroke="%s" stroke-width="2.5">'
                       '<title>%s · %s · +%d (total %d)</title></circle>'
                       % (x(d), y(c), colour, escape(_month(d)), escape(ev or ""), n, c))
    out.append("</svg>")
    return Markup("".join(out))


def dancer_summary(rows, entries, listed=()):
    """The header card's numbers: WSDC points by role and level (chart series and
    chips), and counts over every competition entered. Events counts the events
    only a results form's competitor list places them at too ([235])."""
    by_role = {}
    for r in sorted((r for r in rows if r["points"] and r["wsdc_division"] in LEVEL and r["_date"]),
                    key=lambda r: r["_date"]):
        role = r["role"] if r["role"] in ("leader", "follower") else "other"
        lv = by_role.setdefault(role, {})
        total = (lv[r["wsdc_division"]][-1][1] if r["wsdc_division"] in lv else 0) + r["points"]
        lv.setdefault(r["wsdc_division"], []).append((r["_date"], total, r["event"], r["points"]))
    roles = []
    for role, lv in by_role.items():
        series = [(name, lv[name]) for name, _, _ in LEVELS if name in lv]
        roles.append({"role": role, "points": sum(ps[-1][1] for _, ps in series), "chart": points_chart(series),
                      "chips": [(name, LEVEL[name][1], ps[-1][1]) for name, ps in series]})
    roles.sort(key=lambda x: -x["points"])
    dates = [r["_date"] for r in rows if r["_date"]] + [e["_date"] for e in listed if e["_date"]]
    role_rows = Counter(r["role"] for r in rows if r["role"] in ("leader", "follower"))
    main_role = roles[0]["role"] if roles else (role_rows.most_common(1)[0][0] if role_rows else None)
    finals = [e for e in entries if any(x["round"] == "final" for x in e["rows"])]
    place = lambda e: next((x["_place"] or x["wsdc_place"] for x in e["rows"] if x["round"] == "final"), None)
    first = lambda e: (re.match(r"\d+", str(place(e) or "")) or [None])[0]
    return {
        "roles": roles, "main_role": main_role,
        "timeframe": "%s – %s" % (_month(min(dates)), _month(max(dates))) if dates else "",
        "stats": [("Points", sum(x["points"] for x in roles)), ("Competitions", len(entries)), ("Finals", len(finals)),
                  ("Wins", sum(1 for e in finals if first(e) == "1")),
                  ("Podiums", sum(1 for e in finals if first(e) in ("1", "2", "3"))),
                  ("Events", len({e["event_edition_id"] for e in list(entries) + list(listed)}))],
    }


def ambiguous_candidates(ident):
    """The WSDC dancers an ambiguous:<name> could be ([159]): its rows' contested_name
    alternatives, most rows first."""
    if not ident.startswith("ambiguous:"):
        return []
    return [w for w, in CON.execute("""SELECT a.alt_id FROM alternatives a JOIN results r ON r.rowid = a.row_id
        WHERE r.identity = ? AND a.reasons LIKE '%contested name%' GROUP BY 1 ORDER BY COUNT(*) DESC, 1""", [ident]).fetchall()]


def dancer_rows(query, ident):
    """A dancer's rows, newest event first; within one, the competitions in
    the event page's order."""
    res = CON.execute(query, [ident])
    cols = [c[0] for c in res.description]
    rows = [dict(zip(cols, r)) for r in res.fetchall()]
    rows.sort(key=lambda r: (-(r["_date"].toordinal() if r["_date"] else 0), r["event"] or "", r["event_edition_id"],
                             BUCKET_ORDER.get(r["bucket"], 9), LEVEL_ORDER.get(r["wsdc_division"], 99),
                             competition_key(r), r["source"] == "wsdc", DANCED_ORDER.get(r["round"], 9),
                             r["division"] or "", r["role"] or ""))
    return rows


ROUND_ABBR = {"prelim": "P", "quarter": "Q", "semi": "S", "final": "F"}


def competition_entries(rows, extra_key=None):
    """A dancer's rows as one entry per competition entered: the rounds of one
    competition (same event, source, competition_key() and role -- the event
    page's grouping) together, in the order danced. An entry with two rows in
    one round (a Pro-Am pro's several amateurs) splits into one entry per row.
    `extra_key` keeps entries apart further (Possible matches: who the rows are
    assigned to). Rows arrive sorted (dancer_rows)."""
    groups = OrderedDict()
    for r in rows:
        key = (r["event_edition_id"], r["source"], competition_key(r), r["role"], extra_key(r) if extra_key else None)
        groups.setdefault(key, []).append(r)
    entries = []
    for rs in groups.values():
        if len({x["round"] for x in rs}) < len(rs):
            entries += [[x] for x in rs]
        else:
            entries.append(rs)
    out = []
    for rs in entries:
        rs = sorted(rs, key=lambda x: DANCED_ORDER.get(x["round"], 9))
        last = rs[-1]
        final = next((x for x in rs if x["round"] == "final"), None)
        # the whole division's size: WSDC's own count of entrants in the role where the competitions
        # dataset has it ([211]), else its largest scraped round (the first danced, usually) --
        # a final place reads against everyone who entered, "4 of 60", not the final's 15
        info = COMP_INFO.get(competition_key(last))
        role_info = (info or {}).get("roles", {}).get(last["role"]) or {}
        size = role_info.get("entrants") or max([x["total_competitors"] for x in rs if x["total_competitors"]] or [None])
        tier = role_info.get("tier")
        if final:
            place = final["_place"] or final["wsdc_place"] or ""
            result = "%s of %s" % (place, size) if place and size else place
        else:
            result = ("out in %s" % last["round"] if last["callback"] == "N" else
                      "%s in %s" % (last["callback"], last["round"]) if last["callback"] else last["round"] or "")
            if size:
                result += " (of %s)" % size
        pages = []  # (round letters, url), rounds on one page sharing its link
        for x in rs:
            if x["source_url"] and pages and pages[-1][1] == x["source_url"]:
                pages[-1][0].append((x["round"] or "?").capitalize())
            elif x["source_url"]:
                pages.append(([(x["round"] or "?").capitalize()], x["source_url"]))
        divisions = list(OrderedDict.fromkeys(x["division"] for x in rs if x["division"]))
        out.append({
            "rows": rs, "first": rs[0], "_date": rs[0]["_date"], "flags": [f for x in rs for f in (x["flags"] or [])], "event_edition_id": rs[0]["event_edition_id"], "event": rs[0]["event"],
            "date": rs[0]["date"], "source": rs[0]["source"], "role": rs[0]["role"],
            "proam_side": next((x["proam_side"] for x in rs if x.get("proam_side")), None),
            "wsdc_division": next((x["wsdc_division"] for x in rs if x["wsdc_division"]), None),
            "divisions": divisions,
            "name": COMP_NAME.get(competition_key(last)) or (divisions[0] if divisions else ""),
            "rounds": [((x["round"] or "?").capitalize(),
                        (x["_place"] or x["wsdc_place"] or "") if x["round"] == "final" else (x["callback"] or "–"))
                       for x in rs],
            "result": result, "tier": tier, "points": (final or last)["points"],
            "partner": next(((x["partner_identity"], x["partner_name"]) for x in [final or last] if x["partner_name"]), None),
            "pages": [(" · ".join(letters), u) for letters, u in pages],
            "notes": "; ".join(OrderedDict.fromkeys(n for x in rs for n in (x.get("_notes") or "").split("; ") if n)),
            "how": (final or last).get("_how", ""), "n_alts": max(x.get("_n_alts", 0) for x in rs),
            "reasons": "; ".join(OrderedDict.fromkeys(x["reasons"] for x in rs if x.get("reasons"))),
        })
    restripe(out)
    return out


def restripe(entries):
    """Each event's first row shows its date and name; events alternate stripes."""
    prev, stripe = object(), False
    for e in entries:
        e["_first"] = e["event_edition_id"] != prev
        if e["_first"]:
            stripe = not stripe
        e["_stripe"], prev = stripe, e["event_edition_id"]


def list_entries(ident):
    """The events only a results form's competitor list places a dancer at ([235]), newest first,
    as rows for the Competitions table."""
    out = []
    for eid, form_name, match in CON.execute(
            "SELECT event_edition_id, form_name, form_match FROM form_lists WHERE identity = ?", [ident]).fetchall():
        info, ev = EDITION_INFO.get(eid) or {}, EVENTS_BY_ID.get(eid) or {}
        d = info.get("start_date")
        tip = ("On the event's WSDC results form competitor list, as '%s'. Our results for this event don't "
               "include them: knocked out in a round we don't have, or entered only outside the Jack & Jills."
               % form_name)
        if match in NAME_MATCHES:
            tip += " Matched by name: %s." % NAME_MATCHES[match]
        out.append({"listed": True, "event_edition_id": eid, "_date": d,
                    "date": d.strftime("%b %Y") if d else "", "event": ev.get("name") or info.get("event_edition_name") or eid,
                    "tip": tip, "by_name": match in NAME_MATCHES})
    out.sort(key=lambda e: -(e["_date"].toordinal() if e["_date"] else 0))
    return out


DANCER_BODY = """
<section class="profile card">
  <div class="profile-head">
    <div class="avatar {{ 'avatar-' ~ summary.main_role if summary.main_role else '' }}">{{ (summary.main_role or '?')[0]|upper }}</div>
    <div class="profile-id">
      <h1>{{ dancer.name if dancer else ident }}</h1>
      <div class="profile-sub">
        {% if is_wscid(ident) %}<span class="pill">WSDC {{ ident }}</span>{% elif ident.startswith('ambiguous:') %}<span class="pill pill-warn">Ambiguous name</span>{% elif ident.startswith('n:') %}<span class="pill pill-muted">No WSDC id</span>{% endif %}
        {% if summary.timeframe %}<span>{{ summary.timeframe }}</span>{% endif %}
        <span>{{ rows|length }} result{{ '' if rows|length == 1 else 's' }}</span>
        <span class="pill pill-muted"{% if home[1] %} title="{{ home[1] }}"{% endif %}>{{ home[0] }}</span>
      </div>
    </div>
  </div>
  {% if candidates %}<div class="callout">This name belongs to {{ candidates|length }} WSDC dancers, and these results don't say which:
    {% for w in candidates %}{{ dancer_link(w, identity_name(w)) }} <span class="muted">({{ w }})</span>{{ ", " if not loop.last }}{% endfor %}.</div>{% endif %}
  {% if summary.roles %}
  <div class="chart-card">
    {% if summary.roles|length > 1 %}
    <div class="seg" role="tablist">{% for x in summary.roles %}<button type="button" class="seg-btn{{ ' on' if loop.first }}" data-role="{{ x.role }}">{{ x.role|capitalize }} · {{ x.points }} pts</button>{% endfor %}</div>
    {% endif %}
    {% for x in summary.roles %}
    <div class="role-chart" data-role="{{ x.role }}"{% if not loop.first %} hidden{% endif %}>
      <div class="chart-title"><span>Cumulative WSDC points</span>{% if summary.roles|length == 1 %}<span class="muted">{{ x.role|capitalize }}</span>{% endif %}</div>
      {{ x.chart }}
      <div class="chips">{% for name, colour, n in x.chips %}<span class="chip" style="--c: {{ colour }}">{{ name }} <b>{{ n }}</b></span>{% endfor %}</div>
    </div>
    {% endfor %}
  </div>
  {% endif %}
  <div class="stats">{% for label, n in summary.stats %}<div class="stat"><div class="stat-n">{{ n }}</div><div class="stat-l">{{ label }}</div></div>{% endfor %}</div>
  {% if aliases or subregions %}
  <div class="profile-foot">
    {% if subregions %}<div><span class="foot-l">Events by sub-region</span> {% for sub, n, placed in subregions %}<span class="pill pill-muted"{% if not placed %} style="font-style: italic"{% endif %}>{{ sub }} · {{ n }}</span> {% endfor %}</div>{% endif %}
    {% if aliases %}<div><span class="foot-l">Also competes as</span> {% for a in aliases %}<span class="pill pill-muted" title="{{ a.n_events }} event{{ '' if a.n_events == 1 else 's' }} in these results">{{ a.alias }}{% if a.first_year %} · {{ a.first_year }}{% if a.last_year != a.first_year %}–{{ a.last_year }}{% endif %}{% endif %}</span> {% endfor %}</div>{% endif %}
  </div>
  {% endif %}
</section>
<script>
document.querySelectorAll(".seg-btn").forEach(b => b.addEventListener("click", () => {
  document.querySelectorAll(".seg-btn").forEach(x => x.classList.toggle("on", x === b));
  document.querySelectorAll(".role-chart").forEach(c => c.hidden = c.dataset.role !== b.dataset.role);
}));
</script>
<h2 class="section-title">Competitions</h2>
{% macro comp_link(e, who=None) %}<a href="{{ url_for('competition', event=e.event_edition_id, source=e.source, division=e.divisions, dancer=who or ident) }}">{{ e.name }}</a>{% endmacro %}
{% macro source_links(e) %}<div class="src"><span class="muted">{{ e.source }}</span>{% for letters, u in e.pages %}<a class="btn btn-sm" href="{{ u }}" target="_blank" rel="noopener" title="{{ u }}">{{ letters }} &#8599;</a>{% endfor %}</div>{% endmacro %}
{% if history %}
{% set any_pts = entries|selectattr('points', 'ne', none)|list %}
<p class="meta">{{ entries|length }} competition{{ '' if entries|length == 1 else 's' }}{% if listed %} &middot; {{ listed|length }} more event{{ '' if listed|length == 1 else 's' }} from results-form competitor lists{% endif %}</p>
<table>
  <tr><th>Date</th><th>Event</th><th>Competition Name</th><th>WSDC Competition</th><th>Role</th><th>Rounds</th><th>Result</th>
      {% if any_pts %}<th>Points</th>{% endif %}<th>Partner</th><th>Source</th></tr>
  {% for e in history %}
  {% if e.listed %}
  <tr class="{{ 'stripe' if e._stripe else '' }}">
    <td class="nowrap">{{ e.date if e._first else "" }}</td>
    <td class="wrapcol">{% if e._first %}<a href="{{ url_for('event', id=e.event_edition_id) }}">{{ e.event }}</a>{% endif %}</td>
    <td colspan="{{ 7 if any_pts else 6 }}" class="muted" title="{{ e.tip }}">On the competitor list &middot; no placement recorded{% if e.by_name %} &middot; matched by name{% endif %}</td>
    <td><div class="src"><span class="muted">results form</span></div></td>
  </tr>
  {% else %}
  <tr class="{{ 'stripe' if e._stripe else '' }}">
    <td class="nowrap">{{ e.date if e._first else "" }}</td>
    <td class="wrapcol">{% if e._first %}<a href="{{ url_for('event', id=e.event_edition_id) }}">{{ e.event }}</a>{% endif %}</td>
    <td class="wrapcol">{{ flag_dot(e.flags, scratches=True) }}{{ comp_link(e) }}</td>
    <td class="nowrap">{{ division_pill(e.wsdc_division) }}{% if e.tier %} {{ tier_pill(e.tier) }}{% endif %}</td><td>{{ role_tag(e.role, e.proam_side) }}</td>
    <td class="rounds">{% for label, v in e.rounds %}<div><span class="muted">{{ label }}:</span> {{ v }}</div>{% endfor %}</td><td class="nowrap">{{ e.result }}</td>
    {% if any_pts %}<td class="num">{{ e.points if e.points is not none else "" }}</td>{% endif %}
    <td>{% if e.partner %}{{ dancer_link(e.partner[0], e.partner[1]) }}{% endif %}</td>
    <td>{{ source_links(e) }}</td>
  </tr>
  {% endif %}
  {% endfor %}
</table>
{% endif %}
{% if possible_entries %}
<h3>Possible matches <small class="meta">&middot; {{ possible_entries|length }} competition{{ '' if possible_entries|length == 1 else 's' }} ({{ possible|length }} row{{ '' if possible|length == 1 else 's' }}) assigned to someone else (or unresolved) whose evidence also points here</small></h3>
<table>
  <tr><th>Date</th><th>Event</th><th>Competition</th><th>Role</th><th>Rounds</th><th>Result</th>
      <th>Recorded as</th><th>Assigned to</th><th>Why it might be {{ dancer.name if dancer else ident }}</th><th>Source</th></tr>
  {% for e in possible_entries %}
  <tr>
    <td>{{ e.date }}</td>
    <td><a href="{{ url_for('event', id=e.event_edition_id) }}">{{ e.event }}</a></td>
    <td class="wrapcol">{{ flag_dot(e.flags, scratches=True) }}{{ comp_link(e, e.first.identity) }}{% if e.wsdc_division %} {{ division_pill(e.wsdc_division) }}{% endif %}{% if e.tier %} {{ tier_pill(e.tier) }}{% endif %}</td>
    <td>{{ role_tag(e.role, e.proam_side) }}</td><td class="rounds">{% for label, v in e.rounds %}<div><span class="muted">{{ label }}:</span> {{ v }}</div>{% endfor %}</td><td class="nowrap">{{ e.result }}</td>
    <td>{{ e.first.competitor_name or "" }}</td>
    <td>{{ dancer_link(e.first.identity, identity_name(e.first.identity)) }}</td>
    <td class="notes">{{ e.reasons }}</td>
    <td>{{ source_links(e) }}</td>
  </tr>
  {% endfor %}
</table>
{% endif %}
{% if judging %}
<h2 class="section-title" id="judging">Judging</h2>
<p class="meta">{{ judging_summary.events }} event{{ '' if judging_summary.events == 1 else 's' }}{% if judging_summary.timeframe %} &middot; {{ judging_summary.timeframe }}{% endif %}{% if judging_summary.chief %} &middot; chief judge at {{ judging_summary.chief }}{% endif %}{% if judging_summary.competitions %} &middot; marks on {{ judging_summary.competitions }} competition scoresheet{{ '' if judging_summary.competitions == 1 else 's' }}{% endif %}
  {% if judging_summary.alignment %}<br>Alignment with the panel {{ alignment_chip(judging_summary.alignment) }} over {{ judging_summary.scored_rounds }} round{{ '' if judging_summary.scored_rounds == 1 else 's' }}{% endif %}</p>
{% set any_alignment = judging|selectattr('alignment')|list %}
{% if any_alignment %}<p class="meta align-key">Alignment: the share of pairs of competitors this judge put in the same order as the other judges' average: 50% is a coin toss, 100% complete agreement. In brackets, the difference from the other judges' own alignment in the same rounds, in percentage points (1 pt = 1 pair in 100):
  {{ alignment_chip({'raw': 0.80, 'rel': 0.10, 'panel': 0.70, 'pairs': 10, 'agreed': 8}, 'above') }}
  {{ alignment_chip({'raw': 0.70, 'rel': 0, 'panel': 0.70, 'pairs': 10, 'agreed': 7}, 'level') }}
  {{ alignment_chip({'raw': 0.60, 'rel': -0.10, 'panel': 0.70, 'pairs': 10, 'agreed': 6}, 'below') }}.
  This measures agreement with colleagues, not correctness.</p>{% endif %}
<table>
  <tr><th>Date</th><th>Event</th><th>Role</th><th>Competitions scored</th>{% if any_alignment %}<th>Alignment</th>{% endif %}</tr>
  {% for e in judging %}
  <tr>
    <td class="nowrap">{{ e.date }}</td>
    <td class="wrapcol">{% if e.linked %}<a href="{{ url_for('event', id=e.event_edition_id) }}">{{ e.event }}</a>{% else %}{{ e.event }}{% endif %}</td>
    <td class="nowrap">{% if e.chief %}<span class="pill">Chief judge</span>{% else %}Judge{% endif %}</td>
    <td class="judged">{% if e.comps %}
      <details class="judged-list"><summary>{{ e.comps|length }} scoresheet{{ '' if e.comps|length == 1 else 's' }}</summary>
      {% for c in e.comps %}<div><a href="{{ url_for('competition', event=e.event_edition_id, source=c.source, division=c.division) }}">{{ c.division }}</a>
        {% for r, s in c.scores %}{{ alignment_chip(s, r[0]|upper) }} {% endfor %}</div>{% endfor %}</details>{% endif %}</td>
    {% if any_alignment %}<td class="nowrap">{{ alignment_chip(e.alignment) }}</td>{% endif %}
  </tr>
  {% endfor %}
</table>

{% endif %}
"""

# ------------------------------------------------------------------- event

COMPETITIONS = """
    WITH r AS (
        SELECT *, COALESCE(source, 'wsdc') AS src, COALESCE(raw_division, wsdc_division) AS division
        FROM results WHERE event_edition_id = ?
    )
    SELECT
        r.src AS source,
        r.division,
        ANY_VALUE(wsdc_division) AS wsdc_division,
        ANY_VALUE(competition_bucket) AS bucket,
        LIST(DISTINCT round) AS rounds,
        MIN(source_url) AS source_url,
        COUNT(*) AS rows,
        COUNT(judge_marks) AS rows_with_marks,
        COUNT(*) FILTER (WHERE identity LIKE 'n:%' OR identity LIKE 'ambiguous:%') AS unresolved,
        COUNT(*) FILTER (WHERE identity = 'redacted') AS hidden,
        flatten(LIST(flags)) AS flags
    FROM r
    GROUP BY r.src, r.division
"""

BUCKET_ORDER = {"wsdc_pointed_leveled": 0, "wsdc_pointed_other": 1, "wsdc_event_other": 2, "non_wsdc_event": 3}
DANCED_ORDER = {"prelim": 0, "quarter": 1, "semi": 2, "final": 3}
LEVEL_ORDER = {lvl: i for i, lvl in enumerate(["Newcomer", "Novice", "Intermediate", "Advanced", "All-Stars", "Champions"])}
# which competition each scraped division belongs to, and its name: the pipeline's competitions
# dataset (DECISIONS.md [211]), which joins the divisions a source publishes each round (or role) of
# one competition under (eepro: "Jack & Jill Leader Novice Prelims" ... "Jack & Jill Novice Finals")
COMP_OF, WSDC_COMP, COMP_NAME = {}, {}, {}  # (edition, source, division) / (edition, wsdc division) -> id; id -> name
COMPETITIONS_PATH = find_data("competitions")
if COMPETITIONS_PATH:
    for cid, eid_, source_, divisions_, wsdc_division_, pointed_, name_ in duckdb.sql("""
            SELECT DISTINCT competition_id, event_edition_id, source, source_divisions, wsdc_division, wsdc_pointed,
                   competition
            FROM %s""" % read_sql(COMPETITIONS_PATH)).fetchall():
        COMP_NAME[cid] = name_
        for d in divisions_ or []:
            COMP_OF[(eid_, source_, d)] = cid
        if pointed_ and wsdc_division_:
            WSDC_COMP[(eid_, wsdc_division_)] = cid
else:
    print("  (no competitions found -- each scraped division shows as its own competition)")
# each competition's numbers by role (entrants, finalists, tier, points, rounds; how each was settled), from
# the competitions dataset ([211]): WSDC's own counts where it has them
COMP_INFO, COMPS_BY_EDITION = {}, {}  # competition id -> {...}; edition -> [competition ids]
if COMPETITIONS_PATH:
    res = duckdb.sql("SELECT * FROM %s" % read_sql(COMPETITIONS_PATH))
    _cols = res.columns
    for _r in res.fetchall():
        _r = dict(zip(_cols, _r))
        info = COMP_INFO.get(_r["competition_id"])
        if info is None:
            info = COMP_INFO[_r["competition_id"]] = {
                "id": _r["competition_id"], "edition": _r["event_edition_id"], "name": _r["competition"],
                "wsdc_division": _r["wsdc_division"], "type": _r["competition_type"], "bucket": _r["competition_bucket"],
                "pointed": _r["wsdc_pointed"], "source": _r["source"], "rounds": list(_r["rounds"] or []), "roles": {}}
            COMPS_BY_EDITION.setdefault(_r["event_edition_id"], []).append(_r["competition_id"])
        try:
            how = json.loads(_r["row_info"] or "{}")
        except ValueError:
            how = {}
        info["roles"][_r["role"]] = {"entrants": _r["entrants"], "finalists": _r["finalists"], "tier": _r["tier"],
                                     "points": _r["points_total"], "how": how}
        if str(how.get("rounds", {}).get("source", "")).startswith("results_form"):
            info["rounds_from_form"] = True


def competition_key(c, eid=None):
    """The competition a division (or a row) belongs to: its competition_id from the competitions
    dataset -- WSDC's own records go with their division's -- else, without it, the division itself."""
    eid = eid or c.get("event_edition_id")
    if c["source"] in (None, "wsdc"):
        return WSDC_COMP.get((eid, c["wsdc_division"])) or "wsdc|%s" % (c["wsdc_division"] or c["division"] or "")
    return COMP_OF.get((eid, c["source"], c["division"])) or "%s|%s" % (c["source"], c["division"] or "")


def order_competitions(comps):
    """By bucket, then level (newcomer -> champions) or name, then each
    competition's rounds in the order they're danced, WSDC's record last."""
    for c in comps:
        c["rounds"] = sorted((x for x in c["rounds"] if x), key=lambda x: DANCED_ORDER.get(x, 9))
    comps.sort(key=lambda c: (BUCKET_ORDER.get(c["bucket"], 9), LEVEL_ORDER.get(c["wsdc_division"], 99),
                              c["division"] or "", c["_key"], c["source"] == "wsdc",
                              min([DANCED_ORDER.get(x, 9) for x in c["rounds"]] or [9])))
    stripe, prev = True, object()
    for c in comps:
        if (c["bucket"], c["_key"]) != prev:
            stripe, prev = not stripe, (c["bucket"], c["_key"])
        c["_stripe"] = stripe
    return comps


def competition_groups(eid):
    """The event's competitions, as the competitions dataset groups its divisions. WSDC's unmatched
    records ride on their scraped final's competition."""
    res = CON.execute(COMPETITIONS, [eid])
    cols = [c[0] for c in res.description]
    divs = [dict(zip(cols, r)) for r in res.fetchall()]
    homes = wsdc_homes(eid)
    wsdc_only, wsdc_only_flags = {}, {}
    for d in [d for d in divs if d["source"] == "wsdc" and d["wsdc_division"] in homes]:
        wsdc_only[homes[d["wsdc_division"]]] = d["rows"]
        wsdc_only_flags[homes[d["wsdc_division"]]] = d["flags"]
        divs.remove(d)
    groups = OrderedDict()
    for d in sorted(divs, key=lambda d: (d["source"], min([DANCED_ORDER.get(x, 9) for x in d["rounds"]] or [9]),
                                         d["division"] or "")):
        key = competition_key(d, eid)
        g = groups.setdefault((d["source"], key), {"source": d["source"], "_key": key, "parts": [],
                                                   "wsdc_division": d["wsdc_division"], "bucket": d["bucket"]})
        g["parts"].append(d)
        g["wsdc_division"] = g["wsdc_division"] or d["wsdc_division"]
    groups = list(groups.values())
    for g in groups:
        parts = g["parts"]
        g["divisions"] = [p["division"] for p in parts]
        g["rounds"] = sorted({x for p in parts for x in p["rounds"]}, key=lambda x: DANCED_ORDER.get(x, 9))
        last = max(parts, key=lambda p: max([DANCED_ORDER.get(x, 9) for x in p["rounds"]] or [0]))
        g["division"] = COMP_NAME.get(g["_key"]) or last["division"]
        g["source_url"] = last["source_url"] or next((p["source_url"] for p in parts if p["source_url"]), None)
        for k in ("rows", "rows_with_marks", "unresolved", "hidden"):
            g[k] = sum(p[k] or 0 for p in parts)
        g["wsdc_only"] = sum(wsdc_only.get((g["source"], p["division"]), 0) for p in parts)
        g["flags"] = [f for p in parts for f in (p["flags"] or []) + (wsdc_only_flags.get((g["source"], p["division"])) or [])]
    return groups


def edition_dates(e):
    """"12–15 Mar 2026", "28 Feb – 2 Mar 2026", or "March 2026" where only the month is known."""
    d0, d1 = e.get("start_date"), e.get("end_date")
    if not d0:
        return ""
    if e.get("date_precision") != "day":
        return d0.strftime("%B %Y")
    if not d1 or d1 == d0:
        return "%d %s" % (d0.day, d0.strftime("%b %Y"))
    if (d0.year, d0.month) == (d1.year, d1.month):
        return "%d–%d %s" % (d0.day, d1.day, d1.strftime("%b %Y"))
    if d0.year == d1.year:
        return "%d %s – %d %s" % (d0.day, d0.strftime("%b"), d1.day, d1.strftime("%b %Y"))
    return "%d %s – %d %s" % (d0.day, d0.strftime("%b %Y"), d1.day, d1.strftime("%b %Y"))


def edition_header(eid):
    """Where and when an edition ran, from event_editions ([194]-[202]): dates, place, venue, hotel,
    website, a map link, and its series. None without the Event Editions dataset."""
    e = EDITION_INFO.get(eid)
    if not e:
        return None
    place = ", ".join(x for x in (e.get("city"), e.get("state_province"), e.get("country")) if x)
    lat, lon = e.get("latitude"), e.get("longitude")
    series = e.get("event_series_id")
    region, subregion, how = edition_region(eid)
    return {"dates": edition_dates(e), "place": place, "region": region, "subregion": subregion, "subregion_how": how, "venue": e.get("venue_name"),
            "venue_address": e.get("venue_address"), "hotel": e.get("accommodation_hotel"), "url": e.get("url"),
            "map": ("https://www.openstreetmap.org/?mlat=%.5f&mlon=%.5f#map=%d/%.5f/%.5f"
                    % (lat, lon, 15 if e.get("coordinates_precision") == "venue" else 11, lat, lon)) if lat and lon else None,
            "map_precision": e.get("coordinates_precision"),
            "series": series if series and len(SERIES.get(series, ())) > 1 else None,
            "series_name": e.get("event_series_name"), "status": e.get("edition_status")}


# WCS regions and sub-regions ([219]/[221]): an edition's, from event_editions (region, subregion, and how
# the sub-region was decided in row_info.subregion.source); a dancer's home, from dancers
REGION_ORDER = ["North America", "Europe", "Asia-Pacific", "Russia"]
SUBREGION_HOW = {
    "map": "Sub-region from the clustering of events by their shared dancers (2022-2026)",
    "vote": "Sub-region from where this edition's entrants competed in the 24 months before it",
    "previous_edition": "Sub-region as its previous edition, held in the same place",
    "place": "Sub-region from where it was held (too few entrants to go on)",
    "series": "Sub-region as the event's other editions (too few entrants to go on)",
}


def edition_region(eid):
    """(region, sub-region, how it was decided) for an edition; Nones outside WSDC."""
    e = EDITION_INFO.get(eid) or {}
    try:
        how = (json.loads(e["row_info"]) if e.get("row_info") else {}).get("subregion", {}).get("source")
    except ValueError:
        how = None
    return e.get("region"), e.get("subregion"), SUBREGION_HOW.get(how, "")


def dancer_home(ident, d, entries):
    """The profile's home pill: (text, tooltip, known). Home is where most of their entries were in their
    latest two years of competing; without one, why not."""
    if d and d.get("home_subregion"):
        return ("Home: %s · %s" % (d["home_subregion"], d["home_region"]),
                "Where most of their entries were in their latest two years of competing", True)
    if ident.startswith("ambiguous:"):
        why = "several dancers share this name"
    elif not entries:
        why = "no competition entries"
    elif not any(edition_region(e["event_edition_id"])[1] for e in entries):
        why = ("only events outside WSDC, which have no region"
               if not any((EDITION_INFO.get(e["event_edition_id"]) or {}).get("wsdc_event_id") for e in entries)
               else "only events without a sub-region")
    else:
        why = "not enough dated entries at WSDC events"
    return "Home: unknown (%s)" % why, "", False


def subregion_counts(entries):
    """[(label, events, placed)] for the sub-regions a dancer entered, most first; then WSDC events
    without one (a few unplaced series) and events outside WSDC."""
    by = Counter()
    for eid in {e["event_edition_id"] for e in entries}:
        sub = edition_region(eid)[1]
        by[sub or ("no sub-region" if (EDITION_INFO.get(eid) or {}).get("wsdc_event_id") else "outside WSDC")] += 1
    unplaced = ("no sub-region", "outside WSDC")
    return sorted(((k, n, k not in unplaced) for k, n in by.items()),
                  key=lambda x: (not x[2], unplaced.index(x[0]) if not x[2] else 0, -x[1], x[0]))


# tiers: yellow (Tier 1, smallest) to deep red (Tier 6), as in Analysis/Colour Guidelines.md
TIER_COLOUR = {1: "#c9b425", 2: "#32b36e", 3: "#029791", 4: "#0d76ad", 5: "#693cab", 6: "#8a0314"}


def tier_pill(tier):
    """A tier as a coloured pill ("T4"), in the committee's tier colours."""
    from markupsafe import Markup
    if not tier:
        return ""
    return Markup('<span class="chip tier-chip" style="--c: %s">Tier %d</span>') % (
        TIER_COLOUR.get(tier, "#8b93a7"), tier)


def entrants_tiers(st):
    """A competition's entrants with their tiers, for its own page: "18 leaders Tier 2, 24 followers Tier 3" where
    the roles' tiers differ, "11 leaders and 11 followers Tier 2" where they agree, "12 couples Tier 1"."""
    from markupsafe import Markup
    lead, follow = st["lead_tier"], st["follow_tier"]
    if not st["couples"] and st["lead"] is not None and st["follow"] is not None:
        if lead and follow and lead != follow:
            return Markup("%s leaders %s, %s followers %s") % (st["lead"], tier_pill(lead), st["follow"], tier_pill(follow))
        return Markup("%s leaders and %s followers %s") % (st["lead"], st["follow"], tier_pill(lead or follow))
    return Markup("%s %s") % (st["entrants"], tier_pill(lead or follow))


def tier_cell(st):
    """A competition's tier: one pill where the roles agree (or for a couples contest), else leaders then followers
    ("Tier 2 / Tier 3"); "" without a tier."""
    from markupsafe import Markup
    if not st:
        return ""
    lead, follow = st["lead_tier"], st["follow_tier"]
    if st["couples"] or lead == follow or not (lead and follow):
        return tier_pill(lead or follow)
    return Markup('<span title="leaders">%s</span> <span class="muted">/</span> <span title="followers">%s</span>') % (
        tier_pill(lead), tier_pill(follow))


def _pair(lead, follow, fmt="%s"):
    """A per-role pair as one text: "43 / 54", or one value where the roles agree or only one is known."""
    vals = [v for v in (lead, follow) if v is not None]
    if not vals:
        return ""
    if len(vals) == 1 or lead == follow:
        return fmt % vals[0]
    return "%s / %s" % (fmt % lead, fmt % follow)


def comp_summary(cid):
    """A competition's numbers for display, from the competitions dataset: entrants and tiers by role,
    finals couples, points, the rounds held, whether the counts are WSDC's own, and where our scrape
    disagrees with them. None if the dataset doesn't have it."""
    info = COMP_INFO.get(cid)
    if not info:
        return None
    roles = info["roles"]
    lead, follow = roles.get("leader", {}), roles.get("follower", {})
    one = roles.get(None) or roles.get("switch") or {}
    couples = info["type"] in ("Strictly", "Routine / Classic / Showcase") or (
        lead.get("entrants") is not None and lead.get("entrants") == follow.get("entrants")
        and info["type"] != "Jack & Jill")
    wsdc_count = any(r["how"].get("entrants", {}).get("source") in ("wsdc_backup", "results_form") for r in roles.values())
    differs = []
    for role, r in sorted(roles.items(), key=lambda kv: kv[0] or ""):
        scraped = r["how"].get("entrants", {}).get("scraped")
        src = r["how"].get("entrants", {}).get("source")
        if scraped is not None and src in ("wsdc_backup", "results_form") and r["entrants"]:
            if abs(scraped - r["entrants"]) > max(2, 0.1 * r["entrants"]):
                differs.append("%ss: the page's largest round has %d, WSDC counted %d" % (role, scraped, r["entrants"]))
    finals = max([r["finalists"] for r in roles.values() if r.get("finalists")] or [None])
    if couples:
        entrants = "%s couples" % (lead.get("entrants") or follow.get("entrants") or one.get("entrants")) \
            if (lead.get("entrants") or follow.get("entrants") or one.get("entrants")) else ""
    else:
        entrants = _pair(lead.get("entrants"), follow.get("entrants")) or (str(one["entrants"]) if one.get("entrants") else "")
    return {"entrants": entrants, "lead": lead.get("entrants"), "follow": follow.get("entrants"),
            "lead_tier": lead.get("tier"), "follow_tier": follow.get("tier"), "couples": couples,
            "tier": _pair(lead.get("tier"), follow.get("tier"), "T%s"), "finals": finals,
            "points": sum(r["points"] or 0 for r in roles.values()) or None, "rounds": info["rounds"],
            "rounds_from_form": info.get("rounds_from_form", False), "wsdc_count": wsdc_count, "differs": differs,
            "pointed": info["pointed"], "name": info["name"], "wsdc_division": info["wsdc_division"],
            "bucket": info["bucket"], "id": cid}


def wsdc_homes(eid):
    """wsdc_division -> (source, division) of the scraped final page at this
    event that WSDC's unmatched records for that division are shown on: the
    scraped final with the most rows."""
    homes = {}
    for wsdc_division, source, division, _ in CON.execute("""
        SELECT wsdc_division, source, raw_division, COUNT(*) FROM results
        WHERE event_edition_id = ? AND round = 'final' AND source IS NOT NULL AND wsdc_division IS NOT NULL
          AND raw_division IS NOT NULL
        GROUP BY ALL ORDER BY 4 DESC, 2, 3""", [eid]).fetchall():
        homes.setdefault(wsdc_division, (source, division))
    return homes


LADDER_NAMES = [name for name, _, _ in LEVELS]
STATUS_LABEL = {"occurred": "", "cancelled": "cancelled", "hiatus": "on hiatus", "scheduled": "scheduled",
                "no_results": "no results published", "unconfirmed": "unconfirmed"}


def series_chart(rows):
    """Inline SVG: WSDC entries per ladder division at each edition, one line per division, each line's
    last value labelled at its end. rows: [{"date", "entries": {division: n}}], oldest first."""
    from markupsafe import Markup, escape
    pts = [(r["date"], d, n) for r in rows for d, n in r["entries"].items() if n]
    if len({p[0] for p in pts}) < 2:
        return Markup("")
    W, H, L, R, T, B = 1160, 300, 44, 130, 16, 30
    d0, d1 = min(p[0] for p in pts), max(p[0] for p in pts)
    span = max((d1 - d0).days, 1)
    top, step = _nice_max(max(p[2] for p in pts))
    x = lambda d: L + (W - L - R) * (d - d0).days / span
    y = lambda v: T + (H - T - B) * (1 - v / top)
    out = ['<svg class="chart" viewBox="0 0 %d %d" role="img" aria-label="entries per division by edition">' % (W, H)]
    for v in range(0, top + 1, step):
        out.append('<line class="grid" x1="%d" x2="%d" y1="%.1f" y2="%.1f"/>' % (L, W - R, y(v), y(v)))
        out.append('<text class="axis" x="%d" y="%.1f" text-anchor="end">%d</text>' % (L - 8, y(v) + 4, v))
    # each edition's year under its own point (an October edition sits under its own year, not the next)
    dates = sorted({p[0] for p in pts})
    every = max(1, -(-len(dates) // 12))
    for d in dates[::every]:
        out.append('<text class="axis" x="%.1f" y="%d" text-anchor="middle">%s</text>' % (x(d), H - 8, d.year))
    ends = []
    for level in LADDER_NAMES:
        ps = [(r["date"], r["entries"][level]) for r in rows if r["entries"].get(level)]
        if not ps:
            continue
        colour = LEVEL[level][1]
        if len(ps) > 1:
            out.append('<polyline fill="none" stroke="%s" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round" points="%s"/>'
                       % (colour, " ".join("%.1f,%.1f" % (x(d), y(n)) for d, n in ps)))
        for d, n in ps:
            out.append('<circle cx="%.1f" cy="%.1f" r="3.5" fill="var(--surface)" stroke="%s" stroke-width="2.5">'
                       '<title>%s · %s · %d entries</title></circle>' % (x(d), y(n), colour, escape(level), escape(_month(d)), n))
        ends.append([y(ps[-1][1]), x(ps[-1][0]), level, ps[-1][1]])
    # end labels, nudged apart where lines end close together
    ends.sort()
    for i in range(1, len(ends)):
        ends[i][0] = max(ends[i][0], ends[i - 1][0] + 14)
    for yy, xx, level, n in ends:
        out.append('<text class="axis end-label" x="%.1f" y="%.1f">%s %d</text>' % (xx + 8, yy + 4, escape(level), n))
    out.append("</svg>")
    return Markup("".join(out))


@app.route("/series")
def series():
    """An event across its editions (event_editions' series, [194]): where and when each ran, what
    happened to it, and how big its WSDC divisions were (WSDC's own counts, competitions [211])."""
    sid = request.args.get("id", "").strip()
    eds = sorted(SERIES.get(sid, []), key=lambda e: e.get("start_date") or datetime.date.min)
    if not eds:
        return render_page(None, body="<p>No event series %s.</p>" % sid)
    rows = []
    for e in eds:
        eid = e["event_edition_id"]
        entries = {}
        for cid in COMPS_BY_EDITION.get(eid, []):
            info = COMP_INFO[cid]
            if info["pointed"] and info["wsdc_division"] in LADDER_NAMES:
                n = sum(r["entrants"] or 0 for role, r in info["roles"].items()
                        if role in ("leader", "follower") and r["how"].get("entrants", {}).get("source")
                        in ("wsdc_backup", "results_form"))
                if n:
                    entries[info["wsdc_division"]] = entries.get(info["wsdc_division"], 0) + n
        rows.append({"id": eid, "name": e.get("event_edition_name") or eid, "date": e.get("start_date"),
                     "subregion": e.get("subregion"),
                     "dates": edition_dates(e), "place": ", ".join(x for x in (e.get("city"), e.get("country")) if x),
                     "venue": e.get("venue_name"), "status": STATUS_LABEL.get(e.get("edition_status"), e.get("edition_status") or ""),
                     "linked": eid in EVENTS_BY_ID, "entries": entries, "total": sum(entries.values()) or None})
    held = [r for r in rows if not r["status"]]
    biggest = max((r for r in rows if r["total"]), key=lambda r: r["total"], default=None)
    places = list(OrderedDict.fromkeys(r["place"] for r in held if r["place"]))
    site = next((e.get("url") for e in reversed(eds) if e.get("url")), None)
    summary = {"name": eds[-1].get("event_series_name") or rows[-1]["name"], "held": len(held), "listed": len(rows),
               "url": (site if "://" in site else "https://" + site) if site else None,
               "years": "%s – %s" % (held[0]["date"].year, held[-1]["date"].year) if held and held[0]["date"] else "",
               "places": places, "biggest": biggest}
    # its sub-region: the latest edition's; a column too when its editions differ
    latest = next((e for e in reversed(eds) if e.get("subregion")), None)
    summary["region"] = (latest["subregion"], latest["region"]) if latest else None
    show_sub = len({r["subregion"] for r in rows if r["subregion"]}) > 1
    chart = series_chart([r for r in rows if r["entries"] and r["date"]])
    return render_page(summary["name"], SERIES_BODY, s=summary, rows=list(reversed(rows)), chart=chart, show_sub=show_sub,
                       divisions=[d for d in LADDER_NAMES if any(d in r["entries"] for r in rows)])


SERIES_BODY = """
<section class="page-head">
  <div class="eyebrow">Event, every edition</div>
  <div class="title-row"><h1>{{ s.name }}</h1>
    {% if s.url %}<a class="btn btn-sm" href="{{ s.url }}" target="_blank" rel="noopener">Event website &#8599;</a>{% endif %}</div>
  <div class="profile-sub">
    <span class="pill">{{ s.held }} edition{{ '' if s.held == 1 else 's' }} held{% if s.years %}, {{ s.years }}{% endif %}</span>
    {% if s.listed > s.held %}<span class="muted">{{ s.listed - s.held }} more cancelled, scheduled or without results</span>{% endif %}
    {% if s.region %}<span class="pill pill-muted" title="The latest edition's sub-region">{{ s.region[0] }} · {{ s.region[1] }}</span>{% endif %}
    {% if s.places %}<span>{{ s.places[:4]|join(" · ") }}{% if s.places|length > 4 %} <span class="muted">+{{ s.places|length - 4 }} more</span>{% endif %}</span>{% endif %}
    {% if s.biggest %}<span><span class="foot-l">Largest</span>{{ s.biggest.dates or s.biggest.name }}: {{ s.biggest.total }} entries</span>{% endif %}
  </div>
</section>
{% if chart %}<div class="card chart-card"><div class="chart-title"><span>WSDC entries per division, by edition</span><span>leaders + followers</span></div>{{ chart }}</div>{% endif %}
<table>
  <tr><th>Dates</th><th>Edition</th><th>Place</th>{% if show_sub %}<th>Sub-region</th>{% endif %}<th>Venue</th>
      {% for d in divisions %}<th class="num">{{ d }}</th>{% endfor %}<th class="num" title="WSDC's recorded entries in its ladder divisions, leaders and followers">Entries</th></tr>
  {% for r in rows %}
  <tr>
    <td class="nowrap">{{ r.dates }}</td>
    <td class="wrapcol">{% if r.linked %}<a href="{{ url_for('event', id=r.id) }}">{{ r.name }}</a>{% else %}{{ r.name }}{% endif %}{% if r.status %} <span class="pill pill-muted">{{ r.status }}</span>{% endif %}</td>
    <td>{{ r.place }}</td>{% if show_sub %}<td>{{ r.subregion or "" }}</td>{% endif %}<td class="wrapcol">{{ r.venue or "" }}</td>
    {% for d in divisions %}<td class="num">{{ r.entries.get(d, "") }}</td>{% endfor %}
    <td class="num"><b>{{ r.total or "" }}</b></td>
  </tr>
  {% endfor %}
</table>
<p class="meta">Entries are WSDC's own counts (from 2011): one dancer in one division and role. A dancer in two divisions counts twice.</p>
"""


@app.route("/event")
def event():
    eid = request.args.get("id", "").strip()
    ev = EVENTS_BY_ID.get(eid)
    if not ev:
        return render_page(None, body="<p>No event edition %s.</p>" % eid)
    comps = order_competitions(competition_groups(eid))
    for c in comps:
        c["stats"] = comp_summary(c["_key"])
    # WSDC divisions the competitions dataset has but no results row does (a count or form only) ([211])
    shown = {c["_key"] for c in comps}
    for cid in COMPS_BY_EDITION.get(eid, []):
        st = comp_summary(cid)
        if cid not in shown and st and st["wsdc_division"]:
            comps.append({"source": None, "_key": cid, "division": st["name"], "divisions": [],
                          "wsdc_division": st["wsdc_division"], "bucket": st["bucket"], "rounds": st["rounds"],
                          "flags": [], "source_url": None, "stats": st, "no_results": True, "_stripe": False})
    # its judges: the WSDC results form's panel (with rounds and the chief judge), else the names its
    # scoresheets give ([207]); each linked where it has a WSDC id
    panel = PANELS.get(eid, [])
    chief = CHIEFS.get(eid)
    sheet = [] if panel else CON.execute("""SELECT judge_name, ANY_VALUE(wscid), SUM(marks) FROM judged
        WHERE event_edition_id = ? GROUP BY 1 ORDER BY 3 DESC, 1""", [eid]).fetchall()
    return render_page(ev["name"], EVENT_BODY, ev=ev, comps=comps, panel=panel, chief=chief,
                       sheet_judges=sheet, where=edition_header(eid))


EVENT_BODY = """
<section class="page-head">
  <div class="eyebrow">Event</div>
  <div class="title-row"><h1>{{ ev.name }}</h1>
    {% if where and where.series %}<a class="btn btn-sm" href="{{ url_for('series', id=where.series) }}">Every edition of {{ where.series_name }}</a>{% endif %}</div>
  <div class="profile-sub">
    {% if where and where.dates %}<span class="pill">{{ where.dates }}</span>{% elif ev.date %}<span class="pill">{{ ev.date }}</span>{% endif %}
    {% if where and where.place %}<span>{{ where.place }}</span>{% endif %}
    {% if where and where.subregion %}<span class="pill pill-muted"{% if where.subregion_how %} title="{{ where.subregion_how }}"{% endif %}>{{ where.subregion }} · {{ where.region }}</span>{% endif %}
    {% for src in ev.sources.split(", ") %}<span class="pill pill-muted">{{ src }}</span>{% endfor %}
    <span>{{ comps|length }} competition{{ '' if comps|length == 1 else 's' }}</span>
  </div>
  {% if where and (where.venue or where.hotel or where.map) %}<div class="profile-sub where">
    {% if where.venue %}<span><span class="foot-l">Venue</span>{{ where.venue }}{% if where.venue_address %}<span class="muted"> · {{ where.venue_address }}</span>{% endif %}</span>{% endif %}
    {% if where.hotel and where.hotel != where.venue %}<span><span class="foot-l">Hotel</span>{{ where.hotel }}</span>{% endif %}
    {% if where.map %}<a class="btn btn-sm" href="{{ where.map }}" target="_blank" rel="noopener" title="{{ 'the venue' if where.map_precision == 'venue' else 'the city only' }}">Map &#8599;</a>{% endif %}
  </div>{% endif %}
</section>
<table>
  <tr><th>Division</th><th>WSDC division</th><th>Rounds</th>
      <th title="the tier WSDC scored it in; leaders / followers where they differ">Tier</th><th>Source</th></tr>
  {% for c in comps %}
  <tr class="{{ 'stripe' if c._stripe else '' }}">
    <td>{% if c.no_results %}{{ c.division }}{% else %}<a href="{{ url_for('competition', event=ev.id, source=c.source, division=c.divisions) }}"
           {% if c.divisions|length > 1 %}title="{{ c.divisions|join('&#10;') }}"{% endif %}>{{ c.division }}</a>{% endif %}{{ flag_dot(c.flags, summary=True) }}</td>
    <td>{{ c.wsdc_division or "" }}</td><td>{{ c.rounds|join(", ") }}</td>
    {% set st = c.stats %}
    <td class="nowrap">{{ tier_cell(st) }}</td>
    <td><div class="src">{% if c.no_results %}<span class="muted" title="WSDC records this division, but no results for it are in the data">WSDC count only</span>{% else %}<span class="muted">{{ c.source }}</span>{% if c.source_url %}<a class="btn btn-sm" href="{{ c.source_url }}" target="_blank" rel="noopener">Source page &#8599;</a>{% endif %}{% endif %}</div></td>
  </tr>
  {% endfor %}
</table>
<section class="judges-below">
  {% if panel %}<div class="editions"><span class="foot-l" title="from the event's WSDC results form">Judges</span>
    {% if chief %}<span class="chip-link judge-chip"><b>Chief</b>&nbsp;{{ judge_link(chief[0], {chief[0]: chief[1]}) }}</span>{% endif %}
    {% for n, w, rd in panel %}{% if not chief or n != chief[0] %}<span class="chip-link judge-chip">{{ judge_link(n, {n: w}) }}{% if rd %}<span class="muted">&nbsp;{{ rd }}</span>{% endif %}</span>{% endif %}{% endfor %}
    {% if panel|selectattr(2)|list %}<span class="muted judge-note">numbers: rounds judged</span>{% endif %}</div>
  {% elif sheet_judges %}<div class="editions"><span class="foot-l" title="named on the event's scoresheets">Judges</span>
    {% for n, w, m in sheet_judges %}<span class="chip-link judge-chip">{{ judge_link(n, {n: w}) }}</span>{% endfor %}</div>{% endif %}
</section>
"""

# ------------------------------------------------------------- competition

ROUND_SQL = """SELECT *
FROM results
WHERE event_edition_id = {edition}
  AND COALESCE(source, 'wsdc') = {source}
  AND COALESCE(raw_division, wsdc_division) IN ({division})
ORDER BY CASE round WHEN 'final' THEN 0 WHEN 'semi' THEN 1 WHEN 'quarter' THEN 2 ELSE 3 END,
  role, TRY_CAST(regexp_extract(place, '^[0-9]+') AS INT) NULLS LAST, place,
  CASE WHEN callback = 'Y' THEN 0 WHEN callback LIKE 'A%' THEN 1 WHEN callback = 'N' THEN 2 ELSE 3 END,
  TRY_CAST(substr(callback, 2) AS INT) NULLS LAST, competitor_name"""

ROUND_ORDER = {"final": 0, "semi": 1, "quarter": 2, "prelim": 3}
ROLE_ORDER = {"leader": 0, "follower": 1, "switch": 2}
PARTNER_ROLE = {"leader": "follower", "follower": "leader", "switch": "switch"}


def _sql_literal(v):
    return "'%s'" % str(v).replace("'", "''")


def pair_couples(rs):
    """A set-couple round's rows as one entry per couple: each row joined to
    its partner's row (complementary role, same place, names swapped), when
    the two agree on callback and marks. Rows with no such partner stay as a
    lone side of an entry."""
    used, couples = set(), []
    for i, r in enumerate(rs):
        if i in used:
            continue
        used.add(i)
        mate = None
        if r["partner_name"] and r["role"] in PARTNER_ROLE:
            mate = next((j for j, o in enumerate(rs) if j not in used
                         and o["role"] == PARTNER_ROLE[r["role"]] and o["place"] == r["place"]
                         and o["competitor_name"] == r["partner_name"] and o["partner_name"] == r["competitor_name"]
                         and o["callback"] == r["callback"] and o["_marks"] == r["_marks"]), None)
        if mate is not None:
            used.add(mate)
            o = rs[mate]
            lead, follow = (o, r) if r["role"] == "follower" else (r, o)
        else:
            lead, follow = (None, r) if r["role"] == "follower" else (r, None)
        one = lead or follow
        totals = sorted({x["total_competitors"] for x in (lead, follow) if x and x["total_competitors"] is not None})
        couples.append({
            "lead": lead, "follow": follow, "place": one["place"], "callback": one["callback"],
            "marks": one["_marks"], "total": " / ".join(str(t) for t in totals),
            "role": one["role"] if one["role"] not in ("leader", "follower") else None,
            "proam_side": " / ".join(x["proam_side"] for x in (lead, follow) if x and x["proam_side"]),
            "note": couple_note(lead, follow),
        })
    couples.sort(key=lambda c: (not re.match(r"\d", c["place"] or ""), int(re.match(r"\d+", c["place"]).group()) if re.match(r"\d", c["place"] or "") else 0))
    return couples


def load_rounds(edition, source, divisions):
    res = CON.execute(ROUND_SQL.format(edition="?", source="?", division=", ".join("?" * len(divisions))),
                      [edition, source] + list(divisions))
    cols = [c[0] for c in res.description]
    rounds = OrderedDict()
    for r in (dict(zip(cols, x)) for x in res.fetchall()):
        r["_full"] = [r[c] for c in cols if c != "flags"]
        rounds.setdefault(r["round"] or "?", []).append(r)
    out = []
    for name, rs in sorted(rounds.items(), key=lambda kv: ROUND_ORDER.get(kv[0], 9)):
        judges, by_role, sizes = [], {}, {}
        judge_ids = {}
        shared = Counter()
        for r in rs:
            try:
                r["_marks"] = json.loads(r["judge_marks"]) if r["judge_marks"] else {}
            except ValueError:
                r["_marks"] = {"(unreadable)": r["judge_marks"]}
            info = with_wsdc_place(json.loads(r["row_info"]) if r.get("row_info") else {}, r)
            r["_note"] = row_cell_note(info)
            for sec in ("role", "round", "source"):
                if info.get(sec, {}).get("method"):
                    shared["%s: %s" % (sec, info[sec]["method"])] += 1
            judges += [j for j in r["_marks"] if j not in judges]
            if r.get("judge_wsdc_ids"):
                try:
                    judge_ids.update(json.loads(r["judge_wsdc_ids"]))
                except ValueError:
                    pass
            by_role[r["role"]] = by_role.get(r["role"], 0) + 1
            if r["total_competitors"] is not None:
                sizes.setdefault(r["role"], set()).add(r["total_competitors"])
        notes = []
        for role, sz in sorted(sizes.items(), key=lambda kv: str(kv[0])):
            if len(sz) > 1:
                notes.append("total_competitors varies among %s rows: %s" % (role, sorted(sz)))
            elif name == "final" and role in ("leader", "follower") and max(sz) != by_role[role]:
                notes.append("%d %s rows but total_competitors says %d" % (by_role[role], role, max(sz)))
        couple = any(r["partner_name"] for r in rs)
        if name in ("prelim", "quarter", "semi") and not couple:
            roles = sorted({r["role"] for r in rs}, key=lambda x: (ROLE_ORDER.get(x, 9), str(x)))
            groups = [{"role": role, "rows": [r for r in rs if r["role"] == role]} for role in roles]
            for g in groups:
                g["judges"] = [j for j in judges if any(j in r["_marks"] for r in g["rows"])]
        else:
            groups = [{"role": None, "rows": rs, "judges": judges}]
        out.append({
            "name": name, "rows": rs, "judges": judges, "judge_ids": judge_ids, "notes": notes,
            "cols": [c for c in cols if c != "flags"],
            "couples": pair_couples(rs) if couple else None, "groups": groups,
            "shared_notes": ["%s (%d row%s)" % (n, k, "" if k == 1 else "s") for n, k in shared.most_common()],
            "odd_roles": len({r["role"] for r in rs}) > 1 and any(r["role"] not in ("leader", "follower") for r in rs),
            "sides": ("Switch 1", "Switch 2") if all(r["role"] == "switch" for r in rs) else ("Leader", "Follower"),
            "proam": any(r["proam_side"] for r in rs),
            "counts": ", ".join("%d %s" % (v, k) for k, v in sorted(by_role.items(), key=lambda kv: str(kv[0]))),
            "with_marks": sum(1 for r in rs if r["_marks"]),
            # the source's own page(s) for this round, by the division name it uses
            "pages": [(" / ".join(sorted({r["raw_division"] or "" for r in rs if r["source_url"] == u})) or "source page", u)
                      for u in sorted({r["source_url"] for r in rs if r["source_url"]})],
            "sql": ROUND_SQL.format(edition=_sql_literal(edition), source=_sql_literal(source),
                                    division=", ".join(_sql_literal(d) for d in divisions)).replace(
                "ORDER BY", "  AND round = %s\nORDER BY" % _sql_literal(name), 1),
        })
    return out


@app.route("/competition")
def competition():
    eid = request.args.get("event", "").strip()
    source = request.args.get("source", "").strip()
    divisions = [d.strip() for d in request.args.getlist("division") if d.strip()]
    dancer = request.args.get("dancer", "").strip()  # arrived from this dancer's page: their rows are highlighted
    ev = EVENTS_BY_ID.get(eid)
    if not ev or not divisions:
        return render_page(None, body="<p>No event edition %s.</p>" % eid)
    homes = wsdc_homes(eid)
    if source == "wsdc" and len(divisions) == 1 and divisions[0] in homes:  # WSDC-only rows live on the scraped final's page
        source, divisions = homes[divisions[0]][0], [homes[divisions[0]][1]]
    # the whole competition the division(s) belong to -- a dancer's row links to one division
    group = next((g for g in competition_groups(eid) if g["source"] == source and set(divisions) <= set(g["divisions"])), None)
    if group and sorted(group["divisions"]) != sorted(divisions):
        return redirect(url_for("competition", event=eid, source=source, division=group["divisions"], dancer=dancer or None))
    division = group["division"] if group else divisions[0]
    rounds = load_rounds(eid, source, divisions)
    wsdc_division = CON.execute("""
        SELECT ANY_VALUE(wsdc_division) FROM results WHERE event_edition_id = ?
          AND COALESCE(source, 'wsdc') = ? AND COALESCE(raw_division, wsdc_division) IN (%s)""" % ", ".join("?" * len(divisions)),
                                [eid, source] + divisions).fetchone()[0]
    wsdc = []
    if wsdc_division:
        res = CON.execute("""
            SELECT role, wsdc_place AS place, points, competitor_name, identity, COALESCE(source, 'wsdc only') AS source, flags
            FROM results
            WHERE event_edition_id = ? AND wsdc_division = ? AND round = 'final'
              AND (result_from_wsdc OR source IS NULL)
            ORDER BY role, TRY_CAST(wsdc_place AS INT) NULLS LAST,
              TRY_CAST(regexp_extract(results.place, '^[0-9]+') AS INT) NULLS LAST,  -- WSDC's Fs in the final's order
              points DESC NULLS LAST, competitor_name""", [eid, wsdc_division])
        cols = [c[0] for c in res.description]
        wsdc = [dict(zip(cols, r)) for r in res.fetchall()]
    if wsdc_division and homes.get(wsdc_division) in {(source, d) for d in divisions}:
        only = [r for r in wsdc if r["source"] == "wsdc only"]
        for rnd in rounds:
            if rnd["name"] == "final" and only:
                rnd["wsdc_only"] = only
                rnd["notes"].append("%d WSDC record%s unmatched to results (listed below the table)"
                                    % (len(only), "" if len(only) == 1 else "s"))
    for rnd in rounds:
        rnd["judge_tips"] = {}
        for name, *sums in CON.execute("""
                SELECT judge_name, SUM(pairs), SUM(agreed), SUM(rel_x_pairs), SUM(panel_x_pairs)
                FROM alignment_by_name
                WHERE event_edition_id = ? AND source = ? AND round = ? AND division IN (%s)
                GROUP BY 1""" % ", ".join("?" * len(divisions)), [eid, source, rnd["name"]] + list(divisions)).fetchall():
            sc = alignment_score(*sums)
            if sc:
                rnd["judge_tips"][name] = "Alignment with the panel this round: %.0f%% (%s) -- ordered %d of %d pairs as the other judges did" % (
                    100 * sc["raw"], pts(sc["rel"]), sc["agreed"], sc["pairs"])
    urls = {u for rnd in rounds for _, u in rnd["pages"]}
    url = next(iter(urls)) if len(urls) == 1 else None  # one page for every round: linked once, at the top
    flags = list(group["flags"]) if group else []
    pointed = bool(group and group["bucket"] in ("wsdc_pointed_leveled", "wsdc_pointed_other"))  # points only where WSDC awards them
    # the competition's own numbers (competitions dataset, [211]): WSDC's counts, tiers, final, points, and the
    # rounds the results form says were held; a dot where the scraped field differs from WSDC's count
    stats = comp_summary(group["_key"]) if group else None
    not_scraped = []
    if stats:
        if stats["differs"]:
            flags.append("doubt|The scraped field differs from WSDC's count|" + "\n".join(stats["differs"]))
        if stats["rounds_from_form"]:
            have = {r["name"] for r in rounds}
            not_scraped = [r for r in stats["rounds"] if r not in have]
    return render_page(division, COMPETITION_BODY, ev=ev, comp_source=source, division=division, dancer=dancer,
                       rounds=rounds, wsdc=wsdc, pointed=pointed, flags=flags, wsdc_division=wsdc_division, source_url=url,
                       stats=stats, not_scraped=not_scraped)


COMPETITION_BODY = """
<section class="page-head">
  <h1>{{ division }}</h1>
  <div class="profile-sub">
    {% if wsdc_division %}<span class="pill">{{ wsdc_division }}</span>{% endif %}
    <span class="pill pill-muted">{{ comp_source }}</span>
    <a href="{{ url_for('event', id=ev.id) }}">{{ ev.name }}</a>
    {% if ev.date %}<span>{{ ev.date }}</span>{% endif %}
    {% if source_url %}<a class="btn" href="{{ source_url }}" target="_blank" rel="noopener">Source page &#8599;</a>{% endif %}
  </div>
  {% if stats and (stats.entrants or stats.tier or stats.finals) %}<div class="profile-sub comp-facts">
    {% if stats.entrants %}<span><span class="foot-l">{{ "WSDC's count" if stats.wsdc_count else "Entrants" }}</span>{{ entrants_tiers(stats) }}</span>
    {% elif stats.lead_tier or stats.follow_tier %}<span>{{ tier_cell(stats) }}</span>{% endif %}
    {% if stats.finals %}<span><span class="foot-l">Final</span>{{ stats.finals }} couples</span>{% endif %}
    {% if stats.points %}<span><span class="foot-l">Points</span>{{ stats.points }} awarded</span>{% endif %}
    {% if stats.rounds %}<span><span class="foot-l">{{ "Format (results form)" if stats.rounds_from_form else "Rounds" }}</span>{% for r in stats.rounds %}{{ " · " if not loop.first }}{% if r in not_scraped %}<span class="muted" title="held, by the event's WSDC results form, but not in our scraped results">{{ r }} (not scraped)</span>{% else %}{{ r }}{% endif %}{% endfor %}</span>{% endif %}
  </div>{% endif %}
</section>
{% for rnd in rounds %}
  <h3>{{ rnd.name }} <small class="meta">&middot; {{ rnd.counts }} &middot; {{ rnd.with_marks }} with marks
    </small>{%- if not source_url %}{% for name, u in rnd.pages %} <a class="btn btn-sm" href="{{ u }}" target="_blank" rel="noopener" title="{{ name }}">Source page &#8599;</a>{% endfor %}{% endif %}</h3>
  {% for n in rnd.notes %}<div class="notes">{{ n }}</div>{% endfor %}
  {% set final = rnd.name == "final" %}
  {% set pts = final and pointed %}
  {% if rnd.couples %}
  <table>
    <tr>{% if rnd.odd_roles %}<th>Role</th>{% endif %}<th>Place</th><th>Of</th>{% if not final %}<th>Callback</th>{% endif %}
        {% for side in rnd.sides %}<th class="{{ role_class(side) }}">{{ side }}</th>{% if pts %}<th class="{{ role_class(side) }}">Points</th>{% endif %}{% endfor %}
        {% if rnd.proam %}<th>Pro-Am side</th>{% endif %}
        {% for j in rnd.judges %}<th class="judge{{ ' jstart' if loop.first }}" title="{{ j }}{% if rnd.judge_tips.get(j) %}&#10;{{ rnd.judge_tips[j] }}{% endif %}">{{ judge_link(j, rnd.judge_ids, rnd.judge_tips.get(j)) }}</th>{% endfor %}</tr>
    {% for c in rnd.couples %}
    <tr class="{{ 'hl' if dancer and ((c.lead and c.lead.identity == dancer) or (c.follow and c.follow.identity == dancer)) }}">
      {% if rnd.odd_roles %}<td>{{ role_tag(c.role) }}</td>{% endif %}
      <td class="num">{{ c.place or "" }}</td>
      <td class="num">{{ c.total }}</td>
      {% if not final %}<td>{{ c.callback or "" }}</td>{% endif %}
      {% for side, other in [(c.lead, c.follow), (c.follow, c.lead)] %}
        {% if side %}
        <td class="{{ 'me' if dancer and side.identity == dancer }}">{{ dancer_link(side.identity, side.competitor_name) }}{{ flag_dot(side.flags) }}</td>
        {% else %}
        <td class="unresolved" title="no row of their own in this round">{{ dancer_link(other.partner_identity, other.partner_name) }}</td>
        {% endif %}
        {% if pts %}<td class="num">{{ side.points if side and side.points is not none else "" }}</td>{% endif %}
      {% endfor %}
      {% if rnd.proam %}<td>{{ c.proam_side }}</td>{% endif %}
      {% for j in rnd.judges %}<td class="mark judge{{ ' jstart' if loop.first }}">{{ c.marks.get(j, "") }}</td>{% endfor %}
    </tr>
    {% endfor %}
  </table>
  {% else %}{% for g in rnd.groups %}
  {% set partners = g.rows|selectattr("partner_name")|list|length > 0 %}
  {% if g.role or rnd.groups|length > 1 %}<h4>{{ role_tag(g.role) if g.role else "no role" }} <small class="meta">&middot; {{ g.rows|length }}</small></h4>{% endif %}
  <table>
    <tr>{% if not g.role %}<th>Role</th>{% endif %}<th>Place</th><th>Of</th>{% if not final %}<th>Callback</th>{% endif %}
        <th>Competitor</th>{% if partners %}<th>Partner</th>{% endif %}
        {% if pts %}<th>Points</th>{% endif %}{% if rnd.proam %}<th>Pro-Am side</th>{% endif %}
        {% for j in g.judges %}<th class="judge{{ ' jstart' if loop.first }}" title="{{ j }}{% if rnd.judge_tips.get(j) %}&#10;{{ rnd.judge_tips[j] }}{% endif %}">{{ judge_link(j, rnd.judge_ids, rnd.judge_tips.get(j)) }}</th>{% endfor %}</tr>
    {% for r in g.rows %}
    <tr class="{{ 'hl' if dancer and r.identity == dancer }}">
      {% if not g.role %}<td>{{ role_tag(r.role, r.proam_side) }}</td>{% endif %}
      <td class="num">{{ r.place or "" }}</td>
      <td class="num">{{ r.total_competitors if r.total_competitors is not none else "" }}</td>
      {% if not final %}<td>{{ r.callback or "" }}</td>{% endif %}
      <td class="{{ 'me' if dancer and r.identity == dancer }}">{{ dancer_link(r.identity, r.competitor_name) }}{{ flag_dot(r.flags) }}</td>
      {% if partners %}<td>{{ dancer_link(r.partner_identity, r.partner_name) }}</td>{% endif %}
      {% if pts %}<td class="num">{{ r.points if r.points is not none else "" }}</td>{% endif %}
      {% if rnd.proam %}<td>{{ r.proam_side or "" }}</td>{% endif %}
      {% for j in g.judges %}<td class="mark judge{{ ' jstart' if loop.first }}">{{ r._marks.get(j, "") }}</td>{% endfor %}
    </tr>
    {% endfor %}
  </table>
  {% endfor %}{% endif %}
  {% if rnd.wsdc_only %}
  <h4>Only in WSDC's record <small class="meta">&middot; {{ rnd.wsdc_only|length }} unmatched to results above</small></h4>
  <table>
    <tr><th>Role</th><th>Place</th><th>Competitor</th><th>Identity</th><th>Points</th></tr>
    {% for r in rnd.wsdc_only %}
    <tr class="{{ 'hl' if dancer and r.identity == dancer }}"><td>{{ role_tag(r.role) }}</td><td class="num">{{ r.place or "" }}</td>
        <td class="warn">{{ dancer_link(r.identity, r.competitor_name) }}{{ flag_dot(r.flags) }}</td><td>{{ r.identity }}</td>
        <td class="num">{{ r.points if r.points is not none else "" }}</td></tr>
    {% endfor %}
  </table>
  {% endif %}
{% endfor %}
{% if wsdc %}
  <h3>WSDC's record: {{ wsdc_division }} final</h3>
  <table>
    <tr><th>Role</th><th>Place</th><th>Points</th><th>Competitor</th></tr>
    {% for r in wsdc %}
    <tr class="{{ 'hl' if dancer and r.identity == dancer }}"><td>{{ role_tag(r.role) }}</td><td class="num">{{ r.place or "" }}</td><td class="num">{{ r.points if r.points is not none else "" }}</td>
        <td class="{{ 'me' if dancer and r.identity == dancer }}">{{ dancer_link(r.identity, r.competitor_name) }}</td></tr>
    {% endfor %}
  </table>
{% endif %}
"""

# ------------------------------------------------------------------ layout

LAYOUT = """
<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{ (title ~ " · ") if title }}WSDC Lookup</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Josefin+Sans:wght@300&display=swap">
<script>  /* the theme chosen with the header toggle, remembered in this browser; else the computer's */
  try { var t = localStorage.getItem("lookupTheme"); if (t === "light" || t === "dark") document.documentElement.dataset.theme = t; } catch (e) {}
</script>
<style>
  :root {
    --bg: #f5f6f8; --surface: #ffffff; --surface-2: #f8f9fb; --text: #0f172a; --muted: #64748b;
    --line: #e6e8ee; --line-strong: #d5d9e2; --accent: #2563eb; --accent-soft: #e8efff;
    --lead: #0f8f86; --follow: #e0705a; --switch: #8b5cf6;
    --warn: #b45309; --warn-soft: #fff6e8; --bad: #be123c; --bad-soft: #fff0f3;
    --align-pos: #2563eb; --align-neg: #e8590c;
    --shadow: 0 1px 2px rgba(15, 23, 42, .04), 0 4px 16px rgba(15, 23, 42, .05);
    --radius: 14px; --radius-sm: 8px; --logo-filter: none; --logo-ink: #000; --flag-bad: #c76b7c; --flag-warn: #d2ad55; --flag-doubt: #b3bac6;
    color-scheme: light;
  }
  /* dark: the computer's setting unless the header toggle chose light; or the toggle's dark */
  @media (prefers-color-scheme: dark) {
    :root:not([data-theme="light"]) {
      --bg: #0b0e14; --surface: #131722; --surface-2: #181d2a; --text: #e6e9f0; --muted: #8b93a7;
      --line: #232a38; --line-strong: #2e3647; --accent: #6ea8fe; --accent-soft: #1a2640;
      --lead: #3cc9bb; --follow: #f3967f; --switch: #b197fc; --logo-filter: invert(1); --logo-ink: #fff; --flag-bad: #d88d9a; --flag-warn: #d6bd78; --flag-doubt: #5f687a;
      --warn: #f2b155; --warn-soft: #2a2215; --bad: #fb7194; --bad-soft: #2b1820;
      --align-pos: #5b9bff; --align-neg: #ff8f4d;
      --shadow: 0 1px 2px rgba(0, 0, 0, .3), 0 6px 20px rgba(0, 0, 0, .25);
      color-scheme: dark;
    }
  }
  :root[data-theme="dark"] {
    --bg: #0b0e14; --surface: #131722; --surface-2: #181d2a; --text: #e6e9f0; --muted: #8b93a7;
    --line: #232a38; --line-strong: #2e3647; --accent: #6ea8fe; --accent-soft: #1a2640;
    --lead: #3cc9bb; --follow: #f3967f; --switch: #b197fc; --logo-filter: invert(1); --logo-ink: #fff; --flag-bad: #d88d9a; --flag-warn: #d6bd78; --flag-doubt: #5f687a;
    --warn: #f2b155; --warn-soft: #2a2215; --bad: #fb7194; --bad-soft: #2b1820;
      --align-pos: #5b9bff; --align-neg: #ff8f4d;
    --shadow: 0 1px 2px rgba(0, 0, 0, .3), 0 6px 20px rgba(0, 0, 0, .25);
    color-scheme: dark;
  }
  * { box-sizing: border-box; }
  body { margin: 0; background: var(--bg); color: var(--text);
    font: 14px/1.5 Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", sans-serif;
    -webkit-font-smoothing: antialiased; }
  a { color: var(--accent); text-decoration: none; }
  a:hover { text-decoration: underline; text-underline-offset: 2px; }
  main { max-width: 1320px; margin: 0 auto; padding: 28px 28px 80px; }

  /* top bar */
  .topbar { position: sticky; top: 0; z-index: 20; background: color-mix(in srgb, var(--surface) 88%, transparent);
    backdrop-filter: saturate(180%) blur(12px); border-bottom: 1px solid var(--line); }
  .topbar-in { max-width: 1320px; margin: 0 auto; padding: 12px 28px; display: grid;
    grid-template-columns: 1fr minmax(0, 560px) 1fr; gap: 20px; align-items: center; }  /* search dead centre */
  .brand { display: flex; align-items: center; gap: 10px; color: var(--text); font-weight: 700; letter-spacing: -.01em; white-space: nowrap; }
  .brand:hover { text-decoration: none; }
  .theme-toggle { justify-self: end; width: 36px; height: 36px; display: grid; place-items: center; padding: 0;
                  border-radius: 999px; border: 1px solid var(--line-strong); background: var(--surface);
                  color: var(--muted); cursor: pointer; }
  .theme-toggle:hover { color: var(--text); border-color: color-mix(in srgb, var(--accent) 45%, var(--line-strong)); }
  .theme-toggle .icon-sun, .theme-toggle.is-dark .icon-moon { display: none; }
  .theme-toggle.is-dark .icon-sun { display: block; }
  /* the WSDC mark, and "Lookup" set to match its thin, wide-spaced capitals */
  .brand-logo { height: 30px; width: auto; display: block; filter: var(--logo-filter); }
  .brand-word { font-family: "Josefin Sans", "Futura", "Avenir Next", "Century Gothic", sans-serif; font-weight: 300;
                text-transform: uppercase; font-size: 28.5px; letter-spacing: .15em; line-height: 1; margin: 5px 0 0 4px;
                color: var(--logo-ink); }
  .search-box { position: relative; width: 100%; }
  .search-box input { width: 100%; height: 40px; padding: 0 14px 0 38px; font: inherit; color: var(--text);
    background: var(--surface-2); border: 1px solid var(--line); border-radius: 10px; outline: none; transition: border-color .15s, box-shadow .15s; }
  .search-box input:focus { border-color: var(--accent); box-shadow: 0 0 0 4px var(--accent-soft); background: var(--surface); }
  .search-box svg { position: absolute; left: 12px; top: 11px; color: var(--muted); }
  .suggestions { position: absolute; top: calc(100% + 6px); left: 0; right: 0; z-index: 30; background: var(--surface);
    border: 1px solid var(--line); border-radius: 12px; box-shadow: var(--shadow); max-height: 26rem; overflow-y: auto; display: none; padding: 6px; }
  .suggestions .group { padding: 8px 10px 4px; font-size: 11px; font-weight: 600; color: var(--muted); text-transform: uppercase; letter-spacing: .06em; }
  .suggestions .item { padding: 8px 10px; cursor: pointer; border-radius: 8px; }
  .suggestions .item small { color: var(--muted); margin-left: 6px; }
  .suggestions .item:hover, .suggestions .item.active { background: var(--accent-soft); }

  /* type */
  h1 { font-size: 28px; line-height: 1.15; letter-spacing: -.02em; margin: 0; }
  h2 { font-size: 22px; letter-spacing: -.015em; margin: 0 0 6px; }
  h2 small { color: var(--muted); font-weight: 500; font-size: 15px; }
  h3 { font-size: 17px; letter-spacing: -.01em; margin: 28px 0 8px; text-transform: capitalize; }
  h3 small, h4 small { text-transform: none; font-weight: 500; }
  h4 { font-size: 14px; margin: 16px 0 6px; text-transform: capitalize; color: var(--muted); }
  .section-title { margin: 36px 0 12px; }
  .meta { color: var(--muted); margin: 4px 0 16px; }
  .muted { color: var(--muted); }
  .crumbs { margin-bottom: 14px; font-size: 13px; }
  .notes { color: var(--warn); font-size: 13px; margin: 4px 0; }
  .round-note { margin: 2px 0; font-size: 12.5px; }
  .warn { color: var(--bad); }
  .no-id { font-size: .9em; white-space: nowrap; }
  .flag { display: inline-block; width: 7px; height: 7px; border-radius: 50%; background: var(--flag-bad); margin: 0 6px; vertical-align: 0.1em; cursor: help;
          box-shadow: 0 0 0 3px color-mix(in srgb, var(--flag-bad) 12%, transparent); }
  .tip { position: fixed; z-index: 50; max-width: 340px; padding: 9px 12px; border-radius: 9px; background: var(--surface);
         color: var(--text); border: 1px solid var(--line-strong); box-shadow: 0 8px 24px rgba(15, 23, 42, .14);
         font-size: 13px; line-height: 1.45; white-space: pre-line; pointer-events: none; border-left: 3px solid var(--flag-bad); }
  .tip.tip-doubt { border-left-color: var(--flag-doubt); }
  .tip.tip-warn { border-left-color: var(--flag-warn); }
  .flag:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
  .flag-warn { background: var(--flag-warn); box-shadow: 0 0 0 3px color-mix(in srgb, var(--flag-warn) 12%, transparent); }
  .flag-doubt { background: var(--flag-doubt); box-shadow: none; }  /* worth knowing, not serious: kept quiet */
  td.wrapcol .flag:first-child, td .flag:first-child { margin-left: 0; }
  h1 .flag { width: 9px; height: 9px; margin-left: 10px; vertical-align: 0.25em; }
  td a + .flag, td .no-id + .flag { margin-left: 7px; margin-right: 0; }
  .unresolved { color: var(--muted); font-style: italic; }
  .hidden { color: var(--bad); }

  /* tables */
  table { display: block; width: max-content; max-width: 100%; overflow-x: auto;
    border-collapse: separate; border-spacing: 0; margin: 4px 0 12px; background: var(--surface);
    border: 1px solid var(--line); border-radius: var(--radius); box-shadow: var(--shadow); font-size: 13px; }
  th, td { padding: 9px 12px; text-align: left; vertical-align: top; border-bottom: 1px solid var(--line); }
  td a, td .role-leader, td .role-follower { white-space: nowrap; }
  td.wrapcol { min-width: 150px; max-width: 220px; }
  td.wrapcol a { white-space: normal; }
  td.rounds { white-space: nowrap; font-size: 12.5px; line-height: 1.55; }
  th { background: var(--surface-2); color: var(--muted); font-size: 11.5px;
    font-weight: 600; text-transform: uppercase; letter-spacing: .04em; white-space: nowrap; }
  tr:first-child th:first-child { border-top-left-radius: var(--radius); }
  tr:first-child th:last-child { border-top-right-radius: var(--radius); }
  tr:last-child td { border-bottom: none; }
  tbody tr:hover td, tr:hover > td { background: var(--accent-soft); }
  td.num, td.mark { text-align: right; font-variant-numeric: tabular-nums; }
  td.nowrap, th.nowrap { white-space: nowrap; }
  td.mark { text-align: center; }
  /* the judges' marks: one block, set off from the result columns */
  td.judge, th.judge { background-color: color-mix(in srgb, var(--surface-2) 70%, transparent); }
  th.judge { text-align: center; }
  th.judge a { color: inherit; text-decoration: underline dotted; text-underline-offset: 3px; }
  .judge-chip { cursor: default; }
  td.judged { min-width: 260px; max-width: 460px; }
  td.judged .chip { margin: 0 2px 4px 0; }
  .judged-list summary { cursor: pointer; color: var(--muted); font-size: 12.5px; margin-top: 2px; }
  .judged-list div { font-size: 12.5px; line-height: 1.6; }
  .where { margin-top: 6px; }
  .where .foot-l, .comp-facts .foot-l { margin-right: 5px; }
  .comp-facts { margin-top: 8px; gap: 6px 18px; }
  .title-row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 14px; }
  .title-row h1 { margin-right: 2px; }
  .judges-below { margin-top: 18px; }
  .role-lead { color: var(--lead); font-weight: 600; }
  .role-follow { color: var(--follow); font-weight: 600; }
  .chip.tier-chip { padding: 1px 7px; font-size: 11.5px; }
  svg.chart .end-label { font-size: 12px; }
  .chart-card { margin-bottom: 18px; }
  /* judge alignment ([210]): diverging, blue above the other judges, orange below, grey about level */
  .align { display: inline-block; padding: 0 6px; border-radius: 6px; font-size: 12px; line-height: 1.6;
           font-variant-numeric: tabular-nums; white-space: nowrap; color: var(--text);
           background: var(--surface-2); border: 1px solid var(--line); cursor: help; }
  .align b { font-weight: 600; color: var(--muted); }
  .align-rel { color: var(--muted); }
  .align.al-p1 { background: color-mix(in srgb, var(--align-pos) 12%, var(--surface)); }
  .align.al-p2 { background: color-mix(in srgb, var(--align-pos) 24%, var(--surface)); }
  .align.al-p3 { background: color-mix(in srgb, var(--align-pos) 38%, var(--surface)); }
  .align.al-p4 { background: color-mix(in srgb, var(--align-pos) 54%, var(--surface)); }
  .align.al-n1 { background: color-mix(in srgb, var(--align-neg) 12%, var(--surface)); }
  .align.al-n2 { background: color-mix(in srgb, var(--align-neg) 24%, var(--surface)); }
  .align.al-n3 { background: color-mix(in srgb, var(--align-neg) 38%, var(--surface)); }
  .align.al-n4 { background: color-mix(in srgb, var(--align-neg) 54%, var(--surface)); }
  .align[class*="al-p"], .align[class*="al-n"] { border-color: transparent; }
  .align[class*="al-p3"] .align-rel, .align[class*="al-p4"] .align-rel,
  .align[class*="al-n3"] .align-rel, .align[class*="al-n4"] .align-rel,
  .align.al-p3 b, .align.al-p4 b, .align.al-n3 b, .align.al-n4 b { color: var(--text); }
  .align-none { display: inline-block; padding: 0 6px; font-size: 12px; font-weight: 600; color: var(--muted); }
  .align-key .align { cursor: default; }
  .judge-chip:hover { text-decoration: none; }
  .judge-note { font-size: 12px; margin-left: 4px; }
  .jstart { border-left: 2px solid var(--line-strong); }
  td.marks span { white-space: nowrap; font-variant-numeric: tabular-nums; }
  tr.stripe td { background: var(--surface-2); }
  /* the dancer arrived from: a faint accent wash, an edge marker, their own name set heavier */
  tr.hl td { background-color: color-mix(in srgb, var(--accent) 5%, var(--surface)); }
  tr.hl td:first-child { box-shadow: inset 2px 0 0 var(--accent); }
  td.me a { font-weight: 650; }
  .role-leader { color: var(--lead); }
  .role-follower { color: var(--follow); }
  .role-switch { color: var(--switch); }
  .wide { overflow-x: auto; max-width: 100%; }
  .wide th { position: static; }
  details { margin-bottom: 14px; font-size: 13px; }
  details > summary { cursor: pointer; color: var(--muted); }
  details.section { font-size: 14px; }
  pre { background: var(--surface-2); border: 1px solid var(--line); border-radius: var(--radius-sm); padding: 12px; overflow-x: auto; font-size: 12px; }

  /* page heads */
  .page-head { margin: 4px 0 22px; }
  .page-head h1 { margin-top: 2px; }
  .eyebrow { font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: .08em; color: var(--muted); }
  .editions { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin-top: 14px; }
  .chip-link { padding: 3px 10px; border-radius: 999px; font-size: 12.5px; background: var(--surface); border: 1px solid var(--line); color: var(--text); }
  .chip-link:hover { border-color: var(--accent); color: var(--accent); text-decoration: none; }
  .btn { display: inline-flex; align-items: center; height: 28px; padding: 0 12px; border-radius: 8px; font-size: 12.5px; font-weight: 600;
    background: var(--surface); border: 1px solid var(--line); color: var(--text); }
  .btn:hover { border-color: var(--accent); color: var(--accent); text-decoration: none; }
  .btn-sm { height: 24px; padding: 0 9px; font-size: 12px; border-radius: 7px; white-space: nowrap; vertical-align: middle; }
  h3 .btn-sm { margin-left: 6px; font-weight: 600; text-transform: none; }
  .src { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }

  /* cards, pills */
  .card { background: var(--surface); border: 1px solid var(--line); border-radius: 18px; box-shadow: var(--shadow); }
  .pill { display: inline-flex; align-items: center; height: 24px; padding: 0 10px; border-radius: 999px; font-size: 12px; font-weight: 600;
    background: var(--accent-soft); color: var(--accent); }
  .pill-muted { background: var(--surface-2); color: var(--muted); border: 1px solid var(--line); font-weight: 500; }
  .pill-warn { background: var(--warn-soft); color: var(--warn); }
  .callout { margin: 16px 0 0; padding: 12px 14px; border-radius: 10px; background: var(--warn-soft); color: var(--warn); font-size: 13px; }

  /* dancer profile */
  .profile { padding: 24px; margin-bottom: 8px; }
  .profile-head { display: flex; gap: 18px; align-items: center; }
  .avatar { flex: none; width: 64px; height: 64px; border-radius: 50%; display: grid; place-items: center; font-size: 28px; font-weight: 700;
    color: #fff; background: var(--muted); }
  .avatar-leader { background: linear-gradient(135deg, #2bb5a8, #0f8f86); }
  .avatar-follower { background: linear-gradient(135deg, #f4a08b, #e0705a); }
  .profile-sub { display: flex; flex-wrap: wrap; gap: 6px 14px; align-items: center; margin-top: 8px; color: var(--muted); font-size: 13px; }
  .chart-card { margin-top: 22px; padding: 18px 18px 12px; background: var(--surface-2); border: 1px solid var(--line); border-radius: var(--radius); }
  .chart-title { display: flex; justify-content: space-between; font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: .05em; color: var(--muted); margin-bottom: 6px; }
  svg.chart { width: 100%; height: auto; display: block; }
  svg.chart .grid { stroke: var(--line); stroke-width: 1; }
  svg.chart .axis { fill: var(--muted); font-size: 13px; font-family: inherit; }
  svg.chart circle { transition: r .1s; }
  svg.chart circle:hover { r: 6; }
  .chips { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
  .chip { display: inline-flex; gap: 6px; align-items: center; padding: 4px 10px; border-radius: 999px; font-size: 12.5px;
    background: color-mix(in srgb, var(--c) 14%, transparent); color: var(--text); }
  .chip { color: color-mix(in srgb, var(--c) 78%, var(--text)); font-weight: 600; }
  .chip b { color: var(--text); margin-left: 2px; }
  td .chip { padding: 2px 9px; font-size: 12px; white-space: nowrap; }
  .seg { display: inline-flex; padding: 3px; background: var(--surface); border: 1px solid var(--line); border-radius: 10px; margin-bottom: 12px; }
  .seg-btn { font: inherit; font-size: 12.5px; font-weight: 600; border: 0; background: transparent; color: var(--muted); padding: 6px 12px; border-radius: 7px; cursor: pointer; }
  .seg-btn.on { background: var(--accent-soft); color: var(--accent); }
  .stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); gap: 1px; margin-top: 18px;
    background: var(--line); border: 1px solid var(--line); border-radius: var(--radius); overflow: hidden; }
  .stat { background: var(--surface); padding: 14px 16px; }
  .stat-n { font-size: 24px; font-weight: 700; letter-spacing: -.02em; font-variant-numeric: tabular-nums; }
  .stat-l { font-size: 12px; color: var(--muted); text-transform: uppercase; letter-spacing: .05em; font-weight: 600; }
  .profile-foot { display: grid; gap: 8px; margin-top: 16px; font-size: 13px; }
  .foot-l { color: var(--muted); font-size: 12px; text-transform: uppercase; letter-spacing: .05em; font-weight: 600; margin-right: 6px; }

  /* home */
  .events-head { display: flex; flex-direction: column; gap: 10px; margin: 12px 0 14px; }
  .events-head .section-title { margin: 0; }
  .years { display: flex; flex-wrap: wrap; gap: 6px; }
  /* the events list's filter pills -- one style for year, WSDC results and issues */
  .year, .sevf, .wsdcf, .regf { font: inherit; font-size: 13px; display: inline-flex; align-items: center; gap: 7px; padding: 4px 11px;
                         border-radius: 999px; border: 1px solid var(--line-strong); background: var(--surface);
                         color: var(--text); cursor: pointer; }
  .year:hover, .sevf:hover, .wsdcf:hover, .regf:hover { border-color: color-mix(in srgb, var(--accent) 45%, var(--line-strong)); }
  .year.on, .sevf.on, .wsdcf.on, .regf.on { background: var(--accent-soft); border-color: color-mix(in srgb, var(--accent) 45%, transparent);
                                  color: var(--accent); }
  .events-wrap { max-width: 900px; margin: 0 auto; }
  table.events { display: table; width: 100%; }
  /* the year pills' "Earlier" menu */
  .year-more-wrap { position: relative; display: inline-flex; }
  .year-more[aria-expanded="true"] { border-color: var(--accent); }
  .year-menu { position: absolute; top: calc(100% + 6px); left: 0; z-index: 40; background: var(--surface);
               border: 1px solid var(--line-strong); border-radius: 12px; box-shadow: 0 10px 30px rgba(15, 23, 42, .14);
               padding: 10px 12px; display: grid; grid-template-columns: auto 1fr; gap: 8px 12px; align-items: start;
               width: max-content; max-width: min(560px, calc(100vw - 32px)); }
  .year-menu[hidden] { display: none; }
  .year-menu .decade { padding-top: 5px; font-size: 11.5px; font-weight: 600; letter-spacing: .06em; color: var(--muted); }
  .year-menu .decade-years { display: flex; flex-wrap: wrap; gap: 5px; }
  .year-menu .year, .year-menu .regf { font-size: 12.5px; padding: 3px 9px; }
  .reg-more[aria-expanded="true"] { border-color: var(--accent); }
  @media (max-width: 720px) { .year-menu { left: auto; right: 0; } }
  /* the events list's filters: a label, then its pills */
  .filter-row { display: grid; grid-template-columns: 104px 1fr; gap: 10px; align-items: start; }
  .filter-label { padding-top: 7px; font-size: 11.5px; font-weight: 600; letter-spacing: .06em; text-transform: uppercase;
                  color: var(--muted); white-space: nowrap; }
  @media (max-width: 720px) { .filter-row { grid-template-columns: 1fr; gap: 4px; } .filter-label { padding-top: 0; } }
  /* the dot filter -- also the legend */
  .sev-filter { display: flex; flex-wrap: wrap; gap: 6px 14px; }
  .sevf .flag { margin: 0; cursor: inherit; }
  .pill-item { display: inline-flex; align-items: center; gap: 6px; }  /* a pill and, beside it, its count */
  .sevf-n { color: var(--muted); font-size: 12.5px; font-variant-numeric: tabular-nums; }
  @media (max-width: 720px) { table.events td.src-pills { white-space: normal; } }
  table.events tr.year-row th { position: sticky; top: 0; background: var(--surface-2); font-size: 13px; text-transform: none;
                                letter-spacing: 0; color: var(--text); }
  table.events td.src-pills { text-align: right; white-space: nowrap; }
  table.events td.src-pills .pill { margin-left: 4px; }
  @media (max-width: 720px) { main { padding: 18px 14px 60px; } .topbar-in { padding: 10px 14px; gap: 10px; grid-template-columns: auto 1fr auto; } .brand span { display: none; } }
</style>
<body>
<div class="topbar"><div class="topbar-in">
  <a class="brand" href="/" aria-label="WSDC Lookup, home"><img class="brand-logo" src="/wsdc_logo.png" alt="WSDC"><span class="brand-word">Lookup</span></a>
  <form method="get" action="/go" id="lookup-form" autocomplete="off" class="search-box">
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>
    <input type="text" id="q" name="q" placeholder="Search an event, a dancer or a WSDC id" {{ "autofocus" if not title }}>
    <div class="suggestions" id="suggestions"></div>
  </form>
  <button type="button" class="theme-toggle" id="theme-toggle" aria-label="Switch to dark mode" title="Switch to dark mode">
    <svg class="icon-moon" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20.5 14.5A8.5 8.5 0 0 1 9.5 3.5a8.5 8.5 0 1 0 11 11z"/></svg>
    <svg class="icon-sun" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="4.2"/><path d="M12 2.5v2.2M12 19.3v2.2M4.6 4.6l1.6 1.6M17.8 17.8l1.6 1.6M2.5 12h2.2M19.3 12h2.2M4.6 19.4l1.6-1.6M17.8 6.2l1.6-1.6"/></svg>
  </button>
  <script>
  (function () {  // light <-> dark; starts from the computer's setting until chosen
    var btn = document.getElementById("theme-toggle"), root = document.documentElement;
    var media = window.matchMedia("(prefers-color-scheme: dark)");
    function current() { return root.dataset.theme || (media.matches ? "dark" : "light"); }
    function label() {
      var next = current() === "dark" ? "light" : "dark";
      btn.setAttribute("aria-label", "Switch to " + next + " mode"); btn.title = "Switch to " + next + " mode";
      btn.classList.toggle("is-dark", current() === "dark");
    }
    btn.addEventListener("click", function () {
      root.dataset.theme = current() === "dark" ? "light" : "dark";
      try { localStorage.setItem("lookupTheme", root.dataset.theme); } catch (e) {}
      label();
    });
    media.addEventListener("change", label);
    label();
  })();
  </script>
</div></div>
<main>
<div class="crumbs" id="backbar" hidden><a href="#" id="back">&larr; Back</a></div>
<script>
(function () {  // every page: back to wherever the user came from in this app
  var r = document.referrer, bar = document.getElementById("backbar");
  try {
    if (r && new URL(r).origin === location.origin && new URL(r).href !== location.href) {
      bar.hidden = false;
      document.getElementById("back").addEventListener("click", function (e) { e.preventDefault(); history.back(); });
    }
  } catch (e) {}
})();
</script>
{{ body|safe }}
</main>
<div class="tip" id="tip" role="tooltip" hidden></div>
<script>
(function () {  // a flag dot's reasons: on hover, or on tap / keyboard focus
  var tip = document.getElementById("tip"), pinned = null;
  function show(dot) {
    tip.textContent = dot.dataset.tip;
    tip.className = "tip " + (dot.classList.contains("flag-bad") ? "tip-bad" : dot.classList.contains("flag-warn") ? "tip-warn" : "tip-doubt");
    tip.hidden = false;
    var r = dot.getBoundingClientRect(), w = tip.offsetWidth, h = tip.offsetHeight;
    var left = Math.max(8, Math.min(r.left + r.width / 2 - 18, window.innerWidth - w - 8));
    var top = r.bottom + 8 + h > window.innerHeight ? r.top - h - 8 : r.bottom + 8;
    tip.style.left = left + "px"; tip.style.top = top + "px";
  }
  function hide() { tip.hidden = true; pinned = null; }
  document.addEventListener("mouseover", function (e) { var d = e.target.closest && e.target.closest(".flag"); if (d) show(d); });
  document.addEventListener("mouseout", function (e) { if (e.target.closest && e.target.closest(".flag") && !pinned) tip.hidden = true; });
  document.addEventListener("focusin", function (e) { if (e.target.classList && e.target.classList.contains("flag")) show(e.target); });
  document.addEventListener("focusout", function (e) { if (e.target.classList && e.target.classList.contains("flag")) hide(); });
  document.addEventListener("click", function (e) {
    var d = e.target.closest && e.target.closest(".flag");
    if (d) { e.preventDefault(); if (pinned === d) hide(); else { pinned = d; show(d); } } else if (pinned) hide();
  });
  window.addEventListener("scroll", function () { if (!tip.hidden) hide(); }, true);
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") hide(); });
})();
</script>
<script>
(function () {
  var input = document.getElementById("q"), box = document.getElementById("suggestions");
  var items = [], nodes = [], active = -1, timer = null;
  function hide() { box.style.display = "none"; items = []; nodes = []; active = -1; }
  function render(matches) {
    hide(); if (!matches.length) return;
    items = matches; box.innerHTML = ""; var lastKind = null;
    matches.forEach(function (m, i) {
      if (m.kind !== lastKind) {
        var g = document.createElement("div"); g.className = "group";
        g.textContent = m.kind === "event" ? "Events" : "Dancers"; box.appendChild(g); lastKind = m.kind;
      }
      var row = document.createElement("div"); row.className = "item";
      row.textContent = m.label + " ";
      var s = document.createElement("small"); s.textContent = m.detail; row.appendChild(s);
      row.addEventListener("mousedown", function (e) { e.preventDefault(); window.location = m.url; });
      box.appendChild(row); nodes.push(row);
    });
    box.style.display = "block";
  }
  function highlight(i) {
    nodes.forEach(function (n) { n.classList.remove("active"); });
    if (i >= 0 && i < nodes.length) { nodes[i].classList.add("active"); nodes[i].scrollIntoView({ block: "nearest" }); }
  }
  input.addEventListener("input", function () {
    var q = input.value.trim(); clearTimeout(timer);
    if (!q) { hide(); return; }
    timer = setTimeout(function () {
      fetch("/api/search?q=" + encodeURIComponent(q)).then(function (r) { return r.json(); }).then(render).catch(hide);
    }, 150);
  });
  input.addEventListener("keydown", function (e) {
    if (!items.length) return;
    if (e.key === "ArrowDown") { e.preventDefault(); active = Math.min(active + 1, items.length - 1); highlight(active); }
    else if (e.key === "ArrowUp") { e.preventDefault(); active = Math.max(active - 1, 0); highlight(active); }
    else if (e.key === "Enter" && active >= 0) { e.preventDefault(); window.location = items[active].url; }
    else if (e.key === "Escape") { hide(); }
  });
  input.addEventListener("blur", function () { setTimeout(hide, 100); });
})();
</script>
"""


def judge_link(name, ids, tip=None):
    """A judge's name as the scoresheet or form writes it, linked to their page's Judging section
    where the name has a WSDC id ([207]). `tip`: more for the hover (their alignment in the round)."""
    from markupsafe import Markup, escape
    w = (ids or {}).get(name)
    if not w:
        return Markup('<span title="%s">%s</span>') % ("%s\n%s" % (name, tip), name) if tip else escape(name)
    return Markup('<a href="%s" title="%s">%s</a>') % (url_for("dancer", id=w, _anchor="judging"),
                                                    "%s · WSDC %s%s" % (WSDC_NAME.get(w, name), w, "\n" + tip if tip else ""), name)


def dancer_link(identity, name):
    """A name linked to that dancer's page -- unless hidden or unknown."""
    from markupsafe import Markup, escape
    if not name:
        return ""
    if not identity or identity == "redacted":
        return escape(name)
    link = Markup('<a href="%s">%s</a>') % (url_for("dancer", id=identity), name)
    if identity.startswith("n:"):  # a name no WSDC dancer has
        link += Markup(' <span class="muted no-id">(no WSDC id)</span>')
    elif identity.startswith("ambiguous:"):  # a name 2+ WSDC dancers have; it isn't known which
        link += Markup(' <span class="muted no-id" title="2 or more WSDC dancers have this name">(ambiguous)</span>')
    return link


SCRATCH = "(scratched?)"  # a likely scratch: shown on the dancer's own page only


def flag_dot(*flag_lists, who=None, summary=False, scratches=False):
    """A dot for the irregularities in these rows' flags (FLAG_RULES): red if the
    sources disagree on a row with WSDC data, yellow if they disagree elsewhere, grey
    if only something worth knowing -- the most serious one present; hovering lists them.
    `who` names each list's dancer, for a dot covering both of a couple: each reason
    then says whose row it's on. A flag may carry detail lines ("severity|summary|lines"):
    a row's dot shows them; summary=True (a competition's or event's dot) counts the summary.
    A likely scratch shows only where scratches=True: the dancer's page."""
    from markupsafe import Markup
    counts = Counter()  # (whose: list index if named, severity, line) -> rows
    for i, fl in enumerate(flag_lists):
        label = who[i] if who and i < len(who) and who[i] else None
        for f in fl or ():
            if SCRATCH in f and not scratches:
                continue
            parts = f.split("|", 2)
            sev = parts[0]
            for reason in [parts[1]] if summary or len(parts) < 3 else parts[2].split("\n"):
                counts[(i if label else -1, sev, "%s: %s" % (label, reason) if label else reason)] += 1
    if not counts:
        return ""
    order = {"bad": 0, "warn": 1, "doubt": 2}
    sev = min((k[1] for k in counts), key=lambda v: order.get(v, 3))
    lines = ["%s%s" % (line, " (%d rows)" % n if n > 1 else "")  # one dancer's reasons together, red first
             for (_, _, line), n in sorted(counts.items(), key=lambda kv: (kv[0][0], order.get(kv[0][1], 3), -kv[1], kv[0][2]))]
    return Markup('<span class="flag flag-%s" tabindex="0" role="button" data-tip="%s" aria-label="%s"></span>') % (
        sev, "\n".join(lines), "; ".join(lines))


def with_wsdc_place(info, row):
    """row_info with WSDC's place added to its result section where it differs from the
    scoresheet's -- results keeps both as columns ([153]), the Notes show the difference."""
    sp, wp = row.get("_place", row.get("place")), row.get("wsdc_place")
    if sp and wp and str(sp) != str(wp):
        info.setdefault("result", {})["wsdc_place"] = wp
    return info


# a row's origin ([148]/[149]), shortened for a Notes cell; the usual ones (on the page
# and the sheet; on the sheet, listed by the page in a later round) get none
ORIGIN_LABELS = [
    ("the page publishes no results for this round", "sheet only (the page publishes no results for this round)"),
    ("scoresheet only", "sheet only (not on the page)"),
    ("leaves out dancers with no marks", "page only (the sheet omits dancers with no marks)"),
    ("tied for the round's last place", "page only, tied last (likely didn't dance)"),
    ("on the page only", "page only (not on the sheet)"),
    ("carried forward", "carried forward from a later round"),
    ("name different partners", "the sheet names a different partner"),
    ("name from the round's scoresheet", "name from the sheet (the page hides it)"),
    ("name from the page; the scoresheet hides it", "name from the page (the sheet hides it)"),
    ("blurred", "blurred on the page"),
]


def origin_labels(method):
    out = []
    for key, label in ORIGIN_LABELS:
        # one label per kind: the most specific "sheet only" / "page only" wins
        if key in (method or "") and not any(x.split(" (")[0].split(",")[0] == label.split(" (")[0].split(",")[0] for x in out):
            out.append(label)
    return out


def place_note(res):
    """Where the place comes from, when the source didn't print it ([155])."""
    ps = res.get("place_source") or ""
    return "" if not ps or ps in ("results page", "scoresheet") else "place: %s" % ps


def row_cell_note(info):
    """The row-specific part of row_info for a table cell: WSDC's place
    differing, a tie or place from WSDC, field size from WSDC, possible other
    identities. Role and round notes go under the round's heading instead."""
    out = origin_labels(info.get("source", {}).get("method"))
    res = info.get("result", {})
    if place_note(res):
        out.append(place_note(res))
    if res.get("wsdc_place") and str(res["wsdc_place"]).isdigit():
        out.append("WSDC place %s" % res["wsdc_place"])
    if res.get("page_place"):
        out.append("page place %s" % res["page_place"])
    if res.get("tie_break_place"):
        out.append("%s: %s" % (res.get("method", "tie broken"), res["tie_break_place"]))
    elif res.get("method") and "disagree" not in res["method"]:
        out.append(res["method"] + (" (\"%s\")" % res["page_note"] if res.get("page_note") else ""))
    if res.get("total_competitors_wsdc"):
        out.append("WSDC records %s finalists" % res["total_competitors_wsdc"])
    if res.get("page_callback"):
        out.append("page callback %s" % res["page_callback"])
    if res.get("next_round"):
        out.append(res["next_round"])
    if res.get("place_range"):
        out.append("tied %s on the scoresheet" % res["place_range"])
    src = info.get("source", {})
    if src.get("page_name"):
        out.append("page: %s" % src["page_name"])
    if src.get("page_text"):
        out.append("page: %s" % src["page_text"])
    if src.get("sheet_text"):
        out.append("scoresheet: %s" % src["sheet_text"])
    alts = info.get("identity", {}).get("alternatives")
    if alts:
        out.append("may be " + ", ".join("%s (%s)" % (identity_name(a["wscid"]), ", ".join(
            x["reason"].replace("_", " ") for x in a["reasons"])) for a in alts))
    return "; ".join(out)


def couple_note(lead, follow):
    """Both partners' notes in one cell; a note they share is shown once."""
    notes = [(side, x["_note"]) for side, x in (("L", lead), ("F", follow)) if x and x.get("_note")]
    if len({n for _, n in notes}) <= 1:
        return notes[0][1] if notes else ""
    return "; ".join("%s: %s" % kv for kv in notes)


def row_notes(row_info):
    """A short line from row_info's result, role and round sections (DECISIONS.md [145])."""
    out = []
    res = row_info.get("result", {})
    if place_note(res):
        out.append(place_note(res))
    if res.get("wsdc_place"):
        out.append("WSDC place %s" % res["wsdc_place"])
    if res.get("page_place"):
        out.append("page place %s" % res["page_place"])
    if res.get("page_callback"):
        out.append("page callback %s" % res["page_callback"])
    if res.get("next_round"):
        out.append(res["next_round"])
    if res.get("place_range"):
        out.append("tied %s on the scoresheet" % res["place_range"])
    if res.get("tie_break_place"):
        out.append("tie broken: %s" % res["tie_break_place"])
    if res.get("total_competitors_wsdc"):
        out.append("WSDC records %s finalists" % res["total_competitors_wsdc"])
    if row_info.get("source", {}).get("page_name"):
        out.append("page: %s" % row_info["source"]["page_name"])
    if row_info.get("source", {}).get("sheet_text"):
        out.append("scoresheet: %s" % row_info["source"]["sheet_text"])
    for name in ("result", "role", "round", "source"):
        method = row_info.get(name, {}).get("method")
        if method:
            out.append("%s: %s" % (name, method))
    return "; ".join(out)


def identity_name(identity):
    """A dancer's name for an identity -- WSDC's registered name, or an
    unresolved name as scraped -- else the identity itself."""
    d = DANCERS_BY_ID.get(identity)
    return d["name"] if d and d["name"] else identity


def role_class(role):
    """CSS class colouring a role: leader blue, follower red, switch purple."""
    word = (role or "").split()[0].lower() if role else ""
    return {"leader": "role-leader", "follower": "role-follower", "switch": "role-switch"}.get(word, "")


def role_tag(role, side=None):
    """A role in its colour; a Pro-Am row adds its side: "leader (pro)", "follower (am)"."""
    from markupsafe import Markup, escape
    if not role:
        return ""
    cls = role_class(role)
    label = "%s (%s)" % (role, {"amateur": "am", "pro": "pro"}[side]) if side in ("amateur", "pro") else role
    return Markup('<span class="%s">%s</span>') % (cls, label) if cls else escape(label)


def render_page(title, body_template=None, body=None, **ctx):
    if body is None:
        body = render_template_string(body_template, dancer_link=dancer_link, role_tag=role_tag,
                                      role_class=role_class, identity_name=identity_name, unresolved=unresolved,
                                      division_pill=division_pill, flag_dot=flag_dot, event_flags=EVENT_FLAGS,
                                      judge_link=judge_link, alignment_chip=alignment_chip, tier_pill=tier_pill,
                                      tier_cell=tier_cell, entrants_tiers=entrants_tiers, **ctx)
    return render_template_string(LAYOUT, title=title, body=body)


@app.route("/wsdc_logo.png")
def logo():
    path = os.path.join(HERE, "wsdc_logo.png")
    if not os.path.exists(path):  # optional: without it the header shows its alt text, "WSDC"
        return "", 404
    return send_file(path, max_age=86400)


@app.route("/")
def index():
    years = OrderedDict()  # newest first; undated last
    for e in sorted(EVENTS, key=lambda e: (-e["ord"], e["name_lower"])):
        years.setdefault(e["date"][-4:] if e["date"] else "Undated", []).append(e)
    this_year = str(datetime.date.today().year)
    shown = this_year if this_year in years else next(iter(years), "")  # the current year, else the newest
    # the most recent years as pills; the rest in the "Earlier" menu, by decade ("Undated" last)
    dated = [y for y in years if y != "Undated"]
    recent = dated[:RECENT_YEARS]
    if shown not in recent and shown in dated:
        recent = dated[:RECENT_YEARS - 1] + [shown]
    earlier = OrderedDict()
    for y in dated:
        if y not in recent:
            earlier.setdefault("%s0s" % y[:3], []).append(y)
    if "Undated" in years:
        earlier.setdefault("", []).append("Undated")
    # the Region filter: each region, and its sub-regions for the menu, most events first
    subs = OrderedDict((r, Counter()) for r in REGION_ORDER)
    for e in EVENTS:
        region, sub, _ = edition_region(e["id"])
        e["region"], e["subregion"] = region or "", sub or ""
        if sub:
            subs.setdefault(region, Counter())[sub] += 1
    regions = [(r, [s for s, _ in c.most_common()]) for r, c in subs.items() if c]
    return render_page(None, HOME_BODY, years=years, shown=shown, recent=recent, earlier=earlier,
                       sev=event_severity(), sev_filters=SEV_FILTERS, regions=regions)


RECENT_YEARS = 6  # year pills on the events list; older years are in its "Earlier" menu


# the events list's dot filter, which is its legend too: (severity, label, what it means)
SEV_FILTERS = [
    ("bad", "Source and WSDC disagree", "Red: the source and WSDC's own results disagree."),
    ("warn", "Source issue", "Yellow: an issue within the source, such as its page and scoresheet disagreeing."),
    ("doubt", "Minor source issue", "Grey: a minor source issue, such as an uncertain identity."),
    ("none", "No issues", "No issues: nothing flagged."),
]


def event_severity():
    """event id -> its most serious dot: bad / warn / doubt, else none."""
    order = {"bad": 0, "warn": 1, "doubt": 2}
    out = {}
    for eid, flags in EVENT_FLAGS.items():
        sevs = [f.split("|", 1)[0] for f in flags if SCRATCH not in f]  # scratches: the dancer's page only
        if sevs:
            out[eid] = min(sevs, key=lambda v: order.get(v, 3))
    return out


HOME_BODY = """
<div class="events-wrap">
<div class="events-head">
  <h2 class="section-title">Events <small class="meta" id="ev-count">{{ years[shown]|length if shown else 0 }}</small></h2>
  <div class="filter-row"><span class="filter-label" id="fl-year">Year</span>
  <div class="years" role="group" aria-labelledby="fl-year" data-default="{{ shown }}">
    <button type="button" class="year" data-year="all">All</button>
    {% for y in recent %}<button type="button" class="year{{ ' on' if y == shown }}" data-year="{{ y }}">{{ y }}</button>{% endfor %}
    {% if earlier %}<span class="year-more-wrap">
      <button type="button" class="year year-more" aria-haspopup="true" aria-expanded="false" aria-controls="year-menu"><span class="year-more-label">Earlier</span> <span aria-hidden="true">&#9662;</span></button>
      <div class="year-menu" id="year-menu" role="menu" hidden>
        {% for decade, ys in earlier.items() %}<div class="decade">{{ decade }}</div>
        <div class="decade-years">{% for y in ys %}<button type="button" class="year" role="menuitem" data-year="{{ y }}">{{ y }}</button>{% endfor %}</div>{% endfor %}
      </div>
    </span>{% endif %}
  </div>
  </div>
  <div class="filter-row"><span class="filter-label" id="fl-wsdc">WSDC results</span>
  <div class="sev-filter" role="group" aria-labelledby="fl-wsdc">
    <span class="pill-item"><button type="button" class="wsdcf" data-wsdc="all" aria-pressed="false">All</button><span class="sevf-n"></span></span>
    <span class="pill-item"><button type="button" class="wsdcf on" data-wsdc="yes" aria-pressed="true">With WSDC results</button><span class="sevf-n"></span></span>
    <span class="pill-item"><button type="button" class="wsdcf" data-wsdc="no" aria-pressed="false">Without WSDC results</button><span class="sevf-n"></span></span>
  </div>
  </div>
  {% if regions %}<div class="filter-row"><span class="filter-label" id="fl-reg">Region</span>
  <div class="sev-filter" role="group" aria-labelledby="fl-reg">
    <span class="pill-item"><button type="button" class="regf on" data-reg="" aria-pressed="true">All</button><span class="sevf-n"></span></span>
    {% for r, subs in regions %}<span class="pill-item"><button type="button" class="regf" data-reg="{{ r }}" aria-pressed="false">{{ r }}</button><span class="sevf-n"></span></span>{% endfor %}
    <span class="year-more-wrap">
      <button type="button" class="regf reg-more" aria-haspopup="true" aria-expanded="false" aria-controls="reg-menu"><span class="reg-more-label">Sub-region</span> <span aria-hidden="true">&#9662;</span></button>
      <div class="year-menu" id="reg-menu" role="menu" hidden>
        {% for r, subs in regions %}<div class="decade">{{ r }}</div>
        <div class="decade-years">{% for x in subs %}<button type="button" class="regf" role="menuitem" data-reg="{{ x }}">{{ x }}</button>{% endfor %}</div>{% endfor %}
      </div>
    </span>
  </div>
  </div>{% endif %}
  <div class="filter-row"><span class="filter-label" id="fl-dot">Issues</span>
  <div class="sev-filter" role="group" aria-labelledby="fl-dot">
    <span class="pill-item"><button type="button" class="sevf on" data-sev="" aria-pressed="true">All</button><span class="sevf-n"></span></span>
    {% for key, label, about in sev_filters %}<span class="pill-item"><button type="button" class="sevf" data-sev="{{ key }}" aria-pressed="false">{% if key != 'none' %}<span class="flag flag-{{ key }}" data-tip="{{ about }}&#10;Hover any dot in the list for the reasons."></span>{% endif %}{{ label }}</button><span class="sevf-n"></span></span>{% endfor %}
  </div>
  </div>
</div>
<table class="events">
  {% for y, evs in years.items() %}
  <tbody data-year="{{ y }}"{{ ' hidden' if y != shown }}>
    <tr class="year-row"><th colspan="3">{{ y }} <span class="muted">· <span class="yr-n">{{ evs|length }}</span></span></th></tr>
    {% for e in evs %}
    <tr data-sev="{{ sev.get(e.id, 'none') }}" data-wsdc="{{ 'yes' if 'wsdc' in e.sources.split(', ') else 'no' }}" data-region="{{ e.region }}" data-subregion="{{ e.subregion }}"><td class="nowrap muted">{{ e.date[:-5] if e.date else "" }}</td>
        <td><a href="{{ url_for('event', id=e.id) }}">{{ e.name }}</a>{{ flag_dot(event_flags.get(e.id), summary=True) }}</td>
        <td class="src-pills">{% for src in e.sources.split(", ") %}<span class="pill pill-muted">{{ src }}</span>{% endfor %}</td></tr>
    {% endfor %}
    <tr class="empty-row" hidden><td colspan="3" class="muted">No {{ y }} events match these filters.</td></tr>
  </tbody>
  {% endfor %}
</table>
</div>
<script>
(function () {  // one year (the current one first) or all of them; events with WSDC results (the
  // default), without, or all; optionally one kind of dot. Remembered in the address as
  // year:dot:wsdc, defaults left out -- #2019, #2019:bad, #all:warn, #:warn:no, #::all
  var btns = document.querySelectorAll(".year"), sevs = document.querySelectorAll(".sevf");
  var wsdcs = document.querySelectorAll(".wsdcf"), bodies = document.querySelectorAll("table.events tbody");
  var count = document.getElementById("ev-count"), dflt = document.querySelector(".years").dataset.default;
  var regs = document.querySelectorAll(".regf[data-reg]");
  var year = dflt, sev = "", wsdc = "yes", reg = "";  // reg: a region or a sub-region's name; "" all
  function press(list, attr, value) {
    list.forEach(function (b) { var on = b.dataset[attr] === value; b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); });
  }
  var more = document.querySelector(".year-more"), menu = document.getElementById("year-menu");
  function render() {
    btns.forEach(function (b) { b.classList.toggle("on", b.dataset.year === year); });
    if (more) {  // an older year chosen from the menu shows on the menu's own pill
      var older = !!menu.querySelector('.year[data-year="' + year + '"]');
      more.classList.toggle("on", older);
      more.querySelector(".year-more-label").textContent = older ? year : "Earlier";
    }
    press(sevs, "sev", sev);
    press(wsdcs, "wsdc", wsdc);
    press(regs, "reg", reg);
    var regMore = document.querySelector(".reg-more");
    if (regMore) {  // a sub-region chosen from the menu shows on the menu's own pill
      var isSub = !!document.querySelector('#reg-menu .regf[data-reg="' + CSS.escape(reg) + '"]');
      regMore.classList.toggle("on", isSub);
      regMore.querySelector(".reg-more-label").textContent = isSub ? reg : "Sub-region";
    }
    var all = year === "all", n = {"": 0}, w = {yes: 0, no: 0, all: 0}, g = {"": 0}, total = 0;
    bodies.forEach(function (t) {
      t.hidden = !all && t.dataset.year !== year;
      if (t.hidden) return;
      var rows = t.querySelectorAll("tr[data-sev]"), shown = 0;
      rows.forEach(function (r) {
        var okW = wsdc === "all" || r.dataset.wsdc === wsdc, okS = !sev || r.dataset.sev === sev;
        var okR = !reg || r.dataset.region === reg || r.dataset.subregion === reg;
        // each filter's counts: within the other filters
        if (okW && okR) { n[""]++; n[r.dataset.sev] = (n[r.dataset.sev] || 0) + 1; }
        if (okS && okR) { w.all++; w[r.dataset.wsdc]++; }
        if (okW && okS) { g[""]++; if (r.dataset.region) g[r.dataset.region] = (g[r.dataset.region] || 0) + 1; }
        r.hidden = !(okW && okS && okR);
        if (!r.hidden) shown++;
      });
      t.querySelector(".yr-n").textContent = shown;
      t.querySelector(".empty-row").hidden = shown > 0 || all;
      if (all && !shown) t.hidden = true;  // all years: a year with none of this kind of dot is left out
      total += shown;
    });
    sevs.forEach(function (b) { b.parentNode.querySelector(".sevf-n").textContent = n[b.dataset.sev] || 0; });
    wsdcs.forEach(function (b) { b.parentNode.querySelector(".sevf-n").textContent = w[b.dataset.wsdc] || 0; });
    regs.forEach(function (b) { var c = b.parentNode.querySelector(".sevf-n"); if (c) c.textContent = g[b.dataset.reg] || 0; });
    count.textContent = total;
    // year:dot:wsdc:region, trailing defaults left out
    var parts = [year === dflt ? "" : year, sev, wsdc === "yes" ? "" : wsdc, reg];
    while (parts.length && !parts[parts.length - 1]) parts.pop();
    var h = parts.map(encodeURIComponent).join(":");
    history.replaceState(null, "", h ? "#" + h : location.pathname);
  }
  btns.forEach(function (b) {
    if (b === more) return;
    b.addEventListener("click", function () { year = b.dataset.year; closeMenu(); render(); });
  });
  // the "Earlier" menu: opens below its pill; Esc, a click elsewhere or a choice closes it;
  // arrow keys move between years and typing digits jumps to the first year that starts so
  function items() { return Array.prototype.slice.call(menu.querySelectorAll(".year")); }
  function openMenu() { menu.hidden = false; more.setAttribute("aria-expanded", "true");
    (menu.querySelector(".year.on") || items()[0]).focus(); }
  function closeMenu(refocus) { if (!menu || menu.hidden) return; menu.hidden = true;
    more.setAttribute("aria-expanded", "false"); if (refocus) more.focus(); }
  if (more) {
    more.addEventListener("click", function (e) { e.stopPropagation(); menu.hidden ? openMenu() : closeMenu(); });
    document.addEventListener("click", function (e) { if (!menu.hidden && !menu.contains(e.target)) closeMenu(); });
    var typed = "", timer = null;
    menu.addEventListener("keydown", function (e) {
      var list = items(), i = list.indexOf(document.activeElement);
      if (e.key === "Escape") { e.preventDefault(); closeMenu(true); }
      else if (e.key === "ArrowRight" || e.key === "ArrowDown") { e.preventDefault(); list[Math.min(i + 1, list.length - 1)].focus(); }
      else if (e.key === "ArrowLeft" || e.key === "ArrowUp") { e.preventDefault(); list[Math.max(i - 1, 0)].focus(); }
      else if (/^[0-9]$/.test(e.key)) {
        typed += e.key; clearTimeout(timer); timer = setTimeout(function () { typed = ""; }, 900);
        var hit = list.filter(function (b) { return b.dataset.year.indexOf(typed) === 0; })[0];
        if (hit) hit.focus();
      }
    });
  }
  sevs.forEach(function (b) { b.addEventListener("click", function () { sev = b.dataset.sev === sev ? "" : b.dataset.sev; render(); }); });
  wsdcs.forEach(function (b) { b.addEventListener("click", function () { wsdc = b.dataset.wsdc; render(); }); });
  // the Region pills, and the "Sub-region" menu (opens below its pill; Esc or a click elsewhere closes it)
  var regMenu = document.getElementById("reg-menu"), regMoreBtn = document.querySelector(".reg-more");
  function closeReg() { if (regMenu && !regMenu.hidden) { regMenu.hidden = true; regMoreBtn.setAttribute("aria-expanded", "false"); } }
  regs.forEach(function (b) { b.addEventListener("click", function () { reg = b.dataset.reg; closeReg(); render(); }); });
  if (regMoreBtn) {
    regMoreBtn.addEventListener("click", function (e) {
      e.stopPropagation();
      if (regMenu.hidden) { regMenu.hidden = false; regMoreBtn.setAttribute("aria-expanded", "true");
        (regMenu.querySelector(".regf.on") || regMenu.querySelector(".regf")).focus(); } else closeReg();
    });
    document.addEventListener("click", function (e) { if (!regMenu.contains(e.target)) closeReg(); });
    regMenu.addEventListener("keydown", function (e) { if (e.key === "Escape") { e.preventDefault(); closeReg(); regMoreBtn.focus(); } });
  }
  var h = location.hash.slice(1).split(":").map(function (x) { try { return decodeURIComponent(x); } catch (err) { return x; } });
  if (h[0] && document.querySelector('.year[data-year="' + h[0] + '"]')) year = h[0];
  if (h[1] && document.querySelector('.sevf[data-sev="' + h[1] + '"]')) sev = h[1];
  if (h[2] && document.querySelector('.wsdcf[data-wsdc="' + h[2] + '"]')) wsdc = h[2];
  if (h[3] && document.querySelector('.regf[data-reg="' + CSS.escape(h[3]) + '"]')) reg = h[3];
  render();
})();
</script>
"""


def find_free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def port_free(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


if __name__ == "__main__":
    port = ARGS.port if port_free(ARGS.port) else find_free_port()
    url = "http://127.0.0.1:%d/" % port
    print("Open %s  (Ctrl+C to stop)" % url, flush=True)
    if not ARGS.no_browser:
        threading.Timer(1.0, webbrowser.open, [url]).start()
    # this machine only; debug mode (code runs from its error pages) is opt-in
    app.run(host="127.0.0.1", port=port, debug=ARGS.debug, use_reloader=False)
