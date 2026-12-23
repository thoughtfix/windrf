"""Power rails of the HackerGadgets AIO v2 board. All are off after a boot.

Other Pis have the same pins, wired to who knows what. So nothing here touches a pin unless that board is there."""
import shutil
import subprocess

from . import CONFIG, DeviceError

BOARD_FILE = CONFIG / "board"           # "aio-v2" or "none", for when the guess is wrong

GPIO = {"GPS": 27, "LORA": 16, "SDR": 7, "USB": 23}


def known():
    """Whether this is an AIO v2 board. It cannot be asked, so its own tool being installed is the sign."""
    try:
        return BOARD_FILE.read_text().strip().lower() == "aio-v2"
    except OSError:
        return shutil.which("aiov2_ctl", path="/usr/local/bin:/usr/bin") is not None


def is_on(rail):
    """True, False, or None when this is not an AIO v2 board."""
    if not known():
        return None
    try:
        out = subprocess.run(["pinctrl", "get", str(GPIO[rail])], capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    return "| hi" in out


def switch(rail, on):
    """Sets the pin itself. "aiov2_ctl LORA on" also starts meshtasticd, which transmits."""
    if not known():
        raise DeviceError("no AIO v2 board here, so its power pins are left alone")
    subprocess.run(["pinctrl", "set", str(GPIO[rail]), "op", "dh" if on else "dl"],
                   capture_output=True, check=True, timeout=20)


class Rails:
    """Turns on the rails that are off, and turns the same ones off again at the end."""

    def __init__(self, *rails):
        self.rails, self.switched = rails, []

    def __enter__(self):
        try:
            for r in self.rails:
                if is_on(r) is False:
                    switch(r, True)
                    self.switched.append(r)
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *_):
        while self.switched:
            switch(self.switched.pop(), False)
