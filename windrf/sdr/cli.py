"""windrf-sdr: shell commands. OpenWebRX+ does the listening and has the page. This turns it on and off."""
import argparse
import json
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

from .. import __version__
from ..core import DeviceError
from ..core.daemon import Daemon, need_sdr, wait
from . import rate

ADDRESS = "127.0.0.1", 8073
INSTALLED = Path("/usr/bin/openwebrx")
SETTINGS = Path("/var/lib/openwebrx/settings.json")
BOOKMARKS = Path("/var/lib/openwebrx/bookmarks.json")
OURS = Path(__file__).with_name("settings.json")
DAEMON = Daemon("sdr", "openwebrx", "SDR", {"readsb": "Planes"})


def running():
    return DAEMON.running()


def answers():
    try:
        with urllib.request.urlopen(f"http://{ADDRESS[0]}:{ADDRESS[1]}/", timeout=2) as r:
            return r.status == 200
    except OSError:
        return False


def settle():
    """Gives a fresh install our bands. Settings someone made are never touched."""
    try:
        if json.loads(SETTINGS.read_text() or "{}"):
            return
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        raise DeviceError(f"cannot read {SETTINGS}: {e}") from e
    put(SETTINGS, bands())


def put(path, data):
    """OpenWebRX+'s files belong to it."""
    with tempfile.NamedTemporaryFile("w", suffix=".json") as f:
        json.dump(data, f, indent=4)
        f.flush()
        r = subprocess.run(["sudo", "-n", "install", "-o", "openwebrx", "-g", "openwebrx", "-m", "644", f.name, str(path)], capture_output=True, text=True)
    if r.returncode:
        raise DeviceError(f"cannot write {path}: {r.stderr.strip()}")


def bring_in(args):
    from . import bookmarks
    try:
        marks = bookmarks.read(Path(args.file).read_text())
    except OSError as e:
        raise DeviceError(f"cannot read {args.file}: {e.strerror}") from None
    settle()
    try:
        have = json.loads(BOOKMARKS.read_text() or "[]") if BOOKMARKS.exists() else []
        settings = json.loads(SETTINGS.read_text())
    except (OSError, ValueError) as e:
        raise DeviceError(f"cannot read OpenWebRX+'s settings: {e}") from None
    added, skipped, new = bookmarks.merge(marks, have, settings)
    put(BOOKMARKS, have)
    if new:
        put(SETTINGS, settings)
    print(f"{len(added)} bookmarks added" + (f", {len(skipped)} below 24 MHz left out: this SDR cannot tune them" if skipped else ""))
    for name in new:
        print(f"new band: {name}")
    if running():
        print("turn Listen off and on to see them")
    return 0


def bands():
    """OpenWebRX+ settings: settings.json, with its short list of bands written out."""
    s = json.loads(OURS.read_text())
    s["sdrs"]["rtlsdr"]["profiles"] = {
        key: {"name": name, "center_freq": center, "samp_rate": 2400000, "start_freq": start, "start_mod": mode, "tuning_step": str(step)}
        for key, name, center, start, mode, step in s.pop("bands")}
    return s


def start(args):
    if not INSTALLED.exists():
        raise DeviceError("OpenWebRX+ is not installed. windrf/sdr/README.md says how")

    def before():
        need_sdr()
        settle()
        rate.apply(lambda: json.loads(SETTINGS.read_text()), lambda s: put(SETTINGS, s))

    def after():
        if not wait(answers, 30):
            raise DeviceError("OpenWebRX+ does not answer")
    print("the radio is on. Listen in windrf-home" if DAEMON.start(before, after) else "already running")
    return 0


def stop(args):
    print("stopped" if DAEMON.stop() else "not running")
    return 0


def set_rate(args):
    if args.rate is None:
        print(f"{rate.mss(rate.chosen())}. Choices: {', '.join(rate.mss(r) for r in rate.RATES)}")
        return 0
    r = rate.choose(round(float(args.rate) * 1e6) if float(args.rate) < 100 else args.rate)
    print(f"Listen uses {rate.mss(r)} from its next start" + (". Turn it off and on to use it now" if running() else ""))
    if r > rate.DEFAULT:
        print(rate.WARNING)
    return 0


def status(args):
    print("on. Listen in windrf-home" if running() else "off")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="windrf-sdr", description="Turns the web SDR on and off. It only listens.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, do, text in (("start", start, "power the SDR and start OpenWebRX+"), ("stop", stop, "stop it, and the SDR if this started it"), ("status", status, "on or off")):
        sub.add_parser(name, help=text).set_defaults(run=do)
    s = sub.add_parser("rate", help="samples a second for Listen: 1 MS/s unless you choose more")
    s.add_argument("rate", nargs="?", help="in MS/s: 1, 1.2, 1.6, 2.048 or 2.4")
    s.set_defaults(run=set_rate)
    s = sub.add_parser("import", help="bring in bookmarks from SDR++ (its frequency_manager_config.json)")
    s.add_argument("file")
    s.set_defaults(run=bring_in)
    args = p.parse_args(argv)
    try:
        return args.run(args)
    except DeviceError as e:
        print(f"windrf: {e}", file=sys.stderr)
        return 1
