"""04_feature: competitor_counts -- the estimated number of unique competitors in WSDC's ladder
Jack & Jill divisions (Newcomer -> Champions) each calendar year: overall, by role, and by
division, and by division and role (DECISIONS.md [193]). Slices overlap: a dancer who leads and follows counts
once overall but once in each role, and a dancer in two divisions counts in both, so the role
and division rows add up to more than the overall row.

Method (the one tested in Analysis/Todd's Scratch/Promotion Rates.ipynb, [183]), for each slice and year:

  estimate = pointed + seen_unpointed / unpointed capture rate

  pointed           dancers WSDC recorded with a point in the slice that year: complete for
                    every year, so it is also a hard floor under the estimate.
  seen_unpointed    dancers our scrapes saw in the slice with no point in it that year.
  capture rate      the share of a slice's no-point dancers a scrape sees, read off curves
                    made by thinning 2025 and 2026 (the best-covered years) to 5%, 10% ...
                    100% of their events, at the point where the share of pointed dancers
                    captured matches the year's own. The estimate averages the two curves.
  full coverage     the curves stop at 2025-26's own coverage, so on their own they estimate
                    what a scrape that complete would see. Each is extended to 100% along the
                    straight line through its 90% and 100% points (as Competitions Per Year's
                    to_full_coverage, [186]); the same line from 80% and 90% predicts the
                    observed year, and that check is kept in competitor_count_tests.

Tested by hiding data: one of 2025 and 2026 is thinned until it captures pointed dancers at a
target year's real rate, its competitors are estimated from the OTHER year's curve, and the
estimate is compared with what that year really shows; 20 draws each way. A slice and year is
written only when at least 90% of those 40 runs land within 10% -- the current, part year
included; there is no row for a slice-year that fails (competitor_count_tests lists every
result, passed or not). Not estimated at all: years before 2018 (too little scraped) and
2020-21 (the pandemic: attendance unlike the calibration years).

  low / high   the range the test errors imply (their 10th to 90th percentiles at that year's
               capture rate), never below the floor of pointed + seen_unpointed.
  quality      high (we saw 80%+ of the slice's pointed dancers), medium (50-80%), or low
               (under 50%).

The test can't see behaviour that differs from 2025-26 (e.g. dancers entering more or fewer
events a year); that is what the quality grade is for. Unpointed dancers without a WSDC id
are counted by name, so spelling variants of one person count twice (a small upward bias).

Usage: py competitor_counts.py
"""
import datetime
import os
import sys

import duckdb

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))  # catalog.py, wsdc_rules.py
import catalog  # noqa: E402
import wsdc_rules as R  # noqa: E402

METHOD_VERSION = "1"
CALIBRATION_YEARS = (2025, 2026)
FIRST_YEAR = 2018           # first year with enough scraped to estimate
SKIPPED_YEARS = (2020, 2021)
CURVE_SEEDS = 8
TEST_SEEDS = 20
WITHIN = 10.0               # a test run "passes" within +/-10% of the truth ...
PASS_SHARE = 0.9            # ... and a slice-year is published when 90% of its runs do


def connect():
    con = duckdb.connect()
    for name in ("results", "wsdc_placements"):
        con.execute("CREATE VIEW %s AS SELECT * FROM read_parquet('%s')"
                    % (name, catalog.path(name).replace("'", "''")))
    con.execute("CREATE TABLE lvl AS SELECT * FROM (VALUES %s) t(level, level_name, rank)"
                % ", ".join("('%s', '%s', %d)" % (lv, R.LEVEL_NAMES[lv], i) for i, lv in enumerate(R.LEVELS)))
    return con


