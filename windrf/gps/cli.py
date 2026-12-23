"""windrf-gps: shell commands."""
import argparse
import sys
import time
from pathlib import Path

from .. import __version__
from ..core import DeviceError, unit
from ..core.service import Client
from .service import UNIT, run


def start(args):
    return unit.start_unit(UNIT, "WindRF GPS", [Path(__file__).resolve().parents[2] / "bin/windrf-gps", "run"], missing="the GPS says nothing yet")


def describe(s):
    if not s["connected"]:
        return s["problem"] or "not connected"
    strong = sum((x["snr"] or 0) >= 25 for x in s["sats"])
    sats = f"{s['used']} satellites used, {sum(bool(x['snr']) for x in s['sats'])} heard, {strong} of them strong"
    f = s["fix"]
    if not f:
        return f"no position yet. {sats}"
    return (f"{f['lat']:.5f}, {f['lon']:.5f}" + (f", height {f['alt']:.0f} m" if f["alt"] is not None else "")
            + (f", within about {f['accuracy']:.0f} m" if f["accuracy"] else "") + f". {sats}")


def status(args):
    if not Client.alive(UNIT):
        print("not running. Start it with: windrf-gps start")
        return 0
    c = Client(UNIT)
    while True:
        print(describe(c.ask("state")), flush=True)
        if not args.follow:
            return 0
        time.sleep(2)


def main(argv=None):
    p = argparse.ArgumentParser(prog="windrf-gps", description="Powers the GPS and follows it through gpsd.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("start", help="turn it on").set_defaults(run=start)
    sub.add_parser("stop", help="turn it off").set_defaults(run=lambda a: unit.stop_unit(UNIT))
    sub.add_parser("run", help="the service itself, in the foreground").set_defaults(run=run)
    s = sub.add_parser("status", help="position and satellites")
    s.add_argument("-f", "--follow", action="store_true", help="every 2 seconds")
    s.set_defaults(run=status)
    sub.add_parser("watch", help="the same as status --follow").set_defaults(run=status, follow=True)
    args = p.parse_args(argv)
    try:
        return args.run(args)
    except DeviceError as e:
        print(f"windrf: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0
