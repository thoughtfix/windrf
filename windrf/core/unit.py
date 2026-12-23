"""Background services as systemd user units, one per part, named after it.

Nothing starts with the Pi: the user turns a part on when they want it."""
import os
import shutil
import subprocess
import time
from pathlib import Path

from . import DeviceError
from .service import Client, socket_path

UNITS = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "systemd/user"


def quoted(args):
    """A command line for a unit file."""
    return " ".join('"' + str(a).replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$") + '"' for a in args)


def systemctl(*what):
    r = subprocess.run(["systemctl", "--user", *what], capture_output=True, text=True)
    if r.returncode:
        raise DeviceError(r.stderr.strip() or f"systemctl {what[0]} failed")


def write_unit(name, about, command, once=(), lasting=None, passing=None):
    """The unit file stays, with these options. What is in once goes in a file that a reboot removes,
    so it never comes back by itself."""
    unit = Path(lasting or UNITS) / f"{name}.service"
    extra = Path(passing or Path(socket_path(name)).parent / "systemd/user") / f"{name}.service.d/once.conf"
    unit.parent.mkdir(parents=True, exist_ok=True)
    unit.write_text(f"""# Written by {name} start, again each time.
[Unit]
Description={about}
StartLimitIntervalSec=0

[Service]
ExecStart={quoted(command)}
Restart=on-failure
RestartSec=5
KillMode=mixed
TimeoutStopSec=30
""")
    extra.unlink(missing_ok=True)
    if once:
        extra.parent.mkdir(parents=True, exist_ok=True)
        extra.write_text(f"[Service]\nExecStart=\nExecStart={quoted([*command, *once])}\n")


def start_unit(name, about, command, once=(), missing="no device yet"):
    """Writes the unit, starts it and waits until the service has its device."""
    if Client.alive(name):
        print("already running")
        return 0
    if not shutil.which("systemctl"):
        raise DeviceError(f"systemd is missing. Use {name} run instead")
    write_unit(name, about, command, once)
    systemctl("daemon-reload")
    systemctl("start", name)
    end = time.monotonic() + 20
    while time.monotonic() < end:
        try:
            c = Client(name)
            connected = c.ask("state")["connected"]
            c.close()
            if connected:
                print(f"running. See it with: {name} watch")
                return 0
        except DeviceError:
            pass
        time.sleep(0.2)
    raise DeviceError(f"{missing}. Check: journalctl --user -u {name}")


def stop_unit(name):
    if not Client.alive(name):
        print("not running")
        return 0
    r = subprocess.run(["systemctl", "--user", "stop", name], capture_output=True, text=True)
    if Client.alive(name):
        raise DeviceError(r.stderr.strip() or f"still running. Was it started with {name} run?")
    print("stopped")
    return 0
