"""Export the Competition Results analytical dataset for sharing with other analysts.

Writes, to <data root>/Analytical Datasets/Competition Results/:
  results.parquet                         the pipeline's final `results` table, typed
  results.csv                             the same, as plain text for spreadsheets
  schema.md                               analyst-facing documentation (this folder)
  Competition Results Examples.ipynb      example SQL queries and charts (this folder)
  lookup app/                             the lookup app (this folder's "lookup app/"), run from it:
                                            pip install -r requirements.txt; python lookup_app.py
    + wsdc_dancers.parquet, wsdc_aliases.csv  WSDC's registered names and known aliases, for the app

The data stays out of the repo (it lives only under the configured data
root, like every other pipeline output); schema.md and the example notebook
are versioned here and copied alongside it. The exported folder is
self-contained -- the notebook reads results.parquet from its own folder and
needs no repo, config.py or catalog.py. Re-run after the pipeline whenever
the shared copy should be refreshed. DECISIONS.md [84].

When config.py sets WSDC_SHARED_DRIVE, the export is also uploaded there, to
<shared drive>/Analytical Datasets/Competition Results/ ([169]): that folder is
made to match the export (files the export no longer has are removed from it),
and Google Drive's own sync carries it to the committee. --no-drive skips it.

Before uploading, the new results are checked against the copy already on the
Drive ([191]). The upload is refused if the new export would lose anything the
Drive copy has:
  - a page: any scraped results page (source_url) the Drive copy has, so a
    page that is no longer online and is missing from a fresh cache is caught
    even when the rest of its event is there (matched on the page, so an event
    re-keyed to a WSDC edition still counts); or a WSDC event edition with no
    rows at all;
  - rows: a source's rows in a year falling by more than 1% (and 50 rows);
  - WSDC ids: fewer distinct dancer ids, by more than 1%.
What would be lost is written to Data Quality Checks/
analytical_datasets_competition_results_export_losses.csv. The local export
is still written. --allow-shrink uploads anyway, when a loss is intended (for
example stricter cleaning). export_manifest.json, uploaded with the data,
records when and from which commit each export was built, with its counts.

After the upload, the scrape cache is backed up to the Drive too
(01_raw/raw_cache.py backup), so a new setup can start from it.

Usage: py export.py [--no-drive] [--allow-shrink]
"""
import argparse
import datetime
import filecmp
import json
import os
import shutil
import subprocess
import sys

import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", ".."))  # the repo root: config.py
sys.path.insert(0, os.path.join(HERE, "..", ".."))  # Data Modelling: catalog.py
sys.path.insert(0, os.path.join(HERE, "..", "..", "01_raw"))  # raw_cache.py
import config  # noqa: E402
import catalog  # noqa: E402
import raw_cache  # noqa: E402

DEST = config.dest_dir("Analytical Datasets", "Competition Results")
COPIED = ["schema.md", "Competition Results Examples.ipynb"]
APP = "lookup app"  # its own folder, beside the data it reads
APP_FILES = ["lookup_app.py", "requirements.txt", "Lookup App.md", "wsdc_logo.png"]


ROW_DROP_SHARE = 0.01   # a source-year may lose up to 1% of its rows ...
ROW_DROP_MIN = 50       # ... or fewer than 50 rows, before the check fails
ID_DROP_SHARE = 0.01    # distinct WSDC ids may fall by up to 1% (merged duplicates)


def drive_target():
    drive = config.wsdc_shared_drive()
    return os.path.join(drive, "Analytical Datasets", "Competition Results") if drive else None


def sql_text(value):
    """A string as a quoted SQL literal (a view can't take a prepared parameter)."""
    return "'%s'" % value.replace("'", "''")


