"""Map tiles on this machine: PNG images in folders zoom/x/y.png, the layout most map programs share."""
import os
import re
from pathlib import Path

OURS = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "windrf/maps"
MESHTASTIC = Path.home() / ".portduino/default/maps"       # where the Meshtastic app keeps its own

CREDIT = {"usgs": "USGS The National Map",
          "thunderforest": "Maps \u00a9 Thunderforest, data \u00a9 OpenStreetMap contributors"}


def sets(places=None):
    """{name: folder} of every set of tiles. The user's own come first."""
    out = {}
    for place in places or (MESHTASTIC, OURS):
        if place.is_dir():
            for d in sorted(place.iterdir()):
                if d.is_dir() and zooms(d):
                    out.setdefault(d.name, d)
    return out


def zooms(folder):
    return sorted(int(z.name) for z in folder.iterdir() if z.name.isdigit())


def middle(places=None):
    """(lat, lon) of the middle of the most detailed tiles, or None. Where a map should open."""
    import math
    best = max(((zooms(d)[-1], d) for d in sets(places).values()), default=None, key=lambda b: b[0])
    if not best:
        return None
    z, folder = best
    xs = [c for c in (folder / str(z)).iterdir() if c.name.isdigit()]
    ys = [int(f.stem) for c in xs for f in c.glob("*.png") if f.stem.isdigit()]
    if not ys:
        return None
    n, x = 2 ** z, (min(int(c.name) for c in xs) + max(int(c.name) for c in xs) + 1) / 2
    y = (min(ys) + max(ys) + 1) / 2
    return round(math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n)))), 4), round(x / n * 360 - 180, 4)


def credit(name):
    return next((c for k, c in CREDIT.items() if name.startswith(k)), "Data \u00a9 OpenStreetMap contributors")


def describe(places=None):
    return [{"name": n, "min": zooms(d)[0], "max": zooms(d)[-1], "credit": credit(n)} for n, d in sets(places).items()]


def tile(path, places=None):
    """The image for "name/z/x/y.png", or None. "any" is the first set that has it."""
    m = re.fullmatch(r"([\w.-]+)/(\d{1,2})/(\d{1,8})/(\d{1,8})\.png", path)
    if not m:
        return None
    for name, folder in sets(places).items():
        if m[1] in (name, "any"):
            try:
                return (folder / m[2] / m[3] / f"{m[4]}.png").read_bytes()
            except OSError:
                pass
    return None
