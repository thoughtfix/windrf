"""The parts a user can turn on and off, and what each is doing. Nothing here starts by itself."""
import shutil
import subprocess
import threading
from pathlib import Path

from ..core import DeviceError, power
from ..core.daemon import sdr_there
from ..core.sensor import MAC_FILE as SENSOR, ports
from ..core.service import Client

BIN = Path(__file__).resolve().parents[2] / "bin"
WAIT_S = 60


def service_on(name):
    return lambda: Client.alive(name)


def planes_on():
    from ..planes.cli import running
    return running()


def sdr_on():
    from ..sdr.cli import running
    return running()


def mesh_on():
    from ..mesh.cli import running
    return running()


# What a part lacks on this machine, in words, or "". Not every Pi has every radio or program.

def installed(name):
    return shutil.which(name, path="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin") is not None


def on_usb(mac_file, name, how):
    """A board on USB that WindRF knows by its address. With its power off, it cannot be seen, so it gets the benefit of the doubt."""
    try:
        mac = mac_file.read_text().strip().lower()
    except OSError:
        return how
    return "" if mac in ports() or power.is_on("USB") is False else f"{name} is not plugged in"


def no_sensor():
    return on_usb(SENSOR, "the ESP32-C5", "no sensor set up yet: bin/windrf-flash companion MAC, or Test for RF devices in Settings")


def no_detect():
    """Either board will do."""
    return no_sensor() and no_backpack() and "needs a board on USB: FUD-Firmware on a StickS3 or Cardputer ADV, or an ESP32-C5 with esp32-c5-companion"


def no_backpack():
    """Any board but the sensor may be one. It says so itself once the Backpack is on."""
    try:
        sensor = SENSOR.read_text().strip().lower()
    except OSError:
        sensor = None
    return "" if set(ports()) - {sensor} or power.is_on("USB") is False else "no FUD board on USB. Plug in a StickS3 or Cardputer ADV with FUD-Firmware"


def no_gps():
    return "" if installed("gpsd") else "gpsd is not installed"


def no_wardrive():
    """A FUD board can do it alone, if it has a GPS. Only its start can tell."""
    return no_backpack() and ((why := no_sensor()) and f"needs an ESP32-C5, or a FUD board: {why}" or no_gps())


def wardrive_on_air():
    from ..wardrive.service import on_air
    return on_air() and "without an ESP32-C5, the backpack sends Wi-Fi probe requests on every channel during a trip"


def no_sdr():
    return "" if sdr_there() or power.is_on("SDR") is False else "no SDR on USB"


def no_planes():
    return no_sdr() if installed("readsb") and Path("/usr/local/share/tar1090/html").is_dir() else "readsb and tar1090 are not installed: ./install.sh add planes"


def no_listen():
    return no_sdr() if installed("openwebrx") else "OpenWebRX+ is not installed: ./install.sh add sdr"


def no_mesh():
    return "" if installed("meshtasticd") else "meshtasticd is not installed: ./install.sh add mesh"


class Part:
    """name: the command is bin/windrf-<name>, with start and stop. uses: radios only one part can have.
    transmits: what it sends, in words, or "". A function when it depends. lacks: says what is missing here, or ""."""

    def __init__(self, name, title, what, alive, uses=(), transmits=False, lacks=lambda: ""):
        self.name, self.title, self.what, self.alive = name, title, what, alive
        self.uses, self.sends, self.lacks = set(uses), transmits, lacks
        self.busy, self.problem = "", ""

    @property
    def transmits(self):
        return (self.sends() if callable(self.sends) else self.sends) or ""

    def command(self, what):
        return [str(BIN / f"windrf-{self.name}"), what]

    def state(self):
        on = self.alive()
        return {"name": self.name, "title": self.title, "what": self.what, "on": on, "missing": "" if on or self.busy else self.lacks(), "busy": self.busy,
                "problem": self.problem, "transmits": self.transmits, "uses": sorted(self.uses)}


def all_parts():
    return [
        Part("fud", "Detect", "cameras, trackers, drones, hacker gadgets, Wi-Fi attacks", service_on("windrf-fud"), lacks=no_detect),
        Part("backpack", "Backpack", "a StickS3 or Cardputer with FUD-Firmware. With an RF pack also 433 MHz, jamming and waterfalls", service_on("windrf-backpack"), ["FUD board"], lacks=no_backpack),
        Part("gps", "GPS", "where you are", service_on("windrf-gps"), ["GPS"], lacks=no_gps),
        Part("wardrive", "Wardrive", "logs networks with their place. Needs a GPS, and Detect or the Backpack", service_on("windrf-wardrive"), transmits=wardrive_on_air, lacks=no_wardrive),
        Part("planes", "Planes", "aircraft overhead, on a map", planes_on, ["SDR"], lacks=no_planes),
        Part("sdr", "Listen", "radio on this screen or at your desk. Tune anything up to 1.7 GHz", sdr_on, ["SDR"], lacks=no_listen),
        Part("mesh", "Mesh", "Meshtastic chat. Announces your node on the air", mesh_on, ["LoRa"], transmits="it announces this machine to others on the air", lacks=no_mesh),
    ]


class Parts:
    def __init__(self, parts=None, run=subprocess.run):
        self.parts = {p.name: p for p in (all_parts() if parts is None else parts)}
        self.run, self.lock = run, threading.Lock()

    def state(self):
        return [p.state() for p in self.parts.values()]

    def in_the_way(self, part):
        """Running parts that hold a radio this one needs."""
        return [p.title for p in self.parts.values() if p is not part and p.uses & part.uses and p.alive()]

    def switch(self, name, on, sure=False, replace=False):
        """Starts or stops a part in the background. Asks for sure when it would transmit. With replace, parts that hold
        the same radio are stopped first."""
        part = self.parts.get(name)
        if not part or not isinstance(on, bool):
            raise DeviceError("no such part")
        if on and part.transmits and sure is not True:
            raise DeviceError(f"{part.title} transmits. Confirm it first")
        if on and (lack := part.lacks()):
            raise DeviceError(f"{part.title} cannot run here: {lack}")
        other = self.in_the_way(part) if on else []
        if other and replace is not True:
            raise DeviceError(f"turn off {', '.join(other)} first. It has the {', '.join(sorted(part.uses))}")
        with self.lock:
            if part.busy:
                raise DeviceError(f"{part.title} is still {part.busy}")
            part.busy, part.problem = "starting" if on else "stopping", ""
        first = [p for p in self.parts.values() if p.title in other]
        job = threading.Thread(target=self.work, args=(part, on, first), daemon=True)
        job.start()
        return job

    def work(self, part, on, first=()):
        for p in first:
            p.busy = "stopping"
            self.work(p, False)
            if p.problem or p.alive():
                part.problem, part.busy = f"{p.title} did not stop", ""
                return
        try:
            r = self.run(part.command("start" if on else "stop"), capture_output=True, text=True, timeout=WAIT_S, stdin=subprocess.DEVNULL)
            if r.returncode:
                part.problem = (r.stderr or r.stdout).strip().splitlines()[-1].removeprefix("windrf: ") if (r.stderr or r.stdout).strip() else "it failed"
        except (OSError, subprocess.TimeoutExpired) as e:
            part.problem = f"it did not answer: {type(e).__name__}"
        finally:
            part.busy = ""


def battery():
    """(percent, charging), or None."""
    for d in Path("/sys/class/power_supply").glob("*battery*"):
        try:
            return int((d / "capacity").read_text()), (d / "status").read_text().strip() in ("Charging", "Full")
        except (OSError, ValueError):
            pass
    return None
