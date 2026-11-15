"""03_primary: competitions -- one row per competition per role at every event edition (DECISIONS.md [211]).

A competition is one contest at one edition: a WSDC division (Novice Jack & Jill) or any other contest
a scraped page shows (Strictly Swing Advanced, a Pro-Am, a routine). Its rounds are joined into one
competition however the source splits them (eepro: "Jack & Jill Leader Novice Prelims" ... "Jack & Jill
Novice Finals"); the lookup app reads this grouping instead of making its own.

Sources, best first for each value (how each row's values were settled is in row_info):
  entrants    WSDC's MySQL backup (competitions.leader_count / follower_count: every division held
              from 2011, WSDC divisions only) -> the WSDC results form (2023 on; its contestants
              recap, which agrees with the backup on 99.7% of rows) -> the scraped page's largest
              round in the role, counted in distinct dancers (a leader dancing twice in a final is
              one entrant). row_info keeps the scraped count where it differs.
  finalists   the backup's finals couples -> the form's -> the scraped final's rows in the role ->
              WSDC's placements (finalists who pointed).
  rounds      the form's contest format (prelims / quarters / semis held, always a final), with any
              round the scraped page shows that the form leaves out (listed in the review) -> the
              scraped rounds -> ["final"] for a WSDC record alone.
  tier        WSDC-pointed only: the tier WSDC scored the role in, from its winner's points ->
              the tier the entrant count implies under the rules then in force -> the form's
              declared tier. Implied and scored agree on every row both exist for; the form's
              declared tier differs on 0.8% (all "Tier 6" on smaller divisions: a form slip),
              listed in competitions_review.
  points      WSDC's placements: points handed out in the role, and the winner's.

Without the backup (scrape-only, [206]) or the forms, the other sources fill in; a WSDC record with
none of backup, form or scrape has no entrant count.

Writes primary_competitions (05's `competitions` adds who was in each field, [219]),
competition_divisions -- which competition each results division belongs to: one row per (edition,
source, raw division, WSDC division) in primary_results, matched by the scraped division the
competition was built from, else its WSDC division ([219]); results and dancer_entries take
competition_id from it -- and competitions_review (Data Quality Checks: where the sources disagree).

Usage: py competitions.py
"""
import json
import os
import re
import sys
from collections import defaultdict

import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", ".."))  # the repo root: config.py
sys.path.insert(0, os.path.join(HERE, "..", ".."))        # Data Modelling: catalog.py, wsdc_rules.py
import config  # noqa: E402
import catalog  # noqa: E402
import wsdc_rules as R  # noqa: E402

BACKUP_DB = os.path.join(config.dest_dir("02_intermediate", "wsdc_mysql_backup"), "wsdc_clone_backup.duckdb")
DANCED_ORDER = {"prelim": 0, "quarter": 1, "semi": 2, "final": 3}
# words that name a round or a role rather than the competition itself
ROUND_WORDS = re.compile(r"\b(prelim\w*|quarter[- ]?\w*|semi[- ]?\w*|final\w*|round \d+)\b", re.I)
ROLE_WORDS = re.compile(r"\b(leaders?|followers?|[lf])\b", re.I)
PRO_AM = re.compile(r"pro[\s-]*am", re.I)
# a level's short forms, so "ProAm Int ... Prelims" and "ProAm Intermediate ... Finals" meet
LEVEL_WORDS = {"new": "newcomer", "nov": "novice", "int": "intermediate", "inter": "intermediate",
               "adv": "advanced", "allstar": "all-stars", "allstars": "all-stars", "champ": "champions"}
LEVELS = ["Newcomer", "Novice", "Intermediate", "Advanced", "All-Stars", "Champions"]


