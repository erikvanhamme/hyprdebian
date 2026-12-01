#!/usr/bin/env python3
"""Writes an image for tests/test_inflate.cpp as the graphical frontend writes its images to
assets.efi: a PNG, converted with convert of png2bin.py and compressed with its compress.
test_inflate.cpp inflates it with inflate of bytes.cpp and checks every pixel.

The image is WIDTH x HEIGHT, RGBA, with the pixels of pixel below; test_inflate.cpp computes them
in the same way: keep the two the same. Some rows are one colour and some noise, so the stream has
long matches as well as literals.
"""

import argparse
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.dont_write_bytecode = True

import png2bin  # noqa: E402

WIDTH = 640
HEIGHT = 360


def pixel(x, y):
    """The R, G, B and A of the pixel at x, y."""
    if y % 90 < 30:
        return (0x07, 0x14, 0x22, 0xCC)
    noise = ((x * 2654435761) ^ (y * 40503)) & 0xFFFFFFFF
    return (x & 0xFF, y & 0xFF, (noise >> 13) & 0xFF, (x + y) & 0xFF)


def chunk(kind, body):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def png():
    """The image as an 8-bit RGBA PNG, every row with filter type 0."""
    rows = bytearray()
    for y in range(HEIGHT):
        rows.append(0)
        for x in range(WIDTH):
            rows += bytes(pixel(x, y))
    header = struct.pack(">IIBBBBB", WIDTH, HEIGHT, 8, png2bin.COLOR_TYPE_RGBA, 0, 0, 0)
    return png2bin.PNG_SIGNATURE + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="the file to write the compressed image to")
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(png2bin.compress(png2bin.convert(png())))


if __name__ == "__main__":
    main()
