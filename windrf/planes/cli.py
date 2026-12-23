"""windrf-planes: shell commands. readsb decodes, tar1090 shows. This turns them on and off."""
import argparse
import json
import sys
import time
from pathlib import Path

from .. import __version__
from ..core import DeviceError
from ..core.daemon import Daemon, need_sdr, wait

AIRCRAFT = Path("/run/readsb/aircraft.json")
DAEMON = Daemon("planes", "readsb", "SDR", {"openwebrx": "Listen"})


def running():
    return DAEMON.running()


def fresh():
    """aircraft.json is written every second while the decoder has the SDR."""
    try:
        return time.time() - AIRCRAFT.stat().st_mtime < 5
    except OSError:
        return False


def decoding():
    if not wait(lambda: running() and fresh(), 15):
        raise DeviceError("the decoder cannot use the SDR. Does another program have it?")


def start(args):
    print("listening for planes" if DAEMON.start(need_sdr, decoding) else "already running")
    return 0


def stop(args):
    print("stopped" if DAEMON.stop() else "not running")
    return 0


def aircraft():
    """What is heard now, strongest first."""
    if not running() or not fresh():
        return []
    try:
        rows = json.loads(AIRCRAFT.read_text())["aircraft"]
    except (OSError, ValueError, KeyError):
        return []
    return sorted(rows, key=lambda a: -a.get("rssi", -99))


def status(args):
    if not running():
        print("not running. Start it with: windrf-planes start")
        return 0
    rows = aircraft()
    print(f"listening, {len(rows)} aircraft")
    for a in rows:
        name = "".join(c for c in a.get("flight", "") if c.isprintable()).strip() or a.get("hex", "?")
        print(f"{name:9} {a.get('alt_baro', '?')!s:>7} ft {a.get('gs', '?')!s:>6} kt  {a.get('rssi', '?')} dBFS")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="windrf-planes", description="Turns aircraft tracking on and off. Uses readsb and tar1090.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("start", help="power the SDR and start the decoder").set_defaults(run=start)
    sub.add_parser("stop", help="stop it, and the SDR if this started it").set_defaults(run=stop)
    sub.add_parser("status", help="aircraft heard now").set_defaults(run=status)
    args = p.parse_args(argv)
    try:
        return args.run(args)
    except DeviceError as e:
        print(f"windrf: {e}", file=sys.stderr)
        return 1
