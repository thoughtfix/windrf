import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

from windrf.fud.alarms import FOREVER, Alarms, kind


def det(cat="hackdev", active=True, following=False, acked=False):
    d = NS(hit=NS(cat=cat, active=active), following=following, acked=acked, quiet=False)
    d.alarm = (active or following) and not acked
    return d


class Ringing(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.file = Path(self.dir.name) / "alarms.json"

    def tearDown(self):
        self.dir.cleanup()

    def test_kinds(self):
        self.assertEqual(("hackdev", "attack", "followed", None),
                         (kind(det()), kind(det("attack")), kind(det("tracker", False, True)), kind(det("tracker", False))))

    def test_every_kind_rings_unless_turned_off(self):
        a = Alarms(self.file)
        self.assertTrue(all(a.rings(d) for d in (det(), det("attack"), det("tracker", False, True))))
        a.set(kinds=["attack"])
        self.assertEqual((False, True), (a.rings(det()), a.rings(det("attack"))))
        self.assertFalse(a.rings(det("attack", acked=True)))

    def test_snooze_ends_by_itself_or_when_turned_back_on(self):
        a = Alarms(self.file)
        a.set(snooze=15, now=1000)
        self.assertEqual((False, True), (a.rings(det(), now=1000 + 14 * 60), a.rings(det(), now=1000 + 16 * 60)))
        a.set(snooze=FOREVER)
        self.assertFalse(a.rings(det(), now=10 ** 12))
        a.set(snooze=0)
        self.assertTrue(a.rings(det()))

    def test_lasts_and_other_screens_see_it(self):
        a, other = Alarms(self.file), Alarms(self.file)
        a.set(kinds=["followed"], snooze=FOREVER)
        other.fresh()
        self.assertEqual((["followed"], FOREVER), (other.to_state()["kinds"], other.to_state()["until"]))
        self.assertEqual(["followed"], Alarms(self.file).to_state()["kinds"])

    def test_refuses_what_it_does_not_know(self):
        with self.assertRaises(ValueError):
            Alarms(self.file).set(kinds=["sirens"])

    def test_a_broken_file_rings_everything(self):
        self.file.write_text("{nope")
        self.assertTrue(Alarms(self.file).rings(det()))
