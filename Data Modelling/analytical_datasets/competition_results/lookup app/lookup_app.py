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
  wsdc_dancers.parquet / .csv        optional: WSDC's registered names, so
                                     search finds every WSDC dancer by name
  wsdc_aliases.csv                   optional: other names a dancer goes by
Looked for in --data (default: this file's folder, the folder above it -- the
Competition Results folder -- then the current folder);
--results points at the results file directly. Run inside the repo with no
data alongside, it reads the pipeline's own outputs (catalog.py).

Usage:
  python lookup_app.py                          # data here or in the folder above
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
from flask import Flask, jsonify, redirect, render_template_string, request, url_for

HERE = os.path.dirname(os.path.abspath(__file__))


def is_wscid(identity):
    """A real WSDC id (digits) -- not n:<name>, ambiguous:<name> (2+ WSDC dancers
    share the name, [159]) or redacted."""
    return bool(identity) and str(identity).isdigit()


def unresolved(identity):
    return str(identity or "").startswith(("n:", "ambiguous:"))


def parse_args():
    ap = argparse.ArgumentParser(description="Competition Results lookup app")
    ap.add_argument("--data", help="folder holding results.parquet (and optionally wsdc_dancers, wsdc_aliases)")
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
    # the app sits in "lookup app/" inside the Competition Results folder: its own
    # folder (WSDC names, aliases), then the dataset's (results)
    folders = [ARGS.data] if ARGS.data else [HERE, os.path.dirname(HERE), os.getcwd()]
    for folder in folders:
        for ext in ("parquet", "csv"):
            p = os.path.join(folder, "%s.%s" % (name, ext))
            if os.path.exists(p):
                return p
    try:  # inside the repo: the pipeline's outputs
        sys.path.insert(0, os.path.join(HERE, "..", "..", "..", ".."))
        import catalog
        if catalog.exists(name):
            return catalog.path(name)
    except (ImportError, KeyError, SystemExit):
        pass
    if required:
        raise SystemExit("can't find %s.parquet or %s.csv in %s -- point --data at the Competition Results "
                         "folder, or --results at the file" % (name, name, " or ".join(folders)))
    return None


def read_sql(path):
    """A DuckDB table expression for a parquet or csv file."""
    quoted = path.replace("'", "''")
    if path.endswith(".parquet"):
        return "read_parquet('%s')" % quoted
    return "read_csv('%s', header = true, sample_size = -1)" % quoted  # types from the whole file, not a sample


def load(name):
    """A dataset's rows as dicts, or [] when it isn't there."""
    path = find_data(name)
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
# every id a row's row_info.identity names as an alternative (DECISIONS.md [133]/[145]), so a
# dancer's page can list the rows that might be theirs too
ALTERNATIVES = []
for rowid, info in CON.execute("SELECT rowid, row_info FROM results WHERE row_info LIKE '%alternatives%'").fetchall():
    for alt in json.loads(info).get("identity", {}).get("alternatives", ()):
        ALTERNATIVES.append((rowid, alt["wscid"], "; ".join(
            x["reason"].replace("_", " ") + (" (%s)" % x["detail"] if x.get("detail") else "") for x in alt["reasons"])))
CON.execute("CREATE TABLE alternatives (row_id BIGINT, alt_id VARCHAR, reasons VARCHAR)")
CON.executemany("INSERT INTO alternatives VALUES (?, ?, ?)", ALTERNATIVES)

# ------------------------------------------------------------------ search

EVENTS = []
for eid, name, date, sources in CON.execute("""
    SELECT event_edition_id, ANY_VALUE(event_edition_name), MIN(event_edition_date),
           STRING_AGG(DISTINCT COALESCE(source, 'wsdc'), ', ' ORDER BY COALESCE(source, 'wsdc'))
    FROM results GROUP BY 1""").fetchall():
    name = name or eid
    EVENTS.append({"id": eid, "name": name, "name_lower": name.lower(), "ord": date.toordinal() if date else 0,
                   "date": date.strftime("%B %Y") if date else "", "sources": sources})
EVENTS_BY_ID = {e["id"]: e for e in EVENTS}

# WSDC's registry (real names behind real ids), plus the provisional n:
# identities results still carries -- those are often what's being hunted
DANCERS = []
for r in load("wsdc_dancers"):
    name = ("%s %s" % (r["first_name"] or "", r["last_name"] or "")).strip()
    if name:
        DANCERS.append({"id": r["wscid"], "name": name, "name_lower": name.lower(), "detail": "WSDC %s" % r["wscid"]})
# without WSDC's registry, a WSDC dancer's name is the one their rows use most
KNOWN = {d["id"] for d in DANCERS}
for ident, name, n in CON.execute("""
    SELECT identity, MODE(competitor_name), COUNT(*) FROM results
    WHERE identity NOT IN ('redacted', '') GROUP BY 1""").fetchall():
    if ident in KNOWN:
        continue
    if is_wscid(ident):
        DANCERS.append({"id": ident, "name": (name or "").title(), "name_lower": (name or "").lower(),
                        "detail": "WSDC %s" % ident})
        continue
    kind = "ambiguous: several WSDC dancers share this name" if ident.startswith("ambiguous:") else "unresolved"
    DANCERS.append({"id": ident, "name": name, "name_lower": (name or "").lower(),
                    "detail": "%s, %d row%s" % (kind, n, "" if n == 1 else "s")})
