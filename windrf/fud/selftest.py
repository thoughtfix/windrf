"""windrf-fud test: the Pi's Bluetooth plays an unwelcome device, and the sensor must catch it.

Every signal carries the marker below, so only our own count and other detectors can tell. None
holds real data: the tracker shapes have no identity and the drone one has no position.
"""
import os
import threading
import time

from ..core.protocol import parse
from ..core.sensor import Sensor
from ..core import DeviceError
from ..core.service import Client
from .classify import Adv, match_ble
from .service import UNIT

MARK_SVC = 0xFFFF
MARK = b"WRF"
WAIT_S = 12

# name: (label it must get, what to advertise). Names travel in the scan response, which only an
# active scan hears.
STYLES = {
    "flipper": ("Flipper", {"uuids": ["3081"]}),
    "airtag": ("AirTag", {"mfg": {0x004C: b"\x12\x02\x10\x00"}}),      # the short form, "owner nearby"
    "google-tag": ("GoogleFMD", {"svc": {"feaa": b"\x40" + bytes(8)}}),
    "tile": ("Tile", {"uuids": ["feed"]}),
    "smarttag": ("SmartTag", {"uuids": ["fd5a"]}),
    "flock": ("Flock", {"mfg": {0x09C8: bytes(4)}}),
    "raven": ("Raven", {"uuids": ["3100"]}),
    "axon": ("Axon", {"mfg": {0x034D: bytes(4)}}),
    "glasses": ("Meta glass", {"mfg": {0x01AB: bytes(4)}, "svc": {"fd5f": bytes(2)}}),
    "drone": ("RemoteID", {"svc": {"fffa": b"\x0d\x00"}}),
    "skimmer": ("Skimmer", {"name": "HC-05"}),
    "flock-name": ("Flock", {"name": "Flock-TEST"}),
    "bodycam-name": ("BodyWorn", {"name": "BodyWorn TEST"}),
}


class Beacon:
    """One advertisement at a time through BlueZ."""

    BLUEZ, PATH = "org.bluez", "/org/windrf/test"

    def __init__(self):
        try:
            import dbus
            import dbus.mainloop.glib
            import dbus.service
            from gi.repository import GLib
        except ImportError as e:
            raise DeviceError(f"needs python3-dbus and python3-gi: {e}") from e
        self.dbus = dbus
        dbus.mainloop.glib.threads_init()
        self.bus = dbus.SystemBus(mainloop=dbus.mainloop.glib.DBusGMainLoop(), private=True)
        self.loop = GLib.MainLoop()
        props = self.props = {}

        class Advert(dbus.service.Object):
            @dbus.service.method("org.freedesktop.DBus.Properties", in_signature="s", out_signature="a{sv}")
            def GetAll(self, _):
                return props

            @dbus.service.method("org.bluez.LEAdvertisement1")
            def Release(self):
                pass

        self.advert = Advert(self.bus, self.PATH)
        self.on = False
        try:
            adapter = self.bus.get_object(self.BLUEZ, "/org/bluez/hci0")
            self.manager = dbus.Interface(adapter, "org.bluez.LEAdvertisingManager1")
        except dbus.DBusException as e:
            raise DeviceError("the Pi's Bluetooth is not available") from e
        threading.Thread(target=self.loop.run, daemon=True).start()

    def start(self, nonce, uuids=(), mfg=None, svc=None, name=None):
        d = self.dbus

        def raw(b):
            return d.Array(b, signature="y")
        svc = {**(svc or {}), f"{MARK_SVC:04x}": MARK + nonce}
        self.props.clear()
        # "broadcast" would hide the Pi's own address, but the CM5's Bluetooth refuses it.
        self.props.update(
            Type="peripheral", MinInterval=d.UInt32(100), MaxInterval=d.UInt32(150),
            ServiceData=d.Dictionary({k: raw(v) for k, v in svc.items()}, signature="sv"))
        if uuids:
            self.props["ServiceUUIDs"] = d.Array(uuids, signature="s")
        if mfg:
            self.props["ManufacturerData"] = d.Dictionary({d.UInt16(k): raw(v) for k, v in mfg.items()}, signature="qv")
        if name:
            self.props["LocalName"] = name
        self.call(self.manager.RegisterAdvertisement, d.ObjectPath(self.PATH), d.Dictionary({}, signature="sv"))
        self.on = True

    def call(self, method, *args):
        """Waits without holding the connection: BlueZ asks for the advertisement before it answers."""
        done, errors = threading.Event(), []
        method(*args, reply_handler=done.set, error_handler=lambda e: (errors.append(e), done.set()))
        if not done.wait(10):
            raise DeviceError("the Pi's Bluetooth did not answer")
        if errors:
            raise DeviceError(f"the Pi's Bluetooth refused: {errors[0].get_dbus_message()}")

    def stop(self):
        if self.on:
            self.on = False
            self.call(self.manager.UnregisterAdvertisement, self.dbus.ObjectPath(self.PATH))

    def close(self):
        try:
            self.stop()
        finally:
            self.loop.quit()
            self.bus.close()


