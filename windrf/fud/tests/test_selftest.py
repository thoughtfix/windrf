import unittest

from windrf.core.protocol import Event
from windrf.fud.engine import Engine


class SelfTest(unittest.TestCase):
    """Builds each test signal as it goes on air, and checks the rules know it."""

    @staticmethod
    def packets(nonce, uuids=(), mfg=None, svc=None, name=None):
        def ad(kind, body):
            return bytes([len(body) + 1, kind]) + body
        out = b""
        for u in uuids:
            out += ad(0x03, int(u, 16).to_bytes(2, "little"))
        for u, body in {**(svc or {}), "ffff": b"WRF" + nonce}.items():
            out += ad(0x16, int(u, 16).to_bytes(2, "little") + body)
        for c, body in (mfg or {}).items():
            out += ad(0xFF, c.to_bytes(2, "little") + body)
        return out, ad(0x09, name.encode()) if name else b""

    def test_every_style_fits_and_is_recognized(self):
        from windrf.fud.selftest import STYLES, Judge
        for style, (label, what) in STYLES.items():
            with self.subTest(style):
                adv, rsp = self.packets(b"ab", **what)
                self.assertLessEqual(len(adv), 28)       # the Pi adds 3 bytes of flags
                self.assertLessEqual(len(rsp), 31)
                j = Judge(b"ab", label)
                caught = j.feed(Event("B", b"\1" * 6, data=adv)) or j.feed(Event("B", b"\1" * 6, data=rsp))
                self.assertTrue(caught)

    def test_a_strangers_device_does_not_count(self):
        from windrf.fud.selftest import Judge
        adv, _ = self.packets(b"zz", uuids=["3081"])
        self.assertFalse(Judge(b"ab", "Flipper").feed(Event("B", b"\1" * 6, data=adv)))

    def test_a_weaker_scan_response_keeps_the_first_verdict(self):
        eng = Engine()
        adv, rsp = self.packets(b"ab", uuids=["3081"], name="Flipper Bob")
        eng.feed(Event("B", b"\1" * 6, data=adv), 1)
        eng.feed(Event("B", b"\1" * 6, data=rsp), 2)
        hit = next(iter(eng.store.dets.values())).hit
        self.assertEqual((hit.conf, hit.name), ("H", "Flipper Bob"))


if __name__ == "__main__":
    unittest.main()
