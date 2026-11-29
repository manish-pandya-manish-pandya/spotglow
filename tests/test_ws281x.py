import unittest

from spotglow import ws281x


class Ws281xTests(unittest.TestCase):
    def test_round_trip(self):
        data = bytes(range(256)) + b"\x00\xff\x10"
        self.assertEqual(ws281x.decode(ws281x.encode(data)), data)

    def test_known_symbols(self):
        body = ws281x.encode(b"\x00")[1:4]
        self.assertEqual(body, bytes([0x92, 0x49, 0x24]))
        body = ws281x.encode(b"\xff")[1:4]
        self.assertEqual(body, bytes([0xDB, 0x6D, 0xB6]))

    def test_frame_size(self):
        for n in (0, 1, 7, 100):
            self.assertEqual(ws281x.frame_size(n), len(ws281x.encode(bytes(3 * n))))

    def test_lead_and_reset(self):
        frame = ws281x.encode(b"\xff\x00\x55")
        self.assertEqual(frame[0], 0)
        self.assertEqual(frame[-90:], bytes(90))
        self.assertEqual(len(frame), 1 + 3 * 3 + 90)


if __name__ == "__main__":
    unittest.main()
