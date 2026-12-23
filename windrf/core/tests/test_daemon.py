import tempfile
import unittest
from pathlib import Path
from unittest import mock

from windrf.core import DeviceError, daemon


class Pretend(daemon.Daemon):
    """No real service is started."""

    def __init__(self, folder):
        super().__init__("test", "unit", "SDR", {"rival": "Rival"})
        self.folder, self.on, self.orders, self.refuse = folder, set(), [], False

    @property
    def mark(self):
        return self.folder / "mark"

    def running(self, unit=None):
        return (unit or self.unit) in self.on

    def order(self, what):
        self.orders.append(what)
        if self.refuse:
            raise DeviceError("no")
        (self.on.add if what == "start" else self.on.discard)(self.unit)


class OnOff(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d, self.rail = Pretend(Path(tmp.name)), False
        for name, value in (("is_on", lambda r: self.rail), ("switch", self.switch)):
            p = mock.patch.object(daemon.power, name, value)
            p.start()
            self.addCleanup(p.stop)

    def switch(self, rail, on):
        self.assertEqual("SDR", rail)
        self.rail = on

    def fail(self):
        raise DeviceError("bad")

    def test_on_and_off(self):
        self.assertTrue(self.d.start())
        self.assertFalse(self.d.start())
        self.assertTrue(self.rail)
        self.assertTrue(self.d.stop())
        self.assertFalse(self.d.stop())
        self.assertFalse(self.rail)

    def test_a_rail_that_was_on_stays_on(self):
        self.rail = True
        self.d.start()
        self.d.stop()
        self.assertTrue(self.rail)

    def test_every_failure_leaves_it_all_off(self):
        for step in ("before", "order", "after"):
            with self.subTest(step):
                self.d.refuse = step == "order"
                with self.assertRaises(DeviceError):
                    self.d.start(**({step: self.fail} if step != "order" else {}))
                self.assertEqual((False, set()), (self.rail, self.d.on))

    def test_a_rival_keeps_the_radio(self):
        self.d.on.add("rival")
        with self.assertRaisesRegex(DeviceError, "turn off Rival first"):
            self.d.start()
        self.assertEqual((False, []), (self.rail, self.d.orders))


if __name__ == "__main__":
    unittest.main()
