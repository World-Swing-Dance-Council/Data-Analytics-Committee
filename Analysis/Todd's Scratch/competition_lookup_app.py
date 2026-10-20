"""Small local Flask app, the competition counterpart of wsdc_lookup_app.py:
type an event name (live, fuzzy suggestions as you type -- e.g.
"Swingsation 2018 (May 2018)") and get every competition results holds for
that event edition; pick one to see each of its rounds as a table -- place,
callback, dancer, WSDC id, partner, points and every judge's mark in its own
column -- with WSDC's own record of that division's final alongside.

Built for hunting edge cases without writing a query per competition, so the
pages flag what usually needs a look: the same WSDC id twice in one round,
provisional (n:) and hidden names, rows without judge marks, a final whose
size disagrees with total_competitors. Each round table shows the SQL behind
it, ready to paste into a notebook.

Needs `pip install flask`. Loads results into an in-memory DuckDB table ONCE
at startup (a few seconds), then queries it per request -- local,
single-user use, same as wsdc_lookup_app.py.

Usage: py "competition_lookup_app.py" -- picks a free port itself and prints
the URL to open (see find_free_port() in wsdc_lookup_app.py for why).
"""
import difflib
import json
import os
import socket
import sys
from collections import OrderedDict

import duckdb
from flask import Flask, jsonify, render_template_string, request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import catalog  # noqa: E402

app = Flask(__name__)

CON = duckdb.connect()
CON.execute("CREATE TABLE results AS SELECT * FROM read_parquet(?)", [catalog.path("results")])

# one entry per event edition, for the search box
EVENTS = []
for eid, name, date, sources in CON.execute("""
    SELECT event_edition_id, ANY_VALUE(event_edition_name), MIN(event_edition_date),
           STRING_AGG(DISTINCT COALESCE(source, 'wsdc'), ', ' ORDER BY COALESCE(source, 'wsdc'))
    FROM results GROUP BY 1""").fetchall():
    name = name or eid
    EVENTS.append({"id": eid, "name": name, "name_lower": name.lower(),
                   "date": date.strftime("%B %Y") if date else "", "sources": sources})
EVENTS_BY_ID = {e["id"]: e for e in EVENTS}


def search_events(q, limit=15):
    """Every word of `q` in the event's name (any order), newest first; topped up
    with difflib's typo-tolerant matches when that finds too few."""
    q = q.strip().lower()
    if not q:
        return []
    tokens = q.split()
    hits = [e for e in EVENTS if all(t in e["name_lower"] for t in tokens)]
    hits.sort(key=lambda e: (e["name_lower"].split()[0] != tokens[0], e["date"] == "", -_month(e)))
    if len(hits) >= limit:
        return hits[:limit]
    seen = {e["id"] for e in hits}
    scored = []
    for e in EVENTS:
        if e["id"] not in seen:
            ratio = difflib.SequenceMatcher(None, q, e["name_lower"]).ratio()
            if ratio >= 0.55:
                scored.append((ratio, e))
    scored.sort(key=lambda t: -t[0])
    return hits + [e for _, e in scored[: limit - len(hits)]]


def _month(e):
    import datetime
    try:
        return datetime.datetime.strptime(e["date"], "%B %Y").toordinal()
    except ValueError:
        return 0


# A competition = one source's one division at one event edition. WSDC-only rows
# (source NULL) have no raw_division, so they group under their wsdc_division.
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


def load_competition(edition, source, division):
    sql = ROUND_SQL.format(edition="?", source="?", division="?")
    res = CON.execute(sql, [edition, source, division])
    cols = [c[0] for c in res.description]
    rows = [dict(zip(cols, r)) for r in res.fetchall()]
    rounds = OrderedDict()
    for r in rows:
        rounds.setdefault(r["round"] or "?", []).append(r)
    out = []
    for name, rs in sorted(rounds.items(), key=lambda kv: ROUND_ORDER.get(kv[0], 9)):
        judges = []
        for r in rs:
            try:
                marks = json.loads(r["judge_marks"]) if r["judge_marks"] else {}
            except ValueError:
                marks = {"(unreadable)": r["judge_marks"]}
            r["_marks"] = marks
            for j in marks:
                if j not in judges:
                    judges.append(j)
        seen = {}
        for r in rs:
            if r["identity"] and not r["identity"].startswith("n:") and r["identity"] != "redacted":
                seen.setdefault((r["role"], r["identity"]), []).append(r)
        for group in seen.values():
            for r in group:
                r["_repeat"] = len(group) > 1
        by_role, sizes = {}, {}
        for r in rs:
            by_role[r["role"]] = by_role.get(r["role"], 0) + 1
            if r["total_competitors"] is not None:
                sizes.setdefault(r["role"], set()).add(r["total_competitors"])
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
            "counts": ", ".join("%d %s" % (v, k) for k, v in sorted(by_role.items(), key=lambda kv: str(kv[0]))),
            "with_marks": sum(1 for r in rs if r["_marks"]),
            "sql": ROUND_SQL.format(edition=_sql_literal(edition), source=_sql_literal(source),
                                    division=_sql_literal(division)).replace(
                "ORDER BY", "  AND round = %s\nORDER BY" % _sql_literal(name), 1),
        })
    return out


