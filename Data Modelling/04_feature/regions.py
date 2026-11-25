"""04_feature: regions -- WCS regions and sub-regions, found from where the same dancers go (DECISIONS.md [219]).

Two parts, so the regions are both stable and up to date:

1. The map (subregion_map): which sub-regions exist. Two WSDC event series are alike when the same
   dancers enter both: the cosine similarity of their dancer lists over a pinned window (MAP_FROM to
   MAP_TO), each dancer weighted by ln(series / series they went to). Hierarchical clustering (average
   linkage) on 1 - similarity, cut twice: regions at REGION_CUT (groups sharing almost no dancers) and
   sub-regions at SUBREGION_CUT; a sub-region of fewer than MIN_SUBREGION series joins the one in its
   region it shares most dancers with. No location goes in. Series too small (under MIN_DANCERS
   dancers in the window) or not held in it are placed by their place (US state, else country), else
   the nearest clustered series within NEAREST_KM (one in the same country first). Groups are named
   from Manual Inputs/subregion_names.csv: the place with the most of a group's series names it.
   Changing the window is a deliberate refresh; subregion_map_review lists what moved.

2. Each edition (event_edition_regions): its own entrants vote. Each entrant's entries at other
   series in the VOTE_MONTHS months before it count, in shares, for those series' sub-regions,
   weighted the way the map weights dancers: an entrant's vote is divided by the number of other
   series they went to (a dancer who goes everywhere says little), and each sub-region's total by the
   square root of its share of all votes (a big sub-region would otherwise win wherever its dancers
   travel: Canadian events voted American). Tested on the editions since 2022, this agrees with their
   series' place on the map 94% of the time, against 93% unweighted, and keeps 65% of Canada's
   editions in Canada, against 15% ([219]). An edition takes, in order: its series' sub-region on the
   map, if it's in the map's window and the series was grouped by its crowd (map: the map uses the
   series' whole crowd, so it's the better answer there); the vote's winner if at least MIN_VOTERS voted
   and it has MIN_VOTE_SHARE of the votes (vote); else its previous edition's sub-region, if held in the
   same place (previous_edition); else the vote's winner with MIN_VOTERS voters (vote); else its place's
   (place); else its series' (series). So the votes extend the map to the years before and after its
   window: an event that moves takes its new crowd's sub-region, and a weak vote doesn't flip one that
   stayed.

Dancers (dancer_regions): home is the sub-region of most of their entries over all their years
(ties: the most recent; the results forms' competitor lists count as entries, [232]) -- checked against where 8,673 dancers say they live (danceconvention's
reported hometowns, [230]), all years agree 81.1% of the time, the latest two years 80.1% ([231]).
Homes follow the editions' sub-regions: where a dancer's events' crowds belong, which is usually, not always, where the events are.

Reads primary_event_editions, dancer_entries and edition_competitors (the votes and homes count
the results forms' competitor lists too, [232]). Writes subregion_map, event_edition_regions,
dancer_regions and subregion_map_review (Data Quality Checks). Without coordinates (scrape-only) the
nearest-series step does nothing; groups no name fits are named "unnamed <n>" and listed in the review.

Usage: py regions.py   (after dancer_entries.py)
"""
import csv
import os
import sys

import duckdb
import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))  # the repo root: config.py
sys.path.insert(0, os.path.join(HERE, ".."))        # Data Modelling: catalog.py
import catalog  # noqa: E402

MAP_FROM, MAP_TO = "2022-01-01", "2026-12-31"  # the map's window: pinned; a refresh changes it on purpose
MIN_DANCERS = 30
REGION_CUT, SUBREGION_CUT, MIN_SUBREGION = 0.97, 0.905, 5
NEAREST_KM = 800
VOTE_MONTHS, MIN_VOTERS, MIN_VOTE_SHARE = 24, 10, 0.5
NAMES = os.path.join(HERE, "..", "Manual Inputs", "subregion_names.csv")


