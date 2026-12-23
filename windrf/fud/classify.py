"""Matches what the radios heard against FUD's signatures.

The rules follow FUD-Firmware (thoughtfix, GPL-3.0): bleMatch, scanWifiOnce, beaconScan and
deauthJudge in its main.cpp. Keep them in step when FUD changes.
"""
import json
import re
from collections import deque
from dataclasses import dataclass
from pathlib import Path

SIGS = json.loads((Path(__file__).parent / "data/signatures.json").read_text())

APPLE = 0x004C
FINDMY_TYPE = 0x12
# What sends Apple's Find My message: bits 4 and 5 of its status byte, as AirGuard (seemoo-lab) reads them.
FINDMY_KINDS = ("Apple dev", "AirTag", "FindMy tag", "AirPods")
FINDMY_TAGS = ("AirTag", "FindMy tag")
META_COMPANIES = (0x01AB, 0x0D53)
META_SVC = 0xFD5F
FLIPPER_SVCS = (0x3081, 0x3082, 0x3083)
FMDN_SVC = 0xFEAA
FLOCK_UUID128 = bytes.fromhex("e8ccbb38953246a89fe51814df172e6f")
SKIMMER_NAMES = ("hc-03", "hc-05", "hc-06", "rn42", "bt04-a")
PWN_ADDR = bytes.fromhex("deadbeefdead")

# wifi_auth_mode_t
AUTH = {0: "OPEN", 1: "WEP", 2: "WPA", 3: "WPA2", 4: "WPA/2", 5: "ENT", 6: "WPA3", 7: "WPA2/3", 8: "WAPI", 9: "OWE"}
AUTH_OPEN = 0
WEAK_AUTH = (0, 1, 2)


@dataclass
class Hit:
    key: str
    cat: str            # tracker camera drone hackdev attack subghz
    label: str
    name: str = ""
    rssi: int = 0
    src: str = "B"
    conf: str = "M"     # H M L
    active: bool = False        # alarms until acknowledged
    ssid_based: bool = False
    bundle: bool = False        # AirTags hop addresses: shown as one row
    via: str = ""               # "backpack" if the sensor did not hear it itself

    @property
    def can_ignore(self):
        """Every attack of a kind shares one key, so ignoring one would silence them all."""
        return not self.key.startswith(("deauth:", "jam:"))


def clean(raw: bytes) -> str:
    """Names come from strangers: drop anything that could drive the terminal."""
    return "".join(c for c in raw.decode("utf-8", "replace") if c.isprintable())


class Adv:
    """The parts of a BLE advertisement the rules need."""

    def __init__(self, data: bytes):
        self.name, self.mfg = "", b""
        self.uuid16, self.uuid128, self.svc_data = set(), set(), []
        i = 0
        while i + 1 < len(data):
            n = data[i]
            if n == 0 or i + 1 + n > len(data):
                break
            t, v = data[i + 1], data[i + 2:i + 1 + n]
            if t in (0x02, 0x03):
                self.uuid16.update(int.from_bytes(v[k:k + 2], "little") for k in range(0, len(v) - 1, 2))
            elif t in (0x06, 0x07):
                self.uuid128.update(v[k:k + 16][::-1] for k in range(0, len(v) - 15, 16))
            elif t == 0x09 or (t == 0x08 and not self.name):
                self.name = clean(v)
            elif t == 0x16 and len(v) >= 2:
                self.svc_data.append((int.from_bytes(v[:2], "little"), v[2:]))
            elif t == 0xFF and not self.mfg:
                self.mfg = v
            i += 1 + n

    @property
    def company(self):
        return int.from_bytes(self.mfg[:2], "little") if len(self.mfg) >= 2 else None

    def has_svc(self, u):
        return u in self.uuid16 or any(s == u for s, _ in self.svc_data)


def match_findmy(mfg):
    """Every iPhone and Mac sends the short form while its owner is near, so only tags count then. The
    long form means it is away from its owner."""
    if len(mfg) < 5:
        return None
    label = FINDMY_KINDS[mfg[4] >> 4 & 3]
    return ("tracker", label, "H", False) if mfg[3] > 3 or label in FINDMY_TAGS else None


