"""wsdc_rules.py's rules as DuckDB tables and macros, so analyses can do the rule lookups in SQL.

    import rules_sql
    rules_sql.load(con)   # con: a duckdb connection

Tables (one source of truth: they're built from wsdc_rules.py's data each time):
    points_periods    period, start_date, end_date          (end exclusive; open ends filled in)
    points_table      period, tier, place, points            the points each placing earns
    finalist_points   period, tier, points                   flat points for an unplaced finalist (older tables)
    tier_sizes        period, tier, min_size, max_size       division sizes each tier covers (max NULL = no max)
    advancement_rules rule_order, level, start_date, end_date, period_label, allowed, required,
                      required_next_level, window_months, advisory, source

Macros, mirroring wsdc_rules.py's functions (d is a DATE):
    points_period_of(d)            the points period in force
    tier_for(d, competitors)       the tier a division of that size falls in (NULL: unknown / too small)
    tier_from_winner(d, points)    the tier a division was scored in, from its winner's points
    points_for(d, tier, place)     points for that place (NULL: nothing)
    division_points(d, competitors, finalists)
                                   total points the division hands out under the table in force

Lives in Analysis/ beside the notebooks that use it; wsdc_rules.py stays in Data Modelling/, where the
pipeline uses it too.
"""
import datetime
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Data Modelling"))  # wsdc_rules.py
import wsdc_rules as R  # noqa: E402

FAR_PAST, FAR_FUTURE = datetime.date(1900, 1, 1), datetime.date(9999, 12, 31)


def _rows(con, table, columns, rows):
    con.execute("CREATE OR REPLACE TABLE %s (%s)" % (table, ", ".join(columns)))
    if rows:
        con.executemany("INSERT INTO %s VALUES (%s)" % (table, ", ".join("?" * len(columns))), rows)


def load(con):
    _rows(con, "points_periods", ["period VARCHAR", "start_date DATE", "end_date DATE"],
          [(p.name, p.start or FAR_PAST, p.end or FAR_FUTURE) for p in R.POINTS_PERIODS])
    _rows(con, "points_table", ["period VARCHAR", "tier INTEGER", "place INTEGER", "points INTEGER"],
          [(p.name, t, pl, pts) for p in R.POINTS_PERIODS for t, places in p.tiers.items()
           for pl, pts in places.items()])
    _rows(con, "finalist_points", ["period VARCHAR", "tier INTEGER", "points INTEGER"],
          [(p.name, t, pts) for p in R.POINTS_PERIODS for t, pts in (p.finalist or {}).items()])
    _rows(con, "tier_sizes", ["period VARCHAR", "tier INTEGER", "min_size INTEGER", "max_size INTEGER"],
          [(p.name, t, lo, hi) for p in R.POINTS_PERIODS for t, (lo, hi) in (p.sizes or {}).items()])
    _rows(con, "advancement_rules",
          ["rule_order INTEGER", "level VARCHAR", "start_date DATE", "end_date DATE", "period_label VARCHAR",
           "allowed INTEGER", "required INTEGER", "required_next_level INTEGER", "window_months INTEGER",
           "advisory BOOLEAN", "source VARCHAR"],
          [(i, r.level, r.start or FAR_PAST, r.end or FAR_FUTURE, R._when(r.start, r.end), r.allowed, r.required,
            r.required_next_level, r.window_months, r.advisory, r.source) for i, r in enumerate(R.ADVANCEMENT_RULES)])
    con.execute("""
CREATE OR REPLACE MACRO points_period_of(d) AS (
    SELECT period
    FROM points_periods
    WHERE d >= start_date AND d < end_date
);

CREATE OR REPLACE MACRO tier_for(d, competitors) AS (
    SELECT tier
    FROM tier_sizes
    WHERE period = points_period_of(d)
        AND competitors >= min_size
        AND (max_size IS NULL OR competitors <= max_size)
);

CREATE OR REPLACE MACRO tier_from_winner(d, winner_points) AS (
    SELECT tier
    FROM points_table
    WHERE period = points_period_of(d) AND place = 1 AND points = winner_points
);

CREATE OR REPLACE MACRO points_for(d, the_tier, the_place) AS (
    SELECT points
    FROM points_table
    WHERE period = points_period_of(d) AND tier = the_tier AND place = the_place
);

-- places 1..finalists: the table's points, plus the period's flat finalist points for each
-- finalist below both 5th place and the table's last paid place (tables pay places 1..k without gaps)
CREATE OR REPLACE MACRO division_points(d, competitors, finalists) AS
    CASE
        WHEN tier_for(d, competitors) IS NULL THEN 0
        ELSE
            coalesce((
                SELECT sum(points)
                FROM points_table
                WHERE period = points_period_of(d) AND tier = tier_for(d, competitors) AND place <= floor(finalists)
            ), 0)
            + coalesce((
                SELECT points
                FROM finalist_points
                WHERE period = points_period_of(d) AND tier = tier_for(d, competitors)
            ), 0)
            * greatest(0, floor(finalists) - greatest(5, (
                SELECT max(place)
                FROM points_table
                WHERE period = points_period_of(d) AND tier = tier_for(d, competitors)
            )))
    END;
""")
