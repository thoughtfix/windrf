"""Builds sensor events."""
from windrf.core.protocol import Event, checksum


def ad(*parts):
    return b"".join(bytes([len(v) + 1, t]) + v for t, v in parts)


def ble(*parts, mac=b"\x01" * 6):
    return Event("B", mac, rssi=-60, data=ad(*parts))


def ap(ssid, mac=b"\x02" * 6, auth=3, ch=6, rssi=-50):
    return Event("A", mac, ch, rssi, auth, data=ssid)


def line(body):
    return f"${body}*{checksum(body):02x}\n"