BASE = """
-- Every scraped entry: one row per dancer, role, division and event edition. "Scraped" = the
-- division has scraped rows in that role; its final's WSDC-only rows count too. A dancer is a
-- WSDC id or, for dancers without one, a name key ('n:first_last'). WSDC issues an id with a
-- dancer's first point, so a name key has never earned one. Redacted and ambiguous names are
-- left out.
CREATE TABLE entries AS
WITH
    scraped AS (
        SELECT DISTINCT
            event_edition_id,
            wsdc_division,
            role
        FROM results
        WHERE source IS NOT NULL
    )

SELECT DISTINCT
    r.identity AS person,
    r.role,
    l.level,
    r.event_edition_id,
    year(r.event_edition_date) AS yr
FROM results AS r
JOIN scraped USING (event_edition_id, wsdc_division, role)
JOIN lvl AS l ON l.level_name = r.wsdc_division
WHERE r.competition_bucket = 'wsdc_pointed_leveled'
    AND r.role IN ('leader', 'follower')
    AND (regexp_full_match(r.identity, '[0-9]+') OR r.identity LIKE 'n:%')
    AND r.event_edition_date IS NOT NULL;

-- the slices each entry counts in: overall, its role, and its division and role
CREATE TABLE slice_entries AS
SELECT DISTINCT 'ALL' AS division, 'both' AS role, person, event_edition_id, yr FROM entries
UNION
SELECT DISTINCT 'ALL', role, person, event_edition_id, yr FROM entries
UNION
SELECT DISTINCT level, 'both', person, event_edition_id, yr FROM entries
UNION
SELECT DISTINCT level, role, person, event_edition_id, yr FROM entries;

-- every dancer WSDC recorded with a point, by slice and year: complete
CREATE TABLE pointed_people AS
WITH
    points AS (
        SELECT DISTINCT
            p.wscid AS person,
            p.role,
            p.division_abbr AS level,
            year(p.event_date) AS yr
        FROM wsdc_placements AS p
        JOIN lvl AS l ON l.level = p.division_abbr
        WHERE p.dance_style = 'West Coast Swing'
            AND p.points > 0
            AND p.role IN ('leader', 'follower')
    )

SELECT DISTINCT 'ALL' AS division, 'both' AS role, person, yr FROM points
UNION
SELECT DISTINCT 'ALL', role, person, yr FROM points
UNION
SELECT DISTINCT level, 'both', person, yr FROM points
UNION
SELECT DISTINCT level, role, person, yr FROM points;

-- every dancer our scrapes saw, by slice and year, and whether they had a point in it that year
CREATE TABLE seen_people AS
SELECT
    s.division,
    s.role,
    s.person,
    s.yr,
    p.person IS NOT NULL AS pointed
FROM (
    SELECT DISTINCT
        division,
        role,
        person,
        yr
    FROM slice_entries
) AS s
LEFT JOIN pointed_people AS p USING (division, role, person, yr);

CREATE TABLE slice_years AS
WITH
    pointed AS (
        SELECT
            division,
            role,
            yr,
            count(*) AS pointed
        FROM pointed_people
        GROUP BY ALL
    ),

    seen AS (
        SELECT
            division,
            role,
            yr,
            count(*) FILTER (WHERE pointed) AS seen_pointed,
            count(*) FILTER (WHERE NOT pointed) AS seen_unpointed
        FROM seen_people
        GROUP BY ALL
    )

SELECT
    division,
    role,
    yr,
    coalesce(p.pointed, 0) AS pointed,
    coalesce(s.seen_pointed, 0) AS seen_pointed,
    coalesce(s.seen_unpointed, 0) AS seen_unpointed,
    s.seen_pointed / p.pointed AS capture
FROM pointed AS p
FULL JOIN seen AS s USING (division, role, yr);

-- the share of WSDC's event editions with the division (any ladder division, for ALL) we scraped
CREATE TABLE event_coverage AS
WITH
    recorded AS (
        SELECT DISTINCT
            'wsdc:' || p.event_id || ':' || strftime(p.event_date, '%B %Y') AS event_edition_id,
            p.division_abbr AS level,
            year(p.event_date) AS yr
        FROM wsdc_placements AS p
        JOIN lvl AS l ON l.level = p.division_abbr
        WHERE p.dance_style = 'West Coast Swing'
    ),

    scraped AS (
        SELECT DISTINCT
            event_edition_id,
            level
        FROM entries
    )

SELECT
    r.level AS division,
    r.yr,
    avg((s.event_edition_id IS NOT NULL)::INT) AS coverage
FROM recorded AS r
LEFT JOIN scraped AS s USING (event_edition_id, level)
GROUP BY r.level, r.yr

UNION ALL

SELECT
    'ALL',
    r.yr,
    avg((s.event_edition_id IS NOT NULL)::INT)
FROM (
    SELECT DISTINCT
        event_edition_id,
        yr
    FROM recorded
) AS r
LEFT JOIN (
    SELECT DISTINCT event_edition_id
    FROM scraped
) AS s USING (event_edition_id)
GROUP BY r.yr;

-- each year's last WSDC event date: the current year is a part year
CREATE TABLE data_to AS
SELECT
    year(event_date) AS yr,
    max(event_date) AS data_to
FROM wsdc_placements
GROUP BY ALL;
"""

