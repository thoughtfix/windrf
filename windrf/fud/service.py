"""The background service. Owns the radios, keeps the history, and answers screens.

Screens talk to it over a Unix socket, one JSON object per line. api.py lists the commands and has a
client for them, API.md describes them.
"""
import json
import signal
import sys
import threading
import time
from pathlib import Path

from ..core.protocol import PROTO_VERSION, WINGMAN, parse
from ..core.recorder import Recorder
from ..core.sensor import MAC_FILE, Sensor
from ..core import CONFIG, DeviceError, unit
from .alarms import Alarms
from ..core.service import Client, serve, socket_path
from ..backpack.api import UNIT as BACKPACK
from ..core.geo import meters
from .api import API, COMMANDS, MAX_ROWS, RADIO, UNIT
from . import pack
from .detections import CATS, MAYBE, Ignore
from .guard import Guard
from .engine import Engine
from .history import KEEP_DAYS, PATH, History

SAVE_EVERY_S = 30
LOCATE_S = 2
PLACES = CONFIG / "fud-places"       # "on" keeps where detections were heard
BEST_M = 100                        # a GPS position less certain than this is not used


def gps_fix():
    """The GPS position now, or None. Only while windrf-gps runs: this never turns it on."""
    try:
        return Client.alive("windrf-gps") and Client("windrf-gps").ask("state")["fix"] or None
    except (DeviceError, KeyError, TypeError):
        return None


def private_places():
    from ..wardrive.service import private
    try:
        return private()
    except DeviceError:
        return []
RETRY_S = 5


