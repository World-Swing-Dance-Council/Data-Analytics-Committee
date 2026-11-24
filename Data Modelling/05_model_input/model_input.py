"""05_model_input: the tables people use -- each 03 table with its 04 features joined on, under the plain
name (DECISIONS.md [219]). The notebooks, the lookup app and the export (analytical_datasets/export.py)
read these; the pipeline's own stages read the primary_ tables, which come first.

  event_editions = primary_event_editions + region, subregion (event_edition_regions); how the sub-region
                   was decided goes in row_info, as row_info.subregion.source
  dancers        = primary_dancers + home_region, home_subregion (dancer_regions)
                   + reported_home_city/_state/_country, reported_locations (dancer_reported_homes, [230]:
                   private -- catalog.PRIVATE_COLUMNS, left out of the export)
  results        = primary_results + competition_id (competition_divisions: the competition each
                   row belongs to, as in competitions)
  competitions   = primary_competitions + who was in the field (competition_eligibility)

Each keeps its primary table's rows and columns, in the same order, with the new columns at the end;
a row with nothing to join gets blanks. Without a 04 table (not built yet), its columns are blank.

Usage: py model_input.py   (after the 04 stages; before analytical_datasets/export.py)
"""
import json
import os
import sys

import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))  # the repo root: config.py
sys.path.insert(0, os.path.join(HERE, ".."))        # Data Modelling: catalog.py
import catalog  # noqa: E402

# name -> (its primary table, [(a 04 table joined on, the join keys, {new column: the 04 table's column})])
TABLES = {
    "event_editions": ("primary_event_editions", [
        ("event_edition_regions", ["event_edition_id"], {"region": "region", "subregion": "subregion"})]),
    "dancers": ("primary_dancers", [
        ("dancer_regions", ["identity"], {"home_region": "home_region", "home_subregion": "home_subregion"}),
        ("dancer_reported_homes", ["identity"], {c: c for c in ("reported_home_city", "reported_home_state",
                                                                "reported_home_country", "reported_locations")})]),
    "results": ("primary_results", [
        ("competition_divisions", ["event_edition_id", "source", "raw_division", "wsdc_division"],
         {"competition_id": "competition_id"})]),
    "competitions": ("primary_competitions", [
        ("competition_eligibility", ["competition_id", "role"],
         {c: c for c in catalog.schema("competition_eligibility") if c not in ("competition_id", "role")})]),
}

# name -> {row_info key: {its key: the first 04 table's column}}: how a value was settled goes in the
# primary table's row_info (its JSON notes), not a column of its own
ROW_INFO = {
    "event_editions": {"subregion": {"source": "assigned_by"}},
}


def build(con, name):
    primary, features = TABLES[name]
    info = ROW_INFO.get(name, {})
    info_cols = sorted({src for spec in info.values() for src in spec.values()})
    con.execute("CREATE OR REPLACE VIEW p AS SELECT * FROM read_parquet('%s')" % catalog.path(primary).replace("'", "''"))
    cols, joins = ["p.%s" % c for c in catalog.schema(primary)], []
    for i, (feature, keys, new) in enumerate(features):
        f = "f%d" % i
        extra = info_cols if i == 0 else []
        if catalog.exists(feature):
            con.execute("CREATE OR REPLACE VIEW %s AS SELECT * FROM read_parquet('%s')"
                        % (f, catalog.path(feature).replace("'", "''")))
        else:  # not built: the new columns are blank
            print("  (%s not built: %s left blank)" % (feature, ", ".join(new)))
            con.execute("CREATE OR REPLACE TABLE %s AS SELECT %s WHERE false"
                        % (f, ", ".join(["NULL::VARCHAR AS %s" % k for k in keys]
                                        + ["NULL AS %s" % c for c in list(new.values()) + extra])))
        # IS NOT DISTINCT FROM: results' keys can be blank (a WSDC record has no raw division)
        joins.append("LEFT JOIN %s ON %s" % (f, " AND ".join("%s.%s IS NOT DISTINCT FROM p.%s" % (f, k, k) for k in keys)))
        cols += ["%s.%s AS %s" % (f, src, out) for out, src in new.items()] + ["%s.%s AS _info_%s" % (f, c, c) for c in extra]
    res = con.execute("SELECT %s FROM p %s" % (", ".join(cols), " ".join(joins)))
    rows = res.to_arrow_table().to_pylist()
    for r in rows:  # the feature's notes into row_info, beside the primary table's own
        notes = {key: {k: r["_info_" + src] for k, src in spec.items() if r["_info_" + src] is not None}
                 for key, spec in info.items()}
        notes = {k: v for k, v in notes.items() if v}
        if notes:
            r["row_info"] = json.dumps(dict(json.loads(r["row_info"]) if r["row_info"] else {}, **notes), sort_keys=True)
        for c in info_cols:
            del r["_info_" + c]
    n_primary = con.execute("SELECT count(*) FROM p").fetchone()[0]
    if len(rows) != n_primary:  # the join must not add or drop rows
        raise SystemExit("%s: %d rows from %s's %d -- a feature table has duplicate keys"
                         % (name, len(rows), primary, n_primary))
    path = catalog.save(name, rows)
    filled = ", ".join("%d with %s" % (sum(r[list(new)[0]] is not None for r in rows), list(new)[0])
                       for _, _, new in features)
    print("  %-15s %8d rows, %s -> %s" % (name, len(rows), filled, path))


def main():
    con = duckdb.connect()
    for name in TABLES:
        build(con, name)


if __name__ == "__main__":
    main()
