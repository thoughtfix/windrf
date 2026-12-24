"""Which alarms ring, and snoozing them. Kept in ~/.config/windrf/alarms.json, so every screen and a restart agree.
A detection is still red and listed while its alarm is off or snoozed: only the ringing stops."""
import json
import time

from ..core import CONFIG

FILE = CONFIG / "alarms.json"
KINDS = ("attack", "hackdev", "followed")      # deauth and jamming; hacker gadgets; something still here after you moved
FOREVER = -1                                   # snoozed until turned back on


def kind(d):
    """The kind of alarm a detection gives, or None."""
    if d.hit.active:
        return "hackdev" if d.hit.cat == "hackdev" else "attack"
    return "followed" if d.following else None


class Alarms:
    def __init__(self, path=FILE):
        self.path, self.seen = path, None
        self.kinds, self.until = set(KINDS), 0
        self.fresh()

    def fresh(self):
        """Reads the file again if another screen or the service changed it."""
        try:
            stamp = self.path.stat().st_mtime_ns
        except OSError:
            return
        if stamp == self.seen:
            return
        self.seen = stamp
        try:
            saved = json.loads(self.path.read_text())
            self.kinds = {k for k in saved.get("kinds", KINDS) if k in KINDS}
            self.until = float(saved.get("until", 0))
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    def snoozed(self, now=None):
        return self.until == FOREVER or self.until > (now or time.time())

    def rings(self, d, now=None):
        """Whether this detection's alarm should ring now."""
        return d.alarm and kind(d) in self.kinds and not self.snoozed(now)

    def set(self, kinds=None, snooze=None, now=None):
        """kinds: those that ring. snooze: minutes, 0 to end it, FOREVER until turned back on."""
        if kinds is not None:
            bad = [k for k in kinds if k not in KINDS]
            if bad:
                raise ValueError(f"no such alarm: {', '.join(bad)}. They are {', '.join(KINDS)}")
            self.kinds = set(kinds)
        if snooze is not None:
            snooze = float(snooze)
            self.until = FOREVER if snooze == FOREVER else ((now or time.time()) + snooze * 60 if snooze > 0 else 0)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"kinds": sorted(self.kinds), "until": self.until}))
        self.seen = self.path.stat().st_mtime_ns

    def to_state(self, now=None):
        return {"kinds": sorted(self.kinds), "until": self.until if self.snoozed(now) else 0}
