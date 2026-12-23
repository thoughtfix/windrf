# wardrive: networks with their place

Logs the Wi-Fi networks and Bluetooth devices that `windrf-fud` hears, with the position from `windrf-gps`. It only
listens, and joins nothing. Both must be on.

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

During a trip the sensor sweeps all channels evenly, and stops guarding your own network's channel. That comes back after.
Positions without a good fix, and times before the clock is set, are not logged.

## For other parts

Service `windrf-wardrive`: `state`, `trips`, `trip` with `trip` (its number), `export`, `delete`.
