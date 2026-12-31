"""The serial link to a board running FUD-Firmware: its PC link, protocol 1, and companion mode on the same port.

Adapted from examples/pc-link/fudlink.py in FUD-Firmware. docs/pc-link.md there describes each line,
and docs/companion.md the other mode: lines that start with "@", told here as kinds that do.
"""
import os
import re
import subprocess
import time

from ..core import CONFIG, IW, DeviceError, boards, node, power
from ..core.protocol import checksum
from ..core.sensor import MAC_FILE as SENSOR_FILE, ports

PROTOCOL = 1
KEEP_ALIVE_S = 3            # the board lets go after 10 silent seconds
SILENT_S = 15
APPEAR_S = 10
BANDS = ("24", "433", "915")
MAC_FILE = CONFIG / "backpack-mac"      # only for when there are several: which one goes first
ASKS = 3                    # a board that never answers is left alone after this many, until it is plugged in again
BOOT_S = 8                  # for a board whose power was just switched on


text = node.text


def country():
    """Where the Pi's own Wi-Fi is set to be, for the channels a companion may use. "01", the whole world, if it is not set."""
    try:
        out = subprocess.run([IW, "reg", "get"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return "01"
    m = re.search(r"^country ([A-Z]{2}):", out, re.M)
    return m[1] if m else "01"


def parse(line):
    """(kind, fields by name), or None for the board's ordinary log, a damaged line or an unknown kind."""
    said = node.parse(line)
    if said:
        return "@" + said[0], said[1]
    start, star = line.rfind("$"), line.rfind("*")
    if start < 0 or star < start:
        return None
    body = line[start + 1:star]
    try:
        if int(line[star + 1:star + 3], 16) != checksum(body):
            return None
        kind, *f = body.split(",")
        if kind == "H":
            return kind, {"firmware": f[1], "protocol": int(f[2]), "board": f[3], "cc1101": f[4] == "1", "nrf24": f[5] == "1",
                          "abilities": f[6].split("+") if len(f) > 6 and f[6] else []}      # older FUD leaves it out
        if kind == "S":
            return kind, {"uptime": int(f[0]), "free": int(f[1]), "lowest_free": int(f[2]), "lost": int(f[3]), "radios": f[4],
                          "battery": int(f[5]), "waterfall": BANDS[int(f[6])] if int(f[6]) >= 0 else None}
        if kind == "D":
            return kind, {"key": f[0], "src": f[1], "cat": f[2], "conf": f[3], "rssi": int(f[4]), "active": f[5] == "1",
                          "by_name": f[6] == "1", "label": text(f[7]), "name": text(f[8])}
        if kind == "F":
            return kind, {"channel": int(f[0]), "deauths": int(f[1]), "disassocs": int(f[2])}
        if kind == "J":
            return kind, {"busy": int(f[0]), "channels": int(f[1])}
        if kind == "G":
            return kind, {"peak": int(f[0]), "floor": int(f[1]), "strong": int(f[2])}
        if kind == "P":
            if f[0] != "1":
                return kind, {"fix": None, "sats": int(f[5] or 0)}
            return kind, {"sats": int(f[5]), "fix": {"lat": float(f[1]), "lon": float(f[2]), "alt": float(f[3]), "accuracy": float(f[4]),
                                                     "time": int(f[6]) if f[6] else None}}
        if kind == "W":
            return kind, {"band": f[0], "first_khz": int(f[1]), "last_khz": int(f[2]), "levels": [int(c) for c in f[3]]}
        if kind == "K":
            return kind, {"command": f[0]}
        if kind == "E":
            return kind, {"command": text(f[0])}
    except (ValueError, IndexError):
        pass
    return None


def saved(file):
    return file.read_text().strip().lower() if file.exists() else None


def chosen():
    """The MAC address of the board that goes first, or None. Any other FUD board does when it is not there."""
    return saved(MAC_FILE)


def preferred():
    """The same, but only while it is on USB."""
    mac = chosen()
    return mac if mac in ports() else None


def candidates():
    """{mac: port} of every board that may be a backpack, the chosen one first. Never the sensor."""
    first, sensor = chosen(), saved(SENSOR_FILE)
    return {mac: port for mac, port in sorted(ports().items(), key=lambda x: (x[0] != first, x[0])) if mac != sensor}


def plugged(port):
    """Changes when the board is plugged in again."""
    try:
        s = os.lstat(port)
        return s.st_ino, s.st_ctime_ns
    except OSError:
        return None


_asked = {}                 # mac: (plugged in when, times asked in vain)


def find(wait=boards.WAIT_S):
    """(mac, port, those before it that are not FUD boards) of the first board that says it runs FUD-Firmware."""
    passed, problem, there = set(), "", candidates()
    for mac, port in there.items():
        now = plugged(port)
        when, tries = _asked.get(mac, (None, 0))
        if when != now:
            tries = 0
        if tries < ASKS or mac == chosen():
            try:
                said = boards.ask(port, wait=wait)
            except DeviceError as e:            # another program has it, or it just left: not its answer
                problem = str(e)
                continue
            if said and said["runs"] == "FUD-Firmware":
                _asked.pop(mac, None)
                return mac, port, passed
            _asked[mac] = now, ASKS if said else tries + 1
        passed.add(mac)
    if problem:
        raise DeviceError(f"a board on USB could not be asked what it is: {problem}")
    if there:
        raise DeviceError("no board on USB says it runs FUD-Firmware")
    raise DeviceError("no FUD board on USB. Plug in a StickS3 or Cardputer ADV with FUD-Firmware")


def choose(mac):
    """Remembers which board goes first when there are several. Never the sensor."""
    mac = mac.strip().lower()
    if mac == saved(SENSOR_FILE):
        raise DeviceError("that board is the sensor, not a backpack")
    if mac not in ports():
        raise DeviceError("no such board on USB. Run windrf-backpack use, without an address, to list them")
    MAC_FILE.parent.mkdir(parents=True, exist_ok=True)
    MAC_FILE.write_text(mac + "\n")


class Link:
    """The serial port of a board that says it runs FUD-Firmware, whichever is plugged in. With a sensor set up it leaves the USB rail alone, since the sensor is on it
    too. Without one it powers the rail if needed, and puts it back after."""

    def __init__(self):
        self.ser, self.buf, self.beat, self.heard, self.mac, self.switched = None, b"", 0, 0, None, False
        self.passed = set()         # boards that were asked first and are not FUD boards
        self.told = False           # a companion command went out

    def __enter__(self):
        import serial
        try:
            self.open(serial)
        except BaseException:
            self.power_off()
            raise
        return self

    def open(self, serial):
        here = lambda: chosen() in ports() if chosen() else bool(candidates())
        if not here() and not saved(SENSOR_FILE) and power.is_on("USB") is False:
            power.switch("USB", True)
            self.switched = True
            end = time.monotonic() + APPEAR_S
            while not here() and time.monotonic() < end:
                time.sleep(0.1)
        self.mac, port, self.passed = find(BOOT_S if self.switched else boards.WAIT_S)
        s = self.ser = serial.Serial()
        s.port, s.baudrate, s.timeout, s.write_timeout, s.exclusive = port, 115200, 0.1, 2, True
        s.dtr, s.rts = True, False        # RTS on while DTR is off would restart the board
        try:
            s.open()
            s.dtr = False
        except (serial.SerialException, OSError) as e:
            s.close()
            raise DeviceError(f"cannot open the backpack: {e}") from e
        self.heard = time.monotonic()

    def power_off(self):
        if self.switched:
            power.switch("USB", False)
            self.switched = False

    def __exit__(self, *_):
        try:
            if self.told:
                self.tell(node.command("STOP"))
            self.send("off")
            self.ser.flush()
        except (DeviceError, OSError):
            pass
        self.ser.close()
        self.power_off()

    def send(self, command):
        """on, off, wf 24|433|915|off, radios all|cycle"""
        self._write(f"link {command}\n".encode())

    def tell(self, line):
        """A command of companion mode, made by core.node."""
        self.told = True
        self._write(line)

    def _write(self, line):
        import serial
        try:
            self.ser.write(line)
        except (serial.SerialException, OSError) as e:
            raise DeviceError("lost the backpack") from e

    def read(self):
        """One message, or None if nothing came within a tenth of a second. Call it often: it also
        keeps the link up."""
        import serial
        now = time.monotonic()
        if now - self.beat > KEEP_ALIVE_S:
            self.beat = now
            self.send("on")
        try:
            self.buf += self.ser.readline()     # may end part way through a line
        except (serial.SerialException, OSError) as e:
            raise DeviceError("lost the backpack") from e
        msg = None
        if self.buf.endswith(b"\n"):
            msg, self.buf = parse(self.buf.decode("latin-1").strip()), b""
        if msg:
            self.heard = now
        elif now - self.heard > SILENT_S:
            raise DeviceError("the board does not answer. Is it FUD-Firmware with the PC link?")
        return msg
