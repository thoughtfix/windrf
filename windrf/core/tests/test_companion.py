import unittest

from windrf.core import DeviceError, node
from windrf.core.companion import Companion
from windrf.core.protocol import checksum, parse


def said(body):
    return f"@{body}*{checksum(body):02X}"


HELLO = said("H,1,aabbcc000003,0.4.1,1.0,4,0,c5,wifi24+wifi5+compat+ble+obsclock1,US,0,idle")


def ok(cmd, detail=""):
    return said(f"A,1,{cmd},ok,{detail}")


class Talk(unittest.TestCase):
    def setUp(self):
        self.c = Companion("US")

    def take(self, *lines, now=100):
        return [parse(r) for line in lines for r in self.c.take(line, now)]

    def sent(self):
        out = [b.decode().split("*")[0] for b in self.c.out]
        self.c.out.clear()
        return out

    def running(self, *cmds):
        for cmd in cmds:
            self.c.command(cmd)
        self.take(HELLO, ok("PLAN"), ok("RAW"), ok("START"))
        self.sent()

    def test_starts_listening_only_once_the_board_agreed_to(self):
        self.c.tick(0)
        self.assertEqual(["#HELLO,1"], self.sent())
        self.assertEqual(["companion", "0.4.1", "2", "", "", "c5"], self.take(HELLO)[0].fields)
        self.assertEqual(["#PLAN,1,US,0,1,30,80,110,1", "#RAW,7,4,0"], self.sent())
        self.assertEqual([["band 2"]], [e.fields for e in self.take(ok("PLAN", 1))])
        self.assertEqual([], self.sent())                       # not before it said it can only listen
        self.assertEqual([["scan passive"], ["guard off"]], [e.fields for e in self.take(ok("RAW"))])
        self.assertEqual(["#START"], self.sent())

    def test_never_transmits_unasked_with_firmware_that_cannot_only_listen(self):
        self.take(HELLO, ok("PLAN"))
        self.sent()
        with self.assertRaisesRegex(DeviceError, "cannot only listen"):
            self.take(said("A,1,RAW,err,unknown"))
        self.assertEqual([], self.sent())

    def test_older_firmware_works_if_transmitting_was_chosen_and_says_what_is_missing(self):
        self.c.command("scan active")
        self.take(HELLO, ok("PLAN"))
        self.sent()
        self.assertEqual("E", self.take(said("A,1,RAW,err,unknown"))[0].kind)
        self.assertEqual(["#START"], self.sent())
        self.take(ok("START"))
        b, = self.take(said("B,8,10,AA:BB:CC:00:00:02,1,-70,3,034d," + b"Axon".hex()))
        self.assertEqual(b"\x05\x09Axon\x03\xff\x4d\x03", b.data)

    def test_settings_become_commands_and_are_confirmed(self):
        self.running("band all")
        self.c.command("guard 36")
        self.c.command("scan active")
        self.c.command("band 5")
        self.assertEqual(["#RAW,7,4,36", "#RAW,3,4,36", "#PLAN,2,US,1,0,30,80,110,1"], self.sent())
        self.assertEqual([["guard 36"], ["scan active"]], [e.fields for e in self.take(ok("RAW"))])
        self.assertEqual([["band 5"]], [e.fields for e in self.take(ok("PLAN"))])

    def test_a_restart_brings_the_settings_back(self):
        self.running("guard 6")
        self.assertEqual([], self.take(HELLO.replace("idle", "run")))      # damaged: ignored
        self.assertEqual("H", self.take(HELLO)[0].kind)
        self.assertIn("#RAW,7,4,6", self.sent())

    def test_an_unknown_country_falls_back(self):
        self.c.country = "ZA"
        self.take(HELLO)
        self.sent()
        self.take(said("A,1,PLAN,err,country"))
        self.assertEqual(["#PLAN,2,01,0,1,30,80,110,1"], self.sent())

    def test_networks_are_told_when_new_or_changed_and_listed(self):
        self.running()
        net = lambda ch=6, auth=3, rssi=-61: said(f"W,7,250,AA:BB:CC:00:00:01,{rssi},{ch},2437,{auth},4,4,18," + b"Cafe\xff".hex())
        new, = self.take(net())
        self.assertEqual((bytes.fromhex("aabbcc000001"), 6, -61, 3, 1, b"Cafe\xff"), (new.mac, new.ch, new.rssi, new.a, new.b, new.data))
        self.assertEqual([], self.take(net(rssi=-40)))
        self.assertEqual([2], [e.b for e in self.take(net(auth=0))])
        got = [parse(r) for r in self.c.command("list", 110)]
        self.assertEqual([("A", 0), ("N", 0), ("K", 0)], [(e.kind, e.b) for e in got])
        self.assertEqual(1, got[1].a)
        self.assertEqual(["N"], [parse(r).kind for r in self.c.tick(200)])     # unheard for 90 s

    def test_raw_records(self):
        self.running()
        b, = self.take(said("R,1,5,b,AA:BB:CC:00:00:02,1,-70,6,020106"))
        self.assertEqual((b"\x02\x01\x06", -70, 1, 4), (b.data, b.rssi, b.a, b.b))
        self.assertEqual([], self.take(said("B,8,10,AA:BB:CC:00:00:02,1,-70,3,,")))      # told already
        c, = self.take(said("R,2,0,c,11,251,40,12,3,2"))
        self.assertEqual([11, 251, 42, 12, 3], c.fields)
        frame = bytes([0xC0]) + bytes(9) + b"\1\2\3\4\5\6" + bytes(10)
        m, = self.take(said("R,3,2,m,11,-40,9,26,0," + frame.hex()))
        self.assertEqual((12, 11, b"\1\2\3\4\5\6", frame), (m.a, m.ch, m.mac, m.data))

    def test_a_long_frame_is_joined_and_a_broken_one_dropped(self):
        self.running()
        frame = b"\x80" + bytes(range(1, 200))
        parts = [said(f"R,3,2,m,6,-40,9,200,{at},{frame[at:at + 80].hex()}") for at in (0, 80, 160)]
        self.assertEqual([frame], [e.data for e in self.take(*parts)])
        self.assertEqual([], self.take(parts[1], parts[2]))       # its beginning never came
        self.assertEqual([], self.take(parts[0], parts[2]))

    def test_status_reads_as_the_screens_expect(self):
        from windrf.core.protocol import STATUS, named
        self.running("guard 6", "band all")
        s, = self.take(said("S,9,61000,3,2900,40,50,7,1,60000,run"))
        got = named(STATUS, s.fields)
        self.assertEqual((61, 60000, 7, "all", "passive", 6), tuple(got[k] for k in ("uptime", "free", "lost", "band", "scan", "guard")))

    def test_nothing_from_before_we_asked_counts(self):
        self.take(HELLO)
        self.assertEqual([], self.take(said("W,7,250,AA:BB:CC:00:00:01,-61,6,2437,3,4,4,18,")))

    def test_a_fud_board_is_no_sensor(self):
        with self.assertRaisesRegex(DeviceError, "backpack"):
            self.take(said("H,1,aabbcc000003,0.80b,0.2,8,0,fud-s3,wifi24+ble,US,1,idle"))

    def test_asks_until_answered_then_stays_in_touch(self):
        for t in (0, 1, 2, 3):
            self.c.tick(t)
        self.assertEqual(2, len(self.sent()))
        self.running()
        for t in range(10, 40):
            self.c.tick(t)
        self.assertLess(29 / len([c for c in self.sent() if c == "#HELLO,1"]), node.SILENCE_S / 2)


if __name__ == "__main__":
    unittest.main()
