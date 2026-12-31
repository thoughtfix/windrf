"""Finds and powers the sensor: an ESP32-C5 board running esp32-c5-companion. companion.py does the talking."""
import re
import time
from pathlib import Path

from . import CONFIG, DeviceError, node, power
from .companion import Companion

MAC_FILE = CONFIG / "c5-mac"          # written by bin/windrf-flash companion, or Test for RF devices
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
    """The sensor's serial port, as a stream of records. Powers the USB rail if needed and puts it back after. The board
    scans while this is open, and is told to stop at the end."""

    def __init__(self, port=None, keep_power=False):
        self.port, self.keep_power, self.switched, self.ser = port, keep_power, False, None
        self.buf, self.ready = b"", []
        self.board = Companion()

    def __enter__(self):
        import serial
        if not self.port and not MAC_FILE.exists():
            raise DeviceError("no sensor set up yet. Flash a board with bin/windrf-flash companion MAC, or choose one in Settings, Test for RF devices")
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
            from ..backpack.link import country
            self.board.country = country()
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *_):
        if self.ser:
            try:
                self.ser.write(node.command("STOP"))
            except OSError:                      # unplugged: serial's own errors are OSErrors too
                pass
            self.ser.close()
            self.ser = None
        if self.switched and not self.keep_power:
            power.switch("USB", False)

    def send(self, cmd):
        """A setting or a question, as records.md lists them."""
        self.ready += self.board.command(cmd, time.monotonic())
        self.flush()

    def flush(self):
        try:
            while self.board.out:
                self.ser.write(self.board.out.pop(0))
        except OSError as e:
            raise DeviceError(f"lost the sensor: {e}") from e

    def readline(self):
        """One record, or "" when nothing came in time."""
        if self.ready:
            return self.ready.pop(0)
        now = time.monotonic()
        self.ready += self.board.tick(now)
        self.flush()
        try:
            self.buf += self.ser.readline()      # may time out part way through a line
        except OSError as e:
            raise DeviceError(f"lost the sensor: {e}") from e
        if self.buf.endswith(b"\n"):
            line, self.buf = self.buf, b""
            self.ready += self.board.take(line.decode("latin-1").strip(), now)
            self.flush()
        return self.ready.pop(0) if self.ready else ""
