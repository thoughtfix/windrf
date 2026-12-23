"""windrf-mesh: shell commands. meshtasticd does the work, and transmits. This only turns it on and off."""
import argparse
import socket
import sys

from .. import __version__
from ..core import DeviceError
from ..core.daemon import Daemon, wait

DAEMON = Daemon("mesh", "meshtasticd", "LORA")


def running():
    return DAEMON.running()


def page():
    """Its page takes a moment. Without one it still works, so this only waits."""
    def there():
        with socket.socket() as s:
            return s.connect_ex(("127.0.0.1", 443)) == 0
    wait(there, 15)


def start(args):
    print("Meshtastic is on. It transmits: it announces this node to others" if DAEMON.start(after=page) else "already running")
    return 0


def stop(args):
    print("stopped" if DAEMON.stop() else "not running")
    return 0


def status(args):
    print("on, transmitting when it has something to say" if running() else "off")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="windrf-mesh", description="Turns Meshtastic on and off. While on, it transmits.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, do, text in (("start", start, "turn it on. This transmits"), ("stop", stop, "turn it off"), ("status", status, "on or off")):
        sub.add_parser(name, help=text).set_defaults(run=do)
    args = p.parse_args(argv)
    try:
        return args.run(args)
    except DeviceError as e:
        print(f"windrf: {e}", file=sys.stderr)
        return 1
