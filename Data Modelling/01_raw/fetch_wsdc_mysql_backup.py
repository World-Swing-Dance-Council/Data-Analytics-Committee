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
import shutil
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import config  # noqa: E402

SOURCE = os.path.join(config.wsdc_shared_drive(), "wsdc clone backup.sql")
DEST_DIR = config.dest_dir("01_raw", "wsdc_mysql_backup")
DEST = os.path.join(DEST_DIR, "wsdc_clone_backup.sql")


def main():
    if os.path.exists(DEST) and os.path.getsize(DEST) == os.path.getsize(SOURCE):
        print("already up to date (%d bytes): %s" % (os.path.getsize(DEST), DEST))
        return
    shutil.copy2(SOURCE, DEST)
    print("copied %d bytes -> %s" % (os.path.getsize(DEST), DEST))


if __name__ == "__main__":
    main()
