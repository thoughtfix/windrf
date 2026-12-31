"""Keeps your home out of the trips: a private place around it, and the networks heard from there."""
import math
import os
import random
import re
import subprocess
import time
from fnmatch import fnmatchcase

from ..core import CONFIG, IW, DeviceError
from ..core.service import Client
from ..fud.detections import Ignore
from .trips import meters

SKIP = CONFIG / "wardrive-skip"
SCANS = 3                       # one scan misses some
# Names a maker or provider gives. There are thousands of each, so they say little about where you live.
VENDORS = ("ATT*", "[Xx]finity*", "XFINITY*", "NETGEAR*", "ORBI*", "TP-L[Ii][Nn][Kk]*", "[Ll]inksys*", "Spectrum*", "MySpectrum*",
           "CenturyLink*", "Frontier*", "Verizon*", "Fios*", "TMOBILE-*", "ARRIS-*", "ASUS*", "dlink*", "DIRECT-*")


def scan():
    """[(address, name)] of what the Pi's own Wi-Fi hears. Passive: it asks nothing of anyone."""
    found = set()
    for _ in range(SCANS):
        try:
            r = subprocess.run(["sudo", "-n", IW, "dev", "wlan0", "scan", "passive"], capture_output=True, text=True, errors="replace", timeout=60)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise DeviceError(f"cannot scan with the Pi's Wi-Fi: {e}") from e
        if r.returncode:
            raise DeviceError(f"cannot scan with the Pi's Wi-Fi: {r.stderr.strip()}")
        found |= set(networks(r.stdout))
    return sorted(found)


def networks(text):
    """From iw's output. A hidden network has the name ""."""
    for part in re.split(r"^BSS (?=[0-9a-f]{2}:)", text, flags=re.M)[1:]:
        m = re.search(r"^\s+SSID: (.*)$", part, re.M)
        raw = re.sub(rb"\\x([0-9a-f]{2})", lambda x: bytes([int(x[1], 16)]), (m[1] if m else "").encode())
        yield part[:17].replace(":", ""), raw.decode("utf-8", "replace").strip("\0 ")


def kept(name, keep=()):
    """Whether a network is logged all the same."""
    return any(fnmatchcase(name, p) for p in VENDORS) or any(fnmatchcase(name.lower(), p.lower()) for p in keep)


def skip(path=SKIP):
    """(addresses, names) that are never logged."""
    i = Ignore(path)
    return i.macs, i.ssids


def add(path, lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "a") as f:
        os.fchmod(f.fileno(), 0o600)
        f.writelines(line + "\n" for line in lines)


def skip_heard(found, keep, path=SKIP):
    """Adds what was heard to the list. Returns the new lines, and the names that stay logged."""
    macs, names = skip(path)
    out = [(m, n) for m, n in found if not kept(n, keep)]
    lines = [f"ssid {n}" for n in sorted({n for _, n in out} - names - {""})] + [f"mac {m}" for m, _ in out if m not in macs]
    add(path, lines)
    return lines, sorted({n for _, n in found if kept(n, keep)})


def blur(lat, lon, radius, rng=None):
    """A circle that holds everything within radius of here, with its middle somewhere else. A gap centered
    on your home would point at it."""
    rng = rng or random.SystemRandom()
    away, way = radius * math.sqrt(rng.random()), rng.uniform(0, 2 * math.pi)
    lat2 = lat + away * math.cos(way) / 111_195
    lon2 = lon + away * math.sin(way) / (111_195 * math.cos(math.radians(lat)))
    return round(lat2, 4), round(lon2, 4), 2 * radius + 20         # 20 for the rounding


def hide(lat, lon, radius, places, path):
    """Makes a private place around here, unless there is one. A second circle would give away more than the first."""
    if any(meters(lat, lon, a, b) + radius <= r for a, b, r in places):
        return False
    add(path, ["{} {} {:.0f}".format(*blur(lat, lon, radius))])
    return True


def here():
    fix = None
    if Client.alive("windrf-gps"):
        fix = Client("windrf-gps").ask("state")["fix"]
    elif Client.alive("windrf-backpack"):               # its board may have a GPS
        g = Client("windrf-backpack").ask("state").get("gps")
        fix = g and time.time() - g["t"] < 5 and g["fix"]
    if not fix or not fix["accuracy"] or fix["accuracy"] > 100:
        raise DeviceError("no good GPS position yet. Try again when windrf-gps status, or windrf-backpack status, shows one")
    return fix["lat"], fix["lon"]
