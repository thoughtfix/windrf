# Recipe: A detection rule or signature

Part of the [vibecoder guide](../../vibecoder_guide.md).

- Read: [fud README](../../windrf/fud/README.md), `windrf/fud/classify.py`, `windrf/fud/import_signatures.py`
- Change: signatures shared with FUD-Firmware come from its `signatures.h` through the importer. Change them in
  FUD-Firmware and import again, so both agree. Rules only WindRF has go in `classify.py`
- Test: `windrf/fud/tests/test_rules.py`, with made-up addresses and names. A recording replays exactly through
  `engine.py`
- Docs: fud README, credits.md if the rule came from somewhere
