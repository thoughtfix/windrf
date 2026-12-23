import contextlib
import io
import unittest
from unittest import mock

from windrf.core import DeviceError
from windrf.mesh import cli


class Commands(unittest.TestCase):
    """With a pretend service. Nothing here may start the real one: it transmits."""

    def call(self, *args, **answers):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(cli, "DAEMON", mock.Mock(**answers)), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            return cli.main(args), out.getvalue() + err.getvalue()

    def test_says_that_it_transmits(self):
        self.assertIn("transmits", self.call("start", **{"start.return_value": True})[1])

    def test_a_refusal(self):
        self.assertEqual((1, "windrf: no\n"), self.call("start", **{"start.side_effect": DeviceError("no")}))

    def test_the_radio(self):
        self.assertEqual(("meshtasticd", "LORA"), (cli.DAEMON.unit, cli.DAEMON.rail))


if __name__ == "__main__":
    unittest.main()