def load_views(con):
    con.execute("CREATE OR REPLACE VIEW event_editions AS SELECT * FROM read_parquet('%s')"
                % catalog.path("primary_event_editions").replace("'", "''"))
    con.execute("CREATE OR REPLACE VIEW dancer_entries AS SELECT * FROM read_parquet('%s')"
                % catalog.path("dancer_entries").replace("'", "''"))
    # who was at each edition, for the votes and dancers' homes ([232]): every dancer with an entry,
    # plus the results forms' competitor lists (edition_competitors), which name the rest of the field
    # where only finalists were scraped. Names known only by first name (n:<name>@<edition>) are left
    # out (every "Alex" isn't one person); the votes also leave out ambiguous identities. The map keeps to dancer_entries: changing its input is a
    # refresh. Without edition_competitors (not built), the entries alone.
    lists = ""
    if catalog.exists("edition_competitors"):
        lists = """
        UNION
        SELECT
            c.identity,
            c.event_edition_id,
            e.start_date AS event_edition_date
        FROM read_parquet('%s') AS c
        JOIN event_editions AS e USING (event_edition_id)
        WHERE c.identity NOT LIKE '%%@%%'
        """ % catalog.path("edition_competitors").replace("'", "''")
    con.execute("""
        CREATE OR REPLACE VIEW attendance AS
        SELECT
            identity,
            event_edition_id,
            event_edition_date
        FROM dancer_entries
        %s""" % lists)


def create_macros(con):
    """The map's inputs as table macros, so a notebook can rerun them on other windows or samples:
    series_attendance (one row per dancer and WSDC series entered in the window) and series_similarity
    (one row per pair of series sharing a dancer)."""
    con.execute("""
        -- one row per dancer and WSDC event series entered between map_from and map_to: series with at
        -- least min_dancers dancers, dancers at 2+ of them; keep_pct/seed sample the dancers
        CREATE OR REPLACE MACRO series_attendance(map_from, map_to, min_dancers, keep_pct, seed) AS TABLE
        WITH
            entered AS (
                SELECT DISTINCT
                    ee.event_series_id AS series_id,
                    e.identity AS dancer
                FROM dancer_entries AS e
                JOIN event_editions AS ee USING (event_edition_id)
                WHERE ee.wsdc_event_id IS NOT NULL
                    AND e.event_edition_date BETWEEN CAST(map_from AS DATE) AND CAST(map_to AS DATE)
                    AND e.identity NOT LIKE 'ambiguous:%'
                    AND hash(e.identity || seed) % 100 < keep_pct
            ),

            big_series AS (
                SELECT series_id
                FROM entered
                GROUP BY series_id
                HAVING count(*) >= min_dancers
            ),

            kept AS (
                SELECT *
                FROM entered
                WHERE series_id IN (SELECT series_id FROM big_series)
            ),

            travellers AS (
                SELECT dancer
                FROM kept
                GROUP BY dancer
                HAVING count(*) >= 2
            )

        SELECT *
        FROM kept
        WHERE dancer IN (SELECT dancer FROM travellers)
    """)
    con.execute("""
        -- how alike two series' crowds are: cosine similarity of their dancers, each weighted by
        -- ln(series / series they went to) -- a dancer who goes everywhere says little
        CREATE OR REPLACE MACRO series_similarity(map_from, map_to, min_dancers, keep_pct, seed) AS TABLE
        WITH
            attendance AS (
                SELECT *
                FROM series_attendance(map_from, map_to, min_dancers, keep_pct, seed)
            ),

            n_series AS (
                SELECT count(DISTINCT series_id) AS n
                FROM attendance
            ),

            weights AS (
                SELECT
                    a.dancer,
                    ln(any_value(n.n) / count(*)) AS w
                FROM attendance AS a
                CROSS JOIN n_series AS n
                GROUP BY a.dancer
            ),

            norms AS (
                SELECT
                    a.series_id,
                    sqrt(sum(w.w * w.w)) AS norm
                FROM attendance AS a
                JOIN weights AS w USING (dancer)
                GROUP BY a.series_id
            ),

            shared AS (
                SELECT
                    a.series_id AS series_a,
                    b.series_id AS series_b,
                    count(*) AS shared_dancers,
                    sum(w.w * w.w) AS dot
                FROM attendance AS a
                JOIN attendance AS b ON b.dancer = a.dancer AND b.series_id > a.series_id
                JOIN weights AS w ON w.dancer = a.dancer
                GROUP BY a.series_id, b.series_id
            )

        SELECT
            s.series_a,
            s.series_b,
            s.shared_dancers,
            s.dot / (na.norm * nb.norm) AS similarity
        FROM shared AS s
        JOIN norms AS na ON na.series_id = s.series_a
        JOIN norms AS nb ON nb.series_id = s.series_b
        WHERE na.norm > 0
            AND nb.norm > 0
    """)


