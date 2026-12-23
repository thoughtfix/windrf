import unittest

from windrf.core.sensor import Sensor


class Port:
    def __init__(self, *lines):
        self.lines, self.sent = [x.encode() for x in lines], []

    def readline(self):
        return self.lines.pop(0) if self.lines else b""

    def write(self, data):
        self.sent.append(data.decode().strip())


class Link(unittest.TestCase):
    def open(self, *lines, backlog=False):
        s = Sensor(backlog=backlog)
        s.ser = Port(*lines)
        return s

    def test_old_records_are_skipped_unless_wanted(self):
        rows = ["$B,old\n", "$K,clear*00\n", "$B,new\n"]
        s = self.open(*rows)
        self.assertEqual(["", "", "$B,new\n"], [s.readline() for _ in rows])
        s = self.open(*rows, backlog=True)
        self.assertEqual(rows, [s.readline() for _ in rows])

    def test_settings_survive_a_restart_of_the_board(self):
        s = self.open("$H,first\n", "$H,again\n")
        for cmd in ("band 2", "guard 6", "list", "guard 11"):
            s.send(cmd)
        s.readline()
        self.assertEqual(4, len(s.ser.sent))
        s.readline()
        self.assertEqual(["band 2", "guard 11"], s.ser.sent[4:])

    def test_a_line_in_two_pieces(self):
        s = self.open("$B,ha", "lf\n", backlog=True)
        self.assertEqual(["", "$B,half\n"], [s.readline(), s.readline()])


if __name__ == "__main__":
    unittest.main()
