import socket
import struct
import unittest

from windrf.core import DeviceError
from windrf.mesh import nodes


def field(n, kind, value):
    key = bytes(nodes.encode(n << 3 | kind))
    if kind == 0:
        return key + bytes(nodes.encode(value))
    if kind == 2:
        return key + bytes(nodes.encode(len(value))) + value
    return key + value


def node(num, name, lat=None, hops=None):
    user = field(1, 2, f"!{num:08x}".encode()) + field(2, 2, name.encode()) + field(3, 2, name[:4].encode())
    out = field(1, 0, num) + field(2, 2, user) + field(4, 5, struct.pack("<f", -7.5)) + field(5, 5, struct.pack("<I", 1_797_000_000))
    if lat is not None:
        out += field(3, 2, field(1, 5, struct.pack("<i", int(lat * 1e7))) + field(2, 5, struct.pack("<i", -1_220_000_000)) + field(3, 0, (1 << 64) - 5))
    return out + (field(9, 0, hops) if hops else b"")


class Reading(unittest.TestCase):
    def serve(self, *messages, chop=7):
        a, b = socket.socketpair()
        self.addCleanup(b.close)
        stream = b"junk" + b"".join(nodes.frame(m) for m in messages)
        for i in range(0, len(stream), chop):          # in pieces, as TCP may give it
            b.sendall(stream[i:i + chop])
        self.sent = b
        return a

    def test_the_node_list(self):
        me = field(3, 2, field(1, 0, 0x67d8b1f3))
        s = self.serve(me, field(4, 2, node(0x67d8b1f3, "Me", 37.5)), field(4, 2, node(5, "Far \x1b[2J", 37.25, hops=3)),
                       field(4, 2, node(6, "Nowhere")), field(7, 0, nodes.ASK_ID))
        mine, got = nodes.fetch(lambda: s, check=lambda: False)
        self.assertEqual(0x67d8b1f3, mine)
        far = {n["num"]: n for n in got}[5]
        self.assertEqual(("!00000005", "Far [2J", 37.25, -122.0, -5, 3, -7.5, 1_797_000_000),
                         tuple(far[k] for k in ("id", "name", "lat", "lon", "alt", "hops", "snr", "heard")))
        self.assertIsNone({n["num"]: n for n in got}[6]["lat"])
        asked = self.sent.recv(100)
        self.assertIn(nodes.frame(b"\x18" + bytes(nodes.encode(nodes.ASK_ID))), asked)

    def test_a_node_without_its_name(self):
        n = nodes.node(field(1, 0, 0xa1b2c3d4))
        self.assertEqual(("!a1b2c3d4", "c3d4", ""), (n["id"], n["short"], n["name"]))

    def test_never_while_someone_else_is_connected(self):
        with self.assertRaisesRegex(DeviceError, "another program"):
            nodes.fetch(lambda: self.fail("connected"), check=lambda: True)

    def test_once_a_minute_and_only_with_a_place(self):
        calls, now = [], [0]

        def get():
            calls.append(1)
            if len(calls) == 2:
                raise DeviceError("busy")
            return 1, [{"num": 1, "lat": 1.0}, {"num": 2, "lat": 2.0}, {"num": 3, "lat": None}]
        n = nodes.Nodes(get, clock=lambda: now[0])
        self.assertEqual([2], [x["num"] for x in n()["nodes"]])
        now[0] = 30
        n()
        now[0] = 61
        out = n()
        self.assertEqual((2, "busy", [2]), (len(calls), out["problem"], [x["num"] for x in out["nodes"]]))      # the last list stays
        n.running = lambda: False
        self.assertEqual(([], "Mesh is off"), (n()["nodes"], n()["problem"]))


if __name__ == "__main__":
    unittest.main()
