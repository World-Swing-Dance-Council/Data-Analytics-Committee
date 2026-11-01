"""04_feature: level_spells -- one row per dancer, role and level on WSDC's point
ladder (Newcomer -> Champions), describing the dancer's time at that level: when
they started scoring there, whether and when they moved up, and how many results
and points it took. Built for survival analysis of "how long does it take to
advance, and is it harder than it used to be?" (DECISIONS.md [171]).

Reads wsdc_placements (WSDC's own records -- complete back to the 1990s, so no
scrape-coverage problem) for the spells themselves, and `results` only to extend
how long we could have watched a dancer (their last appearance in any scraped
round, prelims included). The rules in force come from wsdc_rules.py.

A spell:
  - starts at the dancer's FIRST POINTED RESULT at the level, in that role
    (`first_point_date`). Levels where they only ever had 0-point records get no
    row. WSDC records only finals, so time before the first point is invisible.
  - ends at their first WSDC record of any kind at ANY higher level in that role,
    on or after the start (`advanced_date`, `advanced_to`; skipping a level counts).
    That record locks them in (the chart's "or 1 point at the next level").
  - otherwise is censored -- not a failure, just "not yet" -- at `censored_at`, the
    later of their last WSDC record in that role and their last scraped appearance
    in that role. WSDC dates are months, so durations are whole months; a move up
    in the same month as the first point is 0 months.
  - `came_down`: they already had a record above this level BEFORE the spell
    started (e.g. an All-Star moved back to Advanced). Exclude these from
    progression analysis.

Only West Coast Swing records count. Placements are kept as WSDC records them,
including the ~300 duplicate records of one dancer at one edition.

Usage: py level_spells.py
"""
import datetime
import os
import sys

import duckdb

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))  # catalog.py, wsdc_rules.py
import catalog  # noqa: E402
import wsdc_rules as R  # noqa: E402

LEVEL_RANK = {lv: i for i, lv in enumerate(R.LEVELS)}


def months_between(a, b):
    return (b.year - a.year) * 12 + (b.month - a.month)


