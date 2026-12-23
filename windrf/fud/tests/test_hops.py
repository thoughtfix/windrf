import tempfile
import unittest
from pathlib import Path

from windrf.core.protocol import Event
from windrf.fud.engine import Engine
from windrf.fud.history import History
from windrf.fud.tui import Tui
from .helpers import ad, ap

TAG, OTHER = b"\x4c\x00\x12\x02\x10\x00", b"\x4c\x00\x12\x02\x20\x00"


class Hopping(unittest.TestCase):
    def setUp(self):
        self.eng = Engine()

    def say(self, mac, start, end, rssi=-60, mfg=TAG):
        return [(t, Event("B", bytes([mac]) * 6, rssi=rssi, data=ad((0xFF, mfg)))) for t in range(start, end, 10)]

    def run_all(self, *said, until):
        for t, ev in sorted([x for s in said for x in s] + [(t, Event("S", fields=["1"])) for t in range(5, until, 5)],
                            key=lambda x: x[0]):
            self.eng.feed(ev, t)
        return {k[:2]: d for k, d in self.eng.store.dets.items()}

    def test_one_tracker_through_three_addresses(self):
        dets = self.run_all(self.say(1, 0, 900), self.say(2, 910, 1800), self.say(3, 1830, 2400), until=2400)
        self.assertEqual(["03"], list(dets))
        self.assertEqual((2, 0, "02" * 6), (dets["03"].hops, dets["03"].first, dets["03"].was))
        self.assertEqual(1, len(self.eng.store.counts["tracker"]))

    def test_not_linked(self):
        old = self.say(1, 0, 900)
        for why, *new in (("another strength", self.say(2, 910, 1500, -80)), ("another make", self.say(2, 910, 1500, mfg=OTHER)),
                          ("too late", self.say(2, 1100, 1500)), ("there before", self.say(2, 500, 1500)),
                          ("two could be it", self.say(2, 910, 1500), self.say(3, 950, 1500)),
                          ("hardly heard", self.say(2, 910, 930))):
            with self.subTest(why):
                self.eng = Engine()
                self.assertTrue(all(d.hops == 0 for d in self.run_all(old, *new, until=1500).values()))

    def test_taken_back_when_the_old_address_returns(self):
        dets = self.run_all(self.say(1, 0, 900), self.say(2, 910, 1500), self.say(1, 1300, 1500), until=1500)
        self.assertEqual({"01": (0, 0), "02": (0, 910)}, {k: (d.hops, d.first) for k, d in dets.items()})
        self.assertEqual(2, len(self.eng.store.counts["tracker"]))

    def test_following_is_noticed_across_a_change(self):
        def place(t, n):
            return [(t, ap(b"n%d" % i, mac=bytes([i]) * 6)) for i in range(n, n + 4)] + [(t, Event("N"))]
        dets = self.run_all(place(0, 10), place(700, 50), place(730, 50),
                            self.say(1, 1, 500), self.say(2, 510, 800), until=800)
        self.assertTrue(dets["02"].following)         # neither address was around long enough by itself

    def test_history_holds_one_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            h = History(Path(tmp) / "h.db")
            self.run_all(self.say(1, 0, 900), until=900)
            h.save(self.eng.store.dets.values())
            for t, ev in self.say(2, 910, 1200):
                self.eng.feed(ev, t)
                h.save(self.eng.store.dets.values())
                self.eng.feed(Event("S", fields=["1"]), t + 1)
            h.save(self.eng.store.dets.values())
            h.drop(self.eng.merged)
            row, = h.recent(10)
            h.close()
        self.assertEqual(("02" * 6, 0, 1), (row["key"], row["first"], row["hops"]))

    def test_an_older_history_file_still_opens(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as tmp:
            db = sqlite3.connect(Path(tmp) / "h.db")
            db.execute("CREATE TABLE visits (id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT, cat TEXT, label TEXT, name TEXT, conf TEXT,"
                       " src TEXT, active INTEGER, following INTEGER, first REAL, last REAL, hits INTEGER, best INTEGER)")
            db.execute("INSERT INTO visits VALUES (1,'a','tracker','Tile','','H','B',0,0,1,2,3,-50)")
            db.commit()
            db.close()
            h = History(Path(tmp) / "h.db")
            self.assertEqual(0, h.recent(1)[0]["hops"])
            h.close()

    def test_an_open_screen_follows_too(self):
        self.run_all(self.say(1, 0, 900), until=900)
        tui = Tui(self.eng)
        tui.render(900, 60, 18)
        tui.go("detail", self.eng.store.dets["01" * 6])
        self.run_all(self.say(2, 910, 1200), until=1200)
        self.assertIn("1 address change,", "\n".join(x.plain for x in tui.render(1200, 60, 18)))
        self.assertEqual("02" * 6, tui.about.hit.key)
