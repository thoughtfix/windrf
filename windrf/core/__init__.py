"""What every part shares: settings, errors, power rails, and how parts talk to each other.
"""
from pathlib import Path

CONFIG = Path.home() / ".config/windrf"


class DeviceError(Exception):
    """Something the user can act on. Commands print it and stop."""
