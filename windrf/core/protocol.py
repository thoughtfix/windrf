"""Reads the sensor's line protocol. See wingman/protocol.md."""
from dataclasses import dataclass, field

PROTO_VERSION = 2
WINGMAN = ("wingman", "windrf-c5")      # the names Wingman gives in its hello: 0.5 and older said windrf-c5
# Names for the fields of the S and H records, in order.
STATUS = ("uptime", "free", "lowest_free", "lost", "ble", "paused", "band", "antenna", "scan", "guard")
HELLO = ("sensor", "firmware", "protocol", "idf", "reset", "board")


def named(names, fields):
    """{name: value}, numbers as numbers. Empty if nothing was heard yet."""
    return {k: int(v) if v.isdigit() and k not in ("band", "firmware") else v for k, v in zip(names, fields or [])}


@dataclass
class Event:
    kind: str                 # B A N M C S H E K L
    mac: bytes = b""
    ch: int = 0
    rssi: int = 0
    a: int = 0
    b: int = 0
    data: bytes = b""
    fields: list = field(default_factory=list)


def checksum(body: str) -> int:
    x = 0
    for c in body.encode("latin-1", "replace"):
        x ^= c
    return x


def parse(line: str):
    """One line to an Event, or None if it is damaged or not ours."""
    line = line.strip()
    if len(line) < 5 or line[0] != "$" or line[-3] != "*":
        return None
    body = line[1:-3]
    try:
        if checksum(body) != int(line[-2:], 16):
            return None
        kind, _, rest = body.partition(",")
        f = rest.split(",")
        if kind in ("B", "A", "N", "M"):
            return Event(kind, bytes.fromhex(f[0]), int(f[1]), int(f[2]), int(f[3]), int(f[4]), bytes.fromhex(f[5]))
        if kind == "C":
            return Event(kind, ch=int(f[0]), fields=[int(v) for v in f])
        if kind == "L":
            return Event(kind, fields=[int(v) for v in f])
        if kind in ("S", "H", "E", "K"):
            return Event(kind, fields=f)
    except (ValueError, IndexError):
        pass
    return None
