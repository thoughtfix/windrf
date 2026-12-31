"""windrf-backpack: shell commands."""
import argparse
import sys
import time

from .. import __version__
from ..core import DeviceError, boards
from ..core.service import Client, socket_path
from . import service
from .api import API, COMMANDS, UNIT, Backpack
from .link import BANDS, choose

HEAT = (17, 19, 27, 39, 46, 226, 214, 202, 196)      # quiet to loud, 256-color terminal


def use(args):
    if args.mac:
        choose(args.mac)
        print("ok" + (", in a few seconds" if Client.alive(UNIT) else ". Now: windrf-backpack start"))
        return 0
    found = boards.look()
    for b in found:
        print(boards.describe(b))
    if not found:
        print("no boards on USB")
    elif sum(b["runs"] == "FUD-Firmware" for b in found) > 1:
        print("Several run FUD-Firmware. To put another first: windrf-backpack use ADDRESS")
    return 0


def describe(s):
    """The state as lines of text, for status and for screens."""
    if not s["connected"]:
        return [s["problem"] or "not connected"]
    b, st, r = s["board"], s["status"], s["readings"]
    out = [f"{boards.title(b)}, FUD {b['firmware']}"]
    if st:
        out.append(f"up {st['uptime'] // 60}m, battery {st['battery']}%, {st['free'] // 1024} KB free, {st['lost']} lines lost")
    if s["waterfall"]:
        out.append("its detection is PAUSED while a waterfall shows")
    if s.get("scanning"):
        out.append("scanning for the computer: it TRANSMITS probe requests")
    if s.get("gps"):
        g = s["gps"]
        out.append(f"GPS: a position, good to {g['fix']['accuracy']:.0f} m, {g['sats']} satellites" if g["fix"] else f"GPS: no position yet, {g['sats']} satellites")
    if "busy24" in r:
        out.append(f"2.4 GHz: {r['busy24']['busy']} of {r['busy24']['channels']} channels busy")
    if "sub433" in r:
        out.append(f"433 MHz: strongest {r['sub433']['peak']} dBm, quietest {r['sub433']['floor']} dBm")
    if "wifi" in r:
        out.append(f"Wi-Fi: {r['wifi']['deauths']} deauths, {r['wifi']['disassocs']} disassociations in its last round")
    return out


def status(args):
    if not Client.alive(UNIT):
        print("not running. Start it with: windrf-backpack start")
        return 0
    print(*describe(Backpack().state()), sep="\n")
    return 0


def watch(args):
    b, after, end = Backpack(), 0, time.monotonic() + (args.seconds or float("inf"))
    while time.monotonic() < end:
        for d in b.heard(after)["rows"]:
            after = d["n"]
            print(f"{time.strftime('%H:%M:%S', time.localtime(d['t']))} {'!' if d['active'] else ' '} {d['cat']} {d['label'][:12]:12} "
                  f"{d['rssi']:4} dBm  {d['conf']}  {d['key']}  {d['name']}", flush=True)
        time.sleep(0.5)
    return 0


def waterfall(args):
    b, after, end = Backpack(), 0, time.monotonic() + (args.seconds or float("inf"))
    print("the board's detection is paused until this ends", file=sys.stderr)
    color = sys.stdout.isatty()
    while time.monotonic() < end:
        for r in b.waterfall(args.band, after)["rows"]:
            if not after:
                a, z = f"{r['first_khz'] / 1000:g} MHz", f"{r['last_khz'] / 1000:g} MHz"
                print(a + z.rjust(len(r["levels"]) - len(a)))
            after = r["n"]
            print("".join(f"\x1b[48;5;{HEAT[v]}m " for v in r["levels"]) + "\x1b[0m" if color else
                  "".join(" .:-=+*#@"[v] for v in r["levels"]), flush=True)
        time.sleep(0.1)
    return 0


def api(args):
    print(f"windrf-backpack service API {API}. One JSON object per line on {socket_path(UNIT)}")
    for name, (takes, does) in COMMANDS.items():
        print(f"  {name:9} {takes:12} {does}")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="windrf-backpack", description="Reads a StickS3 or Cardputer ADV that runs FUD-Firmware.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("use", help="list the boards on USB, or say which goes first when there are several")
    s.add_argument("mac", nargs="?", metavar="ADDRESS")
    s.set_defaults(run=use)
    sub.add_parser("start", help="read it in the background").set_defaults(run=service.start)
    sub.add_parser("stop", help="stop that").set_defaults(run=service.stop)
    sub.add_parser("run", help="the service itself, in the foreground").set_defaults(run=service.run)
    sub.add_parser("status", help="the board and its latest readings").set_defaults(run=status)
    s = sub.add_parser("watch", help="detections as they come")
    s.add_argument("--seconds", type=float, help="stop after this long")
    s.set_defaults(run=watch)
    s = sub.add_parser("waterfall", help="show a waterfall. The board's detection pauses meanwhile")
    s.add_argument("band", choices=BANDS)
    s.add_argument("--seconds", type=float, help="stop after this long")
    s.set_defaults(run=waterfall)
    sub.add_parser("api", help="what other programs can ask the service").set_defaults(run=api)
    args = p.parse_args(argv)
    try:
        return args.run(args)
    except DeviceError as e:
        print(f"windrf: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0