def competition_key(division, wsdc_division):
    """Which competition a scraped division belongs to: its WSDC division if it has one, otherwise
    its name without round words, levels spelled out. Role words go too -- one final takes both
    roles' prelims -- except in a Pro-Am, where the amateur leaders' and followers' contests are two."""
    if wsdc_division:
        return wsdc_division.lower()
    name = ROUND_WORDS.sub(" ", division or "")
    if not PRO_AM.search(name):
        name = ROLE_WORDS.sub(" ", name)
    words = re.findall(r"[a-z0-9]+", name.lower().replace("all star", "allstar").replace("all-star", "allstar"))
    words = [LEVEL_WORDS.get(w, w) for w in words]
    return " ".join("leader" if w in ("leaders", "l") else "follower" if w in ("followers", "f") else w
                    for w in words)


def display_name(division, pro_am):
    """A competition's name from one of its divisions: round words dropped, and role words too
    except in a Pro-Am ("Jack & Jill Leader Novice Prelims" -> "Jack & Jill Novice")."""
    name = ROUND_WORDS.sub(" ", division or "")
    if not pro_am:
        name = re.sub(r"\b(leaders?|followers?)\b", " ", name, flags=re.I)
    name = re.sub(r"\s+", " ", name).strip(" -|")
    return name or division


def competition_type(name, wsdc_division):
    n = (name or "").lower()
    if wsdc_division in ("Professional", "Teacher", "Invitational") and "strictly" not in n:
        return "Jack & Jill"
    if "strictly" in n:
        return "Strictly"
    if re.search(r"routine|showcase|classic|cabaret|showdown|team", n):
        return "Routine / Classic / Showcase"
    if PRO_AM.search(n):
        return "Pro-Am"
    if wsdc_division or re.search(r"jack|j&j|jnj|j & j|\bjj\b", n):
        return "Jack & Jill"
    return "Other"


def group_divisions(divs):
    """{(edition, source, raw_division): competition index} -- a source's divisions joined into
    competitions: same competition_key, and never two divisions with the same round and role (two
    contests of one level stay two: Simply Adelaide 2024's Novice J&J and WSDC Novice J&J)."""
    groups, member = [], {}
    by_page = defaultdict(list)
    for d in divs:
        by_page[(d["event_edition_id"], d["source"])].append(d)
    for page, ds in by_page.items():
        page_groups = []
        for d in sorted(ds, key=lambda d: (min([DANCED_ORDER.get(x, 9) for x in d["rounds"]] or [9]), d["division"])):
            key = competition_key(d["division"], d["wsdc_division"])
            g = next((g for g in page_groups if g["key"] == key and not g["slots"] & set(d["slots"])), None)
            if g is None:
                g = {"edition": page[0], "source": page[1], "key": key, "slots": set(), "parts": [],
                     "wsdc_division": d["wsdc_division"], "bucket": d["bucket"]}
                page_groups.append(g)
            g["parts"].append(d)
            g["slots"] |= set(d["slots"])
            if not g["wsdc_division"] and d["wsdc_division"]:
                g["wsdc_division"] = d["wsdc_division"]
        groups.extend(page_groups)
    for i, g in enumerate(groups):
        last = max(g["parts"], key=lambda p: (max([DANCED_ORDER.get(x, 9) for x in p["rounds"]] or [0]), p["rows"]))
        g["name"] = display_name(last["division"], bool(PRO_AM.search(last["division"] or "")))
        for p in g["parts"]:
            member[(g["edition"], g["source"], p["division"])] = i
    return groups, member


