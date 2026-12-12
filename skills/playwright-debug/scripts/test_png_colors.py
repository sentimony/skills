#!/usr/bin/env python3
"""Tests for examples/png_colors.py, using tiny PNG fixtures built in a temp directory."""

import contextlib
import io
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "examples"))
import png_colors  # noqa: E402


def chunk(kind, body):
    crc = zlib.crc32(kind + body) & 0xFFFFFFFF
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", crc)


def make_png(width, height, depth, ctype, scanlines, palette=None, trns=None, interlace=0):
    """scanlines: list of (filter_type, bytes) already filtered."""
    out = png_colors.SIGNATURE
    out += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, depth, ctype, 0, 0, interlace))
    if palette:
        out += chunk(b"PLTE", bytes(c for rgb in palette for c in rgb))
    if trns:
        out += chunk(b"tRNS", trns)
    raw = b"".join(bytes([f]) + data for f, data in scanlines)
    return out + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


class PngColorsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, name, data):
        path = Path(self.tmp.name) / name
        path.write_bytes(data)
        return str(path)

    def run_cli(self, *argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            png_colors.main(list(argv))
        return buf.getvalue()

    def test_rgb8_and_filters(self):
        # row 0 raw; row 1 uses Sub (1); row 2 Up (2) of row 1; row 3 Average (3); row 4 Paeth (4)
        r0 = bytes([255, 0, 0, 0, 255, 0])
        r1 = bytes([10, 20, 30, 1, 2, 3])
        sub1 = bytes([10, 20, 30, 1 - 10 & 255, 2 - 20 & 255, 3 - 30 & 255])
        up2 = bytes(len(r1) * [0])
        avg_target = bytes([10, 20, 30, 1, 2, 3])
        avg3 = bytes([(avg_target[0] - 10 // 2) & 255, (avg_target[1] - 20 // 2) & 255,
                      (avg_target[2] - 30 // 2) & 255,
                      (avg_target[3] - (avg_target[0] + 1) // 2) & 255,
                      (avg_target[4] - (avg_target[1] + 2) // 2) & 255,
                      (avg_target[5] - (avg_target[2] + 3) // 2) & 255])
        paeth4 = bytes(len(r1) * [0])
        data = make_png(2, 5, 8, 2, [(0, r0), (1, sub1), (2, up2), (3, avg3), (4, paeth4)])
        w, h, rows = png_colors.read_png(data)
        self.assertEqual((w, h), (2, 5))
        self.assertEqual(rows[0], [(255, 0, 0, 255), (0, 255, 0, 255)])
        for y in (1, 2, 3, 4):
            self.assertEqual(rows[y], [(10, 20, 30, 255), (1, 2, 3, 255)], y)

    def test_rgba_and_at_box_output(self):
        line = bytes([200, 100, 50, 255, 0, 0, 0, 0])
        path = self.write("a.png", make_png(2, 1, 8, 6, [(0, line)]))
        self.assertIn("#c86432 rgb(200, 100, 50)", self.run_cli(path, "--at", "0,0"))
        out = self.run_cli(path, "--at", "1,0")
        self.assertIn("alpha 0.000", out)
        out = self.run_cli(path, "--box", "0,0,1,1")
        self.assertIn("#c86432", out)

    def test_palette_with_trns_and_low_depth(self):
        # 4 pixels at 2 bits: indexes 0,1,2,1 -> 0b00_01_10_01
        data = make_png(4, 1, 2, 3, [(0, bytes([0b00011001]))],
                        palette=[(255, 0, 0), (0, 255, 0), (0, 0, 255)], trns=bytes([255, 128]))
        _, _, rows = png_colors.read_png(data)
        self.assertEqual(rows[0], [(255, 0, 0, 255), (0, 255, 0, 128),
                                   (0, 0, 255, 255), (0, 255, 0, 128)])

    def test_gray_and_16_bit(self):
        _, _, rows = png_colors.read_png(make_png(2, 1, 1, 0, [(0, bytes([0b01000000]))]))
        self.assertEqual(rows[0], [(0, 0, 0, 255), (255, 255, 255, 255)])
        sixteen = struct.pack(">HHH", 0xFFFF, 0x8000, 0x0000)
        _, _, rows = png_colors.read_png(make_png(1, 1, 16, 2, [(0, sixteen)]))
        self.assertEqual(rows[0], [(255, 128, 0, 255)])
        _, _, rows = png_colors.read_png(make_png(1, 1, 8, 4, [(0, bytes([77, 128]))]))
        self.assertEqual(rows[0][0][:3], (77, 77, 77))

    def test_top_colors_group_close_shades(self):
        line = bytes([255, 0, 0] * 6 + [250, 4, 2] * 2 + [0, 0, 255] * 2)
        _, _, rows = png_colors.read_png(make_png(10, 1, 8, 2, [(0, line)]))
        top = png_colors.top_colors(rows, top=5, tolerance=16)
        self.assertEqual(len(top), 2)
        self.assertEqual(top[0][0][:3], (255, 0, 0))
        self.assertAlmostEqual(top[0][1], 0.8)
        self.assertEqual(png_colors.top_colors(rows, tolerance=0)[1][2], 2)

    def test_cli_default_lists_colors(self):
        path = self.write("c.png", make_png(2, 1, 8, 2, [(0, bytes([1, 2, 3, 1, 2, 3]))]))
        out = self.run_cli(path)
        self.assertIn("size 2x1", out)
        self.assertIn("100.0%", out)
        self.assertIn("#010203", out)

    def test_errors(self):
        with self.assertRaises(ValueError) as cm:
            png_colors.read_png(b"\xff\xd8\xff jpeg")
        self.assertIn("sips", str(cm.exception))
        with self.assertRaises(ValueError):
            png_colors.read_png(make_png(1, 1, 8, 2, [(0, bytes([1, 2, 3]))], interlace=1))
        good = make_png(1, 1, 8, 2, [(0, bytes([1, 2, 3]))])
        # An IHDR chunk of 5 bytes (length field 5, then the type), as a damaged file would have.
        cut = good[:8] + struct.pack(">I", 5) + good[12:16] + good[16:21] + good[33:]
        with self.assertRaises(ValueError) as cm:
            png_colors.read_png(cut)
        self.assertIn("truncated PNG header", str(cm.exception))
        path = self.write("d.png", good)
        with self.assertRaises(SystemExit):
            self.run_cli(path, "--at", "5,5")
        with self.assertRaises(SystemExit):
            self.run_cli(path, "--box", "0,0,2,1")
        with self.assertRaises(SystemExit):
            self.run_cli(path, "--at", "x")


if __name__ == "__main__":
    unittest.main()
