import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from windrf.core import DeviceError
from windrf.sdr import cli


class Settings(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file, self.runs = Path(tmp.name) / "settings.json", []
        run = lambda c, **_: self.runs.append(c) or mock.Mock(returncode=0)
        for target, name, value in ((cli, "SETTINGS", self.file), (cli.subprocess, "run", run)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def test_a_fresh_install_gets_our_bands(self):
        for text in (None, "", "{}"):
            if text is not None:
                self.file.write_text(text)
            cli.settle()
        self.assertEqual(3, len(self.runs))

    def test_someones_settings_are_kept(self):
        self.file.write_text('{"receiver_name": "mine"}')
        cli.settle()
        self.file.write_text("{broken")
        with self.assertRaises(DeviceError):
            cli.settle()
        self.assertEqual([], self.runs)

    def test_every_band_starts_inside_what_it_hears(self):
        profiles = cli.bands()["sdrs"]["rtlsdr"]["profiles"]
        self.assertEqual(len(json.loads(cli.OURS.read_text())["bands"]), len(profiles))
        for p in profiles.values():
            with self.subTest(p["name"]):
                self.assertLess(abs(p["start_freq"] - p["center_freq"]), p["samp_rate"] / 2)



class Bookmarks(unittest.TestCase):
    SDRPP = {"lists": {"General": {"bookmarks": {
        "CB 01": {"frequency": 26965000.0, "mode": 2}, "20 m": {"frequency": 14200000.0, "mode": 4}, "Tower": {"frequency": 120500000.0, "mode": 2},
        "PD1": {"frequency": 460125000.0, "mode": 0}, "PD2": {"frequency": 461250000.0, "mode": 0}, "PD3": {"frequency": 468500000.0, "mode": 0},
        "Weather": {"frequency": 162400000.0, "mode": 0}}}}}

    def test_new_bookmarks_and_bands_for_those_out_of_view(self):
        from windrf.sdr import bookmarks
        import json
        settings = cli.bands()
        marks = bookmarks.read(json.dumps(self.SDRPP))
        have = [{"name": "Tower", "frequency": 120500000, "modulation": "am"}]
        added, skipped, new = bookmarks.merge(marks, have, settings)
        self.assertEqual(["CB 01", "Weather", "PD1", "PD2", "PD3"], [n for n, _, _ in added])
        self.assertEqual(["20 m"], [n for n, _, _ in skipped])
        self.assertEqual(["Saved 27.0-27.0 MHz", "Saved 460.1-461.2 MHz", "Saved 468.5-468.5 MHz"], new)          # weather radio has a band already
        profiles = settings["sdrs"]["rtlsdr"]["profiles"]
        for hz in (460125000, 461250000, 468500000, 162400000):
            self.assertTrue(bookmarks.seen(profiles, hz), hz)
        self.assertEqual("nfm", profiles["saved460125"]["start_mod"])
        self.assertEqual(([], skipped, []), bookmarks.merge(marks, have, settings))     # nothing twice
        with self.assertRaises(cli.DeviceError):
            bookmarks.read("{}")


if __name__ == "__main__":
    unittest.main()


class Rate(unittest.TestCase):
    def setUp(self):
        from windrf.sdr import rate
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.rate = rate
        for name, value in (("FILE", Path(tmp.name) / "rate"), ("CENTERS", Path(tmp.name) / "centers.json")):
            p = mock.patch.object(rate, name, value)
            p.start()
            self.addCleanup(p.stop)

    def profiles(self):
        return {"sdrs": {"rtlsdr": {"profiles": {
            "fm": {"center_freq": 89_100_000, "start_freq": 88_500_000, "samp_rate": 2_400_000},
            "wx": {"center_freq": 162_500_000, "start_freq": 162_400_000, "samp_rate": 2_400_000}}}}}

    def test_one_ms_unless_chosen(self):
        self.assertEqual(1_000_000, self.rate.chosen())
        self.rate.choose(2_400_000)
        self.assertEqual(2_400_000, self.rate.chosen())
        with self.assertRaises(DeviceError):
            self.rate.choose(3_000_000)

    def test_narrow_centres_on_start_then_wide_puts_it_back(self):
        s, centers = self.profiles(), {}
        self.assertTrue(self.rate.fit(s, 1_000_000, centers))
        fm, wx = s["sdrs"]["rtlsdr"]["profiles"]["fm"], s["sdrs"]["rtlsdr"]["profiles"]["wx"]
        self.assertEqual((1_000_000, 88_500_000), (fm["samp_rate"], fm["center_freq"]))
        self.assertEqual(162_500_000, wx["center_freq"])          # its start is still in view
        self.assertTrue(self.rate.fit(s, 2_400_000, centers))
        self.assertEqual(89_100_000, fm["center_freq"])
        self.assertFalse(self.rate.fit(s, 2_400_000, centers))    # nothing left to change

    def test_a_centre_moved_in_openwebrx_is_kept(self):
        s, centers = self.profiles(), {}
        self.rate.fit(s, 2_400_000, centers)
        s["sdrs"]["rtlsdr"]["profiles"]["fm"]["center_freq"] = 89_500_000
        self.rate.fit(s, 2_400_000, centers)
        self.assertEqual(89_500_000, s["sdrs"]["rtlsdr"]["profiles"]["fm"]["center_freq"])

    def test_apply_writes_only_on_change(self):
        s, wrote = self.profiles(), []
        self.rate.apply(lambda: s, wrote.append)
        self.rate.apply(lambda: s, wrote.append)
        self.assertEqual(1, len(wrote))

    def test_the_waterfall_is_slowed_but_never_sped_up(self):
        s = self.profiles()
        self.assertTrue(self.rate.slow_waterfall(s))
        self.assertEqual(self.rate.FPS, s["fft_fps"])
        s["fft_fps"] = 2
        self.assertFalse(self.rate.slow_waterfall(s))
        self.assertEqual(2, s["fft_fps"])
