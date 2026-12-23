import tempfile
import unittest
from pathlib import Path
from unittest import mock

from windrf.core import DeviceError, power


class Power(unittest.TestCase):
    def test_lora_power_never_starts_the_mesh_service(self):
        with mock.patch("windrf.core.power.subprocess.run") as run, mock.patch.object(power, "known", lambda: True):
            power.switch("LORA", True)
            power.switch("LORA", False)
        self.assertEqual([c.args[0] for c in run.call_args_list],
                         [["pinctrl", "set", "16", "op", "dh"], ["pinctrl", "set", "16", "op", "dl"]])

    def test_another_pi_has_its_pins_left_alone(self):
        with mock.patch("windrf.core.power.subprocess.run") as run, mock.patch.object(power, "known", lambda: False):
            for rail in power.GPIO:
                self.assertIsNone(power.is_on(rail))
                with self.assertRaises(DeviceError):
                    power.switch(rail, True)
            with power.Rails(*power.GPIO):
                pass
        run.assert_not_called()

    def test_the_board_is_guessed_unless_told(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(power, "BOARD_FILE", Path(d) / "board"):
            for tool, told, answer in (("/usr/local/bin/aiov2_ctl", None, True), (None, None, False), (None, "aio-v2\n", True), ("/x", "none", False)):
                if told:
                    power.BOARD_FILE.write_text(told)
                with self.subTest(tool=tool, told=told), mock.patch.object(power.shutil, "which", lambda n, path: tool):
                    self.assertEqual(answer, power.known())


if __name__ == "__main__":
    unittest.main()
