"""The background service. Powers the GPS and follows gpsd, which lets other programs listen too."""
import calendar
import json
import math
import signal
import socket
import threading
import time

from ..core import DeviceError
from ..core.power import Rails
from ..core.service import Client, serve, socket_path

UNIT, API = "windrf-gps", 1
GPSD = ("127.0.0.1", 2947)
RETRY_S, SILENT_S, FRESH_S = 5, 20, 5
SYSTEMS = {"GA": 300, "GB": 400, "BD": 400}     # gpsd's numbers for Galileo and BeiDou start here
METERS_PER_HDOP = 5             # a usual rule of thumb, for a receiver that gives no estimate of its own


def epoch(text):
    """Seconds since 1970 for gpsd's 2026-12-20T17:00:00.000Z, or None."""
    try:
        return calendar.timegm(time.strptime(text[:19], "%Y-%m-%dT%H:%M:%S"))
    except (TypeError, ValueError):
        return None


def number(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def satellites(line):
    """(system and signal, message number, how many, satellites) of one of the receiver's own GSV lines, or None."""
    f = line.split("*")[0].split(",")
    if len(f) < 4 or f[0][:1] != "$" or f[0][3:] != "GSV":
        return None
    try:
        rest, sats = f[4:], []
        for i in range(0, len(rest) - 3, 4):
            if rest[i]:
                n, el, az, snr = (int(x) if x else None for x in rest[i:i + 4])
                sats.append({"id": n + SYSTEMS.get(f[0][1:3], 0) * (n < 100), "snr": snr, "used": False, "az": az, "el": el})
        signal_id = rest[-1] if len(rest) % 4 == 1 else ""
        return (f[0][1:3], signal_id), int(f[2]), int(f[1]), sats
    except ValueError:
        return None


class Service:
    def __init__(self, connect=None, path=None):
        self.connect = connect or (lambda: socket.create_connection(GPSD, 5))
        self.path = path or socket_path(UNIT)
        self.stopping, self.lock, self.started = threading.Event(), threading.Lock(), time.time()
        self.connected, self.problem, self.heard = False, "starting", 0
        self.fix, self.sats, self.hdop = None, [], None
        self.part, self.own = {}, {}        # the receiver's own lists, by system: unfinished, and whole with the time

    def take(self, m, now):
        """One gpsd report."""
        kind = m.get("class")
        if kind == "TPV":
            lat, lon, mode = number(m.get("lat")), number(m.get("lon")), m.get("mode", 0)
            self.heard = now
            if mode >= 2 and lat is not None and lon is not None and (abs(lat) > 1e-6 or abs(lon) > 1e-6):
                errors = [e for e in (number(m.get("eph")), number(m.get("epx")), number(m.get("epy"))) if e is not None]
                accuracy = max(errors) if errors else self.hdop and max(self.hdop * METERS_PER_HDOP, 2.5)
                self.fix = {"t": now, "time": epoch(m.get("time")), "lat": lat, "lon": lon, "mode": mode,
                            "alt": number(m.get("altMSL", m.get("alt"))) if mode >= 3 else None,
                            "speed": number(m.get("speed")), "track": number(m.get("track")), "accuracy": accuracy}
        elif kind == "SKY":
            self.hdop = number(m.get("hdop")) or self.hdop
            if isinstance(m.get("satellites"), list):       # some reports hold only the errors
                self.sats = [{"id": s.get("PRN"), "snr": number(s.get("ss")), "used": bool(s.get("used")),
                              "az": number(s.get("az")), "el": number(s.get("el"))} for s in m["satellites"]]
            self.heard = now

    def take_line(self, line, now):
        """One line from the receiver itself. It names satellites that gpsd leaves out until it knows where in the sky they are."""
        got = satellites(line)
        if not got:
            return
        system, n, total, sats = got
        self.part[system] = sats if n == 1 else self.part.get(system, []) + sats
        if n == total:
            self.own[system] = now, self.part.pop(system)

    def in_view(self, now):
        """gpsd's satellites, which say what is used, and the receiver's own that are not among them."""
        out = {s["id"]: s for s in self.sats}
        known = set(out)
        for at, sats in self.own.values():
            for s in sats:
                if now - at < FRESH_S and s["id"] not in known and (s["snr"] or 0) >= (out.get(s["id"], s)["snr"] or 0):
                    out[s["id"]] = s
        return list(out.values())

    def run(self):
        server = serve(self.path, self.answer)
        try:
            while not self.stopping.is_set():
                try:
                    with self.connect() as s:
                        self.read(s)
                except (OSError, DeviceError) as e:
                    with self.lock:
                        self.connected, self.problem = False, f"no GPS: {e}"
                    self.stopping.wait(RETRY_S)
        finally:
            server.end()

    def read(self, s):
        s.settimeout(1)
        s.sendall(b'?WATCH={"enable":true,"json":true,"nmea":true};\n')
        buf, heard = b"", time.monotonic()
        while not self.stopping.is_set():
            try:
                data = s.recv(65536)
                if not data:
                    raise DeviceError("gpsd stopped")
            except TimeoutError:
                data = b""
            *lines, buf = (buf + data).split(b"\n")
            for line in lines:
                if line.startswith(b"$"):
                    with self.lock:
                        self.take_line(line.decode("latin-1"), time.time())
                    continue
                try:
                    m = json.loads(line)
                except ValueError:
                    continue
                with self.lock:
                    before = self.heard
                    if isinstance(m, dict):
                        self.take(m, time.time())
                    if self.heard != before:
                        heard, self.connected, self.problem = time.monotonic(), True, ""
            if time.monotonic() - heard > SILENT_S:
                raise DeviceError("the receiver says nothing")

    def answer(self, req):
        if req.get("cmd") != "state":
            return {"error": f"unknown command {req.get('cmd')!r}"}
        with self.lock:
            fix = self.fix if self.fix and time.time() - self.fix["t"] < FRESH_S else None
            return {"api": API, "started": self.started, "connected": self.connected, "problem": self.problem, "fix": fix,
                    "last": self.fix, "sats": self.in_view(time.time()), "used": sum(s["used"] for s in self.sats)}


def run(args):
    if Client.alive(UNIT):
        raise DeviceError("the service is already running")
    s = Service()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: s.stopping.set())
    with Rails("GPS"):
        s.run()
    return 0
