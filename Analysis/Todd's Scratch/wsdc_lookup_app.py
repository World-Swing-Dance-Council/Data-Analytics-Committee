"""Small local Flask app: type a name or a WSDC id (with live, fuzzy
suggestions as you type -- e.g. "Todd Coulthard (8870)") and get back
that dancer's full result history from merged_results.csv, in the exact
format/sort Todd wrote by hand in "sql workspace.ipynb"'s own query
cell.

Needs `pip install flask` (duckdb is already a dependency of this repo's
other Analysis notebooks). Loads merged_results.csv into an in-memory
DuckDB table, and wsdc_dancers.csv into a plain in-memory list for name
search, ONCE at startup (not per-request -- 629k+ rows for the former, a
few seconds to load, no reason to redo that on every lookup/keystroke),
then just queries those same in-memory structures per request. Fine for
local, single-user use exactly like this; a real multi-user deployment
would want a connection per request/thread instead of sharing one.

Usage: py "wsdc_lookup_app.py" -- picks a free port itself (see
find_free_port() below) and prints the URL to open, rather than a fixed
5000/5001/etc: macOS Monterey+'s AirPlay Receiver already squats on 5000
by default, and on this machine something else (a local dev-tooling
"agent" process) was also holding 5001, so no single hardcoded port
number is safe to assume free.
"""
import csv
import difflib
import os
import socket
import sys

import duckdb
from flask import Flask, jsonify, render_template_string, request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import config  # noqa: E402

DATA_ROOT = config.data_root()
MERGED_RESULTS = os.path.join(config.dest_dir("03_primary", "merge"), "merged_results.csv")
WSDC_DANCERS = os.path.join(DATA_ROOT, "02_intermediate", "wsdc_registry", "wsdc_dancers.csv")

app = Flask(__name__)

CON = duckdb.connect()
CON.execute(
    "CREATE TABLE merged_results AS SELECT * FROM read_csv(?, all_varchar=true)",
    [MERGED_RESULTS],
)

# wsdc_dancers.csv, not merged_results' own `identity`/`raw_name` --
# that's the WSDC registry itself, real names paired with real numeric
# ids (the same source merge_wsdc.py's own load_wsdc_names() uses), so
# suggestions never surface a provisional "n:<slug>" identity or a
# scraped name variant with no real id behind it.
DANCERS = []
with open(WSDC_DANCERS, newline="", encoding="utf-8") as f:
    for r in csv.DictReader(f):
        name = ("%s %s" % (r["first_name"], r["last_name"])).strip()
        if name:
            DANCERS.append({"wscid": r["wscid"], "name": name, "name_lower": name.lower()})
DANCERS_BY_ID = {d["wscid"]: d for d in DANCERS}


def search_dancers(q, limit=15):
    """Fuzzy match `q` (a partial name OR a wsdc id) against DANCERS.
    A numeric query matches by id prefix. A text query first tries a
    cheap substring check (every word in `q` appears somewhere in the
    candidate's name, in any order -- handles "coul todd" as readily as
    "todd coul"); only when that alone doesn't fill the list does it
    fall back to difflib's typo-tolerant ratio against every dancer,
    since a plain substring check has no notion of "close enough" for a
    misspelling."""
    q = q.strip()
    if not q:
        return []
    if q.isdigit():
        matches = [d for d in DANCERS if d["wscid"].startswith(q)]
        matches.sort(key=lambda d: (len(d["wscid"]), int(d["wscid"])))
        return matches[:limit]

    q_lower = q.lower()
    tokens = q_lower.split()
    hits = [d for d in DANCERS if all(t in d["name_lower"] for t in tokens)]
    hits.sort(key=lambda d: len(d["name"]))
    if len(hits) >= limit:
        return hits[:limit]

    seen = {d["wscid"] for d in hits}
    scored = []
    for d in DANCERS:
        if d["wscid"] in seen:
            continue
        ratio = difflib.SequenceMatcher(None, q_lower, d["name_lower"]).ratio()
        if ratio >= 0.55:
            scored.append((ratio, d))
    scored.sort(key=lambda t: -t[0])
    return hits + [d for _, d in scored[: limit - len(hits)]]

