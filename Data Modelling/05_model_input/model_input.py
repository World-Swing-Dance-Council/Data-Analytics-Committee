"""05_model_input: the tables people use -- each 03 table with its 04 features joined on, under the plain
name (DECISIONS.md [219]). The notebooks, the lookup app and the export (analytical_datasets/export.py)
read these; the pipeline's own stages read the primary_ tables, which come first.

  event_editions = primary_event_editions + wcs_region, wcs_subregion, wcs_subregion_by
                   (event_edition_regions; `region` there is already the state or province)
  dancers        = primary_dancers + home_region, home_subregion (dancer_regions)
  results        = primary_results + competition_id (competition_divisions: the competition each
                   row belongs to, as in competitions)
  competitions   = primary_competitions + who was in the field (competition_eligibility)

Each keeps its primary table's rows and columns, in the same order, with the new columns at the end;
a row with nothing to join gets blanks. Without a 04 table (not built yet), its columns are blank.

Usage: py model_input.py   (after the 04 stages; before analytical_datasets/export.py)
"""
import os
import sys

import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))  # the repo root: config.py
sys.path.insert(0, os.path.join(HERE, ".."))        # Data Modelling: catalog.py
import catalog  # noqa: E402

# name -> (its primary table, the 04 table joined on, the join keys, {new column: the 04 table's column})
TABLES = {
    "event_editions": ("primary_event_editions", "event_edition_regions", ["event_edition_id"],
                       {"wcs_region": "region", "wcs_subregion": "subregion", "wcs_subregion_by": "assigned_by"}),
    "dancers": ("primary_dancers", "dancer_regions", ["identity"],
                {"home_region": "home_region", "home_subregion": "home_subregion"}),
    "results": ("primary_results", "competition_divisions",
                ["event_edition_id", "source", "raw_division", "wsdc_division"],
                {"competition_id": "competition_id"}),
    "competitions": ("primary_competitions", "competition_eligibility", ["competition_id", "role"],
                     {c: c for c in catalog.schema("competition_eligibility") if c not in ("competition_id", "role")}),
}


def build(con, name):
    primary, feature, keys, new = TABLES[name]
    con.execute("CREATE OR REPLACE VIEW p AS SELECT * FROM read_parquet('%s')" % catalog.path(primary).replace("'", "''"))
    if catalog.exists(feature):
        con.execute("CREATE OR REPLACE VIEW f AS SELECT * FROM read_parquet('%s')" % catalog.path(feature).replace("'", "''"))
    else:  # not built: the new columns are blank
        print("  (%s not built: %s left blank)" % (feature, ", ".join(new)))
        con.execute("CREATE OR REPLACE TABLE f AS SELECT %s WHERE false"
                    % ", ".join(["NULL::VARCHAR AS %s" % k for k in keys] + ["NULL AS %s" % c for c in new.values()]))
    # IS NOT DISTINCT FROM: results' keys can be blank (a WSDC record has no raw division)
    on = " AND ".join("f.%s IS NOT DISTINCT FROM p.%s" % (k, k) for k in keys)
    cols = ", ".join(["p.%s" % c for c in catalog.schema(primary)] + ["f.%s AS %s" % (src, out) for out, src in new.items()])
    res = con.execute("SELECT %s FROM p LEFT JOIN f ON %s" % (cols, on))
    rows = res.to_arrow_table().to_pylist()
    n_primary = con.execute("SELECT count(*) FROM p").fetchone()[0]
    if len(rows) != n_primary:  # the join must not add or drop rows
        raise SystemExit("%s: %d rows from %s's %d -- %s has duplicate keys" % (name, len(rows), primary, n_primary, feature))
    path = catalog.save(name, rows)
    first = list(new)[0]
    print("  %-15s %8d rows, %d with %s -> %s" % (name, len(rows), sum(r[first] is not None for r in rows), first, path))


def main():
    con = duckdb.connect()
    for name in TABLES:
        build(con, name)


if __name__ == "__main__":
    main()
