"""04_feature: division_fields -- one row per WSDC-pointed leveled division (Newcomer ->
Champions) at an event edition, per role, that we scraped: how many dancers entered, how
many reached the final, how many earned points, and the points handed out. Built for the
odds-per-entry analysis in Analysis/Todd's Scratch/Division Progression.ipynb (DECISIONS.md [172]/[173]),
and as the base for field-strength work.

Reads `results`. A division needs at least one scraped round to be here -- divisions WSDC
records that we never scraped have no entrant count.

  entrants     the largest scraped round's row count in the role, or the final's (scraped and
               WSDC-only rows) if larger. Prelims are usually the largest round.
  finalists    rows in the final, in the role (scraped and WSDC-only).
  pointed      finalists WSDC recorded with points; points: their total.
  usable       the scraped size falls in the tier WSDC's winner was paid for
               (wsdc_rules.tier_for vs tier_from_winner). A division whose prelims we're
               missing looks smaller than its tier, so this drops it; 98% of 2018+ divisions
               pass. Nothing before 2009 is usable: 2004-06 had one scale for every size, and
               the 2007-08 table's tier changed too often in practice to check against.
               (Until 2011 tiers counted couples, the smaller role; per-role entrants are a
               close stand-in.)

Usage: py division_fields.py
"""
import os
import sys

import duckdb

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))  # catalog.py, wsdc_rules.py
import catalog  # noqa: E402
import wsdc_rules as R  # noqa: E402

LADDER_NAMES = [R.LEVEL_NAMES[lv] for lv in R.LEVELS]


def build():
    con = duckdb.connect()
    con.execute("CREATE VIEW results AS SELECT * FROM read_parquet('%s')"
                % catalog.path("results").replace("'", "''"))
    rows = con.execute("""
        WITH r AS (
            SELECT * FROM results
            WHERE competition_bucket = 'wsdc_pointed_leveled' AND role IN ('leader', 'follower')
              AND wsdc_division IN (%s) AND event_edition_date IS NOT NULL),
        rounds AS (
            SELECT event_edition_id, wsdc_division, role, round, count(*) AS scraped
            FROM r WHERE source IS NOT NULL GROUP BY ALL),
        biggest AS (
            SELECT event_edition_id, wsdc_division, role, max(scraped) AS max_scraped, count(*) AS n_rounds
            FROM rounds GROUP BY ALL)
        SELECT r.event_edition_id, any_value(r.wsdc_event_id) AS wsdc_event_id,
               any_value(r.event_edition_name) AS event_edition_name,
               any_value(r.event_edition_date) AS event_edition_date,
               r.wsdc_division, r.role, any_value(b.n_rounds) AS scraped_rounds,
               greatest(any_value(b.max_scraped), count(*) FILTER (WHERE r.round = 'final')) AS entrants,
               count(*) FILTER (WHERE r.round = 'final') AS finalists,
               count(*) FILTER (WHERE r.points > 0) AS pointed,
               coalesce(sum(r.points), 0) AS points,
               max(r.points) FILTER (WHERE r.wsdc_place = '1') AS winner_points
        FROM r JOIN biggest b USING (event_edition_id, wsdc_division, role)
        GROUP BY r.event_edition_id, r.wsdc_division, r.role
        ORDER BY event_edition_date, r.event_edition_id, r.wsdc_division, r.role
    """ % ", ".join("'%s'" % n for n in LADDER_NAMES)).fetchall()
    cols = ["event_edition_id", "wsdc_event_id", "event_edition_name", "event_edition_date", "wsdc_division",
            "role", "scraped_rounds", "entrants", "finalists", "pointed", "points", "winner_points"]
    out = []
    for r in rows:
        d = dict(zip(cols, r))
        on = d["event_edition_date"]
        d["tier_wsdc"] = R.tier_from_winner(on, d["winner_points"]) if d["winner_points"] else None
        d["tier_scraped"] = R.tier_for(on, d["entrants"])
        d["usable"] = (on.year >= 2009 and d["tier_wsdc"] is not None
                       and d["tier_wsdc"] == d["tier_scraped"])
        d["table_points"] = R.division_points(on, d["entrants"], d["finalists"])
        out.append(d)
    return out


def main():
    print("division_fields: building from results ...", flush=True)
    rows = build()
    path = catalog.save("division_fields", rows)
    recent = [r for r in rows if r["event_edition_date"].year >= 2018]
    print("  %d divisions (%d usable); since 2018: %d (%d usable) -> %s"
          % (len(rows), sum(r["usable"] for r in rows), len(recent), sum(r["usable"] for r in recent), path),
          flush=True)


if __name__ == "__main__":
    main()