# Todd's own query, verbatim, from "sql workspace.ipynb" -- `?` is a bind
# parameter (DuckDB's Python API), not string formatting, so a wscid
# value can never be interpreted as SQL. Partner/PartnerId now read
# straight off merged_results' own partner_name/partner_identity columns
# (DECISIONS.md [65]) instead of this app reconstructing them itself from
# place+role -- that used to be a real, per-request self-join here (see
# git history for the old find_partner()/PARTNER_QUERY it replaced), and
# it had a blind spot this doesn't: a place-based join can't tell which
# leader pairs with which follower when more than one couple ties at the
# same place, and danceconvention's carried-forward rows (DECISIONS.md
# [51]/[54]) all share place=1 for EVERY competitor who advanced past a
# round, so basically none of those could ever resolve that way even
# though the pipeline itself already knows the real pairing.
QUERY = """
    SELECT
        wsdc_event_date AS Date,
        event AS Event,
        COALESCE(wsdc_division || ' - ' || round, raw_division) AS Competition,
        role AS Role,
        COALESCE(callback, wsdc_result, place) AS Result,
        points AS Points,
        place || ' of ' || total_competitors AS Place,
        partner_name AS Partner,
        partner_identity AS _partner_id,
        judge_marks AS Marks,
        source_url AS Website
    FROM merged_results
    WHERE identity = ?
    ORDER BY try_strptime(wsdc_event_date, '%B %Y') DESC, 2, 3, 4
    LIMIT 200
"""

DISPLAY_COLUMNS = ["Date", "Event", "Competition", "Role", "Result", "Points",
                    "Place", "Partner", "Marks", "Website"]

PAGE = """
<!doctype html>
<title>WSDC result lookup</title>
<style>
  body { font-family: sans-serif; margin: 2rem; }
  form { margin-bottom: 1.5rem; }
  .search-box { position: relative; display: inline-block; }
  input[type=text] { padding: 0.4rem; font-size: 1rem; width: 16rem; box-sizing: border-box; }
  button { padding: 0.4rem 1rem; font-size: 1rem; }
  .suggestions {
    position: absolute; top: 100%; left: 0; right: 0; z-index: 10;
    background: #fff; border: 1px solid #ccc; border-top: none;
    max-height: 16rem; overflow-y: auto; display: none;
  }
  .suggestions div {
    padding: 0.4rem 0.6rem; cursor: pointer; font-size: 0.9rem;
  }
  .suggestions div:hover, .suggestions div.active { background: #eef; }
  table { border-collapse: collapse; width: 100%; }
  th, td { border: 1px solid #ccc; padding: 0.4rem 0.6rem; text-align: left; font-size: 0.9rem; }
  th { background: #f0f0f0; position: sticky; top: 0; }
  tr.stripe td { background: #f4f4f4; }
  .meta { color: #555; margin-bottom: 1rem; }
  .website a { font-size: 0.85rem; }
</style>
<h1>WSDC result lookup</h1>
<form method="get" id="lookup-form" autocomplete="off">
  <div class="search-box">
    <input type="text" id="q" name="wscid" value="{{ wscid or '' }}"
           placeholder="name or WSDC id, e.g. Todd Coulthard or 8870" autofocus>
    <div class="suggestions" id="suggestions"></div>
  </div>
  <button type="submit">Look up</button>
</form>
{% if wscid %}
  <p class="meta">
    {{ rows|length }} result{{ '' if rows|length == 1 else 's' }} for
    {{ dancer_name ~ ' (' ~ wscid ~ ')' if dancer_name else 'wsdc_id=' ~ wscid }}
    {%- if rows|length == 200 %} (showing the first 200){% endif -%}
  </p>
  {% if rows %}
  <table>
    <tr>{% for col in columns %}<th>{{ col }}</th>{% endfor %}</tr>
    {% for row in rows %}
    <tr class="{{ 'stripe' if row['_stripe'] else '' }}">
      {% for col in columns %}
        {% if col == "Website" and row[col] %}
          <td class="website"><a href="{{ row[col] }}" target="_blank" rel="noopener">link</a></td>
        {% elif col == "Date" %}
          <td>{{ row['_date_display'] }}</td>
        {% elif col == "Event" %}
          <td>{{ row['_event_display'] }}</td>
        {% elif col == "Partner" %}
          {% if row['_partner_id'] and row['_partner_id'] != 'redacted' %}
            <td><a href="/?wscid={{ row['_partner_id'] }}" target="_blank" rel="noopener">{{ row['Partner'] }}</a></td>
          {% else %}
            <td>{{ row['Partner'] or "" }}</td>
          {% endif %}
        {% else %}
          <td>{{ row[col] if row[col] is not none else "" }}</td>
        {% endif %}
      {% endfor %}
    </tr>
    {% endfor %}
  </table>
  {% endif %}
{% endif %}
<script>
(function () {
  var input = document.getElementById("q");
  var box = document.getElementById("suggestions");
  var form = document.getElementById("lookup-form");
  var items = [];
  var activeIndex = -1;
  var debounceTimer = null;

  function hide() {
    box.style.display = "none";
    items = [];
    activeIndex = -1;
  }

  function render(matches) {
    items = matches;
    activeIndex = -1;
    if (!matches.length) { hide(); return; }
    box.innerHTML = "";
    matches.forEach(function (m, i) {
      var row = document.createElement("div");
      row.textContent = m.label;
      row.addEventListener("mousedown", function (e) {
        // mousedown, not click -- fires before the input's blur event,
        // so the selection lands before anything hides the dropdown
        e.preventDefault();
        select(i);
      });
      box.appendChild(row);
    });
    box.style.display = "block";
  }

  function select(i) {
    input.value = items[i].wscid;
    hide();
    form.submit();
  }

  function highlight(i) {
    var rows = box.children;
    for (var j = 0; j < rows.length; j++) rows[j].classList.remove("active");
    if (i >= 0 && i < rows.length) {
      rows[i].classList.add("active");
      rows[i].scrollIntoView({ block: "nearest" });
    }
  }

  input.addEventListener("input", function () {
    var q = input.value.trim();
    clearTimeout(debounceTimer);
    if (!q) { hide(); return; }
    debounceTimer = setTimeout(function () {
      fetch("/api/search?q=" + encodeURIComponent(q))
        .then(function (r) { return r.json(); })
        .then(render)
        .catch(hide);
    }, 150);
  });

  input.addEventListener("keydown", function (e) {
    if (!items.length) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      activeIndex = Math.min(activeIndex + 1, items.length - 1);
      highlight(activeIndex);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      activeIndex = Math.max(activeIndex - 1, 0);
      highlight(activeIndex);
    } else if (e.key === "Enter" && activeIndex >= 0) {
      e.preventDefault();
      select(activeIndex);
    } else if (e.key === "Escape") {
      hide();
    }
  });

  input.addEventListener("blur", function () {
    setTimeout(hide, 100);
  });
})();
</script>
"""


