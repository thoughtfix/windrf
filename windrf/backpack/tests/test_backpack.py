import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from windrf.backpack import cli, link, service
from windrf.backpack.api import COMMANDS, Backpack
from windrf.backpack.link import parse
from windrf.core import DeviceError
from windrf.core.protocol import checksum


def line(body):
    return f"${body}*{checksum(body):02x}"


HELLO = "H,fud,v0.69b,1,StickS3,1,1"
STATUS = "S,100,90000,48000,0,all,88,-1"
FLIPPER = "D,aabbccddeeff,B,HAK,H,-61,1,0," + b"Flipper".hex() + "," + b"Flip\x1b Bob".hex()


class FakeLink:
    """Plays its lines, then waits. Raises what it finds among them."""

    def __init__(self, *rows, mac="m"):
        self.rows, self.sent, self.mac = list(rows), [], mac

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def send(self, cmd):
        self.sent.append(cmd)

    def read(self):
        if self.rows:
            r = self.rows.pop(0)
            if isinstance(r, Exception):
                raise r
            return parse(line(r))
        time.sleep(0.005)


class Lines(unittest.TestCase):
    def test_a_detection_and_hostile_names(self):
        kind, d = parse("[ble] half a log line" + line(FLIPPER))
        self.assertEqual(("D", "aabbccddeeff", "HAK", -61, True, "Flip Bob"), (kind, d["key"], d["cat"], d["rssi"], d["active"], d["name"]))

    def test_junk_is_dropped(self):
        for bad in ("", "$", "*", "$*", "[ble] scan", line(HELLO)[:-1] + "0", line("D,x"), line("W,24,a,b,9"), line("Z,1"), line("D,a,B,HAK,H,-6,1,0,zz,")):
            with self.subTest(bad):
                self.assertIsNone(parse(bad))


