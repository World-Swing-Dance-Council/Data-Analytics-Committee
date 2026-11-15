"""04_feature: dancer_entries -- one row per dancer, role and competition entered at an event edition
(DECISIONS.md [218]): how far they got, WSDC's place and points, and -- on the ladder divisions --
the points they held at the level going in and whether the rules then let (or made) them move up.

Built from `results` (every scraped round, plus WSDC's placements that no scraped row carries, so
WSDC points are complete) and `competitions` (which competition each row belongs to, its entrants and
tier). Hidden names ("redacted") are left out; name-only dancers (`n:`) and ambiguous identities stay,
without the eligibility columns, which need WSDC's points.

  competition_id   as in competitions; a WSDC record goes with its division's competition
  furthest_round   prelim / quarter / semi / final: the deepest round they're in
  final_place      their place in the final (the scoresheet's, else WSDC's); blank if not placed
  wsdc_place       WSDC's record: a number or "F"
  points           WSDC's points for the entry (0 if none)
  in_wsdc          WSDC recorded the entry (a placing; WSDC records finals only)
  scraped          a scraped page shows them in it
  division_scraped we have a scraped page for the competition in this role at all: for counting
                   entries, filter on this (an unscraped division shows only its WSDC finalists)
  division_scraped_complete  division_fields.scraped_complete: the scrape holds the whole field

Eligibility (WSDC ids, Newcomer to Champions), as the dancer went into the entry:
  points_at_level_before   WSDC points at this level, in this role, from editions with an EARLIER
                   date (an entry the same day doesn't count; a WSDC-only edition is dated the 1st of
                   its month)
  points_36_months_before  the same, earned within 36 active months (the April 2020 - June 2021
                   pandemic pause doesn't count, as the 2021 addendum froze the window)
  next_level_points_before WSDC points one level up, earlier (the 2023 rules: 1 point one level up
                   forces the move)
  rule_period, rule_allowed, rule_required, rule_window_months   wsdc_rules.advancement_rule() on
                   the entry's date
  points_counted   the window total where the rule has a window, else the all-time total
  allowed_to_move  (blank for Champions: its marks are for entering it) points_counted >= the allowed mark (the required mark where there's no allowed
                   one). Before 2015 most marks were recommendations: rule_advisory says so.
  allowed_after_entry  the entry's own points take points_counted to the allowed mark: the last
                   entry before a move up says whether the dancer held the points when they moved
  required_to_move points_counted >= the required mark, or next_level_points_before >= the rule's
                   next-level mark

Usage: py dancer_entries.py
"""
import os
import sys

import duckdb

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))  # catalog.py, wsdc_rules.py
import catalog  # noqa: E402
import wsdc_rules as R  # noqa: E402

FAR_PAST, FAR_FUTURE = "1900-01-01", "9999-12-31"


def load_rules(con):
    """wsdc_rules.ADVANCEMENT_RULES as a table (open ends filled in), and the active_months macro."""
    con.execute("""CREATE OR REPLACE TABLE advancement_rules (level VARCHAR, start_date DATE, end_date DATE,
                   period_label VARCHAR, allowed INT, required INT, required_next_level INT, window_months INT,
                   advisory BOOLEAN)""")
    con.executemany("INSERT INTO advancement_rules VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [(r.level, r.start or FAR_PAST, r.end or FAR_FUTURE, R._when(r.start, r.end), r.allowed,
                      r.required, r.required_next_level, r.window_months, r.advisory)
                     for r in R.ADVANCEMENT_RULES])
    # months from a to b, less any overlap with the pandemic pause (Apr 2020 to Jun 2021)
    con.execute("""CREATE OR REPLACE MACRO active_months(a, b) AS
        date_diff('month', a, b)
        - greatest(0, date_diff('month', greatest(a, DATE '2020-04-01'), least(b, DATE '2021-07-01')))""")
    # the same as an index: active_months(a, b) = active_index(b) - active_index(a) for a <= b
    con.execute("""CREATE OR REPLACE MACRO active_index(d) AS
        year(d) * 12 + month(d) - least(15, greatest(0, (year(d) * 12 + month(d)) - (2020 * 12 + 4)))""")


