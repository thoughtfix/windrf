"""What has been seen, and which of it deserves an alert. Tiers follow FUD:

active      alarm, stays until it is acknowledged
passive     one notice, then listed
tracker     listed quietly, flagged if it is still there after you move
"""
from dataclasses import asdict, dataclass, field, replace

from ..core.geo import meters

from .classify import Hit

CATS = ("attack", "hackdev", "camera", "drone", "subghz", "tracker")
RANK = {"L": 0, "M": 1, "H": 2}
EVICT_S, EVICT_TRACKER_S = 300, 1800
FOLLOW_S = 600
MOVED_M = 300          # with a GPS: still here after you went this far
SPOT_M = 100           # a detection's places, one per this far
SPOTS = 30
MAYBE = "AirTag?"     # the backpack takes every iPhone for an AirTag, and cannot tell them apart
GRACE_S = 15          # your own gear is usually the first thing heard


@dataclass
class Det:
    hit: object
    first: float
    last: float
    place: int
    hits: int = 1
    quiet: bool = False        # seen during the start-up grace
    following: bool = False
    acked: bool = False
    best: int = -127           # strongest signal so far
    row: int = 0               # history row, 0 = not saved
    hops: int = 0              # address changes it was followed through
    was: str = ""              # its address before the last one
    pack: float = 0            # when the backpack last heard it, 0 = never
    pack_rssi: int = 0         # and how strongly
    spots: list = field(default_factory=list)      # [time, latitude, longitude] where it was heard, from the GPS

    @property
    def alarm(self):
        return (self.hit.active or self.following) and not self.quiet and not self.acked


class Store:
    """What is around now. History is kept separately, by the service."""

    def __init__(self, ignore=None):
        self.dets, self.counts = {}, {c: set() for c in CATS}
        self.ignore = ignore or Ignore()
        self.start = None
        self.alone = False              # only the backpack hears anything
        self.here = None                # (latitude, longitude) from the GPS, or None

    def add(self, hit, t, places):
        """Returns "new", "following" or None."""
        if hit is None or self.ignore.covers(hit):
            return None
        if self.start is None:
            self.start = t
        d = self.dets.get(hit.key)
        if hit.label == MAYBE and d is None and not self.alone:
            return None                             # the sensor can tell, and did not report one
        if d is None:
            self.dets[hit.key] = Det(hit, t, t, places.number, quiet=t - self.start < GRACE_S, best=hit.rssi,
                                     pack=t if hit.via else 0, pack_rssi=hit.rssi if hit.via else 0)
            self.spot(self.dets[hit.key], t)
            self.counts[hit.cat].add(hit.key)
            return "new"
        self.spot(d, t)
        if hit.via:
            d.pack, d.pack_rssi = t, hit.rssi
        if hit.via and not d.hit.via:               # the sensor's word and signal stay
            d.last = max(d.last, t)
            return self.following(d, t, places)
        hit.name = hit.name or d.hit.name
        if RANK[hit.conf] < RANK[d.hit.conf]:       # a scan response often says less than the advertisement
            hit.cat, hit.label, hit.conf, hit.active = d.hit.cat, d.hit.label, d.hit.conf, d.hit.active
        d.hit, d.last, d.hits, d.best = hit, t, d.hits + 1, max(d.best, hit.rssi)
        return self.following(d, t, places)

    def spot(self, d, t):
        """Notes where it was heard, now and then. The first place stays: it says how far it came along."""
        if self.here and (not d.spots or meters(*d.spots[-1][1:], *self.here) >= SPOT_M):
            d.spots.append([round(t), *self.here])
            if len(d.spots) > SPOTS:
                del d.spots[1]

    def following(self, d, t, places):
        # The GPS says best whether you moved. Then networks. Without either, time alone has to do, but not for the
        # backpack's finds: those can go on for days at home.
        if d.spots and self.here:
            moved = meters(*d.spots[0][1:], *self.here) > MOVED_M
        else:
            moved = d.place != places.number if places.known else not d.hit.via
        if d.hit.cat == "tracker" and not d.following and t - d.first > FOLLOW_S and moved and d.hit.label != MAYBE:
            d.following = True
            return "following"
        return None

    def link(self, old, new):
        """One tracker under a new address: the new entry takes over the old one's past. Returns what
        unlink() needs to undo it, or None if either is gone."""
        a, b = self.dets.get(old), self.dets.get(new)
        if a is None or b is None:
            return None
        undo = replace(a), replace(b)
        del self.dets[old]
        self.counts[a.hit.cat].discard(old)
        b.first, b.place, b.hops, b.was = a.first, a.place, a.hops + 1, old
        b.hits, b.best, b.quiet = a.hits + b.hits, max(a.best, b.best), a.quiet
        b.spots = (a.spots + b.spots)[-SPOTS:]
        b.following, b.acked = a.following or b.following, a.acked or b.acked
        return undo

    def unlink(self, undo):
        """The old address is back, so they were two."""
        a, b = undo
        now = self.dets.get(b.hit.key)
        if now:
            now.first, now.place, now.hops, now.was, now.following, now.hits, now.best, now.quiet, now.acked = (
                b.first, b.place, b.hops, b.was, b.following, now.hits - a.hits, max(b.best, now.hit.rssi), b.quiet, b.acked)
            now.spots = [s for s in now.spots if s not in a.spots]
        a.row = 0                  # its row went to the other one
        self.dets[a.hit.key] = a
        self.counts[a.hit.cat].add(a.hit.key)

    def expire(self, t):
        """Forgets what has gone, and returns it."""
        gone = []
        for k, d in list(self.dets.items()):
            limit = EVICT_TRACKER_S if d.hit.cat == "tracker" else EVICT_S
            if t - d.last > limit and not d.alarm:
                gone.append(self.dets.pop(k))
        return gone

    def clear(self):
        self.dets, self.counts = {}, {c: set() for c in CATS}

    def to_state(self):
        return {"dets": [asdict(d) for d in self.dets.values()], "counts": {c: len(s) for c, s in self.counts.items()}}

    def load_state(self, s):
        self.dets = {d["hit"]["key"]: Det(**{**d, "hit": Hit(**d["hit"])}) for d in s["dets"]}
        self.counts = {c: range(n) for c, n in s["counts"].items()}     # only the sizes travel

    def listing(self):
        """Serious first, then newest. AirTags not following you share one row: (det, count)."""
        rows, tags = [], []
        for d in self.dets.values():
            (tags if d.hit.bundle and not d.following else rows).append(d)
        rows.sort(key=lambda d: (not d.alarm, CATS.index(d.hit.cat), -d.first))
        out = [(d, 1) for d in rows]
        if tags:
            out.append((max(tags, key=lambda d: d.hit.rssi), len(tags)))
        return out