def find_losses(old_path, new_path):
    """What the new results would lose against the Drive's copy, as export_losses rows."""
    con = duckdb.connect()
    con.execute("create view old_results as select * from read_parquet(%s)" % sql_text(old_path))
    con.execute("create view new_results as select * from read_parquet(%s)" % sql_text(new_path))
    missing = con.execute("""
        with
            old_pages as (
                select
                    source,
                    event_edition_id,
                    source_url,
                    any_value(event_edition_name) as event_edition_name,
                    min(event_edition_date) as event_edition_date,
                    count(*) as rows
                from old_results
                where source is not null
                group by all
            ),
            new_pages as (
                select distinct
                    source,
                    source_url
                from new_results
                where source is not null
            ),
            old_scraped as (
                select
                    o.source,
                    o.event_edition_id,
                    any_value(o.event_edition_name) as event_edition_name,
                    min(o.event_edition_date) as event_edition_date,
                    min(o.source_url) filter (where n.source_url is null) as source_url,
                    count(*) as pages,
                    count(*) filter (where n.source_url is null) as pages_missing,
                    sum(o.rows) filter (where n.source_url is null) as rows_missing
                from old_pages as o
                    left join new_pages as n
                        on n.source = o.source
                        and n.source_url = o.source_url
                group by all
            ),
            old_wsdc as (
                select
                    'wsdc' as source,
                    event_edition_id,
                    any_value(event_edition_name) as event_edition_name,
                    min(event_edition_date) as event_edition_date,
                    count(*) as rows
                from old_results
                where source is null
                group by all
            )
        select
            case when pages_missing = pages then 'missing_event' else 'missing_pages' end as check,
            source,
            event_edition_id,
            event_edition_name,
            event_edition_date,
            source_url,
            pages_missing || ' of ' || pages || ' pages' as detail,
            rows_missing as on_drive
        from old_scraped
        where pages_missing > 0
        union all
        select
            'missing_event' as check,
            source,
            event_edition_id,
            event_edition_name,
            event_edition_date,
            null as source_url,
            'WSDC-only edition' as detail,
            rows as on_drive
        from old_wsdc
        where event_edition_id not in (select event_edition_id from new_results)
        order by event_edition_date, source
    """).fetchall()
    fewer_rows = con.execute("""
        with
            old_counts as (
                select
                    coalesce(source, 'wsdc') as source,
                    year(event_edition_date) as year,
                    count(*) as n
                from old_results
                group by all
            ),
            new_counts as (
                select
                    coalesce(source, 'wsdc') as source,
                    year(event_edition_date) as year,
                    count(*) as n
                from new_results
                group by all
            )
        select
            o.source,
            o.year,
            o.n as on_drive,
            coalesce(n.n, 0) as in_new_export
        from old_counts as o
            left join new_counts as n
                on n.source = o.source
                and n.year is not distinct from o.year
        where o.n - coalesce(n.n, 0) > greatest(?, o.n * ?)
        order by o.source, o.year
    """, [ROW_DROP_MIN, ROW_DROP_SHARE]).fetchall()
    old_ids, new_ids = con.execute("""
        select
            (select count(distinct identity) from old_results where regexp_full_match(identity, '[0-9]+')),
            (select count(distinct identity) from new_results where regexp_full_match(identity, '[0-9]+'))
    """).fetchone()
    blank = dict(source=None, year=None, event_edition_id=None, event_edition_name=None,
                 event_edition_date=None, source_url=None, detail=None, on_drive=None,
                 in_new_export=None)
    losses = [dict(blank, check=c, source=s, event_edition_id=e, event_edition_name=nm,
                   event_edition_date=d, source_url=u, detail=dt, on_drive=n, in_new_export=0)
              for c, s, e, nm, d, u, dt, n in missing]
    losses += [dict(blank, check="fewer_rows", source=s, year=y, on_drive=o, in_new_export=n)
               for s, y, o, n in fewer_rows]
    if old_ids - new_ids > old_ids * ID_DROP_SHARE:
        losses.append(dict(blank, check="fewer_wsdc_ids", on_drive=old_ids, in_new_export=new_ids))
    return losses


def check_completeness(new_path):
    """Compare the new results with the Drive's copy. Returns the losses (empty when none, or
    when there is no Drive copy to compare with); writes them to Data Quality Checks/."""
    target = drive_target()
    old_path = os.path.join(target, "results.parquet") if target else None
    report = catalog.path("export_losses")
    if not old_path or not os.path.exists(old_path):
        print("completeness check: no results on the shared Drive yet to compare with")
        return []
    losses = find_losses(old_path, new_path)
    if not losses:
        if os.path.exists(report):
            os.remove(report)
        print("completeness check: nothing on the Drive is missing from the new export")
        return []
    catalog.save("export_losses", losses)
    counts = {}
    for row in losses:
        counts[row["check"]] = counts.get(row["check"], 0) + 1
    print("completeness check: the new export would lose data the Drive copy has -- %s" %
          ", ".join("%s x%d" % kv for kv in sorted(counts.items())))
    for row in losses[:15]:
        print("  %-14s %-18s %-6s %-40s %-16s Drive %s, new %s" % (
            row["check"], row["source"] or "", row["year"] or "",
            (row["event_edition_name"] or "")[:40], row["detail"] or "",
            row["on_drive"], row["in_new_export"]))
    if len(losses) > 15:
        print("  ... %d more" % (len(losses) - 15))
    print("  full list: %s" % report)
    return losses