DANCERS_BY_ID = {d["id"]: d for d in DANCERS}
# names a WSDC dancer goes by besides their registered one (DECISIONS.md [135])
WSDC_ALIASES = {}
for a in load("wsdc_aliases"):
    if a.get("status") == "alias":
        a["wscid"] = str(a["wscid"])
        WSDC_ALIASES.setdefault(a["wscid"], []).append(a)


def _prefix_index(items):
    """2-letter word prefix -> items, so typo matching compares against the
    names that share a word start with the query, not all ~48k."""
    idx = {}
    for x in items:
        for w in x["name_lower"].split():
            idx.setdefault(w[:2], []).append(x)
    return idx


def _exact(items, q):
    """Every word of `q` in the name, in any order."""
    tokens = q.split()
    return [x for x in items if all(t in x["name_lower"] for t in tokens)]


def _fuzzy(index, q, limit):
    """difflib's typo-tolerant matches, closest first, among the names that
    share a word start with the query."""
    cands = {id(x): x for t in q.split() for x in index.get(t[:2], [])}
    scored = []
    for x in cands.values():
        sm = difflib.SequenceMatcher(None, q, x["name_lower"])
        if sm.real_quick_ratio() >= 0.6 and sm.quick_ratio() >= 0.6:
            r = sm.ratio()
            if r >= 0.6:
                scored.append((r, x))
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


