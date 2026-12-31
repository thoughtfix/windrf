"""Everything a screen, or another part, can ask of the windrf-backpack service. API.md describes the answers."""
from ..core import DeviceError
from ..core.service import Client

UNIT = "windrf-backpack"
API = 1             # goes up when an old client would misread a new service
RADIO = {"24": "nrf24", "433": "cc1101", "915": "cc1101"}      # what each waterfall needs on the board
COMMANDS = {        # name: (what it takes, what it does)
    "info": ("", "the API version and these commands"),
    "state": ("", "the board, its radios and the latest readings"),
    "heard": ("after", "what the board detected lately"),
    "waterfall": ("band, after", "rows of a waterfall. Keep asking: it stops by itself"),
    "networks": ("after", "all networks and Bluetooth devices, with their place. The board TRANSMITS for this. Keep asking"),
}


class Backpack:
    """One open connection. Raises DeviceError when the service refuses or is gone."""

    def __init__(self, path=None):
        self.client = Client(UNIT, path)
        self.ask = self.client.ask
        try:
            if self.state().get("api") != API:
                raise DeviceError("windrf-backpack is another version. Stop it, then start it")
        except BaseException:
            self.close()
            raise

    def info(self):
        return self.ask("info")

    def state(self):
        return self.ask("state")

    def heard(self, after=0):
        return self.ask("heard", after=after)

    def waterfall(self, band, after=0):
        return self.ask("waterfall", band=band, after=after)

    def networks(self, after=0):
        """The board transmits while this is asked: whoever does has asked the user first."""
        return self.ask("networks", after=after)

    def close(self):
        self.client.close()
