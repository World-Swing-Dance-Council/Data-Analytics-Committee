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

When the dancer became eligible to move on ([218]), from the same WSDC records, checked at every month
they earned points at the level and at every later rule change (a rule can lower the bar, or drop a
window, while they're not competing):
  allowed_date     the first such month their points reached the allowed mark of the rule then in
                   force (the required mark where there's no allowed one): all points at the level up to
                   and including that month, or the last 36 active months' where the rule has a window
                   (the April 2020 - June 2021 pause doesn't count). Over all their records at the level,
                   so it can fall after advanced_date: they moved up before holding the points.
  allowed_by       points | rule_change: what put them over (a rule change counts the points held
                   before its month, so a dancer already over the mark when the rule began is
                   rule_change, and one who crossed in the rule's first month is points)
  allowed_mark     the mark they reached; allowed_advisory: it was a recommendation, not a cap
                   (most levels before 2015)
  required_date, required_by   the same for the required mark (not the 2023 rules' "1 point one level
                   up", which is the move itself)
Champions has no move-up dates: its marks are for entering it. Promotions by Division.ipynb reads these.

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
from dancer_entries import load_rules  # noqa: E402  (the advancement rules as a table, active_months)

LEVEL_RANK = {lv: i for i, lv in enumerate(R.LEVELS)}


def months_between(a, b):
    return (b.year - a.year) * 12 + (b.month - a.month)


EMPTY_ELIGIBILITY = {"allowed_date": None, "allowed_by": None, "allowed_mark": None, "allowed_advisory": None,
                     "required_date": None, "required_by": None}


def eligibility(con, data_end):
    """{(wscid, role, level): the allowed / required dates}: see the docstring."""
    load_rules(con)
    con.execute("""
        CREATE TABLE level_points AS
        SELECT wscid, role, level, event_date AS d, sum(points) AS points
        FROM p
        WHERE points > 0 AND level <> 'CHMP'
        GROUP BY ALL
    """)
    res = con.execute("""
        WITH
            checks AS (
                SELECT DISTINCT wscid, role, level, d, false AS rule_change
                FROM level_points

                UNION ALL

                SELECT DISTINCT p.wscid, p.role, p.level, r.start_date AS d, true AS rule_change
                FROM level_points AS p
                JOIN advancement_rules AS r
                    ON r.level = p.level AND p.d < r.start_date AND r.start_date <= ?
            ),

            held AS (
                SELECT
                    c.wscid, c.role, c.level, c.d, c.rule_change,
                    sum(p.points) AS points_all_time,
                    coalesce(sum(p.points) FILTER (WHERE active_months(p.d, c.d) <= 36), 0) AS points_36_months
                FROM checks AS c
                JOIN level_points AS p
                    ON p.wscid = c.wscid AND p.role = c.role AND p.level = c.level
                    -- a rule change counts only points from earlier months: points earned in the
                    -- rule's first month are the points check's
                    AND (p.d < c.d OR (p.d = c.d AND NOT c.rule_change))
                GROUP BY ALL
            ),

            judged AS (
                SELECT
                    h.*,
                    CASE WHEN r.window_months IS NOT NULL THEN h.points_36_months ELSE h.points_all_time END AS counted,
                    coalesce(r.allowed, r.required) AS mark,
                    r.required,
                    r.advisory
                FROM held AS h
                JOIN advancement_rules AS r
                    ON r.level = h.level AND h.d >= r.start_date AND h.d < r.end_date
            )

        SELECT
            wscid, role, level,
            min(d) FILTER (WHERE counted >= mark) AS allowed_date,
            arg_min(CASE WHEN rule_change THEN 'rule_change' ELSE 'points' END, (d, NOT rule_change))
                FILTER (WHERE counted >= mark) AS allowed_by,
            arg_min(mark, (d, NOT rule_change)) FILTER (WHERE counted >= mark) AS allowed_mark,
            arg_min(advisory, (d, NOT rule_change)) FILTER (WHERE counted >= mark) AS allowed_advisory,
            min(d) FILTER (WHERE counted >= required) AS required_date,
            arg_min(CASE WHEN rule_change THEN 'rule_change' ELSE 'points' END, (d, NOT rule_change))
                FILTER (WHERE counted >= required) AS required_by
        FROM judged
        GROUP BY ALL
    """, [data_end])
    cols = [x[0] for x in res.description]
    return {(r[0], r[1], r[2]): dict(zip(cols[3:], r[3:])) for r in res.fetchall()}


def build():
    con = duckdb.connect()
    con.execute("CREATE TABLE p AS SELECT wscid, role, division_abbr AS level, event_date, points "
                "FROM read_parquet(?) WHERE dance_style = 'West Coast Swing' AND division_abbr IN (%s)"
                % ", ".join("'%s'" % lv for lv in R.LEVELS), [catalog.path("wsdc_placements")])
    con.execute("CREATE TABLE lvl AS SELECT * FROM (VALUES %s) t(level, rank)"
                % ", ".join("('%s', %d)" % (lv, i) for lv, i in LEVEL_RANK.items()))

    # last appearance per dancer and role: WSDC's records, and any scraped round
    con.execute("CREATE TABLE seen AS SELECT wscid, role, max(event_date) AS last_seen_wsdc FROM p GROUP BY ALL")
    if catalog.exists("primary_results"):
        con.execute("CREATE TABLE seen_scraped AS SELECT identity AS wscid, role, "
                    "max(event_edition_date) AS last_seen_scraped FROM read_parquet(?) "
                    "WHERE source IS NOT NULL AND role IN ('leader', 'follower') "
                    "AND regexp_full_match(identity, '[0-9]+') GROUP BY ALL", [catalog.path("primary_results")])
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

    eligible = eligibility(con, data_end)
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
        d.update(eligible.get((d["wscid"], d["role"], d["level"]), EMPTY_ELIGIBILITY))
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
