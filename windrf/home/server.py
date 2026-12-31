"""The web server behind the window. It owns no radio: it passes questions on to the parts' own services."""
import base64
import http.client
import hashlib
import json
import mimetypes
import socket
import ssl
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .. import __version__
from ..backpack.api import COMMANDS as BACKPACK
from ..core import CONFIG, DeviceError, boards
from ..core.service import Client
from ..fud.api import COMMANDS as FUD
from ..maps.get import Download, MOST, TILE_BYTES, checked, total
from ..maps.tiles import describe, middle, tile
from . import auth
from ..mesh.nodes import Nodes
from ..sdr import rate as sdr_rate
from .parts import Parts, battery, mesh_on
from .term import Terminal

PORT, LAN_PORT = 8470, 8471
TUNNEL_S = 20               # how often a quiet websocket is looked at
MESH, SDR = 10, 20          # the pages of other programs are this many ports further on
WEB = Path(__file__).parent / "web"
ASK = {"windrf-fud": set(FUD), "windrf-backpack": set(BACKPACK) - {"networks"},          # that one transmits: only a trip asks it
       "windrf-gps": {"state"},
       "windrf-wardrive": {"state", "trips", "trip", "export", "delete"}}
BODY_MAX = 1 << 20
CSP = ("default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; object-src 'none'; "
       "frame-src 'self' {mesh} {sdr}; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'self'")
# Other programs' pages, shown inside ours: path here, (host, https, path there)
PAGES = {"/planes/": ("127.0.0.1:80", False, "/tar1090/")}


class Home:
    """What all connections share."""

    def __init__(self, parts=None, door=None, terminal=None, lan=False, ask=None, mesh=("127.0.0.1", 443), sdr=("127.0.0.1", 8073), nodes=None,
                 look=None):
        self.parts, self.door, self.terminal = parts or Parts(), door or auth.Door(), terminal or Terminal()
        self.lan, self.ask_service, self.stopping = lan, ask or ask_service, threading.Event()
        self.remote, self.lock = [], threading.Lock()        # the servers others on the network reach
        self.mesh, self.sdr, self.download = mesh, sdr, None
        self.nodes, self.nodes_lock = nodes or Nodes(running=mesh_on), threading.Lock()
        self.look, self.looking, self.found = look or boards.look, threading.Lock(), []

    def find_boards(self):
        """Asks every board on USB what it is and can do. One look at a time: a board answers one program."""
        if not self.looking.acquire(blocking=False):
            raise DeviceError("already looking")
        try:
            self.found = self.look(services=lambda name: self.ask_service(name, {"cmd": "state"}))
            return {"boards": self.found}
        finally:
            self.looking.release()

    def use_board(self, mac, role):
        """Gives a board found by the last look its role, if its answer says it can."""
        if role == "backpack":
            b = next((b for b in self.found if b["mac"] == mac), None)
            if not b or b["runs"] != "FUD-Firmware":
                raise DeviceError("only a board with FUD-Firmware can be the backpack")
            from ..backpack.link import choose
            choose(mac)
        elif role == "sensor":
            boards.use_as_sensor(mac, self.found)
        else:
            raise ValueError("role is backpack or sensor")
        return self.find_boards()

    def get_map(self, area, zoom):
        with self.lock:
            if self.download and not self.download.ended.is_set():
                raise DeviceError("a map is being downloaded already")
            self.download = Download(area, zoom).start()

    def let_in(self, on):
        """Opens or closes the door to the network. Closing it signs everyone out there."""
        with self.lock:
            if on and not self.remote:
                try:
                    self.remote = listen("0.0.0.0", LAN_PORT, self, certificate())
                except OSError as e:
                    raise DeviceError(f"cannot listen on the network: {e.strerror}") from e
            elif not on and self.remote:
                for s in self.remote:
                    s.shutdown()
                    s.server_close()
                self.remote = []
                self.door.renew()
            self.lan = on

    def state(self, local):
        b = battery()
        return {"version": __version__, "parts": self.parts.state(), "battery": b and {"percent": b[0], "charging": b[1]},
                "time": time.time(), "terminal": local, "host": socket.gethostname(),
                # Only WindRF's own window, on its own machine, may show the code that lets others in.
                "remote": {"on": self.lan, "code": self.door.code if self.lan and local else None,
                           "addresses": addresses() if self.lan and local else [],
                           "fingerprint": fingerprint() if self.lan else ""},
                "sdr_rate": {"rate": sdr_rate.chosen(), "rates": sdr_rate.RATES, "warning": sdr_rate.WARNING}}


