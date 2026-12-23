# Recipe: A new part

Part of the [vibecoder guide](../../vibecoder_guide.md).

- Read: "Adding to it" in [architecture.md](../../architecture.md), [core API](../../windrf/core/API.md), one small part such as
  [gps](../../windrf/gps/README.md) as a model
- Add: `windrf/<part>/` with `README.md`, `cli.py`, `__main__.py`, `tests/`, and `service.py` plus `API.md` if it runs
  in the background. A command `bin/windrf-<part>` like the others. A `Part` in `all_parts()` in
  `windrf/home/parts.py`, with `uses` for radios it needs alone, `lacks`, and `transmits` if it does
- Docs: README.md's parts table, architecture.md's table, FEATURES.md, [hardware.md](../hardware.md) and [parts.md](../parts.md)
