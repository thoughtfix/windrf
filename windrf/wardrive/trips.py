"""Trips: each device once, with the places it was heard best and worst. Kept in SQLite, so a crash or an
empty battery loses a few seconds at most."""
import csv
import io
import math
import sqlite3
import time
from pathlib import Path

from .. import __version__
from ..core.geo import meters  # noqa: F401, others take it from here

COLUMNS = ("MAC", "SSID", "AuthMode", "FirstSeen", "Channel", "Frequency", "RSSI", "CurrentLatitude", "CurrentLongitude",
           "AltitudeMeters", "AccuracyMeters", "RCOIs", "MfgrId", "Type")
# The security codes of the sensor, in WiGLE's words
AUTH = {0: "[ESS]", 1: "[WEP][ESS]", 2: "[WPA-PSK][ESS]", 3: "[WPA2-PSK][ESS]", 4: "[WPA-PSK][WPA2-PSK][ESS]", 5: "[WPA2-EAP][ESS]",
        6: "[WPA3-SAE][ESS]", 7: "[WPA2-PSK][WPA3-SAE][ESS]", 9: "[OWE][ESS]"}
SANE = 1704067200           # 2024. A clock that was never set must not reach a log
EARTH_M = 6371000
SCHEMA = """
CREATE TABLE IF NOT EXISTS trips (id INTEGER PRIMARY KEY, started REAL NOT NULL, ended REAL);
CREATE TABLE IF NOT EXISTS heard (
  trip INTEGER NOT NULL, kind TEXT NOT NULL, mac TEXT NOT NULL, name TEXT NOT NULL, auth INTEGER, ch INTEGER,
  first REAL NOT NULL, rssi INTEGER NOT NULL, t REAL NOT NULL, lat REAL NOT NULL, lon REAL NOT NULL, alt REAL, acc REAL,
  far_rssi INTEGER NOT NULL, far_t REAL NOT NULL, far_lat REAL NOT NULL, far_lon REAL NOT NULL, far_alt REAL, far_acc REAL,
  PRIMARY KEY (trip, kind, mac)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS track (trip INTEGER NOT NULL, t REAL NOT NULL, lat REAL NOT NULL, lon REAL NOT NULL);
CREATE INDEX IF NOT EXISTS track_trip ON track(trip);
"""


def frequency(ch):
    return 2484 if ch == 14 else 2407 + 5 * ch if 0 < ch < 14 else 5000 + 5 * ch if ch else ""


def one_line(text):
    return "".join(c for c in text if c.isprintable())


