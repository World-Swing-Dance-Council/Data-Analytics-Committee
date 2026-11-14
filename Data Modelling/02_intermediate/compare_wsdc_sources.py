"""Compare WSDC's registry as the public lookup gives it (the scrape) with WSDC's MySQL backup (DECISIONS.md [206]).

Builds both without saving either -- wsdc_clean.build() from the scrape's cache and
wsdc_from_backup.build() from the backup -- before wsdc_clean.py combines them -- and writes
Data Quality Checks/02_intermediate_wsdc_registry_wsdc_source_differences.csv: one row per placement
the two disagree on.
  only_in_backup   WSDC's backup has the placement, our scrape doesn't. Before the scrape's last full
                   refresh that's a real gap; after it, usually a cached dancer not yet re-downloaded
                   (the late-October 2026 gap, [205]).
  only_in_scrape   the scrape has it, the backup doesn't: an event newer than the backup (`after_backup`),
                   or WSDC changed the record since one of the two copies was taken.
  points / result  both have the placement (matched on dancer, role, division, event and month, where
                   that key is unique on both sides) but disagree.
Location, URL and dancers' level fields aren't compared: the two copies of that text are from
different days and differ in harmless ways ("Ca" / "CA").

Usage: py compare_wsdc_sources.py
"""
import os
import sys
from collections import Counter

import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))  # the repo root: config.py
sys.path.insert(0, os.path.join(HERE, ".."))        # Data Modelling: catalog.py
sys.path.insert(0, HERE)
import catalog  # noqa: E402
import wsdc_clean  # noqa: E402
import wsdc_from_backup  # noqa: E402

KEY = ["wscid", "role", "division_abbr", "event_id", "event_date"]


def main():
    print("building the registry from the scrape's cache and from WSDC's backup...", flush=True)
    scrape = catalog.to_table("wsdc_placements", [dict(r, record_source="scrape")
                                                  for r in wsdc_clean.build()["wsdc_placements"]])
    backup = catalog.to_table("wsdc_placements", [dict(r, record_source="backup")
                                                  for r in wsdc_from_backup.build()["wsdc_placements"]])
    con = duckdb.connect()
    con.register("s", scrape)
    con.register("b", backup)
    newest = con.execute("SELECT max(event_date) FROM b").fetchone()[0]
    k = ", ".join(KEY)
    rows = con.execute(f"""
        WITH
            only_backup AS (
                SELECT {k} FROM b
                EXCEPT ALL
                SELECT {k} FROM s
            ),
            only_scrape AS (
                SELECT {k} FROM s
                EXCEPT ALL
                SELECT {k} FROM b
            ),
            su AS (
                SELECT * FROM s QUALIFY count(*) OVER (PARTITION BY {k}) = 1
            ),
            bu AS (
                SELECT * FROM b QUALIFY count(*) OVER (PARTITION BY {k}) = 1
            ),
            names AS (
                SELECT DISTINCT event_id, event_date, event_name FROM b
                UNION
                SELECT DISTINCT event_id, event_date, event_name FROM s
            ),
            diffs AS (
                SELECT 'only_in_backup' AS "check", {k}, NULL AS scrape_value, NULL AS backup_value FROM only_backup
                UNION ALL
                SELECT 'only_in_scrape', {k}, NULL, NULL FROM only_scrape
                UNION ALL
                SELECT 'points', {", ".join("su." + c for c in KEY)}, su.points::VARCHAR, bu.points::VARCHAR
                FROM su JOIN bu USING ({k})
                WHERE su.points IS DISTINCT FROM bu.points
                UNION ALL
                SELECT 'result', {", ".join("su." + c for c in KEY)}, su.result, bu.result
                FROM su JOIN bu USING ({k})
                WHERE su.result IS DISTINCT FROM bu.result
            )
        SELECT
            d.*,
            (SELECT any_value(n.event_name) FROM names n WHERE n.event_id = d.event_id AND n.event_date = d.event_date)
                AS event_name,
            d.event_date > ? AS after_backup
        FROM diffs d
        ORDER BY d.event_date DESC, d.event_id, d."check", d.wscid
    """, [newest]).fetchall()
    cols = ["check"] + KEY + ["scrape_value", "backup_value", "event_name", "after_backup"]
    out = [dict(zip(cols, r)) for r in rows]
    catalog.save("wsdc_source_differences", out)
    print("scrape %d placements, backup %d (backup's newest event month %s)" % (scrape.num_rows, backup.num_rows,
                                                                               newest))
    print("differences: " + (", ".join("%s %d" % kv for kv in Counter(r["check"] for r in out).most_common())
                             or "none"))
    by_event = Counter((r["event_name"], r["event_date"], r["check"]) for r in out)
    for (name, d, check), n in by_event.most_common(10):
        print("  %-14s %4d  %s %s" % (check, n, d, name))
    print("wrote %s" % catalog.path("wsdc_source_differences"))


if __name__ == "__main__":
    main()
