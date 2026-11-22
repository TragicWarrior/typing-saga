#!/usr/bin/env python3
"""Write src/gen/font.bin: 256 original glyphs, hires then key tiles."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import glyphs

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "src", "gen", "font.bin")


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    data = glyphs.font_bytes()
    if len(data) != 2048:
        raise SystemExit("font is %d bytes" % len(data))
    with open(OUT, "wb") as fh:
        fh.write(data)


if __name__ == "__main__":
    main()
