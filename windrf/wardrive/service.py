"""The background service. Puts what a radio hears together with where we are.

Two ways. The sensor: windrf-fud hears, and only listens. Or the backpack: a FUD-Firmware board in companion mode,
which TRANSMITS probe requests. That one is used only when asked for (--backpack). Its own GPS says where, if it has
one, else windrf-gps.
"""
import os
import signal
import threading
import time
from collections import deque
from pathlib import Path

from ..core import CONFIG, DeviceError
from ..core.service import Client, serve, socket_path
from .home import skip
from .trips import SANE, Trips, meters

UNIT, API = "windrf-wardrive", 1
DATA = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "windrf"
PLACES = CONFIG / "private-places"
ASK_S, RETRY_S = 1, 3
STEP_M = 10                 # the track gets a point this often
PLACE_S = 3                 # a position is good for what was heard this near to it
WORST_M = 100               # a position less certain than this is not worth logging


def private(path=PLACES):
    """[(latitude, longitude, meters)] where nothing is logged, one per line in a file."""
    out = []
    if path.exists():
        for n, line in enumerate(path.read_text().splitlines(), 1):
            line = line.partition("#")[0].replace(",", " ").split()
            if line:
                try:
                    lat, lon, radius = (float(x) for x in line[:3])
                except ValueError:
                    # Never guess: logging your home by mistake is what this file is there to prevent.
                    raise DeviceError(f"cannot read line {n} of {path}. Write LATITUDE LONGITUDE METERS") from None
                out.append((lat, lon, radius))
    return out


def source(ask=None):
    """What a trip would use now: "sensor", "backpack", or None. The sensor goes first: it only listens."""
    ask = ask or Asker()
    for name, what, good in (("windrf-fud", "sensor", lambda s: s["sensor_on"]),
                             ("windrf-backpack", "backpack", lambda s: "companion" in s["board"].get("abilities", ()))):
        try:
            if good(ask(name)):
                return what
        except (DeviceError, KeyError):
            pass
    return None


def on_air(ask=None):
    """Whether the trip under way makes a board transmit, or one started now would."""
    ask = ask or Asker()
    try:
        return ask(UNIT)["transmits"]
    except (DeviceError, KeyError):
        return source(ask) == "backpack"


