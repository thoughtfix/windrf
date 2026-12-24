# Recipe: A new board on USB that WindRF talks to itself

Part of the [vibecoder guide](../../vibecoder_guide.md).

Example: SquachWatch-CYD, a Heltec V4, or another Meshtastic radio on USB.

- Read: [core API](../../windrf/core/API.md) "What is on USB", `windrf/core/boards.py`, [backpack API](../../windrf/backpack/API.md)
- Change: `hello()` and the names in `boards.py` so Test for RF devices knows it. Then either reuse the backpack (if it
  speaks FUD's PC link) or add a part with its own service that owns the board
- Keep: rule 4 in the guide. Ask a board only in a way that cannot restart it or make it transmit, and never open a port another
  service holds
- Docs: core API, the part's README and API.md, FEATURES.md, architecture.md, [hardware.md](../hardware.md)
