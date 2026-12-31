import tempfile
import unittest
from pathlib import Path
from unittest import mock

from windrf.core import DeviceError, boards
from windrf.core.protocol import checksum


def line(body):
    return f"${body}*{checksum(body):02x}"


def node_hello(board):
    body = f"H,1,aabbcc000003,0.4.1,1.0,4,0,{board},wifi24+wifi5+compat+ble+obsclock1,US,0,idle"
    return f"@{body}*{checksum(body):02X}"


class Hello(unittest.TestCase):
    def test_fud_with_its_abilities(self):
        b = boards.hello(line("H,fud,v0.69b,1,StickS3,1,1,wifi+ble+cc1101+433+915+nrf24+ir+screen"))
        self.assertEqual(("FUD-Firmware", "StickS3", "v0.69b"), (b["runs"], b["board"], b["firmware"]))
        self.assertIn("ir", b["abilities"])

    def test_older_fud_is_judged_by_its_radios(self):
        b = boards.hello(line("H,fud,v0.69b,1,CardputerADV,0,1"))
        self.assertEqual(["wifi", "ble", "nrf24"], b["abilities"])

    def test_the_sensor(self):
        b = boards.hello(node_hello("c5"))
        self.assertEqual((boards.COMPANION, "c5", "0.4.1", ["wifi", "wifi5", "ble"]), (b["runs"], b["board"], b["firmware"], b["abilities"]))

    def test_a_fud_boards_node_hello_is_left_for_its_own(self):
        self.assertIsNone(boards.hello(node_hello("fud-s3")))

    def test_anything_else(self):
        for text in ("ordinary log", "$H,fud,v1,1,StickS3,1,1*00", line("D,aabb,B,HAK,H,-61,1,0,41,42"), line("H,other,1,2,3,4,5")):
            with self.subTest(text):
                self.assertIsNone(boards.hello(text))


