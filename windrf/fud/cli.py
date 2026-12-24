"""windrf-fud: shell commands."""
import argparse
import sys
import time

from .. import __version__
from ..core.protocol import PROTO_VERSION, WINGMAN, parse
from ..core.sensor import MAC_FILE, Sensor
from ..core import CONFIG, DeviceError
from ..core.service import Client, socket_path
from . import history, selftest, service
from .alarms import Alarms
from .api import API, COMMANDS, RADIO, UNIT, Fud
from .detections import CATS, Ignore
from .engine import Engine
from .guard import Guard
from .tui import SHORT, TITLE, Tui, ago


class Masker:
    """--private: stable labels in place of names and addresses."""

    def __init__(self, on):
        self.on, self.ids = on, {}

    def __call__(self, text, prefix="name"):
        if not self.on or not text:
            return text
        return f"{prefix}-{self.ids.setdefault((prefix, text), len(self.ids) + 1):02d}"


def add_radio_options(p):
    # 5 GHz is off by default until the ESP32-C5 has a good 5 GHz antenna.
    p.add_argument("--band", choices=("2", "5", "all"), default="2", help="GHz (default 2)")
    p.add_argument("--antenna", choices=("ext", "int"), default="ext", help="IPEX connector (default) or onboard")
    p.add_argument("--active", action="store_true", help="also ask devices for their names. This transmits")
    p.add_argument("--no-guard", action="store_true", help="give every channel the same time, not mostly your own network's")
    p.add_argument("--port", help="serial port, if not the sensor chosen with windrf-flash or Test for RF devices")
    p.add_argument("--keep-power", action="store_true", help="leave the USB rail on afterwards")


def source(args, outbox):
    """Yields (time, line). Blank lines mean nothing arrived. Sends what is put in outbox."""
    if args.replay:
        with open(args.replay) as f:
            for row in f:
                t, _, line = row.partition(" ")
                yield float(t), line
        return
    out = open(args.record, "w") if args.record else None
    try:
        with Sensor(args.port, args.keep_power) as s:
            for cmd in service.radio_setup(args):
                s.send(cmd)
            while True:
                while outbox:
                    s.send(outbox.pop(0))
                line = s.readline()
                t = time.time()
                if out and line.startswith("$"):
                    out.write(f"{t:.3f} {line.strip()}\n")
                yield t, line
    finally:
        if out:
            out.close()


def attach(args):
    """The live screen on the running service."""
    eng, fud = Engine(), Fud()

    def act(what, arg):
        getattr(fud, what)(arg if what == "radio" else arg.hit.key)

    def refresh():
        state = fud.state()
        eng.load_state(state)
        tui.started, tui.recording, tui.backpack, tui.places_on = state["started"], state["recording"], state["backpack"], state["places_on"]
    tui = Tui(eng, Masker(args.private), act=act, api=fud)
    refresh()
    if not (sys.stdout.isatty() and sys.stdin.isatty()):
        for line in tui.render(time.time(), 80, 24):
            print(line.plain.rstrip())
        return 0
    tui.start()
    asked = 0
    try:
        while tui.tick(time.time()):
            if time.monotonic() - asked > 0.5:
                asked = time.monotonic()
                refresh()
            time.sleep(0.05)
    except KeyboardInterrupt:
        pass
    finally:
        tui.stop()
    return 0