# Thin a year's event editions (a run keeps an edition when hash(edition || seed) falls under its
# keep share) and count the dancers each slice still shows. A test run counts only its own slice.
THIN = """
CREATE TABLE {out} AS
WITH
    kept AS (
        SELECT
            r.run{run_cols},
            e.event_edition_id
        FROM {runs} AS r
        JOIN (
            SELECT DISTINCT
                event_edition_id,
                yr
            FROM entries
        ) AS e ON e.yr = r.thinned_year
        WHERE hash(e.event_edition_id || r.seed) % 1000 < r.keep * 1000
    ),

    seen AS (
        SELECT DISTINCT
            k.run,
            se.division,
            se.role,
            se.person,
            se.yr
        FROM kept AS k
        JOIN slice_entries AS se USING (event_edition_id{slice_keys})
    )

SELECT
    s.run,
    s.division,
    s.role,
    count(*) FILTER (WHERE p.pointed) AS seen_pointed,
    count(*) FILTER (WHERE NOT p.pointed) AS seen_unpointed
FROM seen AS s
JOIN seen_people AS p USING (division, role, person, yr)
GROUP BY ALL
"""

CURVES = """
-- 2025 and 2026 thinned to 5%, 10% ... 100% of their events, {seeds} random draws each
CREATE TABLE curve_runs AS
SELECT
    c.yr || '_' || k.range || '_' || s.range AS run,
    c.yr AS thinned_year,
    k.range / 20.0 AS keep,
    s.range::VARCHAR AS seed
FROM (VALUES {cal_years}) AS c(yr)
CROSS JOIN range(1, 21) AS k
CROSS JOIN range({seeds}) AS s;
""" + THIN.format(out="curve_counts", runs="curve_runs", run_cols="", slice_keys="") + """;

-- each curve: at each thinning, the share of pointed dancers captured (x) and the share of the
-- year's seen no-point dancers still seen (u, 1 at no thinning)
CREATE TABLE curve_points AS
SELECT
    r.thinned_year AS calibration,
    c.division,
    c.role,
    r.keep,
    avg(c.seen_pointed) / any_value(y.pointed) AS x,
    avg(c.seen_unpointed) / any_value(y.seen_unpointed) AS u
FROM curve_counts AS c
JOIN curve_runs AS r USING (run)
JOIN slice_years AS y
    ON y.division = c.division AND y.role = c.role AND y.yr = r.thinned_year
GROUP BY r.thinned_year, c.division, c.role, r.keep;

-- the extension to full coverage: the straight line through the 90% and 100% points, out to
-- x = 1, gives the no-point dancers a complete scrape would see, as a multiple of those seen
CREATE TABLE full_coverage AS
SELECT
    a.calibration,
    a.division,
    a.role,
    a.x AS x_observed,
    1 + (1 - b.u) / (a.x - b.x) * (1 - a.x) AS u_full,
    -- the check: the line through the 80% and 90% points, at the observed x, should give 1
    b.u + (b.u - c.u) / (b.x - c.x) * (a.x - b.x) AS u_predicted
FROM curve_points AS a
JOIN curve_points AS b USING (calibration, division, role)
JOIN curve_points AS c USING (calibration, division, role)
WHERE a.keep = 1.0
    AND b.keep = 0.9
    AND c.keep = 0.8;

-- the curves as lookups: u_observed relative to the calibration year as seen (for the tests),
-- u_full relative to a complete scrape (for the estimates), with the extended point at x = 1
CREATE TABLE curves AS
SELECT
    p.calibration,
    p.division,
    p.role,
    p.keep,
    p.x,
    p.u AS u_observed,
    p.u / f.u_full AS u_full
FROM curve_points AS p
JOIN full_coverage AS f USING (calibration, division, role)

UNION ALL

SELECT
    calibration,
    division,
    role,
    NULL AS keep,
    1.0 AS x,
    NULL AS u_observed,
    1.0 AS u_full
FROM full_coverage
WHERE x_observed < 1;

-- a straight-line lookup on a curve, held flat beyond its ends
CREATE MACRO curve_at(cal, dv, rl, at_x, col) AS (
    WITH
        curve_pts AS (
            SELECT
                x AS px,
                CASE col
                    WHEN 'u_observed' THEN u_observed
                    WHEN 'u_full' THEN u_full
                    ELSE keep
                END AS pv
            FROM curves
            WHERE calibration = cal AND division = dv AND role = rl
                AND (CASE col WHEN 'u_full' THEN u_full ELSE coalesce(u_observed, keep) END) IS NOT NULL
        ),

        curve_below AS (
            SELECT arg_max(pv, px) AS bv, max(px) AS bx FROM curve_pts WHERE px <= at_x
        ),

        curve_above AS (
            SELECT arg_min(pv, px) AS av, min(px) AS ax FROM curve_pts WHERE px > at_x
        )

    SELECT
        CASE
            WHEN bx IS NULL THEN av
            WHEN ax IS NULL THEN bv
            ELSE bv + (at_x - bx) / (ax - bx) * (av - bv)
        END
    FROM curve_below, curve_above
);
"""

