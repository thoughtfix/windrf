#!/usr/bin/env python3
"""Puts a u-blox style receiver back on NMEA, then listens until satellites are heard.

For a receiver that gpsd switched to its binary mode, which leaves out the satellite list. The receiver keeps that
mode through short power cuts. Stop gpsd first (sudo systemctl stop gpsd.socket gpsd), and turn the GPS rail on.

    python3 windrf/gps/back-to-nmea.py [PORT]        PORT is /dev/ttyAMA0 by default

Nothing is saved to the receiver's flash: it is the same as before at its next cold start.
"""
import collections
import struct
import sys
import time

import serial


def ubx(port, cls, ident, payload=b""):
    body = bytes([cls, ident]) + struct.pack("<H", len(payload)) + payload
    a = b = 0
    for x in body:
        a = (a + x) & 255
        b = (b + a) & 255
    port.write(b"\xb5\x62" + body + bytes([a, b]))
    port.flush()


def main():
    port = serial.Serial(sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyAMA0", 9600, timeout=0.5, exclusive=True)
    # Port 1 at 9600 8N1, UBX and NMEA both ways. Then the standard sentences on, and the binary reports off.
    ubx(port, 6, 0, struct.pack("<BBHIIHHHH", 1, 0, 0, 0x8D0, 9600, 3, 3, 0, 0))
    for m in (0, 1, 2, 3, 4, 8):
        ubx(port, 6, 1, bytes([0xF0, m, 1]))
        time.sleep(.05)
    for m in (1, 4, 6, 0x11, 0x20, 0x30):
        ubx(port, 6, 1, bytes([1, m, 0]))
        time.sleep(.05)
    kinds, sats, fix, start, buf = collections.Counter(), {}, "", time.time(), b""
    while time.time() - start < 90:
        buf += port.read(256)
        *lines, buf = buf.split(b"\n")
        for line in lines:
            k = line.rfind(b"$")
            if k < 0:
                continue
            f = line[k:].decode("latin1").strip().split("*")[0].split(",")
            kinds[f[0]] += 1
            if f[0].endswith("GGA") and len(f) > 7:
                fix = f"fix quality {f[6]}, {f[7]} satellites used"
            if f[0].endswith("GSV"):
                g = f[4:]
                for i in range(0, len(g) - 3, 4):
                    if g[i + 3]:
                        key = f[0][1:3] + g[i]
                        sats[key] = max(int(g[i + 3]), sats.get(key, 0))
        if len(sats) >= 4 and time.time() - start > 40:
            break
        if time.time() - start > 15 and not any(k.endswith("GSV") for k in kinds):
            break
    print(f"{round(time.time() - start)} s, sentences: {dict(kinds)}")
    print("NMEA is back" if kinds else "nothing heard: is the GPS rail on, and gpsd stopped?")
    print(f"satellites heard, best dB-Hz: {sats}")
    print(fix)


if __name__ == "__main__":
    main()
