"""One shell in a pseudo-terminal, shown in the window's bottom panel. Every window sees the same one."""
import fcntl
import os
import pty
import signal
import struct
import termios
import threading
from pathlib import Path

KEEP = 200_000          # bytes of output a new window gets to see


class Terminal:
    def __init__(self, command=None):
        self.command = command or [os.environ.get("SHELL", "/bin/bash")]
        self.news = threading.Condition()
        self.fd = self.pid = None
        self.out, self.n = b"", 0           # the latest output, and how many bytes there were in all
        self.size = 80, 12

    def start(self):
        with self.news:
            if self.fd is not None:
                return
            self.pid, fd = pty.fork()
            if self.pid == 0:
                try:
                    os.chdir(Path(__file__).resolve().parents[2])
                    env = {**os.environ, "TERM": "xterm-256color", "COLORTERM": "truecolor"}
                    env["PATH"] = f"{Path.cwd() / 'bin'}:{env.get('PATH', '/usr/bin:/bin')}"
                    os.execvpe(self.command[0], self.command, env)
                finally:
                    os._exit(127)
            self.fd = fd
        self.resize(*self.size)
        threading.Thread(target=self.read, args=(fd, self.pid), daemon=True).start()

    def read(self, fd, pid):
        while True:
            try:
                data = os.read(fd, 65536)
            except OSError:                 # the shell ended
                data = b""
            if not data:
                break
            self.add(data)
        with self.news:
            os.close(fd)
            self.fd = self.pid = None
        os.waitpid(pid, 0)
        self.add(b"\r\n[ended. Press a key for a new one]\r\n")

    def add(self, data):
        with self.news:
            self.out, self.n = (self.out + data)[-KEEP:], self.n + len(data)
            self.news.notify_all()

    def wait(self, seen, seconds):
        """(output after the first seen bytes, the new count). Waits for some, up to so many seconds."""
        with self.news:
            if seen > self.n:               # from an earlier server
                seen = 0
            self.news.wait_for(lambda: self.n > seen, seconds)
            new = self.n - seen
            return (self.out[-new:] if new else b""), self.n

    def write(self, data):
        self.start()
        with self.news:
            fd = self.fd
        if fd is not None:
            os.write(fd, data)

    def resize(self, cols, rows):
        self.size = cols, rows = min(max(int(cols), 10), 500), min(max(int(rows), 2), 200)
        with self.news:
            if self.fd is not None:
                fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    def stop(self):
        with self.news:
            if self.pid:
                try:
                    os.killpg(self.pid, signal.SIGHUP)
                except OSError:
                    pass
