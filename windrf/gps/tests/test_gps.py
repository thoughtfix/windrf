import json
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path

from windrf.core import DeviceError
from windrf.core.service import Client
from windrf.gps import service
from windrf.gps.cli import describe

TPV = {"class": "TPV", "mode": 3, "time": "2026-12-20T17:00:00.000Z", "lat": 37.5, "lon": -122.25, "altMSL": 20.5, "epx": 3.0, "epy": 7.5, "speed": 1.5}
SKY = {"class": "SKY", "hdop": 1.4, "satellites": [{"PRN": 3, "ss": 38.0, "used": True}, {"PRN": 9, "ss": 12.0, "used": False}]}


class Reports(unittest.TestCase):
    def take(self, *rows):
        s = service.Service(path="x")
        for m in rows:
            s.take(m, time.time())
        return s.answer({"cmd": "state"})

    def test_a_fix(self):
        s = self.take(SKY, TPV)
        self.assertEqual((37.5, 20.5, 7.5, 1797786000), tuple(s["fix"][k] for k in ("lat", "alt", "accuracy", "time")))
        self.assertEqual((1, 2), (s["used"], len(s["sats"])))

    def test_no_fix(self):
        for bad in ({**TPV, "mode": 1}, {**TPV, "lat": None}, {**TPV, "lat": 0, "lon": 0}, {**TPV, "lon": float("nan")}, {"class": "TPV"}):
            with self.subTest(bad):
                self.assertIsNone(self.take(bad)["fix"])

    def test_accuracy_from_the_satellites_if_need_be(self):
        bare = {k: v for k, v in TPV.items() if k not in ("epx", "epy")}
        self.assertEqual(7.0, self.take(SKY, bare)["fix"]["accuracy"])
        self.assertIsNone(self.take(bare)["fix"]["accuracy"])

    def test_an_old_fix_is_no_fix(self):
        s = service.Service(path="x")
        s.take(TPV, time.time() - 60)
        state = s.answer({"cmd": "state"})
        self.assertEqual((None, 37.5), (state["fix"], state["last"]["lat"]))

    def test_a_sky_report_without_satellites_keeps_them(self):
        self.assertEqual(2, len(self.take(SKY, {"class": "SKY", "hdop": 2.0})["sats"]))

    def test_satellites_the_receiver_hears_before_gpsd_names_them(self):
        s = service.Service(path="x")
        now = time.time()
        for line in ("$GPGSV,1,1,01,07,,,18,0*6A", "$GLGSV,2,1,05,79,,,31,88,,,24,70,12,300,,71,,,20,0*00", "$GLGSV,2,2,05,72,,,33,0*00",
                     "$GAGSV,1,1,01,07,,,22,0*00", "$GPGSV,1,1,x*00", "$GPTXT,01,01,01,ANTENNA OPEN*25", "$GPGSV"):
            s.take_line(line, now)
        state = s.answer({"cmd": "state"})
        self.assertEqual({7: 18, 79: 31, 88: 24, 70: None, 71: 20, 72: 33, 307: 22}, {x["id"]: x["snr"] for x in state["sats"]})
        self.assertIn("6 heard, 2 of them strong", describe({**state, "connected": True}))
        s.take({"class": "SKY", "satellites": [{"PRN": 7, "ss": 40.0, "used": True}]}, now)
        state = s.answer({"cmd": "state"})
        self.assertEqual((1, 7, 40), (state["used"], len(state["sats"]), state["sats"][0]["snr"]))      # gpsd's word counts
        s.own = {k: (now - 60, v) for k, (_, v) in s.own.items()}
        self.assertEqual(1, len(s.answer({"cmd": "state"})["sats"]))


class Following(unittest.TestCase):
    def test_gpsd_goes_away_and_comes_back(self):
        old, service.RETRY_S = service.RETRY_S, 0.01
        self.addCleanup(setattr, service, "RETRY_S", old)
        ends = []

        def connect():
            a, b = socket.socketpair()
            ends.append(b)
            self.addCleanup(b.close)
            return a
        with tempfile.TemporaryDirectory() as d:
            s = service.Service(connect, str(Path(d) / "s"))
            t = threading.Thread(target=s.run)
            t.start()
            self.addCleanup(lambda: (s.stopping.set(), t.join(5)))

            def until(ok):
                for _ in range(500):
                    try:
                        c = Client("gps", s.path)
                        state = c.ask("state")
                        c.close()
                        if ok(state):
                            return state
                    except DeviceError:
                        pass
                    time.sleep(0.01)
                self.fail("never happened")
            until(lambda s: ends)
            text = b"junk\n" + json.dumps(TPV).encode() + b"\n"
            ends[0].sendall(text[:30])                       # in two pieces
            ends[0].sendall(text[30:])
            self.assertIn("37.50000", describe(until(lambda s: s["fix"])))
            ends[0].close()
            until(lambda s: len(ends) > 1)
            ends[1].sendall(text)
            until(lambda s: s["connected"])


if __name__ == "__main__":
    unittest.main()
