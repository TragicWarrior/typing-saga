#!/usr/bin/env python3
"""Three looks for the lesson screen, under real C64 rules.

Character cells, a 16-colour palette, and multicolor pixels that are
two hires pixels wide. The picture is 320x200, scaled 2x to 640x400.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PIL import Image

import glyphs
import keys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "plans", "mockups-stage1")

# Pepto palette, the usual C64 RGB values.
PAL = (
    (0x00, 0x00, 0x00), (0xFF, 0xFF, 0xFF), (0x68, 0x37, 0x2B), (0x70, 0xA4, 0xB2),
    (0x6F, 0x3D, 0x86), (0x58, 0x8D, 0x43), (0x35, 0x28, 0x79), (0xB8, 0xC7, 0x6F),
    (0x6F, 0x4F, 0x25), (0x43, 0x39, 0x00), (0x9A, 0x67, 0x59), (0x44, 0x44, 0x44),
    (0x6C, 0x6C, 0x6C), (0x9A, 0xD2, 0x84), (0x6C, 0x5E, 0xB5), (0x95, 0x95, 0x95),
)

FLAT = 137


def render(screen, color, font, d021, d022, d023):
    """One C64 frame. Multicolor cells use bit 3 of the colour byte."""
    img = Image.new("RGB", (320, 200))
    pix = img.load()
    bg = PAL[d021]
    mc1 = PAL[d022]
    mc2 = PAL[d023]
    for row in range(25):
        for col in range(40):
            off = row * 40 + col
            glyph = font[screen[off] * 8:screen[off] * 8 + 8]
            ink = color[off] & 7
            fg = PAL[ink]
            multi = color[off] & 8
            for y in range(8):
                byte = glyph[y]
                py = row * 8 + y
                if not multi:
                    for x in range(8):
                        bit = (byte >> (7 - x)) & 1
                        pix[col * 8 + x, py] = fg if bit else bg
                else:
                    for x in range(4):
                        pair = (byte >> (6 - 2 * x)) & 3
                        if pair == 0:
                            tone = bg
                        elif pair == 1:
                            tone = mc1
                        elif pair == 2:
                            tone = mc2
                        else:
                            tone = fg
                        pix[col * 8 + x * 2, py] = tone
                        pix[col * 8 + x * 2 + 1, py] = tone
    return img.resize((640, 400), Image.NEAREST)


def _write(screen, color, row, col, text, ink):
    for i, ch in enumerate(text):
        off = row * 40 + col + i
        screen[off] = glyphs.code_of(ch)
        color[off] = ink


def _lesson(screen, color, c, lines):
    ink = c["COL_TEXT"]
    for n, line in enumerate(lines):
        _write(screen, color, c["TEXT_ROW"] + n, c["TEXT_COL"], line, ink)
    # Cursor sits on the cell after the last line.
    last = lines[-1]
    off = ((c["TEXT_ROW"] + len(lines) - 1) * 40
           + c["TEXT_COL"] + len(last))
    screen[off] = glyphs.CURSOR
    color[off] = c["COL_CURSOR"]


def _flat_font(font):
    out = bytearray(font)
    out[FLAT * 8:FLAT * 8 + 8] = b"\xff" * 8
    return out


def _flatten(screen, color, built):
    """Replace the beveled key tiles with a solid finger-coloured cell."""
    for key in built["keys"]:
        for off, col in key["cells"]:
            if screen[off] >= glyphs.TILE_TOP and screen[off] <= glyphs.TILE_BR:
                screen[off] = FLAT
                color[off] = (col & 7) | 8


def _saga(screen, color):
    """A coast-road strip in the rows under the text area."""
    sky, sun, gnd, road = (glyphs.TILE_SKY, glyphs.TILE_SUN,
                           glyphs.TILE_GND, glyphs.TILE_ROAD)
    _write(screen, color, 9, 1, "COAST ROAD", 1)
    for col in range(14, 40):
        off = 9 * 40 + col
        screen[off] = sun if col == 30 else sky
        color[off] = (7 if col == 30 else 6) | 8
    for row, left, right in ((10, 8, 31), (11, 12, 27), (12, 15, 24), (13, 17, 22)):
        for col in range(40):
            off = row * 40 + col
            if left <= col <= right:
                screen[off] = road
                color[off] = 8
            else:
                screen[off] = gnd
                color[off] = 5 | 8


def main():
    os.makedirs(OUT, exist_ok=True)
    font = glyphs.font_bytes()
    stage = keys.build()
    c = stage["c"]
    _lesson(stage["screen"], stage["color"], c,
            ("the quick brown fox", "jumps over the lazy"))
    render(stage["screen"], stage["color"], font, 0, 15, 11).save(
        os.path.join(OUT, "A.png"))

    paper = keys.build(over={
        "COL_PINKY": 7,
        "COL_RING": 1,
        "COL_MIDDLE": 5,
        "COL_INDEX": 3,
        "COL_THUMB": 4,
        "COL_TITLE": 7,
        "COL_STATUS": 1,
        "COL_HINT": 1,
        "COL_TEXT": 1,
        "COL_CURSOR": 7,
        "COL_STAGE": 3,
        "COL_RULE": 3,
    })
    _flatten(paper["screen"], paper["color"], paper)
    _lesson(paper["screen"], paper["color"], paper["c"],
            ("aaa sss ddd fff", "jjj kkk lll ;;;"))
    render(paper["screen"], paper["color"], _flat_font(font), 6, 14, 0).save(
        os.path.join(OUT, "B.png"))

    dusk = keys.build()
    _lesson(dusk["screen"], dusk["color"], dusk["c"],
            ("mile 12   the coast road",))
    _saga(dusk["screen"], dusk["color"])
    render(dusk["screen"], dusk["color"], font, 6, 14, 11).save(
        os.path.join(OUT, "C.png"))
    print("wrote %s" % OUT)


if __name__ == "__main__":
    main()