class Judge:
    """Follows one style: was our own signal heard, and what was it taken for?"""

    def __init__(self, nonce, label):
        self.nonce, self.label = nonce, label
        self.ours, self.rssi, self.taken_for = set(), None, set()

    def feed(self, ev):
        """True once it has been recognized."""
        if ev is None or ev.kind != "B":
            return False
        adv = Adv(ev.data)
        if (MARK_SVC, MARK + self.nonce) in adv.svc_data:
            self.ours.add(ev.mac)
        if ev.mac not in self.ours:
            return False
        self.rssi = ev.rssi
        m = match_ble(adv)
        if m:
            self.taken_for.add(m[1])
        return self.label in self.taken_for


def run(args):
    unknown = [s for s in args.only if s not in STYLES]
    if unknown:
        raise DeviceError(f"no test called {unknown[0]}. Choose from {', '.join(STYLES)}")
    if Client.alive(UNIT):
        raise DeviceError("the service has the sensor. Run windrf-fud stop first")
    names = args.only or [n for n, (_, what) in STYLES.items() if not (args.passive and "name" in what)]
    beacon, missed = Beacon(), 0
    try:
        with Sensor() as s:
            scan = "scan passive" if args.passive else "scan active"
            accepted = False
            for cmd in (f"antenna {args.antenna}", "band 2", scan):
                s.send(cmd)
            end = time.monotonic() + 10
            while not accepted and time.monotonic() < end:
                ev = parse(s.readline())
                accepted = ev is not None and ev.kind == "K" and ev.fields == [scan]
            if not accepted:
                raise DeviceError("Wingman on the sensor is too old. Run bin/windrf-flash wingman MAC")
            print(f"Sending {len(names)} test signals from the Pi's Bluetooth. Sensor: {scan}", flush=True)
            if args.passive and not args.only:
                print(f"Left out {len(STYLES) - len(names)} known only by name: a passive scan cannot hear those", flush=True)
            for name in names:
                label, what = STYLES[name]
                judge = Judge(os.urandom(2), label)
                beacon.start(judge.nonce, **what)
                t0, caught = time.monotonic(), False
                while not caught and time.monotonic() - t0 < WAIT_S:
                    caught = judge.feed(parse(s.readline()))
                took = time.monotonic() - t0
                beacon.stop()
                if caught:
                    print(f"OK   {name:13} {label:11} {judge.rssi:4} dBm  {took:4.1f} s", flush=True)
                    continue
                missed += 1
                why = "not heard" if not judge.ours else "heard, taken for " + (", ".join(judge.taken_for) or "nothing")
                print(f"MISS {name:13} {why}", flush=True)
    except KeyboardInterrupt:
        return 130
    finally:
        beacon.close()
    print(f"caught {len(names) - missed} of {len(names)}")
    return 1 if missed else 0
