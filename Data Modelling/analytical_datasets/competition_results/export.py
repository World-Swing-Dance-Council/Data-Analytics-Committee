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

Usage: py export.py
"""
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


def main():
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


if __name__ == "__main__":
    main()
