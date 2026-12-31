"""An ESP32 board running esp32-c5-companion, as WindRF's sensor. Only the talking, no I/O: sensor.py has the port.

The board speaks the node protocol (node.py). This turns what it says into WindRF's own records (records.md), which the
detector, the recordings and the radio test read. The whole adverts, attack frames and channel counts come only after
asking with #RAW: companion/README.md says which firmware has it.
"""
from . import DeviceError, node
from .protocol import PROTO_VERSION, checksum

LISTEN, NAMES = "scan passive", "scan active"
DEFAULTS = {"band": "band 2", "scan": LISTEN, "guard": "guard off"}
VISITS = 4                  # listening visits after each Wi-Fi scan: about a third of the time
ADVERTS, FRAMES, PASSIVE = 1, 2, 4
LIST_S, FORGET_S = 30, 90   # the whole list of networks, and how long one is kept unheard
ASK_S, ALIVE_S = 2, 10      # until it answers, and so that it goes on
BANDS = {"2": (0, 1), "5": (1, 0), "all": (0, 0)}       # 0 is every channel the country allows, 1 is none
EVENTS = {3: 0, 1: 1, 2: 2, 0: 3, 6: 4}                 # the node's flags as Bluetooth's own advert types


def record(*fields):
    body = ",".join(str(f) for f in fields)
    return f"${body}*{checksum(body):02x}\n"