class Trips:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        Path(path).touch(mode=0o600, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=10, check_same_thread=False)        # always under the service's lock
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode = WAL")
        self.db.execute("PRAGMA secure_delete = ON")
        self.db.executescript(SCHEMA)

    def begin(self, t):
        with self.db:
            return self.db.execute("INSERT INTO trips (started) VALUES (?)", (t,)).lastrowid

    def end(self, trip, t):
        """Closes a trip. One that logged nothing goes away."""
        with self.db:
            if self.db.execute("SELECT 1 FROM heard WHERE trip = ? LIMIT 1", (trip,)).fetchone():
                self.db.execute("UPDATE trips SET ended = ? WHERE id = ?", (t, trip))
                return True
            self.db.execute("DELETE FROM track WHERE trip = ?", (trip,))
            self.db.execute("DELETE FROM trips WHERE id = ?", (trip,))
            return False

    def add(self, trip, rows, fix, t):
        """rows: (kind, mac, name, auth, channel, rssi), heard at fix. Returns how many were new."""
        place = t, fix["lat"], fix["lon"], fix["alt"], fix["accuracy"]
        new = 0
        with self.db:
            for kind, mac, name, auth, ch, rssi in rows:
                old = self.db.execute("SELECT rssi, far_rssi, name FROM heard WHERE trip=? AND kind=? AND mac=?", (trip, kind, mac)).fetchone()
                if old is None:
                    new += 1
                    self.db.execute("INSERT INTO heard VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                    (trip, kind, mac, name, auth, ch, t, rssi, *place, rssi, *place))
                    continue
                if name and name != old["name"]:
                    self.db.execute("UPDATE heard SET name=? WHERE trip=? AND kind=? AND mac=?", (name, trip, kind, mac))
                if rssi > old["rssi"]:
                    self.db.execute("UPDATE heard SET rssi=?, t=?, lat=?, lon=?, alt=?, acc=?, auth=?, ch=? WHERE trip=? AND kind=? AND mac=?",
                                    (rssi, *place, auth, ch, trip, kind, mac))
                elif rssi < old["far_rssi"]:
                    self.db.execute("UPDATE heard SET far_rssi=?, far_t=?, far_lat=?, far_lon=?, far_alt=?, far_acc=? WHERE trip=? AND kind=? AND mac=?",
                                    (rssi, *place, trip, kind, mac))
        return new

    def step(self, trip, t, lat, lon):
        with self.db:
            self.db.execute("INSERT INTO track VALUES (?,?,?,?)", (trip, t, lat, lon))

    def list(self):
        return [dict(r) for r in self.db.execute(
            "SELECT id, started, ended, (SELECT COUNT(*) FROM heard WHERE trip=id AND kind='WIFI') AS wifi, "
            "(SELECT COUNT(*) FROM heard WHERE trip=id AND kind='BLE') AS ble FROM trips ORDER BY id DESC")]

    def picture(self, trip, n=3000):
        """For a map: the way gone, and where each network was heard best, strongest first."""
        track = [[r["lat"], r["lon"]] for r in self.db.execute("SELECT lat, lon FROM track WHERE trip=? ORDER BY t", (trip,))]
        nets = [[r["lat"], r["lon"], one_line(r["name"]), r["auth"], r["rssi"], r["ch"]] for r in self.db.execute(
            "SELECT * FROM heard WHERE trip=? AND kind='WIFI' ORDER BY rssi DESC LIMIT ?", (trip, n))]
        return {"track": track[::max(len(track) // n, 1)], "networks": nets}

    def export(self, trip):
        """The trip as WigleWifi-1.6 text."""
        out = io.StringIO()
        w = csv.writer(out, lineterminator="\n")
        w.writerow(["WigleWifi-1.6", f"appRelease=WindRF {__version__}", "model=uConsole", "release=Linux", "device=uConsole", "display=1280x720",
                    "board=uConsole", "brand=ClockworkPi", "star=Sol", "body=3", "subBody=0"])
        w.writerow(COLUMNS)
        for r in self.db.execute("SELECT * FROM heard WHERE trip=? ORDER BY first", (trip,)):
            wifi = r["kind"] == "WIFI"
            mac = ":".join(r["mac"][i:i + 2] for i in range(0, 12, 2))
            auth = AUTH.get(r["auth"], "[ESS]") if wifi else "Misc [LE]"
            spots = [("rssi", "t", "lat", "lon", "alt", "acc")]
            if r["far_t"] != r["t"]:
                spots.append(tuple(f"far_{k}" for k in spots[0]))
            for rssi, t, lat, lon, alt, acc in spots:
                w.writerow([mac, one_line(r["name"]), auth, time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(r[t])), r["ch"] if wifi else 0,
                            frequency(r["ch"]) if wifi else "", r[rssi], f"{r[lat]:.7f}", f"{r[lon]:.7f}",
                            "" if r[alt] is None else round(r[alt], 1), "" if r[acc] is None else round(r[acc], 1), "", "", r["kind"]])
        return out.getvalue()

    def delete(self, trip):
        with self.db:
            for table in ("heard", "track"):
                self.db.execute(f"DELETE FROM {table} WHERE trip=?", (trip,))
            n = self.db.execute("DELETE FROM trips WHERE id=?", (trip,)).rowcount
        self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        return n > 0

    def close(self):
        self.db.close()
