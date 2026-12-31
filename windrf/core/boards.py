"""What radio boards are on USB, what each runs, and what it can do. Each board says so itself.

An ESP32 board with FUD-Firmware, or with esp32-c5-companion, the sensor's firmware, answers a question with a hello line.
Both kinds are asked. Nothing asked makes a board transmit, and a FUD board goes back to what it
was doing at once. A board that a WindRF service already reads is not opened: the service answers for it.
"""
import subprocess
import time

from . import DeviceError, node, power
from .protocol import checksum
from .sensor import MAC_FILE as SENSOR_FILE, ports

WAIT_S = 3                                    # both answer at once, once their USB is awake
AGAIN_S = 0.8
ASK = b"link on\n" + node.command("HELLO", 1)
SDRS = {"0bda:2838": "RTL-SDR", "0bda:2832": "RTL-SDR"}
COMPANION = "esp32-c5-companion"
ABILITIES = {"wifi24": "wifi", "wifi5": "wifi5", "ble": "ble"}           # the node protocol's words for them
# Boards by the names they give, as people say them
NAMES = {"StickS3": "M5StickS3", "CardputerADV": "Cardputer ADV", "c5": "ESP32-C5 board", "c5-8mb": "ESP32-C5 board", "stamp-c5": "Stamp-C5",
         "scout-c5": "Scout Cap"}
APPEAR_S = 8                                  # a board on a rail just switched on: USB, then its firmware


def hello(line):
    """What a hello line says about its board, or None for any other line. A FUD board's node hello does not count: its own
    says more, and comes too."""
    said = node.parse(line)
    if said and said[0] == "H" and not said[1]["board"].startswith("fud"):
        return {"runs": COMPANION, "firmware": said[1]["firmware"], "board": said[1]["board"],
                "abilities": [ABILITIES[a] for a in said[1]["abilities"] if a in ABILITIES]}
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
    sensor, first, pack = saved(SENSOR_FILE), saved(BACKPACK_FILE), _state(services, "windrf-backpack") or {}
    reading = pack.get("mac") if pack.get("board") else None
    out = []
    for mac, port in sorted(found().items()):
        b = {"mac": mac, "port": port, "role": "sensor" if mac == sensor else "backpack" if mac == reading else None,
             "runs": None, "firmware": "", "board": "", "abilities": [], "problem": "", "by": ""}
        try:
            if b["role"] == "sensor":
                s = _state(services, "windrf-fud")
                if s and s.get("sensor_on") and s.get("sensor"):
                    b.update(runs=COMPANION, firmware=s["sensor"].get("firmware", ""), abilities=list(ABILITIES.values()), by="windrf-fud",
                             board=s["sensor"].get("board", ""))
                    out.append(b)
                    continue
            if b["role"] == "backpack":
                b.update(_hello_of(pack["board"]), by="windrf-backpack")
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
    if not reading:                           # the one windrf-backpack would take
        fuds = [b for b in out if b["runs"] == "FUD-Firmware" and not b["role"]]
        for b in sorted(fuds, key=lambda b: b["mac"] != first)[:1]:
            b["role"] = "backpack"
    sdrs = [{"mac": "", "port": "", "role": None, "runs": None, "firmware": "", "board": SDRS[i], "abilities": ["sdr"],
             "problem": "", "by": ""} for i in ids() if i in SDRS]
    return out + sdrs


def use_as_sensor(mac, found):
    """Makes the board the sensor, if it said it runs esp32-c5-companion. windrf-fud takes it at its next start."""
    from ..backpack.link import MAC_FILE as BACKPACK_FILE, saved
    b = next((b for b in found if b["mac"] == mac), None)
    if not b or b["runs"] != COMPANION:
        raise DeviceError("only a board with esp32-c5-companion can be the sensor. Flash it with bin/windrf-flash companion MAC")
    if mac == saved(BACKPACK_FILE):
        raise DeviceError("that board is the backpack")
    SENSOR_FILE.parent.mkdir(parents=True, exist_ok=True)
    SENSOR_FILE.write_text(mac + "\n")


def title(b):
    """What a board is, as it said itself: "Cardputer ADV with Scout Cap"."""
    can = set(b.get("abilities") or []) | {a for a in ("cc1101", "nrf24") if b.get(a)}      # old FUD says it apart
    on = (["RF pack"] if {"cc1101", "nrf24"} & can else []) + (["Scout Cap"] if "scout" in can else [])
    return (NAMES.get(b["board"], b["board"]) or "ESP32 board") + (" with " + " and ".join(on) if on else "")


def describe(b):
    """One line of text for a board found."""
    what = title(b)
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