class Companion:
    def __init__(self, country="01"):
        self.country, self.settings, self.out = country, dict(DEFAULTS), []
        self.hello = None           # what the board said of itself
        self.raw = None             # whether it takes #RAW: None until it answered
        self.running = self.started = False      # it scans, and we asked it to
        self.waiting = {}           # command: settings to confirm when the board takes it
        self.asked = self.listed = float("-inf")
        self.nets, self.frame = {}, (None, b"")
        self.lowest, self.version = None, 0

    # ------------------------------------------------------------ to the board

    def command(self, cmd, now=0.0):
        """A setting or a question, as records.md lists them. Returns the records that answer at once."""
        word = cmd.split()[0]
        if word in self.settings:
            self.settings[word] = cmd
            if self.started:
                self.set_up("PLAN" if word == "band" else "RAW", cmd)
            return []
        if word == "list":
            return self.list(now) + [record("K", cmd)]
        if word == "clear":
            self.nets = {}
            return [record("K", cmd)]
        return []

    def set_up(self, what, *confirm):
        self.waiting.setdefault(what, []).extend(confirm)
        if what == "PLAN":
            self.version += 1
            self.out.append(node.command("PLAN", self.version, self.country, *BANDS[self.settings["band"].split()[1]], 30, 80, 110, 1))
        else:
            guard = self.settings["guard"].split()[1]
            mask = ADVERTS + FRAMES + (PASSIVE if self.settings["scan"] == LISTEN else 0)
            self.out.append(node.command("RAW", mask, VISITS, 0 if guard == "off" else guard))

    def start(self):
        self.started, self.running, self.waiting, self.raw = True, False, {}, None
        self.nets, self.frame = {}, (None, b"")
        self.set_up("PLAN", self.settings["band"])
        self.set_up("RAW", self.settings["scan"], self.settings["guard"])

    def tick(self, now):
        """Asks who is there, and later says that somebody still listens. Returns the records that are due."""
        if now - self.asked >= (ALIVE_S if self.hello else ASK_S):
            self.asked = now
            self.out.append(node.command("HELLO", 1))
        if not self.running:
            return []
        return self.list(now) if now - self.listed >= LIST_S else []

    # ------------------------------------------------------------ from the board

    def take(self, line, now):
        """The records one line of the board makes."""
        said = node.parse(line)
        if not said:
            return []
        kind, f = said
        if kind == "H":
            return self.greeted(f)
        if kind == "A":
            return self.answered(f, now)
        if not self.running:                # from before we asked
            return []
        return getattr(self, f"take_{kind}", lambda f, now: [])(f, now)

    def greeted(self, f):
        if f["board"].startswith("fud"):
            raise DeviceError("that board runs FUD-Firmware: make it the backpack, with windrf-backpack use")
        new, self.hello = self.hello is None, f
        if not new and not (self.running and f["state"] == "idle"):
            return []
        self.start()                        # the first time, or it restarted and forgot
        return [record("H", "companion", f["firmware"], PROTO_VERSION, "", "", f["board"])]

    def answered(self, f, now):
        cmd = f["command"]
        if cmd == "PLAN" and not f["ok"]:
            if f["detail"] != "country" or self.country == "01":
                raise DeviceError(f"the sensor refused the channels: {f['detail']}")
            self.country = "01"             # not one it knows: the channels that are fine everywhere
            self.set_up("PLAN")
            return []
        out = [record("K", c) for c in self.waiting.pop(cmd, [])] if f["ok"] else []
        if cmd == "RAW":
            self.raw = f["ok"]
            if not f["ok"]:
                if self.settings["scan"] == LISTEN:     # without it, scanning would transmit unasked
                    raise DeviceError("the sensor's firmware cannot only listen. Run bin/windrf-flash companion MAC")
                out = [record("E", "this firmware tells no attacks and only the names and makers of Bluetooth devices: run bin/windrf-flash companion MAC", 0)]
            if not self.running:
                self.out.append(node.command("START"))
        elif cmd == "START":
            if not f["ok"]:
                raise DeviceError(f"the sensor did not start: {f['detail']}")
            self.running, self.listed = True, now - LIST_S + 5      # the first list after one sweep or so
        return out

    def take_W(self, f, now):
        what, old = (f["ch"], f["auth"], f["ssid"]), self.nets.get(f["mac"])
        self.nets[f["mac"]] = (what, f["rssi"], now)
        if old and old[0] == what:
            return []
        return [self.network(f["mac"], 2 if old else 1)]

    def network(self, mac, why):
        (ch, auth, ssid), rssi, _ = self.nets[mac]
        return record("A", mac, ch, rssi, auth, why, ssid.hex())

    def list(self, now):
        self.listed = now
        self.nets = {m: n for m, n in self.nets.items() if now - n[2] < FORGET_S}
        return [self.network(m, 0) for m in self.nets] + [record("N", "0" * 12, 0, 0, len(self.nets), 0, "")]

    def take_B(self, f, now):
        """Only for firmware without #RAW: the name and the maker, put back into an advert."""
        if self.raw:
            return []
        name, maker = f["raw"][:29], bytes.fromhex(f["maker"])[::-1]
        data = (bytes([len(name) + 1, 9]) + name if name else b"") + (b"\x03\xff" + maker if maker else b"")
        return [record("B", f["mac"], 0, f["rssi"], f["type"], EVENTS.get(f["flags"], 0), data.hex())]

    def take_Rb(self, f, now):
        return [record("B", f["mac"], 0, f["rssi"], f["type"], EVENTS.get(f["flags"], 0), f["data"].hex())]

    def take_Rm(self, f, now):
        """A frame comes in pieces, in order. One with a piece missing is dropped."""
        known, data = self.frame
        if f["offset"] == 0:
            data = b""
        elif known != f["frame"] or len(data) != f["offset"]:
            return []
        data += f["data"]
        self.frame = f["frame"], data
        if len(data) < f["size"] or len(data) < 24:
            return []
        return [record("M", data[10:16].hex(), f["ch"], f["rssi"], data[0] >> 4, 0, data.hex())]

    def take_Rc(self, f, now):
        return [record("C", f["ch"], f["ms"], f["frames"] + f["lost"], f["deauths"], f["disassocs"])]

    def take_S(self, f, now):
        self.lowest = min(self.lowest or f["heap"], f["heap"])
        guard = self.settings["guard"].split()[1]
        return [record("S", f["uptime_ms"] // 1000, f["heap"], self.lowest, f["dropped"], 1, 0, self.settings["band"].split()[1], "",
                       self.settings["scan"].split()[1], 0 if guard == "off" else guard)]
