# Recipe: Hardware that another program already reads (a USB GPS, another SDR)

Part of the [vibecoder guide](../../vibecoder_guide.md).

Example: a USB GPS module. `gpsd` reads any common GPS, so WindRF's code mostly does not change.

- Read: [gps README](../../windrf/gps/README.md), the `gps()` function in `install.sh`, "What the user sets up" in [hardware.md](../hardware.md)
- Change: `install.sh` (let `gps` take or find the device, for example `/dev/serial/by-id/...`, instead of only
  `/dev/ttyAMA0`), `no_gps` in `windrf/home/parts.py` if it should say when no GPS is plugged in, and
  `windrf/gps/service.py` only if it must not switch the AIO v2 GPS rail for a USB receiver
- Check: Meshtastic gets its position from `gpsd` through `socat` (see [mesh README](../../windrf/mesh/README.md)), so it
  should follow by itself
- Docs: gps README, INSTALL.md, FEATURES.md (move it out of "Future support" if it was there), [hardware.md](../hardware.md)