def build():
    con = duckdb.connect()
    con.execute("CREATE TABLE p AS SELECT wscid, role, division_abbr AS level, event_date, points "
                "FROM read_parquet(?) WHERE dance_style = 'West Coast Swing' AND division_abbr IN (%s)"
                % ", ".join("'%s'" % lv for lv in R.LEVELS), [catalog.path("wsdc_placements")])
    con.execute("CREATE TABLE lvl AS SELECT * FROM (VALUES %s) t(level, rank)"
                % ", ".join("('%s', %d)" % (lv, i) for lv, i in LEVEL_RANK.items()))

    # last appearance per dancer and role: WSDC's records, and any scraped round
    con.execute("CREATE TABLE seen AS SELECT wscid, role, max(event_date) AS last_seen_wsdc FROM p GROUP BY ALL")
    if catalog.exists("results"):
        con.execute("CREATE TABLE seen_scraped AS SELECT identity AS wscid, role, "
                    "max(event_edition_date) AS last_seen_scraped FROM read_parquet(?) "
                    "WHERE source IS NOT NULL AND role IN ('leader', 'follower') "
                    "AND regexp_full_match(identity, '[0-9]+') GROUP BY ALL", [catalog.path("results")])
    else:
        con.execute("CREATE TABLE seen_scraped (wscid VARCHAR, role VARCHAR, last_seen_scraped DATE)")
    data_end = con.execute("SELECT max(event_date) FROM p").fetchone()[0]

    rows = con.execute("""
        WITH pr AS (SELECT p.*, lvl.rank FROM p JOIN lvl USING (level)),
        spell AS (
            SELECT wscid, role, level, any_value(rank) AS rank,
                   min(event_date) FILTER (WHERE points > 0) AS first_point_date
            FROM pr GROUP BY ALL HAVING first_point_date IS NOT NULL),
        up AS (  -- first record above the level, on or after the spell's start
            SELECT s.wscid, s.role, s.level,
                   arg_min(pr.level, (pr.event_date, -pr.rank)) AS advanced_to,
                   min(pr.event_date) AS advanced_date
            FROM spell s JOIN pr ON pr.wscid = s.wscid AND pr.role = s.role
                 AND pr.rank > s.rank AND pr.event_date >= s.first_point_date
            GROUP BY ALL),
        down AS (  -- above the level before the spell started
            SELECT DISTINCT s.wscid, s.role, s.level
            FROM spell s JOIN pr ON pr.wscid = s.wscid AND pr.role = s.role
                 AND pr.rank > s.rank AND pr.event_date < s.first_point_date),
        prev AS (  -- the highest level below, with a record before the spell started
            SELECT s.wscid, s.role, s.level, arg_max(pr.level, pr.rank) AS entered_from
            FROM spell s JOIN pr ON pr.wscid = s.wscid AND pr.role = s.role
                 AND pr.rank < s.rank AND pr.event_date < s.first_point_date
            GROUP BY ALL),
        at_level AS (  -- results at the level, up to the move up (same month included)
            SELECT s.wscid, s.role, s.level,
                   count(*) FILTER (WHERE pr.points > 0) AS pointed_results,
                   sum(pr.points) AS points,
                   max(pr.event_date) AS last_result_date
            FROM spell s
            LEFT JOIN up USING (wscid, role, level)
            JOIN pr ON pr.wscid = s.wscid AND pr.role = s.role AND pr.level = s.level
                 AND pr.event_date >= s.first_point_date
                 AND (up.advanced_date IS NULL OR pr.event_date <= up.advanced_date)
            GROUP BY ALL),
        total AS (
            SELECT wscid, role, level, sum(points) AS points_all_time FROM pr GROUP BY ALL)
        SELECT s.wscid, s.role, s.level, s.first_point_date, prev.entered_from,
               down.wscid IS NOT NULL AS came_down,
               up.advanced_to, up.advanced_date,
               a.pointed_results, a.points, t.points_all_time, a.last_result_date,
               seen.last_seen_wsdc, ss.last_seen_scraped
        FROM spell s
        LEFT JOIN up USING (wscid, role, level)
        LEFT JOIN down USING (wscid, role, level)
        LEFT JOIN prev USING (wscid, role, level)
        JOIN at_level a USING (wscid, role, level)
        JOIN total t USING (wscid, role, level)
        JOIN seen USING (wscid, role)
        LEFT JOIN seen_scraped ss USING (wscid, role)
        ORDER BY s.wscid::INT, s.role, s.rank
    """).fetchall()
    cols = ["wscid", "role", "level", "first_point_date", "entered_from", "came_down", "advanced_to",
            "advanced_date", "pointed_results", "points", "points_all_time", "last_result_date",
            "last_seen_wsdc", "last_seen_scraped"]

    out = []
    for r in rows:
        d = dict(zip(cols, r))
        d["advanced"] = d["advanced_date"] is not None
        if d["advanced"]:
            d["censored_at"] = None
            d["months"] = months_between(d["first_point_date"], d["advanced_date"])
        else:
            d["censored_at"] = max(x for x in (d["last_seen_wsdc"], d["last_seen_scraped"]) if x)
            d["months"] = months_between(d["first_point_date"], d["censored_at"])
        rule = R.advancement_rule(d["level"], d["first_point_date"])
        d["rule_period"] = R._when(rule.start, rule.end) if rule else None
        d["rule_allowed"] = rule.allowed if rule else None
        d["rule_required"] = rule.required if rule else None
        d["rule_window_months"] = rule.window_months if rule else None
        d["rule_changed_during"] = bool(rule and rule.end and (d["advanced_date"] or d["censored_at"]) >= rule.end)
        d["data_end"] = data_end
        out.append(d)
    return out


def main():
    print("level_spells: building from wsdc_placements ...", flush=True)
    rows = build()
    path = catalog.save("level_spells", rows)
    n_adv = sum(r["advanced"] for r in rows)
    print("  %d spells (%d advanced, %d censored, %d came down) -> %s"
          % (len(rows), n_adv, len(rows) - n_adv, sum(r["came_down"] for r in rows), path), flush=True)


if __name__ == "__main__":
    main()
