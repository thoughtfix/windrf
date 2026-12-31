"""windrf-wardrive: shell commands."""
import argparse
import sys
import time
from pathlib import Path

from .. import __version__
from ..core import DeviceError, unit
from ..core.service import Client
from . import home
from .service import DATA, PLACES, UNIT, Asker, answer_trips, private, run, source
from .trips import Trips


def start(args):
    private()                       # complain here, not in the background
    if Client.alive(UNIT):
        print("already running")
        return 0
    ask, command = Asker(), [Path(__file__).resolve().parents[2] / "bin/windrf-wardrive", "run"]
    what = source(ask)
    if what is None:
        raise DeviceError("nothing to hear networks with. Start windrf-fud with an ESP32-C5, or windrf-backpack with a board that runs FUD-Firmware 0.80b or later")
    if not Client.alive("windrf-gps") and not (what == "backpack" and "gps" in ask("windrf-backpack")["board"]["abilities"]):
        raise DeviceError("start windrf-gps first")
    if what == "backpack":
        print("The backpack transmits during the trip: it sends Wi-Fi probe requests, on every channel its country allows")
        command.append("--backpack")
    return unit.start_unit(UNIT, "WindRF wardrive", command)


def hide_home(args):
    if not 50 <= args.meters <= 5000:
        raise DeviceError("--meters takes 50 to 5000")
    places, at = private(), home.here()
    lines, stay = home.skip_heard(home.scan(), args.keep)
    new = home.hide(*at, args.meters, places, PLACES)
    print(f"{'nothing is logged' if new else 'already private:'} within {args.meters:.0f} m of here, and some way beyond. The middle of that area is not your home")
    names = [x[5:] for x in lines if x.startswith("ssid ")]
    print(f"{len(names)} more networks are never logged, anywhere: {', '.join(names) or 'none'}")
    print(f"still logged, outside that area: {', '.join(stay) or 'none'}")
    if Client.alive(UNIT):
        print("the trip under way does not know this yet. Stop it and start again")
    return 0


def ask(cmd, **more):
    """Through the service if it runs, else straight from the file."""
    if Client.alive(UNIT):
        return Client(UNIT).ask(cmd, **more)
    trips = Trips(DATA / "wardrive.db")
    out = answer_trips(trips, DATA / "wigle", {"cmd": cmd, **more})
    if "error" in out:
        raise DeviceError(out["error"])
    return out


def status(args):
    if not Client.alive(UNIT):
        print("not running. Start it with: windrf-wardrive start")
        return 0
    s = ask("state")
    print(f"{'logging' if s['logging'] else s['problem']}: {s['wifi']} networks, {s['ble']} Bluetooth devices, {s['meters'] / 1000:.1f} km")
    return 0


def trips(args):
    rows = ask("trips")["trips"]
    for r in rows:
        print(f"{r['id']:4}  {time.strftime('%Y-%m-%d %H:%M', time.localtime(r['started']))}  {r['wifi']} networks, {r['ble']} Bluetooth")
    if not rows:
        print("no trips yet")
    return 0


def export(args):
    print(ask("export", trip=args.trip)["file"])
    return 0


def delete(args):
    if not args.yes and input(f"Delete trip {args.trip}? [y/N] ").strip().lower() != "y":
        print("kept")
        return 1
    ask("delete", trip=args.trip)
    print("deleted")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="windrf-wardrive", description="Logs the networks around you with their place. Needs a radio, windrf-fud or windrf-backpack, and a GPS.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("start", help="begin a trip. With the backpack, and no ESP32-C5, this transmits").set_defaults(run=start)
    s = sub.add_parser("home", help="run this at home once, so that trips leave it out")
    s.add_argument("--keep", action="append", default=[], metavar="NAME", help='log this network all the same. * matches anything: "Cafe*"')
    s.add_argument("--meters", type=float, default=250, help="log nothing at least this close (default %(default)s)")
    s.set_defaults(run=hide_home)
    sub.add_parser("stop", help="end it").set_defaults(run=lambda a: unit.stop_unit(UNIT))
    s = sub.add_parser("run", help="the service itself, in the foreground")
    s.add_argument("--backpack", action="store_true", help="hear with the backpack, which TRANSMITS probe requests")
    s.set_defaults(run=run)
    sub.add_parser("status", help="what it has so far").set_defaults(run=status)
    sub.add_parser("trips", help="past trips").set_defaults(run=trips)
    s = sub.add_parser("export", help="write a trip as a WiGLE file. Uploading it is up to you")
    s.add_argument("trip", type=int)
    s.set_defaults(run=export)
    s = sub.add_parser("delete", help="delete a trip")
    s.add_argument("trip", type=int)
    s.add_argument("--yes", action="store_true", help="do not ask")
    s.set_defaults(run=delete)
    args = p.parse_args(argv)
    try:
        return args.run(args)
    except DeviceError as e:
        print(f"windrf: {e}", file=sys.stderr)
        return 1
