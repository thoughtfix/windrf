"""One function per radio. Each returns a Result and transmits nothing.

`level` is the strongest signal in dBm (or dB over the noise for the SDR). It is compared with
the saved one to catch an antenna that has come loose.
"""
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from ..core.protocol import PROTO_VERSION, WINGMAN, parse
from ..core.sensor import Sensor
from ..core import DeviceError
from ..core.service import Client

OK, WARN, FAIL, SKIP = "OK", "WARN", "FAIL", "SKIP"


@dataclass
class Result:
    state: str
    detail: str
    level: float = None


def run(*cmd, timeout=15):
    return subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout)


def service_using(*units):
    """The first of these system services that is running, or None."""
    for u in units:
        if run("systemctl", "is-active", "--quiet", u).returncode == 0:
            return u
    return None


# ---------------------------------------------------------------- ESP32-C5


def c5():
    if Client.alive("windrf-fud"):
        s = Client("windrf-fud").ask("state")
        if not s["sensor_on"]:
            return Result(FAIL, "windrf-fud is running but has no sensor")
        return Result(SKIP, f"in use by windrf-fud, which hears {len(s['networks'])} networks")
    with Sensor() as s:
        wifi, ble, hello, lines, damaged = {}, {}, None, 0, 0

        def until(done, seconds):
            nonlocal hello, lines, damaged
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                line = s.readline()
                ev = parse(line)
                lines += bool(line)
                if ev is None:
                    damaged += bool(line)
                    continue
                if ev.kind == "H":
                    hello = ev.fields
                elif ev.kind == "A":
                    wifi[ev.mac] = ev.rssi
                elif ev.kind == "B":
                    ble[ev.mac] = ev.rssi
                if done(ev):
                    return True
            return False

        def bad_link():
            """A few damaged lines can happen while the port opens. More means a bad connection."""
            if damaged > 3 and damaged * 20 > lines:
                return Result(FAIL, f"{damaged} of {lines} lines damaged. Check its USB cable and plug")

        if not until(lambda ev: ev.kind == "H", 8):
            return bad_link() or Result(FAIL, "Wingman is not answering. Run bin/windrf-flash wingman MAC")
        if hello[0] not in WINGMAN or int(hello[2]) != PROTO_VERSION:
            return Result(FAIL, "Wingman does not match this WindRF. Run bin/windrf-flash wingman MAC")
        # Cleared last, so nothing heard on another antenna counts.
        for cmd in ("antenna ext", "band 2", "guard off", "clear"):
            s.send(cmd)
            if not until(lambda ev, cmd=cmd: ev.kind == "K" and ev.fields == [cmd], 5):
                return bad_link() or Result(FAIL, f"did not accept {cmd!r}")
        wifi.clear()
        ble.clear()
        until(lambda ev: False, 8)
        s.send("list")
        if not until(lambda ev: ev.kind == "N", 5):
            return bad_link() or Result(FAIL, "no list of networks")
        if bad_link():
            return bad_link()
    best = max(wifi.values(), default=None)
    text = f"2.4 GHz {len(wifi)} networks" + (f", best {best} dBm" if wifi else "") + f". BLE {len(ble)} devices"
    return Result(OK if wifi and ble else WARN, text, best)


# ---------------------------------------------------------------- SDR