TESTS = """
-- thin each test year until it captures pointed dancers at the target year's real rate, and
-- estimate it from the other year's curve
CREATE TABLE test_runs AS
WITH
    directions AS (
        SELECT *
        FROM (VALUES {directions}) AS t(calibration, test_year)
    ),

    targets AS (
        SELECT
            division,
            role,
            yr AS target_year,
            capture
        FROM slice_years
        WHERE yr >= {first_year}
            AND yr NOT IN ({skipped})
            AND capture > 0
    )

SELECT
    d.calibration || '_' || d.test_year || '_' || t.target_year || '_' || t.division || '_' || t.role
        || '_' || s.range AS run,
    d.calibration,
    d.test_year AS thinned_year,
    t.target_year,
    t.division,
    t.role,
    least(1.0, curve_at(d.test_year, t.division, t.role, t.capture, 'keep')) AS keep,
    s.range::VARCHAR AS seed
FROM directions AS d
CROSS JOIN targets AS t
CROSS JOIN range({seeds}) AS s;
""" + THIN.format(out="test_counts", runs="test_runs", run_cols=",\n            r.division,\n            r.role",
                  slice_keys=", division, role") + """;

CREATE TABLE test_errors AS
SELECT
    r.calibration,
    r.target_year,
    r.division,
    r.role,
    100 * (
        (y.pointed + c.seen_unpointed
            / curve_at(r.calibration, r.division, r.role, c.seen_pointed / y.pointed, 'u_observed'))
        / (y.pointed + y.seen_unpointed) - 1
    ) AS error_pct
FROM test_counts AS c
JOIN test_runs AS r USING (run, division, role)
JOIN slice_years AS y
    ON y.division = r.division AND y.role = r.role AND y.yr = r.thinned_year;

CREATE TABLE test_summary AS
SELECT
    division,
    role,
    target_year AS yr,
    count(*) AS runs,
    avg((abs(error_pct) <= {within})::INT) AS within_share,
    avg(error_pct) AS mean_error_pct,
    quantile_cont(error_pct, 0.1) AS p10_error_pct,
    quantile_cont(error_pct, 0.9) AS p90_error_pct,
    max(abs(error_pct)) AS worst_error_pct
FROM test_errors
GROUP BY ALL;
"""

