# The ESP32-C5's firmware

WindRF's sensor runs [esp32-c5-companion](https://github.com/pingequalab/esp32-c5-companion) by PINGEQUA Lab (MIT). It
speaks Quartermaster's node protocol, so the same board works with WindRF and Quartermaster without being flashed again.

    bin/windrf-flash companion MAC      # needs esptool 5: ./install.sh add firmware

That writes `prebuilt/`: version 0.4.1 for the Seeed XIAO ESP32-C5, with `raw-observations.patch`. The patch adds one
command, `#RAW`, that a host has to ask for. It gives what the Detector needs and the release does not send:

- whole Bluetooth advertisements, to tell AirTags, Flippers and others apart
- deauth, disassociation, Pwnagotchi and drone Remote ID frames, and counts for each channel
- scans that only listen, without probe requests

`docs/QM_RAW_OBSERVATIONS.md` in the patch describes it. Without `#RAW`, WindRF does not scan unless you allow it to transmit
(`--active`), and then says what it cannot tell.

## If your sensor still runs Wingman

Wingman was WindRF's own firmware for this board up to 0.52b. This version does not read it: flash the board as above.
`windrf-flash` offers to save the whole flash first. What changes:

- It listens for attacks about a third of the time, between scans. Wingman spent most of its time on it. Short bursts can be missed
- Bluetooth only listens. `scan active` no longer asks devices for their names
- Nothing is kept while no program reads
- No antenna setting, and no build tested on the Waveshare ESP32-C5-Zero

## With Quartermaster

The board works there as a node. One thing to know: Quartermaster 1.5.16 asks a US node for channels 169 to 177 too, and this
firmware refuses a plan with those. It then scans with the plan of its own, without Bluetooth, and Quartermaster says it did not take
its channels.

## Building it

    git clone https://github.com/pingequalab/esp32-c5-companion && cd esp32-c5-companion
    git checkout 01e56ae && git apply path/to/windrf/companion/raw-observations.patch
    bash scripts/run_host_tests.sh
    bash scripts/build_all.sh seeed-xiao-esp32c5      # arduino-cli with esp32:esp32 3.3.12

`build/dist/seeed-xiao-esp32c5/*.merged.bin` is `prebuilt/esp32-c5-companion.factory.bin`. `LICENSE` here is the companion's, for
the patch and the prebuilt file.
