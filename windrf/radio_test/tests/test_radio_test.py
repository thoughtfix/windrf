import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from windrf.core import power
from windrf.radio_test import checks, cli
from windrf.radio_test.checks import FAIL, OK, SKIP, WARN, Result


class Parsing(unittest.TestCase):
    def test_nmea_needs_its_checksum(self):
        x = 0
        for c in "GNRMC,,V":
            x ^= ord(c)
        self.assertEqual(["GNRMC", "", "V"], checks.nmea(f"$GNRMC,,V*{x:02X}\r\n"))
        self.assertIsNone(checks.nmea(f"$GNRMC,,A*{x:02X}"))
        self.assertIsNone(checks.nmea("garbage"))

    def test_sweep_peak(self):
        csv = "d, t, 88000000, 89000000, 100000, 1, 0, 0, 20, 0, 0\nd, t, 89000000, 90000000, 100000, 1, 0, nan, 0\n"
        db, mhz = checks.sweep_peak(csv)
        self.assertEqual(20, db)
        self.assertAlmostEqual(88.2, mhz)
        self.assertIsNone(checks.sweep_peak(""))


class Command(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "levels.json"
        self.switched = []
        for target, value in ((cli, {"BASELINE": self.file}),
                              (power, {"is_on": lambda r: r == "SDR", "switch": lambda r, on: self.switched.append((r, on))})):
            for k, v in value.items():
                m = mock.patch.object(target, k, v)
                m.start()
                self.addCleanup(m.stop)

    def go(self, results, *argv):
        def raises():
            raise OSError("boom")
        table = {n: (raises if r is None else lambda r=r: Result(*r), rail, "dBm") for n, (r, rail) in results.items()}
        out = io.StringIO()
        with mock.patch.object(cli, "CHECKS", table), redirect_stdout(out):
            code = cli.main(list(argv))
        return code, out.getvalue()

    def test_rails_are_put_back(self):
        self.go({"a": ((OK, "fine"), "USB"), "b": (None, "GPS"), "c": ((OK, "fine"), "SDR")})
        self.assertEqual([("USB", True), ("GPS", True), ("GPS", False), ("USB", False)], self.switched)

    def test_a_crash_is_a_failed_radio(self):
        code, out = self.go({"a": (None, None), "b": ((OK, "fine"), None)})
        self.assertEqual(1, code)
        self.assertIn("FAIL a         boom", out)
        self.assertIn("OK   b         fine", out)

    def test_a_dropped_signal_is_noticed(self):
        self.go({"a": ((OK, "x", -50), None), "b": ((SKIP, "busy"), None)}, "--save")
        code, out = self.go({"a": ((OK, "x", -61), None)})
        self.assertIn("OK   a", out)
        code, out = self.go({"a": ((OK, "x", -62), None)})
        self.assertEqual(0, code)
        self.assertIn("WARN a         x. Was -50 dBm: check the antenna", out)

    def test_choose_radios(self):
        _, out = self.go({"a": ((OK, "x"), None), "b": ((OK, "y"), None)}, "b")
        self.assertNotIn("a ", out)
        with self.assertRaises(SystemExit), mock.patch("sys.stderr", io.StringIO()):
            self.go({"a": ((OK, "x"), None)}, "zzz")


class Link(unittest.TestCase):
    def test_a_bad_usb_connection_is_named(self):
        class Garbled:
            rows = ["$H,windrf-c5,0.5,2,v5,power*00", "$B,01", "x"] * 4

            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def readline(self):
                return self.rows.pop() if self.rows else ""
        clock = iter(range(1000))
        with mock.patch.object(checks, "Sensor", Garbled), mock.patch.object(checks.Client, "alive", lambda _: False), \
                mock.patch.object(checks.time, "monotonic", lambda: next(clock) / 2):
            r = checks.c5()
        self.assertEqual(FAIL, r.state)
        self.assertIn("damaged", r.detail)


class Run(unittest.TestCase):
    def test_output_that_is_not_text(self):
        self.assertIn("ok", checks.run("printf", r"\377ok").stdout)


if __name__ == "__main__":
    unittest.main()
