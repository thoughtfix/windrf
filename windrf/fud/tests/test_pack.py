import threading
import unittest
from unittest import mock

from windrf.core import DeviceError
from windrf.core.protocol import Event
from windrf.fud import pack
from windrf.fud.engine import Engine
from .helpers import ad, ap, ble

KEY = "01" * 6


def heard(label="Flipper", cat="HAK", key=KEY, rssi=-70, src="B", name="", active=False, conf="H", by_name=False):
    return dict(n=1, t=0, key=key, src=src, cat=cat, conf=conf, rssi=rssi, active=active, by_name=by_name, label=label, name=name)


class Rows(unittest.TestCase):
    def test_things_without_an_address_get_a_name(self):
        for label, cat, key, can_ignore in (("2.4 jam", "ATK", "jam:24", False), ("deauth", "ATK", "deauth:backpack", False),
                                            ("subghz", "SUB", "sub433", True)):
            with self.subTest(label):
                h = pack.to_hit(heard(label, cat, "323400000000", src="R"))
                self.assertEqual((key, can_ignore), (h.key, h.can_ignore))

    def test_a_few_deauths_and_unknown_kinds_are_left_out(self):
        self.assertIsNone(pack.to_hit(heard("deauths", "ATK")))
        self.assertIsNone(pack.to_hit(heard("new", "NEW")))

    def test_an_evil_twin_is_the_one_the_sensor_found(self):
        eng = Engine()
        for e in (ap(b"Home", mac=b"\x01" * 6), ap(b"Home", mac=b"\x02" * 6, auth=0), Event("N")):
            eng.feed(e, 0)
        self.assertEqual([], eng.pack(1, pack.to_hit(heard("evil twin", "ATK", "e70000000004", src="W", name="Home", by_name=True))))
        self.assertEqual(1, len(eng.store.dets))


class Merging(unittest.TestCase):
    def setUp(self):
        self.eng = Engine()
        self.eng.store.start = -100

    def pack(self, t, **how):
        return self.eng.pack(t, pack.to_hit(heard(**how)))

    def test_the_sensors_word_stays(self):
        self.eng.feed(ble((0x03, b"\x81\x30"), (0x09, b"Flip")), 0)
        self.assertEqual([], self.pack(5, rssi=-30, label="Other"))
        d, = self.eng.store.dets.values()
        self.assertEqual(("Flipper", "Flip", -60, -60, "", 5, -30), (d.hit.label, d.hit.name, d.hit.rssi, d.best, d.hit.via, d.pack, d.pack_rssi))
        self.assertEqual(5, d.last)                 # still around, if only one of them hears it
        self.assertEqual(1, d.hits)

    def test_the_sensor_takes_over(self):
        (what, _), = self.pack(0, active=True)
        d = self.eng.store.dets[KEY]
        self.assertEqual(("new", "backpack", True), (what, d.hit.via, d.alarm))
        self.eng.feed(ble((0x03, b"\x81\x30")), 1)
        d = self.eng.store.dets[KEY]
        self.assertEqual(("", -60, 0), (d.hit.via, d.hit.rssi, d.pack))

    def test_airtags_need_the_sensor(self):
        self.assertEqual([], self.pack(0, label="AirTag", cat="TRK"))
        self.assertEqual({}, self.eng.store.dets)
        tag = b"\x4c\x00\x12\x19\x10" + bytes(23)
        self.eng.feed(ble((0xFF, tag)), 1)
        self.pack(2, label="AirTag", cat="TRK")
        self.assertEqual(2, self.eng.store.dets[KEY].pack)
        self.assertEqual("new", self.pack(3, label="Tile", cat="TRK", key="02" * 6)[0][0])

    def test_alone_an_airtag_is_only_a_maybe(self):
        self.eng.store.alone = True
        self.assertEqual("new", self.pack(0, label="AirTag", name="AirTag", cat="TRK")[0][0])
        self.pack(9000, label="AirTag", cat="TRK")
        d = self.eng.store.dets[KEY]
        self.assertEqual(("AirTag?", "", "L", True, False), (d.hit.label, d.hit.name, d.hit.conf, d.hit.bundle, d.following))
        self.eng.feed(ble((0xFF, b"\x4c\x00\x12\x19\x10" + bytes(23))), 9001)      # the sensor can tell
        self.pack(9002, label="AirTag", cat="TRK")
        self.assertEqual(("AirTag", ""), (d.hit.label, d.hit.via))

    def test_alone_nothing_is_said_to_follow_you(self):
        self.pack(0, label="Tile", cat="TRK")
        self.assertEqual([], self.pack(9000, label="Tile", cat="TRK"))              # no networks, so no idea of places
        self.assertFalse(self.eng.store.dets[KEY].following)

    def test_with_a_gps_distance_says_who_follows(self):
        self.eng.store.here = (37.0, -122.0)
        self.pack(0, label="Tile", cat="TRK")
        self.pack(900, label="Tile", cat="TRK")
        self.assertFalse(self.eng.store.dets[KEY].following)                        # long enough, but still here
        self.eng.store.here = (37.0, -122.01)                                       # 900 m on
        self.assertEqual("following", self.pack(901, label="Tile", cat="TRK")[0][0])
        self.assertEqual(2, len(self.eng.store.dets[KEY].spots))

    def test_its_signals_stay_out_of_hop_tracking(self):
        self.pack(0, label="Tile", cat="TRK")
        self.assertEqual({}, self.eng.hops.tracks)

    def test_ignored_there_too(self):
        self.eng.store.ignore.macs.add("sub433")
        self.assertEqual([], self.pack(0, label="subghz", cat="SUB", src="R"))

    def test_state_survives_the_socket(self):
        self.pack(0)
        other = Engine()
        import json
        other.load_state(json.loads(json.dumps(self.eng.to_state())))
        self.assertEqual("backpack", other.store.dets[KEY].hit.via)


class Following(unittest.TestCase):
    def test_a_lost_service_is_found_again_from_the_start(self):
        stopping, taken, told, asked = threading.Event(), [], [], []

        class Fake:
            def heard(self, after):
                asked.append(after)
                if len(asked) == 2:
                    raise DeviceError("the service stopped")
                if len(asked) == 3:
                    return {"n": 7, "rows": []}            # an older service, with less to say
                if len(asked) == 4:
                    stopping.set()
                return {"n": 7, "connected": True, "board": "StickS3", "rows": [heard()]}

            def close(self):
                pass
        with mock.patch.multiple(pack, Backpack=Fake, ASK_S=0, RETRY_S=0.01), mock.patch.object(pack.Client, "alive", lambda name: True):
            pack.follow(stopping, taken.extend, told.append)
        self.assertEqual([0, 7, 0, 0], asked)
        self.assertEqual(2, len(taken))
        self.assertEqual([True, None, None, True, None], [w and w["connected"] for w in told])


if __name__ == "__main__":
    unittest.main()
