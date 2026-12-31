# Recipe: a feature that transmits

Active scans, beacons, replay, test signals, red team and white hat tools. WindRF has no rule against them. They must
be visible to the user, and off until the user turns them on.

Part of the [vibecoder guide](../../vibecoder_guide.md).

- Read: `Part` and `all_parts()` in `windrf/home/parts.py`, [architecture.md](../../architecture.md) "Who owns what",
  and `windrf/fud/selftest.py` as an example of a part of WindRF that transmits
- Mark it: a part that transmits gets `transmits=True` in `all_parts()`, so the window asks before turning it on. A
  command that transmits asks first too, or needs a flag that says so
- Off by default, and off when its part stops. Nothing transmits because another part started
- Say it on screen while it transmits, and in the part's README: what it sends, on which band, and for how long
- Radios: claim the radio with `uses=` so nothing else holds it at the same time. A radio that another service owns is
  borrowed through that service, never opened beside it
- Boards: FUD-Firmware is a separate project and only listens, by its own rules. The exception is its companion mode, which sends probe
  requests while a computer asks: wardriving uses it. A board that must transmit needs other
  firmware: `wingman` is WindRF's own and can grow new commands (see [wingman.md](wingman.md)), or
  use firmware of your own. Its protocol document says what each command sends
- Tests use fakes and never transmit
- Laws on transmitting differ by place. Docs and screens say so, and never call a feature legal
- Docs: the part's README, FEATURES.md, the protocol document if a board gained a command, and
  [credits.md](../../credits.md) if the method came from another tool
