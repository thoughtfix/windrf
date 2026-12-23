import tempfile
import unittest
from pathlib import Path

from windrf.core.recorder import FILE_MAX, FILE_S, KEEP, Recorder


class Rotation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.path = self.dir / "raw.wrf"

    def make(self, **more):
        r = Recorder(self.path, **more)
        self.addCleanup(r.close)
        return r

    def test_the_limits(self):
        self.assertEqual((10 ** 9, 86400, 5), (FILE_MAX, FILE_S, KEEP))

    def test_by_size_keeps_the_newest_and_loses_no_row_between(self):
        r = self.make(size=60, keep=2)
        for t in range(20):
            r.write(1000 + t, "x" * 10)                        # three rows to a file
        self.assertEqual(2, len(r.old()))
        rows = [x for p in (*r.old(), self.path) for x in p.read_text().splitlines()]
        self.assertEqual([float(t) for t in range(1012, 1020)], [float(x.split()[0]) for x in rows])
        self.assertTrue(all(p.stat().st_size <= 60 for p in self.dir.iterdir()))

    def test_by_age(self):
        r = self.make()
        for t in (0, FILE_S - 1, FILE_S, FILE_S + 1):
            r.write(1_000_000 + t, "x")
        self.assertEqual([2, 2], [len(p.read_text().splitlines()) for p in (*r.old(), self.path)])

    def test_a_restart_carries_on_and_remembers_the_age(self):
        r = self.make()
        r.write(1_000_000, "x")
        r.close()
        r = self.make()
        r.write(1_000_000 + FILE_S - 1, "x")
        self.assertEqual([], r.old())
        r.write(1_000_000 + FILE_S, "x")
        self.assertEqual(1, len(r.old()))

    def test_other_files_are_left_alone(self):
        others = ["raw-20261219.wrf", "raw.wrf.bak", "other.20261219-120000.wrf", "raw.20261219-120000.txt"]
        for n in others:
            (self.dir / n).write_text("keep")
        r = self.make(size=1, keep=1)
        for t in range(5):
            r.write(t, "x")
        self.assertTrue(all((self.dir / n).exists() for n in others))
        self.assertEqual(1, len(r.old()))
        self.assertTrue(all(p.stat().st_mode & 0o777 == 0o600 for p in (*r.old(), self.path)))