class Service:
    """Listens with the sensor, the backpack or both. open_sensor returns None while no sensor is set up."""

    def __init__(self, open_sensor, setup=(), history=None, ignore=None, keep_days=KEEP_DAYS, path=None,
                 guard=None, record=None, recordings=None, follow=pack.follow,
                 locate=gps_fix, privacy=private_places, places_file=PLACES, alarms=None):
        self.open_sensor, self.setup, self.keep_days = open_sensor, list(setup), keep_days
        self.outbox, self.guard = [], guard or Guard(False)
        self.recordings = Path(recordings or PATH.parent)
        self.recorder = self.record_file = None
        if record:
            self.record(record)
        self.history, self.path = history or History(), path or socket_path(UNIT)
        self.engine = Engine(ignore if ignore is not None else Ignore(CONFIG / "ignore.txt"))
        self.alarms = alarms or Alarms()
        self.follow, self.backpack = follow, None      # what is known of the backpack: None without one
        self.lock, self.stopping = threading.Lock(), threading.Event()
        self.started, self.sensor_on, self.saved, self.pruned = time.time(), False, 0, 0
        self.locate, self.privacy, self.places_file, self.private = locate, privacy, Path(places_file), []
        self.places_on = self.places_file.exists() and self.places_file.read_text().strip() == "on"

    def record(self, path):
        """Starts saving the raw stream to path. None stops it."""
        if self.recorder:
            self.recorder.close()
            self.recorder = None
        if path:
            self.recorder = Recorder(path)
        self.record_file = str(path) if path else None

    # ------------------------------------------------------------ radio

    def listen(self):
        """Runs until stopped. A lost sensor is retried, not fatal."""
        told = None
        while not self.stopping.is_set():
            try:
                sensor = self.open_sensor()
                if sensor is None:
                    self.stopping.wait(RETRY_S)
                    continue
                with sensor as s:
                    told = None
                    with self.lock:
                        self.outbox = list(self.setup)
                    self.read(s)
            except DeviceError as e:
                if str(e) != told:                  # once, not every few seconds
                    told = str(e)
                    print(f"sensor: {e}", file=sys.stderr, flush=True)
                    with self.lock:
                        self.engine.errors = (self.engine.errors + [str(e)])[-5:]
                self.stopping.wait(RETRY_S)
            finally:
                with self.lock:
                    if self.sensor_on:
                        self.sensor_on = False
                        self.engine.sensor_gone()

    def read(self, sensor):
        heard = time.monotonic()
        while not self.stopping.is_set():
            with self.lock:
                send, self.outbox = self.outbox, []
            for cmd in send:
                sensor.send(cmd)
            line, t = sensor.readline(), time.time()
            ev = parse(line)
            with self.lock:
                if self.recorder and ev:
                    self.recorder.write(t, line.strip())
            if ev is None:
                if time.monotonic() - heard > 20:       # it reports status every 5 s
                    raise DeviceError("nothing from the sensor for 20 s")
                continue
            heard = time.monotonic()
            if ev.kind == "H" and (ev.fields[0] not in WINGMAN or int(ev.fields[2]) != PROTO_VERSION):
                raise DeviceError("Wingman on the sensor does not match. Run bin/windrf-flash wingman MAC")
            with self.lock:
                if not self.sensor_on:
                    self.sensor_on, self.engine.errors = True, []
                news = self.engine.feed(ev, t)
                if ev.kind == "S":
                    self.outbox += filter(None, [self.guard.command(self.engine)])
                self.save(self.engine.store.dets[h.key] for _, h in news)
                self.keep(t)

    def take_pack(self, rows):
        with self.lock:
            self.engine.store.alone = not self.sensor_on
            self.save(self.engine.store.dets[h.key] for t, hit in rows for _, h in self.engine.pack(t, hit))

    def tell_pack(self, what):
        """Comes every few seconds, also without a backpack. So it keeps house when the sensor does not."""
        with self.lock:
            self.backpack = what
            if not self.sensor_on:
                self.engine.tidy(time.time())
                self.keep(time.time())

    def save(self, dets):
        """To the history, without the backpack's guesses: every iPhone nearby, under a new address each quarter of an hour."""
        dets = [d for d in dets if d.hit.label != MAYBE]
        if dets:
            self.history.save(dets, self.shown)

    def shown(self, spots):
        """The places that may be kept and shown: none unless asked for, and never in a private place."""
        if not self.places_on:
            return []
        return [s for s in spots if not any(meters(s[1], s[2], lat, lon) < r for lat, lon, r in self.private)]

    def where(self):
        """Follows the GPS, so that detections get places and following is judged by distance."""
        n = 0
        while not self.stopping.is_set():
            if n % 30 == 0:
                self.private = self.privacy()      # now and then: the file may change
            n += 1
            fix = self.locate()
            good = fix and fix.get("accuracy") and fix["accuracy"] <= BEST_M
            with self.lock:
                self.engine.store.here = (round(fix["lat"], 5), round(fix["lon"], 5)) if good else None
            self.stopping.wait(LOCATE_S)

    def keep(self, t, everything=False):
        """Writes changes to the history now and then, not on every packet."""
        if self.engine.gone:
            self.save(self.engine.gone)
            self.engine.gone = []
        if self.engine.merged:
            self.history.drop(self.engine.merged)
            self.engine.merged = []
        if everything or t - self.saved > SAVE_EVERY_S:
            self.save(d for d in self.engine.store.dets.values() if d.last >= self.saved or not d.row)
            self.save_attacks()
            self.saved = t
        if t - self.pruned > 86400:
            self.history.prune(self.keep_days)
            self.pruned = t

    def save_attacks(self):
        if self.engine.attacks.changed:
            self.history.save_attacks(self.engine.attacks.changed)
            self.engine.attacks.changed = []

    # ------------------------------------------------------------ screens

    def answer(self, req):
        cmd = req.get("cmd")
        with self.lock:
            store = self.engine.store
            if cmd == "state":
                state = self.engine.to_state()
                for d in state["dets"]:
                    d["spots"] = self.shown(d["spots"])
                self.alarms.fresh()
                return {**state, "alarms": self.alarms.to_state(), "places_on": self.places_on, "api": API, "started": self.started, "backpack": self.backpack,
                        "connected": self.sensor_on or bool(self.backpack and self.backpack["connected"]), "sensor_on": self.sensor_on,
                        "guard": "auto" if self.guard.on else "off",
                        "recording": {"file": self.record_file, "bytes": self.recorder.bytes}
                        if self.recorder else None}
            if cmd == "alarms":
                try:
                    self.alarms.set(req.get("kinds"), req.get("snooze"))
                except (ValueError, TypeError) as e:
                    return {"error": str(e)}
                return {"ok": True, **self.alarms.to_state()}
            if cmd == "info":
                return {"api": API, "commands": COMMANDS, "radio": RADIO, "cats": CATS}
            if cmd == "history":
                n, cat = min(max(int(req.get("n", 50)), 1), MAX_ROWS), req.get("cat")
                if cat not in (None, *CATS):
                    return {"error": f"no such category: {cat!r}"}
                after = int(req.get("after", 0))
                rows = self.history.after(after, cat, n) if after else self.history.recent(n, cat, float(req.get("since", 0)))
                return {"rows": [{**dict(r), "spots": self.shown(json.loads(r["spots"]))} for r in rows]}
            if cmd == "attacks":
                self.save_attacks()
                return {"rows": self.history.attacks(min(max(int(req.get("n", 50)), 1), MAX_ROWS), req.get("alarms") is True)}
            if cmd == "ignored":
                return {"entries": store.ignore.entries()}
            if cmd == "unignore":
                return {"ok": store.ignore.remove(req.get("entry", ""))}
            if cmd == "record":
                if not isinstance(req.get("on"), bool):
                    return {"error": "record needs on: true or false"}
                if not req["on"]:
                    self.record(None)
                elif not self.recorder:
                    self.record(self.recordings / "record.wrf")
                return {"ok": True, "file": self.record_file}
            if cmd == "places":
                if not isinstance(req.get("on"), bool):
                    return {"error": "places needs on: true or false"}
                self.places_on = req["on"]
                self.places_file.parent.mkdir(parents=True, exist_ok=True)
                self.places_file.write_text("on\n" if req["on"] else "off\n")
                return {"ok": True}
            if cmd == "wipe":
                store.clear()
                self.engine.gone, self.engine.merged, self.engine.undo = [], [], {}
                self.engine.attacks.list, self.engine.attacks.changed = [], []
                self.history.wipe()
                return {"ok": True}
            if cmd == "radio":
                new = req.get("set")
                if new not in RADIO:
                    return {"error": f"not a radio setting: {new!r}"}
                if new.startswith("guard"):
                    self.guard.on = new == "guard auto"      # takes effect with the next status
                    return {"ok": True}
                # Kept, so a sensor that comes back gets it too.
                self.setup = [c for c in self.setup if c.split()[0] != new.split()[0]] + [new]
                self.outbox.append(new)
                return {"ok": True}
            d = store.dets.get(req.get("key"))
            if cmd not in ("ack", "ignore"):
                return {"error": f"unknown command {cmd!r}"}
            if d and cmd == "ack":
                d.acked = True
            elif d and not d.hit.can_ignore:
                return {"error": "that would hide every later attack. Acknowledge it instead"}
            elif d:
                store.ignore.add(d.hit)
                del store.dets[d.hit.key]
            return {"ok": d is not None}

    def run(self):
        server = serve(self.path, self.answer)
        helper = threading.Thread(target=self.follow, args=(self.stopping, self.take_pack, self.tell_pack))
        helper.start()
        locating = threading.Thread(target=self.where)
        locating.start()
        try:
            self.listen()
        finally:
            self.stopping.set()
            helper.join()
            locating.join()
            server.end()
            with self.lock:
                self.keep(time.time(), everything=True)
                self.history.close()
                self.record(None)


