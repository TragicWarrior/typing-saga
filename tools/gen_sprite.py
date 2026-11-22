#!/usr/bin/env python3
"""Write the 64-byte hires sprite for the mouse pointer."""

import os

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


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "wb") as fh:
        fh.write(pack(ROWS))


if __name__ == "__main__":
    main()
