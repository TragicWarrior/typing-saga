#!/usr/bin/env python3
"""Write the hires pointer and the multicolor traveller frames."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import gen_mapart

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "src", "gen", "sprite.bin")

# 21 rows of 24 pixels. '#' is the pointer, hotspot at the top left.
ROWS = (
    "##......................",
    "#.#.....................",
    "#..#....................",
    "#...#...................",
    "#....#..................",
    "#.....#.................",
    "#......#................",
    "#.......#...............",
    "#........#..............",
    "#.........#.............",
    "#......#####............",
    "#...#..#................",
    "#..#...#................",
    "#.#....#................",
    "##.....#................",
    "#......#................",
    ".......#................",
    "........#...............",
    "........................",
    "........................",
    "........................",
)


def pack(rows):
    """Three bytes per row, high bit on the left. Pad to 64."""
    data = bytearray()
    for row in rows:
        if len(row) != 24:
            raise SystemExit("sprite row width")
        for chunk in (row[0:8], row[8:16], row[16:24]):
            byte = 0
            for bit in chunk:
                byte = (byte << 1) | (1 if bit == "#" else 0)
            data.append(byte)
    if len(data) != 63:
        raise SystemExit("sprite is %d bytes" % len(data))
    data.append(0)
    return data


def pack_mc(frame):
    """12 multicolor pixels, 2 bits each. '.' 00, 'a' 01, 'b' 10, 's' 11."""
    lut = {".": 0, "a": 1, "b": 2, "s": 3}
    data = bytearray()
    for row in frame:
        if len(row) != 12:
            raise SystemExit("traveller row is %d" % len(row))
        byte = 0
        n = 0
        for ch in row:
            byte = (byte << 2) | lut[ch]
            n += 1
            if n == 4:
                data.append(byte & 255)
                byte = 0
                n = 0
    if len(data) != 63:
        raise SystemExit("mc sprite is %d" % len(data))
    data.append(0)
    return data


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "wb") as fh:
        fh.write(pack(ROWS))
    trav = os.path.join(os.path.dirname(OUT), "traveller.bin")
    with open(trav, "wb") as fh:
        fh.write(pack_mc(gen_mapart.TRAVELLER[0]))
        fh.write(pack_mc(gen_mapart.TRAVELLER[1]))


if __name__ == "__main__":
    main()