def wsdc_record(edition, wsdc_division):
    """WSDC's own placements for this division at this event: the merged rows
    carrying WSDC's result, whichever source they came from."""
    if not wsdc_division:
        return []
    res = CON.execute("""
        SELECT role, place, points, competitor_name, identity, COALESCE(source, 'wsdc only') AS source
        FROM results
        WHERE event_edition_id = ? AND wsdc_division = ? AND round = 'final'
          AND (result_from_wsdc OR source IS NULL)
        ORDER BY role, TRY_CAST(place AS INT) NULLS LAST, place, competitor_name""", [edition, wsdc_division])
    cols = [c[0] for c in res.description]
    return [dict(zip(cols, r)) for r in res.fetchall()]


PAGE = """
<!doctype html>
<title>{{ title }}</title>
<style>
  body { font-family: sans-serif; margin: 2rem; }
  form { margin-bottom: 1.5rem; }
  .search-box { position: relative; display: inline-block; }
  input[type=text] { padding: 0.4rem; font-size: 1rem; width: 24rem; box-sizing: border-box; }
  button { padding: 0.4rem 1rem; font-size: 1rem; }
  .suggestions {
    position: absolute; top: 100%; left: 0; right: 0; z-index: 10;
    background: #fff; border: 1px solid #ccc; border-top: none;
    max-height: 18rem; overflow-y: auto; display: none;
  }
  .suggestions div { padding: 0.4rem 0.6rem; cursor: pointer; font-size: 0.9rem; }
  .suggestions div small { color: #777; }
  .suggestions div:hover, .suggestions div.active { background: #eef; }
  table { border-collapse: collapse; margin-bottom: 0.5rem; }
  th, td { border: 1px solid #ccc; padding: 0.3rem 0.5rem; text-align: left; font-size: 0.85rem; }
  th { background: #f0f0f0; position: sticky; top: 0; }
  td.num { text-align: right; }
  td.mark { text-align: center; }
  tr.repeat td { background: #fde2e2; }
  tr.stripe td { background: #f4f4f4; }
  .unresolved { color: #888; font-style: italic; }
  .hidden { color: #b00; }
  .warn { color: #b00; }
  .meta { color: #555; margin: 0.3rem 0 1rem; }
  .notes { color: #b00; margin: 0.2rem 0; font-size: 0.9rem; }
  h2 { margin-top: 2rem; }
  h3 { margin: 1.5rem 0 0.2rem; }
  details { margin-bottom: 1rem; font-size: 0.85rem; }
  pre { background: #f6f6f6; padding: 0.6rem; overflow-x: auto; }
  .crumbs { margin-bottom: 1rem; }
</style>
<h1>Competition lookup</h1>
<form method="get" action="/" id="lookup-form" autocomplete="off">
  <div class="search-box">
    <input type="text" id="q" placeholder="event name, e.g. Swingsation 2018" value="{{ event.name if event else '' }}" autofocus>
    <input type="hidden" name="event" id="event-id">
    <div class="suggestions" id="suggestions"></div>
  </div>
  <button type="submit">Look up</button>
</form>

{% if event and not division %}
  <h2>{{ event.name }} <small>({{ event.date }})</small></h2>
  <p class="meta">{{ event.id }} &middot; sources: {{ event.sources }}</p>
  <table>
    <tr><th>Source</th><th>Division</th><th>WSDC division</th><th>Bucket</th><th>Rounds</th>
        <th>Rows</th><th>Final rows</th><th>With marks</th><th>Unresolved (n:)</th><th>Hidden</th><th>Repeated dancers</th></tr>
    {% for c in competitions %}
    <tr>
      <td>{{ c.source }}</td>
      <td><a href="/?event={{ event.id|urlencode }}&source={{ c.source|urlencode }}&division={{ c.division|urlencode }}">{{ c.division }}</a></td>
      <td>{{ c.wsdc_division or "" }}</td><td>{{ c.bucket or "" }}</td><td>{{ c.rounds }}</td>
      <td class="num">{{ c.rows }}</td><td class="num">{{ c.final_rows }}</td>
      <td class="num {{ 'warn' if c.rows_with_marks < c.rows and c.source != 'wsdc' else '' }}">{{ c.rows_with_marks }}</td>
      <td class="num {{ 'warn' if c.unresolved else '' }}">{{ c.unresolved or "" }}</td>
      <td class="num {{ 'warn' if c.hidden else '' }}">{{ c.hidden or "" }}</td>
      <td class="num {{ 'warn' if c.repeated_dancers else '' }}">{{ c.repeated_dancers or "" }}</td>
    </tr>
    {% endfor %}
  </table>
{% endif %}

{% if division %}
  <div class="crumbs"><a href="/?event={{ event.id|urlencode }}">&larr; all competitions at {{ event.name }}</a></div>
  <h2>{{ division }} <small>&middot; {{ comp_source }} &middot; {{ event.name }} ({{ event.date }})</small></h2>
  {% if rounds and rounds[0].rows[0].source_url %}
    <p class="meta"><a href="{{ rounds[0].rows[0].source_url }}" target="_blank" rel="noopener">source page</a></p>
  {% endif %}
  {% for rnd in rounds %}
    <h3>{{ rnd.name }} <small class="meta">&middot; {{ rnd.counts }} &middot; {{ rnd.with_marks }} with marks</small></h3>
    {% for n in rnd.notes %}<div class="notes">{{ n }}</div>{% endfor %}
    <table>
      <tr><th>Role</th><th>Place</th><th>Callback</th><th>Competitor</th><th>WSDC id</th><th>Partner</th>
          <th>Points</th><th>Of</th>{% if rnd.rows|selectattr('proam_side')|list %}<th>Pro-Am side</th>{% endif %}
          {% for j in rnd.judges %}<th title="{{ j }}">{{ j }}</th>{% endfor %}</tr>
      {% for r in rnd.rows %}
      <tr class="{{ 'repeat' if r._repeat else '' }}">
        <td>{{ r.role or "" }}</td>
        <td class="num">{{ r.place or "" }}</td>
        <td>{{ r.callback or "" }}</td>
        <td>{{ r.competitor_name or "" }}</td>
        <td class="{{ 'unresolved' if (r.identity or '').startswith('n:') else ('hidden' if r.identity == 'redacted' else '') }}">{{ r.identity or "" }}</td>
        <td>{{ r.partner_name or "" }}</td>
        <td class="num">{{ r.points if r.points is not none else "" }}</td>
        <td class="num">{{ r.total_competitors if r.total_competitors is not none else "" }}</td>
        {% if rnd.rows|selectattr('proam_side')|list %}<td>{{ r.proam_side or "" }}</td>{% endif %}
        {% for j in rnd.judges %}<td class="mark">{{ r._marks.get(j, "") }}</td>{% endfor %}
      </tr>
      {% endfor %}
    </table>
    <details><summary>SQL</summary><pre>{{ rnd.sql }}</pre></details>
  {% endfor %}

  {% if wsdc %}
    <h3>WSDC's record: {{ wsdc_division }} final</h3>
    <table>
      <tr><th>Role</th><th>Place</th><th>Points</th><th>Competitor</th><th>WSDC id</th><th>Row from</th></tr>
      {% for r in wsdc %}
      <tr><td>{{ r.role }}</td><td class="num">{{ r.place or "" }}</td><td class="num">{{ r.points if r.points is not none else "" }}</td>
          <td>{{ r.competitor_name or "" }}</td><td>{{ r.identity or "" }}</td><td>{{ r.source }}</td></tr>
      {% endfor %}
    </table>
  {% endif %}
{% endif %}

<script>
(function () {
  var input = document.getElementById("q");
  var hiddenId = document.getElementById("event-id");
  var box = document.getElementById("suggestions");
  var form = document.getElementById("lookup-form");
  var items = [], activeIndex = -1, debounceTimer = null;

  function hide() { box.style.display = "none"; items = []; activeIndex = -1; }

  function render(matches) {
    items = matches; activeIndex = -1;
    if (!matches.length) { hide(); return; }
    box.innerHTML = "";
    matches.forEach(function (m, i) {
      var row = document.createElement("div");
      row.textContent = m.label + " ";
      var small = document.createElement("small");
      small.textContent = m.detail;
      row.appendChild(small);
      row.addEventListener("mousedown", function (e) { e.preventDefault(); select(i); });
      box.appendChild(row);
    });
    box.style.display = "block";
  }

  function select(i) {
    hiddenId.value = items[i].id;
    input.value = items[i].label;
    hide();
    form.submit();
  }

  function highlight(i) {
    var rows = box.children;
    for (var j = 0; j < rows.length; j++) rows[j].classList.remove("active");
    if (i >= 0 && i < rows.length) { rows[i].classList.add("active"); rows[i].scrollIntoView({ block: "nearest" }); }
  }

  input.addEventListener("input", function () {
    var q = input.value.trim();
    hiddenId.value = "";
    clearTimeout(debounceTimer);
    if (!q) { hide(); return; }
    debounceTimer = setTimeout(function () {
      fetch("/api/search?q=" + encodeURIComponent(q))
        .then(function (r) { return r.json(); }).then(render).catch(hide);
    }, 150);
  });

  input.addEventListener("keydown", function (e) {
    if (e.key === "Enter" && !items.length && !hiddenId.value) {
      // no pick from the list: take the best match for what was typed
      e.preventDefault();
      fetch("/api/search?q=" + encodeURIComponent(input.value.trim()))
        .then(function (r) { return r.json(); })
        .then(function (m) { if (m.length) { items = m; select(0); } });
      return;
    }
    if (!items.length) return;
    if (e.key === "ArrowDown") { e.preventDefault(); activeIndex = Math.min(activeIndex + 1, items.length - 1); highlight(activeIndex); }
    else if (e.key === "ArrowUp") { e.preventDefault(); activeIndex = Math.max(activeIndex - 1, 0); highlight(activeIndex); }
    else if (e.key === "Enter") { e.preventDefault(); select(activeIndex >= 0 ? activeIndex : 0); }
    else if (e.key === "Escape") { hide(); }
  });

  input.addEventListener("blur", function () { setTimeout(hide, 100); });
})();
</script>
"""


