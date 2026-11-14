"""Sync the WSDC shared drive's "WSDC Results Form" folder (530 files
across "2023 Events".."2026 Events" subfolders -- 526 .xlsx, 4 .numbers)
into this repo's own 01_raw/wsdc_results_forms/, preserving the same
year-subfolder layout -- the same raw/scrape step every other source has,
just copying from a shared drive instead of fetching over HTTP. Reverses
DECISIONS.md [69]'s "read live, no local copy" choice for this source
(Todd's own correction, [71]).

Incremental like every other scraper here: a file already present locally
with the same size is never re-copied, so a re-run only spends time on
files that are new or changed on the shared drive since the last sync.

extract_scoring_software.py (02_intermediate/) reads from the local copy
this writes, not the shared drive directly.

Usage: py fetch_wsdc_results_forms.py
"""
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import config  # noqa: E402

DEST_DIR = config.dest_dir("01_raw", "wsdc_results_forms")


def main():
    # without the shared Drive (WSDC_SHARED_DRIVE blank -- most people using this repo), there's
    # nothing to sync: the pipeline carries on without results forms (no scoring software or
    # officials in event_editions), or with a local copy from an earlier sync
    drive = config.wsdc_shared_drive()
    SOURCE_DIR = os.path.join(drive, "WSDC Results Form") if drive else None
    if not SOURCE_DIR or not os.path.isdir(SOURCE_DIR):
        print("no shared Drive results forms (%s) -- nothing to sync; the pipeline carries on without them"
              % (SOURCE_DIR or "WSDC_SHARED_DRIVE not set in config.py"))
        return
    copied = skipped = 0
    year_dirs = 0
    for year_dir in sorted(os.listdir(SOURCE_DIR)):
        if not re.match(r"\d{4} Events$", year_dir):
            continue
        src_year = os.path.join(SOURCE_DIR, year_dir)
        if not os.path.isdir(src_year):
            continue
        year_dirs += 1
        dst_year = os.path.join(DEST_DIR, year_dir)
        os.makedirs(dst_year, exist_ok=True)
        for fn in sorted(os.listdir(src_year)):
            if not fn.lower().endswith((".xlsx", ".numbers")):
                continue
            src_path = os.path.join(src_year, fn)
            dst_path = os.path.join(dst_year, fn)
            if os.path.exists(dst_path) and os.path.getsize(dst_path) == os.path.getsize(src_path):
                skipped += 1
                continue
            shutil.copy2(src_path, dst_path)
            copied += 1

    print("%d year folders, %d files copied, %d already up to date"
          % (year_dirs, copied, skipped), flush=True)
    print("synced to %s" % DEST_DIR)


if __name__ == "__main__":
    main()
