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
                             -- with WSDC's record of that final alongside
                             and the SQL behind each table

Needs `pip install flask`. Loads results and wsdc_dancers ONCE at startup (a
few seconds), then queries them per request -- local, single-user use.

Usage: py "lookup_app.py" -- picks a free port itself and prints the URL
(macOS's AirPlay Receiver holds 5000 and something else here holds 5001).
"""
import datetime
import difflib
import json
import os
import socket
import sys
from collections import OrderedDict

import duckdb
from flask import Flask, jsonify, redirect, render_template_string, request, url_for

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import catalog  # noqa: E402

app = Flask(__name__)

CON = duckdb.connect()
CON.execute("CREATE TABLE results AS SELECT * FROM read_parquet(?)", [catalog.path("results")])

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
for r in catalog.load("wsdc_dancers"):
    name = ("%s %s" % (r["first_name"] or "", r["last_name"] or "")).strip()
    if name:
        DANCERS.append({"id": r["wscid"], "name": name, "name_lower": name.lower(), "detail": "WSDC %s" % r["wscid"]})
for ident, name, n in CON.execute("""
    SELECT identity, ANY_VALUE(competitor_name), COUNT(*) FROM results
    WHERE identity LIKE 'n:%' GROUP BY 1""").fetchall():
    DANCERS.append({"id": ident, "name": name, "name_lower": (name or "").lower(),
                    "detail": "unresolved, %d row%s" % (n, "" if n == 1 else "s")})
DANCERS_BY_ID = {d["id"]: d for d in DANCERS}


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
    dancers.sort(key=lambda d: (d["id"].startswith("n:"), len(d["name"])))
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
        COALESCE(callback, place) AS result, points,
        place || ' of ' || total_competitors AS place,
        partner_name, partner_identity, judge_marks, source_url
    FROM results
    WHERE identity = ?
    ORDER BY event_edition_date DESC, event_edition_name, wsdc_division, division,
        CASE round WHEN 'final' THEN 0 WHEN 'semi' THEN 1 WHEN 'quarter' THEN 2 ELSE 3 END, role
"""


@app.route("/dancer")
def dancer():
    ident = request.args.get("id", "").strip()
    res = CON.execute(DANCER_QUERY, [ident])
    cols = [c[0] for c in res.description]
    rows = [dict(zip(cols, r)) for r in res.fetchall()]
    prev_event, stripe = object(), False
    for r in rows:
        if r["event_edition_id"] != prev_event:
            stripe = not stripe
            r["_first"] = True
        r["_stripe"] = stripe
        prev_event = r["event_edition_id"]
        try:
            r["_marks"] = json.loads(r["judge_marks"]) if r["judge_marks"] else {}
        except ValueError:
            r["_marks"] = {}
    d = DANCERS_BY_ID.get(ident)
    names = CON.execute("""SELECT competitor_name, COUNT(*) FROM results WHERE identity = ?
                           GROUP BY 1 ORDER BY 2 DESC""", [ident]).fetchall()
    return render_page((d["name"] if d else ident), DANCER_BODY, ident=ident, dancer=d, rows=rows, names=names)


DANCER_BODY = """
<h2>{{ dancer.name if dancer else ident }} <small>{{ ident }}</small></h2>
<p class="meta">{{ rows|length }} result{{ '' if rows|length == 1 else 's' }}
  {%- if names|length > 1 %} &middot; recorded as: {% for n, c in names %}{{ n }} ({{ c }}){{ ", " if not loop.last }}{% endfor %}{% endif %}</p>
{% if rows %}
<table>
  <tr><th>Date</th><th>Event</th><th>Competition</th><th>Round</th><th>Role</th><th>Result</th><th>Points</th>
      <th>Place</th><th>Partner</th><th>Marks</th><th>Source</th></tr>
  {% for r in rows %}
  <tr class="{{ 'stripe' if r._stripe else '' }}">
    <td>{{ r.date if r._first else "" }}</td>
    <td>{% if r._first %}<a href="{{ url_for('event', id=r.event_edition_id) }}">{{ r.event }}</a>{% endif %}</td>
    <td><a href="{{ url_for('competition', event=r.event_edition_id, source=r.source, division=r.division) }}">{{ r.division }}</a>
        {% if r.wsdc_division and r.wsdc_division != r.division %}<small class="meta">{{ r.wsdc_division }}</small>{% endif %}</td>
    <td>{{ r.round or "" }}</td><td>{{ r.role or "" }}</td>
    <td>{{ r.result or "" }}</td><td class="num">{{ r.points if r.points is not none else "" }}</td>
    <td>{{ r.place or "" }}</td>
    <td>{{ dancer_link(r.partner_identity, r.partner_name) }}</td>
    <td class="marks">{% for j, m in r._marks.items() %}<span title="{{ j }}">{{ m }}</span>{{ " " if not loop.last }}{% endfor %}</td>
    <td>{% if r.source_url %}<a href="{{ r.source_url }}" target="_blank" rel="noopener">{{ r.source }}</a>{% else %}{{ r.source }}{% endif %}</td>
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
    repeats AS (  -- one WSDC id more than once in one round and role
        SELECT src, division, COUNT(*) AS repeated_dancers FROM (
            SELECT src, division FROM r
            WHERE identity NOT LIKE 'n:%' AND identity <> 'redacted' AND role IN ('leader', 'follower')
            GROUP BY src, division, round, role, identity HAVING COUNT(*) > 1)
        GROUP BY ALL
    )
    SELECT
        r.src AS source,
        r.division,
        ANY_VALUE(wsdc_division) AS wsdc_division,
        ANY_VALUE(competition_bucket) AS bucket,
        STRING_AGG(DISTINCT round, ', ' ORDER BY round) AS rounds,
        COUNT(*) AS rows,
        COUNT(*) FILTER (WHERE round = 'final') AS final_rows,
        COUNT(judge_marks) AS rows_with_marks,
        COUNT(*) FILTER (WHERE identity LIKE 'n:%') AS unresolved,
        COUNT(*) FILTER (WHERE identity = 'redacted') AS hidden,
        ANY_VALUE(repeats.repeated_dancers) AS repeated_dancers
    FROM r LEFT JOIN repeats USING (src, division)
    GROUP BY r.src, r.division
    ORDER BY r.src = 'wsdc', r.src, ANY_VALUE(wsdc_division) IS NULL, ANY_VALUE(wsdc_division), r.division
"""


@app.route("/event")
def event():
    eid = request.args.get("id", "").strip()
    ev = EVENTS_BY_ID.get(eid)
    if not ev:
        return render_page(None, body="<p>No event edition %s.</p>" % eid)
    res = CON.execute(COMPETITIONS, [eid])
    cols = [c[0] for c in res.description]
    comps = [dict(zip(cols, r)) for r in res.fetchall()]
    others = [e for e in EVENTS if e["id"] != eid and e["name_lower"].rstrip("0123456789 '") ==
              ev["name_lower"].rstrip("0123456789 '")]
    others.sort(key=lambda e: -e["ord"])
    return render_page(ev["name"], EVENT_BODY, ev=ev, comps=comps, others=others)


EVENT_BODY = """
<h2>{{ ev.name }} <small>({{ ev.date }})</small></h2>
<p class="meta">{{ ev.id }} &middot; sources: {{ ev.sources }}
  {% if others %} &middot; other editions: {% for o in others[:12] %}<a href="{{ url_for('event', id=o.id) }}">{{ o.date or o.name }}</a>{{ ", " if not loop.last }}{% endfor %}{% endif %}</p>
<table>
  <tr><th>Source</th><th>Division</th><th>WSDC division</th><th>Bucket</th><th>Rounds</th>
      <th>Rows</th><th>Final rows</th><th>With marks</th><th>Unresolved (n:)</th><th>Hidden</th><th>Repeated dancers</th></tr>
  {% for c in comps %}
  <tr>
    <td>{{ c.source }}</td>
    <td><a href="{{ url_for('competition', event=ev.id, source=c.source, division=c.division) }}">{{ c.division }}</a></td>
    <td>{{ c.wsdc_division or "" }}</td><td>{{ c.bucket or "" }}</td><td>{{ c.rounds }}</td>
    <td class="num">{{ c.rows }}</td><td class="num">{{ c.final_rows }}</td>
    <td class="num {{ 'warn' if c.rows_with_marks < c.rows and c.source != 'wsdc' else '' }}">{{ c.rows_with_marks }}</td>
    <td class="num {{ 'warn' if c.unresolved else '' }}">{{ c.unresolved or "" }}</td>
    <td class="num {{ 'warn' if c.hidden else '' }}">{{ c.hidden or "" }}</td>
    <td class="num {{ 'warn' if c.repeated_dancers else '' }}">{{ c.repeated_dancers or "" }}</td>
  </tr>
  {% endfor %}
</table>
"""

# ------------------------------------------------------------- competition

ROUND_SQL = """SELECT
  round, role, place, callback, competitor_name, identity,
  partner_name, partner_identity, points, total_competitors,
  proam_side, judge_marks, result_from_wsdc, source_url
FROM results
WHERE event_edition_id = {edition}
  AND COALESCE(source, 'wsdc') = {source}
  AND COALESCE(raw_division, wsdc_division) = {division}
ORDER BY CASE round WHEN 'final' THEN 0 WHEN 'semi' THEN 1 WHEN 'quarter' THEN 2 ELSE 3 END,
  role, TRY_CAST(place AS INT) NULLS LAST, place, competitor_name"""

ROUND_ORDER = {"final": 0, "semi": 1, "quarter": 2, "prelim": 3}


def _sql_literal(v):
    return "'%s'" % str(v).replace("'", "''")


def load_rounds(edition, source, division):
    res = CON.execute(ROUND_SQL.format(edition="?", source="?", division="?"), [edition, source, division])
    cols = [c[0] for c in res.description]
    rounds = OrderedDict()
    for r in (dict(zip(cols, x)) for x in res.fetchall()):
        rounds.setdefault(r["round"] or "?", []).append(r)
    out = []
    for name, rs in sorted(rounds.items(), key=lambda kv: ROUND_ORDER.get(kv[0], 9)):
        judges, seen, by_role, sizes = [], {}, {}, {}
        for r in rs:
            try:
                r["_marks"] = json.loads(r["judge_marks"]) if r["judge_marks"] else {}
            except ValueError:
                r["_marks"] = {"(unreadable)": r["judge_marks"]}
            judges += [j for j in r["_marks"] if j not in judges]
            if r["identity"] and not r["identity"].startswith("n:") and r["identity"] != "redacted":
                seen.setdefault((r["role"], r["identity"]), []).append(r)
            by_role[r["role"]] = by_role.get(r["role"], 0) + 1
            if r["total_competitors"] is not None:
                sizes.setdefault(r["role"], set()).add(r["total_competitors"])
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
        if repeats:
            notes.append("%d WSDC id%s more than once (highlighted)" % (repeats, " appears" if repeats == 1 else "s appear"))
        out.append({
            "name": name, "rows": rs, "judges": judges, "notes": notes,
            "proam": any(r["proam_side"] for r in rs),
            "counts": ", ".join("%d %s" % (v, k) for k, v in sorted(by_role.items(), key=lambda kv: str(kv[0]))),
            "with_marks": sum(1 for r in rs if r["_marks"]),
            "sql": ROUND_SQL.format(edition=_sql_literal(edition), source=_sql_literal(source),
                                    division=_sql_literal(division)).replace(
                "ORDER BY", "  AND round = %s\nORDER BY" % _sql_literal(name), 1),
        })
    return out


@app.route("/competition")
def competition():
    eid = request.args.get("event", "").strip()
    source = request.args.get("source", "").strip()
    division = request.args.get("division", "").strip()
    ev = EVENTS_BY_ID.get(eid)
    if not ev:
        return render_page(None, body="<p>No event edition %s.</p>" % eid)
    rounds = load_rounds(eid, source, division)
    wsdc_division = CON.execute("""
        SELECT ANY_VALUE(wsdc_division) FROM results WHERE event_edition_id = ?
          AND COALESCE(source, 'wsdc') = ? AND COALESCE(raw_division, wsdc_division) = ?""",
                                [eid, source, division]).fetchone()[0]
    wsdc = []
    if wsdc_division:
        res = CON.execute("""
            SELECT role, place, points, competitor_name, identity, COALESCE(source, 'wsdc only') AS source
            FROM results
            WHERE event_edition_id = ? AND wsdc_division = ? AND round = 'final'
              AND (result_from_wsdc OR source IS NULL)
            ORDER BY role, TRY_CAST(place AS INT) NULLS LAST, place, competitor_name""", [eid, wsdc_division])
        cols = [c[0] for c in res.description]
        wsdc = [dict(zip(cols, r)) for r in res.fetchall()]
    url = next((r["source_url"] for rnd in rounds for r in rnd["rows"] if r["source_url"]), None)
    return render_page(division, COMPETITION_BODY, ev=ev, comp_source=source, division=division,
                       rounds=rounds, wsdc=wsdc, wsdc_division=wsdc_division, source_url=url)


COMPETITION_BODY = """
<div class="crumbs"><a href="{{ url_for('event', id=ev.id) }}">&larr; all competitions at {{ ev.name }}</a></div>
<h2>{{ division }} <small>&middot; {{ comp_source }} &middot; {{ ev.name }} ({{ ev.date }})</small></h2>
{% if source_url %}<p class="meta"><a href="{{ source_url }}" target="_blank" rel="noopener">source page</a></p>{% endif %}
{% for rnd in rounds %}
  <h3>{{ rnd.name }} <small class="meta">&middot; {{ rnd.counts }} &middot; {{ rnd.with_marks }} with marks</small></h3>
  {% for n in rnd.notes %}<div class="notes">{{ n }}</div>{% endfor %}
  <table>
    <tr><th>Role</th><th>Place</th><th>Callback</th><th>Competitor</th><th>Identity</th><th>Partner</th>
        <th>Points</th><th>Of</th>{% if rnd.proam %}<th>Pro-Am side</th>{% endif %}
        {% for j in rnd.judges %}<th title="{{ j }}">{{ j }}</th>{% endfor %}</tr>
    {% for r in rnd.rows %}
    <tr class="{{ 'repeat' if r._repeat else '' }}">
      <td>{{ r.role or "" }}</td>
      <td class="num">{{ r.place or "" }}</td>
      <td>{{ r.callback or "" }}</td>
      <td>{{ dancer_link(r.identity, r.competitor_name) }}</td>
      <td class="{{ 'unresolved' if (r.identity or '').startswith('n:') else ('hidden' if r.identity == 'redacted' else '') }}">{{ r.identity or "" }}</td>
      <td>{{ dancer_link(r.partner_identity, r.partner_name) }}</td>
      <td class="num">{{ r.points if r.points is not none else "" }}</td>
      <td class="num">{{ r.total_competitors if r.total_competitors is not none else "" }}</td>
      {% if rnd.proam %}<td>{{ r.proam_side or "" }}</td>{% endif %}
      {% for j in rnd.judges %}<td class="mark">{{ r._marks.get(j, "") }}</td>{% endfor %}
    </tr>
    {% endfor %}
  </table>
  <details><summary>SQL</summary><pre>{{ rnd.sql }}</pre></details>
{% endfor %}
{% if wsdc %}
  <h3>WSDC's record: {{ wsdc_division }} final</h3>
  <table>
    <tr><th>Role</th><th>Place</th><th>Points</th><th>Competitor</th><th>Row from</th></tr>
    {% for r in wsdc %}
    <tr><td>{{ r.role }}</td><td class="num">{{ r.place or "" }}</td><td class="num">{{ r.points if r.points is not none else "" }}</td>
        <td>{{ dancer_link(r.identity, r.competitor_name) }}</td><td>{{ r.source }}</td></tr>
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
  td.marks span { white-space: nowrap; }
  tr.repeat td { background: #fde2e2; }
  tr.stripe td { background: #f4f4f4; }
  .unresolved { color: #888; font-style: italic; }
  .hidden { color: #b00; }
  .warn { color: #b00; }
  .meta { color: #555; margin: 0.3rem 0 1rem; }
  .notes { color: #b00; margin: 0.2rem 0; font-size: 0.9rem; }
  h2 small { color: #555; font-weight: normal; }
  h3 { margin: 1.5rem 0 0.2rem; }
  details { margin-bottom: 1rem; font-size: 0.85rem; }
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


def render_page(title, body_template=None, body=None, **ctx):
    if body is None:
        body = render_template_string(body_template, dancer_link=dancer_link, **ctx)
    return render_template_string(LAYOUT, title=title, body=body)


@app.route("/")
def index():
    return render_page(None, body="""<p class="meta">Search for an event (e.g. <i>Swingsation 2018</i>),
        a dancer (<i>Todd Coulthard</i>, or an unresolved name) or a WSDC id (<i>8870</i>).</p>""")


def find_free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


if __name__ == "__main__":
    port = find_free_port()
    print("Open http://127.0.0.1:%d/" % port)
    # localhost only -- debug=True must never be paired with an external host
    app.run(debug=True, port=port, use_reloader=False)
