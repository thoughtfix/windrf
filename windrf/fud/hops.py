"""Follows a tracker from one address to the next.

Trackers change address to avoid being followed, AirTags about every 15 minutes. One address goes
silent and another of the same make starts close to the same strength: if neither could be anything
else, they are taken to be one tracker.

The idea is an old one, discussed in many places. SquachWatch-CYD's version was read before writing
this, and taking a link back when the old address returns comes from there. See credits.md.
"""
from collections import deque
from statistics import median

GAP_S = 120          # the sensor can miss a tracker for this long
OVERLAP_S = 3        # the new address may start just before the old one ends
NEAR_DB = 6
READINGS = 10        # for the strength at each end
MIN_HITS = 4
FORGET_S = 1800


class Track:
    def __init__(self, label, t):
        self.label, self.first, self.last, self.hits = label, t, t, 0
        self.head, self.tail = [], deque(maxlen=READINGS)
        self.next = None            # the address it changed to
        self.judged = False

    def add(self, t, rssi):
        self.last, self.hits = t, self.hits + 1
        if len(self.head) < READINGS:
            self.head.append(rssi)
        self.tail.append(rssi)


def fits(old, new):
    return (old.label == new.label and old.next is None and min(old.hits, new.hits) >= MIN_HITS
            and old.first < new.first and -OVERLAP_S <= new.first - old.last <= GAP_S
            and abs(median(old.tail) - median(new.head)) <= NEAR_DB)


class Hops:
    def __init__(self):
        self.tracks = {}            # address: Track

    def hear(self, key, label, rssi, t):
        """Returns the address this one was thought to have become, if that was wrong."""
        k = self.tracks.get(key)
        if k is None:
            k = self.tracks[key] = Track(label, t)
        k.add(t, rssi)
        wrong, k.next = k.next, None
        return wrong

    def settle(self, t):
        """Returns [(old, new)] for changes that are now clear. Waits until every address that could
        compete has had time to show up."""
        for key in [key for key, k in self.tracks.items() if t - k.last > FORGET_S]:
            del self.tracks[key]
        out = []
        for key, new in self.tracks.items():
            if new.judged or t - new.first < GAP_S + OVERLAP_S:
                continue
            new.judged = True
            olds = [o for o, k in self.tracks.items() if k is not new and fits(k, new)]
            if len(olds) == 1 and sum(fits(self.tracks[olds[0]], k) for k in self.tracks.values()) == 1:
                out.append((olds[0], key))
        for old, new in out:
            self.tracks[old].next = new
        return out
