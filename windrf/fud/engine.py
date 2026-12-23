"""Feeds sensor events through the rules. No I/O, so a recording replays exactly."""
from ..core.protocol import HELLO, STATUS, Event, named
from . import classify
from .attacks import Attacks
from .detections import Store
from .hops import Hops

RECENT_S = 60


class Engine:
    def __init__(self, ignore=None):
        self.store = Store(ignore)
        self.places = classify.Places()
        self.deauth = classify.DeauthJudge()
        self.networks, self.pending = [], []
        self.recent = []                 # networks told as new or changed: (time, event)
        self.lag = self.lost = 0         # how late the sensor's records are, and how many never came
        self.channels = {}               # channel: frames per second, smoothed
        self.ble_seen = {}               # address: (last heard, dBm, name)
        self.hello, self.status, self.errors = None, None, []
        self.attacks = Attacks()
        self.scans = 0
        self.gone = []                   # detections that dropped out, for the history
        self.merged = []                 # history rows that turned out to be the same tracker
        self.hops, self.undo = Hops(), {}

    def feed(self, ev, t):
        """Returns [(what, hit)] for anything worth telling the user."""
        hits = []
        if ev.kind in "BANMC":
            t -= self.lag
        if ev.kind == "B":
            adv = classify.Adv(ev.data)
            name = adv.name or self.ble_seen.get(ev.mac, (0, 0, ""))[2]
            self.ble_seen[ev.mac] = (t, ev.rssi, name)
            hits = [classify.classify_ble(ev, adv)]
        elif ev.kind == "A" and ev.b:
            # New or changed: judged at once, next to the others with its name.
            self.recent = [(at, a) for at, a in self.recent if t - at < RECENT_S] + [(t, ev)]
            self.networks = sorted([a for a in self.networks if a.mac != ev.mac] + [ev], key=lambda a: -a.rssi)
            if ev.data:
                hits = list(classify.classify_networks([a for a in self.around() if a.data == ev.data]))
        elif ev.kind == "A":
            self.pending.append(ev)
        elif ev.kind == "L":
            self.lag, self.lost = ev.fields
        elif ev.kind == "N":
            aps, self.pending = self.pending, []
            self.networks = sorted(aps, key=lambda a: -a.rssi)
            self.scans += 1
            self.places.update(aps)
            self.recent = [(at, a) for at, a in self.recent if t - at < RECENT_S]
            hits = list(classify.classify_networks(self.around()))
        elif ev.kind == "M":
            if ev.a in (10, 12):
                self.attacks.frame(ev, t, self.networks)
            if ev.a == 12:
                self.deauth.frame(ev, t)
            else:
                hits = [classify.classify_frame(ev)]
                if hits[0] and hits[0].label == "Pwnagotchi":
                    self.attacks.pwnagotchi(t, hits[0].name)
        elif ev.kind == "C":
            ch, ms, frames, deauths, disassocs = ev.fields
            fps = frames * 1000 / max(ms, 1)
            self.channels[ch] = (self.channels[ch] * 2 + fps) / 3 if ch in self.channels else fps
            hits = [self.deauth.visit(t, ch, deauths)]
            self.attacks.visit(t, ch, deauths, disassocs, bool(hits[0] and hits[0].active))
        elif ev.kind == "H":
            self.hello = ev.fields
            self.pending, self.lag = [], 0
        elif ev.kind == "S":
            self.status = ev.fields
            self.tidy(t)
        elif ev.kind == "E":
            self.errors = (self.errors + [" ".join(ev.fields)])[-5:]
        news = []
        for h in hits:
            if h and h.cat == "tracker" and h.src == "B":
                wrong = self.hops.hear(h.key, h.label, h.rssi, t)
                if wrong and h.key in self.undo:
                    self.store.unlink(self.undo.pop(h.key))
            what = self.store.add(h, t, self.places)
            if what:
                news.append((what, h))
        return news

    def pack(self, t, hit):
        """One detection from the backpack. Its signals stay out of hops: another antenna hears other strengths."""
        what = self.store.add(hit, t, self.places)
        return [(what, hit)] if what else []

    def tidy(self, t):
        """Forgets what has gone. Every few seconds, whoever is listening."""
        self.follow(t)
        self.gone += self.store.expire(t)
        self.ble_seen = {m: v for m, v in self.ble_seen.items() if t - v[0] < 60}

    def sensor_gone(self):
        """What only the sensor can tell is no longer so. Detections stay until they expire."""
        self.hello = self.status = None
        self.networks, self.pending, self.recent, self.channels = [], [], [], {}

    def follow(self, t):
        """Joins trackers that changed address."""
        for old, new in self.hops.settle(t):
            undo = self.store.link(old, new)
            if undo:
                self.undo[old] = undo
                a, b = undo
                d = self.store.dets[new]
                if a.row:
                    d.row = a.row
                    if b.row:
                        self.merged.append(b.row)
        self.undo = {k: u for k, u in self.undo.items() if k in self.hops.tracks}

    def around(self):
        """The networks, and any that were just told with other security: an imitator may share an address."""
        known = {(a.mac, a.data, a.a) for a in self.networks}
        return self.networks + [a for k, a in {(a.mac, a.data, a.a): a for _, a in self.recent}.items() if k not in known]

    def to_state(self):
        """Everything a screen needs, as plain JSON types."""
        return {**self.store.to_state(), "hello": self.hello, "status": self.status, "errors": self.errors,
                "sensor": {**named(HELLO, self.hello), **named(STATUS, self.status)}, "attacks": self.attacks.to_state(),
                "scans": self.scans, "channels": list(self.channels.items()),
                "networks": [[a.mac.hex(), a.ch, a.rssi, a.a, a.data.hex()] for a in self.networks],
                "ble": [[m.hex(), *v] for m, v in self.ble_seen.items()]}

    def load_state(self, s):
        self.store.load_state(s)
        self.hello, self.status, self.errors, self.scans = s["hello"], s["status"], s["errors"], s["scans"]
        self.channels = dict(s["channels"])
        self.attacks.load_state(s["attacks"])
        self.networks = [Event("A", bytes.fromhex(m), ch, rssi, auth, data=bytes.fromhex(ssid))
                         for m, ch, rssi, auth, ssid in s["networks"]]
        self.ble_seen = {bytes.fromhex(m): tuple(v) for m, *v in s["ble"]}
