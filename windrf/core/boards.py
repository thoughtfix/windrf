"""What radio boards are on USB, what each runs, and what it can do. Each board says so itself.

An ESP32 board with FUD-Firmware or the WindRF sensor firmware answers a question with a hello line. Both kinds are
asked: each ignores the other's question. Nothing asked makes a board transmit, and a FUD board goes back to what it
was doing at once. A board that a WindRF service already reads is not opened: the service answers for it.
"""
import subprocess
import time

from . import DeviceError, power
from .protocol import checksum
from .sensor import MAC_FILE as SENSOR_FILE, ports

WAIT_S = 3                                    # FUD answers "link on" at once, the sensor "hello" within a second
AGAIN_S = 0.8
ASK = b"link on\nhello\n"
SDRS = {"0bda:2838": "RTL-SDR", "0bda:2832": "RTL-SDR"}
C5 = ["wifi", "wifi5", "ble"]                 # the sensor: 2.4 and 5 GHz Wi-Fi, and Bluetooth LE
NAMES = {"StickS3": "M5StickS3", "CardputerADV": "Cardputer ADV"}      # FUD's board names, as people say them
APPEAR_S = 8                                  # a board on a rail just switched on: USB, then its firmware


def hello(line):
    """What a hello line says about its board, or None for any other line."""
    start, star = line.rfind("$"), line.rfind("*")
    if start < 0 or star < start:
        return None
    body = line[start + 1:star]
    try:
        if int(line[star + 1:star + 3], 16) != checksum(body):
            return None
    except ValueError:
        return None
    f = body.split(",")
    if len(f) >= 7 and f[:2] == ["H", "fud"]:
        if len(f) > 7 and f[7]:
            can = f[7].split("+")
        else:                                 # FUD before it said: only what the old fields tell
            can = ["wifi", "ble"] + (["cc1101", "433", "915"] if f[5] == "1" else []) + (["nrf24"] if f[6] == "1" else [])
        return {"runs": "FUD-Firmware", "firmware": f[2], "board": f[4], "abilities": can}
    if len(f) >= 7 and f[:2] == ["H", "windrf-c5"]:
        return {"runs": "WindRF sensor", "firmware": f[2], "board": "XIAO ESP32-C5" if f[6] == "xiao" else "ESP32-C5-Zero", "abilities": C5}
    return None


def ask(port, serial=None, wait=WAIT_S):
    """The hello of the board on port, or None if it answers neither. DeviceError if another program holds it."""
    if serial is None:
        import serial
    for tries in (1, 2):                      # USB can refuse once, now and then
        s = serial.Serial()
        s.port, s.baudrate, s.timeout, s.write_timeout, s.exclusive = port, 115200, 0.1, 2, True
        s.dtr, s.rts = True, False            # RTS on while DTR is off would restart the board
        try:
            s.open()
            s.dtr = False
            break
        except (serial.SerialException, OSError) as e:
            s.close()
            if "lock" in str(e).lower() or getattr(e, "errno", None) == 16:
                raise DeviceError("in use by another program") from e
            if tries == 2:
                raise DeviceError(f"could not open it: {e}") from e
            time.sleep(0.5)
    try:
        # Asked again until it answers: a board nobody read has its USB buffer full of log, and FUD drops a line
        # rather than wait for room, so the first answer can be lost.
        buf, end, again = b"", time.monotonic() + wait, 0
        while time.monotonic() < end:
            if time.monotonic() >= again:
                s.write(ASK)
                again = time.monotonic() + AGAIN_S
            buf += s.read(512)
            *lines, buf = buf.split(b"\n")
            for line in lines:
                found = hello(line.decode("latin-1").strip())
                if found:
                    if found["runs"] == "FUD-Firmware":
                        s.write(b"link off\n")
                    return found
        return None
    finally:
        s.close()


