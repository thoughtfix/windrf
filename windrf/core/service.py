"""How the parts talk: each background service answers on a Unix socket named after it.

One JSON object per line each way. Every service answers {"cmd": "state"}. This is all a screen,
or another part, may know about a service.
"""
import json
import os
import socket
import socketserver
import threading
from pathlib import Path

from . import DeviceError


def socket_path(name):
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}", f"{name}.sock")


class Client:
    """Talks to a running service by its name, such as "windrf-fud"."""

    def __init__(self, name, path=None):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(5)
        try:
            self.sock.connect(path or socket_path(name))
        except OSError as e:
            self.sock.close()
            raise DeviceError(f"{name} is not running") from e
        self.file = self.sock.makefile("rwb")

    @staticmethod
    def alive(name):
        try:
            Client(name).close()
            return True
        except DeviceError:
            return False

    def ask(self, cmd, **more):
        try:
            self.file.write(json.dumps({"cmd": cmd, **more}).encode() + b"\n")
            self.file.flush()
            line = self.file.readline()
        except OSError as e:
            raise DeviceError("lost the service") from e
        if not line:
            raise DeviceError("the service stopped")
        answer = json.loads(line)
        if "error" in answer:
            raise DeviceError(answer["error"])
        return answer

    def close(self):
        try:
            self.file.close()       # tries once more to send what a dead service never took
        except OSError:
            pass
        self.sock.close()


def serve(path, answer):
    """Answers on the socket at path, from threads of its own. answer(request) returns a dict.
    Only for a service that knows no other one is running. end() takes it down again."""

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            for line in self.rfile:
                try:
                    out = answer(json.loads(line))
                except (ValueError, TypeError, AttributeError, OverflowError, OSError) as e:
                    out = {"error": f"bad request: {e}"}
                try:
                    self.wfile.write(json.dumps(out).encode() + b"\n")
                except OSError:
                    return

    class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
        daemon_threads = True

        def end(self):
            self.shutdown()
            self.server_close()
            Path(path).unlink(missing_ok=True)

    Path(path).unlink(missing_ok=True)      # left by a crash
    server = Server(str(path), Handler)
    os.chmod(path, 0o600)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