def cluster(sim_rows, region_cut=REGION_CUT, subregion_cut=SUBREGION_CUT, min_subregion=MIN_SUBREGION):
    """The clustering itself (the one step that isn't SQL): a similarity table (series_a, series_b,
    similarity) -> a frame of series_id, region_k, subregion_k (cluster numbers, unnamed)."""
    ids = sorted(set(sim_rows.series_a) | set(sim_rows.series_b))
    if len(ids) < 3:
        return pd.DataFrame({"series_id": ids, "region_k": [1] * len(ids), "subregion_k": [1] * len(ids)})
    pos = {s: i for i, s in enumerate(ids)}
    S = np.zeros((len(ids), len(ids)))
    S[sim_rows.series_a.map(pos), sim_rows.series_b.map(pos)] = sim_rows.similarity
    S = S + S.T
    np.fill_diagonal(S, 1)
    Z = linkage(squareform(np.clip(1 - S, 0, None), checks=False), "average")
    region = fcluster(Z, region_cut, "distance")
    sub = fcluster(Z, subregion_cut, "distance")
    while True:  # a small group joins the sub-region in its region it shares most dancers with
        sizes = pd.Series(sub).value_counts()
        small = [c for c in sizes[sizes < min_subregion].index if len(set(sub[region == region[sub == c][0]])) > 1]
        if not small:
            break
        idx = np.where(sub == small[-1])[0]
        others = [k for k in set(sub[region == region[idx[0]]]) if k != small[-1]]
        sub[idx] = max(others, key=lambda k: S[np.ix_(idx, np.where(sub == k)[0])].mean())
    return pd.DataFrame({"series_id": ids, "region_k": region, "subregion_k": sub})


def load_names(con):
    rows = list(csv.DictReader(open(NAMES, encoding="utf-8"))) if os.path.exists(NAMES) else []
    con.execute("CREATE OR REPLACE TABLE names (level VARCHAR, place VARCHAR, name VARCHAR)")
    if rows:
        con.executemany("INSERT INTO names VALUES (?, ?, ?)", [(r["level"], r["place"], r["name"]) for r in rows])