class Choosing(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.mine, sensor = Path(tmp.name) / "b", Path(tmp.name) / "c5"
        sensor.write_text("AA:00:00:00:00:05\n")
        for name, value in (("MAC_FILE", self.mine), ("SENSOR_FILE", sensor),
                            ("ports", lambda: {"aa:00:00:00:00:05": "/c5", "aa:00:00:00:00:01": "/stick"})):
            p = mock.patch.object(link, name, value)
            p.start()
            self.addCleanup(p.stop)

    def test_never_the_sensor(self):
        with self.assertRaisesRegex(DeviceError, "sensor"):
            link.choose("aa:00:00:00:00:05")
        self.mine.write_text("aa:00:00:00:00:05")             # changed by hand
        with self.assertRaisesRegex(DeviceError, "sensor"):
            link.Link().__enter__()

    def test_only_a_board_that_is_there(self):
        with self.assertRaisesRegex(DeviceError, "no such board"):
            link.choose("aa:00:00:00:00:09")
        with self.assertRaisesRegex(DeviceError, "chosen"):
            link.Link().__enter__()
        link.choose("AA:00:00:00:00:01")
        self.assertEqual("aa:00:00:00:00:01", link.chosen())

    def test_it_powers_usb_only_when_no_sensor_is_set_up(self):
        link.choose("aa:00:00:00:00:01")
        switched = []
        with mock.patch.object(link, "ports", lambda: {}), mock.patch.object(link, "APPEAR_S", 0), \
                mock.patch.object(link.power, "is_on", lambda rail: False), \
                mock.patch.object(link.power, "switch", lambda rail, on: switched.append(on)):
            with self.assertRaisesRegex(DeviceError, "not on USB"):
                link.Link().__enter__()
            self.assertEqual([], switched)
            link.SENSOR_FILE.unlink()
            with self.assertRaisesRegex(DeviceError, "not on USB"):
                link.Link().__enter__()
            self.assertEqual([True, False], switched)


class Background(unittest.TestCase):
    def begin(self, *links, live=0.15):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for name, value in (("RETRY_S", 0.01), ("LIVE_S", live)):
            p = mock.patch.object(service, name, value)
            p.start()
            self.addCleanup(p.stop)
        left, self.mac = iter(links), "m"
        self.service = service.Service(lambda: next(left), str(Path(tmp.name) / "s"), lambda: self.mac)
        thread = threading.Thread(target=self.service.run)
        thread.start()

        def end():
            self.service.stopping.set()
            thread.join(5)
            self.assertFalse(thread.is_alive())
        self.addCleanup(end)

    def client(self):
        for _ in range(200):
            try:
                b = Backpack(self.service.path)
                self.addCleanup(b.close)
                return b
            except DeviceError:
                time.sleep(0.01)
        self.fail("no service")

    def until(self, ok):
        for _ in range(400):
            got = ok()
            if got:
                return got
            time.sleep(0.005)
        self.fail("never happened")

    def test_detections_and_readings(self):
        self.begin(FakeLink(HELLO, STATUS, "J,12,126", "G,-70,-99,0", "F,6,2,0,0,7,aabbccddeeff,-50", FLIPPER, FLIPPER.replace("-61", "-55")))
        b = self.client()
        d, = self.until(lambda: [r for r in b.heard()["rows"] if r["rssi"] == -55])     # repeats make one row
        self.assertEqual([], b.heard(d["n"])["rows"])
        s = b.state()
        self.assertEqual((True, "StickS3", 12, -70, 2), (s["connected"], s["board"]["board"], s["readings"]["busy24"]["busy"],
                                                        s["readings"]["sub433"]["peak"], s["readings"]["wifi"]["deauths"]))
        self.assertIn("12 of 126", "\n".join(cli.describe(s)))

    def test_a_waterfall_runs_only_while_watched(self):
        fake = FakeLink(HELLO, STATUS)
        self.begin(fake)
        b = self.client()
        self.until(lambda: fake.sent == ["wf off"])           # one may be left over from a crash
        self.assertEqual([], b.waterfall("433")["rows"])
        self.until(lambda: fake.sent[1:] == ["wf 433"])
        fake.rows += ["W,433,415000,449000," + "04" * 30, "W,24,2400000,2518000," + "1" * 60]
        row, = self.until(lambda: b.waterfall("433")["rows"])
        self.assertEqual((415000, 4, 60), (row["first_khz"], row["levels"][1], len(row["levels"])))
        self.assertEqual([], b.waterfall("433", row["n"])["rows"])
        self.until(lambda: fake.sent[2:] == ["wf off"])       # nobody asks any more
        self.assertIsNone(b.state()["waterfall"])

    def test_a_board_that_restarts_is_asked_again(self):
        fake = FakeLink(HELLO, STATUS)
        self.begin(fake, live=5)
        b = self.client()
        self.until(lambda: b.state()["connected"])
        b.waterfall("24")
        self.until(lambda: fake.sent[-1:] == ["wf 24"])
        fake.rows += [HELLO, STATUS.replace("100", "3")]
        self.until(lambda: fake.sent.count("wf 24") == 2)

    def test_a_missing_radio_or_band_is_refused(self):
        self.begin(FakeLink(HELLO[:-3] + "0,1"))
        b = self.client()
        self.until(lambda: b.state()["connected"])
        b.waterfall("24")
        for band in ("915", "x", None):
            with self.subTest(band), self.assertRaises(DeviceError):
                b.waterfall(band)

    def test_an_unplugged_board_comes_back(self):
        gone = DeviceError("lost the backpack")
        self.begin(FakeLink(HELLO, gone), FakeLink(gone), FakeLink(HELLO.replace("StickS3", "Cardputer")))
        b = self.client()
        self.until(lambda: b.state()["board"].get("board") == "Cardputer")
        self.assertEqual("", b.state()["problem"])

    def test_changing_to_another_board(self):
        first = FakeLink(HELLO, STATUS)
        self.begin(first, FakeLink(HELLO.replace("StickS3", "Cardputer"), mac="other"))
        b = self.client()
        self.until(lambda: b.state()["connected"])
        self.mac = "other"
        first.rows.append(STATUS)
        self.until(lambda: b.state()["board"].get("board") == "Cardputer")

    def test_another_protocol_is_refused(self):
        self.begin(*[FakeLink(HELLO.replace(",1,StickS3", ",2,StickS3")) for _ in range(500)])
        b = self.client()
        self.until(lambda: "protocol 2" in b.state()["problem"])
        self.assertFalse(b.state()["connected"])

    def test_the_api_is_whole_and_documented(self):
        doc = (Path(__file__).parents[1] / "API.md").read_text()
        self.begin(FakeLink(HELLO, STATUS, "J,1,126", "G,-70,-99,0", "F,6,2,0,0,7,a,-50", FLIPPER))
        b = self.client()
        row = self.until(lambda: b.heard()["rows"])[0]
        s = self.until(lambda: len(b.state()["readings"]) == 3 and b.state())
        for c in COMMANDS:
            self.assertTrue(callable(getattr(Backpack, c, None)), c)
            self.assertIn(f"| `{c}` |", doc)
        for field in (*s, *s["board"], *s["status"], *s["readings"], *row, "levels", "first_khz", "last_khz"):
            self.assertIn(f"`{field}`", doc)


if __name__ == "__main__":
    unittest.main()