class Ignore:
    """Your own gear. One per line: "mac aabbccddeeff", "ssid MyNetwork", "name My Flipper"."""

    def __init__(self, path=None):
        self.path = path
        self.macs, self.ssids, self.names = set(), set(), []
        if path and path.exists():
            for line in path.read_text().splitlines():
                kind, value = self.entry(line)
                if kind == "mac":
                    self.macs.add(value)
                elif kind == "ssid":
                    self.ssids.add(value)
                elif kind == "name" and value not in self.names:
                    self.names.append(value)

    @staticmethod
    def entry(line):
        """(kind, value) of one line, (None, "") for comments and anything else."""
        kind, _, value = line.strip().partition(" ")
        value = value.strip()
        if not value or kind not in ("mac", "ssid", "name"):
            return None, ""
        return kind, value.replace(":", "").lower() if kind == "mac" else value

    def entries(self):
        return ([f"name {n}" for n in sorted(self.names)] + [f"ssid {s}" for s in sorted(self.ssids)]
                + [f"mac {m}" for m in sorted(self.macs)])

    def remove(self, line):
        """Takes one entry off the list and out of the file. The rest of the file stays as it was."""
        kind, value = self.entry(line)
        group = {"mac": self.macs, "ssid": self.ssids, "name": self.names}.get(kind, ())
        if value not in group:
            return False
        if self.path and self.path.exists():
            kept = [x for x in self.path.read_text().splitlines(True) if self.entry(x) != (kind, value)]
            self.path.write_text("".join(kept))
        group.remove(value)
        return True

    def add(self, hit):
        """Remembers one more of your own devices. Returns the line saved."""
        if hit.ssid_based:
            self.ssids.add(hit.name)
            line = f"ssid {hit.name}"
        else:
            self.macs.add(hit.key)
            line = f"mac {hit.key}"
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a") as f:
                f.write(line + "\n")
        return line

    def covers(self, hit):
        if hit.key in self.macs:
            return True
        if hit.src == "W":
            return hit.name in self.ssids
        return bool(hit.name) and any(n in hit.name for n in self.names)