def git_commit():
    try:
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=HERE, capture_output=True,
                             text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--", ":/Data Modelling"], cwd=HERE,
                               capture_output=True, text=True, check=True).stdout.strip()
        return sha + ("-dirty" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return None


def write_manifest(results_path):
    """export_manifest.json: when and from which commit the export was built, and its counts."""
    con = duckdb.connect()
    con.execute("create view r as select * from read_parquet(%s)" % sql_text(results_path))
    by_source = con.execute("""
        select
            coalesce(source, 'wsdc') as source,
            count(*) as rows,
            count(distinct event_edition_id) as event_editions,
            min(event_edition_date)::varchar as first_date,
            max(event_edition_date)::varchar as last_date
        from r
        group by all
        order by source
    """).fetchall()
    rows, editions, ids = con.execute("""
        select
            count(*),
            count(distinct event_edition_id),
            count(distinct identity) filter (where regexp_full_match(identity, '[0-9]+'))
        from r
    """).fetchone()
    manifest = {
        "built_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "git_commit": git_commit(),
        "rows": rows,
        "event_editions": editions,
        "wsdc_ids": ids,
        "by_source": [dict(zip(["source", "rows", "event_editions", "first_date", "last_date"], s))
                      for s in by_source],
    }
    with open(os.path.join(DEST, "export_manifest.json"), "w") as f:
        json.dump(manifest, f, indent=2)


def publish_to_drive():
    """Make <shared drive>/Analytical Datasets/Competition Results match the export
    ([169]): copy what's new or changed, remove what the export no longer has (in that
    folder only). Returns the folder, or None when no shared Drive is configured."""
    drive = config.wsdc_shared_drive()
    if not drive:
        return None
    if not os.path.isdir(drive):
        print("  shared Drive not found at %s -- not uploaded (is Google Drive running?)" % drive)
        return None
    target = os.path.join(drive, "Analytical Datasets", "Competition Results")
    copied = removed = 0
    for root, dirs, names in os.walk(DEST):
        out = os.path.join(target, os.path.relpath(root, DEST))
        os.makedirs(out, exist_ok=True)
        for name in names:
            if name == ".DS_Store":
                continue
            src, dst = os.path.join(root, name), os.path.join(out, name)
            if not os.path.exists(dst) or not filecmp.cmp(src, dst, shallow=False):
                shutil.copyfile(src, dst)
                copied += 1
    for root, dirs, names in os.walk(target, topdown=False):
        rel = os.path.relpath(root, target)
        for name in names:
            if name != ".DS_Store" and not os.path.exists(os.path.join(DEST, rel, name)):
                os.remove(os.path.join(root, name))
                removed += 1
        if rel != "." and not os.path.isdir(os.path.join(DEST, rel)) and not os.listdir(root):
            os.rmdir(root)
    print("uploaded to the shared Drive: %d file(s) copied, %d removed -> %s" % (copied, removed, target))
    return target


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--no-drive", action="store_true", help="don't upload to the shared Drive")
    ap.add_argument("--allow-shrink", action="store_true",
                    help="upload even if the new export would lose data the Drive copy has")
    args = ap.parse_args()
    if not catalog.exists("results"):
        raise SystemExit("no results dataset yet -- run the pipeline through calculated_fields.py first")
    shutil.copyfile(catalog.path("results"), os.path.join(DEST, "results.parquet"))
    shutil.copyfile(catalog.path("results", "csv"), os.path.join(DEST, "results.csv"))
    for name in COPIED:
        shutil.copyfile(os.path.join(HERE, name), os.path.join(DEST, name))
    app = os.path.join(DEST, APP)
    os.makedirs(app, exist_ok=True)
    for name in APP_FILES:
        shutil.copyfile(os.path.join(HERE, APP, name), os.path.join(app, name))
    # the lookup app's optional inputs: WSDC's registered names, and other names dancers go by
    shutil.copyfile(catalog.path("wsdc_dancers"), os.path.join(app, "wsdc_dancers.parquet"))
    if catalog.exists("wsdc_aliases"):
        shutil.copyfile(catalog.path("wsdc_aliases"), os.path.join(app, "wsdc_aliases.csv"))
    # earlier exports put the app's files beside the data
    for name in APP_FILES + ["wsdc_dancers.parquet", "wsdc_aliases.csv"]:
        if os.path.exists(os.path.join(DEST, name)):
            os.remove(os.path.join(DEST, name))
    write_manifest(os.path.join(DEST, "results.parquet"))
    for root, _, names in os.walk(DEST):
        for name in sorted(names):
            p = os.path.join(root, name)
            print("  %-50s %8.1f MB" % (os.path.relpath(p, DEST), os.path.getsize(p) / 1e6))
    print("wrote %s" % DEST)
    if args.no_drive or not config.wsdc_shared_drive():
        return
    # the cache backup only ever adds to the Drive copy, so it runs even if the upload is refused
    print("backing up the scrape cache to the shared Drive ...")
    raw_cache.backup()
    losses = check_completeness(os.path.join(DEST, "results.parquet"))
    if losses and not args.allow_shrink:
        raise SystemExit("not uploaded: the shared Drive copy was left as it was. Look into the "
                         "losses above; if they are intended, re-run with --allow-shrink.")
    publish_to_drive()


if __name__ == "__main__":
    main()
