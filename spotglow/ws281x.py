"""WS2812B / WS281x signal encoding, and the drivers that send it.

The LEDs want an 800 kHz signal where a long high pulse is a 1 and a short one
is a 0. An SPI port running at 2.4 MHz makes that signal if every LED bit is
sent as three SPI bits: 110 for a 1, 100 for a 0. The data line is the SPI
port's MOSI pin (GPIO10, header pin 19 on a Raspberry Pi); the clock and chip
select pins are not connected to anything.
"""

import fcntl
import os
import struct
import sys

SPI_HZ = 2_400_000
LEAD = b"\x00"       # the line starts low, so the first pulse is clean
RESET_BYTES = 90     # 300 microseconds of low line: the LEDs latch the frame


def _build_table():
    table = []
    for value in range(256):
        word = 0
        for bit in range(7, -1, -1):
            word = (word << 3) | (0b110 if (value >> bit) & 1 else 0b100)
        table.append(word.to_bytes(3, "big"))
    return table


_TABLE = _build_table()
_REVERSE = {symbol: value for value, symbol in enumerate(_TABLE)}


def encode(data):
    """Turn LED bytes (in the strip's own colour order) into the SPI frame."""
    return LEAD + b"".join(_TABLE[b] for b in data) + bytes(RESET_BYTES)


def decode(frame):
    """The reverse of encode(): used by the simulator and the tests."""
    body = frame[len(LEAD):len(frame) - RESET_BYTES]
    return bytes(_REVERSE[body[i:i + 3]] for i in range(0, len(body), 3))


def frame_size(pixels):
    """Bytes on the wire for this many LEDs."""
    return len(LEAD) + pixels * 9 + RESET_BYTES


def spi_frame_limit():
    """The largest single SPI transfer the kernel allows (4096 unless raised
    with spidev.bufsiz on the kernel command line)."""
    try:
        with open("/sys/module/spidev/parameters/bufsiz") as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return 4096


class SpiDriver:
    """Writes frames to a Linux spidev device. Needs nothing beyond Python."""

    # ioctl numbers from <linux/spi/spidev.h>
    _WR_MODE = 0x40016B01
    _WR_BITS_PER_WORD = 0x40016B03
    _WR_MAX_SPEED_HZ = 0x40046B04

    def __init__(self, device="/dev/spidev0.0"):
        self.device = device
        self.fd = os.open(device, os.O_RDWR)
        fcntl.ioctl(self.fd, self._WR_MODE, struct.pack("B", 0))
        fcntl.ioctl(self.fd, self._WR_BITS_PER_WORD, struct.pack("B", 8))
        fcntl.ioctl(self.fd, self._WR_MAX_SPEED_HZ, struct.pack("I", SPI_HZ))

    def write(self, frame):
        os.write(self.fd, frame)

    def close(self):
        os.close(self.fd)


class SimDriver:
    """Stands in for the LEDs: remembers the last frame, and can draw the
    chain in the terminal as a row of coloured blocks."""

    def __init__(self, show=False, order="GRB", stream=None):
        self.show = show
        self.order = order
        self.stream = stream or sys.stderr
        self.frames = 0
        self.last = b""

    def pixels(self):
        """The last frame as a list of (r, g, b) tuples of 0..255."""
        data = decode(self.last) if self.last else b""
        r, g, b = (self.order.index(c) for c in "RGB")
        return [(data[i + r], data[i + g], data[i + b]) for i in range(0, len(data), 3)]

    def write(self, frame):
        self.last = frame
        self.frames += 1
        if self.show:
            # The real LEDs are far brighter than a screen at the same value,
            # so the picture is brightened (gamma 2.2) to look about right.
            blocks = "".join(
                "\x1b[48;2;%d;%d;%dm  " % tuple(round(255 * (v / 255) ** (1 / 2.2)) for v in p)
                for p in self.pixels())
            self.stream.write("\r" + blocks + "\x1b[0m")
            self.stream.flush()

    def close(self):
        if self.show:
            self.stream.write("\n")
