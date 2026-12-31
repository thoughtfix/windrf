import tempfile
import unittest
from unittest import mock
from pathlib import Path

from windrf.core.protocol import Event
from windrf.fud.detections import Ignore
from windrf.fud.engine import Engine
from windrf.core import DeviceError
from windrf.fud.tui import Tui
from .helpers import ap, ble
from .test_attacks import kick, visit


class FakeApi:
    """Answers like the service's client."""

    def __init__(self, eng):
        self.eng, self.entries, self.asked, self.refuse = eng, ["name My Flipper", "ssid Home"], [], False

    def __getattr__(self, what):
        def ask(*args, **how):
            self.asked.append((what, *args))
            if self.refuse:
                raise DeviceError("no room on the disk")
            if what == "unignore":
                self.entries.remove(args[0])
            return {"attacks": self.eng.attacks.list[::-1], "ignored": list(self.entries), "wipe": True, "unignore": True,
                    "record": "x.wrf" if args == (True,) else None,
                    "history": [dict(id=n, key="k", cat="camera", label="Ring", name="Front \u4f60 door with a long name", conf="M", src="W",
                                     active=0, following=0, first=n, last=n + 90, hits=3, best=-60) for n in range(30)]}[what]
        return ask


class FakePack:
    """Answers like the backpack's client."""
    BOARD = {"connected": True, "problem": "", "board": {"board": "StickS3", "firmware": "v1"}, "status": {}, "waterfall": None,
             "readings": {"busy24": {"t": 0, "busy": 7, "channels": 126}}}

    def __init__(self):
        self.n, self.closed = 0, False

    def state(self):
        return self.BOARD

    def waterfall(self, band, after):
        if band == "915":
            raise DeviceError("this board has no radio for that band")
        self.n += 1
        return {"rows": [{"n": self.n, "band": band, "first_khz": 2400000, "last_khz": 2518000, "levels": [self.n % 9] * 60}]}

    def close(self):
        self.closed = True


