"""04_feature: division_fields -- one row per WSDC-pointed leveled division (Newcomer ->
Champions) at an event edition, per role: how many dancers entered, how many reached the final,
how many earned points, and the points handed out. Built for the odds-per-entry analysis in
Analysis/Todd's Scratch/Division Progression.ipynb (DECISIONS.md [172]/[173]), and as the base for
field-strength work.

Reads `competitions` ([211]) and `wsdc_placements`. Since [213] every division WSDC recorded is
here, scraped or not: the entrant count is WSDC's own (its MySQL backup from 2011, else its results
form), else -- for a division WSDC has no count for -- the scraped page's largest round.

  entrants       WSDC's count of entrants in the role; else the scraped largest round (distinct
                 dancers); blank before 2011 for a division we never scraped.
  entrants_wsdc  the count is WSDC's own.
  scraped_rounds rounds of the division we scraped in the role (0 if none).
  entrants_scraped  the scraped page's largest round (distinct dancers); blank if not scraped.
  scraped_complete  scraped, and within 2 entrants (or 10%) of WSDC's count: the scrape holds the
                 whole field, so every entrant can be ranked from it (what `usable` meant before [213]).
  finalists      couples in the final: WSDC's count, else the scraped final, else WSDC's placements.
  pointed        finalists WSDC recorded with points; points: their total.
  tier_wsdc      the tier WSDC's winner was paid for (wsdc_rules.tier_from_winner).
  tier_entrants  the tier the entrant count implies (wsdc_rules.tier_for).
  usable         the entrant count is WSDC's own and its tier matches the winner's, from 2009 (2004-06
                 had one scale for every size; the 2007-08 table's tier changed too often in
                 practice to check against). With WSDC's counts the two tiers agree on every
                 division ([211]). Before [213] `usable` meant a scraped count in WSDC's tier.
  table_points   wsdc_rules.division_points(entrants, finalists): what the table hands out.

Usage: py division_fields.py
"""
import json
import os
import sys

import duckdb

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))  # catalog.py, wsdc_rules.py
import catalog  # noqa: E402
import wsdc_rules as R  # noqa: E402

LADDER_NAMES = [R.LEVEL_NAMES[lv] for lv in R.LEVELS]


def build():
    con = duckdb.connect()
    for name, dataset in (("competitions", "primary_competitions"), ("wsdc_placements", "wsdc_placements")):
        con.execute("CREATE VIEW %s AS SELECT * FROM read_parquet('%s')"
                    % (name, catalog.path(dataset).replace("'", "''")))
    res = con.execute("""
        WITH
            pointed AS (
                SELECT
                    'wsdc:' || event_id || ':' || strftime(event_date, '%%B %%Y') AS event_edition_id,
                    division_name AS wsdc_division,
                    role,
                    count(*) FILTER (WHERE points > 0) AS pointed
                FROM wsdc_placements
                WHERE dance_style = 'West Coast Swing'
                GROUP BY ALL
            )

        SELECT
            c.event_edition_id,
            c.wsdc_event_id,
            c.event_edition_name,
            c.event_edition_date,
            c.wsdc_division,
            c.role,
            CASE WHEN c.source IS NULL THEN 0 ELSE len(c.rounds) END AS scraped_rounds,
            c.entrants,
            json_extract_string(c.row_info, '$.entrants.source') IN ('wsdc_backup', 'results_form') AS entrants_wsdc,
            CASE WHEN c.source IS NOT NULL
                 THEN coalesce(json_extract(c.row_info, '$.entrants.scraped')::INT, c.entrants) END AS entrants_scraped,
            c.finalists,
            coalesce(p.pointed, 0) AS pointed,
            coalesce(c.points_total, 0) AS points,
            c.winner_points
        FROM competitions AS c
        LEFT JOIN pointed AS p USING (event_edition_id, wsdc_division, role)
        WHERE c.wsdc_pointed
            AND c.wsdc_division IN (%s)
            AND c.role IN ('leader', 'follower')
            AND c.event_edition_date IS NOT NULL
        ORDER BY c.event_edition_date, c.event_edition_id, c.wsdc_division, c.role
    """ % ", ".join("'%s'" % n for n in LADDER_NAMES))
    cols = [d[0] for d in res.description]
    out = []
    for r in res.fetchall():
        d = dict(zip(cols, r))
        on = d["event_edition_date"]
        d["entrants_wsdc"] = bool(d["entrants_wsdc"])
        d["scraped_complete"] = bool(d["entrants_scraped"] and d["entrants"]
                                     and abs(d["entrants_scraped"] - d["entrants"]) <= max(2, 0.1 * d["entrants"]))
        d["tier_wsdc"] = R.tier_from_winner(on, d["winner_points"]) if d["winner_points"] else None
        d["tier_entrants"] = R.tier_for(on, d["entrants"]) if d["entrants"] else None
        d["usable"] = (on.year >= 2009 and d["entrants_wsdc"] and d["tier_wsdc"] is not None
                       and d["tier_wsdc"] == d["tier_entrants"])
        d["table_points"] = (R.division_points(on, d["entrants"], d["finalists"])
                             if d["entrants"] and d["finalists"] else None)
        out.append(d)
    return out


def main():
    print("division_fields: building from competitions ...", flush=True)
    rows = build()
    path = catalog.save("division_fields", rows)
    recent = [r for r in rows if r["event_edition_date"].year >= 2018]
    print("  %d divisions (%d usable); since 2018: %d (%d usable, %d scraped) -> %s"
          % (len(rows), sum(r["usable"] for r in rows), len(recent), sum(r["usable"] for r in recent),
             sum(1 for r in recent if r["scraped_rounds"]), path), flush=True)


if __name__ == "__main__":
    main()
