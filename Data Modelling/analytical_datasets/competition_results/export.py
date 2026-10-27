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

Usage: py export.py [--no-drive]
"""
import argparse
import filecmp
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", ".."))  # the repo root: config.py
sys.path.insert(0, os.path.join(HERE, "..", ".."))  # Data Modelling: catalog.py
import config  # noqa: E402
import catalog  # noqa: E402

DEST = config.dest_dir("Analytical Datasets", "Competition Results")
COPIED = ["schema.md", "Competition Results Examples.ipynb"]
APP = "lookup app"  # its own folder, beside the data it reads
APP_FILES = ["lookup_app.py", "requirements.txt", "Lookup App.md", "wsdc_logo.png"]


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
    for root, _, names in os.walk(DEST):
        for name in sorted(names):
            p = os.path.join(root, name)
            print("  %-50s %8.1f MB" % (os.path.relpath(p, DEST), os.path.getsize(p) / 1e6))
    print("wrote %s" % DEST)
    if not args.no_drive:
        publish_to_drive()


if __name__ == "__main__":
    main()
