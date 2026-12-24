"""How many samples a second the SDR sends for Listen. More shows more of a band at once, and works USB harder.

On the uConsole every USB device shares one controller, and the hard freezes so far came as the SDR started at
2.4 MS/s with much else running. So Listen starts at 1 MS/s, and asks before more. Planes is not changed: ADS-B needs
its own rate.

The rate is written into every OpenWebRX+ profile when Listen starts. A profile whose start frequency would fall out
of the narrower view is centred on it; its own centre is kept in CENTERS and comes back when the view is wide enough.
A centre changed in OpenWebRX+ since becomes the profile's own.
"""
import json

from ..core import CONFIG, DeviceError

RATES = (1_000_000, 1_200_000, 1_600_000, 2_048_000, 2_400_000)
DEFAULT = RATES[0]
FILE = CONFIG / "sdr-rate"
CENTERS = CONFIG / "sdr-centers.json"
WARNING = ("More than 1 MS/s shows more of a band at once, but works the USB harder. On the uConsole every USB device "
           "shares one controller.")


def chosen():
    try:
        r = int(FILE.read_text().strip())
    except (OSError, ValueError):
        return DEFAULT
    return r if r in RATES else DEFAULT


def choose(rate):
    rate = int(rate)
    if rate not in RATES:
        raise DeviceError(f"the SDR rate is one of {', '.join(mss(r) for r in RATES)}")
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(f"{rate}\n")
    return rate


def mss(rate):
    return f"{rate / 1e6:g} MS/s"


def fit(settings, rate, centers):
    """Sets every profile to rate, in place. centers: the profiles' own centres, filled in as they are first seen.
    Returns whether settings changed."""
    changed = False
    for sdr, d in settings.get("sdrs", {}).items():
        for key, p in d.get("profiles", {}).items():
            if "samp_rate" not in p or "center_freq" not in p:
                continue
            seen = centers.get(f"{sdr}/{key}")
            # A centre someone else set since (in OpenWebRX+ itself) becomes the profile's own
            own = seen["own"] if seen and seen.get("set") == p["center_freq"] else p["center_freq"]
            start = p.get("start_freq", own)
            center = own if abs(start - own) <= rate * 0.45 else start
            centers[f"{sdr}/{key}"] = {"own": own, "set": center}
            if p["samp_rate"] != rate or p["center_freq"] != center:
                p["samp_rate"], p["center_freq"] = rate, center
                changed = True
    return changed


FPS = 5   # the most waterfall lines a second Listen allows: each one is an FFT on the uConsole and a redraw in the browser


def slow_waterfall(settings):
    """Keeps OpenWebRX+'s waterfall at FPS or fewer lines a second. A lower rate already set is left alone."""
    if settings.get("fft_fps", 9) > FPS:
        settings["fft_fps"] = FPS
        return True
    return False


def apply(read, write):
    """read() gives OpenWebRX+'s settings, write(settings) puts them back. Writes only if something changed."""
    settings = read()
    try:
        centers = json.loads(CENTERS.read_text())
    except (OSError, ValueError):
        centers = {}
    changed = fit(settings, chosen(), centers)
    if slow_waterfall(settings) or changed:
        write(settings)
    CENTERS.parent.mkdir(parents=True, exist_ok=True)
    CENTERS.write_text(json.dumps(centers, indent=1))
