import contextlib
import io
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from windrf.core import DeviceError
from windrf.maps import cli, get, tiles


class Tiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.place = Path(tmp.name) / "maps"
        for name, z in (("a", 3), ("thunderforest-x", 5)):
            (self.place / name / str(z) / "1").mkdir(parents=True)
            (self.place / name / str(z) / "1/2.png").write_bytes(name.encode())
        (self.place / "empty").mkdir()
        (Path(tmp.name) / "secret.png").write_bytes(b"no")

    def test_found_by_name_or_any(self):
        self.assertEqual(b"a", tiles.tile("a/3/1/2.png", [self.place]))
        self.assertEqual(b"thunderforest-x", tiles.tile("any/5/1/2.png", [self.place]))
        self.assertIsNone(tiles.tile("a/5/1/2.png", [self.place]))

    def test_nothing_outside(self):
        for path in ("../secret.png", "a/../../secret.png", "../maps/a/3/1/2.png", "a/3/1/2.png/", "a/3/1/..%2f2.png", "./3/1/2.png"):
            with self.subTest(path):
                self.assertIsNone(tiles.tile(path, [self.place]))

    def test_described(self):
        a, b = tiles.describe([self.place, self.place / "nowhere"])
        self.assertEqual(("a", 3, 3), (a["name"], a["min"], a["max"]))
        self.assertIn("Thunderforest", b["credit"])

    def test_middle_of_the_most_detailed(self):
        lat, lon = tiles.middle([self.place])           # zoom 5, tile 1/2: west of Alaska, far north
        self.assertEqual(-163.125, lon)
        self.assertAlmostEqual(81.92, lat, 2)
        self.assertIsNone(tiles.middle([self.place / "nowhere"]))


class Sizes(unittest.TestCase):
    def test_counts(self):
        self.assertEqual([1, 4, 16], [get.count((85, -180, -85, 180), z) for z in range(3)])
        self.assertEqual((327, 791), (get.column(-122.4, 11), get.row(37.8, 11)))

    def test_the_command(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(0, cli.main(["size", "-10,-60,-11,-59", "--zoom", "9"]))
        self.assertIn("to zoom  9", out.getvalue())
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(1, cli.main(["size", "1,2,3"]))


class Map(BaseHTTPRequestHandler):
    """A map server on this machine. What it answers is in its server's .code, and who asked in .asked."""

    def do_GET(self):
        self.server.asked.append(self.path)
        body = self.server.image if self.server.code == 200 else b"no"
        self.send_response(self.server.code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


class Downloads(unittest.TestCase):
    AREA = (38, -123, 37, -122)

    def setUp(self):
        from PIL import Image
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "maps/usgs-topo"
        out = io.BytesIO()
        Image.new("RGB", (256, 256), "red").save(out, "JPEG")
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Map)
        self.server.code, self.server.asked, self.server.image = 200, [], out.getvalue()
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        tries, get.TRIES = get.TRIES, 1
        self.addCleanup(setattr, get, "TRIES", tries)

    def load(self, zoom=6, **more):
        d = get.Download(self.AREA, zoom, self.folder, f"http://127.0.0.1:{self.server.server_port}/{{z}}/{{y}}/{{x}}", **more)
        d.run()
        return d.state()

    def test_saved_as_png_and_found_by_the_map(self):
        s = self.load()
        self.assertEqual((s["total"], 0, "", False), (s["done"], s["failed"], s["problem"], s["running"]))
        self.assertTrue(tiles.tile("usgs-topo/6/10/24.png", [self.folder.parent]).startswith(b"\x89PNG"))
        self.assertIn("/6/24/10", self.server.asked)
        self.assertFalse(list(self.folder.rglob("*.part")))

    def test_goes_on_where_it_was(self):
        n = self.load(5)["total"]
        self.server.asked.clear()
        s = self.load(6)
        self.assertEqual((n, s["total"] - n), (s["kept"], len(self.server.asked)))

    def test_gives_up_on_a_dead_server(self):
        self.server.code = 500
        s = self.load(10)
        self.assertIn("does not answer", s["problem"])
        self.assertLess(len(self.server.asked), get.GIVE_UP + get.AT_ONCE + 1)

    def test_holes_and_broken_images(self):
        self.server.code = 404
        s = self.load(3)
        self.assertEqual((s["total"], 0), (s["missing"], s["failed"]))
        self.server.code, self.server.image = 200, b"<html>"
        self.assertEqual(s["total"], self.load(3)["failed"])
        self.assertFalse(list(self.folder.rglob("*.png")))

    def test_refused(self):
        with self.assertRaisesRegex(DeviceError, "at once"):
            get.Download((39, -123, 36, -120), 16, self.folder)
        with self.assertRaisesRegex(DeviceError, "room"):
            self.load(6, free=1000)
        for area, zoom in (((1, 2, 3, 4), 5), ((1, 2, 3), 5), ((float("nan"),) * 4, 5), (self.AREA, 17), (self.AREA, True)):
            with self.subTest(area), self.assertRaises(DeviceError):
                get.checked(area, zoom)


if __name__ == "__main__":
    unittest.main()
