"""Who may use the server. Any web page you visit can try to talk to it, and over the network anyone can."""
import ipaddress
import secrets
import socket
import threading
import time
from pathlib import Path

WORDS = (Path(__file__).parent / "words.txt").read_text().split()      # EFF's short list: common, and easy to type
TRIES, TRIES_S = 10, 60


def new_code():
    """4 of 1295 words: about 41 bits. With 10 tries a minute, guessing takes some hundred thousand years."""
    return "-".join(secrets.choice(WORDS) for _ in range(4))


def letters(text):
    """Only the letters, small: spaces, dashes and capitals as typed do not matter."""
    return "".join(c for c in text.lower() if "a" <= c <= "z")


class Door:
    def __init__(self):
        self.code, self.once = new_code(), secrets.token_urlsafe(24)
        self.sessions, self.guests = set(), set()            # our own window, and those who typed the code
        self.wrong, self.lock = [], threading.Lock()

    def renew(self):
        """A new code, and everyone who used the old one is out."""
        with self.lock:
            self.code, self.guests = new_code(), set()

    def enter(self, key):
        """A session for the code, or for the key our own window gets, which works once. Else None."""
        now = time.monotonic()
        with self.lock:
            self.wrong = [t for t in self.wrong if now - t < TRIES_S]
            key = key if isinstance(key, str) else ""
            mine = bool(self.once) and secrets.compare_digest(key.encode(), self.once.encode())
            if not mine and len(self.wrong) >= TRIES:
                return None
            if not mine and not secrets.compare_digest(letters(key).encode(), letters(self.code).encode()):
                self.wrong.append(now)
                return None
            if mine:
                self.once = None
            session = secrets.token_urlsafe(32)
            (self.sessions if mine else self.guests).add(session)
            return session

    def inside(self, session):
        return bool(session) and any(secrets.compare_digest(session.encode(), s.encode()) for s in self.sessions | self.guests)


def host_allowed(host, lan):
    """A hostile site can point its own name at this machine (DNS rebinding), so the name asked for counts."""
    name = host.rsplit(":", 1)[0].strip("[]").lower() if not host.endswith("]") else host.strip("[]").lower()
    if name in ("localhost", "127.0.0.1", "::1"):
        return True
    if not lan:
        return False
    mine = socket.gethostname().lower()
    if name in (mine, f"{mine}.local"):
        return True
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return False
