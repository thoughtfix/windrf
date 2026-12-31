import http.client
import json
import socket
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from windrf.core import DeviceError
from windrf.home import auth, parts, server
from windrf.home.parts import Part, Parts
from windrf.home.term import Terminal


class Run:
    """Instead of subprocess.run: remembers commands."""

    def __init__(self, code=0, err=""):
        self.calls, self.returncode, self.stderr, self.stdout = [], code, err, ""

    def __call__(self, command, **_):
        self.calls.append([command[0].rsplit("/", 1)[-1], *command[1:]])
        return self


class Switching(unittest.TestCase):
    def setUp(self):
        self.on = set()
        part = lambda name, *uses, **more: Part(name, name, "", lambda: name in self.on, uses, **more)
        self.run = Run()
        self.parts = Parts([part("planes", "SDR"), part("radio", "SDR"), part("mesh", "LoRa", transmits=True)], self.run)

    def test_on_and_off(self):
        self.parts.switch("planes", True).join()
        self.parts.switch("planes", False).join()
        self.assertEqual([["windrf-planes", "start"], ["windrf-planes", "stop"]], self.run.calls)

    def test_one_radio_one_part(self):
        self.on.add("planes")
        with self.assertRaisesRegex(DeviceError, "turn off planes first"):
            self.parts.switch("radio", True)
        self.run.calls.clear()
        stop = self.run.__call__

        def run(cmd, **how):                     # stopping it really stops it
            if cmd[1] == "stop":
                self.on.discard(cmd[0].rsplit("/", 1)[-1].removeprefix("windrf-"))
            return stop(cmd, **how)
        self.parts.run = run
        self.parts.switch("radio", True, replace=True).join()
        self.assertEqual([["windrf-planes", "stop"], ["windrf-radio", "start"]], self.run.calls)

    def test_transmitting_needs_a_clear_yes(self):
        for sure in (False, 1, "true", None):
            with self.subTest(sure), self.assertRaisesRegex(DeviceError, "transmits"):
                self.parts.switch("mesh", True, sure)
        self.assertEqual([], self.run.calls)
        self.parts.switch("mesh", True, True).join()
        self.parts.switch("mesh", False).join()
        self.assertEqual(2, len(self.run.calls))

    def test_failure_is_shown(self):
        self.parts.run = Run(1, "windrf: no SDR\n")
        self.parts.switch("planes", True).join()
        self.assertEqual("no SDR", self.parts.state()[0]["problem"])

    def test_what_this_machine_lacks(self):
        p = self.parts.parts["planes"]
        p.lacks = lambda: "no SDR on USB"
        self.assertEqual("no SDR on USB", p.state()["missing"])
        with self.assertRaisesRegex(DeviceError, "cannot run here"):
            self.parts.switch("planes", True)
        self.on.add("planes")                        # it runs, so it has what it needs, and can be stopped
        self.assertEqual("", p.state()["missing"])
        self.parts.switch("planes", False).join()
        self.assertEqual([["windrf-planes", "stop"]], self.run.calls)

    def test_a_plain_pi_with_only_the_sensor(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(parts.power, "known", lambda: False), \
                mock.patch.object(parts, "SENSOR", Path(d) / "mac"), mock.patch.object(parts, "ports", lambda: self.usb), \
                mock.patch.object(parts, "installed", lambda name: False), mock.patch.object(parts, "sdr_there", lambda: False), \
                mock.patch("windrf.backpack.link.MAC_FILE", Path(d) / "none"):
            self.usb = {}
            lacking = lambda: {p.name for p in parts.all_parts() if p.lacks()}
            everything = {p.name for p in parts.all_parts()}
            self.assertEqual(everything, lacking())
            (Path(d) / "mac").write_text("AA:BB\n")
            self.assertEqual("the ESP32-C5 is not plugged in", parts.no_sensor())
            self.usb = {"aa:bb": "/dev/x"}
            self.assertEqual(everything - {"fud"}, lacking())
            (Path(d) / "mac").unlink()                  # a StickS3 and no ESP32-C5
            (Path(d) / "none").write_text("aa:bb\n")
            self.assertEqual(everything - {"fud", "backpack", "wardrive"}, lacking())
            (Path(d) / "none").unlink()
            self.assertIn("needs an ESP32-C5, or a FUD board", parts.no_wardrive())

    def test_wardrive_asks_first_only_when_it_transmits(self):
        self.parts.parts["wardrive"] = Part("wardrive", "Wardrive", "", lambda: False, transmits=lambda: self.air)
        self.air = "the backpack sends probe requests"
        with self.assertRaisesRegex(DeviceError, "transmits"):
            self.parts.switch("wardrive", True)
        self.assertEqual(self.air, self.parts.state()[-1]["transmits"])
        self.air = False
        self.parts.switch("wardrive", True).join()
        self.assertEqual(("", [["windrf-wardrive", "start"]]), (self.parts.state()[-1]["transmits"], self.run.calls))

    def test_a_browser_cannot_make_the_backpack_transmit(self):
        self.assertNotIn("networks", server.ASK["windrf-backpack"])

    def test_unknown(self):
        for name, on in (("../x", True), ("planes", "yes")):
            with self.assertRaises(DeviceError):
                self.parts.switch(name, on)


class Signing(unittest.TestCase):
    def test_our_window_once(self):
        d = auth.Door()
        key = d.once
        self.assertTrue(d.inside(d.enter(key)))
        self.assertIsNone(d.enter(key))

    def test_a_second_window_gets_in_once_with_the_key_it_left(self):
        with tempfile.TemporaryDirectory() as t, mock.patch.object(auth, "AGAIN", Path(t) / "windrf-home" / "again"):
            d = auth.Door()
            key = auth.leave_key()
            self.assertEqual(0o600, auth.AGAIN.stat().st_mode & 0o777)
            self.assertEqual(0o700, auth.AGAIN.parent.stat().st_mode & 0o777)
            s = d.enter(key)
            self.assertIn(s, d.sessions)                     # our own window, so it gets the terminal too
            self.assertFalse(auth.AGAIN.exists())
            self.assertIsNone(d.enter(key))
            self.assertTrue(d.inside(d.enter(d.once)))       # the first window's key still works

    def test_code(self):
        d = auth.Door()
        self.assertRegex(d.code, r"^[a-z]{3,5}(-[a-z]{3,5}){3}$")
        s = d.enter(d.code.upper().replace("-", " "))
        self.assertTrue(d.inside(s))
        self.assertIsNone(d.enter(d.code.rsplit("-", 1)[0]))      # three of the four words are not enough
        mine = d.enter(d.once)
        d.renew()
        self.assertEqual((False, True), (d.inside(s), d.inside(mine)))

    def test_guessing_is_slow_but_never_locks_us_out(self):
        d = auth.Door()
        for wrong in ("", None, 5, "x") * 3:
            self.assertIsNone(d.enter(wrong))
        self.assertIsNone(d.enter(d.code))
        self.assertTrue(d.enter(d.once))

    def test_names(self):
        for host, lan, ok in (("127.0.0.1:8470", False, True), ("localhost:8470", False, True), ("evil.example:8470", False, False),
                              ("evil.example", True, False), ("192.168.1.5:8471", True, True), ("192.168.1.5:8470", False, False), ("", True, False)):
            with self.subTest(host, lan=lan):
                self.assertEqual(ok, auth.host_allowed(host, lan))


class Shell(unittest.TestCase):
    def test_types_and_shows(self):
        t = Terminal(["/bin/cat"])
        self.addCleanup(t.stop)
        t.write(b"hello\n")
        seen, out, end = 0, b"", time.monotonic() + 5
        while out.count(b"hello") < 2 and time.monotonic() < end:
            new, seen = t.wait(seen, 1)
            out += new
        self.assertEqual(2, out.count(b"hello"))
        self.assertEqual((b"", seen), t.wait(seen, 0))


class Other(BaseHTTPRequestHandler):
    """Instead of Meshtastic."""

    def do_GET(self):
        self.server.asked.append((self.command, self.path, self.headers.get("Cookie"), self.rfile.read(int(self.headers.get("Content-Length", 0)))))
        body = b"load('" + server.MeshHandler.ONLINE_MAP + b"', {" + server.MeshHandler.WORLD + b"})"
        self.send_response(200)
        self.send_header("Content-Type", "text/javascript")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_PUT = do_GET

    def log_message(self, *_):
        pass


class Served(unittest.TestCase):
    """The real server, on a free port. local is False for the side the network sees."""

    def start(self, handler=server.Handler, local=True):
        self.asked = []
        self.home = server.Home(parts=Parts([]), ask=lambda name, req: self.asked.append((name, req)) or {"ok": True}, terminal=mock.Mock(**{"wait.return_value": (b"", 0)}))
        s = server.Server(("127.0.0.1", 0), self.home, None, handler)
        s.local = local
        self.port = s.server_port
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        self.addCleanup(self.home.stopping.set)
        self.cookie = ("windrf=" if local else "windrf_lan=") + self.home.door.enter(self.home.door.code)
        self.origin = f"{'http' if local else 'https'}://127.0.0.1:{self.port}"

    def call(self, how, path, body=None, **headers):
        headers = {"Cookie": self.cookie, "Origin": self.origin, "Content-Type": "application/json", **{k.replace("_", "-"): v for k, v in headers.items()}}
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        self.addCleanup(c.close)
        c.request(how, path, json.dumps(body) if body is not None else None, {k: v for k, v in headers.items() if v is not None})
        r = c.getresponse()
        return r.status, r.read(), r.headers

    def test_signed_in_only(self):
        self.start()
        for how, path in (("GET", "/api/home"), ("GET", "/tiles/a/1/1/1.png"), ("GET", "/planes/"), ("GET", "/api/term"), ("POST", "/api/ask"), ("POST", "/api/term"), ("POST", "/api/map/get")):
            with self.subTest(path):
                self.assertEqual(401, self.call(how, path, {} if how == "POST" else None, Cookie=None)[0])
        self.assertEqual(200, self.call("GET", "/api/home")[0])

    def test_boards_and_their_roles(self):
        self.start()
        found = [{"mac": "aa", "runs": "FUD-Firmware"}, {"mac": "bb", "runs": None}]
        self.home.look = lambda services: found
        self.assertEqual({"boards": found}, json.loads(self.call("POST", "/api/boards", {})[1]))
        self.assertIn("only a board with FUD", json.loads(self.call("POST", "/api/boards/use", {"mac": "bb", "role": "backpack"})[1])["error"])
        with mock.patch("windrf.backpack.link.choose") as choose:
            self.assertEqual(200, self.call("POST", "/api/boards/use", {"mac": "aa", "role": "backpack"})[0])
        choose.assert_called_once_with("aa")
        self.assertEqual(401, self.call("POST", "/api/boards", {}, Cookie=None)[0])

    def test_other_pages_are_refused(self):
        self.start()
        ask = {"service": "windrf-fud", "cmd": "state"}
        self.assertEqual(200, self.call("POST", "/api/ask", ask)[0])
        for bad in ({"Origin": "http://evil.example"}, {"Origin": None}, {"Host": "evil.example"}, {"Content_Type": "text/plain"}, {"Origin": "null"}):
            with self.subTest(bad):
                self.assertEqual(403, self.call("POST", "/api/ask", ask, **bad)[0])
        self.assertEqual(1, len(self.asked))

    def test_only_listed_questions(self):
        self.start()
        for service, cmd in (("windrf-fud", "nonsense"), ("../../x", "state"), (None, "state")):
            with self.subTest(service):
                self.assertIn(b"error", self.call("POST", "/api/ask", {"service": service, "cmd": cmd})[1])
        self.assertEqual([], self.asked)

    def test_nothing_outside_web(self):
        self.start()
        self.assertEqual(200, self.call("GET", "/app.js")[0])
        for path in ("/../server.py", "/..%2fserver.py", "/lib/../../auth.py", "//etc/passwd"):
            with self.subTest(path):
                self.assertEqual(404, self.call("GET", path)[0])

    def test_the_network_gets_no_shell_and_cannot_open_doors(self):
        self.start(local=False)
        self.assertEqual(200, self.call("GET", "/api/home")[0])
        self.assertEqual(404, self.call("GET", "/api/term")[0])
        self.assertEqual(404, self.call("POST", "/api/term", {"keys": "ls\n"})[0])
        self.assertEqual(404, self.call("POST", "/api/remote", {"on": True})[0])
        self.home.terminal.write.assert_not_called()
        state = json.loads(self.call("GET", "/api/home")[1])
        self.assertEqual((False, None, []), (state["terminal"], state["remote"]["code"], state["remote"]["addresses"]))

    def test_our_window_gets_the_shell(self):
        self.start()
        self.assertEqual(200, self.call("POST", "/api/term", {"keys": "ls\n"})[0])
        self.home.terminal.write.assert_called_once_with(b"ls\n")

    def test_map_sizes(self):
        self.start()
        a, b = json.loads(self.call("POST", "/api/map/size", {"area": [41, -99, 38, -96], "zooms": [8, 16]})[1])["sizes"]
        self.assertEqual((True, False), (a["ok"], b["ok"]))
        self.assertEqual(400, self.call("POST", "/api/map/size", {"area": [40, -99, 39, -98], "zooms": []})[0])

    def test_mesh(self):
        self.start(server.MeshHandler)
        node = ThreadingHTTPServer(("127.0.0.1", 0), Other)
        node.asked = []
        threading.Thread(target=node.serve_forever, daemon=True).start()
        self.addCleanup(node.server_close)
        self.addCleanup(node.shutdown)
        self.home.mesh = node.server_address
        with mock.patch("http.client.HTTPSConnection", lambda h, p, timeout, context: http.client.HTTPConnection(h, p, timeout=timeout)), \
                mock.patch.object(server, "describe", lambda: [{"name": "a", "min": 1, "max": 13, "credit": "us"}]), \
                mock.patch.object(server, "middle", lambda: (39.5, -98.25)):
            code, body, headers = self.call("GET", "/assets/x.js")
            self.assertEqual((200, b"load('/windrf-map.json', {initialViewState:{zoom:8,latitude:39.500000,longitude:-98.250000}})"), (code, body))
            self.assertIn("frame-ancestors", headers["Content-Security-Policy"])
            self.assertEqual(200, self.call("PUT", "/api/v1/toradio", {"a": 1})[0])
            self.assertEqual(403, self.call("PUT", "/api/v1/toradio", {"a": 1}, Origin="http://evil.example")[0])
            self.assertEqual(401, self.call("GET", "/", Cookie=None)[0])
            self.assertEqual(13, json.loads(self.call("GET", "/windrf-map.json")[1])["sources"]["map"]["maxzoom"])
            with mock.patch.object(server, "tile", lambda p: b"png" if p == "any/9/82/198.png" else None):
                self.assertEqual((200, b"png"), self.call("GET", "/windrf-tiles/any/9/82/198.png")[:2])
                self.assertEqual(404, self.call("GET", "/windrf-tiles/any/9/0/0.png")[0])
        self.assertEqual([("GET", "/assets/x.js", None, b""), ("PUT", "/api/v1/toradio", None, b'{"a": 1}')], node.asked)

    def test_a_websocket_goes_through(self):
        self.start(server.SdrHandler)
        there = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(there.close)
        self.home.sdr, got = there.getsockname(), []

        def echo():
            s, _ = there.accept()
            with s:
                got.append(s.recv(4096))
                s.sendall(b"HTTP/1.1 101 Switching\r\n\r\n")
                while data := s.recv(4096):
                    s.sendall(data.upper())
        threading.Thread(target=echo, daemon=True).start()
        ask = lambda origin, cookie: (f"GET /ws/ HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\nOrigin: {origin}\r\nCookie: {cookie}\r\n"
                                      "Upgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: abc\r\n\r\n").encode()
        for origin, cookie, code in (("http://evil.example", self.cookie, b"403"), (self.origin, "windrf=x", b"401")):
            with socket.create_connection(("127.0.0.1", self.port), 5) as s:
                s.sendall(ask(origin, cookie))
                self.assertIn(code, s.recv(4096).split(b"\r\n")[0])
        with socket.create_connection(("127.0.0.1", self.port), 5) as s:
            s.sendall(ask(self.origin, self.cookie + "; owrx=1"))
            self.assertIn(b"101", s.recv(4096))
            s.sendall(b"hello")
            self.assertEqual(b"HELLO", s.recv(4096))
            self.home.door.renew()                      # signed out: the next thing said ends it
            s.sendall(b"x")
            s.recv(4096)
            s.settimeout(5)
            try:
                s.sendall(b"y")
                self.assertEqual(b"", s.recv(4096))
            except ConnectionError:
                pass
        self.assertIn(b"Cookie: owrx=1\r\n", got[0])
        self.assertNotIn(b"windrf", got[0])


if __name__ == "__main__":
    unittest.main()
