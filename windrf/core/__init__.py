"""What every part shares: settings, errors, power rails, and how parts talk to each other.
"""
import shutil
from pathlib import Path

CONFIG = Path.home() / ".config/windrf"
IW = shutil.which("iw") or "/usr/sbin/iw"       # not on the search path of every login, such as over SSH


class DeviceError(Exception):
    """Something the user can act on. Commands print it and stop."""
