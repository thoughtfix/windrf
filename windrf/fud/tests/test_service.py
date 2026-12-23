import tempfile
import threading
import time
import unittest
import unittest.mock
from pathlib import Path

from windrf.core import DeviceError
from windrf.core.service import Client
from windrf.fud.detections import Ignore
from windrf.fud.engine import Engine
from windrf.fud.history import History
from windrf.fud.service import Service
from windrf.fud.tui import Tui
from windrf.fud import pack
from windrf.fud.api import COMMANDS, RADIO, Fud
from .helpers import ad, line
from .test_attacks import PWN_ADDR, kick


class FakeSensor:
    """Plays its lines once, then stays quiet."""

    def __init__(self, rows):
        self.rows, self.sent = list(rows), []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def send(self, cmd):
        self.sent.append(cmd)

    def readline(self):
        if self.rows:
            return line(self.rows.pop(0))
        time.sleep(0.01)
        return ""


class Once(FakeSensor):
    """Stops the service when its lines are used up."""

    def __init__(self, rows, stopping):
        super().__init__(rows)
        self.stopping = stopping

    def readline(self):
        if len(self.rows) == 1:
            self.stopping.set()
        return super().readline()


class Background(unittest.TestCase):
    FLIPPER = "B,010203040506,0,-40,1,0," + ad((0x03, b"\x81\x30"), (0x09, b"Flipper Bob")).hex()
    ROWS = ["H,windrf-c5,0.5,2,v5", FLIPPER, "A,0a0b0c0d0e0f,6,-50,3,0,486f6d65", "N,000000000000,0,0,1,0,",
            "C,6,300,30,0,0"]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.sock = str(self.dir / "s")

    fix, private = None, []

    def follow(self, stopping, take, tell):
        """No backpack, whatever is plugged in."""
        self.take, self.tell = take, tell

    def begin(self, sensors, ready=lambda s: s["networks"] and s["channels"]):
        sensors = iter(sensors)

        def opener():
            s = next(sensors)
            if s is None:
                raise DeviceError("unplugged")
            return s or None
        self.service = Service(opener, ("band 2",), History(self.dir / "h.db"), Ignore(self.dir / "ignore.txt"), path=self.sock,
                               recordings=self.dir / "rec", follow=self.follow, locate=lambda: self.fix, privacy=lambda: self.private,
                               places_file=self.dir / "places")
        self.thread = threading.Thread(target=self.service.run)
        self.thread.start()
        self.addCleanup(self.end)
        return self.wait(ready)

    def wait(self, ok):
        for _ in range(500):
            try:
                c = Client("test", self.sock)
                s = c.ask("state")
                c.close()
                if ok(s):
                    return s
            except DeviceError:
                pass
            time.sleep(0.01)
        self.fail("the service never got there")

    def end(self):
        self.service.stopping.set()
        self.thread.join(5)
        self.assertFalse(self.thread.is_alive())

    def ask(self, cmd, **more):
        c = Client("test", self.sock)
        self.addCleanup(c.close)
        return c.ask(cmd, **more)

    def test_state_survives_the_socket(self):
        sensor = FakeSensor(self.ROWS)
        state = self.begin([sensor])
        self.assertEqual(["band 2"], sensor.sent)
        eng = Engine()
        eng.load_state(state)
        self.assertEqual("Flipper", eng.store.listing()[0][0].hit.label)
        self.assertEqual((b"Home", 6), (eng.networks[0].data, eng.networks[0].ch))
        self.assertEqual(1, len(eng.store.counts["hackdev"]))
        self.assertEqual(18, len(Tui(eng).render(time.time(), 60, 18)))

    def test_radio_settings_reach_the_sensor_and_are_kept(self):
        sensor = FakeSensor(self.ROWS)
        self.begin([sensor])
        self.ask("radio", set="scan active")
        self.ask("radio", set="band all")
        with self.assertRaises(DeviceError):
            self.ask("radio", set="reboot")
        for _ in range(200):
            if len(sensor.sent) == 3:
                break
            time.sleep(0.01)
        self.assertEqual(["band 2", "scan active", "band all"], sensor.sent)
        self.assertEqual(["scan active", "band all"], self.service.setup)

    def test_recording(self):
        path = self.dir / "r.wrf"
        self.begin([FakeSensor(self.ROWS)])
        self.service.record(path)
        self.service.read(Once(self.ROWS, self.service.stopping))
        self.assertEqual(len(self.ROWS), len(path.read_text().splitlines()))
        self.assertEqual(0o600, path.stat().st_mode & 0o777)

    def test_history_is_private_and_outlives_the_service(self):
        self.begin([FakeSensor(self.ROWS)])
        self.end()
        self.assertEqual(0o600, (self.dir / "h.db").stat().st_mode & 0o777)
        h = History(self.dir / "h.db")
        self.addCleanup(h.close)
        rows = h.recent(10)
        self.assertEqual([("Flipper", "Flipper Bob", -40)], [(r["label"], r["name"], r["best"]) for r in rows])

    def test_ack_ignore_and_wipe(self):
        self.begin([FakeSensor(self.ROWS)])
        self.assertTrue(self.ask("ack", key="010203040506")["ok"])
        self.assertTrue(self.ask("state")["dets"][0]["acked"])
        self.assertTrue(self.ask("ignore", key="010203040506")["ok"])
        self.assertEqual([], self.ask("state")["dets"])
        self.assertIn("mac 010203040506", (self.dir / "ignore.txt").read_text())
        self.ask("wipe")
        self.assertEqual(0, self.service.history.summary()[0])
        with self.assertRaises(DeviceError):
            self.ask("nonsense")

    def test_a_lost_sensor_is_retried(self):
        from windrf.fud import service
        old, service.RETRY_S = service.RETRY_S, 0.01
        self.addCleanup(setattr, service, "RETRY_S", old)
        state = self.begin([None, None, FakeSensor(self.ROWS)])
        self.assertTrue(state["connected"])
        self.assertEqual([], state["errors"])

    def fud(self):
        f = Fud(self.sock)
        self.addCleanup(f.close)
        return f

    def test_a_pwnagotchi_attack_from_the_wire_to_the_screen(self):
        k = kick(PWN_ADDR)
        rows = self.ROWS + [f"M,{k.mac.hex()},6,-55,12,0,{k.data.hex()}", "C,6,500,90,1,0"]
        self.begin([FakeSensor(rows)])
        self.service.engine.store.start = 1                    # not the start-up grace
        state = self.wait(lambda s: s["attacks"]["recent"] and s["attacks"]["recent"][0]["alarm"])
        self.assertIn("deauth:flood", [d["hit"]["key"] for d in state["dets"]])
        f = self.fud()
        e, = f.attacks(alarms=True)
        self.assertEqual((1, {"deadbeefdead": 1}, "pwnagotchi"), (e["deauth"], e["senders"], e["pwnagotchi"]))
        with self.assertRaises(DeviceError):
            f.ignore("deauth:flood")
        eng = Engine()
        eng.load_state(f.state())
        tui = Tui(eng, api=f)
        tui.go("attacks")
        self.assertIn("Pwnagotchi", "\n".join(x.plain for x in tui.render(time.time(), 60, 18)))
        self.end()
        h = History(self.dir / "h.db")
        self.addCleanup(h.close)
        self.assertEqual(1, len(h.attacks(10)))                # saved once, and it outlives the service
        h.wipe()
        self.assertEqual([], h.attacks(10))

    def test_the_backpack_joins_in(self):
        self.begin([FakeSensor(self.ROWS)])
        self.assertIsNone(self.ask("state")["backpack"])
        jam = pack.to_hit(dict(key="323400000000", src="R", cat="ATK", conf="M", rssi=-40, active=True, by_name=False,
                               label="2.4 jam", name="2.4G 96 ch hot"))
        self.take([(time.time(), jam)])
        self.tell({"connected": True, "board": "StickS3"})
        s = self.ask("state")
        self.assertEqual("StickS3", s["backpack"]["board"])
        self.assertIn("jam:24", [d["hit"]["key"] for d in s["dets"]])
        with self.assertRaises(DeviceError):
            self.ask("ignore", key="jam:24")
        self.assertTrue(self.ask("ack", key="jam:24")["ok"])
        self.assertEqual("2.4 jam", self.fud().history(cat="attack")[0]["label"])

    def test_the_backpack_alone(self):
        from itertools import repeat
        self.assertFalse(self.begin(repeat(False), ready=lambda s: True)["connected"])
        rows = [pack.to_hit(dict(key=k, src="B", cat="TRK", conf="H", rssi=-50, active=False, by_name=False, label=what, name=""))
                for k, what in (("01" * 6, "Tile"), ("02" * 6, "AirTag"))]
        self.take([(time.time(), h) for h in rows])
        self.tell({"connected": True, "board": "StickS3"})
        s = self.ask("state")
        self.assertEqual((True, False, []), (s["connected"], s["sensor_on"], s["errors"]))
        self.assertEqual(["Tile", "AirTag?"], [d["hit"]["label"] for d in s["dets"]])
        self.assertEqual(["Tile"], [r["label"] for r in self.fud().history()])         # guesses are not kept
        eng = Engine()
        eng.load_state(s)
        tui = Tui(eng, api=self.fud())
        tui.backpack = s["backpack"]
        self.assertIn("StickS3", tui.render(time.time(), 60, 18)[0].plain)
        self.assertFalse({"nets", "ble", "channels", "guard", "band", "record"} & set(tui.menu()))
        for d in self.service.engine.store.dets.values():
            d.last -= 9999
        self.tell({"connected": True, "board": "StickS3"})                             # no sensor, and still it forgets
        self.assertEqual([], self.ask("state")["dets"])

    def test_a_lost_sensor_leaves_nothing_stale(self):
        self.begin([FakeSensor(self.ROWS)])
        self.tell({"connected": True, "board": "StickS3"})
        self.service.open_sensor = lambda: None
        self.service.engine.store.start = 1
        with unittest.mock.patch.object(FakeSensor, "readline", side_effect=DeviceError("unplugged")):
            s = self.wait(lambda s: not s["sensor_on"])
        self.assertEqual((True, [], [], None, 1), (s["connected"], s["networks"], s["channels"], s["hello"], len(s["dets"])))

    def test_start_needs_something_to_listen_with(self):
        import argparse
        from windrf.fud import service
        with unittest.mock.patch.object(service, "MAC_FILE", self.dir / "none"), \
                unittest.mock.patch.object(service.Client, "alive", lambda name: False), self.assertRaisesRegex(DeviceError, "windrf-backpack first"):
            service.start(argparse.Namespace(port=None))

    def test_places_only_when_asked_and_never_at_home(self):
        from windrf.fud import service
        self.addCleanup(setattr, service, "LOCATE_S", service.LOCATE_S)
        service.LOCATE_S = 0.01
        self.fix, self.private = {"lat": 37.0, "lon": -122.0, "accuracy": 10}, [(37.0, -122.0, 500)]
        self.begin([FakeSensor(self.ROWS)])
        self.wait(lambda s: self.service.engine.store.here)
        tile = lambda t: [(t, pack.to_hit(dict(key="0a" * 6, src="B", cat="TRK", conf="H", rssi=-50, active=False, by_name=False, label="Tile", name="")))]
        self.take(tile(time.time()))
        self.assertEqual([], self.ask("state")["dets"][-1]["spots"])               # not asked for
        self.assertTrue(self.fud().places(True))
        self.assertEqual([], self.ask("state")["dets"][-1]["spots"])               # at home
        self.fix = {"lat": 37.01, "lon": -122.0, "accuracy": 10}
        self.wait(lambda s: self.service.engine.store.here[0] == 37.01)
        self.take(tile(time.time()))
        d = self.ask("state")["dets"][-1]
        self.assertEqual([[37.01, -122.0]], [s[1:] for s in d["spots"]])
        self.assertTrue(d["following"] is False)                                     # 1 km, but not 10 minutes
        self.assertEqual("on\n", (self.dir / "places").read_text())
        self.end()
        h = History(self.dir / "h.db")
        self.addCleanup(h.close)
        import json
        self.assertEqual([[37.01, -122.0]], [s[1:] for s in json.loads(h.recent(10, "tracker")[0]["spots"])])

    def test_history_ignore_list_and_recording_through_the_client(self):
        self.begin([FakeSensor(self.ROWS)])
        f = self.fud()
        row, = f.history(cat="hackdev")
        self.assertEqual("Flipper Bob", row["name"])
        self.assertEqual([], f.history(after=row["id"]))
        (self.dir / "ignore.txt").write_text("# mine\n")
        f.ignore("010203040506")
        self.assertEqual(["mac 010203040506"], f.ignored())
        self.assertTrue(f.unignore("mac 01:02:03:04:05:06"))
        self.assertFalse(f.unignore("mac 010203040506"))
        self.assertEqual("# mine\n", (self.dir / "ignore.txt").read_text())
        file = Path(f.record(True))
        self.assertEqual((self.dir / "rec", 0o600), (file.parent, file.stat().st_mode & 0o777))
        self.assertEqual(str(file), f.record(True))            # already on: the same one
        self.assertEqual(str(file), f.state()["recording"]["file"])
        self.assertIsNone(f.record(False))
        self.assertIsNone(f.state()["recording"])

    def test_bad_requests_are_refused_and_the_service_lives(self):
        self.begin([FakeSensor(self.ROWS)])
        for cmd, more in (("history", {"n": "x"}), ("history", {"n": None}), ("history", {"cat": "x"}), ("record", {}),
                          ("record", {"on": "yes"}), ("ignore", {"key": []}), ("unignore", {"entry": 5}), ("radio", {}), ("nope", {})):
            with self.subTest(cmd, **more), self.assertRaisesRegex(DeviceError, "."):
                self.ask(cmd, **more)
        self.assertTrue(self.ask("state")["connected"])

    def test_the_api_is_whole_and_documented(self):
        text = (Path(__file__).parents[1] / "API.md").read_text()
        state = self.begin([FakeSensor(self.ROWS)])
        info = self.fud().info()
        self.assertEqual((set(COMMANDS), list(RADIO)), (set(info["commands"]), info["radio"]))
        for c in COMMANDS:
            self.assertTrue(callable(getattr(Fud, c, None)), c)
            self.assertIn(f"| `{c}` |", text)
        from windrf.fud.attacks import Attacks
        entry = Attacks().current(0)
        for field in (*state, *state["dets"][0], *state["dets"][0]["hit"], *entry, *self.service.history.recent(1)[0].keys()):
            if field not in ("place", "row", "ssid_based", "bundle"):      # inner workings
                self.assertIn(f"`{field}`", text)

    def test_unit_files(self):
        import argparse
        from windrf.core.unit import write_unit
        from windrf.fud.service import command
        args = argparse.Namespace(band="all", antenna="ext", keep_days=30, active=False, no_guard=True, keep_power=False,
                                  port=None, record="/tmp/100% mine.wrf")
        unit, extra = self.dir / "u/windrf-fud.service", self.dir / "r/windrf-fud.service.d/once.conf"
        once = ["--record", args.record]
        write_unit("windrf-fud", "x", command(args), once, self.dir / "u", self.dir / "r")
        self.assertIn('"--band" "all"', unit.read_text())
        self.assertIn('"--no-guard"', unit.read_text())
        self.assertNotIn("--record", unit.read_text())          # must not come back after a reboot
        self.assertIn('"--record" "/tmp/100%% mine.wrf"', extra.read_text())
        write_unit("windrf-fud", "x", command(args), (), self.dir / "u", self.dir / "r")
        self.assertFalse(extra.exists())

    def test_old_history_is_pruned(self):
        self.begin([FakeSensor(self.ROWS)])
        self.end()
        h = History(self.dir / "h.db")
        self.addCleanup(h.close)
        h.prune(1)
        self.assertEqual(1, h.summary()[0])
        h.prune(-1)
        self.assertEqual(0, h.summary()[0])


if __name__ == "__main__":
    unittest.main()
