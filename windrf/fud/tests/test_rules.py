import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from windrf.core.protocol import Event
from windrf.fud import classify
from windrf.fud.cli import main
from windrf.fud.detections import Ignore
from windrf.fud.engine import Engine
from windrf.fud.guard import Guard
from .helpers import ad, ap, ble, line


class Ble(unittest.TestCase):
    def check(self, expect, *parts):
        h = classify.classify_ble(ble(*parts))
        self.assertEqual(expect, h and (h.cat, h.label, h.conf, h.active))

    def test_signatures(self):
        self.check(("hackdev", "Flipper", "H", True), (0x03, b"\x82\x30"))
        self.check(("hackdev", "Flipper", "M", True), (0x09, b"Flipper Bob"))
        self.check(("tracker", "AirTag", "H", False), (0xFF, b"\x4c\x00\x12\x19\x10"))
        self.check(("tracker", "GoogleFMD", "M", False), (0x16, b"\xaa\xfe\x40\x00"))
        self.check(("tracker", "Tile", "H", False), (0x16, b"\xed\xfe\x00"))
        self.check(("camera", "Meta glass", "H", False), (0xFF, b"\xab\x01\x00"), (0x03, b"\x5f\xfd"))
        self.check(("camera", "Flock", "H", False), (0x07, bytes.fromhex("6f2e17df1418e59fa846329538bbcce8")))
        self.check(("drone", "RemoteID", "M", False), (0x16, b"\xfa\xff\x0d\x00"))
        self.check(("camera", "Flock?", "L", False), (0x09, b"0123456789"))
        self.check(("hackdev", "Skimmer", "M", False), (0x09, b"HC-05"))

    def test_ordinary_devices_do_not_match(self):
        self.check(None, (0xFF, b"\x4c\x00\x10\x05\x00"))          # iPhone nearby info
        self.check(None, (0x16, b"\xaa\xfe\x10\x00"))              # Eddystone shop beacon
        self.check(None, (0x03, b"\x5f\xfd"))                      # phone with a Meta app
        self.check(None, (0x09, b"Living Room TV"))
        self.check(None)

    def test_find_my_tells_tags_from_phones(self):
        near, away = b"\x4c\x00\x12\x02", b"\x4c\x00\x12\x19"
        self.check(("tracker", "AirTag", "H", False), (0xFF, near + b"\x10\x00"))
        self.check(("tracker", "FindMy tag", "H", False), (0xFF, near + b"\x24\x00"))
        self.check(None, (0xFF, near + b"\x00\x00"))                # an iPhone with its owner
        self.check(None, (0xFF, near + b"\x30\x00"))                # AirPods with their owner
        self.check(("tracker", "Apple dev", "H", False), (0xFF, away + b"\x00"))
        self.check(("tracker", "AirPods", "H", False), (0xFF, away + b"\x30"))

    def test_truncated_advert(self):
        self.assertIsNone(classify.classify_ble(Event("B", b"\0" * 6, data=b"\x1f\xff\x4c")))


class Wifi(unittest.TestCase):
    def labels(self, *aps):
        return [(h.cat, h.label) for h in classify.classify_networks(aps)]

    def test_rules(self):
        self.assertEqual([("hackdev", "PineAP")], self.labels(ap(b"pineapple_1234")))
        self.assertEqual([("camera", "Flock")], self.labels(ap(b"x", mac=bytes.fromhex("b41e52000001"))))
        self.assertEqual([("hackdev", "pwned")], self.labels(ap(b"pwned2")))
        self.assertEqual([], self.labels(ap(b"Home")))

    def test_evil_twin_needs_open_and_secured(self):
        self.assertEqual([("attack", "evil twin")] * 2, self.labels(ap(b"Cafe", auth=0), ap(b"Cafe", auth=3)))
        self.assertEqual([], self.labels(ap(b"Cafe", auth=3), ap(b"Cafe", auth=6)))

    def test_names_cannot_drive_the_terminal(self):
        h = next(classify.classify_networks([ap(b"pwned\x1b[2J\x07")]))
        self.assertEqual("pwned[2J", h.name)

    def test_pwnagotchi_and_remote_id(self):
        f = b"\x80" + b"\0" * 35 + b'{"name":"gotchi","pwnd_tot":3}'
        self.assertEqual("gotchi", classify.classify_frame(Event("M", b"\1" * 6, a=8, data=f)).name)
        self.assertEqual("drone", classify.classify_frame(Event("M", b"\1" * 6, a=13)).cat)


class Deauth(unittest.TestCase):
    def test_tiers(self):
        j = classify.DeauthJudge()
        self.assertIsNone(j.visit(0, 6, 2))                        # a phone leaving
        self.assertEqual("deauths", j.visit(10, 6, 1).label)       # 3 in a minute
        h = j.visit(20, 6, 10)
        self.assertEqual(("deauth", "H", True), (h.label, h.conf, h.active))
        self.assertIsNone(j.visit(100, 6, 1))                      # forgotten after a minute

    def test_steady_trickle_alarms(self):
        j = classify.DeauthJudge()
        hits = [j.visit(t * 8, 1, 3) for t in range(5)]
        self.assertEqual(("deauth", "M"), (hits[-1].label, hits[-1].conf))