def wsdc_records(con):
    """{(edition, wsdc division, role): {...}} from WSDC's placements, the backup and the forms."""
    recs = defaultdict(dict)
    for ed, div, role, finalists, points, winner, date in con.execute("""
        SELECT
            'wsdc:' || event_id || ':' || strftime(event_date, '%B %Y') AS event_edition_id,
            division_name,
            role,
            count(*),
            sum(points),
            max(points) FILTER (WHERE result = '1'),
            any_value(event_date)
        FROM wsdc_placements
        WHERE dance_style = 'West Coast Swing'
        GROUP BY ALL
    """).fetchall():
        recs[(ed, div, role)].update(placements=finalists, points_total=points, winner_points=winner, month=date)
    if os.path.exists(BACKUP_DB):
        con.execute("ATTACH '%s' AS b (READ_ONLY)" % BACKUP_DB.replace("'", "''"))
        for ed, div, role, n, finals in con.execute("""
            SELECT
                'wsdc:' || ce.event_id || ':' || strftime(coalesce(ce.end_date, ce.start_date), '%B %Y'),
                d.name,
                r.role,
                CASE r.role WHEN 'leader' THEN c.leader_count ELSE c.follower_count END,
                c.finals_count
            FROM b.competitions AS c
            JOIN b.competitionevents AS ce
                ON ce.id = c.competitionevent_id
            JOIN b.divisions AS d
                ON d.id = c.division_id
            JOIN b.dancetypes AS dt
                ON dt.id = c.dancetype_id
            CROSS JOIN (VALUES ('leader'), ('follower')) AS r(role)
            WHERE dt.name = 'West Coast Swing'
        """).fetchall():
            if n:  # 0 / blank: a placeholder for a division not held
                recs[(ed, div, role)].update(backup_entrants=n, backup_finals=finals or None)
    else:
        print("  (no WSDC backup at %s: counts from the forms and scrapes only)" % BACKUP_DB)
    if catalog.exists("results_form_divisions"):
        for r in catalog.load("results_form_divisions"):
            ed = "wsdc:%s:%s" % (r["wsdc_event_id"], r["wsdc_event_date"].strftime("%B %Y"))
            rounds = [k for k in ("prelim", "quarter", "semi") if r[k + "s"]] + ["final"] \
                if r["prelims"] is not None else None
            recs[(ed, r["division"], r["role"])].update(
                form_entrants=r["entrants"], form_finals=r["finals_couples"], tier_declared=r["tier_declared"],
                form_rounds=rounds, form_file=r["filename"])
    return recs


