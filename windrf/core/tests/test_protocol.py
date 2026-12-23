import unittest

from windrf.core.protocol import checksum, parse


def line(body):
    return f"${body}*{checksum(body):02x}\n"


class Protocol(unittest.TestCase):
    def test_round_trip(self):
        ev = parse(line("A,0102030405ff,36,-71,3,0,486f6d65"))
        self.assertEqual((ev.kind, ev.mac, ev.ch, ev.rssi, ev.a, ev.data), ("A", bytes.fromhex("0102030405ff"), 36, -71, 3, b"Home"))

    def test_damage_is_rejected(self):
        good = line("A,0102030405ff,36,-71,3,0,486f6d65")
        for bad in (good.replace("-71", "-72"), good[:20], "$", "", "I (12) boot: hi", line("A,zz,1,2,3,4,"), line("B,01")):
            self.assertIsNone(parse(bad), bad)


if __name__ == "__main__":
    unittest.main()
