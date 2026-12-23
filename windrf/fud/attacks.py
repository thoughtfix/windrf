"""Keeps the record of each deauth attack: one entry per burst, not one per frame.

Every disconnect frame starts or extends an entry, because a few are normal and worth comparing
with. "alarm" marks the entries that were judged an attack (classify.DeauthJudge).
"""
from .classify import PWN_ADDR

GAP_S = 60              # quiet this long ends an entry
PWN_NEAR_S = 600        # a Pwnagotchi heard this recently is named as a suspect
KEEP, NAMES = 20, 16    # entries in memory, and different addresses per entry: senders are often made up
BROADCAST = "ffffffffffff"


def tally(counts, key):
    if key in counts or len(counts) < NAMES:
        counts[key] = counts.get(key, 0) + 1


class Attacks:
    def __init__(self):
        self.list, self.changed = [], []        # changed: entries the history does not have yet
        self.deauth = self.disassoc = 0         # since the start
        self.own = None                         # the name of the Pi's own network
        self.pwn = (None, "")                   # when a Pwnagotchi was last heard, and its name

    def current(self, t):
        if not self.list or t - self.list[-1]["last"] > GAP_S:
            self.list = self.list[1 - KEEP:] + [
                {"first": t, "last": t, "deauth": 0, "disassoc": 0, "alarm": False, "mine": False, "best": None,
                 "channels": {}, "senders": {}, "targets": {}, "networks": {}, "reasons": {}, "pwnagotchi": ""}]
        e = self.list[-1]
        e["last"] = max(e["last"], t)
        if not any(x is e for x in self.changed):
            self.changed.append(e)
        return e

    def frame(self, ev, t, networks=()):
        """One deauth or disassociation frame. The sensor sends the first few of each visit."""
        e = self.current(t)
        e["best"] = ev.rssi if e["best"] is None else max(e["best"], ev.rssi)
        tally(e["senders"], ev.mac.hex())
        if len(ev.data) >= 22:
            bssid = ev.data[16:22]
            tally(e["targets"], ev.data[4:10].hex())
            name = next((a.data for a in networks if a.mac == bssid and a.data), None)
            tally(e["networks"], name.decode("utf-8", "replace") if name else bssid.hex())
            e["mine"] = e["mine"] or (name is not None and name == self.own)
        # A protected frame's reason is encrypted.
        if len(ev.data) >= 26 and not ev.data[1] & 0x40:
            tally(e["reasons"], str(int.from_bytes(ev.data[24:26], "little")))
        if ev.mac == PWN_ADDR:
            e["pwnagotchi"] = e["pwnagotchi"] or "pwnagotchi"
        self.suspect(e)

    def visit(self, t, ch, deauths, disassocs, alarm):
        """The full counts of one channel visit."""
        self.deauth += deauths
        self.disassoc += disassocs
        if deauths or disassocs:
            e = self.current(t)
            e["deauth"] += deauths
            e["disassoc"] += disassocs
            e["channels"][str(ch)] = e["channels"].get(str(ch), 0) + deauths + disassocs
            e["alarm"] = e["alarm"] or alarm
            self.suspect(e)

    def pwnagotchi(self, t, name):
        self.pwn = (t, name)
        if self.list and t - self.list[-1]["last"] <= GAP_S:
            self.suspect(self.current(self.list[-1]["last"]))

    def suspect(self, e):
        at, name = self.pwn
        if at is not None and abs(e["last"] - at) <= PWN_NEAR_S:
            e["pwnagotchi"] = name

    def to_state(self):
        return {"deauth": self.deauth, "disassoc": self.disassoc, "recent": self.list}

    def load_state(self, s):
        self.deauth, self.disassoc, self.list = s["deauth"], s["disassoc"], s["recent"]