def build(con):
    results = catalog.path("primary_results").replace("'", "''")
    con.execute("CREATE OR REPLACE VIEW results AS SELECT * FROM read_parquet('%s')" % results)
    con.execute("CREATE OR REPLACE VIEW wsdc_placements AS SELECT * FROM read_parquet('%s')"
                % catalog.path("wsdc_placements").replace("'", "''"))
    editions = {e: (n, w, d) for e, n, w, d in con.execute("""
        SELECT event_edition_id, any_value(event_edition_name), any_value(wsdc_event_id), min(event_edition_date)
        FROM results GROUP BY 1""").fetchall()}

    # ---- scraped competitions
    cols = ["event_edition_id", "source", "division", "wsdc_division", "bucket", "rounds", "slots", "rows"]
    divs = [dict(zip(cols, r)) for r in con.execute("""
        SELECT
            event_edition_id,
            source,
            raw_division,
            any_value(wsdc_division),
            any_value(competition_bucket),
            list(DISTINCT round),
            list(DISTINCT coalesce(round, '') || ':' || coalesce(role, '')),
            count(*)
        FROM results
        WHERE source IS NOT NULL
        GROUP BY event_edition_id, source, raw_division
    """).fetchall()]
    groups, member = group_divisions(divs)
    con.execute("CREATE OR REPLACE TABLE member (event_edition_id VARCHAR, source VARCHAR, raw_division VARCHAR, g INTEGER)")
    con.executemany("INSERT INTO member VALUES (?, ?, ?, ?)", [k + (v,) for k, v in member.items()])
    scraped = defaultdict(dict)  # g -> role -> stats
    for g, role, entrants, finalists, rounds in con.execute("""
        WITH
            rows_ AS (
                SELECT
                    *,
                    row_number() OVER () AS rn
                FROM results
                WHERE source IS NOT NULL
            ),

            per_round AS (
                -- entrants: distinct dancers (a leader dancing twice in a final is one entrant; a
                -- redacted or unidentified row counts once each); finalists: couples, i.e. rows
                SELECT
                    m.g,
                    r.role,
                    r.round,
                    count(DISTINCT CASE WHEN r.identity IS NULL OR r.identity IN ('', 'redacted')
                                        THEN 'row:' || r.rn ELSE r.identity END) AS dancers,
                    count(*) AS n
                FROM rows_ AS r
                JOIN member AS m
                    USING (event_edition_id, source, raw_division)
                GROUP BY ALL
            )
        SELECT
            g,
            role,
            max(dancers),
            max(n) FILTER (WHERE round = 'final'),
            list(DISTINCT round)
        FROM per_round
        GROUP BY ALL
    """).fetchall():
        scraped[g][role] = {"entrants": entrants, "finalists": finalists,
                            "rounds": sorted([x for x in rounds if x], key=lambda x: DANCED_ORDER.get(x, 9))}

    # ---- WSDC's records, matched to the scraped competition carrying the division (the biggest, if two)
    recs = wsdc_records(con)
    wsdc_home = {}
    for i, g in enumerate(groups):
        if g["wsdc_division"] and g["bucket"] in ("wsdc_pointed_leveled", "wsdc_pointed_other"):
            k = (g["edition"], g["wsdc_division"])
            rows = sum(p["rows"] for p in g["parts"])
            if k not in wsdc_home or rows > wsdc_home[k][1]:
                wsdc_home[k] = (i, rows)
    home_of = {v[0]: k for k, v in wsdc_home.items()}

    out, review, seen_ids = [], [], defaultdict(int)

    def comp_id(edition, key):
        base = "%s|%s" % (edition, key)
        seen_ids[base] += 1
        return base if seen_ids[base] == 1 else "%s#%d" % (base, seen_ids[base])

    def row(edition, cid, name, wsdc_division, bucket, pointed, role, scr, rec, source, source_divisions):
        info, rec = {}, rec or {}
        # entrants
        cands = [("wsdc_backup", rec.get("backup_entrants")), ("results_form", rec.get("form_entrants")),
                 ("scraped", (scr or {}).get("entrants"))]
        src, entrants = next(((s, v) for s, v in cands if v), (None, None))
        info["entrants"] = {"source": src, **{s: v for s, v in cands if v and s != src and v != entrants}}
        # finalists
        fin_cands = [("wsdc_backup", rec.get("backup_finals")), ("results_form", rec.get("form_finals")),
                     ("scraped", (scr or {}).get("finalists")), ("wsdc_placements", rec.get("placements"))]
        fsrc, finalists = next(((s, v) for s, v in fin_cands if v), (None, None))
        info["finalists"] = {"source": fsrc, **{s: v for s, v in fin_cands if v and s != fsrc and v != finalists}}
        # rounds
        if rec.get("form_rounds"):
            rounds, rsrc = rec["form_rounds"], "results_form"
        elif scr and scr.get("rounds"):
            rounds, rsrc = scr["rounds"], "scraped"
        elif rec.get("placements"):
            rounds, rsrc = ["final"], "wsdc_placements"
        else:
            rounds, rsrc = None, None
        info["rounds"] = {"source": rsrc}
        if rsrc == "results_form" and scr and scr.get("rounds") and scr["rounds"] != rounds:
            info["rounds"]["scraped"] = scr["rounds"]
            extra = [r for r in scr["rounds"] if r not in rounds]
            if extra:
                # the page shows a round the form doesn't list (a form left a semi out): the round was
                # danced, so it's in; the form's own list stays in row_info and the review
                info["rounds"] = {"source": "results_form + scraped", "form": rounds, "scraped": scr["rounds"]}
                review.append({"check": "form lists fewer rounds than scraped", "event_edition_id": edition,
                               "competition": name, "role": role, "value": ", ".join(rounds),
                               "compared_with": ", ".join(scr["rounds"]),
                               "detail": "form %s leaves out %s" % (rec.get("form_file"), ", ".join(extra))})
                rounds = sorted(set(rounds) | set(extra), key=lambda r: DANCED_ORDER.get(r, 9))
        # tier: WSDC-pointed only
        tier = None
        month = rec.get("month") or (editions.get(edition, (None, None, None))[2])
        if pointed and month:
            scored = R.tier_from_winner(month, rec.get("winner_points")) if rec.get("winner_points") else None
            implied = R.tier_for(month, entrants) if entrants else None
            declared = rec.get("tier_declared")
            tier, tsrc = next(((v, s) for s, v in (("winner points", scored), ("entrant count", implied),
                                                    ("results form", declared)) if v), (None, None))
            info["tier"] = {"source": tsrc, **{k: v for k, v in (("scored", scored), ("implied", implied),
                                                               ("declared", declared)) if v and v != tier}}
            if declared and scored and declared != scored:
                review.append({"check": "declared tier differs", "event_edition_id": edition, "competition": name,
                               "role": role, "value": str(declared), "compared_with": str(scored),
                               "detail": "the form (%s) declares Tier %d; the winner's points are Tier %d's"
                                         % (rec.get("form_file"), declared, scored)})
        if rec.get("backup_entrants") and rec.get("form_entrants") and rec["backup_entrants"] != rec["form_entrants"]:
            review.append({"check": "form and backup counts differ", "event_edition_id": edition, "competition": name,
                           "role": role, "value": str(rec["form_entrants"]), "compared_with": str(rec["backup_entrants"]),
                           "detail": "form %s" % rec.get("form_file")})
        official = rec.get("backup_entrants") or rec.get("form_entrants")
        # a page without its prelim (often a final alone) is short of WSDC's count by design: not a disagreement
        partial = scr and not any(x in (scr.get("rounds") or []) for x in ("prelim", "quarter", "semi")) \
            and scr.get("entrants") and scr["entrants"] < (official or 0)
        if official and scr and scr.get("entrants") and not partial \
                and abs(scr["entrants"] - official) > max(2, 0.1 * official):
            review.append({"check": "scraped entrants differ from WSDC's count", "event_edition_id": edition,
                           "competition": name, "role": role, "value": str(scr["entrants"]),
                           "compared_with": str(official),
                           "detail": "the page's largest round against the %s" % (
                               "backup" if rec.get("backup_entrants") else "results form")})
        sources = [s for s, on in (("wsdc_backup", rec.get("backup_entrants")), ("results_form", rec.get("form_file")),
                                   ("wsdc_registry", rec.get("placements")), (source, scr)) if on and s]
        ed_name, ed_wsdc, ed_date = editions.get(edition, (None, None, None))
        return {"event_edition_id": edition, "wsdc_event_id": ed_wsdc, "event_edition_name": ed_name,
                "event_edition_date": ed_date, "competition_id": cid, "competition": name,
                "wsdc_division": wsdc_division, "competition_type": competition_type(name, wsdc_division),
                "competition_bucket": bucket, "wsdc_pointed": pointed, "role": role,
                "entrants": entrants, "finalists": finalists, "rounds": rounds, "tier": tier,
                "points_total": rec.get("points_total"), "winner_points": rec.get("winner_points"),
                "source": source, "source_divisions": source_divisions, "sources": sources,
                "row_info": json.dumps(info, default=str)}

    for i, g in enumerate(groups):
        wsdc_key = home_of.get(i)
        pointed = wsdc_key is not None
        cid = comp_id(g["edition"], g["key"])
        roles = set(scraped[i]) | ({r for (e, d, r) in recs if (e, d) == wsdc_key} if pointed else set())
        for role in sorted(roles, key=lambda r: (r is None, r)):
            rec = recs.get((g["edition"], g["wsdc_division"], role)) if pointed else None
            out.append(row(g["edition"], cid, g["name"], g["wsdc_division"], g["bucket"], pointed, role,
                           scraped[i].get(role), rec, g["source"], [p["division"] for p in g["parts"]]))
    # WSDC records with no scraped page: one id per edition and division, both roles
    only_ids = {}
    for (ed, div, role), rec in sorted(recs.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2] or "")):
        if (ed, div) in wsdc_home or not (rec.get("placements") or rec.get("backup_entrants") or rec.get("form_entrants")):
            continue
        if ed not in editions:  # an edition results doesn't have (none expected)
            continue
        bucket = "wsdc_pointed_leveled" if div in LEVELS else "wsdc_pointed_other"
        if (ed, div) not in only_ids:
            only_ids[(ed, div)] = comp_id(ed, div.lower())
        out.append(row(ed, only_ids[(ed, div)], "%s Jack & Jill" % div if div not in ("Professional", "Teacher")
                       else div, div, bucket, bool(rec.get("placements")), role, None, rec, None, None))
    return out, review