@app.route("/api/search")
def api_search():
    q = request.args.get("q", "")
    matches = search_dancers(q)
    return jsonify([{"label": "%s (%s)" % (d["name"], d["wscid"]), "wscid": d["wscid"]} for d in matches])


def annotate_rows(rows):
    """In place: `_date_display`/`_event_display` blank out a Date/Event
    value that repeats the row immediately above (checked independently
    per column -- a repeated Event under a NEW Date still shows nothing
    unusual, since results are already grouped by Date first), and
    `_stripe` alternates True/False each time Event changes from the
    row above, so every row from the same event (however many
    divisions/rounds it contributed) shares one fill color before the
    next event's rows switch to the other. Rows arrive already grouped
    this way by the query's own ORDER BY, so a single top-to-bottom pass
    comparing each row only to its immediate predecessor is enough --
    no need to sort or group them again here."""
    prev_date = prev_event = object()  # sentinel -- never equals a real value
    stripe = False
    for row in rows:
        if row["Event"] != prev_event:
            stripe = not stripe
        row["_stripe"] = stripe
        row["_date_display"] = "" if row["Date"] == prev_date else row["Date"]
        row["_event_display"] = "" if row["Event"] == prev_event else row["Event"]
        prev_date, prev_event = row["Date"], row["Event"]
    return rows


@app.route("/")
def index():
    wscid = request.args.get("wscid", "").strip()
    rows = []
    dancer_name = None
    if wscid:
        result = CON.execute(QUERY, [wscid])
        cols = [c[0] for c in result.description]
        rows = annotate_rows([dict(zip(cols, r)) for r in result.fetchall()])
        match = DANCERS_BY_ID.get(wscid)
        if match:
            dancer_name = match["name"]
    return render_template_string(
        PAGE, wscid=wscid, dancer_name=dancer_name, rows=rows, columns=DISPLAY_COLUMNS)


def find_free_port():
    """Ask the OS for a free localhost port (bind to port 0, read back
    whatever it picked, release it) -- no fixed number is safe to assume
    free: macOS Monterey+'s AirPlay Receiver squats on 5000 by default,
    and 5001 turned out to already be held by something else here too."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


if __name__ == "__main__":
    port = find_free_port()
    print("Open http://127.0.0.1:%d/?wscid=8870" % port)
    # debug=True is safe here only because the default host (127.0.0.1)
    # never leaves this machine -- never pair it with host="0.0.0.0" or
    # any other externally-reachable host. debug mode's reloader forks a
    # second process, which would otherwise re-run find_free_port() and
    # print a SECOND, different port -- use_reloader=False keeps the one
    # process, one port, one printed URL.
    app.run(debug=True, port=port, use_reloader=False)
