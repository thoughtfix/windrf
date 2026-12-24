"""Downloads map tiles of an area: USGS Topo, from The National Map. It covers the United States, needs no
account, and its makers put no restrictions on its use. Most other tile servers forbid copying whole areas."""
import io
import math
import os
import shutil
import threading
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from ..core import DeviceError
from .tiles import MESHTASTIC

NAME = "usgs-topo"
URL = "https://basemap.nationalmap.gov/arcgis/rest/services/USGSTopo/MapServer/tile/{z}/{y}/{x}"
DEEPEST = 16
MOST = 100_000              # the service's own limit for one export
AT_ONCE, TRIES = 4, 3
GIVE_UP = 20                # failures in a row
TILE_BYTES = 36_000         # a usual PNG of these
AGENT = "Mozilla/5.0 (compatible; offline map tiles)"


def column(lon, z):
    return min(max(int((lon + 180) / 360 * 2 ** z), 0), 2 ** z - 1)


def row(lat, z):
    s = math.asinh(math.tan(math.radians(min(max(lat, -85.05), 85.05))))
    return min(max(int((1 - s / math.pi) / 2 * 2 ** z), 0), 2 ** z - 1)


def checked(area, zoom):
    """(north, west, south, east) as numbers, or DeviceError."""
    try:
        north, west, south, east = (float(x) for x in area)
    except (TypeError, ValueError):
        raise DeviceError("an area is NORTH,WEST,SOUTH,EAST in degrees, such as 39.1,-77.3,38.7,-76.8") from None
    if not (-90 <= south < north <= 90 and -180 <= west < east <= 180):
        raise DeviceError("north must be above south, and east right of west")
    if not isinstance(zoom, int) or isinstance(zoom, bool) or not 0 <= zoom <= DEEPEST:
        raise DeviceError(f"zoom is 0 to {DEEPEST}")
    return north, west, south, east


def count(area, z):
    """Tiles of one zoom level that an area touches."""
    north, west, south, east = area
    return (column(east, z) - column(west, z) + 1) * (row(south, z) - row(north, z) + 1)


def total(area, zoom):
    return sum(count(area, z) for z in range(zoom + 1))


def tiles(area, zoom):
    north, west, south, east = area
    for z in range(zoom + 1):
        for x in range(column(west, z), column(east, z) + 1):
            for y in range(row(north, z), row(south, z) + 1):
                yield z, x, y


def as_png(data):
    """Meshtastic's screens read only PNG. 64 colors are enough for a map."""
    from PIL import Image
    out = io.BytesIO()
    Image.open(io.BytesIO(data)).convert("RGB").quantize(64).save(out, "PNG")
    return out.getvalue()


class Download:
    """One area, in the background. Tiles already here are kept, so a stopped one goes on where it was."""

    def __init__(self, area, zoom, folder=None, url=URL, free=None):
        self.area = checked(area, zoom)
        self.zoom, self.url, self.folder = zoom, url, folder or MESHTASTIC / NAME
        self.total = total(self.area, zoom)
        if self.total > MOST:
            raise DeviceError(f"that is {self.total:,} tiles. {MOST:,} at once is the most: take a smaller area or less zoom")
        self.folder.mkdir(parents=True, exist_ok=True)
        if self.total * TILE_BYTES * 1.2 > (shutil.disk_usage(self.folder).free if free is None else free):
            raise DeviceError("not enough room on the disk")
        self.done = self.kept = self.missing = self.failed = self.in_a_row = 0
        self.problem, self.stopped, self.ended = "", threading.Event(), threading.Event()
        self.lock = threading.Lock()

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()
        return self

    def run(self):
        todo, guard = tiles(self.area, self.zoom), threading.Lock()

        def worker():
            while not self.stopped.is_set():
                with guard:
                    t = next(todo, None)
                if t is None:
                    return
                self.one(*t)
        try:
            with ThreadPoolExecutor(AT_ONCE) as pool:
                for job in [pool.submit(worker) for _ in range(AT_ONCE)]:
                    job.result()
        except Exception as e:                      # a full disk, or no PIL
            self.problem = f"{type(e).__name__}: {e}"
        finally:
            self.ended.set()

    def one(self, z, x, y):
        f = self.folder / str(z) / str(x) / f"{y}.png"
        if f.is_file():
            with self.lock:
                self.done, self.kept = self.done + 1, self.kept + 1
            return
        try:
            data = self.fetch(self.url.format(z=z, x=x, y=y))
            png = as_png(data) if data else None
        except (OSError, ValueError) as e:          # HTTPError and a broken image are among these
            with self.lock:
                self.failed, self.in_a_row = self.failed + 1, self.in_a_row + 1
                if self.in_a_row >= GIVE_UP:
                    self.problem = f"the map server does not answer: {e}"
                    self.stopped.set()
            return
        if png:
            f.parent.mkdir(parents=True, exist_ok=True)
            part = f.with_suffix(".part")
            part.write_bytes(png)
            os.replace(part, f)                     # never half a tile
        with self.lock:
            self.done, self.in_a_row = self.done + 1, 0
            self.missing += not png

    def fetch(self, url):
        """The image, or None where the map has nothing."""
        for left in reversed(range(TRIES)):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=20) as r:
                    return r.read()
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return None
                if not left or e.code in (401, 403):
                    raise
            except OSError:
                if not left:
                    raise
            if self.stopped.wait(2 * (TRIES - left)):
                raise OSError("stopped")

    def state(self):
        with self.lock:
            return {"total": self.total, "done": self.done, "failed": self.failed, "missing": self.missing, "kept": self.kept,
                    "problem": self.problem, "running": not self.ended.is_set(), "stopped": self.stopped.is_set()}
