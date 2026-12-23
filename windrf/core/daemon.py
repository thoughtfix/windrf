"""A program that came with its own system service, and the power rail its radio needs."""
import subprocess
import time
from pathlib import Path

from . import DeviceError, power
from .service import socket_path


def wait(ready, seconds):
    end = time.monotonic() + seconds
    while not ready():
        if time.monotonic() > end:
            return False
        time.sleep(0.2)
    return True


class Daemon:
    """part: such as "planes". clash: {service: name} of those that want the same radio."""

    def __init__(self, part, unit, rail, clash=()):
        self.part, self.unit, self.rail, self.clash = part, unit, rail, dict(clash)

    @property
    def mark(self):
        """Exists while this part is the one that turned the rail on. A reboot removes it."""
        return Path(socket_path(f"windrf-{self.part}")).with_suffix(".rail")

    def running(self, unit=None):
        return subprocess.run(["systemctl", "is-active", "--quiet", unit or self.unit]).returncode == 0

    def order(self, what):
        """Starts or stops it. A system service needs sudo. Never waits for a password."""
        r = subprocess.run(["sudo", "-n", "systemctl", what, self.unit], capture_output=True, text=True)
        if r.returncode:
            raise DeviceError(f"cannot {what} {self.unit}. Try: sudo systemctl {what} {self.unit}. {r.stderr.strip()}".strip())

    def start(self, before=lambda: None, after=lambda: None):
        """False if it ran already. before() and after() raise DeviceError if the radio or program is not right."""
        if self.running():
            return False
        for unit, name in self.clash.items():
            if self.running(unit):
                raise DeviceError(f"turn off {name} first. It has the {self.rail}")
        if power.is_on(self.rail) is False:
            power.switch(self.rail, True)
            self.mark.touch()
        try:
            before()
            self.order("start")
            after()
        except BaseException:
            if self.running():
                self.order("stop")
            self.rail_off()
            raise
        return True

    def stop(self):
        """False if it was not running."""
        was = self.running()
        if was:
            self.order("stop")
        self.rail_off()
        return was

    def rail_off(self):
        if self.mark.exists():
            power.switch(self.rail, False)
            self.mark.unlink()


USB = Path("/sys/bus/usb/devices")
SDR_IDS = ("0bda:2832", "0bda:2838")


def sdr_there():
    for d in USB.glob("*/idVendor"):
        try:
            if f"{d.read_text().strip()}:{(d.parent / 'idProduct').read_text().strip()}" in SDR_IDS:
                return True
        except OSError:
            pass
    return False


def need_sdr():
    if not wait(sdr_there, 10):
        raise DeviceError("the SDR did not appear on USB")