# ---------------------------------------------------------------- commands


def radio_setup(args):
    """The commands that put the sensor in the state these options ask for."""
    return f"antenna {args.antenna}", f"band {args.band}", "scan active" if args.active else "scan passive"


def run(args):
    if Client.alive(UNIT):
        raise DeviceError("the service is already running")
    s = Service(lambda: Sensor(args.port, args.keep_power, backlog=True) if args.port or MAC_FILE.exists() else None, radio_setup(args),
                keep_days=args.keep_days, guard=Guard(not args.no_guard), record=args.record)
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: s.stopping.set())
    print("listening", flush=True)
    s.run()
    print("stopped", flush=True)
    return 0


def command(args):
    exe = Path(__file__).resolve().parents[2] / "bin/windrf-fud"
    cmd = [exe, "run", "--band", args.band, "--antenna", args.antenna, "--keep-days", args.keep_days]
    cmd += ["--active"] * args.active + ["--no-guard"] * args.no_guard + ["--keep-power"] * args.keep_power
    return cmd + (["--port", args.port] if args.port else [])


def start(args):
    if not (args.port or MAC_FILE.exists() or Client.alive(BACKPACK)):
        raise DeviceError("nothing to listen with. Start windrf-backpack first, or set up an ESP32-C5")
    once = ["--record", Path(args.record).resolve()] if args.record else []
    return unit.start_unit(UNIT, "WindRF detector", command(args), once, "no sensor and no backpack yet")


def stop(args):
    return unit.stop_unit(UNIT)
