import unittest

from windrf.core.protocol import Event
from windrf.fud.classify import PWN_ADDR
from windrf.fud.engine import Engine
from .helpers import ap

AP, VICTIM, ALL = b"\x0a" * 6, b"\x0b" * 6, b"\xff" * 6


def kick(sender=AP, target=ALL, bssid=AP, reason=7, sub=12, flags=0, number=0):
    data = bytes([sub << 4, flags, 0, 0]) + target + sender + bssid + number.to_bytes(2, "little") + reason.to_bytes(2, "little")
    return Event("M", sender, 6, -55, sub, 0, data)


def visit(deauths, disassocs=0, ch=6):
    return Event("C", ch=ch, fields=[ch, 500, 100, deauths, disassocs])


def pwn_beacon():
    return Event("M", PWN_ADDR, 6, -60, 8, 0, bytes(36) + b'{"name":"rascal","pwnd_tot":3}')


class AttackWatch(unittest.TestCase):
    def setUp(self):
        self.eng = Engine()
        self.eng.store.start = -100
        self.eng.attacks.own = b"Home"
        self.eng.feed(ap(b"Home", mac=AP), 0)
        self.eng.feed(Event("N"), 0)

    def only(self):
        self.assertEqual(1, len(self.eng.attacks.list))
        return self.eng.attacks.list[0]

    def test_a_flood_is_one_entry_and_one_alarm(self):
        news = []
        for t in range(5):
            self.eng.feed(kick(), t)
            news += self.eng.feed(visit(20), t)
        e = self.only()
        self.assertEqual((100, 0, True, True), (e["deauth"], e["disassoc"], e["alarm"], e["mine"]))
        self.assertEqual(({"Home": 5}, {"f" * 12: 5}, {"7": 5}, {"6": 100}), (e["networks"], e["targets"], e["reasons"], e["channels"]))
        self.assertEqual(["deauth"], [h.label for _, h in news])
        self.assertTrue(news[0][1].active)

    def alarms(self, *visits):
        """visits: (time, frames heard whole, how many in all)"""
        self.setUp()
        out = []
        for t, frames, n in visits:
            for f in frames:
                self.eng.feed(f, t)
            out += [h for _, h in self.eng.feed(visit(n), t) if h.active]
        return len(out)

    def test_repeats_of_one_frame_are_not_a_flood(self):
        again = [kick(target=VICTIM, flags=8, number=16)] * 7
        self.assertEqual(0, self.alarms((1, [kick(target=VICTIM, number=16)] + again, 12)))
        self.assertEqual(0, self.alarms((1, again, 7), (2, again, 7)))                 # the first one was missed

    def test_unrelated_networks_do_not_add_up(self):
        frames = [[kick(bytes([n]) * 6, VICTIM, bytes([n]) * 6, number=i * 16) for i in range(6)] for n in (1, 2, 3)]
        self.assertEqual(0, self.alarms(*((i, f, 6) for i, f in enumerate(frames))))

    def test_floods_still_alarm(self):
        new = [kick(target=VICTIM, number=i * 16) for i in range(40)]
        self.assertEqual(1, self.alarms((1, new[:8], 10)))
        self.assertEqual(1, self.alarms((1, [kick(target=VICTIM)] * 8, 10)))           # one number for all, as tools do
        self.assertEqual(1, self.alarms(*((t * 8, new[t * 3:t * 3 + 3], 3) for t in range(5))))
        many = [kick(bytes([n]) * 6, ALL, bytes([n]) * 6) for n in range(1, 9)]
        self.assertEqual(1, self.alarms((1, many, 40)))                                # spread over many networks
        self.assertEqual(1, self.alarms((1, [kick(target=VICTIM, flags=8)] * 8, 40)))  # all marked as repeats

    def test_an_ordinary_goodbye_is_kept_without_alarm(self):
        self.eng.feed(kick(VICTIM, AP, reason=3), 1)
        self.assertEqual([], self.eng.feed(visit(1), 1))
        self.eng.feed(kick(VICTIM, AP, reason=8, sub=10), 2)
        self.assertEqual([], self.eng.feed(visit(0, 1), 2))
        e = self.only()
        self.assertEqual((1, 1, False), (e["deauth"], e["disassoc"], e["alarm"]))

    def test_one_frame_from_the_pwnagotchi_address_is_enough(self):
        self.eng.feed(kick(PWN_ADDR), 1)
        (_, h), = self.eng.feed(visit(1), 1)
        self.assertEqual(("deauth", "H", True), (h.label, h.conf, h.active))
        self.assertTrue(h.name.startswith("Pwnagotchi"))
        self.assertTrue(self.only()["alarm"] and self.only()["pwnagotchi"])
        self.assertEqual([], self.eng.feed(visit(0), 100))             # it does not stick
        self.eng.feed(kick(), 200)
        self.assertEqual([], self.eng.feed(visit(1), 200))

    def test_a_pwnagotchi_nearby_is_a_suspect_before_or_after(self):
        for beacon_at, kick_at in ((1, 300), (330, 300)):
            with self.subTest(beacon_at):
                self.setUp()
                steps = sorted([(beacon_at, pwn_beacon()), (kick_at, kick())], key=lambda s: s[0])
                for t, ev in steps:
                    self.eng.feed(ev, t)
                self.assertEqual("rascal", self.only()["pwnagotchi"])
        self.setUp()
        self.eng.feed(pwn_beacon(), 1)
        self.eng.feed(kick(), 2000)
        self.assertEqual("", self.only()["pwnagotchi"])

    def test_silence_starts_a_new_entry_and_memory_is_bounded(self):
        for n in range(40):
            self.eng.feed(kick(), n * 100)
            self.eng.feed(visit(1), n * 100)
        self.assertEqual(20, len(self.eng.attacks.list))
        self.assertEqual(40, len(self.eng.attacks.changed))            # the history still gets them all
        for n in range(200):
            self.eng.feed(kick(n.to_bytes(6, "big")), 4000)
        self.assertEqual(16, len(self.eng.attacks.list[-1]["senders"]))

    def test_someone_elses_network_and_odd_frames(self):
        self.eng.feed(kick(VICTIM, bssid=VICTIM, flags=0x40), 1)        # protected: the reason is noise
        e = self.only()
        self.assertEqual((False, {}, {VICTIM.hex(): 1}), (e["mine"], e["reasons"], e["networks"]))
        self.eng.feed(Event("M", AP, 6, -50, 12, 0, b"\xc0\x00"), 2)    # cut short
        self.eng.attacks.own = None
        self.eng.feed(Event("A", VICTIM, 6, -50, 3, 1, b""), 3)         # hidden network, Pi not on Wi-Fi
        self.eng.feed(kick(VICTIM, bssid=VICTIM), 4)
        self.assertFalse(self.only()["mine"])


if __name__ == "__main__":
    unittest.main()