ESTIMATES = """
CREATE TABLE estimates AS
WITH
    by_curve AS (
        SELECT
            y.division,
            y.role,
            y.yr,
            y.pointed + y.seen_unpointed / curve_at(c.yr, y.division, y.role, y.capture, 'u_full') AS estimate
        FROM slice_years AS y
        CROSS JOIN (VALUES {cal_years}) AS c(yr)
        WHERE y.yr >= {first_year}
            AND y.yr NOT IN ({skipped})
            AND y.capture > 0
    )

SELECT
    division,
    role,
    yr,
    avg(estimate) AS estimate
FROM by_curve
GROUP BY ALL;

CREATE TABLE counts AS
SELECT
    y.yr,
    CASE
        WHEN y.division = 'ALL' AND y.role = 'both' THEN 'overall'
        WHEN y.division = 'ALL' THEN 'role'
        WHEN y.role = 'both' THEN 'division'
        ELSE 'division_role'
    END AS breakdown,
    coalesce(l.level_name, 'All divisions') AS division,
    l.rank,
    y.role,
    y.pointed,
    y.seen_pointed + y.seen_unpointed AS seen,
    y.seen_pointed,
    y.seen_unpointed,
    y.capture AS capture_rate,
    v.coverage AS event_coverage,
    e.estimate,
    t.runs AS test_runs,
    t.within_share AS test_within_10pct,
    t.p10_error_pct,
    t.p90_error_pct,
    CASE
        WHEN y.yr < {first_year} THEN 'not estimated: too little scraped before {first_year}'
        WHEN y.yr IN ({skipped}) THEN 'not estimated: the pandemic years'
        WHEN coalesce(y.capture, 0) = 0 THEN 'not estimated: none of its pointed dancers scraped'
        WHEN t.within_share < {pass_share} THEN 'not published: ' || printf('%.0f', 100 * t.within_share)
            || '% of test runs within {within_int}% (needs {pass_int}%)'
    END AS reason,
    d.data_to,
    y.yr = (SELECT max(yr) FROM data_to) AND month(d.data_to) < 12 AS partial_year
FROM slice_years AS y
LEFT JOIN lvl AS l ON l.level = y.division
LEFT JOIN event_coverage AS v ON v.division = y.division AND v.yr = y.yr
LEFT JOIN estimates AS e ON e.division = y.division AND e.role = y.role AND e.yr = y.yr
LEFT JOIN test_summary AS t ON t.division = y.division AND t.role = y.role AND t.yr = y.yr
LEFT JOIN data_to AS d ON d.yr = y.yr;
"""


def build():
    con = connect()
    cal = ", ".join("(%d)" % y for y in CALIBRATION_YEARS)
    skipped = ", ".join(str(y) for y in SKIPPED_YEARS)
    a, b = CALIBRATION_YEARS
    con.execute(BASE)
    con.execute(CURVES.format(cal_years=cal, seeds=CURVE_SEEDS))
    con.execute(TESTS.format(directions="(%d, %d), (%d, %d)" % (a, b, b, a), first_year=FIRST_YEAR,
                             skipped=skipped, seeds=TEST_SEEDS, within=WITHIN))
    con.execute(ESTIMATES.format(cal_years=cal, first_year=FIRST_YEAR, skipped=skipped,
                                 pass_share=PASS_SHARE, within_int=int(WITHIN),
                                 pass_int=int(100 * PASS_SHARE)))
    rows = con.execute("""
        SELECT
            yr AS year,
            breakdown,
            division,
            role,
            pointed,
            seen,
            seen_pointed,
            seen_unpointed,
            capture_rate,
            event_coverage,
            round(estimate) AS estimate,
            round(greatest(pointed + seen_unpointed, estimate / (1 + p90_error_pct / 100))) AS low,
            round(greatest(pointed + seen_unpointed, estimate / (1 + p10_error_pct / 100))) AS high,
            CASE
                WHEN capture_rate >= 0.8 THEN 'high'
                WHEN capture_rate >= 0.5 THEN 'medium'
                ELSE 'low'
            END AS quality,
            test_runs,
            test_within_10pct,
            partial_year,
            data_to
        FROM counts
        WHERE reason IS NULL      -- only slice-years whose estimate passed the test
        ORDER BY yr, CASE breakdown WHEN 'overall' THEN 0 WHEN 'role' THEN 1 WHEN 'division' THEN 2 ELSE 3 END, rank, role
    """).fetchall()
    cols = [d[0] for d in con.description]
    built = datetime.date.today()
    out = [dict(zip(cols, r), method_version=METHOD_VERSION, built_on=built) for r in rows]

    tests = con.execute("""
        SELECT
            'holdout' AS check,
            coalesce(l.level_name, 'All divisions') AS division,
            t.role,
            t.yr AS year,
            t.runs,
            t.within_share AS within_10pct,
            t.mean_error_pct,
            t.p10_error_pct,
            t.p90_error_pct,
            t.worst_error_pct,
            t.within_share >= ? AS passed
        FROM test_summary AS t
        LEFT JOIN lvl AS l ON l.level = t.division

        UNION ALL

        -- the full-coverage line, predicting the observed year from its 80% and 90% thinnings
        SELECT
            'full_coverage',
            coalesce(l.level_name, 'All divisions'),
            f.role,
            f.calibration,
            1,
            NULL,
            100 * ((y.pointed + y.seen_unpointed * f.u_predicted) / (y.pointed + y.seen_unpointed) - 1),
            NULL,
            NULL,
            NULL,
            abs((y.pointed + y.seen_unpointed * f.u_predicted) / (y.pointed + y.seen_unpointed) - 1) <= ? / 100
        FROM full_coverage AS f
        JOIN slice_years AS y ON y.division = f.division AND y.role = f.role AND y.yr = f.calibration
        LEFT JOIN lvl AS l ON l.level = f.division
        ORDER BY 1, 4, 2, 3
    """, [PASS_SHARE, WITHIN]).fetchall()
    tcols = [d[0] for d in con.description]
    return out, [dict(zip(tcols, r)) for r in tests]