class Screen(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ignore = Path(self.tmp.name) / "ignore.txt"
        self.eng = Engine(Ignore(self.ignore))
        self.eng.store.start = -100                                  # past the start-up grace
        self.eng.feed(ble((0x09, b"Flipper Bob")), 0)
        for i in range(40):
            self.eng.feed(ble((0x03, b"\xed\xfe"), (0x09, "Tile \u4f60\u597d with a long name".encode()), mac=bytes([i + 5]) * 6), i)
            self.eng.feed(ap(b"net%d" % i, mac=bytes([i]) * 6, ch=36 + i), i)
        self.eng.feed(Event("N"), 50)
        self.eng.feed(Event("C", ch=36, fields=[36, 300, 90, 0, 0]), 50)
        self.eng.feed(kick(), 50)
        self.eng.feed(visit(1), 50)
        self.packs = []
        self.tui = Tui(self.eng, api=FakeApi(self.eng), pack=self.plug)

    def plug(self):
        self.packs.append(FakePack())
        return self.packs[-1]

    def test_backpack_and_waterfall(self):
        self.press(*self.to("backpack"))
        self.assertIn("7 of 126", self.text())
        self.press("down", "enter")
        self.text()
        text = self.text()
        self.assertIn("PAUSED", text)
        self.assertIn("2459 MHz", text)
        self.assertEqual(2, len(self.tui.fall))
        self.press("left")                                          # 915: refused, and the next try connects anew
        self.assertIn("no radio for that band", self.text())
        self.assertTrue(self.packs[0].closed)
        self.press("left")
        self.assertIn("433 MHz", self.text())
        self.assertEqual((2, 1), (len(self.packs), len(self.tui.fall)))
        self.press("back", "back")
        self.assertEqual("menu", self.tui.screen)

    def test_only_the_waterfalls_the_board_can_do(self):
        for radios, shown in (({"cc1101": False, "nrf24": False}, ()), ({"cc1101": True, "nrf24": False}, ("433", "915"))):
            board = {**FakePack.BOARD, "board": {**FakePack.BOARD["board"], **radios}}
            with self.subTest(shown), mock.patch.object(FakePack, "BOARD", board):
                self.tui.home()
                self.press(*self.to("backpack"))
                text = self.text()
                self.assertEqual(shown, tuple(b for b in ("Waterfall 2.4", "433", "915") if b in text))
                self.assertEqual(not shown, "No RF pack" in text)

    def test_no_backpack(self):
        def none():
            raise DeviceError("windrf-backpack is not running")
        self.tui.open_pack = none
        self.press(*self.to("backpack"))
        self.assertIn("windrf-backpack start", self.text())
        self.press("down", "enter")
        self.assertIn("not running", self.text())

    def press(self, *keys):
        for k in keys:
            self.tui.key(k)

    def text(self, w=60, h=18, t=60):
        return "\n".join(line.plain for line in self.tui.render(t, w, h))

    def to(self, item):
        """The keys from Home to a Menu entry."""
        return ("back", "m", *["down"] * self.tui.menu().index(item), "enter")

    def quiet(self):
        """Deals with the Flipper alarm, so Home shows its tiles."""
        self.text()
        self.press("back")

    def test_fits_small_screens_everywhere(self):
        paths = {"alarm": (), "home": ("back",), "cameras": ("back", "enter"), "log": self.to("log"),
                 "detail": ("enter",), "find": ("enter", "right", "right", "right", "enter"),
                 "menu": ("back", "m"), "attack": (*self.to("attacks"), "down", "enter"),
                 **{m: self.to(m) for m in ("nets", "ble", "channels", "about", "attacks", "history", "ignored", "wipe")}}
        for w, h in ((60, 18), (80, 24), (106, 30), (40, 12)):
            for name, keys in paths.items():
                with self.subTest(name, size=(w, h)):
                    for d in self.eng.store.dets.values():
                        d.acked = False
                    self.tui = Tui(self.eng, api=FakeApi(self.eng))
                    self.text(w, h)
                    for k in keys:
                        self.tui.key(k)
                        self.text(w, h)
                    self.assertEqual({"alarm": "home", "cameras": "list", "log": "list"}.get(name, name), self.tui.screen)
                    lines = self.tui.render(60, w, h)
                    self.assertEqual(h, len(lines))
                    self.assertLessEqual(max(line.cell_len for line in lines), w)

    def test_alarm_fills_home_and_enter_opens_it(self):
        self.assertIn("H A C K E R", self.text())
        self.press("enter")
        self.assertIn("Flipper Bob", self.text())
        self.assertEqual("detail", self.tui.screen)
        self.assertEqual([], self.tui.alarms())

    def test_a_new_alarm_brings_home_up(self):
        self.quiet()
        self.press("m")
        self.text()
        self.eng.feed(ble((0x09, b"Flipper Two"), mac=b"\x77" * 6), 60)
        self.assertIn("H A C K E R", self.text())
        self.assertEqual("home", self.tui.screen)

    def test_arrows_alone_reach_the_trackers_and_come_back(self):
        self.quiet()
        self.press("down", "down", "enter")
        self.assertIn("TRACKERS", self.text())
        self.press(*["down"] * 30)
        self.assertTrue(any("214" in str(s.style) for line in self.tui.render(60, 60, 18)[2:-1] for s in line.spans))
        self.press("enter")
        self.assertEqual("detail", self.tui.screen)
        self.press("enter")                             # the first action is Back
        self.press(*["pgup"] * 9, "enter")              # the first row is Home
        self.assertEqual("home", self.tui.screen)

    def test_ignore_from_the_action_bar(self):
        self.text()
        self.press("enter", "right", "right", "enter")
        self.assertIn("mac 0", self.ignore.read_text())
        self.assertEqual("home", self.tui.screen)
        self.assertEqual([], self.eng.feed(ble((0x09, b"Flipper Bob")), 70))

    def test_find_follows_the_signal(self):
        self.text()
        self.press("enter")
        flipper = self.tui.about.hit
        self.press("right", "right", "right", "enter")
        self.assertIn("listening...", self.text(t=60))      # its last signal is too old to count
        mac = bytes.fromhex(flipper.key)
        for t, rssi, word in ((61, -80, "steady"), (62, -50, "HOTTER"), (63, -50, "HOTTER")):
            self.eng.ble_seen[mac] = (t, rssi, "Flipper Bob")
            self.assertIn(word, self.text(t=t))
        self.press("enter")
        self.assertIn("steady", self.text(t=63))
        self.assertIn("signal lost", self.text(t=80))

    def test_menu_changes_the_radio(self):
        sent = []
        self.tui = Tui(self.eng, act=lambda what, arg: sent.append((what, arg)) if what == "radio" else None)
        self.quiet()
        self.press(*self.to("guard")[1:], "down", "enter")
        self.eng.hello = ["companion", "0.4.1", "2", "", "", "c5"]
        self.eng.status = ["9", "1", "1", "0", "1", "0", "2", "ext", "active"]
        self.assertIn("ASKING", self.text())
        self.press("enter", "down", "enter")
        self.assertEqual([("radio", c) for c in ("guard auto", "scan active", "scan passive", "band all")], sent)

    def test_attack_watch_opens_an_entry(self):
        self.quiet()
        for t in range(51, 54):
            self.eng.feed(kick(), t)
            self.eng.feed(visit(20), t)
        self.text()
        self.press("back", *self.to("attacks")[1:])
        self.assertRegex(self.text(), r"ATTACK +61")
        self.press("down", "enter")
        text = self.text()
        self.assertIn("61 deauth", text)
        self.assertIn("everyone", text)
        self.eng.attacks.list[-1]["deauth"] = 99                # still going on
        self.tui.fetched.clear()
        self.assertIn("99 deauth", self.text())

    def test_a_deauth_alarm_cannot_be_ignored(self):
        self.quiet()
        for t in range(51, 54):
            self.eng.feed(kick(), t)
            self.eng.feed(visit(20), t)
        self.text()
        self.press("enter")
        self.assertNotIn("Ignore", self.text())
        self.press("i")
        self.assertIn("deauth:flood", self.eng.store.dets)

    def test_only_the_service_offers_its_features(self):
        self.tui = Tui(self.eng)
        self.quiet()
        self.press("m")
        self.assertNotIn("Delete", self.text())
        self.assertIn("Attack watch", self.text())

    def test_record_ignored_and_wipe(self):
        self.quiet()
        self.press(*self.to("record")[1:])
        self.assertIn("recording everything", self.text())
        self.tui.recording = {"file": "x", "bytes": 2_000_000}
        self.assertIn("2.0 MB", self.text())
        self.press("enter")
        self.assertIn("stopped", self.text())
        self.press("back", *self.to("ignored")[1:], "down", "enter")
        self.assertEqual(["ssid Home"], self.tui.api.entries)
        self.press("back", "back", *self.to("wipe")[1:], "enter")       # the first row is the way out
        self.assertNotIn(("wipe",), self.tui.api.asked)
        self.press("enter", "down", "enter")
        self.assertIn(("wipe",), self.tui.api.asked)

    def test_a_refusal_is_shown(self):
        self.quiet()
        self.tui.api.refuse = True
        self.press(*self.to("record")[1:])
        self.assertIn("no room on the disk", self.text())

    def test_held_and_split_keys(self):
        from windrf.fud.tui import split_keys
        self.assertEqual((["down"] * 3 + ["enter"], ""), split_keys("\x1b[B" * 3 + "\r"))
        self.assertEqual((["down"], "\x1b["), split_keys("\x1b[B\x1b["))
        self.assertEqual((["back"], ""), split_keys("\x1b"))
        self.assertEqual((["pgdn", "q"], ""), split_keys("\x1b[6~q"))

    def test_quit(self):
        self.assertIs(False, self.tui.key("q"))


if __name__ == "__main__":
    unittest.main()