def build_map(con):
    """subregion_map, and the review rows for the groups' names."""
    con.execute("""
        -- every WSDC series, where it's held now (its latest edition with a place; a US event's place
        -- is its state, elsewhere its country) and its name
        CREATE OR REPLACE TABLE every_series AS
        SELECT
            event_series_id AS series_id,
            arg_max(event_series_name, start_date) AS series_name,
            arg_max(country, start_date) FILTER (WHERE country IS NOT NULL) AS country,
            arg_max(CASE WHEN country = 'United States' THEN state_province ELSE country END, start_date)
                FILTER (WHERE country IS NOT NULL) AS place,
            arg_max(latitude, start_date) FILTER (WHERE latitude IS NOT NULL) AS lat,
            arg_max(longitude, start_date) FILTER (WHERE latitude IS NOT NULL) AS lon
        FROM event_editions
        WHERE wsdc_event_id IS NOT NULL
        GROUP BY event_series_id
    """)
    con.execute("CREATE OR REPLACE TABLE similarity AS SELECT * FROM series_similarity('%s', '%s', %d, 100, '')"
                % (MAP_FROM, MAP_TO, MIN_DANCERS))
    clusters = cluster(con.execute("SELECT series_a, series_b, similarity FROM similarity").df())
    con.register("clusters_df", clusters)
    con.execute("CREATE OR REPLACE TABLE clusters AS SELECT * FROM clusters_df")
    con.execute("""
        -- each group's name: the named place with the most of its series (names: Manual Inputs)
        CREATE OR REPLACE TABLE crowd AS
        WITH
            members AS (
                SELECT
                    c.*,
                    s.place,
                    s.country
                FROM clusters AS c
                JOIN every_series AS s USING (series_id)
            ),

            sub_names AS (
                SELECT
                    m.subregion_k,
                    arg_max(n.name, m.n) AS subregion
                FROM (SELECT subregion_k, place, count(*) AS n FROM members GROUP BY ALL) AS m
                JOIN names AS n ON n.level = 'subregion' AND n.place = m.place
                GROUP BY m.subregion_k
            ),

            region_names AS (
                SELECT
                    m.region_k,
                    arg_max(n.name, m.n) AS region
                FROM (SELECT region_k, country, count(*) AS n FROM members GROUP BY ALL) AS m
                JOIN names AS n ON n.level = 'region' AND n.place = m.country
                GROUP BY m.region_k
            )

        SELECT
            m.series_id,
            coalesce(r.region, 'unnamed region ' || m.region_k) AS region,
            coalesce(s.subregion, 'unnamed ' || m.subregion_k) AS subregion,
            m.subregion_k
        FROM members AS m
        LEFT JOIN sub_names AS s USING (subregion_k)
        LEFT JOIN region_names AS r USING (region_k)
    """)
    review = con.execute("""
        SELECT
            CASE WHEN subregion LIKE 'unnamed%' THEN 'a group no name fits' ELSE 'two groups take one name' END AS check,
            NULL AS event_series_id,
            subregion AS series_name,
            'series: ' || string_agg(series_id, ', ' ORDER BY series_id) AS detail
        FROM crowd
        GROUP BY subregion
        HAVING subregion LIKE 'unnamed%' OR count(DISTINCT subregion_k) > 1
    """).df().to_dict("records")

    con.execute("""
        -- every series: its crowd's group, else its place's, else the nearest clustered series'
        CREATE OR REPLACE TABLE subregion_map AS
        WITH
            dancers AS (
                SELECT
                    series_id,
                    count(DISTINCT dancer) AS dancers
                FROM series_attendance('%(f)s', '%(t)s', %(m)d, 100, '')
                GROUP BY series_id
            ),

            placed AS (
                SELECT
                    c.series_id,
                    c.region,
                    c.subregion,
                    s.place,
                    s.country,
                    s.lat,
                    s.lon
                FROM crowd AS c
                JOIN every_series AS s USING (series_id)
            ),

            by_place AS (
                SELECT
                    place,
                    mode(region) AS region,
                    mode(subregion) AS subregion
                FROM placed
                WHERE place IS NOT NULL
                GROUP BY place
            ),

            nearest AS (
                -- the nearest clustered series within %(km)d km, one in the same country first
                SELECT
                    e.series_id,
                    arg_min(p.region, (p.country IS DISTINCT FROM e.country, d.km)) AS region,
                    arg_min(p.subregion, (p.country IS DISTINCT FROM e.country, d.km)) AS subregion
                FROM every_series AS e
                CROSS JOIN placed AS p
                CROSS JOIN LATERAL (
                    SELECT 6371 * 2 * asin(sqrt(
                        sin(radians(p.lat - e.lat) / 2) ^ 2
                        + cos(radians(e.lat)) * cos(radians(p.lat)) * sin(radians(p.lon - e.lon) / 2) ^ 2)) AS km
                ) AS d
                WHERE e.lat IS NOT NULL
                    AND p.lat IS NOT NULL
                    AND d.km <= %(km)d
                GROUP BY e.series_id
            )

        SELECT
            e.series_id AS event_series_id,
            e.series_name,
            e.place,
            e.country,
            e.lat AS latitude,
            e.lon AS longitude,
            coalesce(c.region, p.region, n.region) AS region,
            coalesce(c.subregion, p.subregion, n.subregion) AS subregion,
            CASE
                WHEN c.series_id IS NOT NULL THEN 'crowd'
                WHEN p.place IS NOT NULL THEN 'place'
                WHEN n.series_id IS NOT NULL THEN 'nearest'
            END AS placed_by,
            d.dancers,
            DATE '%(f)s' AS map_from,
            DATE '%(t)s' AS map_to
        FROM every_series AS e
        LEFT JOIN placed AS c USING (series_id)
        LEFT JOIN by_place AS p ON p.place = e.place AND c.series_id IS NULL
        LEFT JOIN nearest AS n ON n.series_id = e.series_id AND c.series_id IS NULL AND p.place IS NULL
        LEFT JOIN dancers AS d ON d.series_id = e.series_id
        ORDER BY region, subregion, e.series_id
    """ % {"f": MAP_FROM, "t": MAP_TO, "m": MIN_DANCERS, "km": NEAREST_KM})
    return review