def consistency(rows):
    """The slices' logical checks, as competitor_count_tests rows: a whole is at least as large as
    any of its parts and no larger than their sum (a dancer can be in more than one part). They
    are estimated separately, so a small breach in a low-coverage year is noise; it is recorded,
    not corrected."""
    by = {(r["year"], r["breakdown"], r["division"], r["role"]): r["estimate"] for r in rows}
    groups = []  # (year, whole's division, whole's role, parts)
    for (yr, bd, dv, rl), est in by.items():
        if bd == "overall":
            groups.append((yr, dv, rl, est, [v for (y, b, _, _), v in by.items() if y == yr and b == "role"], 2))
            groups.append((yr, dv, rl, est, [v for (y, b, _, _), v in by.items() if y == yr and b == "division"], 6))
        elif bd == "division":
            groups.append((yr, dv, rl, est, [v for (y, b, d, _), v in by.items()
                                              if y == yr and b == "division_role" and d == dv], 2))
    out = []
    for yr, dv, rl, whole, parts, n_parts in groups:
        if not parts:
            continue
        short = 100 * (sum(parts) / whole - 1) if len(parts) == n_parts else None
        ok = whole >= max(parts) and (short is None or short >= 0)
        out.append(dict(check="consistency", division=dv, role=rl, year=yr, runs=None, within_10pct=None,
                        mean_error_pct=short, p10_error_pct=None, p90_error_pct=None,
                        worst_error_pct=None, passed=ok))
    return out


def main():
    print("competitor_counts: building from results and wsdc_placements ...", flush=True)
    rows, tests = build()
    tests += consistency(rows)
    catalog.save("competitor_counts", rows)
    catalog.save("competitor_count_tests", tests)
    failed = [t for t in tests if t["check"] == "holdout" and not t["passed"]]
    print("  %d slice-years published (%d-%d); %d failed the test and have no row -> %s" % (
        len(rows), min(r["year"] for r in rows), max(r["year"] for r in rows), len(failed),
        catalog.path("competitor_counts")))
    breaches = [t for t in tests if t["check"] == "consistency" and not t["passed"]]
    if breaches:
        print("  consistency: %d slice-year(s) whose parts add up to less than the whole (noise, kept): %s" % (
            len(breaches), ", ".join("%d %s %s" % (t["year"], t["division"], t["role"]) for t in breaches)))
    for r in rows:
        if r["breakdown"] == "overall":
            print("  %d  overall  %6d (%d-%d), %s%s" % (r["year"], r["estimate"], r["low"], r["high"], r["quality"],
                                                    ", to %s" % r["data_to"] if r["partial_year"] else ""))


if __name__ == "__main__":
    main()
