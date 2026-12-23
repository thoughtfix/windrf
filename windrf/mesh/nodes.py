"""The nodes meshtasticd knows of, with their places. Read through its TCP API, briefly, and only while no other program
uses it: meshtasticd serves one at a time, and a second one throws the first off."""
import socket
import struct
import subprocess
import time

from ..core import DeviceError

HOST = ("127.0.0.1", 4403)
ASK_ID = 0x57524600         # any number but 69420 and 69421, which leave out which node is ours
FRESH_S = 60
START = b"\x94\xc3"
WAIT_S = 15


def fields(b):
    """Protobuf wire format: yields (number, value). Length-delimited values stay bytes, fixed ones raw bytes."""
    i = 0
    while i < len(b):
        key, i = varint(b, i)
        n, kind = key >> 3, key & 7
        if kind == 0:
            v, i = varint(b, i)
        elif kind == 1:
            v, i = b[i:i + 8], i + 8
        elif kind == 2:
            size, i = varint(b, i)
            v, i = b[i:i + size], i + size
        elif kind == 5:
            v, i = b[i:i + 4], i + 4
        else:
            raise ValueError(f"wire type {kind}")
        if i > len(b):
            raise ValueError("cut short")
        yield n, v


def varint(b, i):
    out = shift = 0
    while True:
        if i >= len(b):
            raise ValueError("cut short")
        c = b[i]
        out |= (c & 0x7F) << shift
        i += 1
        shift += 7
        if not c & 0x80:
            return out, i


def text(v):
    return "".join(c for c in v.decode("utf-8", "replace") if c.isprintable())


def node(b):
    """One NodeInfo, as a dict."""
    out = {"num": 0, "id": "", "name": "", "short": "", "lat": None, "lon": None, "alt": None, "heard": 0, "snr": None, "hops": None}
    for n, v in fields(b):
        if n == 1:
            out["num"] = v
        elif n == 2:
            for k, x in fields(v):
                if k in (1, 2, 3):
                    out[("id", "name", "short")[k - 1]] = text(x)
        elif n == 3:
            for k, x in fields(v):
                if k in (1, 2):
                    out["lat" if k == 1 else "lon"] = struct.unpack("<i", x)[0] / 1e7
                elif k == 3:
                    out["alt"] = x - (1 << 64) if x >= 1 << 63 else x
        elif n == 4:
            out["snr"] = round(struct.unpack("<f", v)[0], 2)
        elif n == 5:
            out["heard"] = struct.unpack("<I", v)[0]
        elif n == 9:
            out["hops"] = v
    out["id"] = out["id"] or f"!{out['num']:08x}"           # a node that never sent its name: Meshtastic calls it this
    out["short"] = out["short"] or out["id"][-4:]
    if out["lat"] == 0 and out["lon"] == 0:
        out["lat"] = out["lon"] = None                      # no place known
    return out


def frame(payload):
    return START + struct.pack(">H", len(payload)) + payload


def busy():
    """Whether another program is connected to the API now."""
    try:
        out = subprocess.run(["ss", "-Htn", "state", "established", f"( sport = :{HOST[1]} )"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return True
    return bool(out.strip())


def fetch(connect=None, check=busy):
    """(this node's number, [nodes]). Raises DeviceError if meshtasticd is off or busy with someone else."""
    if check():
        raise DeviceError("another program is using Meshtastic's API. Try again when it is done")
    try:
        s = (connect or (lambda: socket.create_connection(HOST, 5)))()
    except OSError as e:
        raise DeviceError(f"Meshtastic does not answer: {e}") from e
    mine, nodes, buf, end = 0, {}, b"", time.monotonic() + WAIT_S
    with s:
        s.settimeout(1)
        s.sendall(b"\xc3" * 32 + frame(b"\x18" + bytes(encode(ASK_ID))))
        while time.monotonic() < end:
            try:
                data = s.recv(4096)
            except TimeoutError:
                continue
            except OSError as e:
                raise DeviceError(f"Meshtastic stopped answering: {e}") from e
            if not data:
                break
            buf += data
            while True:
                k = buf.find(START)
                if k < 0 or len(buf) < k + 4:
                    break
                size = struct.unpack(">H", buf[k + 2:k + 4])[0]
                if size > 512:
                    buf = buf[k + 1:]                       # not a real start
                    continue
                if len(buf) < k + 4 + size:
                    break
                msg, buf = buf[k + 4:k + 4 + size], buf[k + 4 + size:]
                try:
                    for n, v in fields(msg):
                        if n == 3:
                            mine = dict(fields(v)).get(1, mine)
                        elif n == 4:
                            x = node(v)
                            nodes[x["num"]] = x
                        elif n == 7:
                            try:
                                s.sendall(frame(b"\x20\x01"))       # disconnect
                            except OSError:
                                pass
                            return mine, list(nodes.values())
                except ValueError:
                    continue
    raise DeviceError("Meshtastic did not finish its node list")


class Nodes:
    """Asks at most once a minute, so as to get in the way as little as possible. Remembers the last answer."""

    def __init__(self, get=fetch, running=lambda: True, clock=time.monotonic):
        self.get, self.running, self.clock = get, running, clock
        self.at, self.mine, self.nodes, self.problem = None, 0, [], ""

    def __call__(self):
        if not self.running():
            self.at, self.nodes, self.problem = None, [], "Mesh is off"
        elif self.at is None or self.clock() - self.at > FRESH_S:
            self.at = self.clock()
            try:
                self.mine, self.nodes = self.get()
                self.problem = ""
            except DeviceError as e:
                self.problem = str(e)
        return {"mine": self.mine, "problem": self.problem,
                "nodes": [n for n in self.nodes if n["lat"] is not None and n["num"] != self.mine]}


def encode(n):
    while True:
        b = n & 0x7F
        n >>= 7
        yield b | (0x80 if n else 0)
        if not n:
            return
