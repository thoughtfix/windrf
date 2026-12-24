"""The serial link to a board running FUD-Firmware: its PC link, protocol 1.

Adapted from examples/pc-link/fudlink.py in FUD-Firmware. docs/pc-link.md there describes each line.
"""
import time

from ..core import CONFIG, DeviceError, power
from ..core.protocol import checksum
from ..core.sensor import MAC_FILE as SENSOR_FILE, ports

PROTOCOL = 1
KEEP_ALIVE_S = 3            # the board lets go after 10 silent seconds
SILENT_S = 15
APPEAR_S = 10
BANDS = ("24", "433", "915")
MAC_FILE = CONFIG / "backpack-mac"


def text(hexed):
    """Names come from strangers: drop anything that could drive a terminal."""
    return "".join(c for c in bytes.fromhex(hexed).decode("utf-8", "replace") if c.isprintable())


def parse(line):
    """(kind, fields by name), or None for the board's ordinary log, a damaged line or an unknown kind."""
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
    """The MAC address of the board to use, or None."""
    return saved(MAC_FILE)


def choose(mac):
    """Remembers which board to use. Never the sensor: the two look alike on USB."""
    mac = mac.strip().lower()
    if mac == saved(SENSOR_FILE):
        raise DeviceError("that board is the sensor, running Wingman, not a backpack")
    if mac not in ports():
        raise DeviceError("no such board on USB. Run windrf-backpack use, without an address, to list them")
    MAC_FILE.parent.mkdir(parents=True, exist_ok=True)
    MAC_FILE.write_text(mac + "\n")


class Link:
    """The board's serial port. With a sensor set up it leaves the USB rail alone, since the sensor is on it
    too. Without one it powers the rail if needed, and puts it back after."""

    def __init__(self):
        self.ser, self.buf, self.beat, self.heard, self.mac, self.switched = None, b"", 0, 0, None, False

    def __enter__(self):
        import serial
        self.mac = chosen()
        if not self.mac:
            raise DeviceError("no backpack chosen. Run windrf-backpack use")
        if self.mac == saved(SENSOR_FILE):
            raise DeviceError("that board is the sensor, running Wingman. Run windrf-backpack use")
        try:
            self.open(serial)
        except BaseException:
            self.power_off()
            raise
        return self

    def open(self, serial):
        if not saved(SENSOR_FILE) and power.is_on("USB") is False:
            power.switch("USB", True)
            self.switched = True
            end = time.monotonic() + APPEAR_S
            while self.mac not in ports() and time.monotonic() < end:
                time.sleep(0.1)
        port = ports().get(self.mac)
        if not port:
            raise DeviceError("the backpack is not on USB")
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
            self.send("off")
            self.ser.flush()
        except (DeviceError, OSError):
            pass
        self.ser.close()
        self.power_off()

    def send(self, command):
        """on, off, wf 24|433|915|off, radios all|cycle"""
        import serial
        try:
            self.ser.write(f"link {command}\n".encode())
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
