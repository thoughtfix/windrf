"""The live screen, laid out like FUD-Boy. Made for the uConsole: small, low resolution, no touch.

Arrows move, Enter opens, Esc goes back. Those are enough to reach everything: every list starts
with a way back. Letters are only shortcuts. Must stay usable at 60x18.
"""
import os
import re
import select
import sys
import time

from rich.cells import cell_len, set_cell_size
from rich.text import Text

from .. import __version__
from ..backpack.api import RADIO, Backpack
from ..backpack.cli import describe
from ..core import DeviceError
from .classify import AUTH, WEAK_AUTH, clean
from ..core.geo import meters
from .alarms import Alarms
from .detections import CATS, MAYBE

AMBER, DIM, PICK, RED = "color(214)", "color(136)", "black on color(214)", "bold white on red"
STYLE = {"attack": "bold red", "hackdev": "bold red", "camera": AMBER, "drone": AMBER, "tracker": AMBER, "subghz": AMBER}
TITLE = {"attack": "ATTACKS", "hackdev": "HACK DEV", "camera": "CAMERAS", "drone": "DRONES", "tracker": "TRACKERS", "subghz": "SUB-GHZ"}
SHORT = {"attack": "ATK", "hackdev": "HAK", "camera": "CAM", "drone": "DRN", "tracker": "TRK", "subghz": "SUB"}
CONF = {"H": "high", "M": "medium", "L": "low"}
KEYS = {"\x1b[A": "up", "\x1b[B": "down", "\x1b[C": "right", "\x1b[D": "left", "\x1b[5~": "pgup", "\x1b[6~": "pgdn",
        "\x1bOA": "up", "\x1bOB": "down", "\x1bOC": "right", "\x1bOD": "left",
        "\x1b[H": "home", "\x1bOH": "home", "\x1b[1~": "home", "h": "home",
        "\x1b": "back", "\x7f": "back", "\r": "enter", "\n": "enter", "k": "up", "j": "down"}

TILES = (("camera", "CAMS"), ("drone", "DRONE"), ("hackdev", "HACK"), ("attack", "ATTK"), ("tracker", "TRAK"), (None, "MENU"))
MENU = ("back", "log", "attacks", "history", "nets", "ble", "channels", "backpack", "guard", "scan", "band", "record", "places", "ignored", "wipe",
        "about", "quit")
SENSOR_ONLY = ("nets", "ble", "channels", "guard", "scan", "band", "record")
SERVICE_ONLY = ("backpack", "history", "record", "places", "ignored", "wipe")
REASONS = {"1": "unspecified", "2": "not valid any more", "3": "sender is leaving", "4": "idle", "6": "not signed in", "7": "not joined",
           "8": "leaving"}
FETCH_S = 2
FACE_W = 19
FACES = {"calm": ("o     o", "\\_____/"), "look": ("o    o ", "\\_____/"), "blink": ("-     -", "\\_____/"),
         "camera": ("[o] [o]", "  ---  "), "shock": ("O     O", "   O   "), "cross": ("\\     /", "  ___  "),
         "alarm": ("X     X", " /^^^\\ ")}
REACT = {"camera": "camera", "drone": "shock", "subghz": "look"}
HEARD = {"B": "Bluetooth LE", "W": "Wi-Fi", "R": "the backpack's RF board"}
BANDS = (("24", "2.4 GHz"), ("433", "433 MHz"), ("915", "915 MHz"))
HEAT = (17, 19, 27, 39, 46, 226, 214, 202, 196)      # quiet to loud
ROWS = 100
REACT_S = 6
WORDS = ((-45, "RIGHT HERE"), (-55, "VERY CLOSE"), (-65, "CLOSE"), (-75, "NEARBY"), (-85, "FAR"), (-999, "FAINT"))
LOST_S = 8


def split_keys(raw):
    """A held key arrives as several sequences at once. Returns the names, and an unfinished tail."""
    tail = re.search(r"\x1b[\[O][0-9;]*$", raw)
    raw, rest = (raw[:tail.start()], tail.group()) if tail else (raw, "")
    return [KEYS.get(k, k) for k in re.findall(r"\x1b[\[O][0-9;]*[A-Za-z~]|.", raw, re.S)], rest


def ago(s):
    return f"{int(s)}s" if s < 60 else f"{int(s // 60)}m" if s < 3600 else f"{int(s // 3600)}h"


def row(width, cols, style=""):
    """cols: (text, width). A negative width aligns right, None takes what is left."""
    spare = width - sum(abs(w) for _, w in cols if w) - (len(cols) - 1)
    out = []
    for text, w in cols:
        w = max(spare, 0) if w is None else w
        if w < 0:
            text = " " * max(-w - cell_len(text), 0) + text
        out.append(set_cell_size(text, abs(w)))
    return Text(set_cell_size(" ".join(out), width), style, no_wrap=True)


