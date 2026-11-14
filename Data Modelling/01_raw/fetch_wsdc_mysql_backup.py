"""Sync the WSDC shared drive's "wsdc clone backup.sql" (a MySQL/Navicat
dump, ~224MB) into this repo's own 01_raw/wsdc_mysql_backup/ -- the same
raw/scrape step every other source has, just copying from a shared drive
instead of fetching over HTTP. Reverses DECISIONS.md [69]'s "read live, no
local copy" choice for this source (Todd's own correction, [71]).

Skips the copy entirely when a local file of the same size already
exists, so a re-run only spends time/bandwidth when the shared-drive file
has actually changed.

load_wsdc_clone_backup.py (02_intermediate/) parses the local copy this
writes, not the shared drive directly.

Usage: py fetch_wsdc_mysql_backup.py
"""
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import config  # noqa: E402

DEST_DIR = config.dest_dir("01_raw", "wsdc_mysql_backup")
DEST = os.path.join(DEST_DIR, "wsdc_clone_backup.sql")


def find_source():
    """The shared drive's newest dump. Since Oct 2026 the dumps arrive dated,
    "wsdcMMDDYY.sql" (e.g. wsdc110526.sql = 2026-11-05), rather than as one
    "wsdc clone backup.sql"; take the latest date in the name, falling back
    to the old fixed name if no dated dump is there."""
    drive = config.wsdc_shared_drive()
    dated = []
    for name in os.listdir(drive):
        m = re.fullmatch(r"wsdc(\d{2})(\d{2})(\d{2})\.sql", name)
        if m:
            mm, dd, yy = m.groups()
            dated.append(((yy, mm, dd), name))
    if dated:
        return os.path.join(drive, max(dated)[1])
    return os.path.join(drive, "wsdc clone backup.sql")


def main():
    # no shared Drive or no dump on it: carry on without (scrape-only, [206]); a local copy from an
    # earlier run is kept and still used
    drive = config.wsdc_shared_drive()
    if not drive or not os.path.isdir(drive):
        print("no shared Drive configured or found -- no new WSDC backup; the pipeline carries on with %s"
              % ("the local copy from an earlier run" if os.path.exists(DEST) else "the registry scrape alone"))
        return
    SOURCE = find_source()
    if not os.path.exists(SOURCE):
        print("no WSDC backup on the shared Drive (%s) -- the pipeline carries on with %s"
              % (SOURCE, "the local copy from an earlier run" if os.path.exists(DEST) else "the registry scrape alone"))
        return
    print("source: %s" % SOURCE)
    if os.path.exists(DEST) and os.path.getsize(DEST) == os.path.getsize(SOURCE):
        print("already up to date (%d bytes): %s" % (os.path.getsize(DEST), DEST))
        return
    shutil.copy2(SOURCE, DEST)
    print("copied %d bytes -> %s" % (os.path.getsize(DEST), DEST))


if __name__ == "__main__":
    main()
