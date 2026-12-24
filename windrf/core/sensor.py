"""Finds and powers the sensor: an ESP32 board running Wingman, today an ESP32-C5."""
import re
import time
from pathlib import Path

from . import CONFIG, DeviceError, power

MAC_FILE = CONFIG / "c5-mac"          # written by bin/windrf-flash wingman, or Test for RF devices
BY_ID = Path("/dev/serial/by-id")


def ports():
    """{mac: port}. Every Espressif board with built-in USB looks alike except for its MAC."""
    out = {}
    for p in BY_ID.glob("usb-Espressif_USB_JTAG_serial_debug_unit_*"):
        m = re.search(r"unit_([0-9A-Fa-f:]{17})-", p.name)
        if m:
            out[m.group(1).lower()] = str(p)
    return out


def find_port():
    found = ports()
    if MAC_FILE.exists():
        return found.get(MAC_FILE.read_text().strip().lower())
    return None


class Sensor:
    """The sensor's serial port. Powers the USB rail if needed and puts it back after.

    Starts fresh, unless backlog is wanted: then what the sensor kept while nobody read comes first.
    """

    def __init__(self, port=None, keep_power=False, backlog=False):
        self.port, self.keep_power, self.switched, self.ser = port, keep_power, False, None
        self.buf, self.fresh = b"", backlog
        self.settings, self.greeted = {}, False

    def __enter__(self):
        import serial
        if not self.port and not MAC_FILE.exists():
            raise DeviceError("no sensor set up yet. Flash a board with bin/windrf-flash wingman MAC, or choose one in Settings, Test for RF devices")
        if not self.port and power.is_on("USB") is False:
            power.switch("USB", True)
            self.switched = True
        try:
            end = time.monotonic() + 12
            while True:
                port = self.port or find_port()
                try:
                    if port:
                        s = serial.Serial()
                        s.port, s.baudrate, s.timeout, s.exclusive = port, 115200, 0.1, True
                        # DTR off while RTS is on restarts the chip. Opening turns both on, so
                        # RTS has to go off first.
                        s.dtr, s.rts = True, False
                        s.open()
                        s.dtr = False
                        self.ser = s
                        break
                except (serial.SerialException, OSError) as e:
                    if time.monotonic() > end:
                        raise DeviceError(f"cannot open the sensor: {e}") from e
                if time.monotonic() > end:
                    raise DeviceError("the sensor did not appear on USB")
                time.sleep(0.1)
            if not self.fresh:
                self.send("clear")
            self.send("hello")
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *_):
        if self.ser:
            self.ser.close()
            self.ser = None
        if self.switched and not self.keep_power:
            power.switch("USB", False)

    def send(self, cmd):
        if cmd.split()[0] in ("band", "antenna", "scan", "guard"):
            self.settings[cmd.split()[0]] = cmd
        self.ser.write(f"\n{cmd}\n".encode())

    def readline(self):
        """A whole line, or "" when nothing came in time."""
        import serial
        try:
            self.buf += self.ser.readline()      # may time out part way through a line
        except (serial.SerialException, OSError) as e:
            raise DeviceError(f"lost the sensor: {e}") from e
        if not self.buf.endswith(b"\n"):
            return ""
        line, self.buf = self.buf, b""
        line = line.decode("latin-1")
        if line.startswith("$H,"):
            if self.greeted:                     # it restarted by itself, and forgot its settings
                for cmd in list(self.settings.values()):
                    self.send(cmd)
            self.greeted = True
        if not self.fresh:                       # left over from before
            self.fresh = line.startswith(("$K,clear*", "$H,"))
            return line if line.startswith("$H,") else ""
        return line