@app.route("/api/search")
def api_search():
    out = []
    for kind, x in search(request.args.get("q", "")):
        if kind == "event":
            out.append({"kind": "event", "label": x["name"], "detail": "%s · %s" % (x["date"], x["sources"]),
                        "url": url_for("event", id=x["id"])})
        else:
            out.append({"kind": "dancer", "label": x["name"], "detail": x["detail"],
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
        strftime(event_edition_date, '%B %Y') AS date,
        event_edition_id, event_edition_name AS event,
        COALESCE(source, 'wsdc') AS source,
        COALESCE(raw_division, wsdc_division) AS division,
        wsdc_division, round, role, competitor_name,
        COALESCE(callback, place) AS result, callback, points, total_competitors,
        place || ' of ' || total_competitors AS place,
        partner_name, partner_identity, judge_marks, source_url, results.place AS _place, wsdc_place,
        event_edition_date AS _date, competition_bucket AS bucket,
        identity, row_info{extra}
    FROM results{join}
    WHERE {where}
"""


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
    d = DANCERS_BY_ID.get(ident)
    names = CON.execute("""SELECT competitor_name, COUNT(*) FROM results WHERE identity = ?
                           GROUP BY 1 ORDER BY 2 DESC""", [ident]).fetchall()
    return render_page((d["name"] if d else ident), DANCER_BODY, ident=ident, dancer=d, rows=rows, names=names,
                       entries=entries, possible=possible, possible_entries=possible_entries,
                       aliases=WSDC_ALIASES.get(ident, []), candidates=ambiguous_candidates(ident))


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
        # the whole division's size: its largest round (the first danced, usually) --
        # a final place reads against everyone who entered, "4 of 60", not the final's 15
        size = max([x["total_competitors"] for x in rs if x["total_competitors"]] or [None])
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
                pages[-1][0].append(ROUND_ABBR.get(x["round"], "?"))
            elif x["source_url"]:
                pages.append(([ROUND_ABBR.get(x["round"], "?")], x["source_url"]))
        divisions = list(OrderedDict.fromkeys(x["division"] for x in rs if x["division"]))
        out.append({
            "rows": rs, "first": rs[0], "event_edition_id": rs[0]["event_edition_id"], "event": rs[0]["event"],
            "date": rs[0]["date"], "source": rs[0]["source"], "role": rs[0]["role"],
            "wsdc_division": next((x["wsdc_division"] for x in rs if x["wsdc_division"]), None),
            "divisions": divisions,
            "name": display_name(last["division"], bool(PRO_AM.search(last["division"] or ""))) if len(divisions) > 1
                    else (divisions[0] if divisions else ""),
            "rounds": " · ".join("%s:%s" % (ROUND_ABBR.get(x["round"], "?"),
                                            (x["_place"] or x["wsdc_place"] or "") if x["round"] == "final" else (x["callback"] or "–"))
                                 for x in rs),
            "result": result, "points": (final or last)["points"],
            "partner": next(((x["partner_identity"], x["partner_name"]) for x in [final or last] if x["partner_name"]), None),
            "pages": [(" · ".join(letters), u) for letters, u in pages],
            "notes": "; ".join(OrderedDict.fromkeys(n for x in rs for n in (x.get("_notes") or "").split("; ") if n)),
            "how": (final or last).get("_how", ""), "n_alts": max(x.get("_n_alts", 0) for x in rs),
            "reasons": "; ".join(OrderedDict.fromkeys(x["reasons"] for x in rs if x.get("reasons"))),
        })
    prev, stripe = object(), False
    for e in out:
        e["_first"] = e["event_edition_id"] != prev
        if e["_first"]:
            stripe = not stripe
        e["_stripe"], prev = stripe, e["event_edition_id"]
    return out


DANCER_BODY = """
<h2>{{ dancer.name if dancer else ident }} <small>{{ ident }}</small></h2>
<p class="meta">{{ rows|length }} result{{ '' if rows|length == 1 else 's' }}
  {%- if names|length > 1 %} &middot; recorded as: {% for n, c in names %}{{ n }} ({{ c }}){{ ", " if not loop.last }}{% endfor %}{% endif %}</p>
{% if candidates %}<p class="notes">Ambiguous: {{ candidates|length }} WSDC dancers share this name, and these results don't say which:
  {% for w in candidates %}{{ dancer_link(w, identity_name(w)) }} ({{ w }}){{ ", " if not loop.last }}{% endfor %}.</p>{% endif %}
{% if aliases %}<p class="meta">Aliases: {% for a in aliases %}<b>{{ a.alias }}</b> <small>({{ a.relation }}, {{ a.n_events }} event{{ '' if a.n_events == 1 else 's' }}{% if a.first_year %}, {{ a.first_year }}{% if a.last_year != a.first_year %}&ndash;{{ a.last_year }}{% endif %}{% endif %})</small>{{ ", " if not loop.last }}{% endfor %}</p>{% endif %}
{% macro comp_link(e) %}<a href="{{ url_for('competition', event=e.event_edition_id, source=e.source, division=e.divisions) }}">{{ e.name }}</a>{% endmacro %}
{% macro source_links(e) %}{{ e.source }}{% for letters, u in e.pages %} <a href="{{ u }}" target="_blank" rel="noopener" title="{{ u }}">{{ letters }}</a>{% endfor %}{% endmacro %}
{% if entries %}
<p class="meta">{{ entries|length }} competition{{ '' if entries|length == 1 else 's' }}</p>
<table>
  <tr><th>Date</th><th>Event</th><th>Competition Name</th><th>WSDC Competition</th><th>Role</th><th>Rounds</th><th>Result</th>
      <th>Points</th><th>Partner</th><th>Source</th><th class="dbg" title="row_info.identity: how the id was chosen">Identity</th><th class="dbg" title="row_info: how result, role and round were settled">Notes</th></tr>
  {% for e in entries %}
  <tr class="{{ 'stripe' if e._stripe else '' }}">
    <td>{{ e.date if e._first else "" }}</td>
    <td>{% if e._first %}<a href="{{ url_for('event', id=e.event_edition_id) }}">{{ e.event }}</a>{% endif %}</td>
    <td>{{ comp_link(e) }}</td>
    <td>{{ e.wsdc_division or "" }}</td><td>{{ role_tag(e.role) }}</td>
    <td class="meta">{{ e.rounds }}</td><td>{{ e.result }}</td>
    <td class="num">{{ e.points if e.points is not none else "" }}</td>
    <td>{% if e.partner %}{{ dancer_link(e.partner[0], e.partner[1]) }}{% endif %}</td>
    <td>{{ source_links(e) }}</td>
    <td class="meta dbg">{{ e.how }}{% if e.n_alts %} <span class="warn">+{{ e.n_alts }} alt</span>{% endif %}</td>
    <td class="meta dbg">{{ e.notes }}</td>
  </tr>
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
    <td>{{ comp_link(e) }}{% if e.wsdc_division %} <small class="meta"><b>{{ e.wsdc_division }}</b></small>{% endif %}</td>
    <td>{{ role_tag(e.role) }}</td><td class="meta">{{ e.rounds }}</td><td>{{ e.result }}</td>
    <td>{{ e.first.competitor_name or "" }}</td>
    <td>{{ dancer_link(e.first.identity, identity_name(e.first.identity)) }}</td>
    <td class="notes">{{ e.reasons }}</td>
    <td>{{ source_links(e) }}</td>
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
    ),
    repeats AS (  -- one WSDC id more than once in one non-final round and role
        SELECT src, division, COUNT(*) AS repeated_dancers FROM (
            SELECT src, division FROM r
            WHERE round IS DISTINCT FROM 'final' AND regexp_matches(identity, '^[0-9]+$') AND role IN ('leader', 'follower')
            GROUP BY src, division, round, role, identity HAVING COUNT(*) > 1)
        GROUP BY ALL
    )
    SELECT
        r.src AS source,
        r.division,
        ANY_VALUE(wsdc_division) AS wsdc_division,
        ANY_VALUE(competition_bucket) AS bucket,
        LIST(DISTINCT round) AS rounds,
        LIST(DISTINCT COALESCE(round, '') || ':' || COALESCE(role, '')) AS slots,
        MIN(source_url) AS source_url,
        COUNT(*) AS rows,
        COUNT(judge_marks) AS rows_with_marks,
        COUNT(*) FILTER (WHERE identity LIKE 'n:%' OR identity LIKE 'ambiguous:%') AS unresolved,
        COUNT(*) FILTER (WHERE identity = 'redacted') AS hidden,
        ANY_VALUE(repeats.repeated_dancers) AS repeated_dancers
    FROM r LEFT JOIN repeats USING (src, division)
    GROUP BY r.src, r.division
"""

BUCKET_ORDER = {"wsdc_pointed_leveled": 0, "wsdc_pointed_other": 1, "wsdc_event_other": 2, "non_wsdc_event": 3}
DANCED_ORDER = {"prelim": 0, "quarter": 1, "semi": 2, "final": 3}
LEVEL_ORDER = {lvl: i for i, lvl in enumerate(["Newcomer", "Novice", "Intermediate", "Advanced", "All-Stars", "Champions"])}
# words that name a round or a role rather than the competition itself
ROUND_WORDS = re.compile(r"\b(prelim\w*|quarter[- ]?\w*|semi[- ]?\w*|final\w*|round \d+)\b", re.I)
ROLE_WORDS = re.compile(r"\b(leaders?|followers?|[lf])\b", re.I)
PRO_AM = re.compile(r"pro[\s-]*am", re.I)
# a level's short forms, so "ProAm Int ... Prelims" and "ProAm Intermediate ... Finals" meet
LEVEL_WORDS = {"new": "newcomer", "nov": "novice", "int": "intermediate", "inter": "intermediate",
               "adv": "advanced", "allstar": "all-stars", "allstars": "all-stars", "champ": "champions"}


def competition_key(c):
    """Which competition a division belongs to, so its rounds (and WSDC's
    record of it) sit together: the WSDC division if there is one, otherwise
    the division's name without its round words, levels spelled out. Role
    words go too -- one final takes both roles' prelims -- except in a Pro-Am,
    where the amateur leaders' and followers' contests are two competitions."""
    if c["wsdc_division"]:
        return c["wsdc_division"].lower()
    name = ROUND_WORDS.sub(" ", c["division"] or "")
    if not PRO_AM.search(name):
        name = ROLE_WORDS.sub(" ", name)
    words = re.findall(r"[a-z0-9]+", name.lower().replace("all star", "allstar").replace("all-star", "allstar"))
    words = [LEVEL_WORDS.get(w, w) for w in words]
    return " ".join("leader" if w in ("leaders", "l") else "follower" if w in ("followers", "f") else w
                    for w in words)


def order_competitions(comps):
    """By bucket, then level (newcomer -> champions) or name, then each
    competition's rounds in the order they're danced, WSDC's record last."""
    for c in comps:
        c["rounds"] = sorted((x for x in c["rounds"] if x), key=lambda x: DANCED_ORDER.get(x, 9))
        c["_key"] = competition_key(c)
    comps.sort(key=lambda c: (BUCKET_ORDER.get(c["bucket"], 9), LEVEL_ORDER.get(c["wsdc_division"], 99),
                              c["_key"], c["source"] == "wsdc",
                              min([DANCED_ORDER.get(x, 9) for x in c["rounds"]] or [9]), c["division"] or ""))
    stripe, prev = True, object()
    for c in comps:
        if (c["bucket"], c["_key"]) != prev:
            stripe, prev = not stripe, (c["bucket"], c["_key"])
        c["_stripe"] = stripe
    return comps


def display_name(division, pro_am):
    """A competition's name from one of its divisions: its round words dropped
    ("Jack & Jill Novice Finals" -> "Jack & Jill Novice"), and its role words
    too where its divisions split by role (not a Pro-Am, whose roles are two
    competitions)."""
    name = ROUND_WORDS.sub(" ", division or "")
    if not pro_am:
        name = re.sub(r"\b(leaders?|followers?)\b", " ", name, flags=re.I)
    name = re.sub(r"\s+", " ", name).strip(" -|")
    return name or division


def competition_groups(eid):
    """The event's competitions: one per source per competition_key(), joining the
    divisions a source publishes each round (or role) of one competition under
    (eepro: "Jack & Jill Leader Novice Prelims" ... "Jack & Jill Novice Finals").
    Two divisions join only if they don't both have the same round and role --
    two contests of one level stay two (Simply Adelaide 2024's Novice J&J and
    WSDC Novice J&J). WSDC's unmatched records ride on their scraped final's
    competition."""
    res = CON.execute(COMPETITIONS, [eid])
    cols = [c[0] for c in res.description]
    divs = [dict(zip(cols, r)) for r in res.fetchall()]
    homes = wsdc_homes(eid)
    wsdc_only = {}
    for d in [d for d in divs if d["source"] == "wsdc" and d["wsdc_division"] in homes]:
        wsdc_only[homes[d["wsdc_division"]]] = d["rows"]
        divs.remove(d)
    groups = []
    for d in sorted(divs, key=lambda d: (d["source"], min([DANCED_ORDER.get(x, 9) for x in d["rounds"]] or [9]),
                                         d["division"] or "")):
        key = competition_key(d)
        g = next((g for g in groups if g["source"] == d["source"] and g["_key"] == key
                  and not g["_slots"] & set(d["slots"])), None)
        if g is None:
            g = {"source": d["source"], "_key": key, "_slots": set(), "parts": [], "wsdc_division": d["wsdc_division"],
                 "bucket": d["bucket"]}
            groups.append(g)
        g["parts"].append(d)
        g["_slots"] |= set(d["slots"])
    for g in groups:
        parts = g["parts"]
        g["divisions"] = [p["division"] for p in parts]
        g["rounds"] = sorted({x for p in parts for x in p["rounds"]}, key=lambda x: DANCED_ORDER.get(x, 9))
        last = max(parts, key=lambda p: max([DANCED_ORDER.get(x, 9) for x in p["rounds"]] or [0]))
        g["division"] = display_name(last["division"], bool(PRO_AM.search(last["division"] or ""))) \
            if len(parts) > 1 else last["division"]
        g["source_url"] = last["source_url"] or next((p["source_url"] for p in parts if p["source_url"]), None)
        for k in ("rows", "rows_with_marks", "unresolved", "hidden"):
            g[k] = sum(p[k] or 0 for p in parts)
        g["repeated_dancers"] = sum(p["repeated_dancers"] or 0 for p in parts)
        g["wsdc_only"] = sum(wsdc_only.get((g["source"], p["division"]), 0) for p in parts)
    return groups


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


@app.route("/event")
def event():
    eid = request.args.get("id", "").strip()
    ev = EVENTS_BY_ID.get(eid)
    if not ev:
        return render_page(None, body="<p>No event edition %s.</p>" % eid)
    comps = order_competitions(competition_groups(eid))
    others = [e for e in EVENTS if e["id"] != eid and e["name_lower"].rstrip("0123456789 '") ==
              ev["name_lower"].rstrip("0123456789 '")]
    others.sort(key=lambda e: -e["ord"])
    return render_page(ev["name"], EVENT_BODY, ev=ev, comps=comps, others=others)


EVENT_BODY = """
<h2>{{ ev.name }} <small>({{ ev.date }})</small></h2>
<p class="meta">{{ ev.id }} &middot; sources: {{ ev.sources }}
  {% if others %} &middot; other editions: {% for o in others[:12] %}<a href="{{ url_for('event', id=o.id) }}">{{ o.date or o.name }}</a>{{ ", " if not loop.last }}{% endfor %}{% endif %}</p>
<table>
  <tr><th>Division</th><th>WSDC division</th><th>Rounds</th><th>Source</th>
      <th class="dbg">Rows</th><th class="dbg">With marks</th><th class="dbg">Unresolved (n:)</th><th class="dbg">Hidden</th><th class="dbg">Repeated dancers</th>
      <th class="dbg" title="WSDC records no row on the page took -- listed on the competition page">WSDC only</th></tr>
  {% for c in comps %}
  <tr class="{{ 'stripe' if c._stripe else '' }}">
    <td><a href="{{ url_for('competition', event=ev.id, source=c.source, division=c.divisions) }}"
           {% if c.divisions|length > 1 %}title="{{ c.divisions|join('&#10;') }}"{% endif %}>{{ c.division }}</a></td>
    <td>{{ c.wsdc_division or "" }}</td><td>{{ c.rounds|join(", ") }}</td>
    <td>{% if c.source_url %}<a href="{{ c.source_url }}" target="_blank" rel="noopener">{{ c.source }}</a>{% else %}{{ c.source }}{% endif %}</td>
    <td class="num dbg">{{ c.rows }}</td>
    <td class="num dbg {{ 'warn' if c.rows_with_marks < c.rows and c.source != 'wsdc' else '' }}">{{ c.rows_with_marks }}</td>
    <td class="num dbg {{ 'warn' if c.unresolved else '' }}">{{ c.unresolved or "" }}</td>
    <td class="num dbg {{ 'warn' if c.hidden else '' }}">{{ c.hidden or "" }}</td>
    <td class="num dbg {{ 'warn' if c.repeated_dancers else '' }}">{{ c.repeated_dancers or "" }}</td>
    <td class="num dbg {{ 'warn' if c.wsdc_only else '' }}">{{ c.wsdc_only or "" }}</td>
  </tr>
  {% endfor %}
</table>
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
        r["_full"] = [r[c] for c in cols]
        rounds.setdefault(r["round"] or "?", []).append(r)
    out = []
    for name, rs in sorted(rounds.items(), key=lambda kv: ROUND_ORDER.get(kv[0], 9)):
        judges, seen, by_role, sizes = [], {}, {}, {}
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
            if is_wscid(r["identity"]):
                seen.setdefault((r["role"], r["identity"]), []).append(r)
            by_role[r["role"]] = by_role.get(r["role"], 0) + 1
            if r["total_competitors"] is not None:
                sizes.setdefault(r["role"], set()).add(r["total_competitors"])
        if name != "final":  # a dancer twice in a final is common, so only flagged in earlier rounds
            for group in seen.values():
                for r in group:
                    r["_repeat"] = len(group) > 1
        notes = []
        for role, sz in sorted(sizes.items(), key=lambda kv: str(kv[0])):
            if len(sz) > 1:
                notes.append("total_competitors varies among %s rows: %s" % (role, sorted(sz)))
            elif name == "final" and role in ("leader", "follower") and max(sz) != by_role[role]:
                notes.append("%d %s rows but total_competitors says %d" % (by_role[role], role, max(sz)))
        repeats = sum(1 for g in seen.values() if len(g) > 1)
        if repeats and name != "final":
            notes.append("%d WSDC id%s more than once (highlighted)" % (repeats, " appears" if repeats == 1 else "s appear"))
        couple = any(r["partner_name"] for r in rs)
        if name in ("prelim", "quarter", "semi") and not couple:
            roles = sorted({r["role"] for r in rs}, key=lambda x: (ROLE_ORDER.get(x, 9), str(x)))
            groups = [{"role": role, "rows": [r for r in rs if r["role"] == role]} for role in roles]
            for g in groups:
                g["judges"] = [j for j in judges if any(j in r["_marks"] for r in g["rows"])]
        else:
            groups = [{"role": None, "rows": rs, "judges": judges}]
        out.append({
            "name": name, "rows": rs, "judges": judges, "notes": notes, "cols": cols,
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
    ev = EVENTS_BY_ID.get(eid)
    if not ev or not divisions:
        return render_page(None, body="<p>No event edition %s.</p>" % eid)
    homes = wsdc_homes(eid)
    if source == "wsdc" and len(divisions) == 1 and divisions[0] in homes:  # WSDC-only rows live on the scraped final's page
        source, divisions = homes[divisions[0]][0], [homes[divisions[0]][1]]
    # the whole competition the division(s) belong to -- a dancer's row links to one division
    group = next((g for g in competition_groups(eid) if g["source"] == source and set(divisions) <= set(g["divisions"])), None)
    if group and sorted(group["divisions"]) != sorted(divisions):
        return redirect(url_for("competition", event=eid, source=source, division=group["divisions"]))
    division = group["division"] if group else divisions[0]
    rounds = load_rounds(eid, source, divisions)
    wsdc_division = CON.execute("""
        SELECT ANY_VALUE(wsdc_division) FROM results WHERE event_edition_id = ?
          AND COALESCE(source, 'wsdc') = ? AND COALESCE(raw_division, wsdc_division) IN (%s)""" % ", ".join("?" * len(divisions)),
                                [eid, source] + divisions).fetchone()[0]
    wsdc = []
    if wsdc_division:
        res = CON.execute("""
            SELECT role, wsdc_place AS place, points, competitor_name, identity, COALESCE(source, 'wsdc only') AS source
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
                rnd["notes"].append("%d WSDC record%s no row on this page took (listed below the table)"
                                    % (len(only), "" if len(only) == 1 else "s"))
    urls = {u for rnd in rounds for _, u in rnd["pages"]}
    url = next(iter(urls)) if len(urls) == 1 else None  # one page for every round: linked once, at the top
    return render_page(division, COMPETITION_BODY, ev=ev, comp_source=source, division=division,
                       rounds=rounds, wsdc=wsdc, wsdc_division=wsdc_division, source_url=url)


COMPETITION_BODY = """
<div class="crumbs"><a href="{{ url_for('event', id=ev.id) }}">&larr; all competitions at {{ ev.name }}</a></div>
<h2>{{ division }} <small>&middot; {{ comp_source }} &middot; {{ ev.name }} ({{ ev.date }})</small></h2>
{% if source_url %}<p class="meta"><a href="{{ source_url }}" target="_blank" rel="noopener">source page</a></p>{% endif %}
{% for rnd in rounds %}
  <h3>{{ rnd.name }} <small class="meta">&middot; {{ rnd.counts }} &middot; {{ rnd.with_marks }} with marks
    {%- if not source_url %}{% for name, u in rnd.pages %} &middot; <a href="{{ u }}" target="_blank" rel="noopener">{{ name or "source page" }}</a>{% endfor %}{% endif %}</small></h3>
  {% for n in rnd.notes %}<div class="notes">{{ n }}</div>{% endfor %}
  {% for n in rnd.shared_notes %}<div class="meta round-note dbg">{{ n }}</div>{% endfor %}
  {% set final = rnd.name == "final" %}
  {% if rnd.couples %}
  <table>
    <tr>{% if rnd.odd_roles %}<th>Role</th>{% endif %}<th>Place</th><th>Of</th>{% if not final %}<th>Callback</th>{% endif %}
        {% for side in rnd.sides %}<th class="{{ role_class(side) }}">{{ side }}</th><th class="dbg {{ role_class(side) }}">{{ side }} identity</th>{% if final %}<th>{{ side }} pts</th>{% endif %}{% endfor %}
        {% if rnd.proam %}<th>Pro-Am side</th>{% endif %}
        {% for j in rnd.judges %}<th title="{{ j }}">{{ j }}</th>{% endfor %}<th class="dbg">Notes</th></tr>
    {% for c in rnd.couples %}
    <tr>
      {% if rnd.odd_roles %}<td>{{ role_tag(c.role) }}</td>{% endif %}
      <td class="num">{{ c.place or "" }}</td>
      <td class="num">{{ c.total }}</td>
      {% if not final %}<td>{{ c.callback or "" }}</td>{% endif %}
      {% for side, other in [(c.lead, c.follow), (c.follow, c.lead)] %}
        {% if side %}
        <td class="{{ 'repeat' if side._repeat else '' }}">{{ dancer_link(side.identity, side.competitor_name) }}</td>
        <td class="dbg {{ 'unresolved' if unresolved(side.identity) else ('hidden' if side.identity == 'redacted' else '') }}">{{ side.identity or "" }}</td>
        {% else %}
        <td class="unresolved" title="no row of their own in this round">{{ dancer_link(other.partner_identity, other.partner_name) }}</td>
        <td class="unresolved dbg">{{ other.partner_identity or "" }}</td>
        {% endif %}
        {% if final %}<td class="num">{{ side.points if side and side.points is not none else "" }}</td>{% endif %}
      {% endfor %}
      {% if rnd.proam %}<td>{{ c.proam_side }}</td>{% endif %}
      {% for j in rnd.judges %}<td class="mark">{{ c.marks.get(j, "") }}</td>{% endfor %}
      <td class="meta dbg">{{ c.note }}</td>
    </tr>
    {% endfor %}
  </table>
  {% else %}{% for g in rnd.groups %}
  {% set partners = g.rows|selectattr("partner_name")|list|length > 0 %}
  {% if g.role or rnd.groups|length > 1 %}<h4>{{ role_tag(g.role) if g.role else "no role" }} <small class="meta">&middot; {{ g.rows|length }}</small></h4>{% endif %}
  <table>
    <tr>{% if not g.role %}<th>Role</th>{% endif %}<th>Place</th><th>Of</th>{% if not final %}<th>Callback</th>{% endif %}
        <th>Competitor</th><th class="dbg">Identity</th>{% if partners %}<th>Partner</th>{% endif %}
        {% if final %}<th>Points</th>{% endif %}{% if rnd.proam %}<th>Pro-Am side</th>{% endif %}
        {% for j in g.judges %}<th title="{{ j }}">{{ j }}</th>{% endfor %}<th class="dbg">Notes</th></tr>
    {% for r in g.rows %}
    <tr>
      {% if not g.role %}<td>{{ role_tag(r.role) }}</td>{% endif %}
      <td class="num">{{ r.place or "" }}</td>
      <td class="num">{{ r.total_competitors if r.total_competitors is not none else "" }}</td>
      {% if not final %}<td>{{ r.callback or "" }}</td>{% endif %}
      <td class="{{ 'repeat' if r._repeat else '' }}">{{ dancer_link(r.identity, r.competitor_name) }}</td>
      <td class="dbg {{ 'unresolved' if unresolved(r.identity) else ('hidden' if r.identity == 'redacted' else '') }}">{{ r.identity or "" }}</td>
      {% if partners %}<td>{{ dancer_link(r.partner_identity, r.partner_name) }}</td>{% endif %}
      {% if final %}<td class="num">{{ r.points if r.points is not none else "" }}</td>{% endif %}
      {% if rnd.proam %}<td>{{ r.proam_side or "" }}</td>{% endif %}
      {% for j in g.judges %}<td class="mark">{{ r._marks.get(j, "") }}</td>{% endfor %}
      <td class="meta dbg">{{ r._note }}</td>
    </tr>
    {% endfor %}
  </table>
  {% endfor %}{% endif %}
  {% if rnd.wsdc_only %}
  <h4>Only in WSDC's record <small class="meta">&middot; {{ rnd.wsdc_only|length }} not matched to a row above</small></h4>
  <table>
    <tr><th>Role</th><th>Place</th><th>Competitor</th><th>Identity</th><th>Points</th></tr>
    {% for r in rnd.wsdc_only %}
    <tr><td>{{ role_tag(r.role) }}</td><td class="num">{{ r.place or "" }}</td>
        <td class="warn">{{ dancer_link(r.identity, r.competitor_name) }}</td><td>{{ r.identity }}</td>
        <td class="num">{{ r.points if r.points is not none else "" }}</td></tr>
    {% endfor %}
  </table>
  {% endif %}
  <details class="dbg"><summary>Full rows from results ({{ rnd.rows|length }})</summary>
    <div class="wide"><table>
      <tr>{% for col in rnd.cols %}<th>{{ col }}</th>{% endfor %}</tr>
      {% for r in rnd.rows %}<tr>{% for v in r._full %}<td>{{ "" if v is none else v }}</td>{% endfor %}</tr>{% endfor %}
    </table></div>
  </details>
  <details class="dbg"><summary>SQL</summary><pre>{{ rnd.sql }}</pre></details>
{% endfor %}
{% if wsdc %}
  <h3>WSDC's record: {{ wsdc_division }} final</h3>
  <table>
    <tr><th>Role</th><th>Place</th><th>Points</th><th>Competitor</th></tr>
    {% for r in wsdc %}
    <tr><td>{{ role_tag(r.role) }}</td><td class="num">{{ r.place or "" }}</td><td class="num">{{ r.points if r.points is not none else "" }}</td>
        <td>{{ dancer_link(r.identity, r.competitor_name) }}</td></tr>
    {% endfor %}
  </table>
{% endif %}
"""

# ------------------------------------------------------------------ layout

LAYOUT = """
<!doctype html>
<title>{{ title or "Lookup" }}</title>
<style>
  body { font-family: sans-serif; margin: 2rem; }
  a { color: #1a4fa0; }
  header { display: flex; gap: 1.5rem; align-items: center; margin-bottom: 1.5rem; }
  header h1 { font-size: 1.3rem; margin: 0; }
  header h1 a { color: inherit; text-decoration: none; }
  .search-box { position: relative; display: inline-block; }
  input[type=text] { padding: 0.4rem; font-size: 1rem; width: 26rem; box-sizing: border-box; }
  button { padding: 0.4rem 1rem; font-size: 1rem; }
  .suggestions { position: absolute; top: 100%; left: 0; right: 0; z-index: 10; background: #fff;
    border: 1px solid #ccc; border-top: none; max-height: 24rem; overflow-y: auto; display: none; }
  .suggestions .group { padding: 0.3rem 0.6rem; font-size: 0.75rem; color: #777; background: #fafafa;
    text-transform: uppercase; letter-spacing: 0.05em; cursor: default; }
  .suggestions .item { padding: 0.4rem 0.6rem; cursor: pointer; font-size: 0.9rem; }
  .suggestions .item small { color: #777; }
  .suggestions .item:hover, .suggestions .item.active { background: #eef; }
  table { border-collapse: collapse; margin-bottom: 0.5rem; }
  th, td { border: 1px solid #ccc; padding: 0.3rem 0.5rem; text-align: left; font-size: 0.85rem; vertical-align: top; }
  th { background: #f0f0f0; position: sticky; top: 0; }
  td.num { text-align: right; }
  td.mark { text-align: center; }
  .role-leader { color: #1a4fa0; }
  .round-note { margin: 0.1rem 0; font-size: 0.85rem; }
  body:not(.debug) .dbg { display: none; }
  .debug-toggle { margin-left: auto; font-size: 0.9rem; color: #555; cursor: pointer; user-select: none; }
  .role-follower { color: #c0262d; }
  .role-switch { color: #7b3fa8; }
  td.marks span { white-space: nowrap; }
  td.repeat { background: #fde2e2; }
  tr.stripe td { background: #f4f4f4; }
  .unresolved { color: #888; font-style: italic; }
  .hidden { color: #b00; }
  .warn { color: #b00; }
  .meta { color: #555; margin: 0.3rem 0 1rem; }
  .notes { color: #b00; margin: 0.2rem 0; font-size: 0.9rem; }
  h2 small { color: #555; font-weight: normal; }
  h3 { margin: 1.5rem 0 0.2rem; }
  h4 { margin: 0.8rem 0 0.2rem; text-transform: capitalize; }
  h4 small { text-transform: none; font-weight: normal; }
  details { margin-bottom: 1rem; font-size: 0.85rem; }
  details.section { font-size: 1rem; }
  details.section > summary { cursor: pointer; margin: 1.5rem 0 0.2rem; }
  details.section > summary h3 { display: inline; margin: 0; }
  .wide { overflow-x: auto; max-width: 100%; }
  .wide th { position: static; }
  pre { background: #f6f6f6; padding: 0.6rem; overflow-x: auto; }
  .crumbs { margin-bottom: 1rem; }
</style>
<header>
  <h1><a href="/">Lookup</a></h1>
  <form method="get" action="/go" id="lookup-form" autocomplete="off">
    <div class="search-box">
      <input type="text" id="q" name="q" placeholder="event, dancer name or WSDC id" {{ "autofocus" if not title }}>
      <div class="suggestions" id="suggestions"></div>
    </div>
    <button type="submit">Go</button>
  </form>
  <label class="debug-toggle" title="show identities, counts and row_info notes">
    <input type="checkbox" id="debug-toggle"> Debug mode</label>
  <script>
  (function () {  // off by default; remembered in this browser
    var on = false;
    try { on = localStorage.getItem("lookupDebug") === "1"; } catch (e) {}
    document.body.classList.toggle("debug", on);
    var box = document.getElementById("debug-toggle");
    box.checked = on;
    box.addEventListener("change", function () {
      document.body.classList.toggle("debug", box.checked);
      try { localStorage.setItem("lookupDebug", box.checked ? "1" : "0"); } catch (e) {}
    });
  })();
  </script>
</header>
{{ body|safe }}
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


def dancer_link(identity, name):
    """A name linked to that dancer's page -- unless hidden or unknown."""
    from markupsafe import Markup, escape
    if not name:
        return ""
    if not identity or identity == "redacted":
        return escape(name)
    return Markup('<a href="%s">%s</a>') % (url_for("dancer", id=identity), name)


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


def role_tag(role):
    from markupsafe import Markup, escape
    if not role:
        return ""
    cls = role_class(role)
    return Markup('<span class="%s">%s</span>') % (cls, role) if cls else escape(role)


def render_page(title, body_template=None, body=None, **ctx):
    if body is None:
        body = render_template_string(body_template, dancer_link=dancer_link, role_tag=role_tag,
                                      role_class=role_class, identity_name=identity_name, unresolved=unresolved, **ctx)
    return render_template_string(LAYOUT, title=title, body=body)


@app.route("/")
def index():
    return render_page(None, body="""<p class="meta">Search for an event (e.g. <i>Swingsation 2018</i>),
        a dancer (<i>Todd Coulthard</i>, or an unresolved name) or a WSDC id (<i>8870</i>).</p>""")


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
