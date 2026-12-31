# wardrive: networks with their place

Logs the Wi-Fi networks and Bluetooth devices around you with their place, and joins nothing. It needs a radio and a GPS:

| Radio | Hears | Position from | Transmits |
|---|---|---|---|
| ESP32-C5 with Wingman, through `windrf-fud` | 2.4 and 5 GHz, Bluetooth LE | `windrf-gps` | no |
| Cardputer ADV with a Scout Cap, through `windrf-backpack` | 2.4 and 5 GHz, Bluetooth LE | the cap's own GPS | **yes** |
| M5StickS3 or Cardputer ADV, with or without an RF pack, through `windrf-backpack` | 2.4 GHz, Bluetooth LE | the board's GPS if it has one, else `windrf-gps` | **yes** |

The ESP32-C5 is used if it is there. The other boards need FUD-Firmware 0.80b or later, and send Wi-Fi probe requests on every channel
the Pi's Wi-Fi country allows (`iw reg get`), as long as the trip lasts. `start` says so, and the window asks first. A trip never changes
from one radio to the other by itself.

    bin/windrf-wardrive start           # begin a trip
    bin/windrf-wardrive status
    bin/windrf-wardrive stop
    bin/windrf-wardrive trips
    bin/windrf-wardrive export          # a WiGLE file, in ~/.local/share/windrf/wigle
    bin/windrf-wardrive delete 3

Uploading a file to [WiGLE](https://wigle.net) is up to you. Nothing is sent from here.

**Before the first trip**, at home, with the GPS on and a position:

    bin/windrf-wardrive home --keep "Cafe*"

That makes your home a private place, and lists the networks the Pi hears there. It only listens for them. Those are never
logged, wherever they turn up, except the ones you keep and names that makers and providers hand out, such as `ATT...` or
`xfinitywifi`. Run it again when a new neighbor appears.

**Private places.** Nothing is logged near the places in `~/.config/windrf/private-places`, one per line:
`LATITUDE LONGITUDE METERS`. The circle that `home` makes covers 250 m around you (`--meters`) and more, with its middle a random
distance away, because a gap centered on your home would point at it. Networks to leave out are in `~/.config/windrf/wardrive-skip`:
`ssid NAME` or `mac ADDRESS`. Changes count from the next trip.

**A trip is a record of where you were.** It stays in `~/.local/share/windrf/wardrive.db`, readable only by you,
until you delete it.

During a trip the ESP32-C5 sweeps all channels evenly, and stops guarding your own network's channel. That comes back after.
Positions without a good fix, and times before the clock is set, are not logged.

## For other parts

Service `windrf-wardrive`: `state` (`transmits` says whether the trip makes a board transmit), `trips`, `trip` with `trip` (its number), `export`, `delete`.
