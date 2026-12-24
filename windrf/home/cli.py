"""windrf-home: shell command."""
import argparse
import os
import shutil
import signal
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

from .. import __version__
from ..core import DeviceError
from . import auth
from .server import Home, PORT, addresses, serve

DATA = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
ICON = """[Desktop Entry]
Type=Application
Name=WindRF
Comment=Radio tools
Exec="{exe}"
Icon={icon}
Categories=HamRadio;Network;
Keywords=radio;sdr;wifi;bluetooth;detect;
StartupWMClass=windrf-home
"""


def window(url):
    """A browser window without tabs or an address bar, with a profile of its own."""
    browser = shutil.which("chromium") or shutil.which("chromium-browser")
    if not browser:
        raise DeviceError("chromium is missing. Use --no-window and open the address yourself")
    return subprocess.Popen([browser, f"--app={url}", f"--user-data-dir={DATA / 'windrf/browser'}", "--start-maximized", "--no-first-run",
                             "--no-default-browser-check", "--password-store=basic", "--class=windrf-home"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def running(port):
    """True if a windrf-home already answers on this port, here."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as r:
            return b"<title>WindRF" in r.read(4096)
    except OSError:
        return False


def again(port):
    """WindRF is open already: one more window onto it, with a key it takes once."""
    w = window(f"http://127.0.0.1:{port}/#{auth.leave_key()}")
    w.wait()
    return 0


def icon():
    """The menu entry, and an icon on the desktop if there is one."""
    here = Path(__file__).resolve()
    text = ICON.format(exe=here.parents[2] / "bin/windrf-home", icon=here.parent / "web/icon.svg")
    f = DATA / "applications/windrf-home.desktop"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text)
    print("WindRF is in the menu now")
    out = subprocess.run(["xdg-user-dir", "DESKTOP"], capture_output=True, text=True).stdout.strip() if shutil.which("xdg-user-dir") else ""
    desk = Path(out or Path.home() / "Desktop")
    if desk.is_dir() and desk != Path.home():
        d = desk / "windrf-home.desktop"
        d.write_text(text)
        d.chmod(0o755)
        # The desktop asks before running a launcher it does not trust; this marks ours, where gio is there.
        if shutil.which("gio"):
            subprocess.run(["gio", "set", str(d), "metadata::trusted", "true"], capture_output=True)
        print(f"and on the desktop, {d}")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="windrf-home", description="Every part in one window. Parts you turn on keep running after it closes.")
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("--lan", action="store_true", help="also let other computers on the network in, with a code")
    p.add_argument("--no-window", action="store_true", help="only the server, until Ctrl+C")
    p.add_argument("--port", type=int, default=PORT)
    p.add_argument("--icon", action="store_true", help="put WindRF in the menu and on the desktop, and exit")
    args = p.parse_args(argv)
    done = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, lambda *_: done.set())
    try:
        if args.icon:
            return icon()
        if not args.no_window and running(args.port):
            if args.lan:
                print("windrf-home is open already: turn remote access on in its Settings", file=sys.stderr)
            return again(args.port)
        home = Home(lan=args.lan)
        servers = serve(home, args.port)
        url = f"http://127.0.0.1:{args.port}/#{home.door.once}"
        if args.lan:
            print("from another computer:", *addresses(), sep="\n  ")
            print(f"code: {home.door.code}")
        if args.no_window:
            print(f"here, once: {url}", flush=True)
            done.wait()
        else:
            w = window(url)
            while w.poll() is None and not done.wait(0.5):
                pass
            if w.poll() is None:
                w.terminate()
        home.stopping.set()
        home.terminal.stop()
        home.let_in(False)
        for s in servers:
            s.shutdown()
        return 0
    except DeviceError as e:
        print(f"windrf: {e}", file=sys.stderr)
        return 1