class Tui:
    def __init__(self, engine, mask=lambda text, prefix="": text, act=None, api=None, pack=Backpack):
        """act(what, arg) carries out "ack" and "ignore" on a detection, and "radio" with a sensor command.
        api is the service's client (api.Fud), None when the screen has the sensor to itself."""
        self.api, self.fetched = api, {}    # fetched: what was asked: (when, answer)
        self.recording = None               # the service's, as in its state
        self.places_on = False
        self.backpack = None                # how it is, as in the service's state. None without one
        self.open_pack, self.pack = pack, None      # its own service, asked only by the screens that show it
        self.bands = BANDS                  # those the backpack has a radio for
        self.fall, self.fall_band = [], ""          # the waterfall so far, newest first
        self.eng, self.mask, self.act = engine, mask, act or self.act_here
        self.ringing = Alarms()
        self.stack = [["home", None]]       # [screen, what it is about]
        self.sels = {}                      # screen: selected row, kept while it is on the stack
        self.top = 0
        self.note, self.started = "", None
        self.alerted, self.react = set(), (0, "calm")
        self.seen_keys = None
        self.hunt = None                    # find: smoothed, baseline, time of the last reading
        self.live = self.saved = None
        self.drawn, self.typed = 0, ""

    # ------------------------------------------------------------ terminal

    def start(self):
        import termios
        import tty
        from rich.live import Live
        self.saved = termios.tcgetattr(sys.stdin)
        tty.setcbreak(sys.stdin)
        self.live = Live(auto_refresh=False, screen=True)
        self.live.start()

    def stop(self):
        import termios
        if self.live:
            self.live.stop()
        if self.saved:
            termios.tcsetattr(sys.stdin, termios.TCSADRAIN, self.saved)

    def tick(self, t):
        """Handles keys and redraws when due. False means quit."""
        pressed = False
        while select.select([sys.stdin], [], [], 0)[0]:
            raw = os.read(sys.stdin.fileno(), 1024).decode("latin-1")
            if not raw:
                return False
            keys, self.typed = split_keys(self.typed + raw)
            for k in keys:
                if self.key(k) is False:
                    return False
            pressed = True
        if pressed or time.monotonic() - self.drawn > (0.2 if self.screen == "waterfall" else 0.5):
            from rich.console import Group
            self.drawn = time.monotonic()
            w, h = self.live.console.size
            self.live.update(Group(*self.render(t, w, h)), refresh=True)
        return True

    # ------------------------------------------------------------ moving around

    @property
    def screen(self):
        return self.stack[-1][0]

    @property
    def about(self):
        return self.stack[-1][1]

    @property
    def sel(self):
        return self.sels.get(len(self.stack), 0)

    @sel.setter
    def sel(self, n):
        self.sels[len(self.stack)] = n

    def go(self, screen, about=None):
        self.stack.append([screen, about])
        self.sel = self.top = 0
        self.hunt = None

    def back(self):
        if len(self.stack) > 1:
            self.stack.pop()
            self.top = 0

    def home(self):
        del self.stack[1:]
        self.top = 0

    def alarms(self):
        self.ringing.fresh()
        return [d for d, _ in self.eng.store.listing() if self.ringing.rings(d)]

    def found(self):
        """Rows of the list on screen: (detection, how many it stands for)."""
        return [r for r in self.eng.store.listing() if self.about in (None, r[0].hit.cat)]

    def menu(self):
        return [m for m in MENU if (self.api or m not in SERVICE_ONLY) and not (self.pack_only and m in SENSOR_ONLY)]

    @property
    def pack_only(self):
        """Whether the backpack is all there is."""
        return self.eng.hello is None and bool(self.backpack and self.backpack["connected"])

    def fetch(self, what, **how):
        """Rows from the service, asked again every two seconds while shown."""
        at, rows = self.fetched.get(what, (None, []))
        if at is None or time.monotonic() - at > FETCH_S:
            rows = self.call(what, **how)
            rows = self.fetched.get(what, (0, []))[1] if rows is None else rows
            self.fetched[what] = time.monotonic(), rows
        return rows

    def call(self, what, *args, **how):
        """Asks the service. A refusal becomes the note at the bottom."""
        try:
            return getattr(self.api, what)(*args, **how)
        except DeviceError as e:
            self.note = str(e)
            return None

    def ask_pack(self, what, *args):
        """Asks the backpack's service. None, and a note at the bottom, if it cannot answer."""
        try:
            self.pack = self.pack or self.open_pack()
            return getattr(self.pack, what)(*args)
        except DeviceError as e:
            self.note = str(e)
            if self.pack:                           # it may have been restarted: connect again next time
                self.pack.close()
            self.pack, self.fall = None, []
            return None

    def attack_rows(self):
        return self.fetch("attacks", n=100) if self.api else self.eng.attacks.list[::-1]

    # ------------------------------------------------------------ keys

    def key(self, k):
        self.note = ""
        if k == "q":
            return False
        waiting = self.alarms() if self.screen == "home" else []
        if waiting:                         # the alarm fills Home until it is dealt with
            if k in ("enter", "back", "a"):
                for d in waiting:
                    self.ack(d)
                if k == "enter":
                    self.go("detail", waiting[0])
            return True
        if k == "home":
            self.home()
        elif k == "m":
            self.home()
            self.go("menu")
        elif k == "back":
            self.back()
        else:
            return getattr(self, f"key_{self.screen}", self.key_table)(k)
        return True

    def move(self, k, page=10):
        step = {"up": -1, "down": 1, "pgup": -page, "pgdn": page, "left": -page, "right": page}.get(k)
        if step:
            self.sel = max(self.sel + step, 0)      # render() stops it at the last row
        return bool(step)

    def key_home(self, k):
        n = self.sel
        n += {"up": -2 if n >= 2 else 0, "down": 2 if n + 2 < len(TILES) else 0,
              "left": -(n % 2), "right": 1 - n % 2}.get(k, 0)
        self.sel = n
        if k == "enter":
            cat = TILES[n][0]
            self.go("list", cat) if cat else self.go("menu")
        return True

    def key_list(self, k):
        if self.move(k):
            return True
        rows = self.found()
        d = rows[min(self.sel, len(rows)) - 1][0] if rows and self.sel else None
        if k == "enter":
            self.go("detail", d) if d else self.back()
        elif d:
            self.shortcut(k, d)
        return True

    def key_detail(self, k):
        acts = self.actions()
        if k in ("left", "up", "right", "down"):
            self.sel = min(max(self.sel + (1 if k in ("right", "down") else -1), 0), len(acts) - 1)
        elif k == "enter":
            what = acts[min(self.sel, len(acts) - 1)]
            if what == "Find":
                self.go("find", self.about)
            elif what == "Home":
                self.home()
            elif what == "Back":
                self.back()
            else:
                self.shortcut(what[0].lower(), self.about)
                self.back()
        else:
            self.shortcut(k, self.about)
        return True

    def key_find(self, k):
        if k == "enter" and self.hunt:
            self.hunt[1] = self.hunt[0]
            self.note = "trend starts again from here"
        return True

    def key_menu(self, k):
        if self.move(k):
            return True
        if k != "enter":
            return True
        what = self.menu()[min(self.sel, len(self.menu()) - 1)]
        if what == "quit":
            return False
        if what == "back":
            self.back()
        elif what == "log":
            self.go("list")
        elif what == "guard":
            on = self.radio(9, "0") != "0"
            self.act("radio", "guard off" if on else "guard auto")
            self.note = "every channel the same, in a few seconds" if on else "mostly your own network's channel, if the Pi is on Wi-Fi"
        elif what == "scan":
            on = self.radio(8, "passive") == "active"
            self.act("radio", "scan passive" if on else "scan active")
            self.note = "only listening, in a few seconds" if on else "asking devices for names, in a few seconds. This transmits"
        elif what == "band":
            on = self.radio(6, "2") != "2"
            self.act("radio", "band 2" if on else "band all")
            self.note = "2.4 GHz only, in a few seconds" if on else "2.4 and 5 GHz, in a few seconds"
        elif what == "places":
            if self.call("places", not self.places_on):
                self.places_on = not self.places_on
                self.note = "keeping where each one is heard, with the GPS on. Never in your private places" if self.places_on else "places are no longer kept"
        elif what == "record":
            on = self.recording is not None
            if self.call("record", not on) or (on and not self.note):
                self.note = "recording stopped. The file is kept" if on else "recording everything heard. The last 5 days or so are kept"
        else:
            self.fetched.clear()
            self.go(what)
        return True

    def key_attacks(self, k):
        if not self.move(k) and k == "enter":
            rows = self.attack_rows()
            if self.sel and rows:
                self.go("attack", rows[min(self.sel, len(rows)) - 1])
            else:
                self.back()
        return True

    def key_backpack(self, k):
        if not self.move(k) and k == "enter":
            if 0 < self.sel <= len(self.bands):
                self.fall, self.fall_band = [], self.bands[self.sel - 1][0]
                self.go("waterfall")
            else:
                self.back()
        return True

    def key_waterfall(self, k):
        names = [b for b, _ in self.bands]
        step = {"left": -1, "right": 1}.get(k)
        if step:
            self.fall, self.fall_band = [], names[(names.index(self.fall_band) + step) % len(names)]
        elif k == "enter":
            self.back()
        return True

    def key_ignored(self, k):
        if not self.move(k) and k == "enter":
            rows = self.fetch("ignored")
            if not self.sel or not rows:
                self.back()
            elif self.call("unignore", rows[min(self.sel, len(rows)) - 1]):
                self.note = "no longer ignored"
                self.fetched.clear()
        return True

    def key_wipe(self, k):
        if not self.move(k) and k == "enter":
            sure = self.sel == 1
            self.back()
            if sure and self.call("wipe"):
                self.note = "history deleted"
        return True

    def key_table(self, k):
        if not self.move(k) and k == "enter" and self.sel == 0:
            self.back()
        return True

    def shortcut(self, k, d):
        if k == "a":
            self.ack(d)
            self.note = "acknowledged"
        elif k == "i" and not d.hit.can_ignore:
            self.note = "that would hide every later attack"
        elif k == "i":
            self.act("ignore", d)
            self.eng.store.dets.pop(d.hit.key, None)
            self.note = "ignored from now on"
            if self.screen == "detail":
                self.back()

    def ack(self, d):
        self.act("ack", d)
        d.acked = True

    def act_here(self, what, arg):
        if what == "ignore":
            self.eng.store.ignore.add(arg.hit)

    def actions(self):
        d = self.about
        # Wi-Fi networks are only heard every 30 seconds: too slow to follow.
        return ["Back", "Ack"] + (["Ignore"] if d.hit.can_ignore else []) + (["Find"] if d.hit.src == "B" and not d.hit.via else []) + ["Home"]

    def radio(self, field, default="?"):
        s = self.eng.status or []
        return s[field] if len(s) > field else default

    # ------------------------------------------------------------ drawing

    def render(self, t, w, h):
        if self.started is None:
            self.started = t
        self.notice(t)
        room = max(h - 2, 1)
        title, body, keys = getattr(self, f"draw_{self.screen}", self.draw_table)(t, w, room)
        mark = "ASKING" if self.radio(8, "passive") == "active" else "listening"
        bands = {"2": "2.4G", "5": "5G", "all": "2.4+5G"}.get(self.radio(6), "")
        bands += f" guard {self.radio(9)}" if self.radio(9, "0") != "0" else ""
        right = f"{self.backpack['board']} up {ago(t - self.started)} " if self.pack_only else "no sensor yet " if self.eng.hello is None else f"{mark} {bands} up {ago(t - self.started)} "
        top = Text(set_cell_size(f" {title}", max(w - cell_len(right), 0)) + right, "bold " + PICK, no_wrap=True)
        top.truncate(w)
        body = (body + [Text("")] * room)[:room]
        for line in body:
            line.truncate(w)
        foot = Text(set_cell_size(" " + (self.note or keys), w), PICK if self.note else DIM, no_wrap=True)
        return [top, *body, foot]

    def notice(self, t):
        """Zuse reacts to what is new, and a new alarm brings Home up."""
        dets = self.eng.store.dets
        if self.seen_keys is not None:
            for k in dets.keys() - self.seen_keys:
                if dets[k].hit.cat != "tracker":
                    self.react = (t, REACT.get(dets[k].hit.cat, "cross"))
        self.seen_keys = set(dets)
        now = {d.hit.key for d in self.alarms()}
        if now - self.alerted:
            self.home()
        self.alerted = now
        if self.screen in ("detail", "find"):       # the service sends new copies
            self.stack[-1][1] = dets.get(self.about.hit.key) or next(
                (d for d in dets.values() if d.was == self.about.hit.key), self.about)

    def window(self, rows, room):
        """The part of a list that fits, with the selected row marked."""
        self.sel = min(self.sel, max(len(rows) - 1, 0))
        self.top = max(min(self.top, self.sel), self.sel - room + 1, 0)
        out = rows[self.top:self.top + room]
        if out:
            out[self.sel - self.top].stylize(PICK)
        return out

    def back_row(self, w):
        return row(w, [(" < Home" if len(self.stack) <= 2 else " < Back", None)], AMBER)

    def face(self, t, alarm):
        if alarm:
            mood = "alarm"
        elif t - self.react[0] < REACT_S:
            mood = self.react[1]
        else:
            mood = {3: "look", 7: "blink"}.get(int(t) % 10, "calm")
        eyes, mouth = FACES[mood]
        return ["    .-------.    ", "  .'         '.  ", " /             \\ ", f"|    {eyes}    |", "|               |",
                f"|    {mouth}    |", " \\             / ", "  '.         .'  ", "    '-------'    "]

    def draw_home(self, t, w, room):
        waiting = self.alarms()
        face = self.face(t, bool(waiting))
        tall = 12 if room >= 14 else 9              # three rows of tiles
        pad = (tall - len(face)) // 2
        face = [""] * pad + face + [""] * tall
        right = self.banner(waiting, w - FACE_W, tall) if waiting else self.tiles(w - FACE_W, tall // 3)
        body = [Text("")]
        for left, line in zip(face, right):
            body.append(Text(set_cell_size(f" {left}", FACE_W), "bold red" if waiting else AMBER, no_wrap=True) + line)
        body += [Text("")] * (room - len(body) - 1) + [self.status_line()]
        keys = "Esc acknowledge  Enter details" if waiting else "Arrows move  Enter open  m menu  q quit"
        return "windrf-fud", body, keys

    def tiles(self, w, tall):
        tw = max((w - 2) // 2, 8)
        live = {c: sum(d.hit.cat == c for d in self.eng.store.dets.values()) for c in CATS}
        lines = [Text(no_wrap=True) for _ in range(tall * 3)]
        for i, (cat, tag) in enumerate(TILES):
            n = live[cat] if cat else None
            hot = any(d.hit.cat == cat and d.hit.active and not d.acked for d in self.eng.store.dets.values())
            style = (RED if hot else PICK) if i == self.sel else "bold red" if hot else DIM if n == 0 else AMBER
            inside = [f" {tag}", (">" if n is None else str(n)).rjust(tw - 3) + " "]
            if tall == 3:
                inside = [f" {tag}" + inside[1][len(tag) + 1:]]
            box = ["+" + "-" * (tw - 2) + "+", *(f"|{x:{tw - 2}}|" for x in inside), "+" + "-" * (tw - 2) + "+"]
            for k, text in enumerate(box):
                lines[i // 2 * tall + k].append(text, style).append(" ")
        return lines

    def banner(self, waiting, w, tall):
        d = waiting[0]
        word = "FOLLOWED" if d.following else "HACKER" if d.hit.cat == "hackdev" else "ATTACK"
        more = f"and {len(waiting) - 1} more" if len(waiting) > 1 else ""
        text = ["", " ".join(word), "", d.hit.label, self.mask(d.hit.name), f"{d.hit.rssi} dBm", more]
        text = (text + [""] * tall)[:tall - 1] + ["Esc ack   Enter details"]
        return [Text(set_cell_size(set_cell_size(x, w - 1).rstrip().center(w - 1), w - 1), RED, no_wrap=True) for x in text]

    def status_line(self):
        e = self.eng
        if e.errors:
            return Text(f" {e.errors[-1]}", "red", no_wrap=True)
        if self.pack_only:
            return Text(f" heard by the {self.backpack['board']}", DIM, no_wrap=True)
        if e.hello is None:
            return Text(" waiting for the sensor", AMBER, no_wrap=True)
        n5 = sum(a.ch > 14 for a in e.networks)
        weak = sum(a.a in WEAK_AUTH for a in e.networks)
        five = f" + {n5} (5G)" if n5 else ""
        rec = "   REC" if self.recording else ""
        return Text(f" scan #{e.scans}   nets {len(e.networks) - n5}{five}   weak {weak}   BLE {len(e.ble_seen)}{rec}", DIM, no_wrap=True)

    def draw_list(self, t, w, room):
        rows = [self.back_row(w)]
        for d, n in self.found():
            h = d.hit
            name = "FOLLOWING YOU" if d.following else self.mask(h.name)
            rows.append(row(w, [("!" if d.alarm else " ", 1), (f"{h.label} x{n}" if n > 1 else h.label, 13), (name or "", None),
                                (str(h.rssi), -4), (h.conf, 1), (ago(t - d.first), -4), (ago(t - d.last), -4)],
                            "bold red" if d.alarm else STYLE[h.cat]))
        head = row(w, [("", 1), ("what", 13), ("name", None), ("dBm", -4), ("C", 1), ("for", -4), ("ago", -4)], DIM)
        out = [head] + self.window(rows, room - 1)
        if len(rows) == 1:
            out += [Text(""), Text(" nothing here right now", DIM)]
        return TITLE.get(self.about, "AROUND NOW"), out, "Enter open  a ack  i ignore  Esc back"

    def draw_detail(self, t, w, room):
        d = self.about
        h = d.hit
        red = "bold red" if d.alarm else AMBER
        facts = [("What", h.label), ("Heard on", HEARD[h.src]),
                 ("Confidence", CONF[h.conf]), ("Address", self.mask(h.key, "id")),
                 ("Signal", f"{h.rssi} dBm, best {d.best}"), ("First heard", f"{ago(t - d.first)} ago"),
                 ("Last heard", f"{ago(t - d.last)} ago"), ("Reports", str(d.hits))]
        if d.pack:
            facts.insert(6, ("Backpack", f"{d.pack_rssi} dBm, {ago(t - d.pack)} ago" + (", the sensor did not" if h.via and not self.pack_only else "")))
        if h.label == MAYBE:
            facts.insert(1, ("Note", "or an iPhone. Only the ESP32-C5 can tell"))
        if d.hops:
            facts.insert(4, ("Followed", f"through {d.hops} address change{'s' * (d.hops > 1)}, by signal"))
        if d.following:
            facts.append(("Warning", "still here after you moved"))
        if len(d.spots) > 1:
            facts.append(("Places", f"{len(d.spots)}, over {meters(*d.spots[0][1:], *d.spots[-1][1:]) / 1000:.1f} km"))
        if d.acked:
            facts.append(("Alarm", "acknowledged"))
        body = [Text(f" {self.mask(h.name) or h.label}", "bold " + red.removeprefix("bold "), no_wrap=True), Text("")]
        body += [row(w, [("", 0), (k, 12), (v, None)], AMBER) for k, v in facts]
        body = body[:room - 2] + [Text("")] * (room - 1 - len(body[:room - 2]))
        acts = self.actions()
        self.sel = min(self.sel, len(acts) - 1)
        bar = Text(" ", no_wrap=True)
        for i, a in enumerate(acts):
            bar.append(f"[ {a} ]", PICK if i == self.sel else AMBER).append(" ")
        return TITLE[h.cat], body + [bar], "Left/Right choose  Enter do it  Esc back"

    def draw_find(self, t, w, room):
        d = self.about
        seen = self.eng.ble_seen.get(bytes.fromhex(d.hit.key))
        if seen and t - seen[0] <= LOST_S and (self.hunt is None or seen[0] != self.hunt[2]):
            at, rssi = seen[0], seen[1]
            if self.hunt is None:
                self.hunt = [rssi, rssi, at]
            else:
                self.hunt[0], self.hunt[2] = (self.hunt[0] * 2 + rssi) / 3, at
        body = [Text(f" {self.mask(d.hit.name) or d.hit.label}", "bold " + AMBER, no_wrap=True), Text("")]
        if self.hunt is None or t - self.hunt[2] > LOST_S:
            body += [Text(" signal lost" if self.hunt else " listening...", AMBER), Text(""),
                     Text(" Not heard for a while. Keep moving." if self.hunt else " Waiting for its next signal.", DIM)]
        else:
            now, base, _ = self.hunt
            word = next(x for limit, x in WORDS if now >= limit)
            style = "bold red" if now >= -55 else AMBER if now >= -70 else "green"
            bar = max(w - 4, 1)
            fill = min(max(round((now + 100) * bar / 70), 0), bar)
            diff = round(now - base)
            trend, color = ("HOTTER", "bold red") if diff >= 3 else ("COLDER", "green") if diff <= -3 else ("steady", DIM)
            body += [Text(f" {now:.0f} dBm   {word}", style), Text(""),
                     Text(" [").append("#" * fill, style).append(" " * (bar - fill) + "]"), Text(""),
                     Text(f" {trend}", color).append(f"   {diff:+d} dB since the start", DIM), Text("")]
            body.append(Text(" It changes address. Lost it? Wait 2 minutes." if d.hit.cat == "tracker"
                             else " Walk, stop, watch the trend.", DIM))
        return "FIND", body, "Enter start the trend again  Esc back"

    def draw_menu(self, t, w, room):
        e, rec = self.eng, self.recording
        names = {"back": "< Home", "log": f"Around now ({len(e.store.listing())})",
                 "attacks": f"Attack watch ({e.attacks.deauth + e.attacks.disassoc} frames heard)", "history": "History",
                 "record": "Record: " + ("off" if not rec else f"on, {rec['bytes'] / 1e6:.1f} MB"),
                 "ignored": "Ignored devices", "wipe": "Delete history", "nets": f"Networks ({len(e.networks)})",
                 "ble": f"Bluetooth ({len(e.ble_seen)})", "channels": f"Channels ({len(e.channels)})",
                 "backpack": "Backpack: " + ("none" if not self.backpack else self.backpack["board"] if self.backpack["connected"] else "not connected"),
                 "guard": "Guard: " + (f"my network, channel {self.radio(9)}" if self.radio(9, "0") != "0" else "off, sweeping"),
                 "scan": "Scan: " + ("ask networks to answer (transmits)" if self.radio(8, "passive") == "active" else "listen only"),
                 "places": "Places: " + ("kept, from the GPS" if self.places_on else "not kept"), "band": f"5 GHz Wi-Fi: {'off' if self.radio(6, '2') == '2' else 'on'}", "about": "About", "quit": "Quit"}
        rows = [row(w, [(" " + names[m], None)], AMBER) for m in self.menu()]
        return "MENU", self.window(rows, room), "Enter open or change  Esc back"

    def draw_about(self, t, w, room):
        e = self.eng
        lines = [f"windrf-fud {__version__}", "Find Unwelcome Devices. A clue, not proof.", ""]
        if e.hello:
            lines.append(f"Sensor: esp32-c5-companion {e.hello[1]}, up {ago(int(self.radio(0, '0')))}")
            lines.append(f"{self.radio(3)} records dropped, {int(self.radio(1, '0')) // 1024} KB free")
        lines += ["", "From FUD-Firmware and FUD-Boy, GPL-3.0.", "Thanks: SquachWatch-CYD"]
        rows = [self.back_row(w)] + [row(w, [(" " + x, None)], DIM) for x in lines]
        return "ABOUT", self.window(rows, room), "Esc back"

    def draw_table(self, t, w, room):
        title = {"nets": "NETWORKS", "ble": "BLUETOOTH", "channels": "CHANNELS", "history": "HISTORY"}[self.screen]
        head, rows = getattr(self, f"table_{self.screen}")(t, w)
        return title, [head] + self.window([self.back_row(w)] + rows, room - 1), "Up/Down move  Left/Right page  Esc back"

    # ------------------------------------------------------------ attacks, history and the ignore list

    def who(self, address):
        if address == "deadbeefdead":
            return "DE:AD:BE:EF:DE:AD (Pwnagotchi)"
        return "everyone" if address == "f" * 12 else self.mask(bytes.fromhex(address).hex(":"), "id")

    def network(self, name):
        return self.mask(bytes.fromhex(name).hex(":") if re.fullmatch("[0-9a-f]{12}", name) else clean(name.encode()), "net")

    def draw_attacks(self, t, w, room):
        rows = self.attack_rows()
        cols = [self.back_row(w)]
        for e in rows:
            top = max(e["networks"], key=e["networks"].get, default="")
            what = "Pwnagotchi" if e["pwnagotchi"] else "ATTACK" if e["alarm"] else "a few"
            cols.append(row(w, [("!" if e["alarm"] else " ", 1), (time.strftime("%m-%d %H:%M", time.localtime(e["first"])), 11), (what, 10),
                                (str(e["deauth"] + e["disassoc"]), -6), ("YOURS" if e["mine"] else "", 5), (self.network(top) if top else "", None)],
                            "bold red" if e["alarm"] else AMBER))
        a = self.eng.attacks
        guard = self.radio(9, "0")
        head = [Text(f" deauth {a.deauth}   disassoc {a.disassoc}   " + (f"mostly on channel {guard}" if guard != "0" else "sweeping"), DIM, no_wrap=True),
                row(w, [("", 1), ("when", 11), ("what", 10), ("frames", -6), ("", 5), ("network", None)], DIM)]
        out = head + self.window(cols, max(room - 2, 1))
        if not rows:
            out += [Text(""), Text(" none heard yet. A few are normal, when a device leaves Wi-Fi", DIM)]
        return "ATTACK WATCH", out, "Enter open  Esc back"

    def draw_attack(self, t, w, room):
        e = self.stack[-1][1] = next((x for x in self.attack_rows() if x["first"] == self.about["first"]), self.about)

        def most(counts, show=str):
            names = sorted(counts, key=lambda k: -counts[k])
            return ", ".join(show(k) for k in names[:2]) + (f" and {len(names) - 2} more" if len(names) > 2 else "") or "not heard"
        facts = [("When", time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(e["first"])) + f", for {ago(e['last'] - e['first'])}"),
                 ("Judged", "an attack" if e["alarm"] else "too few to call an attack"),
                 ("Frames", f"{e['deauth']} deauth, {e['disassoc']} disassoc"), ("Channel", most(e["channels"])),
                 ("Network", most(e["networks"], self.network) + (" (YOURS)" if e["mine"] else "")),
                 ("Sender", most(e["senders"], self.who)), ("Aimed at", most(e["targets"], self.who)),
                 ("Reason", most(e["reasons"], lambda r: f"{r} {REASONS.get(r, '')}".strip())),
                 ("Signal", f"best {e['best']} dBm" if e["best"] is not None else "not heard")]
        if e["pwnagotchi"]:
            facts.append(("Suspect", "Pwnagotchi " + self.mask(e["pwnagotchi"])))
        rows = [self.back_row(w)] + [row(w, [("", 0), (k, 9), (v, None)], AMBER) for k, v in facts]
        rows += [row(w, [(" The sender's address is easy to fake. Signal is not.", None)], DIM)]
        return "ATTACK" if e["alarm"] else "DISCONNECTS", self.window(rows, room), "Esc back"

    # ------------------------------------------------------------ the backpack

    def draw_backpack(self, t, w, room):
        s = self.ask_pack("state")
        has = s["board"] if s else {}
        self.bands = [b for b in BANDS if has.get(RADIO[b[0]], True)]
        rows = [self.back_row(w)] + [row(w, [(f" Waterfall {name}", None)], AMBER) for _, name in self.bands]
        out = self.window(rows, room) + [Text("")]
        if not self.bands:
            out.append(Text(" No RF pack on it, so no waterfalls", DIM))
        out += [Text(f" {x}", DIM) for x in (describe(s) if s else ["Start it with: bin/windrf-backpack start"])]
        return "BACKPACK", out, "Enter open  Esc back"

    def draw_waterfall(self, t, w, room):
        name = dict(BANDS)[self.fall_band]
        got = self.ask_pack("waterfall", self.fall_band, self.fall[0]["n"] if self.fall else 0)
        if got:
            self.fall = (got["rows"][::-1] + self.fall)[:ROWS]
        out = [Text(" The backpack's detection is PAUSED" + ("" if self.pack_only else ". The sensor still listens"), AMBER, no_wrap=True)]
        if not self.fall:
            return f"WATERFALL {name}", out + [Text(""), Text(" waiting for the backpack...", DIM)], "Left/Right band  Esc back"
        top = self.fall[0]
        a, z = (f"{top[k] / 1000:.0f}" for k in ("first_khz", "last_khz"))
        mid = f"{(top['first_khz'] + top['last_khz']) / 2000:.0f} MHz"
        out.append(Text(a + mid.center(max(w - len(a) - len(z), 0)) + z, DIM, no_wrap=True))
        for r in self.fall[:max(room - 2, 0)]:
            line, n = Text(no_wrap=True), len(r["levels"])
            for x in range(w):
                line.append(" ", f"on color({HEAT[r['levels'][x * n // w]]})")
            out.append(line)
        return f"WATERFALL {name}", out, "Left/Right band  Esc back"

    def table_history(self, t, w):
        out = [row(w, [("!" if r["active"] or r["following"] else " ", 1), (time.strftime("%m-%d %H:%M", time.localtime(r["first"])), 11),
                       (SHORT[r["cat"]], 3), (r["label"], 11), (self.mask(r["name"]), None), (str(r["best"]), -4),
                       (ago(r["last"] - r["first"]), -4)], STYLE[r["cat"]]) for r in self.fetch("history", n=200)[::-1]]
        return row(w, [("", 1), ("when", 11), ("", 3), ("what", 11), ("name", None), ("dBm", -4), ("for", -4)], DIM), out

    def draw_ignored(self, t, w, room):
        rows = self.fetch("ignored")
        out = self.window([self.back_row(w)] + [
            row(w, [(" " + kind, 5), (self.mask(value, "net" if kind == "ssid" else "id" if kind == "mac" else "name"), None)], AMBER)
            for kind, _, value in (r.partition(" ") for r in rows)], room)
        if not rows:
            out += [Text(""), Text(" nothing is ignored", DIM)]
        return "IGNORED", out, "Enter stop ignoring it  Esc back"

    def draw_wipe(self, t, w, room):
        rows = [self.back_row(w), row(w, [(" Delete all history, attacks too", None)], "bold red")]
        return "DELETE HISTORY", self.window(rows, room) + [Text(""), Text(" This cannot be undone. Recordings are kept.", DIM)], "Enter do it  Esc back"

    def table_nets(self, t, w):
        out = [row(w, [(self.mask(clean(a.data), "net") or "(hidden)", None), ("5" if a.ch > 14 else "2.4", -3), (str(a.ch), -3),
                       (str(a.rssi), -4), (AUTH.get(a.a, str(a.a)), 6)], "red" if a.a in WEAK_AUTH else "")
               for a in self.eng.networks]
        return row(w, [("network (red = weak or no security)", None), ("GHz", -3), ("ch", -3), ("dBm", -4), ("sec", 6)], DIM), out

    def table_ble(self, t, w):
        seen = sorted(self.eng.ble_seen.items(), key=lambda kv: -kv[1][1])
        out = [row(w, [(self.mask(mac.hex(":"), "ble"), 17), (self.mask(name), None), (str(rssi), -4), (ago(t - at), -4)],
                   "" if name else DIM) for mac, (at, rssi, name) in seen]
        return row(w, [("address", 17), ("name", None), ("dBm", -4), ("ago", -4)], DIM), out

    def table_channels(self, t, w):
        chans = sorted(self.eng.channels.items(), key=lambda c: -c[1])
        peak = max([f for _, f in chans] + [1])
        nets = [a.ch for a in self.eng.networks]
        bar = max(w - 23, 1)
        out = [row(w, [(str(ch), -3), ("5" if ch > 14 else "2.4", -3), (str(nets.count(ch) or ""), -4), (f"{f:.0f}", -8),
                       ("#" * round(bar * f / peak), None)], "color(220)" if ch > 14 else AMBER) for ch, f in chans]
        return row(w, [("ch", -3), ("GHz", -3), ("nets", -4), ("frames/s", -8), ("busiest first", None)], DIM), out
