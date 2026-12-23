import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from windrf.core import DeviceError
from windrf.planes import cli


class Decoder(unittest.TestCase):
    def test_an_sdr_someone_else_uses(self):
        with mock.patch.object(cli, "wait", lambda ready, s: False), self.assertRaisesRegex(DeviceError, "another program"):
            cli.decoding()

    def test_aircraft(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(cli, "AIRCRAFT", Path(d) / "a.json"), mock.patch.object(cli, "running", lambda: True):
            cli.AIRCRAFT.write_text(json.dumps({"aircraft": [{"hex": "a", "rssi": -30}, {"hex": "b", "rssi": -5}, {"hex": "c"}]}))
            self.assertEqual(["b", "a", "c"], [a["hex"] for a in cli.aircraft()])
            cli.AIRCRAFT.write_text("{")                    # half written
            self.assertEqual([], cli.aircraft())


if __name__ == "__main__":
    unittest.main()