@app.route("/api/search")
def api_search():
    return jsonify([{"id": e["id"], "label": e["name"], "detail": "%s · %s" % (e["date"], e["sources"])}
                    for e in search_events(request.args.get("q", ""))])


@app.route("/")
def index():
    edition = request.args.get("event", "").strip()
    source = request.args.get("source", "").strip()
    division = request.args.get("division", "").strip()
    event = EVENTS_BY_ID.get(edition)
    competitions, rounds, wsdc, wsdc_division = [], [], [], None
    if event and not division:
        res = CON.execute(COMPETITIONS, [edition])
        cols = [c[0] for c in res.description]
        competitions = [dict(zip(cols, r)) for r in res.fetchall()]
    if event and division:
        rounds = load_competition(edition, source, division)
        wsdc_division = CON.execute("""
            SELECT ANY_VALUE(wsdc_division) FROM results WHERE event_edition_id = ?
              AND COALESCE(source, 'wsdc') = ? AND COALESCE(raw_division, wsdc_division) = ?""",
                                    [edition, source, division]).fetchone()[0]
        wsdc = wsdc_record(edition, wsdc_division)
    title = division or (event["name"] if event else "Competition lookup")
    return render_template_string(PAGE, title=title, event=event, competitions=competitions,
                                  comp_source=source, division=division if event else "",
                                  rounds=rounds, wsdc=wsdc, wsdc_division=wsdc_division)


def find_free_port():
    """A free localhost port (see wsdc_lookup_app.py: 5000/5001 are taken here)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


if __name__ == "__main__":
    port = find_free_port()
    print("Open http://127.0.0.1:%d/" % port)
    # localhost only -- debug=True must never be paired with an external host
    app.run(debug=True, port=port, use_reloader=False)
