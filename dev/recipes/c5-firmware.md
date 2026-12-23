# Recipe: A feature in the C5 sensor firmware

Part of the [vibecoder guide](../../vibecoder_guide.md).

- Read: [esp32-c5-firmware README](../../esp32-c5-firmware/README.md) and [protocol.md](../../esp32-c5-firmware/protocol.md)
- Change: `main.c`, then `protocol.md`, then `windrf/core/protocol.py`. Raise the protocol version if older code would
  misread it
- Keep: the sensor reports and the Pi judges. Rules go on the Pi, not in the firmware