def division_competitions(con):
    """Which competition each (edition, source, raw division, WSDC division) of results belongs to:
    the competition built from that scraped division, else the edition's WSDC-pointed competition
    for the WSDC division (a WSDC record alone), else a stand-in id (none expected)."""
    return con.execute("""
        WITH
            keys AS (
                SELECT DISTINCT
                    event_edition_id,
                    source,
                    raw_division,
                    wsdc_division
                FROM results
            ),

            scraped AS (
                SELECT
                    event_edition_id,
                    source,
                    raw_division,
                    min(competition_id) AS competition_id
                FROM (
                    SELECT
                        event_edition_id,
                        source,
                        unnest(source_divisions) AS raw_division,
                        competition_id
                    FROM c
                    WHERE source IS NOT NULL
                )
                GROUP BY ALL
            ),

            wsdc AS (
                SELECT
                    event_edition_id,
                    wsdc_division,
                    min(competition_id) AS competition_id
                FROM c
                WHERE wsdc_pointed
                    AND wsdc_division IS NOT NULL
                GROUP BY ALL
            )

        SELECT
            k.event_edition_id,
            k.source,
            k.raw_division,
            k.wsdc_division,
            coalesce(s.competition_id, w.competition_id,
                     k.event_edition_id || '|' || coalesce(k.wsdc_division, k.raw_division, '')) AS competition_id,
            CASE
                WHEN s.competition_id IS NOT NULL THEN 'scraped'
                WHEN w.competition_id IS NOT NULL THEN 'wsdc'
                ELSE 'fallback'
            END AS matched_by
        FROM keys AS k
        LEFT JOIN scraped AS s
            ON s.event_edition_id = k.event_edition_id AND s.source = k.source AND s.raw_division = k.raw_division
        LEFT JOIN wsdc AS w
            ON w.event_edition_id = k.event_edition_id AND w.wsdc_division = k.wsdc_division
    """).df().to_dict("records")