def match_ble(adv: Adv):
    """(cat, label, conf, active) or None."""
    low = adv.name.lower()
    if any(adv.has_svc(u) for u in FLIPPER_SVCS):
        return "hackdev", "Flipper", "H", True
    if "Flipper" in adv.name:
        return "hackdev", "Flipper", "M", True
    if adv.company in META_COMPANIES and adv.has_svc(META_SVC):
        return "camera", "Meta glass", "H", False
    if adv.company == APPLE and len(adv.mfg) >= 3 and adv.mfg[2] == FINDMY_TYPE:
        return match_findmy(adv.mfg)
    if any(s == FMDN_SVC and d[:1] in (b"\x40", b"\x41") for s, d in adv.svc_data):
        return "tracker", "GoogleFMD", "M", False
    if FLOCK_UUID128 in adv.uuid128:
        return "camera", "Flock", "H", False
    for s in SIGS["ble"]:
        if (s["service"] is None or adv.has_svc(s["service"])) and (s["company"] is None or s["company"] == adv.company):
            return s["cat"], s["label"], s["conf"], False
    if not low:
        return None
    if any(w in low for w in ("flock", "penguin", "pigvision")) or re.fullmatch(r"FS-[0-9A-Fa-f]{4,12}", adv.name):
        return "camera", "Flock", "M", False
    if re.fullmatch(r"[0-9]{10}", adv.name):
        return "camera", "Flock?", "L", False
    if "bodyworn" in low:
        return "camera", "BodyWorn", "M", False
    if "axon" in low:
        return "camera", "Axon", "M", False
    if low in SKIMMER_NAMES:
        return "hackdev", "Skimmer", "M", False
    return None


def classify_ble(ev, adv=None):
    adv = adv or Adv(ev.data)
    m = match_ble(adv)
    if not m:
        return None
    cat, label, conf, active = m
    return Hit(ev.mac.hex(), cat, label, adv.name, ev.rssi, "B", conf, active, bundle=label in FINDMY_TAGS)


def classify_networks(aps):
    """aps: the A events of one scan. Yields hits."""
    modes = {}
    for ap in aps:
        modes.setdefault(ap.data, set()).add(ap.a == AUTH_OPEN)
    for ap in aps:
        if not ap.data:
            continue
        name, low, key = clean(ap.data), ap.data.lower(), ap.mac.hex()
        # Evil twin: one name both open and secured. WPA2 next to WPA3 is normal.
        if len(modes[ap.data]) == 2:
            yield Hit("ssid:" + ap.data.hex(), "attack", "evil twin", name, ap.rssi, "W", "M", ssid_based=True)
            continue
        if low.startswith(b"pwned"):
            yield Hit(key, "hackdev", "pwned", name, ap.rssi, "W", "H", True, ssid_based=True)
            continue
        if low == b"flock":
            yield Hit(key, "camera", "Flock", name, ap.rssi, "W", "M", ssid_based=True)
            continue
        sig = next((s for s in SIGS["ssid"] if low.startswith(s["prefix"].lower().encode())), None)
        if sig:
            yield Hit(key, sig["cat"], sig["label"], name, ap.rssi, "W", "M", sig["active"], ssid_based=True)
            continue
        sig = SIGS["oui"].get(key[:6])
        if sig:
            yield Hit(key, sig["cat"], sig["label"], name, ap.rssi, "W", sig["conf"])


def classify_frame(ev):
    """Drone Remote ID and Pwnagotchi frames. The sensor already picked them out."""
    key, sub = ev.mac.hex(), ev.a
    if sub == 8:
        if ev.mac == PWN_ADDR or b"pwnd_tot" in ev.data:
            m = re.search(rb'"name"[ :]*"([^"]{1,23})"', ev.data)
            return Hit(key, "hackdev", "Pwnagotchi", clean(m.group(1)) if m else "pwnagotchi", ev.rssi, "W", "H", True)
        return Hit(key, "drone", "RemoteID", "Wi-Fi beacon", ev.rssi, "W")
    if sub == 13:
        return Hit(key, "drone", "RemoteID", "Wi-Fi NAN", ev.rssi, "W")
    return None


