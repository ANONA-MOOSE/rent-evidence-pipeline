#!/usr/bin/env python3
"""
Off-machine backup of the evidence, run after each successful daily update (run_daily.sh).

The database and saved listing pages can't be recreated later: listings vanish from OpenRent once let.
This copies them, and the evidence files, notes and private config, to a folder that is not on this
computer's disk alone (default: iCloud Drive/Rent evidence backup; set BACKUP_DIR in config_local.py).

  python3 backup.py            # back up now
  python3 backup.py --verify   # check the newest database copy opens, passes an integrity check and matches

Layout in the backup folder:
  db/openrent-YYYY-MM-DD.db.gz   one a day; the last 14 days are kept, plus the first copy of every month for good
  files/...                      evidence/, notes/, case/, tribunal_data/, openrent_data/snapshots/, config_local.py
Files are only ever added or updated in files/, never deleted, even if they are deleted here.

Let the schedule run it. macOS lets the scheduled (launchd) run replace only backup files that it created itself
and never list an iCloud folder; a copy made by running this by hand can't be updated later and the backup fails.
"""
import gzip
import json
import os
import shutil
import sqlite3
import sys
import tempfile
from datetime import date, datetime, timedelta

import openrent_comps as oc

HERE = os.path.dirname(os.path.abspath(__file__))
DEST = getattr(oc, "BACKUP_DIR", None) or os.path.expanduser(
    "~/Library/Mobile Documents/com~apple~CloudDocs/Rent evidence backup")
FOLDERS = ["evidence", "notes", "case", "tribunal_data", os.path.join("openrent_data", "snapshots")]
FILES = ["config_local.py"]
KEEP_DAYS = 14
FIRST_BACKUP = date(2026, 12, 6)
# The scheduled (launchd) run may save files into iCloud Drive but macOS refuses it a folder listing there,
# so copies are found by their dated names, never by listing the backup folder.
LAST_BACKUP = os.path.join(HERE, "logs", "last_backup.json")


def _rows(path):
    con = sqlite3.connect(path)
    try:
        ok = con.execute("PRAGMA integrity_check").fetchone()[0]
        n = con.execute("SELECT COUNT(*) FROM properties").fetchone()[0]
    finally:
        con.close()
    return ok, n


def _db_copy(d):
    return os.path.join(DEST, "db", f"openrent-{d.isoformat()}.db.gz")


def _db_copies():
    """Dates (oldest first) that have a database copy in the backup."""
    days = (date.today() - FIRST_BACKUP).days
    return [d for d in (FIRST_BACKUP + timedelta(n) for n in range(days + 1)) if os.path.exists(_db_copy(d))]


def backup_db():
    """Consistent copy (SQLite backup API, safe while the database is in use), checked, then gzipped."""
    os.makedirs(os.path.join(DEST, "db"), exist_ok=True)
    out = _db_copy(date.today())
    with tempfile.TemporaryDirectory() as tmp:
        copy = os.path.join(tmp, "openrent.db")
        src, dst = sqlite3.connect(oc.DB_PATH), sqlite3.connect(copy)
        with dst:
            src.backup(dst)
        src.close(); dst.close()
        ok, n = _rows(copy)
        if ok != "ok":
            raise RuntimeError(f"database copy failed its integrity check: {ok}")
        with open(copy, "rb") as fi, gzip.open(out + ".part", "wb") as fo:
            shutil.copyfileobj(fi, fo)
        os.replace(out + ".part", out)
    return out, n


def prune_db():
    """Keep the last KEEP_DAYS daily copies and the earliest copy of each month."""
    dated = _db_copies()
    first_of_month = {}
    for d in dated:
        first_of_month.setdefault((d.year, d.month), d)
    cutoff = date.today() - timedelta(days=KEEP_DAYS)
    removed = 0
    for d in dated:
        if d < cutoff and d not in first_of_month.values():
            os.remove(_db_copy(d)); removed += 1
    return removed


def _copy(s, d):
    """Write under a temporary name, then swap in: the scheduled run may not overwrite an iCloud file in place."""
    os.makedirs(os.path.dirname(d), exist_ok=True)
    try:
        shutil.copy2(s, d + ".part")
        os.replace(d + ".part", d)
    except OSError:
        if os.path.exists(d + ".part"):
            os.remove(d + ".part")
        raise


def mirror():
    """Copy new or changed files; never delete anything from the backup."""
    copied = 0
    for rel in FOLDERS:
        src_root = os.path.join(HERE, rel)
        for root, _, names in os.walk(src_root):
            for name in names:
                if name.startswith("."):
                    continue
                s = os.path.join(root, name)
                d = os.path.join(DEST, "files", os.path.relpath(s, HERE))
                st = os.stat(s)
                if os.path.exists(d) and os.path.getsize(d) == st.st_size and int(os.path.getmtime(d)) == int(st.st_mtime):
                    continue
                _copy(s, d); copied += 1
    for rel in FILES:
        s = os.path.join(HERE, rel)
        if os.path.exists(s):
            _copy(s, os.path.join(DEST, "files", rel)); copied += 1
    return copied


def verify():
    """Unpack the newest database copy and check it opens, passes integrity_check and has the live row count."""
    newest = _db_copy(_db_copies()[-1])
    with tempfile.TemporaryDirectory() as tmp:
        p = os.path.join(tmp, "check.db")
        with gzip.open(newest, "rb") as fi, open(p, "wb") as fo:
            shutil.copyfileobj(fi, fo)
        ok, n = _rows(p)
    live = _rows(oc.DB_PATH)[1]
    print(f"{os.path.basename(newest)}: integrity {ok}, {n} comparables (live database: {live})")
    return ok == "ok" and n == live


def main():
    if "--verify" in sys.argv:
        sys.exit(0 if verify() else 1)
    try:
        if not os.path.isdir(os.path.dirname(DEST.rstrip("/"))):
            raise RuntimeError(f"backup location not available: {os.path.dirname(DEST)}")
        out, n = backup_db()
        removed = prune_db()
        copied = mirror()
    except Exception as e:
        print(f"BACKUP FAILED: {e}")
        oc.notify("Rent comparables: backup failed", str(e)[:120])
        sys.exit(1)
    with open(LAST_BACKUP, "w") as fh:
        json.dump({"at": datetime.now().isoformat(timespec="minutes"), "comparables": n, "files_copied": copied}, fh)
    print(f"Backup: {os.path.basename(out)} ({n} comparables), {copied} files copied, {removed} old copies pruned -> {DEST}")


if __name__ == "__main__":
    main()
