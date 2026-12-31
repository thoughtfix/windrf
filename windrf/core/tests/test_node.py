import unittest

from windrf.core import node
from windrf.core.protocol import checksum


def said(body):
    return f"@{body}*{checksum(body):02X}"


NET = "W,7,250,AA:BB:CC:00:00:01,-61,36,5180,3,4,4,18," + b"Cafe\x1b[2J".hex()


class Lines(unittest.TestCase):
    def test_a_network_with_and_without_clock_times(self):
        want = {"age": 0.25, "mac": "aabbcc000001", "rssi": -61, "ch": 36, "auth": 3, "name": "Cafe[2J", "ssid": b"Cafe\x1b[2J"}
        for line in (said(NET), "half a log line" + said(NET), said("O,1,00000000000000aa,00000001,00000002,00000003," + NET)):
            with self.subTest(line):
                self.assertEqual(("W", want), node.parse(line))

    def test_the_other_kinds(self):
        self.assertEqual("Band", node.parse(said("B,8,10,AA:BB:CC:00:00:02,1,-70,3,004c," + b"Band".hex()))[1]["name"])
        h = node.parse(said("H,1,aabbcc000003,0.80b,0.2,8,0,fud-s3,wifi24+wifi5+ble,US,1,idle"))[1]
        self.assertEqual(("fud-s3", ["wifi24", "wifi5", "ble"], "idle"), (h["board"], h["abilities"], h["state"]))
        self.assertEqual("run", node.parse(said("S,9,1000,3,2900,40,50,0,1,60000,run"))[1]["state"])
        self.assertEqual((False, "busy"), tuple(node.parse(said("A,1,START,err,busy"))[1][k] for k in ("ok", "detail")))

    def test_junk_is_dropped(self):
        for bad in ("", "@", "@W*00", said(NET)[:-1] + "x", said("W,7,1,AA:BB,-61,36,5180,3,4,4,18,"), said("W,7,1,AA-BB-CC-00-00-01,-6,1,2412,3,4,4,18,"),
                    said("O,1,W"), said("Z,1"), said("R,1,2,b"), said("R,1,2,z,1"), said("R,1,0,c,6,250,1,0,0"), said("W,7,1,AA:BB:CC:00:00:01,-6,1,2412,3,4,4,18,zz"), "$" + said(NET)[1:]):
            with self.subTest(bad):
                self.assertIsNone(node.parse(bad))

    def test_commands(self):
        self.assertEqual(b"#HELLO,1*%02X\n" % checksum("HELLO,1"), node.command("HELLO", 1))
        self.assertTrue(node.plan(1, "US").startswith(b"#PLAN,1,US,0,0,30,80,110,1*"))


if __name__ == "__main__":
    unittest.main()
