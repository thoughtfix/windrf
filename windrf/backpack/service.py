"""The background service. Owns the link to the board, and answers screens and windrf-fud."""
import signal
import sys
import threading
import time
from collections import deque
from pathlib import Path

from ..core import DeviceError, boards, node, unit
from ..core.service import Client, serve, socket_path
from .api import API, COMMANDS, RADIO, UNIT
from .link import BANDS, PROTOCOL, Link, country, preferred

RETRY_S = 5
KEEP_S = 60                 # detections stay this long for whoever asks
LIVE_S = 3                  # a waterfall ends this long after the last screen asked for it
ROWS = 300
SCAN_S = 10                 # companion mode ends this long after the last request for networks
NETWORKS = 3000             # rows kept for whoever asks: a minute and more, downtown
PLACE_S = 3                 # a position is good for what was heard this near to it
HELLO_S, AGAIN_S = 10, 5    # how often a companion hears from us, and is asked to start
READINGS = {"F": "wifi", "J": "busy24", "G": "sub433"}


class Service:
    def __init__(self, open_link=Link, path=None, choice=preferred, where=country):
        self.open_link, self.path, self.choice = open_link, path or socket_path(UNIT), choice
        self.where = where
        self.lock, self.stopping, self.started = threading.Lock(), threading.Event(), time.time()
        self.n = 0                                  # counts detections and waterfall rows alike
        self.heard, self.rows = {}, deque(maxlen=ROWS)
        self.want, self.wanted, self.sent = None, 0, ""
        self.found, self.scan_until = deque(maxlen=NETWORKS), 0
        self.error = "starting"
        self.forget()

    def forget(self):
        self.board, self.status, self.readings = None, {}, {}
        self.mac = ""
        self.gps, self.fixes = None, deque(maxlen=30)
        self.scanning, self.scan_problem, self.told_at, self.asked_at = False, "", 0, 0
        self.sent = ""              # unknown: the board may still run a waterfall from before a crash

    # ------------------------------------------------------------ the board

    def run(self):
        server = serve(self.path, self.answer)
        try:
            while not self.stopping.is_set():
                try:
                    with self.open_link() as link:
                        self.read(link)
                except DeviceError as e:
                    with self.lock:
                        if self.error != str(e):    # once, not every 5 seconds
                            print(f"backpack: {e}", file=sys.stderr, flush=True)
                        self.error = str(e)
                        self.forget()
                    self.stopping.wait(RETRY_S)
        finally:
            server.end()

    def read(self, link):
        with self.lock:
            self.mac = link.mac
        while not self.stopping.is_set():
            msg = link.read()
            with self.lock:
                if msg:
                    self.take(*msg, time.time())
                send, lines = self.steer(time.monotonic()), self.steer_companion(time.monotonic())
                moved = msg and msg[0] == "S" and self.choice() not in (None, link.mac, *link.passed)
            if send:
                link.send(send)
            for line in lines:
                link.tell(line)
            if moved:
                raise DeviceError("changing to another board")

    def take(self, kind, f, t):
        if kind == "H":
            if f["protocol"] != PROTOCOL:
                raise DeviceError(f"the board speaks link protocol {f['protocol']}, WindRF speaks {PROTOCOL}")
            if not self.board:
                print(f"connected to FUD {f['firmware']} on {boards.title(f)}", flush=True)
            self.board, self.error = f, None
        elif kind == "S":
            if self.status and f["uptime"] < self.status["uptime"]:
                self.sent = ""                      # it restarted, and forgot the waterfall
            self.status = f
            self.heard = {k: d for k, d in self.heard.items() if t - d["t"] < KEEP_S}
        elif kind == "D":
            self.n += 1
            self.heard[f["key"], f["label"]] = {"n": self.n, "t": t, **f}
        elif kind == "W":
            self.n += 1
            self.rows.append({"n": self.n, **f})
        elif kind == "P":
            self.gps = {"t": t, **f}
            if f["fix"]:
                self.fixes.append((t, f["fix"]))
        elif kind in ("@W", "@B"):
            self.n += 1
            heard, wifi = t - f["age"], kind == "@W"
            self.found.append({"n": self.n, "t": heard, "kind": "WIFI" if wifi else "BLE", "mac": f["mac"], "name": f["name"],
                               "auth": f["auth"] if wifi else None, "ch": f["ch"] if wifi else 0, "rssi": f["rssi"], "place": self.place(heard)})
        elif kind == "@S":
            self.scanning = f["state"] == "run"
        elif kind == "@A" and f["command"] in ("PLAN", "START"):
            if f["ok"]:
                self.scan_problem = ""
            elif f["detail"] == "country":
                self.where = lambda: "01"           # not one it knows: the channels that are fine everywhere
                self.asked_at = 0
            else:
                self.scan_problem = "someone is using the board by hand" if f["detail"] == "busy" else f"the board refused: {f['detail']}"
        elif kind in READINGS:
            self.readings[READINGS[kind]] = {"t": t, **f}

    def steer(self, now):
        """What to send so that the board shows the waterfall someone is watching, and only then."""
        if self.want and now - self.wanted > LIVE_S:
            self.want = None
        if not self.board or self.want == self.sent:
            return None
        self.sent = self.want
        self.rows.clear()
        return f"wf {self.want or 'off'}"

    def place(self, t):
        """Where the board's own GPS said it was at that time, or None."""
        near = min(self.fixes, key=lambda x: abs(x[0] - t), default=None)
        return near[1] if near and abs(near[0] - t) <= PLACE_S else None

    def steer_companion(self, now):
        """What to say so that the board scans for the computer while someone asks for networks, and only then."""
        if not self.board or "companion" not in self.board["abilities"]:
            return []
        if now > self.scan_until:
            if not self.told_at:
                return []
            self.told_at, self.scanning, self.scan_problem = 0, False, ""
            return [node.command("STOP")]
        out = []
        if not self.scanning and now - self.asked_at > AGAIN_S:
            self.asked_at = self.told_at = now
            out = [node.plan(1, self.where()), node.command("START")]
        elif now - self.told_at > HELLO_S:
            self.told_at = now
            out = [node.command("HELLO", 1)]
        return out

    # ------------------------------------------------------------ whoever asks

    def answer(self, req):
        cmd = req.get("cmd")
        after = int(req.get("after", 0))
        with self.lock:
            if cmd == "info":
                return {"api": API, "commands": COMMANDS}
            if cmd == "state":
                return {"api": API, "started": self.started, "connected": self.board is not None, "problem": self.error or "",
                        "board": self.board or {}, "mac": self.mac, "status": self.status, "readings": self.readings, "waterfall": self.want,
                        "gps": self.gps, "scanning": self.scanning}
            if cmd == "heard":
                return {"n": self.n, "connected": self.board is not None, "board": (self.board or {}).get("board", ""),
                        "rows": sorted((d for d in self.heard.values() if d["n"] > after), key=lambda d: d["n"])}
            if cmd == "networks":
                if not self.board:
                    return {"error": self.error or "no board"}
                if "companion" not in self.board["abilities"]:
                    return {"error": "this board cannot scan for a computer: it needs FUD-Firmware 0.80b or later"}
                self.scan_until = time.monotonic() + SCAN_S
                return {"n": self.n, "scanning": self.scanning, "problem": self.scan_problem, "gps": self.gps,
                        "rows": [r for r in self.found if r["n"] > after]}
            if cmd == "waterfall":
                band = req.get("band")
                if band not in BANDS:
                    return {"error": f"no such band: {band!r}"}
                if not self.board:
                    return {"error": self.error or ""}
                if not self.board[RADIO[band]]:
                    return {"error": "this board has no radio for that band"}
                self.want, self.wanted = band, time.monotonic()
                return {"rows": [r for r in self.rows if r["band"] == band and r["n"] > after]}
        return {"error": f"unknown command {cmd!r}"}


# ---------------------------------------------------------------- commands


def run(args):
    if Client.alive(UNIT):
        raise DeviceError("the service is already running")
    s = Service()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: s.stopping.set())
    s.run()
    return 0


def start(args):
    return unit.start_unit(UNIT, "WindRF backpack", [Path(__file__).resolve().parents[2] / "bin/windrf-backpack", "run"],
                           missing="no backpack yet")


def stop(args):
    return unit.stop_unit(UNIT)