def _usb_ids():
    try:
        out = subprocess.run(["lsusb"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [w for line in out.splitlines() for w in line.split()[5:6]]


def look(services=None, asker=ask, found=ports, ids=_usb_ids, rail=power):
    """Every board on USB, each a dict: mac, port, role (sensor, backpack or none), runs, firmware, board, abilities,
    and problem when it could not be asked or did not answer.

    services(name) gives a running service's state, or raises DeviceError if it is not running. On the AIO v2 board
    the internal USB port has a power rail: if it is off, it is on while looking, and off again after.
    """
    switched = bool(rail) and rail.is_on("USB") is False
    if switched:
        rail.switch("USB", True)
        before, end = len(found()), time.monotonic() + APPEAR_S
        while len(found()) == before and time.monotonic() < end:
            time.sleep(0.2)
        time.sleep(1.5)                       # its firmware starts
    try:
        return _looked(services, asker, found, ids)
    finally:
        if switched:
            rail.switch("USB", False)


def _looked(services, asker, found, ids):
    if services is None:
        from .service import Client
        services = lambda name: Client(name).ask("state")
    from ..backpack.link import MAC_FILE as BACKPACK_FILE, saved
    sensor, backpack = saved(SENSOR_FILE), saved(BACKPACK_FILE)
    out = []
    for mac, port in sorted(found().items()):
        b = {"mac": mac, "port": port, "role": "sensor" if mac == sensor else "backpack" if mac == backpack else None,
             "runs": None, "firmware": "", "board": "", "abilities": [], "problem": "", "by": ""}
        try:
            if b["role"] == "sensor":
                s = _state(services, "windrf-fud")
                if s and s.get("sensor_on") and s.get("sensor"):
                    b.update(runs="WindRF sensor", firmware=s["sensor"].get("firmware", ""), abilities=C5, by="windrf-fud",
                             board="XIAO ESP32-C5" if s["sensor"].get("board") == "xiao" else "ESP32-C5-Zero")
                    out.append(b)
                    continue
            if b["role"] == "backpack":
                s = _state(services, "windrf-backpack")
                if s and s.get("board"):
                    b.update(_hello_of(s["board"]), by="windrf-backpack")
                    out.append(b)
                    continue
            said = asker(port)
            if said:
                b.update(said)
            else:
                b["problem"] = "answered neither FUD nor WindRF: another firmware, perhaps Meshtastic"
        except DeviceError as e:
            b["problem"] = str(e)
        out.append(b)
    sdrs = [{"mac": "", "port": "", "role": None, "runs": None, "firmware": "", "board": SDRS[i], "abilities": ["sdr"],
             "problem": "", "by": ""} for i in ids() if i in SDRS]
    return out + sdrs


def use_as_sensor(mac, found):
    """Makes the board the sensor, if it said it runs the WindRF sensor firmware. windrf-fud takes it at its next start."""
    from ..backpack.link import MAC_FILE as BACKPACK_FILE, saved
    b = next((b for b in found if b["mac"] == mac), None)
    if not b or b["runs"] != "WindRF sensor":
        raise DeviceError("only a board with the WindRF sensor firmware can be the sensor. See esp32-c5-firmware")
    if mac == saved(BACKPACK_FILE):
        raise DeviceError("that board is the backpack")
    SENSOR_FILE.parent.mkdir(parents=True, exist_ok=True)
    SENSOR_FILE.write_text(mac + "\n")


def describe(b):
    """One line of text for a board found."""
    what = NAMES.get(b["board"], b["board"]) or "ESP32 board"
    if {"cc1101", "nrf24"} & set(b["abilities"]):
        what += " with RF pack"
    said = b["problem"] or f"{b['runs']} {b['firmware']}: {', '.join(b['abilities'])}"
    role = f", the {b['role']}" + (f" (read by {b['by']})" if b["by"] else "") if b["role"] else ""
    return f"{b['mac'] or '-':17}  {what}{role}. {said}"


def _state(services, name):
    try:
        return services(name)
    except DeviceError:
        return None


def _hello_of(board):
    """A backpack's board, as the backpack service reports it, in the shape of a hello."""
    can = board.get("abilities") or ["wifi", "ble"] + (["cc1101", "433", "915"] if board.get("cc1101") else []) + (["nrf24"] if board.get("nrf24") else [])
    return {"runs": "FUD-Firmware", "firmware": board.get("firmware", ""), "board": board.get("board", ""), "abilities": can}