def main():
    con = duckdb.connect()
    rows, review = build(con)
    catalog.save("primary_competitions", rows)
    catalog.save("competitions_review", review)
    t = catalog.to_table("primary_competitions", rows)
    con.register("c", t)
    crosswalk = division_competitions(con)
    catalog.save("competition_divisions", crosswalk)
    matched = {}
    for r in crosswalk:
        matched[r["matched_by"]] = matched.get(r["matched_by"], 0) + 1
    print("competition_divisions: %d results divisions, matched by %s" % (len(crosswalk), matched))
    print(con.execute("""
        SELECT
            competition_type,
            wsdc_pointed,
            count(DISTINCT competition_id) AS competitions,
            count(*) AS competition_roles,
            round(avg((entrants IS NOT NULL)::INT), 3) AS with_entrants,
            round(avg((tier IS NOT NULL)::INT), 3) AS with_tier
        FROM c
        GROUP BY ALL
        ORDER BY competitions DESC
    """).df().to_string(index=False))
    print(con.execute("""
        SELECT
            json_extract_string(row_info, '$.entrants.source') AS entrants_from,
            count(*) AS n
        FROM c
        GROUP BY ALL
        ORDER BY n DESC
    """).df().to_string(index=False))
    print("review: %d rows -> %s" % (len(review), catalog.path("competitions_review")))
    print("wrote %s" % catalog.path("primary_competitions"))


if __name__ == "__main__":
    main()
