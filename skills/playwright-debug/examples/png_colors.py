#!/usr/bin/env python3
"""Read colors from a PNG screenshot with the Python standard library only.

A copy-and-edit helper, not a Playwright script: a model cannot name an exact hex
from how an image looks, so print the number. No Pillow: the PNG is decoded with
zlib and struct (all color types, bit depths 1-16, palette and tRNS; interlaced
PNG is refused). For JPEG and other formats convert first on macOS:
  sips -s format png in.jpg --out /tmp/in.png

Usage:
  python png_colors.py shot.png                 # most frequent colors, grouped
  python png_colors.py shot.png --at 120,48     # color at a pixel (image pixels)
  python png_colors.py shot.png --box 10,10,40,20   # mean color of x,y,w,h
  python png_colors.py shot.png --top 12 --tolerance 24

The decoder is pure Python, so a full-size Retina screenshot takes tens of seconds: crop
it first (for example `sips -c <h> <w> in.png --out /tmp/crop.png`) when only a region matters.

The color distance and the box mean ignore alpha (they work on the RGB values only), so a
semi-transparent edge reads as its plain color.

If the page can be opened, getComputedStyle of the element is more exact than a
screenshot pixel; use this for an image of an app you cannot open.
"""

import argparse
import struct
import sys
import zlib
from collections import Counter

SIGNATURE = b"\x89PNG\r\n\x1a\n"
CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}


