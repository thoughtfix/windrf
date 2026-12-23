# Recipe: A feature in Wingman, the firmware that only feeds WindRF

Part of the [vibecoder guide](../../vibecoder_guide.md).

- Read: [wingman README](../../wingman/README.md) and [protocol.md](../../wingman/protocol.md)
- Change: `main.c`, then `protocol.md`, then `windrf/core/protocol.py`. Raise the protocol version if older code would
  misread it
- Keep: the sensor reports and the Pi judges. Rules go on the Pi, not in the firmware
