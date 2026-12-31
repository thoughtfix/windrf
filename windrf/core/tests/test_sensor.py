import unittest

from windrf.core import DeviceError
from windrf.core.sensor import Sensor

from .test_companion import HELLO, ok, said


class Port:
    def __init__(self, *lines):
        self.lines, self.sent, self.closed = [x.encode() for x in lines], [], False

    def readline(self):
        return self.lines.pop(0) if self.lines else b""

    def write(self, data):
        self.sent.append(data.decode().split("*")[0])

    def close(self):
        self.closed = True


class Link(unittest.TestCase):
    def open(self, *lines):
        s = Sensor()
        s.ser = Port(*lines)
        return s

    def test_a_conversation(self):
        s = self.open(*(x + "\n" for x in (HELLO, ok("PLAN"), ok("RAW"), ok("START"))),
                      said("W,7,250,AA:BB:CC:00:00:01,-61,6,2437,3,4,4,18,41")[:20], said("W,7,250,AA:BB:CC:00:00:01,-61,6,2437,3,4,4,18,41")[20:] + "\n")
        s.send("band all")
        got = [s.readline() for _ in range(9)]
        self.assertEqual(["$H", "$K", "$K", "$K", "$A"], [r[:2] for r in got if r])
        self.assertEqual(["#HELLO,1", "#PLAN,1,01,0,0,30,80,110,1", "#RAW,7,4,0", "#START"], s.ser.sent)

    def test_the_board_is_stopped_at_the_end(self):
        s = self.open()
        port = s.ser
        s.__exit__()
        self.assertEqual((["#STOP"], True), (port.sent, port.closed))

    def test_an_unplugged_board_is_an_error_people_can_read(self):
        s = self.open()
        s.ser.readline = lambda: (_ for _ in ()).throw(OSError("gone"))
        with self.assertRaisesRegex(DeviceError, "lost the sensor"):
            s.readline()


if __name__ == "__main__":
    unittest.main()
