import tempfile
import unittest
from pathlib import Path

from windrf.core import DeviceError
from windrf.core.service import Client, serve


class Talking(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "s"

    def test_questions_answers_and_refusals(self):
        self.path.touch()                                   # left by a crash
        server = serve(self.path, lambda req: {"twice": req["n"] * 2})
        c = Client("test", str(self.path))
        self.addCleanup(c.close)
        self.assertEqual({"twice": 8}, c.ask("x", n=4))
        with self.assertRaisesRegex(DeviceError, "bad request"):
            c.ask("x", n=None)
        self.assertEqual(0o600, self.path.stat().st_mode & 0o777)
        server.end()
        self.assertFalse(self.path.exists())

    def test_hanging_up_on_a_service_that_died(self):
        import socket
        with socket.socket(socket.AF_UNIX) as listener:
            listener.bind(str(self.path))
            listener.listen()
            c = Client("test", str(self.path))
            listener.accept()[0].close()
        with self.assertRaises(DeviceError):
            c.ask("state")
        c.close()


if __name__ == "__main__":
    unittest.main()