class DeauthJudge:
    """FUD-Firmware's tiers, for each network on its own: a fast flood alarms, a steady trickle alarms
    lower, a few are logged. A radio repeats an unanswered frame by itself, so repeats count once."""

    WINDOW_S, WINDOW_ALARM = 7, 10
    MINUTE_S, MINUTE_ALARM, MINUTE_LOG = 60, 15, 3
    RAW_ALARM = 40               # in WINDOW_S, everything counted: no honest network does that

    def __init__(self):
        self.seen = deque()      # (time, {network: frames}, all frames)
        self.sent = {}           # (sender, target, number): when, to know repeats
        self.heard = []          # (network, is it a repeat) for each frame of this channel visit
        self.last = None         # most recent deauth frame
        self.pwn = False         # one from the Pwnagotchi address came since the last visit ended

    def frame(self, ev, t=0):
        self.last = ev
        self.pwn = self.pwn or ev.mac == PWN_ADDR
        net, again = "", False
        if len(ev.data) >= 24:
            net, frame = ev.data[16:22].hex(), (ev.mac, ev.data[4:10], ev.data[22:24])
            # Only with the retry flag: attack tools may use one number for everything.
            again = bool(ev.data[1] & 0x08) and t - self.sent.get(frame, -self.WINDOW_S) < self.WINDOW_S
            self.sent[frame] = t
        self.heard.append((net, again))

    def visit(self, t, ch, count):
        while self.seen and t - self.seen[0][0] >= self.MINUTE_S:
            self.seen.popleft()
        self.sent = {f: at for f, at in self.sent.items() if t - at < self.WINDOW_S}
        heard, self.heard = self.heard, []
        pwn, self.pwn = self.pwn, False
        if not count:
            return None
        # The sensor sends the first few frames whole and counts the rest, which are shared out alike.
        nets = {}
        for net, again in heard or [("", False)]:
            nets[net] = nets.get(net, 0) + (not again)
        share = max(count / len(heard), 1) if heard else count
        self.seen.append((t, {net: n * share for net, n in nets.items()}, count))
        burst, minute = {}, {}
        for at, frames, _ in self.seen:
            for net, n in frames.items():
                minute[net] = minute.get(net, 0) + n
                if t - at < self.WINDOW_S:
                    burst[net] = burst.get(net, 0) + n
        raw = sum(n for at, _, n in self.seen if t - at < self.WINDOW_S)
        ev = self.last
        # Sources are usually spoofed: one entry per tier, not one per fake address.
        who = ev.mac.hex()[:6] if ev else "?"
        reason = int.from_bytes(ev.data[24:26], "little") if ev and len(ev.data) >= 26 else 0
        cast = " broadcast" if ev and ev.data[4:10] == b"\xff" * 6 else ""
        name = f"{round(max(minute.values()))}/min ch{ch} from {who} reason {reason}{cast}"
        rssi = ev.rssi if ev else 0
        if pwn:                  # nothing honest uses that address, so one is enough
            return Hit("deauth:flood", "attack", "deauth", "Pwnagotchi " + name, rssi, "W", "H", True)
        fast = max(burst.values()) >= self.WINDOW_ALARM or raw >= self.RAW_ALARM
        if fast or max(minute.values()) >= self.MINUTE_ALARM:
            return Hit("deauth:flood", "attack", "deauth", name, rssi, "W", "H" if fast else "M", True)
        if sum(minute.values()) >= self.MINUTE_LOG:
            return Hit("deauth:few", "attack", "deauths", name, rssi, "W", "L")
        return None


class Places:
    """Tells places apart without GPS, by the strongest access points around."""

    def __init__(self):
        self.ref, self.low, self.number, self.known = set(), 0, 0, False

    def update(self, aps):
        now = {ap.mac for ap in sorted(aps, key=lambda a: -a.rssi)[:12]}
        if len(now) < 3:
            return
        if not self.ref:
            self.ref, self.known = now, True
            return
        if len(now & self.ref) * 4 > len(now):
            self.low = 0
            return
        self.low += 1
        if self.low >= 2:        # two scans running
            self.ref, self.low = now, 0
            self.number += 1

