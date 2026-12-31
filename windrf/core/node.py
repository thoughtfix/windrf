"""Quartermaster's node protocol, version 1: what its ESP32 nodes speak, and esp32-c5-companion and FUD-Firmware in
companion mode too. Only the lines, no I/O. FUD's docs/companion.md says what it does with each command.
"""
import re

from .protocol import checksum

PROTOCOL = 1
SILENCE_S = 30              # a node stops when its host says nothing for this long
LINE = re.compile(r"@([A-Z],[^$@*]*)\*([0-9A-Fa-f]{2})$")


def command(*parts):
    """A command as bytes, such as command("PLAN", 1, "US")."""
    body = ",".join(str(p) for p in parts)
    return f"#{body}*{checksum(body):02X}\n".encode()


def plan(version, country="01"):
    """Every channel the country allows, 2.4 and 5 GHz, and Bluetooth. The node sends probe requests."""
    return command("PLAN", version, country, 0, 0, 30, 80, 110, 1)


def text(hexed):
    """Names come from strangers: drop anything that could drive a terminal."""
    return "".join(c for c in bytes.fromhex(hexed).decode("utf-8", "replace") if c.isprintable())


def parse(line):
    """(kind, fields by name), or None for anything else, or a damaged line. A network with clock times (an O line) comes
    as a W."""
    m = LINE.search(line)
    if not m or checksum(m[1]) != int(m[2], 16):
        return None
    kind, *f = m[1].split(",")
    mac = lambda s: bytes.fromhex(s.replace(":", "")).hex() if len(s) == 17 else int("not an address")
    try:
        if kind == "O" and f[0] == "1" and f[5] == "W":
            kind, f = "W", f[6:]
        if kind == "H":
            return kind, {"protocol": int(f[0]), "id": f[1], "firmware": f[2], "board": f[6], "abilities": f[7].split("+"), "state": f[10]}
        if kind == "W":
            return kind, {"age": int(f[1]) / 1000, "mac": mac(f[2]), "rssi": int(f[3]), "ch": int(f[4]), "auth": int(f[6]), "name": text(f[10])}
        if kind == "B":
            return kind, {"age": int(f[1]) / 1000, "mac": mac(f[2]), "rssi": int(f[4]), "maker": f[6], "name": text(f[7])}
        if kind == "S":
            return kind, {"sweeps": int(f[2]), "sweep_ms": int(f[3]), "dropped": int(f[6]), "state": f[9]}
        if kind == "A":
            return kind, {"command": f[1], "ok": f[2] == "ok", "detail": f[3] if len(f) > 3 else ""}
        if kind == "L":
            return kind, {"text": f[1]}
    except (ValueError, IndexError):
        pass
    return None