def sweep_peak(csv):
    """dB between the strongest and the middle bin of an rtl_power sweep, and its MHz."""
    bins = []
    for row in csv.splitlines():
        f = row.split(",")
        low, step = float(f[2]), float(f[4])
        bins += [(float(v), low + i * step) for i, v in enumerate(f[6:]) if "nan" not in v]
    if not bins:
        return None
    top, at = max(bins)
    return top - sorted(b[0] for b in bins)[len(bins) // 2], at / 1e6


def sdr():
    busy = service_using("readsb")
    if busy:
        return Result(SKIP, f"in use by {busy}")
    end = time.monotonic() + 10
    while not any(p.read_text().strip() == "0bda" for p in Path("/sys/bus/usb/devices").glob("*/idVendor")):
        if time.monotonic() > end:
            return Result(FAIL, "not on USB")
        time.sleep(0.2)
    r = run("rtl_power", "-f", "88M:108M:100k", "-i", "3", "-1", "-", timeout=40)
    if "usb_claim_interface" in r.stderr:
        return Result(SKIP, "in use by another program")
    peak = sweep_peak(r.stdout) if r.returncode == 0 else None
    if peak is None:
        return Result(FAIL, (r.stderr.strip().splitlines() or ["no samples"])[-1][:60])
    db, mhz = peak
    return Result(OK if db >= 10 else WARN, f"FM broadcast {db:.0f} dB over noise at {mhz:.1f} MHz", round(db))


# ---------------------------------------------------------------- LoRa


def lora():
    """SX1262: identity, receive mode, and the background level at the local mesh frequency."""
    busy = service_using("meshtasticd")
    if busy:
        return Result(SKIP, f"in use by {busy}")
    import spidev

    def pin(*a):
        return run("pinctrl", *a).stdout

    def send(*data):
        end = time.monotonic() + 2
        while "| hi" in pin("get", "24"):
            if time.monotonic() > end:
                raise TimeoutError
        return spi.xfer2(list(data))

    spi = spidev.SpiDev()
    spi.open(1, 0)
    spi.max_speed_hz = 2000000
    try:
        pin("set", "24", "ip")
        pin("set", "25", "op", "dl")             # reset
        time.sleep(0.002)
        pin("set", "25", "dh")
        time.sleep(0.01)
        if bytes(send(0x1D, 0x07, 0x40, 0, 0, 0)[4:]) != b"\x14\x24":
            return Result(FAIL, "the SX1262 does not answer")
        hz = 913125000                           # Meshtastic US, Medium-Fast default slot
        send(0x80, 0)                            # standby
        send(0x97, 2, 0, 1, 0x40)                # crystal supply on DIO3, 1.8 V
        send(0x07, 0, 0)                         # forget the error from starting without that supply
        send(0x89, 0x7F)                         # calibrate
        send(0x98, 0xE1, 0xE9)                   # image calibration, 902 to 928 MHz
        send(0x9D, 1)                            # DIO2 drives the antenna switch
        send(0x8A, 1)                            # LoRa
        send(0x86, *int(hz * 2**25 / 32e6).to_bytes(4, "big"))
        send(0x8B, 9, 5, 1, 0)                   # SF9, 250 kHz, 4/5
        errors = bytes(send(0x17, 0, 0, 0)[2:])
        send(0x82, 0xFF, 0xFF, 0xFF)             # receive until told otherwise
        time.sleep(0.05)
        mode = send(0xC0, 0)[1] >> 4 & 7
        noise = sorted(-send(0x15, 0, 0)[2] / 2 for _ in range(30))[15]
        send(0x80, 0)
        if errors != b"\0\0" or mode != 5:
            return Result(FAIL, f"would not receive (mode {mode}, errors {errors.hex()})")
        return Result(OK, f"receiving at {hz / 1e6:.3f} MHz, background {noise:.0f} dBm")
    except TimeoutError:
        return Result(FAIL, "the SX1262 stays busy")
    finally:
        spi.close()
        pin("set", "24", "no", "pd")
        pin("set", "25", "no", "pd")


# ---------------------------------------------------------------- GPS


def nmea(line):
    """Fields of a sentence with a good checksum, or None."""
    m = re.fullmatch(r"\$([^*]+)\*([0-9A-Fa-f]{2})", line.strip())
    if not m:
        return None
    x = 0
    for c in m.group(1):
        x ^= ord(c)
    return m.group(1).split(",") if x == int(m.group(2), 16) else None


def gps():
    """Reports satellites and fix. Never the position."""
    busy = service_using("gpsd", "meshtasticd")
    if busy:
        return Result(SKIP, f"in use by {busy}")
    import serial
    good, fix, sats, snr, antenna = 0, False, {}, [], ""
    with serial.Serial("/dev/ttyAMA0", 9600, timeout=0.5) as port:
        end = time.monotonic() + 6
        while time.monotonic() < end:
            f = nmea(port.readline().decode("ascii", "replace"))
            if not f:
                continue
            good += 1
            kind = f[0][2:]
            if kind == "RMC" and len(f) > 2:
                fix = f[2] == "A"
            elif kind == "GSV" and len(f) > 3:
                sats[f[0][:2]] = int(f[3] or 0)
                snr += [int(v) for v in f[7::4] if v.isdigit()]
            elif kind == "TXT" and "ANTENNA" in f[-1]:
                antenna = f[-1].lower()
    if not good:
        return Result(FAIL, "no data")
    return Result(OK if fix else WARN, f"{'fix' if fix else 'talking, no fix'}, {sum(sats.values())} satellites"
                  + (f", {antenna}" if antenna else ""), max(snr, default=None))


# ---------------------------------------------------------------- the Pi's own


def wifi():
    out = run("iw", "dev", "wlan0", "link")
    if out.returncode:
        return Result(FAIL, "no wlan0")
    m = re.search(r"signal: (-?\d+)", out.stdout)
    f = re.search(r"freq: (\d+)", out.stdout)
    if not m:
        return Result(WARN, "working, not connected")
    return Result(OK, f"connected at {int(f.group(1)) / 1000:.3f} GHz, {m.group(1)} dBm", int(m.group(1)))


def bluetooth():
    """Only whether it is there and on: listening needs root, and a normal search transmits."""
    out = run("hciconfig", "hci0")
    if out.returncode:
        return Result(FAIL, "no hci0")
    return Result(OK, "on (reception not tested)") if "UP RUNNING" in out.stdout else Result(WARN, "there, but off")


def ethernet():
    base = Path("/sys/class/net/eth0")
    if not base.exists():
        return Result(FAIL, "no eth0")
    try:
        if (base / "carrier").read_text().strip() != "1":
            return Result(SKIP, "no cable")
        speed = int((base / "speed").read_text())
    except OSError:
        return Result(SKIP, "turned off")
    return Result(OK if speed >= 1000 else WARN, f"{speed} Mb/s")


# name: (check, rail it needs, unit of its level)
CHECKS = {"c5": (c5, "USB", "dBm"), "sdr": (sdr, "SDR", "dB"), "lora": (lora, "LORA", ""), "gps": (gps, "GPS", "dB"),
          "wifi": (wifi, None, "dBm"), "bluetooth": (bluetooth, None, ""), "ethernet": (ethernet, None, "")}


def guarded(check):
    """A broken check is a failed radio, not a crash."""
    try:
        return check()
    except (DeviceError, OSError, ImportError, ValueError, subprocess.SubprocessError) as e:
        return Result(FAIL, str(e)[:60] or type(e).__name__)