def build_editions(con):
    """event_edition_regions: each edition's vote, then the order of fallbacks (module docstring)."""
    votes = con.execute("""
        WITH
            eds AS (
                SELECT
                    event_edition_id,
                    event_series_id,
                    start_date,
                    CASE WHEN country = 'United States' THEN state_province ELSE country END AS place
                FROM event_editions
                WHERE wsdc_event_id IS NOT NULL
            ),

            entries AS (
                SELECT DISTINCT
                    e.identity AS dancer,
                    ee.event_edition_id,
                    ee.event_series_id,
                    ee.start_date
                FROM attendance AS e
                JOIN eds AS ee USING (event_edition_id)
                WHERE e.identity NOT LIKE 'ambiguous:%%'
                    AND ee.start_date IS NOT NULL
            ),

            other_entries AS (
                -- each entrant's entries at other series in the months before the edition
                SELECT
                    a.event_edition_id,
                    a.dancer,
                    o.event_series_id,
                    m.subregion
                FROM entries AS a
                JOIN entries AS o
                    ON o.dancer = a.dancer
                    AND o.event_series_id <> a.event_series_id
                    AND o.start_date < a.start_date
                    AND o.start_date >= a.start_date - INTERVAL %d MONTH
                JOIN subregion_map AS m ON m.event_series_id = o.event_series_id
                WHERE m.subregion IS NOT NULL
            ),

            ballots AS (
                -- each entrant's vote: their entries' shares by sub-region, divided by the number of
                -- other series they went to
                SELECT
                    event_edition_id,
                    dancer,
                    subregion,
                    count(*) / sum(count(*)) OVER (PARTITION BY event_edition_id, dancer)
                        / any_value(k) AS share
                FROM (
                    SELECT
                        *,
                        count(DISTINCT event_series_id) OVER (PARTITION BY event_edition_id, dancer) AS k
                    FROM other_entries
                )
                GROUP BY event_edition_id, dancer, subregion
            ),

            sizes AS (
                -- each sub-region's share of all votes cast (unweighted entries)
                SELECT
                    subregion,
                    count(*) / sum(count(*)) OVER () AS size
                FROM other_entries
                GROUP BY subregion
            ),

            tally AS (
                SELECT
                    b.event_edition_id,
                    b.subregion,
                    -- rounded: summing floats in a different order (a changed input or plan) moves the
                    -- last digits, enough to flip a share sitting at MIN_VOTE_SHARE or a near-tie ([232])
                    round(sum(b.share) / sqrt(any_value(z.size)), 9) AS votes
                FROM ballots AS b
                JOIN sizes AS z USING (subregion)
                GROUP BY b.event_edition_id, b.subregion
            ),

            result AS (
                SELECT
                    t.event_edition_id,
                    arg_max(t.subregion, (t.votes, t.subregion)) AS vote_subregion,  -- ties: by name, so reruns agree
                    round(max(t.votes) / sum(t.votes), 6) AS vote_share,
                    any_value(v.voters) AS voters
                FROM tally AS t
                JOIN (
                    SELECT
                        event_edition_id,
                        count(DISTINCT dancer) AS voters
                    FROM ballots
                    GROUP BY event_edition_id
                ) AS v USING (event_edition_id)
                GROUP BY t.event_edition_id
            ),

            place_subregions AS (
                SELECT
                    place,
                    mode(subregion) AS subregion
                FROM subregion_map
                WHERE subregion IS NOT NULL
                    AND place IS NOT NULL
                GROUP BY place
            )

        SELECT
            e.event_edition_id,
            e.event_series_id,
            e.start_date,
            e.place,
            r.vote_subregion,
            r.vote_share,
            coalesce(r.voters, 0) AS voters,
            p.subregion AS place_subregion,
            m.subregion AS series_subregion,
            m.placed_by = 'crowd' AND e.start_date BETWEEN DATE '%s' AND DATE '%s' AS in_map
        FROM eds AS e
        LEFT JOIN result AS r USING (event_edition_id)
        LEFT JOIN place_subregions AS p USING (place)
        LEFT JOIN subregion_map AS m ON m.event_series_id = e.event_series_id
        ORDER BY e.event_series_id, e.start_date NULLS LAST, e.event_edition_id
    """ % (VOTE_MONTHS, MAP_FROM, MAP_TO)).df()
    region_of = dict(con.execute("SELECT DISTINCT subregion, region FROM subregion_map WHERE subregion IS NOT NULL").fetchall())

    rows = []
    for _, g in votes.groupby("event_series_id", sort=False):  # in date order within each series
        prev_sub, prev_place = None, None
        for r in g.itertuples():
            enough = r.voters >= MIN_VOTERS and isinstance(r.vote_subregion, str)
            if r.in_map is True and isinstance(r.series_subregion, str):
                sub, by = r.series_subregion, "map"
            elif enough and r.vote_share >= MIN_VOTE_SHARE:
                sub, by = r.vote_subregion, "vote"
            elif prev_sub and r.place == prev_place:
                sub, by = prev_sub, "previous_edition"
            elif enough:
                sub, by = r.vote_subregion, "vote"
            elif isinstance(r.place_subregion, str):
                sub, by = r.place_subregion, "place"
            elif isinstance(r.series_subregion, str):
                sub, by = r.series_subregion, "series"
            else:
                sub, by = None, None
            rows.append({"event_edition_id": r.event_edition_id, "event_series_id": r.event_series_id,
                         "start_date": r.start_date, "place": r.place, "region": region_of.get(sub), "subregion": sub,
                         "assigned_by": by,
                         "vote_subregion": r.vote_subregion if isinstance(r.vote_subregion, str) else None,
                         "vote_share": None if pd.isna(r.vote_share) else float(r.vote_share),
                         "voters": int(r.voters)})
            if sub:
                prev_sub, prev_place = sub, r.place
    return rows