def read_png(data):
    """Return (width, height, rows) where rows[y][x] is an (r, g, b, a) tuple of 0-255."""
    if not data.startswith(SIGNATURE):
        raise ValueError("not a PNG; on macOS convert first: sips -s format png in --out out.png")
    pos, idat, palette, trns, header = 8, [], None, None, None
    while pos + 8 <= len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + length]
        if len(chunk) != length:
            raise ValueError("truncated PNG chunk")
        if kind == b"IHDR":
            if len(chunk) != 13:
                raise ValueError("damaged PNG header")
            header = struct.unpack(">IIBBBBB", chunk)
        elif kind == b"PLTE":
            palette = [tuple(chunk[i:i + 3]) for i in range(0, len(chunk) - 2, 3)]
        elif kind == b"tRNS":
            trns = chunk
        elif kind == b"IDAT":
            idat.append(chunk)
        elif kind == b"IEND":
            break
        pos += 12 + length
    if header is None or not idat:
        raise ValueError("PNG has no IHDR or IDAT")
    width, height, depth, ctype, _comp, _filt, interlace = header
    if interlace:
        raise ValueError("interlaced PNG is not supported; re-export it without interlacing")
    if ctype not in CHANNELS or depth not in (1, 2, 4, 8, 16):
        raise ValueError("unsupported color type %d or bit depth %d" % (ctype, depth))
    if ctype == 3 and palette is None:
        raise ValueError("palette PNG without PLTE")
    channels = CHANNELS[ctype]
    bits = channels * depth
    stride = (width * bits + 7) // 8
    bpp = max(1, bits // 8)
    raw = zlib.decompress(b"".join(idat))
    if len(raw) < height * (stride + 1):
        raise ValueError("PNG pixel data is too short")
    rows, prev = [], bytearray(stride)
    for y in range(height):
        base = y * (stride + 1)
        kind = raw[base]
        line = bytearray(raw[base + 1:base + 1 + stride])
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if kind == 1:
                line[i] = (line[i] + a) & 255
            elif kind == 2:
                line[i] = (line[i] + b) & 255
            elif kind == 3:
                line[i] = (line[i] + (a + b) // 2) & 255
            elif kind == 4:
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                pred = a if pa <= pb and pa <= pc else b if pb <= pc else c
                line[i] = (line[i] + pred) & 255
            elif kind != 0:
                raise ValueError("bad PNG filter type %d" % kind)
        prev = line
        rows.append(convert_row(line, width, depth, ctype, palette, trns))
    return width, height, rows


def samples(line, width, channels, depth):
    """Return raw sample values, one per channel, in pixel order."""
    count = width * channels
    if depth == 8:
        return list(line[:count])
    if depth == 16:
        return [line[2 * i] << 8 | line[2 * i + 1] for i in range(count)]
    per = 8 // depth
    mask = (1 << depth) - 1
    return [(line[i // per] >> (8 - depth * (i % per + 1))) & mask for i in range(count)]


def convert_row(line, width, depth, ctype, palette, trns):
    channels = CHANNELS[ctype]
    values = samples(line, width, channels, depth)
    top = (1 << depth) - 1
    scale = (lambda v: v >> 8) if depth == 16 else (lambda v: v * 255 // top)
    key = None
    if trns and ctype == 0 and len(trns) >= 2:
        key = (trns[0] << 8 | trns[1],)
    elif trns and ctype == 2 and len(trns) >= 6:
        key = struct.unpack(">HHH", trns[:6])
    row = []
    for x in range(width):
        px = values[x * channels:(x + 1) * channels]
        if ctype == 3:
            if px[0] >= len(palette):
                raise ValueError("palette index out of range")
            r, g, b = palette[px[0]]
            a = trns[px[0]] if trns and px[0] < len(trns) else 255
        elif ctype == 0:
            r = g = b = scale(px[0])
            a = 0 if key == (px[0],) else 255
        elif ctype == 4:
            r = g = b = scale(px[0])
            a = scale(px[1])
        elif ctype == 2:
            r, g, b = (scale(v) for v in px)
            a = 0 if key == tuple(px) else 255
        else:
            r, g, b, a = (scale(v) for v in px)
        row.append((r, g, b, a))
    return row


def hex_of(rgb):
    return "#%02x%02x%02x" % tuple(rgb[:3])


def describe(rgba):
    text = "%s rgb(%d, %d, %d)" % (hex_of(rgba), rgba[0], rgba[1], rgba[2])
    if rgba[3] != 255:
        text += " alpha %.3f" % (rgba[3] / 255)
    return text


def distance(p, q):
    return max(abs(p[0] - q[0]), abs(p[1] - q[1]), abs(p[2] - q[2]))


def top_colors(rows, top=8, tolerance=16):
    """Group close colors (largest channel difference <= tolerance) around the commonest one.

    Fully transparent pixels are skipped. Returns [(representative, share, pixels)].
    """
    counts = Counter(px for row in rows for px in row if px[3] > 0)
    total = sum(counts.values())
    groups = []
    for color, n in counts.most_common():
        for g in groups:
            if distance(g[0], color) <= tolerance:
                g[1] += n
                break
        else:
            groups.append([color, n])
    groups.sort(key=lambda g: -g[1])
    return [(g[0], g[1] / total, g[1]) for g in groups[:top]] if total else []


def box_mean(rows, x, y, w, h):
    if w < 1 or h < 1 or x < 0 or y < 0 or y + h > len(rows) or x + w > len(rows[0]):
        raise ValueError("box %d,%d,%d,%d is outside the image" % (x, y, w, h))
    pixels = [px for row in rows[y:y + h] for px in row[x:x + w]]
    n = len(pixels)
    return tuple(int(round(sum(px[i] for px in pixels) / n)) for i in range(4))


def parse_ints(text, count, name):
    try:
        values = [int(v) for v in text.split(",")]
    except ValueError:
        values = []
    if len(values) != count:
        raise SystemExit("%s needs %d comma-separated integers" % (name, count))
    return values


def main(argv=None):
    ap = argparse.ArgumentParser(description="Read colors from a PNG (standard library only)")
    ap.add_argument("image")
    ap.add_argument("--at", help="x,y in image pixels")
    ap.add_argument("--box", help="x,y,w,h in image pixels: mean color")
    ap.add_argument("--top", type=int, default=8)
    ap.add_argument("--tolerance", type=int, default=16, help="grouping threshold per channel")
    args = ap.parse_args(argv)
    if args.top < 1:
        raise SystemExit("error: --top needs a positive integer")
    try:
        with open(args.image, "rb") as f:
            data = f.read()
    except OSError as err:
        raise SystemExit("error: cannot read %s: %s" % (args.image, err.strerror))
    try:
        width, height, rows = read_png(data)
    except (ValueError, zlib.error) as err:
        raise SystemExit("error: %s" % err)
    print("size %dx%d" % (width, height))
    try:
        if args.at:
            x, y = parse_ints(args.at, 2, "--at")
            if not (0 <= x < width and 0 <= y < height):
                raise ValueError("point %d,%d is outside the image" % (x, y))
            print("at %d,%d: %s" % (x, y, describe(rows[y][x])))
        if args.box:
            x, y, w, h = parse_ints(args.box, 4, "--box")
            print("box %d,%d,%d,%d mean: %s" % (x, y, w, h, describe(box_mean(rows, x, y, w, h))))
    except ValueError as err:
        raise SystemExit("error: %s" % err)
    if not args.at and not args.box:
        for color, share, n in top_colors(rows, args.top, args.tolerance):
            print("%5.1f%% %8d px  %s" % (share * 100, n, describe(color)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
