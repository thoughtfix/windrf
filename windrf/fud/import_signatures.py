#!/usr/bin/env python3
"""Turn FUD's signatures.h into windrf/fud/data/signatures.json.

    windrf/fud/import_signatures.py path/to/FUD-Firmware/src/signatures.h
"""
import json
import re
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent / "data/signatures.json"


def table(text, name):
    body = re.search(name + r"\[\]\s*=\s*\{(.*?)\n\};", text, re.S).group(1)
    return re.sub(r"//.*", "", body)


def rows(body, pattern):
    found = re.findall(pattern, body)
    expected = len(re.findall(r"\bCAT_\w+", body))
    if len(found) != expected:
        sys.exit(f"read {len(found)} of {expected} rows: signatures.h changed shape")
    return found


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    text = Path(sys.argv[1]).read_text()
    ble = rows(table(text, "BLE_SIGS"),
               r"\{\s*0x(\w+),\s*0x(\w+),\s*CAT_(\w+),\s*\"([^\"]*)\",\s*'(\w)'\s*\}")
    ssid = rows(table(text, "SSID_SIGS"),
                r"\{\s*\"([^\"]+)\",\s*CAT_(\w+),\s*\"([^\"]*)\",\s*(true|false)\s*\}")
    oui = rows(table(text, "OUI_SIGS"),
               r"\{\{0x(\w\w),0x(\w\w),0x(\w\w)\},\s*CAT_(\w+),\s*\"([^\"]*)\",\s*'(\w)'\}")
    none = lambda v: None if int(v, 16) == 0xFFFF else int(v, 16)
    data = {
        "source": "FUD-Firmware src/signatures.h (GPL-3.0). Surveillance rows derive from SquachWatch-CYD (GPL-3.0).",
        "ble": [{"service": none(s), "company": none(c), "cat": k.lower(), "label": l, "conf": f} for s, c, k, l, f in ble],
        "ssid": [{"prefix": p, "cat": k.lower(), "label": l, "active": a == "true"} for p, k, l, a in ssid],
        "oui": {(a + b + c).lower(): {"cat": k.lower(), "label": l, "conf": f} for a, b, c, k, l, f in oui},
    }
    if len(data["oui"]) != len(oui):
        print("note: duplicate OUI rows collapsed", file=sys.stderr)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, indent=1) + "\n")
    print(f"{len(ble)} BLE, {len(ssid)} SSID, {len(oui)} OUI > {OUT.name}")


main()