def build_dancers(con):
    """dancer_regions: home, the sub-region of most of a dancer's entries over all their years ([231])."""
    return con.execute("""
        WITH
            entries AS (
                SELECT DISTINCT
                    e.identity,
                    e.event_edition_id,
                    e.event_edition_date AS d,
                    r.region,
                    r.subregion
                FROM attendance AS e
                JOIN event_edition_regions_t AS r USING (event_edition_id)
                WHERE r.subregion IS NOT NULL
                    AND e.event_edition_date IS NOT NULL
            ),

            -- ties (the same entries, last on the same day): the sub-region first by name, so a rerun agrees
            home AS (
                SELECT
                    identity,
                    arg_max(region, (n, last_d, subregion)) AS home_region,
                    arg_max(subregion, (n, last_d, subregion)) AS home_subregion,
                    max(n) / sum(n) AS home_share,
                    sum(n) AS entries
                FROM (SELECT identity, region, subregion, count(*) AS n, max(d) AS last_d FROM entries GROUP BY ALL)
                GROUP BY identity
            )

        SELECT
            identity,
            home_region,
            home_subregion,
            home_share,
            entries
        FROM home
        ORDER BY identity
    """).to_arrow_table().to_pylist()


def main():
    con = duckdb.connect()
    load_views(con)
    create_macros(con)
    load_names(con)
    previous = {r["event_series_id"]: r["subregion"] for r in catalog.load("subregion_map")} \
        if catalog.exists("subregion_map") else {}

    review = build_map(con)
    map_rows = con.execute("SELECT * FROM subregion_map").to_arrow_table().to_pylist()
    for r in map_rows:  # what moved since the last run
        before = previous.get(r["event_series_id"], r["subregion"])
        if previous and before != r["subregion"]:
            review.append({"check": "sub-region changed since the last run", "event_series_id": r["event_series_id"],
                           "series_name": r["series_name"], "detail": "%s -> %s" % (before, r["subregion"])})
    catalog.save("subregion_map", map_rows)

    edition_rows = build_editions(con)
    catalog.save("event_edition_regions", edition_rows)
    con.register("event_edition_regions_t", catalog.to_table("event_edition_regions", edition_rows))
    dancer_rows = build_dancers(con)
    catalog.save("dancer_regions", dancer_rows)
    catalog.save("subregion_map_review", review)

    print(con.execute("""
        SELECT
            region,
            subregion,
            count(*) FILTER (WHERE placed_by = 'crowd') AS by_crowd,
            count(*) FILTER (WHERE placed_by <> 'crowd') AS by_place
        FROM subregion_map
        GROUP BY ALL
        ORDER BY region, by_crowd DESC
    """).df().to_string(index=False))
    con.register("eer", catalog.to_table("event_edition_regions", edition_rows))
    print(con.execute("SELECT coalesce(assigned_by, 'unplaced') AS assigned_by, count(*) AS editions "
                      "FROM eer GROUP BY ALL ORDER BY editions DESC").df().to_string(index=False))
    print("%d series, %d editions, %d dancers; review: %d rows -> %s"
          % (len(map_rows), len(edition_rows), len(dancer_rows), len(review), catalog.path("subregion_map_review")))


if __name__ == "__main__":
    main()
