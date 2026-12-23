"""A raw log that never outgrows its share of the disk."""
import os
import re
import time
from pathlib import Path

FILE_MAX = 1_000_000_000      # bytes
FILE_S = 86400                # or this long, whichever comes first
KEEP = 5                      # finished files, besides the one being written


class Recorder:
    """Appends "time line" rows to path. A full file is renamed NAME.YYYYMMDD-HHMMSS.EXT after its
    first row, and only the newest of those are kept. Files with any other name are left alone."""

    def __init__(self, path, size=FILE_MAX, seconds=FILE_S, keep=KEEP):
        self.path, self.size, self.seconds, self.keep = Path(path), size, seconds, keep
        self.open()

    def open(self):
        """Carries on with what is there, so a crash and restart does not use up a turn."""
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.began = None
        try:
            with open(self.path) as f:
                self.began = float(f.readline(64).split(" ", 1)[0])
        except (OSError, ValueError):
            pass
        # Raw logs hold other people's addresses: readable by you only. Each line is written at once.
        self.file = open(os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "a", buffering=1)
        self.bytes = os.fstat(self.file.fileno()).st_size

    def write(self, t, line):
        row = f"{t:.3f} {line}\n"
        if self.bytes and (self.bytes + len(row) > self.size or t - (self.began or t) >= self.seconds):
            self.rotate()
        if self.began is None:
            self.began = t
        self.file.write(row)
        self.bytes += len(row)

    def old(self):
        """Finished files, oldest first."""
        name = re.compile(re.escape(self.path.stem) + r"\.\d{8}-\d{6}(-\d+)?" + re.escape(self.path.suffix))
        return sorted((p for p in self.path.parent.iterdir() if name.fullmatch(p.name)), key=lambda p: (p.stat().st_mtime_ns, p.name))

    def rotate(self):
        self.file.close()
        stamp, n = time.strftime("%Y%m%d-%H%M%S", time.localtime(self.began)), 0
        while (to := self.path.with_name(f"{self.path.stem}.{stamp}{f'-{n}' if n else ''}{self.path.suffix}")).exists():
            n += 1
        self.path.rename(to)
        old = self.old()
        for p in old[:max(len(old) - self.keep, 0)]:
            p.unlink()
        self.open()

    def close(self):
        self.file.close()