def build(con):
    for name in ("results", "competitions", "division_fields"):
        con.execute("CREATE VIEW %s AS SELECT * FROM read_parquet('%s')"
                    % (name, catalog.path(name).replace("'", "''")))
    con.execute("CREATE TABLE lvl AS SELECT * FROM (VALUES %s) t(level, level_name, level_rank)"
                % ", ".join("('%s', '%s', %d)" % (lv, R.LEVEL_NAMES[lv], i + 1) for i, lv in enumerate(R.LEVELS)))
    load_rules(con)
    con.execute("""
        CREATE TABLE entries AS
        WITH
            -- which competition each scraped division, and each WSDC division, belongs to
            scraped_comp AS (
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
                    FROM competitions
                    WHERE source IS NOT NULL
                )
                GROUP BY ALL
            ),

            wsdc_comp AS (
                SELECT
                    event_edition_id,
                    wsdc_division,
                    min(competition_id) AS competition_id
                FROM competitions
                WHERE wsdc_pointed AND wsdc_division IS NOT NULL
                GROUP BY ALL
            ),

            comp_role AS (
                SELECT
                    competition_id,
                    role,
                    any_value(competition) AS competition,
                    any_value(entrants) AS entrants,
                    any_value(tier) AS tier,
                    bool_or(source IS NOT NULL) AS division_scraped
                FROM competitions
                GROUP BY ALL
            ),

            rows AS (
                SELECT
                    r.identity,
                    r.role,
                    r.event_edition_id,
                    r.event_edition_name,
                    r.event_edition_date,
                    r.wsdc_division,
                    r.competition_bucket,
                    r.scoresheet_place,
                    r.wsdc_place,
                    r.points,
                    r.result_from_wsdc,
                    r.source,
                    coalesce(sc.competition_id, wc.competition_id,
                             r.event_edition_id || '|' || coalesce(r.wsdc_division, r.raw_division, '')) AS competition_id,
                    CASE r.round WHEN 'final' THEN 4 WHEN 'semi' THEN 3 WHEN 'quarter' THEN 2 ELSE 1 END AS stage
                FROM results AS r
                LEFT JOIN scraped_comp AS sc
                    ON sc.event_edition_id = r.event_edition_id AND sc.source = r.source
                    AND sc.raw_division = r.raw_division
                LEFT JOIN wsdc_comp AS wc
                    ON wc.event_edition_id = r.event_edition_id AND wc.wsdc_division = r.wsdc_division
                WHERE coalesce(r.identity, '') NOT IN ('', 'redacted')
            )

        SELECT
            r.identity,
            CASE WHEN regexp_full_match(r.identity, '[0-9]+') THEN r.identity END AS wscid,
            r.role,
            r.event_edition_id,
            any_value(r.event_edition_name) AS event_edition_name,
            any_value(r.event_edition_date) AS event_edition_date,
            year(any_value(r.event_edition_date)) AS year,
            r.competition_id,
            any_value(cr.competition) AS competition,
            any_value(r.wsdc_division) AS wsdc_division,
            any_value(l.level) AS level,
            any_value(l.level_rank) AS level_rank,
            any_value(r.competition_bucket) AS competition_bucket,
            CASE max(r.stage) WHEN 4 THEN 'final' WHEN 3 THEN 'semi' WHEN 2 THEN 'quarter' ELSE 'prelim' END
                AS furthest_round,
            max(r.stage) = 4 AS reached_final,
            min(coalesce(try_cast(split_part(r.scoresheet_place, '-', 1) AS INT), try_cast(r.wsdc_place AS INT)))
                FILTER (WHERE r.stage = 4) AS final_place,
            max(r.wsdc_place) AS wsdc_place,
            coalesce(max(r.points), 0) AS points,
            bool_or(r.result_from_wsdc) AS in_wsdc,
            bool_or(r.source IS NOT NULL) AS scraped,
            coalesce(any_value(cr.division_scraped), false) AS division_scraped,
            any_value(cr.entrants) AS entrants,
            any_value(cr.tier) AS tier
        FROM rows AS r
        LEFT JOIN comp_role AS cr ON cr.competition_id = r.competition_id AND cr.role = r.role
        LEFT JOIN lvl AS l ON l.level_name = r.wsdc_division AND r.competition_bucket = 'wsdc_pointed_leveled'
        GROUP BY r.identity, r.role, r.event_edition_id, r.competition_id
    """)
    con.execute("""
        CREATE TABLE elig AS
        WITH
            ladder AS (
                SELECT
                    identity,
                    role,
                    event_edition_id,
                    competition_id,
                    event_edition_date AS d,
                    level,
                    level_rank,
                    points
                FROM entries
                WHERE wscid IS NOT NULL AND level IS NOT NULL AND role IN ('leader', 'follower')
                    AND event_edition_date IS NOT NULL
            ),

            -- WSDC points by dancer, role, level and edition date, running totals in date order. `a` is the
            -- active-month index: months since year 0 less the pandemic pause, so that
            -- active_months(x, y) = a(y) - a(x)
            pts AS (
                SELECT
                    identity,
                    role,
                    level_rank,
                    d,
                    a,
                    sum(points) OVER (PARTITION BY identity, role, level_rank ORDER BY d) AS cum
                FROM (
                    SELECT
                        identity,
                        role,
                        level_rank,
                        event_edition_date AS d,
                        active_index(event_edition_date) AS a,
                        sum(points) AS points
                    FROM entries
                    WHERE wscid IS NOT NULL AND level IS NOT NULL AND points > 0 AND event_edition_date IS NOT NULL
                    GROUP BY ALL
                )
            ),

            -- the running total by active month (several dates can share one in the pause)
            pts_a AS (
                SELECT
                    identity,
                    role,
                    level_rank,
                    a,
                    max(cum) AS cum
                FROM pts
                GROUP BY ALL
            ),

            held AS (
                SELECT
                    e.identity,
                    e.role,
                    e.event_edition_id,
                    e.competition_id,
                    e.d,
                    e.level,
                    e.points,
                    coalesce(b.cum, 0) AS points_at_level_before,
                    coalesce(b.cum, 0) - coalesce(o.cum, 0) AS points_36_months_before,
                    coalesce(n.cum, 0) AS next_level_points_before
                FROM ladder AS e
                ASOF LEFT JOIN pts AS b
                    ON b.identity = e.identity AND b.role = e.role AND b.level_rank = e.level_rank AND e.d > b.d
                ASOF LEFT JOIN pts_a AS o  -- points earned more than 36 active months before
                    ON o.identity = e.identity AND o.role = e.role AND o.level_rank = e.level_rank
                    AND active_index(e.d) - 36 > o.a
                ASOF LEFT JOIN pts AS n
                    ON n.identity = e.identity AND n.role = e.role AND n.level_rank = e.level_rank + 1 AND e.d > n.d
            )

        SELECT
            h.identity,
            h.role,
            h.event_edition_id,
            h.competition_id,
            h.points_at_level_before,
            h.points_36_months_before,
            h.next_level_points_before,
            r.period_label AS rule_period,
            r.allowed AS rule_allowed,
            r.required AS rule_required,
            r.window_months AS rule_window_months,
            r.advisory AS rule_advisory,
            CASE WHEN r.window_months IS NOT NULL THEN h.points_36_months_before
                 ELSE h.points_at_level_before END AS points_counted,
            -- Champions' marks are for dancing Champions: nothing to move up to
            CASE WHEN h.level <> 'CHMP' THEN
                coalesce(r.allowed, r.required) IS NOT NULL
                AND points_counted >= coalesce(r.allowed, r.required) END AS allowed_to_move,
            CASE WHEN h.level <> 'CHMP' THEN
                coalesce(r.required IS NOT NULL AND points_counted >= r.required, false)
                OR coalesce(r.required_next_level IS NOT NULL
                            AND h.next_level_points_before >= r.required_next_level, false) END AS required_to_move,
            CASE WHEN h.level <> 'CHMP' THEN
                coalesce(r.allowed, r.required) IS NOT NULL
                AND points_counted + h.points >= coalesce(r.allowed, r.required) END AS allowed_after_entry
        FROM held AS h
        LEFT JOIN advancement_rules AS r
            ON r.level = h.level AND h.d >= r.start_date AND h.d < r.end_date
    """)
    res = con.execute("""
        SELECT
            e.*,
            coalesce(f.scraped_complete, false) AS division_scraped_complete,
            g.* EXCLUDE (identity, role, event_edition_id, competition_id)
        FROM entries AS e
        LEFT JOIN elig AS g USING (identity, role, event_edition_id, competition_id)
        LEFT JOIN (SELECT event_edition_id, wsdc_division, role, bool_or(scraped_complete) AS scraped_complete
                   FROM division_fields GROUP BY ALL) AS f
            ON f.event_edition_id = e.event_edition_id AND f.wsdc_division = e.wsdc_division AND f.role = e.role
        ORDER BY e.event_edition_date, e.event_edition_id, e.competition_id, e.role, e.identity
    """)
    return res.to_arrow_table()


def main():
    print("dancer_entries: building from results and competitions ...", flush=True)
    con = duckdb.connect()
    table = build(con)
    rows = table.to_pylist()
    path = catalog.save("dancer_entries", rows)
    n_ladder = sum(1 for r in rows if r["points_counted"] is not None)
    print("  %d entries (%d people; %d on the ladder with eligibility) -> %s"
          % (len(rows), len({r["identity"] for r in rows}), n_ladder, path), flush=True)


if __name__ == "__main__":
    main()
