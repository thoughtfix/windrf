import csv
import tempfile
import unittest
from pathlib import Path

from windrf.core import DeviceError
from windrf.wardrive import home, service
from windrf.wardrive.trips import COLUMNS, Trips, frequency, meters

T = 1_797_000_000


def fix(lat=37.0, lon=-122.0, **more):
    return {"t": 0, "time": T, "lat": lat, "lon": lon, "alt": 12.34, "accuracy": 4.0, **more}


def fud(scans, nets=(), ble=(), connected=True):
    return {"sensor_on": connected, "scans": scans, "networks": [list(n) for n in nets], "ble": [list(b) for b in ble], "guard": "auto"}


def net(mac="aabbccddeeff", rssi=-60, name=b"Home", auth=3, ch=6):
    return mac, ch, rssi, auth, name.hex()


def gps(f=None, connected=True):
    return {"connected": connected, "fix": f, "problem": ""}


class Driving(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.trips = Trips(self.dir / "t.db")
        self.addCleanup(self.trips.close)
        self.s = service.Service(ask=None, trips=self.trips, places=[], skipped=(set(), set()), path="x", exports=self.dir / "out")
        self.s.look(fud(0), gps(), T)                       # the first look only says what is old

    def rows(self):
        f = self.s.answer({"cmd": "export", "trip": self.s.trip})["file"]
        self.assertEqual(0o600, Path(f).stat().st_mode & 0o777)
        rows = list(csv.reader(open(f)))
        self.assertEqual(("WigleWifi-1.6", COLUMNS), (rows[0][0], tuple(rows[1])))
        return [dict(zip(COLUMNS, r)) for r in rows[2:]]

    def test_best_and_worst_place(self):
        for n, (lat, rssi) in enumerate(((37.0, -70), (37.001, -50), (37.002, -85), (37.003, -60)), 1):
            self.assertEqual("", self.s.look(fud(n, [net(rssi=rssi)]), gps(fix(lat, time=T + n)), T))
        a, b = self.rows()
        self.assertEqual(("-50", "37.0010000", "-85", "37.0020000"), (a["RSSI"], a["CurrentLatitude"], b["RSSI"], b["CurrentLatitude"]))
        self.assertEqual(("aa:bb:cc:dd:ee:ff", "Home", "[WPA2-PSK][ESS]", "6", "2437", "WIFI", "12.3", "4.0"),
                         (a["MAC"], a["SSID"], a["AuthMode"], a["Channel"], a["Frequency"], a["Type"], a["AltitudeMeters"], a["AccuracyMeters"]))
        self.assertEqual(1, self.s.counts["WIFI"])
        self.assertAlmostEqual(334, self.s.distance, delta=2)

    def test_an_old_list_is_not_heard_again(self):
        self.s.look(fud(1, [net(rssi=-70)]), gps(fix()), T)
        self.s.look(fud(1, [net(rssi=-70), net("000000000001")]), gps(fix(37.01)), T)      # same scan, one just appeared
        a, b = sorted(self.rows(), key=lambda r: r["MAC"])
        self.assertEqual(("37.0100000", "37.0000000"), (a["CurrentLatitude"], b["CurrentLatitude"]))

    def test_bluetooth_only_when_heard_again(self):
        b = ("0102030405ff", T, -60, "Band\x1b[2J")
        self.s.look(fud(1, ble=[b]), gps(fix()), T)
        self.s.look(fud(2, ble=[b]), gps(fix(38)), T)
        r, = self.rows()
        self.assertEqual(("37.0000000", "BLE", "Band[2J"), (r["CurrentLatitude"], r["Type"], r["SSID"]))

    def test_nothing_without_a_good_place_and_time(self):
        for why, g in (("position", gps()), ("rough", gps(fix(accuracy=500))), ("time", gps(fix(time=100))), ("no GPS", gps(connected=False))):
            with self.subTest(why):
                self.assertIn(why, self.s.look(fud(1, [net()]), g, T))
        self.assertIn("ESP32-C5", self.s.look(fud(1, connected=False), gps(fix()), T))
        self.assertIsNone(self.s.trip)

    def test_private_places(self):
        self.s.places = [(37.0, -122.0, 300)]
        self.assertIn("private", self.s.look(fud(1, [net()]), gps(fix(37.001)), T))
        self.assertIsNone(self.s.trip)
        self.assertEqual("", self.s.look(fud(2, [net()]), gps(fix(37.01)), T))
        self.assertEqual([[37.01, -122.0]], self.trips.picture(self.s.trip)["track"])
        f = self.dir / "places"
        f.write_text("# home\n37.5, -122.1, 200\n")
        self.assertEqual([(37.5, -122.1, 200)], service.private(f))
        f.write_text("home 37.5\n")
        with self.assertRaises(DeviceError):
            service.private(f)

    def test_trips_can_be_listed_and_deleted(self):
        self.s.look(fud(1, [net()]), gps(fix()), T)
        self.assertIn("still going", self.s.answer({"cmd": "delete", "trip": self.s.trip})["error"])
        trip, self.s.trip = self.s.trip, None
        self.trips.end(trip, T + 5)
        self.assertEqual([(trip, 1, 0)], [(r["id"], r["wifi"], r["ble"]) for r in self.s.answer({"cmd": "trips"})["trips"]])
        self.assertTrue(self.s.answer({"cmd": "delete", "trip": trip})["ok"])
        self.assertIn("error", self.s.answer({"cmd": "trip", "trip": trip}))
        self.assertFalse(self.trips.end(self.trips.begin(T), T))            # an empty one leaves nothing
        self.assertEqual([], self.trips.list())

    def test_sums(self):
        self.assertEqual([2412, 2484, 5180], [frequency(c) for c in (1, 14, 36)])
        self.assertAlmostEqual(111195, meters(0, 0, 0, 1), delta=1)


class Home(unittest.TestCase):
    IW = ("BSS aa:bb:cc:00:00:01(on wlan0) -- associated\n\tfreq: 2412.0\n\tSSID: My Net\n\tRSN:\n"
          "BSS aa:bb:cc:00:00:02(on wlan0)\n\tSSID: \\x00\\x00\nBSS aa:bb:cc:00:00:03(on wlan0)\n\tSSID: ATTabc123\n"
          "BSS aa:bb:cc:00:00:04(on wlan0)\n\tSSID: Cafe_Guest\nBSS aa:bb:cc:00:00:05(on wlan0)\n\tSSID: Attic\\xc3\\xa9\n")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_what_is_heard_at_home_is_skipped(self):
        path, found = self.dir / "c/skip", list(home.networks(self.IW))
        self.assertEqual(["My Net", "", "ATTabc123", "Cafe_Guest", "Attic\u00e9"], [n for _, n in found])
        _, stay = home.skip_heard(found, ["cafe*"], path)
        self.assertEqual(["ATTabc123", "Cafe_Guest"], stay)
        self.assertEqual(0o600, path.stat().st_mode & 0o777)
        macs, names = home.skip(path)
        self.assertEqual(({"aabbcc000001", "aabbcc000002", "aabbcc000005"}, {"My Net", "Attic\u00e9"}), (macs, names))
        self.assertEqual([], home.skip_heard(found, ["cafe*"], path)[0])            # nothing twice
        trips = Trips(self.dir / "t.db")
        self.addCleanup(trips.close)
        s = service.Service(ask=None, trips=trips, places=[], skipped=(macs, names), path="x", exports=self.dir)
        s.look(fud(0), gps(), T)
        s.look(fud(1, [net("aabbcc000002", name=b""), net("0000000000aa", name=b"My Net"), net("aabbcc000003", name=b"ATTabc123")]), gps(fix()), T)
        self.assertEqual(1, s.counts["WIFI"])

    def test_the_circle_holds_home_but_is_not_centered_on_it(self):
        away = []
        for _ in range(500):
            lat, lon, r = home.blur(60.0, -122.0, 250)
            away.append(meters(60.0, -122.0, lat, lon))
            self.assertLessEqual(away[-1] + 250, r)
        self.assertGreater(sum(away) / 500, 120)

    def test_one_circle_only(self):
        path = self.dir / "places"
        self.assertTrue(home.hide(37.0, -122.0, 250, [], path))
        places = service.private(path)
        self.assertFalse(home.hide(37.0, -122.0, 250, places, path))
        self.assertEqual(places, service.private(path))
        self.assertEqual(0o600, path.stat().st_mode & 0o777)


class Whole(unittest.TestCase):
    def test_the_guard_is_off_while_driving_and_comes_back(self):
        import threading
        with tempfile.TemporaryDirectory() as d:
            asked, n = [], iter(range(10 ** 6))

            def ask(name, cmd="state", **more):
                if cmd == "radio":
                    asked.append(more["set"])
                    return {"ok": True}
                return fud(next(n), [net()]) if name == "windrf-fud" else gps(fix())
            s = service.Service(ask=ask, trips=Trips(Path(d) / "t.db"), places=[], skipped=(set(), set()), path=f"{d}/s", exports=d)
            old, service.ASK_S = service.ASK_S, 0.001
            self.addCleanup(setattr, service, "ASK_S", old)
            t = threading.Thread(target=s.run)
            t.start()
            while not s.counts["WIFI"]:
                pass
            s.stopping.set()
            t.join(5)
            self.assertEqual(["guard off", "guard auto"], asked)
            again = Trips(Path(d) / "t.db")
            self.assertIsNotNone(again.list()[0]["ended"])
            again.close()


if __name__ == "__main__":
    unittest.main()
