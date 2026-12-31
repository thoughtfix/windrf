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
    if body[0] == "@":
        return f"@{body[1:]}*{checksum(body[1:]):02X}"
    return f"${body}*{checksum(body):02x}"


HELLO = "H,fud,v0.69b,1,StickS3,1,1"
COMPANION = "H,fud,v0.80b,1,CardputerADV,0,0,wifi+ble+gps+companion"
STATUS = "S,100,90000,48000,0,all,88,-1"
FLIPPER = "D,aabbccddeeff,B,HAK,H,-61,1,0," + b"Flipper".hex() + "," + b"Flip\x1b Bob".hex()


class FakeLink:
    """Plays its lines, then waits. Raises what it finds among them."""

    def __init__(self, *rows, mac="m"):
        self.rows, self.sent, self.mac, self.passed = list(rows), [], mac, set()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def send(self, cmd):
        self.sent.append(cmd)

    def tell(self, cmd):
        self.sent.append(cmd.decode().split("*")[0].split(",")[0])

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
        self.usb = {"aa:00:00:00:00:05": "/c5", "aa:00:00:00:00:01": "/stick"}
        self.says, self.asked, self.when = {"/stick": "FUD-Firmware"}, [], 1
        sensor.write_text("AA:00:00:00:00:05\n")
        for name, value in (("MAC_FILE", self.mine), ("SENSOR_FILE", sensor),
                            ("ports", lambda: dict(self.usb)), ("plugged", lambda port: self.when), ("_asked", {})):
            p = mock.patch.object(link, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(link.boards, "ask", self.ask)
        p.start()
        self.addCleanup(p.stop)

    def ask(self, port, wait=0):
        self.asked.append(port)
        said = self.says.get(port)
        if isinstance(said, Exception):
            raise said
        return said and {"runs": said}

    def test_whatever_fud_board_is_there(self):
        self.assertEqual("aa:00:00:00:00:01", link.find()[0])               # none was ever chosen
        self.mine.write_text("aa:00:00:00:00:09\n")                         # the chosen one is at home
        self.assertEqual("aa:00:00:00:00:01", link.find()[0])
        self.assertIsNone(link.preferred())
        self.usb["aa:00:00:00:00:09"], self.says["/cardputer"] = "/cardputer", "FUD-Firmware"
        self.assertEqual("aa:00:00:00:00:09", link.find()[0])               # it goes first when it is there
        self.says["/cardputer"] = None                                      # and runs something else now
        self.assertEqual(("aa:00:00:00:00:01", {"aa:00:00:00:00:09"}), link.find()[::2])
        self.assertNotIn("/c5", self.asked)

    def test_other_boards_are_left_alone_until_plugged_in_again(self):
        self.says = {}
        for _ in range(6):
            with self.assertRaisesRegex(DeviceError, "says it runs FUD"):
                link.find()
        self.assertEqual(link.ASKS, len(self.asked))
        self.when, self.says = 2, {"/stick": "FUD-Firmware"}
        self.assertEqual("aa:00:00:00:00:01", link.find()[0])

    def test_a_board_that_was_busy_is_asked_again(self):
        self.says["/stick"] = DeviceError("in use by another program")
        for _ in range(5):
            with self.assertRaisesRegex(DeviceError, "in use"):
                link.find()
        self.says["/stick"] = "FUD-Firmware"
        self.assertEqual("aa:00:00:00:00:01", link.find()[0])

    def test_never_the_sensor(self):
        with self.assertRaisesRegex(DeviceError, "sensor"):
            link.choose("aa:00:00:00:00:05")
        self.mine.write_text("aa:00:00:00:00:05")             # changed by hand
        del self.usb["aa:00:00:00:00:01"]
        with self.assertRaisesRegex(DeviceError, "no FUD board"):
            link.Link().__enter__()
        self.assertEqual([], self.asked)

    def test_only_a_board_that_is_there(self):
        with self.assertRaisesRegex(DeviceError, "no such board"):
            link.choose("aa:00:00:00:00:09")
        link.choose("AA:00:00:00:00:01")
        self.assertEqual("aa:00:00:00:00:01", link.chosen())

    def test_it_powers_usb_only_when_no_sensor_is_set_up(self):
        link.choose("aa:00:00:00:00:01")
        switched = []
        with mock.patch.object(link, "ports", lambda: {}), mock.patch.object(link, "APPEAR_S", 0), \
                mock.patch.object(link.power, "is_on", lambda rail: False), \
                mock.patch.object(link.power, "switch", lambda rail, on: switched.append(on)):
            with self.assertRaisesRegex(DeviceError, "no FUD board"):
                link.Link().__enter__()
            self.assertEqual([], switched)
            link.SENSOR_FILE.unlink()
            with self.assertRaisesRegex(DeviceError, "no FUD board"):
                link.Link().__enter__()
            self.assertEqual([True, False], switched)


class Background(unittest.TestCase):
    def begin(self, *links, live=0.15):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for name, value in (("RETRY_S", 0.01), ("LIVE_S", live), ("SCAN_S", live)):
            p = mock.patch.object(service, name, value)
            p.start()
            self.addCleanup(p.stop)
        left, self.mac = iter(links), "m"
        self.service = service.Service(lambda: next(left), str(Path(tmp.name) / "s"), lambda: self.mac, lambda: "US")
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

    def test_networks_only_while_asked_for(self):
        fake = FakeLink(COMPANION, STATUS)
        self.begin(fake, live=0.3)
        b = self.client()
        self.until(lambda: b.state()["connected"])
        self.assertNotIn("#START", fake.sent)                 # nothing transmits because it is there
        self.assertEqual([], b.networks()["rows"])
        self.until(lambda: fake.sent[-2:] == ["#PLAN", "#START"])
        fake.rows += ["@S,1,9,0,0,0,0,0,1,60000,run", "P,1,37.000001,-122.000001,12,4,9,1797000000",
                      "@W,2,300,AA:BB:CC:00:00:01,-61,36,5180,3,4,4,18," + b"Cafe".hex(), "@B,3,0,AA:BB:CC:00:00:02,1,-70,3,004c,"]
        wifi, ble = self.until(lambda: len(b.networks()["rows"]) == 2 and b.networks()["rows"])
        self.assertEqual(("WIFI", "aabbcc000001", 36, "Cafe", 37.000001, 1797000000),
                         (*(wifi[k] for k in ("kind", "mac", "ch", "name")), wifi["place"]["lat"], wifi["place"]["time"]))
        self.assertEqual(("BLE", None), (ble["kind"], ble["auth"]))
        self.assertTrue(b.state()["scanning"])
        self.assertIn("TRANSMITS", "\n".join(cli.describe(b.state())))
        self.assertEqual([], b.networks(ble["n"])["rows"])
        self.until(lambda: fake.sent[-1] == "#STOP")          # nobody asks any more
        self.assertFalse(b.state()["scanning"])

    def test_a_board_in_use_by_hand_or_too_old(self):
        fake = FakeLink(COMPANION)
        self.begin(fake, FakeLink(HELLO), live=2)
        b = self.client()
        self.until(lambda: b.state()["connected"])
        b.networks()
        fake.rows.append("@A,1,START,err,busy")
        self.until(lambda: "by hand" in b.networks()["problem"])
        fake.rows.append(DeviceError("lost the backpack"))
        self.until(lambda: b.state()["board"].get("board") == "StickS3")
        with self.assertRaisesRegex(DeviceError, "0.80b"):
            b.networks()

    def test_a_place_is_only_for_what_was_heard_near_it(self):
        s = service.Service(None, "x")
        s.fixes += [(100, {"lat": 1}), (101, {"lat": 2})]
        self.assertEqual([None, 1, 2, 2, None], [(s.place(t) or {}).get("lat") for t in (90, 100.4, 100.6, 103, 110)])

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

    def test_a_chosen_board_that_is_no_fud_board_does_not_pull_it_away(self):
        first = FakeLink(HELLO, STATUS)
        first.passed = {"other"}
        self.begin(first)
        b = self.client()
        self.mac = "other"
        first.rows += [STATUS, FLIPPER]
        self.until(lambda: b.heard()["rows"])
        self.assertTrue(b.state()["connected"])

    def test_another_protocol_is_refused(self):
        self.begin(*[FakeLink(HELLO.replace(",1,StickS3", ",2,StickS3")) for _ in range(500)])
        b = self.client()
        self.until(lambda: "protocol 2" in b.state()["problem"])
        self.assertFalse(b.state()["connected"])

    def test_the_api_is_whole_and_documented(self):
        doc = (Path(__file__).parents[1] / "API.md").read_text()
        self.begin(FakeLink(COMPANION, STATUS, "J,1,126", "G,-70,-99,0", "F,6,2,0,0,7,a,-50", FLIPPER, "P,1,37.0,-122.0,12,4,9,",
                            "@B,3,0,AA:BB:CC:00:00:02,1,-70,3,004c,"))
        b = self.client()
        nets = self.until(lambda: b.networks()["rows"] and b.networks())
        row = self.until(lambda: b.heard()["rows"])[0]
        s = self.until(lambda: len(b.state()["readings"]) == 3 and b.state())
        for c in COMMANDS:
            self.assertTrue(callable(getattr(Backpack, c, None)), c)
            self.assertIn(f"| `{c}` |", doc)
        for field in (*s, *s["board"], *s["status"], *s["readings"], *row, *nets, *nets["rows"][0], *s["gps"], *s["gps"]["fix"], "levels", "first_khz", "last_khz"):
            self.assertIn(f"`{field}`", doc)


class Country(unittest.TestCase):
    def test_reads_what_iw_says(self):
        from windrf.backpack import link
        for out, want in (("global\ncountry US: DFS-FCC\n", "US"), ("global\ncountry 00: DFS-UNSET\n", "01"), ("", "01")):
            with self.subTest(want), mock.patch.object(link.subprocess, "run", return_value=mock.Mock(stdout=out)) as run:
                self.assertEqual(want, link.country())
                self.assertTrue(run.call_args[0][0][0].endswith("iw"))


if __name__ == "__main__":
    unittest.main()
