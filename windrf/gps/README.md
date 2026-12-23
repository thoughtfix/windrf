# gps: where you are

Powers the GPS, reads it through `gpsd`, and tells the other parts.

    bin/windrf-gps start
    bin/windrf-gps status               # --follow to keep going
    bin/windrf-gps stop

It needs open sky. Indoors it usually finds nothing.

**Programs that read the serial port themselves clash with it.** Let them ask `gpsd`. Meshtastic cannot, so
[mesh](../mesh/README.md) gives it a port that `gpsd` feeds.

**Make `gpsd` read only.** Set `GPSD_OPTIONS="-b"` in `/etc/default/gpsd`, then `sudo systemctl restart gpsd`. Otherwise it switches
the AIO v2 board's receiver to a mode that does not tell which satellites it hears, and the receiver remembers that.
To bring it back: stop `gpsd`, then run `python3 windrf/gps/back-to-nmea.py`.

**`ANTENNA OPEN`** in `gpspipe -r` is not proof of a fault. The AIO v2 board says it with antennas that work. Trust `status`: if it
hears satellites, the antenna is fine. The first position takes a few that are strong, and up to 15 minutes.

## For other parts

Service `windrf-gps`, command `state`:

| Field | Holds |
|---|---|
| `connected`, `problem` | whether `gpsd` answers, and why not |
| `fix` | the position now, or null: `t`, `time`, `lat`, `lon`, `mode` (2 or 3), `alt`, `speed`, `track`, `accuracy` in meters |
| `last` | the latest position there was |
| `sats`, `used` | satellites: `id`, `snr` in dB-Hz (null if not heard), `az`, `el`, `used`. And how many are used |
