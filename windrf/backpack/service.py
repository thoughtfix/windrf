"""The background service. Owns the link to the board, and answers screens and windrf-fud."""
import signal
import sys
import threading
import time
from collections import deque
from pathlib import Path

from ..core import DeviceError, unit
from ..core.service import Client, serve, socket_path
from .api import API, COMMANDS, RADIO, UNIT
from .link import BANDS, PROTOCOL, Link, chosen

RETRY_S = 5
KEEP_S = 60                 # detections stay this long for whoever asks
LIVE_S = 3                  # a waterfall ends this long after the last screen asked for it
ROWS = 300
READINGS = {"F": "wifi", "J": "busy24", "G": "sub433"}


class Service:
    def __init__(self, open_link=Link, path=None, choice=chosen):
        self.open_link, self.path, self.choice = open_link, path or socket_path(UNIT), choice
        self.lock, self.stopping, self.started = threading.Lock(), threading.Event(), time.time()
        self.n = 0                                  # counts detections and waterfall rows alike
        self.heard, self.rows = {}, deque(maxlen=ROWS)
        self.want, self.wanted, self.sent = None, 0, ""
        self.error = "starting"
        self.forget()

    def forget(self):
        self.board, self.status, self.readings = None, {}, {}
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
        while not self.stopping.is_set():
            msg = link.read()
            with self.lock:
                if msg:
                    self.take(*msg, time.time())
                send = self.steer(time.monotonic())
                moved = msg and msg[0] == "S" and self.choice() != link.mac
            if send:
                link.send(send)
            if moved:
                raise DeviceError("changing to another board")

    def take(self, kind, f, t):
        if kind == "H":
            if f["protocol"] != PROTOCOL:
                raise DeviceError(f"the board speaks link protocol {f['protocol']}, WindRF speaks {PROTOCOL}")
            if not self.board:
                print(f"connected to FUD {f['firmware']} on {f['board']}", flush=True)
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

    # ------------------------------------------------------------ whoever asks

    def answer(self, req):
        cmd = req.get("cmd")
        after = int(req.get("after", 0))
        with self.lock:
            if cmd == "info":
                return {"api": API, "commands": COMMANDS}
            if cmd == "state":
                return {"api": API, "started": self.started, "connected": self.board is not None, "problem": self.error or "",
                        "board": self.board or {}, "status": self.status, "readings": self.readings, "waterfall": self.want}
            if cmd == "heard":
                return {"n": self.n, "connected": self.board is not None, "board": (self.board or {}).get("board", ""),
                        "rows": sorted((d for d in self.heard.values() if d["n"] > after), key=lambda d: d["n"])}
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
    if not chosen():
        raise DeviceError("choose a board first: windrf-backpack use")
    return unit.start_unit(UNIT, "WindRF backpack", [Path(__file__).resolve().parents[2] / "bin/windrf-backpack", "run"],
                           missing="no backpack yet")


def stop(args):
    return unit.stop_unit(UNIT)
