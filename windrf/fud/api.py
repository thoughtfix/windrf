"""Everything a screen can ask of the windrf-fud service. The terminal screen uses this, and so should
any other. API.md describes the answers."""
from ..core import DeviceError
from ..core.service import Client

UNIT = "windrf-fud"
API = 3             # goes up when an old screen would misread a new service
MAX_ROWS = 500
RADIO = ("scan active", "scan passive", "band 2", "band 5", "band all", "antenna int", "antenna ext",
         "guard auto", "guard off")
COMMANDS = {        # name: (what it takes, what it does)
    "info": ("", "the API version, these commands and the radio settings"),
    "state": ("", "everything around now"),
    "ack": ("key", "quiet one detection's alarm"),
    "alarms": ("kinds, snooze", "which alarms ring, and snooze them for some minutes"),
    "ignore": ("key", "ignore this device from now on"),
    "ignored": ("", "the ignore list"),
    "unignore": ("entry", "take one entry off the ignore list"),
    "history": ("n, cat, since, after", "past detections, oldest first"),
    "attacks": ("n, alarms", "deauth attacks and smaller bursts, newest first"),
    "wipe": ("", "delete the history"),
    "radio": ("set", "change one radio setting"),
    "record": ("on", "start or stop saving the raw stream"),
    "places": ("on", "keep where each detection was heard, or not"),
}


class Fud:
    """One open connection. Raises DeviceError when the service refuses or is gone."""

    def __init__(self, path=None):
        self.client = Client(UNIT, path)
        self.ask = self.client.ask
        try:
            theirs = self.state().get("api", 0)
            if theirs != API:
                raise DeviceError("the service is another version. Run windrf-fud stop, then start")
        except BaseException:
            self.close()
            raise

    def info(self):
        return self.ask("info")

    def state(self):
        return self.ask("state")

    def ack(self, key):
        return self.ask("ack", key=key)["ok"]

    def alarms(self, kinds=None, snooze=None):
        more = {k: v for k, v in (("kinds", kinds), ("snooze", snooze)) if v is not None}
        return self.ask("alarms", **more)

    def ignore(self, key):
        return self.ask("ignore", key=key)["ok"]

    def ignored(self):
        return self.ask("ignored")["entries"]

    def unignore(self, entry):
        return self.ask("unignore", entry=entry)["ok"]

    def history(self, n=50, cat=None, since=0, after=0):
        return self.ask("history", n=n, cat=cat, since=since, after=after)["rows"]

    def attacks(self, n=50, alarms=False):
        return self.ask("attacks", n=n, alarms=alarms)["rows"]

    def wipe(self):
        return self.ask("wipe")["ok"]

    def radio(self, setting):
        return self.ask("radio", set=setting)["ok"]

    def record(self, on):
        """The recording's file, or None after stopping."""
        return self.ask("record", on=on)["file"]

    def places(self, on):
        return self.ask("places", on=on)["ok"]

    def close(self):
        self.client.close()
