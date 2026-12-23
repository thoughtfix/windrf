"""Brings bookmarks from SDR++ into OpenWebRX+, with a band view for those outside the ones there are."""
import json

from ..core import DeviceError

# SDR++'s frequency manager numbers its modes. OpenWebRX+ names them.
MODES = {0: "nfm", 1: "wfm", 2: "am", 3: "dsb", 4: "usb", 5: "cw", 6: "lsb"}
LOWEST, HIGHEST = 24_000_000, 1_766_000_000         # what an RTL-SDR tunes
SPAN = 2_400_000                                    # what one band view takes in
EDGE = 100_000                                      # its sides are blurred


def read(text):
    """[(name, Hz, mode)] from an SDR++ frequency_manager_config.json, every list."""
    try:
        lists = json.loads(text)["lists"]
        out = [(name, int(b["frequency"]), MODES.get(b.get("mode"), "nfm")) for l in lists.values() for name, b in l["bookmarks"].items()]
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise DeviceError(f"not an SDR++ bookmark file: {e}") from None
    return sorted(out, key=lambda b: b[1])


def seen(profiles, hz):
    return any(abs(hz - p["center_freq"]) < p.get("samp_rate", SPAN) / 2 - EDGE for p in profiles.values())


def merge(marks, bookmarks, settings):
    """Adds what is new to OpenWebRX+'s bookmarks, and a band view for any group that none shows.
    Returns (added, skipped as out of range, names of new bands)."""
    have = {(b["frequency"], b["name"]) for b in bookmarks}
    added = [(n, hz, mode) for n, hz, mode in marks if LOWEST <= hz <= HIGHEST and (hz, n) not in have]
    bookmarks += [{"name": n, "frequency": hz, "modulation": mode} for n, hz, mode in added]
    profiles = settings["sdrs"]["rtlsdr"]["profiles"]
    group, new = [], []
    for n, hz, mode in [b for b in added if not seen(profiles, b[1])] + [(None, None, None)]:
        if group and (hz is None or hz - group[0][1] > SPAN - 2 * EDGE):
            low, high = group[0][1], group[-1][1]
            name = f"Saved {low / 1e6:.1f}-{high / 1e6:.1f} MHz"
            modes = [m for _, _, m in group]
            profiles[f"saved{low // 1000}"] = {"name": name, "center_freq": (low + high) // 2, "samp_rate": SPAN, "start_freq": low,
                                              "start_mod": max(set(modes), key=modes.count), "tuning_step": "5000"}
            new.append(name)
            group = []
        if hz is not None:
            group.append((n, hz, mode))
    return added, [m for m in marks if not LOWEST <= m[1] <= HIGHEST], new
