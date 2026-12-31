# Recipe: something new from the ESP32-C5 sensor

Part of the [vibecoder guide](../../vibecoder_guide.md).

- Read: [companion](../../companion/README.md), [records.md](../../windrf/core/records.md) and `windrf/core/companion.py`
- The firmware is [esp32-c5-companion](https://github.com/pingequalab/esp32-c5-companion), which others use too. A change goes
  there, optional for the host and documented, never into a firmware of our own
- Then: `windrf/core/node.py` reads the new line, `companion.py` makes a record of it, `records.md` says so
- Older firmware answers `unknown`. Go on without the feature, and say on screen what is missing
- Its code is MIT: nothing from this repository's GPL code goes into it
- Keep: the sensor reports and the Pi judges. Rules go on the Pi, not in the firmware
