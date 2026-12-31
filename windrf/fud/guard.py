"""Chooses the channel the sensor guards: the one your own network is on."""
import re
import subprocess

from ..core import IW


def own_network():
    """(name, channel) of the Wi-Fi the Pi is on, or None."""
    try:
        out = subprocess.run([IW, "dev", "wlan0", "link"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    ssid, freq = re.search(r"^\s*SSID: (.*)$", out, re.M), re.search(r"freq: (\d+)", out)
    if not ssid or not freq:
        return None
    mhz = int(freq.group(1))
    # iw writes unusual bytes as \\xNN
    name = re.sub(rb"\\x([0-9a-f]{2})", lambda m: bytes([int(m.group(1), 16)]), ssid.group(1).encode())
    return name, 14 if mhz == 2484 else (mhz - 2407) // 5 if mhz < 3000 else (mhz - 5000) // 5


def allowed(ch, band):
    return band == "all" or (ch > 14) == (band == "5")


class Guard:
    def __init__(self, on=True, look=own_network):
        self.on, self.look, self.own = on, look, None

    def choose(self, networks, band):
        """The Pi's own channel. If the sensor does not listen on that band, the same network's
        strongest access point that it does hear. 0 for none."""
        own = self.look()
        self.own = own[0] if own else None
        if not own or not self.on:
            return 0
        name, ch = own
        if allowed(ch, band):
            return ch
        same = [a for a in networks if a.data == name and allowed(a.ch, band)]
        return max(same, key=lambda a: a.rssi).ch if same else 0

    def command(self, engine):
        """What to send the sensor, or None if it already does the right thing."""
        s = engine.status or []
        want = self.choose(engine.networks, s[6] if len(s) > 6 else "2")
        engine.attacks.own = self.own
        now = int(s[9]) if len(s) > 9 else 0
        if want == now:
            return None
        return f"guard {want}" if want else "guard off"