def watch(args):
    if not args.replay and not args.port and Client.alive(UNIT):
        if args.record or args.plain or args.seconds:
            raise DeviceError("the service has the sensor. Use windrf-fud log --follow, or windrf-fud stop first")
        return attach(args)
    if not (args.replay or args.port or MAC_FILE.exists()):
        raise DeviceError("no ESP32-C5 set up. With only a backpack: windrf-backpack start, then windrf-fud start")
    eng, mask = Engine(Ignore(CONFIG / "ignore.txt")), Masker(args.private)
    live, outbox, guard = None, [], Guard(not args.no_guard)
    if sys.stdout.isatty() and sys.stdin.isatty() and not args.plain and not args.replay:
        def act(what, arg):
            if what == "radio" and arg.startswith("guard"):
                guard.on = arg == "guard auto"
            elif what == "radio":
                outbox.append(arg)
            else:
                live.act_here(what, arg)
        live = Tui(eng, mask, act)
    started = t = None
    bad = 0
    if live:
        live.start()
    try:
        for t, line in source(args, outbox):
            if started is None:
                started = t
            ev = parse(line)
            if ev is None:
                bad += line.startswith("$")
            else:
                first_hello = eng.hello is None
                news = eng.feed(ev, t)
                if ev.kind == "S" and not args.replay:
                    outbox += filter(None, [guard.command(eng)])
                for what, h in news:
                    if not live:
                        note = "FOLLOWING" if what == "following" else "ALARM" if h.active else "new"
                        print(f"{time.strftime('%H:%M:%S', time.localtime(t))} {note:9} {h.cat:8} {h.label:11} "
                              f"{h.rssi:4} dBm  conf {h.conf}  {mask(h.name)}", flush=True)
                if eng.hello and first_hello and (eng.hello[0] not in WINGMAN or int(eng.hello[2]) != PROTO_VERSION):
                    raise DeviceError(f"sensor speaks {eng.hello}, expected Wingman protocol {PROTO_VERSION}. Reflash it")
            if eng.hello is None and not args.replay and t - started > 12:
                raise DeviceError("the sensor is not running Wingman. Run bin/windrf-flash wingman MAC")
            if live and not live.tick(t):
                break
            if args.seconds and t - started >= args.seconds:
                break
    except KeyboardInterrupt:
        pass
    finally:
        if live:
            live.stop()
    if t is None:
        return 1
    n5 = sum(a.ch > 14 for a in eng.networks)
    print(f"{ago(t - started)}: {eng.scans} network lists, 2.4 GHz {len(eng.networks) - n5}, 5 GHz {n5} networks, "
          f"{len(eng.ble_seen)} BLE addresses in the last minute, {len(eng.channels)} channels heard")
    print("seen: " + ", ".join(f"{TITLE[c].lower()} {len(eng.store.counts[c])}" for c in CATS))
    if eng.status:
        up, heap, low, dropped, ble = eng.status[:5]
        print(f"sensor: up {ago(int(up))}, {int(heap) // 1024} KB free ({int(low) // 1024} KB at worst), "
              f"{dropped} records dropped, BLE {'on' if ble == '1' else 'OFF'}, "
              f"antenna {eng.status[7] if len(eng.status) > 7 else '?'}, "
              f"{eng.status[8] if len(eng.status) > 8 else 'passive'} scan, {bad} damaged lines")
    for e in eng.errors:
        print(f"sensor error: {e}")
    return 0


def status(args):
    if Client.alive(UNIT):
        s = Fud().state()
        eng = Engine()
        eng.load_state(s)
        sensor = "sensor connected" if s["sensor_on"] else "with the backpack only" if s["connected"] else "NOTHING CONNECTED"
        print(f"listening for {ago(time.time() - s['started'])}, {sensor}")
        print("heard: " + ", ".join(f"{TITLE[c].lower()} {len(eng.store.counts[c])}" for c in CATS))
        heard = f"{len(eng.networks)} networks, {len(eng.ble_seen)} BLE addresses, " if s["sensor_on"] else ""
        rings = Alarms()
        print(f"now: {heard}{sum(rings.rings(d) for d in eng.store.dets.values())} alarms waiting"
              + (", alarms snoozed" if rings.snoozed() else ""))
        if s["sensor_on"]:
            print(f"attack watch: {eng.attacks.deauth} deauth and {eng.attacks.disassoc} disassociation frames")
        if s["recording"]:
            print(f"recording: {s['recording']['file']}, {s['recording']['bytes'] / 1e6:.1f} MB")
        if s["backpack"]:
            print(f"backpack: {s['backpack']['board'] if s['backpack']['connected'] else 'NOT CONNECTED'}")
        if eng.hello and eng.status:
            print(f"sensor: firmware {eng.hello[1]}, up {ago(int(eng.status[0]))}, {eng.status[3]} records lost, "
                  f"{'guarding channel ' + eng.status[9] if eng.status[9] != '0' else 'sweeping'}")
        for e in eng.errors:
            print(f"sensor: {e}")
    else:
        print("not running. Start it with: windrf-fud start")
    n, oldest, size = history.History().summary()
    print(f"history: {n} entries" + (f" over {ago(time.time() - oldest)}, {size // 1024} KB" if n else ""))
    return 0


def log(args):
    h, mask = history.History(), Masker(args.private)
    since = time.time() - args.hours * 3600 if args.hours else 0

    def show(r):
        print(f"{time.strftime('%m-%d %H:%M', time.localtime(r['first']))} {SHORT[r['cat']]} {r['label'][:12]:12} "
              f"{r['best']:4} {r['conf']} {ago(r['last'] - r['first']):>4} {'!' if r['active'] or r['following'] else ' '} "
              f"{mask(r['name'])}", flush=True)
    print("when        what             dBm C  for   name")
    rows = h.recent(args.n, args.cat, since)
    for r in rows:
        show(r)
    last = h.last_id()
    try:
        while args.follow:
            time.sleep(1)
            for r in h.after(last, args.cat):
                show(r)
                last = r["id"]
    except KeyboardInterrupt:
        pass
    return 0


def wipe(args):
    if not args.yes and input("Delete all detection history? [y/N] ").strip().lower() != "y":
        print("kept")
        return 1
    if Client.alive(UNIT):
        Fud().wipe()
    else:
        history.History().wipe()
    print("history deleted")
    return 0


