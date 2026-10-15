"""Export the Competition Results analytical dataset for sharing with other analysts.

Writes, to <data root>/Analytical Datasets/Competition Results/:
  results.parquet                         the pipeline's final `results` table, typed
  results.csv                             the same, as plain text for spreadsheets
  schema.md                               analyst-facing documentation (this folder)
  Competition Results Examples.ipynb      example SQL queries and charts (this folder)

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
sys.path.insert(0, os.path.join(HERE, "..", "..", ".."))
import config  # noqa: E402
import catalog  # noqa: E402

DEST = config.dest_dir("Analytical Datasets", "Competition Results")
COPIED = ["schema.md", "Competition Results Examples.ipynb"]


def main():
    if not catalog.exists("results"):
        raise SystemExit("no results dataset yet -- run the pipeline through calculated_fields.py first")
    shutil.copyfile(catalog.path("results"), os.path.join(DEST, "results.parquet"))
    shutil.copyfile(catalog.path("results", "csv"), os.path.join(DEST, "results.csv"))
    for name in COPIED:
        shutil.copyfile(os.path.join(HERE, name), os.path.join(DEST, name))
    for name in sorted(os.listdir(DEST)):
        print("  %-40s %8.1f MB" % (name, os.path.getsize(os.path.join(DEST, name)) / 1e6))
    print("wrote %s" % DEST)


if __name__ == "__main__":
    main()
