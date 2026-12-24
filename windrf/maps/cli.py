"""windrf-maps: shell commands."""
import argparse
import sys

from .. import __version__
from ..core import DeviceError
from .get import DEEPEST, Download, MOST, TILE_BYTES, checked, total
from .tiles import sets, zooms


def show(args):
    found = sets()
    for name, folder in found.items():
        files = [f for f in folder.rglob("*.png")]
        z = zooms(folder)
        print(f"{name}: zoom {z[0]} to {z[-1]}, {len(files)} tiles, {sum(f.stat().st_size for f in files) / 1e6:.0f} MB, in {folder}")
    if not found:
        print("no maps on this machine")
    return 0


def area(text):
    return text.split(",")


def size(args):
    """How much an area would take, before anyone downloads it."""
    where = checked(area(args.area), args.zoom)
    for z in range(min(8, args.zoom), args.zoom + 1):
        n = total(where, z)
        print(f"to zoom {z:2}: {n:>10,} tiles, about {n * TILE_BYTES / 1e6:,.0f} MB" + (", too many at once" if n > MOST else ""))
    return 0


def get(args):
    d = Download(area(args.area), args.zoom).start()
    try:
        while not d.ended.wait(0.5):
            s = d.state()
            print(f"\r{s['done']:,} of {s['total']:,} tiles, {s['failed']} failed ", end="", flush=True)
    except KeyboardInterrupt:
        d.stopped.set()
        d.ended.wait()
        print("\nstopped. The same command goes on from here")
        return 130
    s = d.state()
    print(f"\r{s['done']:,} of {s['total']:,} tiles, {s['failed']} failed. {s['kept']:,} were here already. In {d.folder}")
    if s["problem"]:
        raise DeviceError(s["problem"])
    return 1 if s["failed"] else 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="windrf-maps", description="Map tiles kept on this machine.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="what is here").set_defaults(run=show)
    for name, run, about in (("size", size, "how big a map of an area would be"), ("get", get, "download an area of the US, from USGS")):
        s = sub.add_parser(name, help=about)
        s.add_argument("area", metavar="NORTH,WEST,SOUTH,EAST")
        s.add_argument("--zoom", type=int, default=14, choices=range(DEEPEST + 1), metavar=f"0-{DEEPEST}", help="how far in (default 14)")
        s.set_defaults(run=run)
    args = p.parse_args([a if not a.startswith("-") or not a[1:2].isdigit() else f" {a}" for a in (argv or sys.argv[1:])])
    try:
        return args.run(args)
    except DeviceError as e:
        print(f"windrf: {e}", file=sys.stderr)
        return 1