def attacks(args):
    rows = (Fud() if Client.alive(UNIT) else history.History()).attacks(args.n, args.alarms)
    tui = Tui(Engine(), Masker(args.private))
    for e in rows[::-1]:
        tui.go("attack", e)
        _, lines, _ = tui.draw_attack(0, 100, 20)
        print(*(x.plain.rstrip() for x in lines[1:-1]), "", sep="\n")
    if not rows:
        print("none heard")
    return 0


def radio(args):
    Fud().radio(args.setting)
    print("ok, in a few seconds")
    return 0


def record(args):
    file = Fud().record(args.what == "on")
    print(f"recording to {file}" if file else "not recording")
    return 0


def ignored(args):
    if args.remove:
        if not Fud().unignore(args.remove):
            raise DeviceError("not on the list")
        print("no longer ignored")
        return 0
    entries = Fud().ignored() if Client.alive(UNIT) else Ignore(CONFIG / "ignore.txt").entries()
    print("\n".join(entries) or "nothing is ignored")
    return 0


def api(args):
    print(f"windrf-fud service API {API}. One JSON object per line on {socket_path(UNIT)}")
    for name, (takes, does) in COMMANDS.items():
        print(f"  {name:9} {takes:21} {does}")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="windrf-fud", description="Spots unwelcome devices by what they transmit.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("watch", help="live view of what is heard")
    w.add_argument("--seconds", type=float, help="stop after this long")
    add_radio_options(w)
    w.add_argument("--plain", action="store_true", help="one line per detection instead of the live screen")
    w.add_argument("--private", action="store_true", help="hide names, for screenshots")
    w.add_argument("--record", metavar="FILE.wrf", help="save the raw stream (holds other people's addresses)")
    w.add_argument("--replay", metavar="FILE.wrf", help="run the rules over a saved stream")
    w.set_defaults(run=watch)

    s = sub.add_parser("start", help="listen in the background")
    add_radio_options(s)
    s.add_argument("--keep-days", type=float, default=history.KEEP_DAYS, help="history to keep (default %(default)s)")
    s.add_argument("--record", metavar="FILE.wrf", help="also save the raw stream (holds other people's addresses)")
    s.set_defaults(run=service.start)
    sub.add_parser("stop", help="stop listening in the background").set_defaults(run=service.stop)
    s = sub.add_parser("run", help="the service itself, in the foreground")
    add_radio_options(s)
    s.add_argument("--keep-days", type=float, default=history.KEEP_DAYS)
    s.add_argument("--record", metavar="FILE.wrf", help="also save the raw stream (holds other people's addresses)")
    s.set_defaults(run=service.run)
    sub.add_parser("status", help="what is running and what it has heard").set_defaults(run=status)

    s = sub.add_parser("test", help="send harmless look-alikes from the Pi's Bluetooth and check they are caught")
    s.add_argument("only", nargs="*", help=f"only these: {', '.join(selftest.STYLES)}")
    s.add_argument("--passive", action="store_true", help="listen only, as a normal watch does")
    s.add_argument("--antenna", choices=("ext", "int"), default="ext")
    s.set_defaults(run=selftest.run)

    s = sub.add_parser("log", help="past detections")
    s.add_argument("-n", type=int, default=20, help="how many (default 20)")
    s.add_argument("--cat", choices=CATS)
    s.add_argument("--hours", type=float, help="only the last so many hours")
    s.add_argument("-f", "--follow", action="store_true", help="keep printing new ones")
    s.add_argument("--private", action="store_true", help="hide names, for screenshots")
    s.set_defaults(run=log)
    s = sub.add_parser("attacks", help="deauth attacks and smaller bursts, in detail")
    s.add_argument("-n", type=int, default=5, help="how many (default 5)")
    s.add_argument("--alarms", action="store_true", help="only those judged an attack")
    s.add_argument("--private", action="store_true", help="hide names, for screenshots")
    s.set_defaults(run=attacks)
    s = sub.add_parser("radio", help="change a radio setting of the running service")
    s.add_argument("setting", choices=RADIO, metavar="SETTING", help=", ".join(f'"{r}"' for r in RADIO))
    s.set_defaults(run=radio)
    s = sub.add_parser("record", help="save the raw stream of the running service")
    s.add_argument("what", choices=("on", "off"))
    s.set_defaults(run=record)
    s = sub.add_parser("ignored", help="devices you told it to ignore")
    s.add_argument("--remove", metavar="ENTRY", help='stop ignoring one, such as "ssid MyHomeWiFi"')
    s.set_defaults(run=ignored)
    sub.add_parser("api", help="what other programs can ask the service").set_defaults(run=api)
    s = sub.add_parser("wipe", help="delete all history")
    s.add_argument("--yes", action="store_true", help="do not ask")
    s.set_defaults(run=wipe)
    args = p.parse_args(argv)
    try:
        return args.run(args)
    except DeviceError as e:
        print(f"windrf: {e}", file=sys.stderr)
        return 1
