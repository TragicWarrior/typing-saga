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


# 21 rows of 24 pixels. '#' is the hires floppy, right edge on the
# sprite's right edge so it sits in the corner of the screen.
FLOPPY = (
    "........................",
    "......##################",
    "......#................#",
    "......#..##########....#",
    "......#..#........#....#",
    "......#..#........#....#",
    "......#..#........#....#",
    "......#..##########....#",
    "......#................#",
    "......#................#",
    "......#......####......#",
    "......#.....#....#.....#",
    "......#.....#....#.....#",
    "......#......####......#",
    "......#................#",
    "......##################",
    "......#####........#####",
    "......#####........#####",
    "......#####........#####",
    "......##################",
    "........................",
)


def write_png(rows, path):
    """White pixels on black, scaled so the shape is easy to see."""
    from PIL import Image
    scale = 8
    img = Image.new("RGB", (24 * scale, 21 * scale), (0, 0, 0))
    px = img.load()
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch != "#":
                continue
            for dy in range(scale):
                for dx in range(scale):
                    px[x * scale + dx, y * scale + dy] = (255, 255, 255)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.save(path)


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "wb") as fh:
        fh.write(pack(ROWS))
    trav = os.path.join(os.path.dirname(OUT), "traveller.bin")
    with open(trav, "wb") as fh:
        fh.write(pack_mc(gen_mapart.TRAVELLER[0]))
        fh.write(pack_mc(gen_mapart.TRAVELLER[1]))
    flop = os.path.join(os.path.dirname(OUT), "floppy.bin")
    with open(flop, "wb") as fh:
        fh.write(pack(FLOPPY))
    # Rabbit: body frames (multicolor) in slots 4-7, then the outline
    # frames (hires) in slots 8-11, all in crouch, push, air, land order.
    rab = os.path.join(os.path.dirname(OUT), "rabbit.bin")
    with open(rab, "wb") as fh:
        for frame in gen_mapart.RABBIT_BODY:
            fh.write(pack_mc(frame))
        for frame in gen_mapart.RABBIT_LINE:
            fh.write(pack(frame))
    write_png(FLOPPY, os.path.join(ROOT, "build", "shots", "floppy.png"))


if __name__ == "__main__":
    main()
