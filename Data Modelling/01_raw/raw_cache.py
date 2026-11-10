"""Share the scrape cache (data root's 01_raw/) through the WSDC shared drive.

Each scraper caches what it fetched and never fetches it again, so a cache
built up over months holds pages that are no longer online. A colleague who
clones the repo and runs the pipeline from an empty cache would quietly get
less data than is already on the Drive. This keeps a copy of the cache on the
shared drive, so a new setup starts from everything already fetched
(DECISIONS.md [191]).

One zip per source, at <shared drive>/Analytical Datasets/Raw Cache/<source>.zip
(beside the Competition Results export, [192]):

  restore   add every file in the Drive's zips that is missing locally. A
            local file is never overwritten. Run it before the first scrape on
            a new machine; it is safe to run at any time.
  backup    merge the local cache into the Drive's zips. A file in either
            copy is kept, and where both have it the newer one wins, so the
            Drive copy only grows. A source's zip is rewritten only when
            something local is new or newer. export.py runs this after
            every export.
  status    compare local and Drive file counts; no changes.

Not included: wsdc_mysql_backup/ and wsdc_results_forms/, which are copies
of files already on the shared drive (fetch_wsdc_*.py).

Usage: py raw_cache.py restore | backup | status
"""
import os
import shutil
import sys
import time
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import config  # noqa: E402

SOURCES = ["danceconvention", "danceconvention_scores", "eepro", "scoringdance",
           "worlddanceregistry", "wsdc_registry", "reference"]
SKIP_NAMES = {".DS_Store"}
DRIVE_FOLDER = os.path.join("Analytical Datasets", "Raw Cache")


def local_dir(source):
    return os.path.join(config.data_root(), "01_raw", source)


def drive_dir():
    drive = config.wsdc_shared_drive()
    if not drive:
        raise SystemExit("WSDC_SHARED_DRIVE is not set in config.py -- nothing to share with")
    if not os.path.isdir(drive):
        raise SystemExit("shared Drive not found at %s (is Google Drive running?)" % drive)
    return os.path.join(drive, DRIVE_FOLDER)


def local_files(source):
    """{relative path (posix): (abs path, size, mtime)} for one source's local cache."""
    root = local_dir(source)
    out = {}
    if not os.path.isdir(root):
        return out
    for d, _, names in os.walk(root):
        for name in names:
            if name in SKIP_NAMES:
                continue
            p = os.path.join(d, name)
            rel = os.path.relpath(p, root).replace(os.sep, "/")
            st = os.stat(p)
            out[rel] = (p, st.st_size, st.st_mtime)
    return out


def zip_mtime(info):
    return time.mktime(info.date_time + (0, 0, -1))


def zip_members(zf):
    return {i.filename: i for i in zf.infolist() if not i.is_dir()}


def restore_source(source, zip_path):
    """Extract the zip's files that are missing locally; returns how many."""
    have = local_files(source)
    added = 0
    with zipfile.ZipFile(zip_path) as zf:
        for name, info in zip_members(zf).items():
            if name in have:
                continue
            dst = os.path.join(local_dir(source), *name.split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with zf.open(info) as src, open(dst + ".partial", "wb") as out:
                shutil.copyfileobj(src, out)
            os.replace(dst + ".partial", dst)
            t = zip_mtime(info)
            os.utime(dst, (t, t))
            added += 1
    return added


def restore():
    folder = drive_dir()
    if not os.path.isdir(folder):
        print("no %s folder on the shared Drive yet -- nothing to restore" % DRIVE_FOLDER)
        return
    for source in SOURCES:
        zp = os.path.join(folder, source + ".zip")
        if not os.path.exists(zp):
            print("  %-24s not on the Drive" % source)
            continue
        print("  %-24s %6d file(s) restored" % (source, restore_source(source, zp)))


def is_newer(local, info):
    """Local file differs from the zip's copy and is at least as new (zip times have 2 s steps)."""
    _, size, mtime = local
    zt = zip_mtime(info)
    return mtime > zt + 2 or (size != info.file_size and mtime >= zt - 2)


def backup_source(source, zip_path):
    """Rewrite the Drive zip as the union of it and the local cache (newer copy wins).
    Returns (files added or updated, files in the zip)."""
    have = local_files(source)
    old = zipfile.ZipFile(zip_path) if os.path.exists(zip_path) else None
    members = zip_members(old) if old else {}
    take_local = {n for n, f in have.items() if n not in members or is_newer(f, members[n])}
    if not take_local:
        if old:
            old.close()
        return 0, len(members)
    tmp = os.path.join(config.dest_dir("01_raw"), ".%s.zip.partial" % source)
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as new:
        for name in sorted(set(members) | set(have)):
            if name in take_local:
                new.write(have[name][0], name)
            else:
                new.writestr(members[name], old.read(members[name]), zipfile.ZIP_DEFLATED)
        total = len(new.namelist())
    if old:
        old.close()
    shutil.copyfile(tmp, zip_path + ".partial")
    os.replace(zip_path + ".partial", zip_path)
    os.remove(tmp)
    return len(take_local), total


def backup():
    folder = drive_dir()
    os.makedirs(folder, exist_ok=True)
    for source in SOURCES:
        if not os.path.isdir(local_dir(source)):
            print("  %-24s no local cache" % source)
            continue
        changed, total = backup_source(source, os.path.join(folder, source + ".zip"))
        print("  %-24s %6d file(s) added or updated, %6d in the Drive copy" % (source, changed, total))
    print("raw cache backed up -> %s" % folder)


def status():
    folder = drive_dir()
    for source in SOURCES:
        zp = os.path.join(folder, source + ".zip")
        local = local_files(source)
        if os.path.exists(zp):
            with zipfile.ZipFile(zp) as zf:
                drive = zip_members(zf)
            print("  %-24s local %6d, Drive %6d, only local %6d, only on Drive %6d, %7.1f MB" % (
                source, len(local), len(drive), len(set(local) - set(drive)),
                len(set(drive) - set(local)), os.path.getsize(zp) / 1e6))
        else:
            print("  %-24s local %6d, not on the Drive" % (source, len(local)))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd not in ("restore", "backup", "status"):
        raise SystemExit("usage: raw_cache.py restore | backup | status")
    {"restore": restore, "backup": backup, "status": status}[cmd]()
