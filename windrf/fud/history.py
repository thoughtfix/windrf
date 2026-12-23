"""Past detections, in a local SQLite file only you can read. One row per visit."""
import json
import os
import sqlite3
import time
from pathlib import Path

KEEP_DAYS = 30
PATH = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "windrf/fud.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS visits (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  key TEXT NOT NULL, cat TEXT NOT NULL, label TEXT NOT NULL, name TEXT NOT NULL,
  conf TEXT NOT NULL, src TEXT NOT NULL, active INTEGER NOT NULL, following INTEGER NOT NULL,
  first REAL NOT NULL, last REAL NOT NULL, hits INTEGER NOT NULL, best INTEGER NOT NULL,
  hops INTEGER NOT NULL DEFAULT 0, spots TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS attacks (
  id INTEGER PRIMARY KEY AUTOINCREMENT, first REAL NOT NULL, last REAL NOT NULL, alarm INTEGER NOT NULL, facts TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS visits_last ON visits(last);
CREATE INDEX IF NOT EXISTS visits_key ON visits(key);
"""


class History:
    def __init__(self, path=PATH):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        path.touch(mode=0o600, exist_ok=True)
        # The service shares one connection between threads, always under its lock.
        self.db = sqlite3.connect(path, timeout=10, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA secure_delete = ON")
        self.db.executescript(SCHEMA)
        have = [r["name"] for r in self.db.execute("PRAGMA table_info(visits)")]
        with self.db:                                       # files made before 2026-12-20
            if "hops" not in have:
                self.db.execute("ALTER TABLE visits ADD COLUMN hops INTEGER NOT NULL DEFAULT 0")
            if "spots" not in have:
                self.db.execute("ALTER TABLE visits ADD COLUMN spots TEXT NOT NULL DEFAULT '[]'")

    def save(self, dets, where=lambda spots: []):
        """where says which of a detection's places may be kept."""
        with self.db:
            for d in dets:
                h, spots = d.hit, json.dumps(where(d.spots))
                if d.row:
                    self.db.execute("UPDATE visits SET key=?, name=?, conf=?, following=?, first=?, last=?, hits=?, best=?, hops=?, spots=? WHERE id=?",
                                    (h.key, h.name, h.conf, d.following, d.first, d.last, d.hits, d.best, d.hops, spots, d.row))
                else:
                    d.row = self.db.execute(
                        "INSERT INTO visits (key,cat,label,name,conf,src,active,following,first,last,hits,best,hops,spots) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (h.key, h.cat, h.label, h.name, h.conf, h.src, h.active, d.following,
                         d.first, d.last, d.hits, d.best, d.hops, spots)).lastrowid

    def drop(self, rows):
        with self.db:
            self.db.executemany("DELETE FROM visits WHERE id=?", [(r,) for r in rows])

    def save_attacks(self, entries):
        with self.db:
            for e in entries:
                facts = json.dumps({k: v for k, v in e.items() if k != "id"})
                if "id" in e:
                    self.db.execute("UPDATE attacks SET last=?, alarm=?, facts=? WHERE id=?", (e["last"], e["alarm"], facts, e["id"]))
                else:
                    e["id"] = self.db.execute("INSERT INTO attacks (first,last,alarm,facts) VALUES (?,?,?,?)",
                                              (e["first"], e["last"], e["alarm"], facts)).lastrowid

    def attacks(self, n, alarms=False):
        """Newest first, as Attacks keeps them."""
        rows = self.db.execute("SELECT id, facts FROM attacks WHERE alarm >= ? ORDER BY id DESC LIMIT ?", (int(alarms), n))
        return [{**json.loads(r["facts"]), "id": r["id"]} for r in rows]

    def prune(self, days):
        with self.db:
            self.db.execute("DELETE FROM attacks WHERE last < ?", (time.time() - days * 86400,))
            self.db.execute("DELETE FROM visits WHERE last < ?", (time.time() - days * 86400,))

    def wipe(self):
        with self.db:
            self.db.execute("DELETE FROM visits")
            self.db.execute("DELETE FROM attacks")
        self.db.execute("VACUUM")

    def recent(self, n, cat=None, since=0):
        rows = self.db.execute("SELECT * FROM visits WHERE last >= ? AND (? IS NULL OR cat = ?) ORDER BY id DESC LIMIT ?",
                               (since, cat, cat, n)).fetchall()
        return rows[::-1]

    def after(self, row, cat=None, n=-1):
        return self.db.execute("SELECT * FROM visits WHERE id > ? AND (? IS NULL OR cat = ?) ORDER BY id LIMIT ?",
                               (row, cat, cat, n)).fetchall()

    def last_id(self):
        return self.db.execute("SELECT COALESCE(MAX(id), 0) FROM visits").fetchone()[0]

    def summary(self):
        """(entries, oldest time, bytes)"""
        n, oldest = self.db.execute("SELECT COUNT(*), MIN(first) FROM visits").fetchone()
        pages, size = (self.db.execute(f"PRAGMA {p}").fetchone()[0] for p in ("page_count", "page_size"))
        return n, oldest, pages * size

    def close(self):
        self.db.close()