def ask_service(name, req):
    if name == "windrf-wardrive" and req["cmd"] != "state":
        from ..wardrive.cli import ask          # past trips can be read while it is off
        return ask(**req)
    c = Client(name)
    try:
        return c.ask(**req)
    finally:
        c.close()


def fingerprint(directory=CONFIG):
    """SHA-256 of our certificate, as browsers show it, so a person can check it before accepting it."""
    try:
        der = ssl.PEM_cert_to_DER_cert((directory / "home-cert.pem").read_text())
    except (OSError, ValueError):
        return ""
    return ":".join(f"{b:02X}" for b in hashlib.sha256(der).digest())


def addresses():
    """Where others on the network find this, best first."""
    out = subprocess.run(["hostname", "-I"], capture_output=True, text=True).stdout.split()
    return [f"https://{socket.gethostname()}.local:{LAN_PORT}"] + [f"https://{a}:{LAN_PORT}" for a in out if ":" not in a]


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "windrf-home", ""
    timeout = 60

    def setup(self):
        if isinstance(self.request, ssl.SSLSocket):
            self.request.settimeout(15)
            self.request.do_handshake()          # here, so a slow caller holds up only itself
        super().setup()

    def log_message(self, *_):
        pass

    @property
    def home(self):
        return self.server.home

    @property
    def cookie(self):
        return "windrf" if self.server.local else "windrf_lan"

    @property
    def scheme(self):
        return "http" if self.server.local else "https"

    def foreign(self):
        """Whether a request that does something comes from anywhere but our own page."""
        return self.headers.get("Origin") != f"{self.scheme}://{self.headers.get('Host')}"

    def session(self):
        for part in self.headers.get("Cookie", "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == self.cookie:
                return v
        return ""

    def reply(self, code, body=b"", kind="application/json", **headers):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        for k, v in {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", **headers}.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def allowed(self):
        if not auth.host_allowed(self.headers.get("Host", ""), not self.server.local):
            self.close_connection = True
            self.reply(403, {"error": "not this name"})
            return False
        return True

    # ------------------------------------------------------------ reading

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if not self.allowed():
            return
        url = urlsplit(self.path)
        path = url.path
        if path.startswith("/api/"):
            if not self.home.door.inside(self.session()):
                return self.reply(401, {"error": "sign in"})
            if path == "/api/home":
                return self.reply(200, self.home.state(self.server.local))
            if path == "/api/nodes":
                with self.home.nodes_lock:
                    return self.reply(200, self.home.nodes())
            if path == "/api/maps":
                d = self.home.download
                return self.reply(200, {"maps": describe(), "download": d and d.state()})
            if path == "/api/term" and self.server.local:
                return self.terminal(parse_qs(url.query))
            return self.reply(404, {"error": "no such thing"})
        for here, page in PAGES.items():
            if path.startswith(here):
                if not self.home.door.inside(self.session()):
                    return self.reply(401, {"error": "sign in"})
                if path.startswith("/planes/osm_tiles_offline/"):      # tar1090 looks for an offline map here
                    return self.tile("any/" + path.removeprefix("/planes/osm_tiles_offline/"))
                return self.pass_on(page, path[len(here):] + (f"?{url.query}" if url.query else ""))
        if path.startswith("/tiles/"):
            if not self.home.door.inside(self.session()):
                return self.reply(401, {"error": "sign in"})
            return self.tile(path)
        self.file(path)

    def file(self, path):
        """Our own pages hold no secrets, so they need no session. Only files that are really in web/."""
        f = (WEB / (path.lstrip("/") or "index.html")).resolve()
        if not f.is_relative_to(WEB.resolve()) or not f.is_file():
            return self.reply(404, {"error": "no such page"})
        kind = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        self.reply(200, f.read_bytes(), kind + ("; charset=utf-8" if kind.startswith("text/") else ""), Content_Security_Policy=CSP.format(mesh=self.origin(MESH), sdr=self.origin(SDR)))

    def origin(self, further=0):
        """This server as the browser names it, or the one some ports further on."""
        host, _, port = self.headers.get("Host", "").rpartition(":")
        return f"{self.scheme}://{host}:{int(port) + further}" if port.isdigit() else "'none'"

    def tile(self, path):
        data = tile(path.removeprefix("/tiles/"))
        if data is None:
            return self.reply(404, {"error": "no such tile"})
        self.reply(200, data, "image/png", Cache_Control="private, max-age=86400")

    def terminal(self, query):
        """Output of the shell, as server-sent events."""
        seen = int(query.get("seen", ["0"])[0]) if query.get("seen", ["0"])[0].isdigit() else 0
        self.home.terminal.start()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        while not self.home.stopping.is_set():
            data, seen = self.home.terminal.wait(seen, 15)
            self.wfile.write(f"id: {seen}\ndata: {base64.b64encode(data).decode()}\n\n".encode())
            self.wfile.flush()

    def pass_on(self, page, rest):
        host, secure, base = page
        if ".." in rest:
            return self.reply(404, {"error": "no such page"})
        try:
            c = http.client.HTTPConnection(host, timeout=10)
            c.request("GET", base + rest, headers={"Accept-Encoding": self.headers.get("Accept-Encoding", "identity")})
            r = c.getresponse()
            body = r.read()
        except (OSError, http.client.HTTPException):
            return self.reply(502, {"error": "that program does not answer"})
        if self.path.split("?")[0] == "/planes/config.js" and r.status == 200 and not r.getheader("Content-Encoding") and describe():
            body += f"\nofflineMapDetail = {max(m['max'] for m in describe())};\n".encode()
        keep = {k.replace("-", "_"): v for k in ("Content-Encoding", "Cache-Control", "ETag") if (v := r.getheader(k))}
        self.reply(r.status, body, r.getheader("Content-Type", "application/octet-stream"), **keep)

    # ------------------------------------------------------------ doing

    def do_POST(self):
        if not self.allowed():
            return
        # A page from elsewhere cannot send JSON without asking first, and names where it is from.
        size = self.headers.get("Content-Length", "")
        if (self.foreign() or self.headers.get_content_type() != "application/json"
                or not size.isdigit() or int(size) > BODY_MAX):
            self.close_connection = True
            return self.reply(403, {"error": "refused"})
        try:
            req = json.loads(self.rfile.read(int(size)))
            if not isinstance(req, dict):
                raise ValueError
        except ValueError:
            return self.reply(400, {"error": "bad request"})
        path = urlsplit(self.path).path
        if path == "/api/login":
            session = self.home.door.enter(req.get("key"))
            if not session:
                time.sleep(0.5)
                return self.reply(401, {"error": "wrong code. After 10 tries, wait a minute"})
            return self.reply(200, {"ok": True}, Set_Cookie=f"{self.cookie}={session}; HttpOnly; SameSite=Strict; Path=/"
                              + ("" if self.server.local else "; Secure"))
        if not self.home.door.inside(self.session()):
            return self.reply(401, {"error": "sign in"})
        try:
            out = self.do(path, req)
        except DeviceError as e:
            return self.reply(200, {"error": str(e)})
        except (TypeError, ValueError, KeyError, OSError) as e:
            return self.reply(400, {"error": f"bad request: {e}"})
        self.reply(200 if out is not None else 404, out if out is not None else {"error": "no such thing"})

    def do(self, path, req):
        if path == "/api/part":
            self.home.parts.switch(req["name"], req["on"], req.get("sure", False), req.get("replace", False))
            return {"ok": True}
        if path == "/api/remote" and self.server.local:       # nobody out there may open or close it
            if not isinstance(req["on"], bool):
                raise ValueError("on is true or false")
            self.home.let_in(req["on"])
            return {"ok": True}
        if path == "/api/map/size":
            where = checked(req["area"], max(req["zooms"]))
            return {"sizes": [{"zoom": z, "tiles": (n := total(where, z)), "mb": round(n * TILE_BYTES / 1e6), "ok": n <= MOST} for z in req["zooms"]]}
        if path == "/api/map/get":
            self.home.get_map(req["area"], req["zoom"])
            return {"ok": True}
        if path == "/api/map/stop":
            if self.home.download:
                self.home.download.stopped.set()
            return {"ok": True}
        if path == "/api/sdr/rate":
            return {"rate": sdr_rate.choose(req["rate"])}
        if path == "/api/boards":
            return self.home.find_boards()
        if path == "/api/boards/use":
            return self.home.use_board(req["mac"], req["role"])
        if path == "/api/ask":
            service = req.pop("service", None)
            if req.get("cmd") not in ASK.get(service, ()):
                raise DeviceError("no such question")
            return self.home.ask_service(service, req)
        if path == "/api/term" and self.server.local:         # a shell is the whole machine, so it stays here
            if "size" in req:
                self.home.terminal.resize(*req["size"])
            if "keys" in req:
                self.home.terminal.write(req["keys"].encode())
            return {"ok": True}
        return None


class GuestHandler(Handler):
    """Another program's page and API, for those who signed in. It expects to be at the top of an address, so each has
    a port of its own. That also keeps it away from ours: it may show text that strangers sent over the air."""

    further = 0
    # Our keys work while the page has the keyboard. Nothing else gets out of it.
    KEYS = """<script>addEventListener("keydown", e => { if (!(e.altKey && /^([1-9]|Enter)$/.test(e.key)) && !(e.ctrlKey && e.key === "`")) return;
e.preventDefault(); e.stopPropagation(); parent.postMessage({ windrfKey: { key: e.key, altKey: e.altKey, ctrlKey: e.ctrlKey } }, "%s"); }, true)</script>"""

    def upstream(self):
        raise NotImplementedError

    def say(self, code, text):
        """A page of ours instead, which has our keys too, and tries again."""
        self.reply(code, f"<!doctype html><meta http-equiv=refresh content=2><p>{text}</p>{self.KEYS % self.origin(-self.further)}".encode(), "text/html; charset=utf-8")

    def own(self):
        """Answers what does not come from the program. True if it did."""
        return False

    def tweak(self, data, kind):
        return data

    def do_GET(self):
        if not self.allowed():
            return
        if not self.home.door.inside(self.session()):
            self.close_connection = True
            return self.say(401, "Sign in first.")
        socket_wanted = self.headers.get("Upgrade", "").lower() == "websocket"
        if (socket_wanted or self.command not in ("GET", "HEAD")) and self.foreign():
            self.close_connection = True
            return self.reply(403, {"error": "refused"})
        if self.own():
            return
        if socket_wanted:
            return self.tunnel()
        size = self.headers.get("Content-Length", "0")
        if not size.isdigit() or int(size) > BODY_MAX:
            self.close_connection = True
            return self.reply(413, {"error": "too much"})
        body = self.rfile.read(int(size)) or None
        c = self.upstream()
        try:
            c.request(self.command, self.path, body, self.passed("Content-Type", "Accept"))
            r = c.getresponse()
            data = r.read()
        except (OSError, http.client.HTTPException):
            return self.say(502, "It does not answer yet. Trying again...")
        finally:
            c.close()
        kind = r.getheader("Content-Type", "application/octet-stream")
        data = self.tweak(data, kind)
        if kind.startswith("text/html"):
            data += (self.KEYS % self.origin(-self.further)).encode()
        keep = {k.replace("-", "_"): v for k in ("Location", "Set-Cookie") if (v := r.getheader(k))}
        # It stays on this machine, whatever it would like to load. It looks fine without.
        own = self.origin().replace("http", "ws", 1)
        self.reply(r.status, data, kind, **keep, Content_Security_Policy="default-src 'self' 'unsafe-inline' 'unsafe-eval' data: blob:; "
                   f"connect-src 'self' {own} data: blob:; frame-ancestors {self.origin(-self.further)}")

    do_PUT = do_POST = do_DELETE = do_OPTIONS = do_GET

    def passed(self, *names):
        """Those headers of the request, and the program's own cookies, never ours."""
        out = {k: v for k in names if (v := self.headers.get(k))}
        theirs = [c.strip() for c in self.headers.get("Cookie", "").split(";") if not c.strip().startswith("windrf")]
        if any(theirs):
            out["Cookie"] = "; ".join(theirs)
        return out

    def tunnel(self):
        """Carries a websocket both ways, until one side ends it or its user is signed out."""
        self.close_connection = True
        c = self.upstream()
        try:
            c.connect()
        except OSError:
            return self.say(502, "It does not answer yet. Trying again...")
        there, here, me = c.sock, self.connection, self.session()
        headers = {"Host": f"{c.host}:{c.port}", "Connection": "Upgrade", "Upgrade": "websocket",
                   **self.passed("Sec-WebSocket-Key", "Sec-WebSocket-Version", "Sec-WebSocket-Protocol", "User-Agent")}
        there.settimeout(TUNNEL_S)
        here.settimeout(TUNNEL_S)

        def carry(a, b):
            try:
                while not self.home.stopping.is_set() and self.home.door.inside(me):
                    try:
                        data = a.recv(65536)
                    except TimeoutError:
                        if over.is_set():
                            break
                        continue
                    if not data:
                        break
                    b.sendall(data)
            except OSError:
                pass
            finally:
                over.set()
                for s in (a, b):
                    try:
                        s.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
        over = threading.Event()
        try:
            there.sendall((f"GET {self.path} HTTP/1.1\r\n" + "".join(f"{k}: {v}\r\n" for k, v in headers.items()) + "\r\n").encode("latin-1"))
            back = threading.Thread(target=carry, args=(here, there), daemon=True)
            back.start()
            carry(there, here)
            back.join()
        except OSError:
            pass
        finally:
            c.close()


class MeshHandler(GuestHandler):
    """Meshtastic's page. Its map is the offline one."""

    further = MESH
    ONLINE_MAP = b"https://raw.githubusercontent.com/hc-oss/maplibre-gl-styles/master/styles/osm-mapnik/v8/default.json"
    WORLD = b"initialViewState:{zoom:1.8,latitude:35,longitude:0}"     # it opens on the whole world, where we have no tiles

    def upstream(self):
        # Meshtastic makes its own certificate, and this never leaves the machine.
        return http.client.HTTPSConnection(*self.home.mesh, timeout=20, context=ssl._create_unverified_context())

    def own(self):
        if self.path == "/windrf-map.json":
            self.reply(200, self.style())
        elif self.path == "/windrf-connect.js":
            self.reply(200, (WEB / "mesh-connect.js").read_bytes(), "text/javascript; charset=utf-8")
        elif self.path.startswith("/windrf-tiles/"):
            self.tile("/" + self.path.removeprefix("/windrf-"))
        else:
            return False
        return True

    # Its page fills the window and scrolls inside, which needs a little help in a frame on a small screen.
    FIT = b'<script src="/windrf-connect.js"></script><style>html, body, #root { height: 100%; overflow: auto }</style></head>'

    def tweak(self, data, kind):
        if kind.startswith("text/html"):
            return data.replace(b"</head>", self.FIT, 1)
        if "javascript" not in kind or not describe():
            return data
        data = data.replace(self.ONLINE_MAP, b"/windrf-map.json")
        if at := middle():
            data = data.replace(self.WORLD, b"initialViewState:{zoom:8,latitude:%f,longitude:%f}" % at)
        return data

    def style(self):
        maps = describe()
        return {"version": 8, "sources": {"map": {"type": "raster", "tiles": [f"{self.origin()}/windrf-tiles/any/{{z}}/{{x}}/{{y}}.png"], "tileSize": 256,
                                                  "minzoom": min((m["min"] for m in maps), default=0), "maxzoom": max((m["max"] for m in maps), default=0),
                                                  "attribution": ", ".join(m["credit"] for m in maps)}},
                "layers": [{"id": "map", "type": "raster", "source": "map"}]}


class SdrHandler(GuestHandler):
    """OpenWebRX+'s page. Sound and waterfall come through a websocket."""

    further = SDR
    # On the uConsole's screen its header and gauges leave no room for the frequency and the bands.
    SMALL = b"""<style>@media (max-height: 560px) { .webrx-top-container, #openwebrx-panel-status { display: none !important }
#openwebrx-panel-receiver { zoom: .85; max-height: calc((100vh - 92px) / .85); flex-shrink: 0; overflow-y: auto; scrollbar-width: thin } }</style>"""

    def tweak(self, data, kind):
        return data + self.SMALL if kind.startswith("text/html") else data

    def upstream(self):
        return http.client.HTTPConnection(*self.home.sdr, timeout=20)


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, home, tls=None, handler=Handler):
        self.home, self.local = home, tls is None
        super().__init__(address, handler)
        if tls:
            self.socket = tls.wrap_socket(self.socket, server_side=True, do_handshake_on_connect=False)

    def handle_error(self, request, client_address):
        """Callers hang up all the time."""


def certificate(directory=CONFIG):
    """Our own certificate, made once. Browsers warn about it the first time."""
    cert, key = directory / "home-cert.pem", directory / "home-key.pem"
    if not cert.exists() or not key.exists():
        directory.mkdir(parents=True, exist_ok=True)
        key.touch(mode=0o600)
        name = socket.gethostname()
        r = subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-days", "3650",
                            "-subj", f"/CN={name}", "-addext", f"subjectAltName=DNS:{name},DNS:{name}.local", "-keyout", str(key), "-out", str(cert)],
                           capture_output=True, text=True)
        if r.returncode:
            key.unlink(missing_ok=True)
            raise DeviceError("cannot make a certificate. Is openssl installed?")
        key.chmod(0o600)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(cert, key)
    return tls


def listen(address, port, home, tls=None):
    """Starts the servers: ours, and one for each other program's page."""
    out = []
    try:
        for p, handler in ((port, Handler), (port + MESH, MeshHandler), (port + SDR, SdrHandler)):
            out.append(Server((address, p), home, tls, handler))
    except OSError:
        for s in out:
            s.server_close()
        raise
    for s in out:
        threading.Thread(target=s.serve_forever, daemon=True).start()
    return out


def serve(home, port=PORT):
    """Starts listening, on this machine only unless home.lan is set. Returns the servers."""
    try:
        out = listen("127.0.0.1", port, home)
    except OSError as e:
        raise DeviceError(f"cannot listen: {e.strerror}. Is windrf-home open already?") from e
    if home.lan:
        home.let_in(True)
    return out
