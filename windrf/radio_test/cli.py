"""windrf-radio-test: shell command."""
import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor

from .. import __version__
from ..core import CONFIG
from ..core.power import Rails
from .checks import CHECKS, FAIL, OK, WARN, guarded

BASELINE = CONFIG / "radio-levels.json"
DROP_DB = 12            # this much below the saved level is worth a look
COLOR = {"OK": "32", "WARN": "33", "FAIL": "31", "SKIP": "2"}


def compare(result, saved, unit):
    """Turns OK into WARN when a signal has dropped a lot since it was saved."""
    if result.level is None or saved is None:
        return result
    if result.level <= saved - DROP_DB:
        if result.state == OK:
            result.state = WARN
        result.detail += f". Was {saved} {unit}: check the antenna"
    return result


def main(argv=None):
    p = argparse.ArgumentParser(prog="windrf-radio-test", description="Checks every radio. Listens only, transmits nothing.")
    p.add_argument("radio", nargs="*", help=f"only these: {', '.join(CHECKS)}")
    p.add_argument("--save", action="store_true", help="remember today's signal levels as good")
    p.add_argument("--version", action="version", version=__version__)
    args = p.parse_args(argv)
    unknown = [r for r in args.radio if r not in CHECKS]
    if unknown:
        p.error(f"unknown radio {unknown[0]}. Choose from {', '.join(CHECKS)}")
    names = [n for n in CHECKS if not args.radio or n in args.radio]
    levels = json.loads(BASELINE.read_text()) if BASELINE.exists() else {}
    color = sys.stdout.isatty()
    states = []
    try:
        with Rails(*[CHECKS[n][1] for n in names if CHECKS[n][1]]), ThreadPoolExecutor(len(names)) as pool:
            jobs = {n: pool.submit(guarded, CHECKS[n][0]) for n in names}      # each has its own hardware
            for n in names:
                r = jobs[n].result()
                if args.save and r.state == OK and r.level is not None:
                    levels[n] = r.level
                r = compare(r, levels.get(n), CHECKS[n][2])
                states.append(r.state)
                tag = f"\x1b[{COLOR[r.state]}m{r.state:4}\x1b[0m" if color else f"{r.state:4}"
                print(f"{tag} {n:9} {r.detail}", flush=True)
    except KeyboardInterrupt:
        return 130
    if args.save:
        BASELINE.parent.mkdir(parents=True, exist_ok=True)
        BASELINE.write_text(json.dumps(levels, indent=1) + "\n")
        print(f"levels saved for: {', '.join(levels) or 'none'}")
    return 1 if FAIL in states else 0
