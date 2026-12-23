"""Adds what the backpack hears (windrf-backpack, a board with FUD-Firmware) to the sensor's own detections, or stands in for it."""
import sys

from ..backpack.api import UNIT, Backpack
from ..core import DeviceError
from ..core.service import Client
from .classify import Hit
from .detections import MAYBE

CATS = {"TRK": "tracker", "CAM": "camera", "DRN": "drone", "SUB": "subghz", "HAK": "hackdev", "ATK": "attack"}
LABELS = {"2.4 jam": "jam:24", "deauth": "deauth:backpack", "subghz": "sub433"}     # FUD gives these fixed numbers
ASK_S, RETRY_S = 1, 5


def to_hit(d):
    """One of the backpack's rows as a Hit, or None for what WindRF does not take from it."""
    cat, label, name = CATS.get(d["cat"]), d["label"], d["name"]
    if cat is None or label == "deauths":       # a few frames are normal, and the attack watch counts them
        return None
    key = "ssid:" + name.encode().hex() if label == "evil twin" else LABELS.get(label, d["key"])
    tag = label == "AirTag"
    return Hit(key, cat, MAYBE if tag else label, "" if tag else name, d["rssi"], d["src"], "L" if tag else d["conf"], d["active"],
               ssid_based=d["by_name"], bundle=tag, via="backpack")


def follow(stopping, take, tell):
    """Runs until stopped. take([(time, hit)]) gets what is new. tell(None, or whether it has a board and its
    kind) says how the backpack is. Not having one is normal."""
    while not stopping.is_set():
        pack = None
        try:
            if Client.alive(UNIT):
                pack, after = Backpack(), 0
                while not stopping.is_set():
                    got = pack.heard(after)
                    after = got["n"]
                    take([(d["t"], h) for d in got["rows"] for h in [to_hit(d)] if h])
                    tell({"connected": got["connected"], "board": got["board"]})
                    stopping.wait(ASK_S)
        except (DeviceError, LookupError, TypeError, ValueError) as e:     # also an answer that makes no sense
            print(f"backpack: {e!r}", file=sys.stderr, flush=True)
        finally:
            if pack:
                pack.close()
        tell(None)
        stopping.wait(RETRY_S)