class Service:
    def __init__(self, ask=None, trips=None, places=None, path=None, exports=None, skipped=None, backpack=False):
        self.ask = ask or Asker()
        self.trips = trips or Trips(DATA / "wardrive.db")
        self.places = private() if places is None else places
        self.skip_macs, self.skip_names = skip() if skipped is None else skipped
        self.path, self.exports = path or socket_path(UNIT), Path(exports or DATA / "wigle")
        self.lock, self.stopping, self.started = threading.Lock(), threading.Event(), time.time()
        self.trip, self.problem, self.counts = None, "starting", {"WIFI": 0, "BLE": 0}
        self.at, self.distance = None, 0
        self.scans, self.known, self.ble_at = None, set(), 0
        self.backpack, self.after, self.fixes = backpack, 0, deque(maxlen=30)

    def look(self, fud, gps, now):
        """One round. fud and gps are the states of those services."""
        fix = gps["fix"]
        if not fud["sensor_on"]:
            return "needs the ESP32-C5, which is not connected"
        if not gps["connected"]:
            return gps["problem"] or "no GPS"
        wifi = [("WIFI", mac, bytes.fromhex(name).decode("utf-8", "replace"), auth, ch, rssi) for mac, ch, rssi, auth, name in fud["networks"]]
        ble = [("BLE", mac, name, None, 0, rssi) for mac, at, rssi, name in fud["ble"] if at > self.ble_at]
        # The network list is old news until the next scan, apart from networks that just appeared.
        if fud["scans"] == self.scans:
            wifi = [r for r in wifi if r[1] not in self.known]
        self.known = {mac for mac, *_ in fud["networks"]}
        wifi = [r for r in wifi if r[1] not in self.skip_macs and r[2].strip("\0 ") not in self.skip_names]
        first, self.scans, self.ble_at = self.scans is None, fud["scans"], max([at for _, at, _, _ in fud["ble"]] + [self.ble_at])
        if first:
            return "listening"                  # what came before has no place
        return self.log(fix, wifi, ble, now)

    def look_pack(self, pack, gps, now):
        """One round with the backpack. Each row says when it was heard, and where if the board has a GPS."""
        if gps and gps["fix"]:
            self.fixes.append((now, gps["fix"]))
        rows, last = [r for r in pack["rows"] if r["n"] > self.after and r["t"] >= self.started], self.after
        self.after = pack["n"]
        if pack["n"] < last:                    # that service started over
            return "listening"
        here = (pack["gps"] or {}).get("fix") if pack["gps"] and now - pack["gps"]["t"] <= PLACE_S else None
        here = here or (gps and gps["fix"])
        at = {}                                 # by place, in the order heard
        for r in sorted(rows, key=lambda r: r["t"]):
            fix = r["place"] or self.near(r["t"])
            if fix and r["mac"] not in self.skip_macs and r["name"].strip() not in (self.skip_names if r["kind"] == "WIFI" else ()):
                at.setdefault((fix["lat"], fix["lon"], fix["time"]), (fix, []))[1].append(r)
        for fix, heard in at.values():
            wifi, ble = ([(k, r["mac"], r["name"], r["auth"], r["ch"], r["rssi"]) for r in heard if r["kind"] == k] for k in ("WIFI", "BLE"))
            self.log(fix, wifi, ble, now, track=False)      # it may be a few seconds old: the track only goes forward
        return self.log(here, [], [], now) or pack["problem"] or ("" if pack["scanning"] else "the board is starting to scan")

    def near(self, t):
        """Where windrf-gps said we were at that time, or None."""
        best = min(self.fixes, key=lambda x: abs(x[0] - t), default=None)
        return best[1] if best and abs(best[0] - t) <= PLACE_S else None

    def log(self, fix, wifi, ble, now, track=True):
        """Logs what was heard at fix. Returns why not, or ""."""
        if not fix:
            return "waiting for a GPS position"
        t = fix["time"] or now
        if t < SANE:
            return "waiting for the time"
        if fix["accuracy"] and fix["accuracy"] > WORST_M:
            return f"the GPS position is too rough, {fix['accuracy']:.0f} m"
        if any(meters(fix["lat"], fix["lon"], lat, lon) < r for lat, lon, r in self.places):
            self.at = None
            return "in a private place, nothing is logged"
        if self.trip is None:
            self.trip = self.trips.begin(t)
        step = 0 if not track else meters(*self.at, fix["lat"], fix["lon"]) if self.at else None
        if step is None or step >= STEP_M:
            self.distance += step or 0
            self.at = fix["lat"], fix["lon"]
            self.trips.step(self.trip, t, *self.at)
        for rows, kind in ((wifi, "WIFI"), (ble, "BLE")):
            self.counts[kind] += self.trips.add(self.trip, rows, fix, t)
        return ""

    def run(self):
        server = serve(self.path, self.answer)
        guarded = None
        try:
            while not self.stopping.is_set():
                try:
                    if self.backpack:
                        pack = self.ask("windrf-backpack", "networks", after=self.after)
                        try:
                            gps = self.ask("windrf-gps")
                        except DeviceError:
                            gps = None                      # the board may have its own
                        with self.lock:
                            self.problem = self.look_pack(pack, gps, time.time())
                        self.stopping.wait(ASK_S)
                        continue
                    fud, gps = self.ask("windrf-fud"), self.ask("windrf-gps")
                    if guarded is None and fud["sensor_on"]:
                        guarded = fud["guard"] == "auto"
                        if guarded:                         # moving about, every channel counts the same
                            self.ask("windrf-fud", "radio", set="guard off")
                    with self.lock:
                        self.problem = self.look(fud, gps, time.time())
                    self.stopping.wait(ASK_S)
                except DeviceError as e:
                    with self.lock:
                        self.problem = str(e)
                    self.stopping.wait(RETRY_S)
        finally:
            server.end()
            if guarded:
                try:
                    self.ask("windrf-fud", "radio", set="guard auto")
                except DeviceError:
                    pass
            with self.lock:
                if self.trip is not None:
                    self.trips.end(self.trip, time.time())
                self.trips.close()

    def answer(self, req):
        cmd = req.get("cmd")
        with self.lock:
            if cmd == "state":
                return {"api": API, "started": self.started, "connected": True, "logging": self.trip is not None and not self.problem,
                        "problem": self.problem, "trip": self.trip, "wifi": self.counts["WIFI"], "ble": self.counts["BLE"],
                        "meters": round(self.distance), "at": self.at, "transmits": self.backpack}
            return answer_trips(self.trips, self.exports, req, self.trip)


def answer_trips(trips, exports, req, current=None):
    """What can be asked about trips. Also works without the service running."""
    cmd, trip = req.get("cmd"), req.get("trip")
    if cmd == "trips":
        return {"trips": trips.list()}
    if cmd in ("trip", "export", "delete"):
        if not isinstance(trip, int) or trip not in [r["id"] for r in trips.list()]:
            return {"error": "no such trip"}
        if cmd == "trip":
            return trips.picture(trip)
        if cmd == "delete":
            if trip == current:
                return {"error": "that trip is still going. Stop wardriving first"}
            return {"ok": trips.delete(trip)}
        started = next(r["started"] for r in trips.list() if r["id"] == trip)
        exports.mkdir(parents=True, exist_ok=True, mode=0o700)
        file = exports / time.strftime("windrf-%Y%m%d-%H%M%S.wigle.csv", time.gmtime(started))
        file.touch(mode=0o600)
        file.write_text(trips.export(trip))
        return {"file": str(file)}
    return {"error": f"unknown command {cmd!r}"}


class Asker:
    """Keeps a connection to each service, and makes a new one after a failure."""

    def __init__(self):
        self.clients = {}

    def __call__(self, name, cmd="state", **more):
        c = self.clients.pop(name, None) or Client(name)
        try:
            out = c.ask(cmd, **more)
        except BaseException:
            c.close()
            raise
        self.clients[name] = c
        return out


def run(args):
    if Client.alive(UNIT):
        raise DeviceError("the service is already running")
    s = Service(backpack=args.backpack)
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: s.stopping.set())
    s.run()
    return 0