class Detections(unittest.TestCase):
    TAG = (0xFF, b"\x4c\x00\x12\x19\x10")

    def scan(self, eng, t, first):
        for i in range(4):
            eng.feed(ap(b"n%d" % (first + i), mac=bytes([first + i]) * 6), t)
        eng.feed(Event("N"), t)

    def test_tracker_follows_only_after_moving(self):
        eng = Engine()
        self.scan(eng, 0, 10)
        eng.feed(ble(self.TAG), 1)
        self.assertEqual([], eng.feed(ble(self.TAG), 700))         # long time, same place
        self.scan(eng, 701, 50)
        self.scan(eng, 731, 50)
        self.assertEqual("following", eng.feed(ble(self.TAG), 740)[0][0])

    def test_airtags_share_a_row_and_expire(self):
        eng = Engine()
        for i in range(3):
            eng.feed(ble(self.TAG, mac=bytes([i]) * 6), i)
        self.assertEqual([3], [n for _, n in eng.store.listing()])
        eng.store.expire(4000)
        self.assertEqual([], eng.store.listing())

    def test_ignore_list(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "ignore.txt"
            p.write_text("# mine\nname Flipper Bob\nssid Cafe\nmac 02:02:02:02:02:02\n")
            eng = Engine(Ignore(p))
        self.assertEqual([], eng.feed(ble((0x09, b"Flipper Bob")), 0))
        self.assertEqual(1, len(eng.feed(ble((0x09, b"Flipper Eve")), 0)))
        self.assertEqual([], eng.feed(ble(self.TAG, mac=b"\x02" * 6), 0))


class Replay(unittest.TestCase):
    def test_watch_replays_a_recording(self):
        rows = ["H,companion,0.4.1,2,,,c5", "B,010203040506,0,-40,1,0," + ad((0x03, b"\x81\x30"), (0x09, b"Flipper Bob")).hex(),
                "A,0a0b0c0d0e0f,36,-50,3,0,486f6d65", "N,000000000000,0,0,1,0,", "C,6,300,30,12,0", "S,5,100000,90000,0,1,0,all"]
        with tempfile.NamedTemporaryFile("w", suffix=".wrf") as f:
            f.writelines(f"{100 + i}.0 {line(r)}" for i, r in enumerate(rows))
            f.flush()
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(0, main(["watch", "--replay", f.name, "--private"]))
        self.assertIn("Flipper", out.getvalue())
        self.assertNotIn("Bob", out.getvalue())
        self.assertRegex(out.getvalue(), r"ALARM +attack +deauth")
        self.assertIn("2.4 GHz 0, 5 GHz 1", out.getvalue())


class News(unittest.TestCase):
    """What the sensor tells at once, without waiting for its list."""

    def setUp(self):
        self.eng = Engine()
        self.eng.feed(ap(b"Cafe", mac=b"\x21" * 6, auth=3), 100)
        self.eng.feed(Event("N"), 100)

    def told(self, t, **kw):
        ev = ap(b"Cafe", **kw)
        ev.b = 1
        return [(what, h.label) for what, h in self.eng.feed(ev, t)]

    def test_evil_twin_shows_at_once(self):
        self.assertEqual([("new", "evil twin")], self.told(101, mac=b"\x22" * 6, auth=0))

    def test_evil_twin_on_the_same_address(self):
        self.told(101, mac=b"\x21" * 6, auth=3)
        self.assertEqual([("new", "evil twin")], self.told(103, mac=b"\x21" * 6, auth=0))

    def test_another_access_point_is_fine(self):
        self.assertEqual([], self.told(101, mac=b"\x22" * 6, auth=7))
        self.assertEqual(2, len(self.eng.networks))

    def test_late_records_keep_their_time(self):
        self.eng.feed(Event("L", fields=[60, 5]), 200)
        self.eng.feed(ble((0x03, b"\x81\x30")), 200)
        self.eng.feed(Event("L", fields=[0, 5]), 200)
        self.eng.feed(ble((0x03, b"\xed\xfe"), mac=b"\x09" * 6), 200)
        self.assertEqual([140, 200], [d.first for d in self.eng.store.dets.values()])
        self.assertEqual(5, self.eng.lost)


class Guarding(unittest.TestCase):
    def command(self, own, band="2", now=0, on=True):
        eng = Engine()
        eng.status = ["1", "1", "1", "0", "1", "0", band, "ext", "passive", str(now)]
        eng.networks = [ap(b"Home", ch=3, rssi=-80), ap(b"Home", ch=8, rssi=-60), ap(b"Other", ch=1, rssi=-30)]
        return Guard(on, lambda: own).command(eng)

    def test_choice(self):
        self.assertEqual("guard 6", self.command((b"Home", 6)))
        self.assertEqual("guard 8", self.command((b"Home", 44)))             # 5 GHz is off
        self.assertEqual("guard 44", self.command((b"Home", 44), band="all"))
        self.assertIsNone(self.command((b"Home", 6), now=6))
        self.assertEqual("guard off", self.command(None, now=6))
        self.assertEqual("guard off", self.command((b"Home", 6), now=6, on=False))
        self.assertIsNone(self.command((b"Away", 44)))


if __name__ == "__main__":
    unittest.main()
