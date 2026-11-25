"""05_model_input: the tables people use -- each 03 table with its 04 features joined on, under the plain
name (DECISIONS.md [219]). The notebooks, the lookup app and the export (analytical_datasets/export.py)
read these; the pipeline's own stages read the primary_ tables, which come first.

  event_editions = primary_event_editions + region, subregion (event_edition_regions); how the sub-region
                   was decided goes in row_info, as row_info.subregion.source
                   + competitors, attendance_grade (edition_competitor_lists, [235])
  dancers        = primary_dancers + home_region, home_subregion (dancer_regions)
                   + reported_home_city/_state/_country, reported_locations (dancer_reported_homes, [230]:
                   private -- catalog.PRIVATE_COLUMNS, left out of the export)
                   + the results forms' competitor lists (dancer_list_events, [235]): events and first/last
                   seen count the editions only a list places someone at, and the people on a list with no
                   result anywhere are added -- row_info.name.source "results_form_competitor_list"
  results        = primary_results + competition_id (competition_divisions: the competition each
                   row belongs to, as in competitions)
  competitions   = primary_competitions + who was in the field (competition_eligibility)
  results_form_competitor_lists = edition_competitors' rows from a form's list ([235]): every name on a
                   WSDC results form's competitor list, matched to a dancer

Each keeps its primary table's rows and columns, in the same order, with the new columns at the end;
a row with nothing to join gets blanks (dancers alone then adds the list-only people, [235]). Without a 04 table (not built yet), its columns are blank.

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
        ("event_edition_regions", ["event_edition_id"], {"region": "region", "subregion": "subregion"}),
        ("edition_competitor_lists", ["event_edition_id"], {"competitors": "competitors",
                                                            "attendance_grade": "attendance_grade"})]),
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
    if name in EXTEND:
        rows = EXTEND[name](con, rows)
    path = catalog.save(name, rows)
    filled = ", ".join("%d with %s" % (sum(r[list(new)[0]] is not None for r in rows), list(new)[0])
                       for _, _, new in features)
    print("  %-15s %8d rows, %s -> %s" % (name, len(rows), filled, path))


def extend_dancers(con, rows):
    """The results forms' competitor lists ([235]): a dancer's events and first/last seen count the
    editions only a list places them at, and each person on a list with no result anywhere becomes a
    row of their own -- a name and the events, nothing the results would give (levels, roles, points)."""
    if not catalog.exists("dancer_list_events"):
        print("  (dancer_list_events not built: dancers from the results only)")
        return rows
    listed = {x["identity"]: x for x in catalog.load("dancer_list_events")}
    have = set()
    for r in rows:
        x = listed.get(r["identity"])
        have.add(r["identity"])
        if not x:
            continue
        r["events"] = (r["events"] or 0) + x["list_events"]
        r["first_seen_date"] = min(d for d in (r["first_seen_date"], x["first_list_date"]) if d) \
            if r["first_seen_date"] or x["first_list_date"] else None
        r["last_seen_date"] = max(d for d in (r["last_seen_date"], x["last_list_date"]) if d) \
            if r["last_seen_date"] or x["last_list_date"] else None
        info = json.loads(r["row_info"]) if r["row_info"] else {}
        info.setdefault("identity_methods", {})["competitor_list"] = x["list_events"]
        r["row_info"] = json.dumps(info, sort_keys=True)
    new = [x for i, x in listed.items() if i not in have]
    homes = {}
    if new and catalog.exists("dancer_regions"):
        homes = {d["identity"]: d for d in catalog.load("dancer_regions")}
    cols = list(rows[0]) if rows else list(catalog.schema("dancers"))
    for x in new:
        r = dict.fromkeys(cols)
        r.update({"identity": x["identity"], "name": x["name"], "other_names": [], "identity_type": "name_only",
                  "first_seen_date": x["first_list_date"], "last_seen_date": x["last_list_date"],
                  "roles": [], "events": x["list_events"], "events_judged": 0,
                  "home_region": homes.get(x["identity"], {}).get("home_region"),
                  "home_subregion": homes.get(x["identity"], {}).get("home_subregion"),
                  "row_info": json.dumps({"identity_methods": {"competitor_list": x["list_events"]},
                                          "name": {"source": "results_form_competitor_list"}}, sort_keys=True)})
        rows.append(r)
    print("  dancers: %d with list events counted, %d people from the lists alone"
          % (len(listed) - len(new), len(new)))
    return rows


EXTEND = {"dancers": extend_dancers}


def build_lists(con):
    """results_form_competitor_lists ([235]): edition_competitors' rows from a form's list."""
    if not catalog.exists("edition_competitors"):
        print("  (edition_competitors not built: results_form_competitor_lists skipped)")
        return
    cols = list(catalog.schema("results_form_competitor_lists"))
    rows = con.execute("SELECT %s FROM read_parquet('%s') WHERE in_form_list ORDER BY event_edition_id, form_name, identity"
                       % (", ".join(cols), catalog.path("edition_competitors").replace("'", "''"))).to_arrow_table().to_pylist()
    path = catalog.save("results_form_competitor_lists", rows)
    print("  %-15s %8d rows -> %s" % ("results_form_competitor_lists", len(rows), path))


def main():
    con = duckdb.connect()
    for name in TABLES:
        build(con, name)
    build_lists(con)


if __name__ == "__main__":
    main()