class Look(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        (d / "c5").write_text("aa:aa:aa:aa:aa:aa\n")
        (d / "pack").write_text("bb:bb:bb:bb:bb:bb\n")
        for target, f in (("windrf.core.boards.SENSOR_FILE", d / "c5"), ("windrf.backpack.link.MAC_FILE", d / "pack")):
            p = mock.patch(target, f)
            p.start()
            self.addCleanup(p.stop)
        self.dir = d

    def test_every_kind(self):
        ports = {"aa:aa:aa:aa:aa:aa": "/dev/a", "bb:bb:bb:bb:bb:bb": "/dev/b", "cc:cc:cc:cc:cc:cc": "/dev/c",
                 "dd:dd:dd:dd:dd:dd": "/dev/d", "ee:ee:ee:ee:ee:ee": "/dev/e"}
        asked = []

        def services(name):
            if name == "windrf-fud":
                return {"sensor_on": True, "sensor": {"firmware": "0.4.1", "board": "c5"}}
            raise DeviceError("windrf-backpack is not running")

        def asker(port):
            asked.append(port)
            if port == "/dev/b":
                return {"runs": "FUD-Firmware", "firmware": "v0.69b", "board": "StickS3", "abilities": ["wifi", "ble", "cc1101"]}
            if port == "/dev/c":
                return {"runs": "FUD-Firmware", "firmware": "v0.69b", "board": "CardputerADV", "abilities": ["wifi", "ble"]}
            if port == "/dev/d":
                raise DeviceError("in use by another program")
            return None

        found = boards.look(services=services, asker=asker, found=lambda: ports, ids=lambda: ["0bda:2838", "1d50:615e"], rail=None)
        by = {b["mac"] or b["board"]: b for b in found}
        self.assertEqual(("sensor", "windrf-fud", "c5"), (by["aa:aa:aa:aa:aa:aa"]["role"], by["aa:aa:aa:aa:aa:aa"]["by"], by["aa:aa:aa:aa:aa:aa"]["board"]))
        self.assertNotIn("/dev/a", asked)                       # the running service answered for it
        self.assertEqual(("backpack", "StickS3"), (by["bb:bb:bb:bb:bb:bb"]["role"], by["bb:bb:bb:bb:bb:bb"]["board"]))
        self.assertIsNone(by["cc:cc:cc:cc:cc:cc"]["role"])
        self.assertEqual("in use by another program", by["dd:dd:dd:dd:dd:dd"]["problem"])
        self.assertIn("neither", by["ee:ee:ee:ee:ee:ee"]["problem"])
        self.assertEqual(["sdr"], by["RTL-SDR"]["abilities"])
        self.assertEqual(6, len(found))

    def test_the_one_being_read_is_the_backpack(self):
        ports = {"bb:bb:bb:bb:bb:bb": "/dev/b", "cc:cc:cc:cc:cc:cc": "/dev/c"}
        fud = {"runs": "FUD-Firmware", "firmware": "v0.80b", "board": "StickS3", "abilities": ["wifi"]}
        board = {"firmware": "v0.80b", "board": "CardputerADV", "abilities": ["wifi", "scout"]}
        look = lambda pack: boards.look(services=lambda n: pack if n == "windrf-backpack" else {}, asker=lambda p: dict(fud),
                                        found=lambda: ports, ids=lambda: [], rail=None)
        self.assertEqual([None, "backpack"], [b["role"] for b in look({"mac": "cc:cc:cc:cc:cc:cc", "board": board})])
        self.assertEqual(["backpack", None], [b["role"] for b in look({"mac": "", "board": {}})])
        del ports["bb:bb:bb:bb:bb:bb"]                          # the chosen one is not here: the other will do
        self.assertEqual(["backpack"], [b["role"] for b in look({})])

    def test_a_board_says_what_is_on_it(self):
        for board, can, want in (("StickS3", ["cc1101"], "M5StickS3 with RF pack"), ("CardputerADV", ["scout"], "Cardputer ADV with Scout Cap"),
                                 ("CardputerADV", [], "Cardputer ADV")):
            self.assertEqual(want, boards.title({"board": board, "abilities": can}))
        self.assertEqual("M5StickS3 with RF pack", boards.title({"board": "StickS3", "abilities": [], "nrf24": True}))

    def test_only_the_sensor_firmware_makes_a_sensor(self):
        found = [{"mac": "cc:cc:cc:cc:cc:cc", "runs": "FUD-Firmware"}, {"mac": "ee:ee:ee:ee:ee:ee", "runs": boards.COMPANION},
                 {"mac": "bb:bb:bb:bb:bb:bb", "runs": boards.COMPANION}]
        with self.assertRaisesRegex(DeviceError, "only a board"):
            boards.use_as_sensor("cc:cc:cc:cc:cc:cc", found)
        with self.assertRaisesRegex(DeviceError, "is the backpack"):
            boards.use_as_sensor("bb:bb:bb:bb:bb:bb", found)
        boards.use_as_sensor("ee:ee:ee:ee:ee:ee", found)
        self.assertEqual("ee:ee:ee:ee:ee:ee\n", (self.dir / "c5").read_text())


    def test_a_rail_that_was_off_is_off_again(self):
        rail, ports = mock.Mock(), {}
        rail.is_on.return_value = False
        rail.switch.side_effect = lambda name, on: ports.update({"aa:aa:aa:aa:aa:aa": "/dev/a"} if on else {})
        with mock.patch("windrf.core.boards.time.sleep"):
            found = boards.look(services=lambda n: {}, asker=lambda p: None, found=lambda: dict(ports), ids=lambda: [], rail=rail)
        self.assertEqual(["aa:aa:aa:aa:aa:aa"], [b["mac"] for b in found])
        self.assertEqual([mock.call("USB", True), mock.call("USB", False)], rail.switch.call_args_list)


class Asking(unittest.TestCase):
    def test_asks_both_and_lets_fud_go(self):
        written = []

        class Port:
            SerialException = OSError

            def __init__(self):
                self.out = (line("H,fud,v0.69b,1,StickS3,1,1,wifi+ble") + "\n").encode()

            def open(self):
                pass

            def write(self, b):
                written.append(b)

            def read(self, n):
                out, self.out = self.out, b""
                return out

            def close(self):
                pass

        fake = mock.Mock(Serial=Port, SerialException=OSError)
        b = boards.ask("/dev/x", serial=fake, wait=1)
        self.assertEqual("StickS3", b["board"])
        self.assertEqual([boards.ASK, b"link off\n"], written)

    def test_asks_again_if_the_answer_is_lost(self):
        written, clock = [], [0.0]

        class Port:
            def open(self):
                pass

            def write(self, b):
                written.append(b)

            def read(self, n):
                clock[0] += 0.1
                return (node_hello("c5") + "\n").encode() if written.count(boards.ASK) == 2 else b""

            def close(self):
                pass

        fake = mock.Mock(Serial=Port, SerialException=OSError)
        with mock.patch("windrf.core.boards.time.monotonic", lambda: clock[0]):
            b = boards.ask("/dev/x", serial=fake)
        self.assertEqual(boards.COMPANION, b["runs"])
        self.assertEqual(2, written.count(boards.ASK))
