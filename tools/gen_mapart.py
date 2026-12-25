#!/usr/bin/env python3
"""Zone map art for Typing Saga.

Multicolor character mode. A map cell is 4x8 MC pixels:
'.' = $D021, 'k' = $D022, 'w' = $D023, 'c' = colour RAM 0-7 with bit 3 set.
Text cells are hires. A set bit is the ink and a clear bit is $D021.
The frame is black. The zone name and the status line are white on
every map: the raster IRQ holds $D021 black on those two rows, and
this preview does the same. The map is 19x11 metatiles of 2x2 cells.

    python3 tools/gen_mapart.py --png
"""

import math
import os
import random
import sys

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import glyphs  # noqa: E402  our own hires font

PAL = (
    (0x00, 0x00, 0x00), (0xFF, 0xFF, 0xFF), (0x68, 0x37, 0x2B), (0x70, 0xA4, 0xB2),
    (0x6F, 0x3D, 0x86), (0x58, 0x8D, 0x43), (0x35, 0x28, 0x79), (0xB8, 0xC7, 0x6F),
    (0x6F, 0x4F, 0x25), (0x43, 0x39, 0x00), (0x9A, 0x67, 0x59), (0x44, 0x44, 0x44),
    (0x6C, 0x6C, 0x6C), (0x9A, 0xD2, 0x84), (0x6C, 0x5E, 0xB5), (0x95, 0x95, 0x95),
)
BLACK, WHITE, RED, CYAN, PURPLE, GREEN, BLUE, YELLOW = range(8)
LGREEN, LRED = 13, 10

MT_W, MT_H = 8, 16          # metatile in MC pixels
GRID_W, GRID_H = 19, 11     # metatiles in the map window
MAP_X, MAP_Y = 1, 1         # map window origin in cells


# ---------------------------------------------------------------- helpers

def blank(fill="."):
    """An empty 8x16 metatile."""
    return [[fill] * MT_W for _ in range(MT_H)]


def from_rows(rows):
    """Metatile from 16 strings of 8 symbols."""
    assert len(rows) == MT_H, rows
    for r in rows:
        assert len(r) == MT_W, r
    return [list(r) for r in rows]


def outline(mt, body="c", ink="k"):
    """Black edge around every body pixel (4-neighbour), inside the tile."""
    out = [row[:] for row in mt]
    for y in range(MT_H):
        for x in range(MT_W):
            if mt[y][x] != ".":
                continue
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if 0 <= nx < MT_W and 0 <= ny < MT_H and mt[ny][nx] in body:
                    out[y][x] = ink
                    break
    return out


# ---------------------------------------------------------------- road

# Road band: body columns 2..5 (vertical) and rows 4..11 (horizontal).
def road(n, e, s, w):
    """Road metatile joined on the given sides. Outline drawn on the fly."""
    mt = blank()
    for y in range(4, 12):
        for x in range(2, 6):
            mt[y][x] = "c"
    if n:
        for y in range(0, 4):
            for x in range(2, 6):
                mt[y][x] = "c"
    if s:
        for y in range(12, 16):
            for x in range(2, 6):
                mt[y][x] = "c"
    if w:
        for y in range(4, 12):
            for x in range(0, 2):
                mt[y][x] = "c"
    if e:
        for y in range(4, 12):
            for x in range(6, 8):
                mt[y][x] = "c"
    mt = outline(mt)
    # Round the outer corners of a bend: cut the outline pixel there.
    if not n and not w:
        mt[3][1] = "."
    if not n and not e:
        mt[3][6] = "."
    if not s and not w:
        mt[12][1] = "."
    if not s and not e:
        mt[12][6] = "."
    # A couple of light pebbles on the surface.
    for (x, y) in ((3, 6), (4, 9)):
        if mt[y][x] == "c":
            mt[y][x] = "w"
    return mt


# ---------------------------------------------------------------- panels

DIGITS = {
    "1": ["010", "110", "010", "010", "010", "010", "111"],
    "2": ["111", "001", "001", "111", "100", "100", "111"],
    "3": ["111", "001", "001", "011", "001", "001", "111"],
    "4": ["101", "101", "101", "111", "001", "001", "001"],
    "5": ["111", "100", "100", "111", "001", "001", "111"],
    "6": ["111", "100", "100", "111", "101", "101", "111"],
    "7": ["111", "001", "001", "010", "010", "010", "010"],
    "8": ["111", "101", "101", "111", "101", "101", "111"],
    "9": ["111", "101", "101", "111", "001", "001", "111"],
}

ICONS = {
    # Meteor: a ball with a tail, for the game stop.
    "G": ["00100", "00100", "11111", "01110", "01110", "11011", "10001"],
    # Start: a little flag.
    "S": ["1110", "1111", "1110", "1000", "1000", "1000", "1000"],
}


def panel(mark):
    """A 2x2-cell stop panel: rounded black frame, body fill, white mark."""
    rows = [
        "........",
        ".kkkkkk.",
        "kcccccck",
        "kcccccck",
        "kcccccck",
        "kcccccck",
        "kcccccck",
        "kcccccck",
        "kcccccck",
        "kcccccck",
        "kcccccck",
        "kcccccck",
        "kcccccck",
        "kcccccck",
        ".kkkkkk.",
        "........",
    ]
    mt = from_rows(rows)
    bitmap = DIGITS.get(mark) or ICONS[mark]
    # Mark is up to 5x7, centred in the 6-wide inside, rows 4..10.
    x0 = 1 + (6 - len(bitmap[0])) // 2
    for dy, line in enumerate(bitmap):
        for dx, bit in enumerate(line):
            if bit == "1":
                mt[4 + dy][x0 + dx] = "w"
    # Highlight along the top-left inside edge.
    mt[2][1] = "w"
    mt[3][1] = "w"
    mt[2][2] = "w"
    return mt


# ---------------------------------------------------------------- scenery

def bush():
    """Round bush: one lobe, white highlight, closed right edge."""
    rows = [
        "........",
        "........",
        "...kk...",
        "..kwck..",
        ".kwccck.",
        ".kccccck",
        "kwcccccc",
        "kccccccc",
        "kccccccc",
        "kccccccc",
        ".kccccck",
        ".kccccck",
        "..kkkkk.",
        "........",
        "........",
        "........",
    ]
    mt = from_rows(rows)
    # Close the right edge so neighbouring bushes read as a row of lobes.
    for y in range(6, 10):
        mt[y][7] = "k"
    return mt


def tree():
    """Round canopy over a short black trunk."""
    return from_rows([
        "..kkkk..",
        ".kwccck.",
        "kwccccck",
        "kcccccck",
        "kcwcccck",
        "kcccccck",
        "kcccccck",
        ".kcccck.",
        "..kkkk..",
        "...kk...",
        "...kk...",
        "...kk...",
        "..kkkk..",
        "........",
        "........",
        "........",
    ])


def pine():
    """A conifer: stacked tiers and a short trunk. Ridge maps use this for B."""
    return from_rows([
        "...kk...",
        "..kwck..",
        "..kccck.",
        ".kccccck",
        "..kccck.",
        ".kccccck",
        "kcccccck",
        ".kcccck.",
        "..kccck.",
        ".kccccck",
        "..kccck.",
        "...kk...",
        "...kk...",
        "...kk...",
        "..kkkk..",
        "........",
    ])


def cactus1():
    """A barrel cactus: one lobe with a ridge, for the desert B."""
    return from_rows([
        "........",
        "...kk...",
        "..kcck..",
        "..kwck..",
        ".kkcck..",
        "kckcck..",
        "kcccck..",
        "kcccck..",
        "kckcck..",
        "kkkcck..",
        "..kcck..",
        "..kcck..",
        "..kcck..",
        "..kcck..",
        "..kkkk..",
        "........",
    ])


def cactus2():
    """A columnar cactus with two arms, for the desert T."""
    return from_rows([
        "........",
        "...kk...",
        "..kcck..",
        "..kwck..",
        "..kcck.k",
        "..kccckk",
        "..kcccck",
        ".kkcccck",
        "kckckkkk",
        "kcccck..",
        "kcccck..",
        "kckcck..",
        "kkkcck..",
        "..kcck..",
        "..kkkk..",
        "........",
    ])


def _art(text, width, height):
    """Rows of an MC picture. Every row is the same width."""
    rows = [r for r in text.split("\n") if r != ""]
    if len(rows) != height:
        raise SystemExit("art height %d" % len(rows))
    out = []
    for r in rows:
        if len(r) != width:
            raise SystemExit("art width %d in %s" % (len(r), r))
        out.append(list(r))
    return out


def _groups(grid, ch):
    """4-connected groups of one layout letter."""
    seen = set()
    groups = []
    for gy in range(GRID_H):
        for gx in range(GRID_W):
            if grid[gy][gx] != ch or (gx, gy) in seen:
                continue
            stack = [(gx, gy)]
            seen.add((gx, gy))
            cells = []
            while stack:
                x, y = stack.pop()
                cells.append((x, y))
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = x + dx, y + dy
                    if (0 <= nx < GRID_W and 0 <= ny < GRID_H
                            and grid[ny][nx] == ch and (nx, ny) not in seen):
                        seen.add((nx, ny))
                        stack.append((nx, ny))
            groups.append(cells)
    return groups


# White stone ($D023), black outline, black dither on the lower
# right, moss (c) in the cell's own colour. One stone, or a big
# stone beside a smaller one. A repeated shape shares glyphs.
_BOULDER = {
    ((0, 0),): _art("""
........
........
........
........
........
..kkkk..
.kwwwwk.
kwwwwwwk
kwcwwwkk
kccwwkwk
kwwwkwkk
kwwkwkwk
.kkkkkk.
........
........
........
""", 8, 16),
    ((0, 0), (1, 0)): _art("""
................
................
................
................
................
..kkkk..........
.kwwwwk.........
kwwwwwwk..kk....
kwcwwwkk.kwwk...
kccwwkwk.kcwk...
kwwwkwkkkwwwkk..
kwwkwkwkkwkwkk..
.kkkkkk..kkkk...
................
................
................
""", 16, 16),
}


def boulder_tiles(cells):
    """One stone, or a big stone beside a small one.

    The picture is split back across the group's own cells. A long
    oval is not a shape we draw.
    """
    if len(cells) > 2:
        raise SystemExit("boulder is %d metatiles" % len(cells))
    minx = min(p[0] for p in cells)
    miny = min(p[1] for p in cells)
    shape = tuple(sorted((x - minx, y - miny) for x, y in cells))
    art = _BOULDER.get(shape)
    if art is None:
        raise SystemExit("no boulder for shape %s" % (shape,))
    tiles = {}
    for (gx, gy) in cells:
        ox = (gx - minx) * MT_W
        oy = (gy - miny) * MT_H
        tiles[(gx, gy)] = [art[oy + y][ox:ox + MT_W] for y in range(MT_H)]
    return tiles


def flowers():
    """A few red flowers with white centres."""
    return from_rows([
        "........",
        "........",
        ".c......",
        "cwc.....",
        ".c...c..",
        ".k..cwc.",
        ".k...c..",
        ".....k..",
        "........",
        "..c.....",
        ".cwc....",
        "..c...c.",
        "..k..cwc",
        "......c.",
        "......k.",
        "........",
    ])


def tuft(seed):
    """Plain ground with one or two grass tufts."""
    mt = blank()
    rnd = random.Random(seed)
    for _ in range(rnd.choice((1, 1, 2))):
        x = rnd.randrange(1, 6)
        y = rnd.randrange(2, 13)
        mt[y][x] = "c"
        mt[y][x + 1] = "c"
        mt[y - 1][x] = "c"
    return mt


def big_hill():
    """2x2-metatile hill (16x32 MC px): round top, white shine, dark base."""
    w, h = 16, 32
    px = [["."] * w for _ in range(h)]
    cx, top = 7.5, 3
    for y in range(h):
        for x in range(w):
            # Rounded dome that widens to the full width at the base.
            t = (y - top) / (h - top - 2)
            if y < top or y > h - 3:
                continue
            half = 7.8 * math.sqrt(max(0.0, min(1.0, t * 1.6)))
            if abs(x - cx) <= half:
                px[y][x] = "c"
    # Outline.
    out = [row[:] for row in px]
    for y in range(h):
        for x in range(w):
            if px[y][x] != ".":
                continue
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if 0 <= nx < w and 0 <= ny < h and px[ny][nx] == "c":
                    out[y][x] = "k"
                    break
    # Shine: a short curved streak on the upper left.
    for (x, y) in ((5, 7), (4, 8), (4, 9), (3, 10), (3, 11), (6, 6)):
        if out[y][x] == "c":
            out[y][x] = "w"
    # Two dark bands of texture.
    for (x, y) in ((9, 14), (10, 14), (11, 15), (7, 21), (8, 21), (12, 22), (4, 25), (5, 25)):
        if out[y][x] == "c":
            out[y][x] = "k"
    return _split4(out)


def fort():
    """2x2-metatile fort. Two towers, a wall, and a gate arch.

    Top padding is two rows. The base wall is repeated so the fort
    fills more of the block than the first reference drawing.
    """
    rows = [
        "k.k.k......k.k.k",
        "kkkkk......kkkkk",
        "kcccck....kcccck",
        "kwccck....kwccck",
        "kckcck....kckcck",
        "kcccckkkkkkcccck",
        "kcccccccccccccck",
        "kwccckccckcccck.",
        "kckkkkkkkkkkkkck",
        "kcccckcccckcccck",
        "kcckcccckkccckck",
        "kccccccckkccccck",
        "kkkkkkkkkkkkkkkk",
        "kcckccckkkkcccck",
        "kcccckkkkkkkccck",
        "kckcckkkkkkkckck",
        "kccccckkkkkcccck",
        "kccckckkkkkcckck",
        "kckccckkkkkcccck",
        "kcccckkkkkkkccck",
        "kccckkkkkkkkkcck",
        "kkkkkkkkkkkkkkkk",
    ]
    rows = [r.ljust(16, ".") for r in rows]
    # Four extra courses of wall, then a short footing.
    rows.append("kcccckkkkkkkccck")
    rows.append("kccckkkkkkkkkcck")
    rows.append("kkkkkkkkkkkkkkkk")
    rows.append("kkkkkkkkkkkkkkkk")
    px = [list(r) for r in rows]
    px = [["."] * 16 for _ in range(2)] + px
    px = px[:32]
    while len(px) < 32:
        px.append(["."] * 16)
    return _split4(px)


def _outline_block(px):
    """Black edge around every body pixel of a 16x32 picture."""
    h = len(px)
    w = len(px[0])
    out = [row[:] for row in px]
    for y in range(h):
        for x in range(w):
            if px[y][x] != ".":
                continue
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if 0 <= nx < w and 0 <= ny < h and px[ny][nx] in "cw":
                    out[y][x] = "k"
                    break
    return out


def peak():
    """2x2 snowy peak. Body is the cell colour, snow is $D023."""
    w, h = 16, 32
    px = [["."] * w for _ in range(h)]
    for y in range(4, 30):
        t = (y - 4) / 25.0
        half = 1.2 + t * 6.6
        for x in range(w):
            if abs(x - 7.5) <= half:
                px[y][x] = "c"
    for y in range(4, 14):
        for x in range(w):
            if px[y][x] == "c" and y < 9 + (x % 3):
                px[y][x] = "w"
    return _split4(_outline_block(px))


def dune():
    """2x2-metatile dune: a broad, low mound, white crest, dark ripples.

    The desert maps use this for H. The body is the cell colour, so the
    dune sits in the sand's own palette instead of the hill's green.
    """
    w, h = 16, 32
    px = [["."] * w for _ in range(h)]
    top = 12
    span = h - top - 2
    for y in range(top, h - 2):
        t = (y - top) / float(span)
        half = 1.5 + t * 6.3
        for x in range(w):
            if abs(x - 7.5) <= half:
                px[y][x] = "c"
    # Crest: the top rows of the body are the white sand edge.
    for y in range(top, top + 3):
        for x in range(w):
            if px[y][x] == "c":
                px[y][x] = "w"
    # Wind ripples on the lower flank.
    for (x, y) in ((9, 20), (10, 20), (7, 24), (8, 24), (9, 24),
                   (11, 27), (4, 28), (5, 28)):
        if px[y][x] == "c":
            px[y][x] = "k"
    return _split4(_outline_block(px))


def tower():
    """2x2 stone gatehouse, the same block as the meadow fort.

    Crenellations, a window, and a door down to the footing.
    Ridge maps use this for X. Repeated courses share glyphs.
    """
    px = _art("""
kk..kk..kk..kk..
kk..kk..kk..kk..
kkkkkkkkkkkkkkkk
kwccccccccccccck
kwccccccccccccck
kwccccwwwwccccck
kwcccckkkkccccck
kwcccckkkkccccck
kwcccckkkkccccck
kwcccckkkkccccck
kwccccccccccccck
kwkkkkkkkkkkkkck
kwccccccccccccck
kwccccccccccccck
kwccccccccccccck
kwccccccccccccck
kwkkkkkkkkkkkkck
kwccccccccccccck
kwccccccccccccck
kwccccwwwwccccck
kwcccckkkkccccck
kwcccckkkkccccck
kwcccckkkkccccck
kwcccckkkkccccck
kwcccckkkkccccck
kwcccckkkkccccck
kwcccckkkkccccck
kwcccckkkkccccck
kwcccckkkkccccck
kwcccckkkkccccck
kkkkkkkkkkkkkkkk
kkkkkkkkkkkkkkkk
""", 16, 32)
    return _split4(px)


def cave():
    """1 metatile: a rock mound with a black opening (the tunnel)."""
    return from_rows([
        "........",
        "..kkkk..",
        ".kwccck.",
        "kwcccwck",
        "kcwccccc",
        "kcckkccc",
        "kckkkkck",
        "ckkkkkkc",
        "ckkkkkkc",
        "ckkkkkkc",
        "ckkkkkkc",
        "ckkkkkkc",
        "kkkkkkkk",
        "........",
        "........",
        "........",
    ])


def _pond(mask):
    """One ellipse over these cells. Rounded shore, wave dashes."""
    tiles = {}
    inside = set()
    for (gx, gy) in mask:
        for y in range(MT_H):
            for x in range(MT_W):
                inside.add((gx * MT_W + x, gy * MT_H + y))
    xs = [p[0] for p in inside]
    ys = [p[1] for p in inside]
    cx = (min(xs) + max(xs)) / 2.0
    cy = (min(ys) + max(ys)) / 2.0
    # A slightly larger ellipse and a smaller wobble. The old radii
    # clipped the rightmost column and left a notch in the shore.
    rx = (max(xs) - min(xs)) / 2.0 - 0.15
    ry = (max(ys) - min(ys)) / 2.0 - 0.35
    if rx < 1.0:
        rx = 1.0
    if ry < 1.0:
        ry = 1.0
    body = set()
    for (x, y) in inside:
        a = math.atan2((y - cy) / ry, (x - cx) / rx)
        r = 1.0 + 0.03 * math.sin(3 * a) + 0.02 * math.cos(5 * a)
        if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= r * r * 0.98:
            body.add((x, y))
    for (gx, gy) in mask:
        mt = blank()
        for y in range(MT_H):
            for x in range(MT_W):
                X, Y = gx * MT_W + x, gy * MT_H + y
                if (X, Y) in body:
                    mt[y][x] = "c"
                else:
                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        if (X + dx, Y + dy) in body:
                            mt[y][x] = "k"
                            break
        # Waves: short white dashes on a diagonal lattice.
        for y in range(MT_H):
            for x in range(MT_W):
                X, Y = gx * MT_W + x, gy * MT_H + y
                if (Y % 6 == 2 and (X + Y // 6 * 3) % 8 in (0, 1)) and mt[y][x] == "c":
                    if all((X + dx, Y) in body for dx in (-1, 2)):
                        mt[y][x] = "w"
        tiles[(gx, gy)] = mt
    return tiles


def _stream(cells, mask):
    """A two-pixel channel. Banks are the outline. A side that touches
    more water stays open so the tiles join.
    """
    tiles = {}
    for (gx, gy) in cells:
        up = (gx, gy - 1) in mask
        down = (gx, gy + 1) in mask
        left = (gx - 1, gy) in mask
        right = (gx + 1, gy) in mask
        mt = blank()
        # Vertical run. A spring (no water above) starts a few rows down.
        if up or down or not (left or right):
            y0 = 0 if up else 4
            y1 = MT_H if down else 12
            for y in range(y0, y1):
                mt[y][2] = "c"
                mt[y][3] = "c"
                mt[y][4] = "c"
        if not up:
            for y in range(2, 6):
                for x in range(2, 6):
                    mt[y][x] = "c"
        if left or right:
            x0 = 0 if left else 3
            x1 = MT_W if right else 5
            for y in range(6, 10):
                for x in range(x0, x1):
                    mt[y][x] = "c"
        # Same glint on every straight piece, so those tiles share glyphs.
        if up and down and mt[8][3] == "c":
            mt[8][3] = "w"
        tiles[(gx, gy)] = outline(mt)
    return tiles


def _join_mouths(tiles, stream, fat):
    """Open the pond shore where a stream runs into it."""
    for (gx, gy) in stream:
        src = tiles[(gx, gy)]
        for dx, dy in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            nxt = (gx + dx, gy + dy)
            if nxt not in fat:
                continue
            dst = tiles[nxt]
            if dy == 1:
                # Dig through the shore. The ellipse starts below the
                # tile edge, so a one-row mouth would leave a gap.
                for x in range(MT_W):
                    if src[MT_H - 1][x] != "c":
                        continue
                    for y in range(MT_H):
                        if dst[y][x] == "c":
                            break
                        dst[y][x] = "c"
            elif dy == -1:
                for x in range(MT_W):
                    if src[0][x] == "c":
                        dst[MT_H - 1][x] = "c"
                        if dst[MT_H - 2][x] == "k":
                            dst[MT_H - 2][x] = "c"
            elif dx == 1:
                for y in range(MT_H):
                    if src[y][MT_W - 1] == "c":
                        dst[y][0] = "c"
                        if dst[y][1] == "k":
                            dst[y][1] = "c"
            else:
                for y in range(MT_H):
                    if src[y][0] == "c":
                        dst[y][MT_W - 1] = "c"
                        if dst[y][MT_W - 2] == "k":
                            dst[y][MT_W - 2] = "c"


def water_tiles(mask):
    """Fat water (any cell of a 2x2 pond) keeps the ellipse.

    A thinner run is a stream. Folding the stream into the ellipse
    would stretch the lake into a sausage.
    """
    if not mask:
        return {}
    fat = set()
    for (gx, gy) in mask:
        for ox, oy in ((0, 0), (-1, 0), (0, -1), (-1, -1)):
            block = (
                (gx + ox, gy + oy),
                (gx + ox + 1, gy + oy),
                (gx + ox, gy + oy + 1),
                (gx + ox + 1, gy + oy + 1),
            )
            if all(c in mask for c in block):
                fat.add((gx, gy))
                break
    if not fat:
        return _pond(mask)
    tiles = _pond(fat)
    stream = set(mask) - fat
    if stream:
        tiles.update(_stream(stream, mask))
        _join_mouths(tiles, stream, fat)
    return tiles


def _split4(px):
    """Split a 16x32 picture into four 8x16 metatiles (TL, TR, BL, BR)."""
    tl = [row[0:8] for row in px[0:16]]
    tr = [row[8:16] for row in px[0:16]]
    bl = [row[0:8] for row in px[16:32]]
    br = [row[8:16] for row in px[16:32]]
    return tl, tr, bl, br


# ---------------------------------------------------------------- layout

LAYOUT = [
    # 19 metatiles wide. See LEGEND.
    "BBB.T,.TT...HH.TTBB",
    "B.S==1===2..HH.,T.B",
    "T,=..,...=.,..BB...",
    "B.U.WWWW.=.T......T",
    "...WWWWWW3====G.HH.",
    ",.FWWWWWW,..T.=.HH.",
    "B..WWWWW..F...=..F.",
    "BB..4=========+.BBT",
    "T.,.=.TT.,..F.....B",
    "..F.5=====XX.HH.,.B",
    "BBBB.,F...XX.HH.BBB",
]

LEGEND = {
    ".": "ground", ",": "tuft", "B": "bush", "T": "tree", "F": "flowers",
    "H": "hill", "W": "water", "=": "road", "+": "road", "X": "fort",
    "U": "cave", "S": "start", "G": "game",
}

ROADLIKE = set("=+123456789SGUX")

# Cell colours (colour RAM, 0-7) per thing for zone 1.
CELL = {
    "ground": GREEN, "tuft": GREEN, "bush": GREEN, "tree": GREEN,
    "flowers": RED, "hill": GREEN, "water": BLUE, "road": YELLOW,
    "fort": RED, "cave": PURPLE, "panel": RED, "start": RED, "game": PURPLE,
    "passed": BLUE,
}


def _need(colours, key):
    if key not in colours:
        raise SystemExit("map is missing col %s" % key)
    return colours[key]


def build(layout, colours, style):
    """Return (pixels 160x200 of symbols, cell colours 40x25).

    style meadow uses bush, tree, hill, and fort.
    style ridge uses pine, boulder groups, peak, and tower for the same letters.
    style desert uses the two cacti, the dune, and tower for the same letters.
    Panels are baked in their open colours. Progress only rewrites colour RAM.
    """
    W, H = 160, 200
    px = [["."] * W for _ in range(H)]
    ground = _need(colours, "ground")
    ccol = [[ground] * 40 for _ in range(25)]
    grid = [list(r) for r in layout]
    if len(grid) != GRID_H or any(len(r) != GRID_W for r in grid):
        raise SystemExit("layout is not %dx%d" % (GRID_W, GRID_H))
    rocks = {}
    if style == "ridge":
        small = {"B": pine, "F": flowers}
        big = {"H": peak(), "X": tower()}
        for group in _groups(grid, "T"):
            rocks.update(boulder_tiles(group))
    elif style == "desert":
        small = {"B": cactus1, "T": cactus2, "F": flowers}
        big = {"H": dune(), "X": tower()}
    elif style == "meadow":
        small = {"B": bush, "T": tree, "F": flowers}
        big = {"H": big_hill(), "X": fort()}
    else:
        raise SystemExit("unknown style %s" % style)

    def stamp(gx, gy, mt, col):
        ox = (MAP_X * 4) + gx * MT_W
        oy = (MAP_Y * 8) + gy * MT_H
        for y in range(MT_H):
            for x in range(MT_W):
                px[oy + y][ox + x] = mt[y][x]
        cx = MAP_X + gx * 2
        cy = MAP_Y + gy * 2
        for dy in range(2):
            for dx in range(2):
                ccol[cy + dy][cx + dx] = col

    def at(gx, gy):
        if 0 <= gx < GRID_W and 0 <= gy < GRID_H:
            return grid[gy][gx]
        return " "

    water = {(x, y) for y in range(GRID_H) for x in range(GRID_W) if grid[y][x] == "W"}
    wt = water_tiles(water) if water else {}
    done = set()
    for gy in range(GRID_H):
        for gx in range(GRID_W):
            ch = grid[gy][gx]
            if (gx, gy) in done:
                continue
            if ch == ".":
                stamp(gx, gy, blank(), ground)
            elif ch == ",":
                stamp(gx, gy, tuft(gx * 31 + gy), _need(colours, "tuft"))
            elif ch == "T" and style == "ridge":
                stamp(gx, gy, rocks[(gx, gy)], _need(colours, "tree"))
            elif ch in small:
                key = {"B": "bush", "T": "tree", "F": "flowers"}[ch]
                stamp(gx, gy, small[ch](), _need(colours, key))
            elif ch == "W":
                stamp(gx, gy, wt[(gx, gy)], _need(colours, "water"))
            elif ch in "=+":
                n = at(gx, gy - 1) in ROADLIKE
                s = at(gx, gy + 1) in ROADLIKE
                w = at(gx - 1, gy) in ROADLIKE
                e = at(gx + 1, gy) in ROADLIKE
                stamp(gx, gy, road(n, e, s, w), _need(colours, "road"))
            elif ch in "123456789":
                stamp(gx, gy, panel(ch), _need(colours, "panel"))
            elif ch == "G":
                stamp(gx, gy, panel("G"), _need(colours, "game"))
            elif ch == "S":
                stamp(gx, gy, panel("S"), _need(colours, "start"))
            elif ch == "U":
                stamp(gx, gy, cave(), _need(colours, "cave"))
            elif ch in "HX":
                parts = big[ch]
                key = "hill" if ch == "H" else "fort"
                col = _need(colours, key)
                for i, (dx, dy) in enumerate(((0, 0), (1, 0), (0, 1), (1, 1))):
                    if gx + dx >= GRID_W or gy + dy >= GRID_H:
                        raise SystemExit("%s at %d,%d falls off the map" % (ch, gx, gy))
                    if grid[gy + dy][gx + dx] != ch:
                        raise SystemExit("%s at %d,%d is not a 2x2" % (ch, gx, gy))
                    stamp(gx + dx, gy + dy, parts[i], col)
                    done.add((gx + dx, gy + dy))
            else:
                raise SystemExit("bad metatile %r" % ch)
    return px, ccol


# ---------------------------------------------------------------- sprite

TRAVELLER = [
    # 12 MC pixels wide, 21 rows. a = $D025 black, b = $D026 skin, s = own.
    # Facing right: cap with a brim, one eye, a pack on the back.
    [
        "............",
        "............",
        "....aaaa....",
        "...assssa...",
        "..assssssa..",
        "..aaaaaaaaa.",
        "..abbbbba...",
        "..abbbabba..",
        "..abbbbbba..",
        "...abbbba...",
        "..aaassaa...",
        ".aassssssa..",
        ".asassssba..",
        ".asasssba...",
        ".aaassssa...",
        "...assssa...",
        "...aaaaaa...",
        "...asa.asa..",
        "...asa.asa..",
        "..aaaa.aaaa.",
        "............",
    ],
    [
        "............",
        "............",
        "....aaaa....",
        "...assssa...",
        "..assssssa..",
        "..aaaaaaaaa.",
        "..abbbbba...",
        "..abbbabba..",
        "..abbbbbba..",
        "...abbbba...",
        "..aaassaa...",
        ".aassssssa..",
        ".asassssba..",
        ".asasssba...",
        ".aaassssa...",
        "...assssa...",
        "...aaaaaa...",
        "..asa..asa..",
        ".asa....asa.",
        ".aaa....aaa.",
        "............",
    ],
]

# Rabbit hop. CC0, ScratchIO, https://opengameart.org/content/animated-wild-animals
# (traced by hand, not scaled). Frames in hop order: crouch, push, air, land.
# Body is multicolor (a = $D025 light red, b = $D026 white, s = own orange);
# the hires line is drawn in front of the body at the same x and y.
RABBIT_BODY = [
    [
        "............",
        "............",
        "............",
        "............",
        "............",
        "............",
        ".......a....",
        ".......aa...",
        "....sssss...",
        "...ssssss...",
        "..sssssss...",
        "..bsssssss..",
        ".bbsssssss..",
        ".sssssssss..",
        ".sssssssss..",
        ".ssssssss...",
        ".sssss.ss...",
        ".ssss..ss...",
        "..sss..ss...",
        "..ss....s...",
        "............",
    ],
    [
        "............",
        ".......a....",
        ".......a....",
        "........a...",
        ".......sss..",
        ".......ssss.",
        "......sssss.",
        "...sssssss..",
        "..ssssssss..",
        ".bbsssssss..",
        ".ssssssss...",
        ".ssssssss...",
        "..sssssss...",
        "..sss..sss..",
        ".ssss...ss..",
        "..sss...ss..",
        "..ss....ss..",
        "...ss...ss..",
        "...ss...ss..",
        "...ss....s..",
        "............",
    ],
    [
        "............",
        ".......a....",
        ".......a....",
        "........a...",
        ".......sss..",
        "....sssssss.",
        "...ssssssss.",
        "..sssssssss.",
        ".bbsssssss..",
        ".sssssssss..",
        ".sssssssss..",
        ".ssssssss...",
        ".ssss.sss...",
        ".sss...sss..",
        ".sss....ss..",
        ".ss......ss.",
        ".ss......ss.",
        ".ss......ss.",
        ".ss......ss.",
        ".s.......s..",
        "............",
    ],
    [
        "............",
        "......a.....",
        "......a.....",
        "......a.....",
        ".......ass..",
        ".......ssss.",
        "......sssss.",
        "......sssss.",
        ".....sssss..",
        "....ssssss..",
        "...sssssss..",
        "..ssssssss..",
        "..bssssss...",
        ".bbssssss...",
        ".ssssssss...",
        ".sssss.ss...",
        ".ssss..ss...",
        ".ssss..ss...",
        "..sss..ss...",
        "..sss...s...",
        "............",
    ],
]

RABBIT_LINE = [
    [
        "........................",
        "........................",
        "........................",
        "........................",
        "........................",
        ".............####.......",
        ".............#..###.....",
        ".......#######....#.....",
        ".....###..........#.....",
        "...###........##..#.....",
        "...####.......##..###...",
        ".######.............#...",
        ".##..##.............#...",
        ".######.............#...",
        ".#..................#...",
        ".#................###...",
        ".#..........##....#.....",
        ".#........####....#.....",
        ".###......#..#....#.....",
        "...########..######.....",
        "........................",
    ],
    [
        ".............####.......",
        ".............#..#.......",
        ".............#..###.....",
        ".............###..###...",
        ".............#......###.",
        "...........###..##....#.",
        ".....#######....##....#.",
        "...###..............###.",
        ".######.............#...",
        ".##..##.............#...",
        ".######...........###...",
        ".#................#.....",
        ".###..............###...",
        ".###......####......#...",
        ".#........#..###....#...",
        ".###......#....#....#...",
        "...#....###....#....#...",
        "...###....#....#....#...",
        ".....#....#....#....#...",
        ".....######....######...",
        "........................",
    ],
    [
        ".............####.......",
        ".............#..#.......",
        ".............#..###.....",
        ".............###..###...",
        ".......#######......###.",
        ".....###........##....#.",
        "...###..........##....#.",
        ".######...............#.",
        ".##..##.............###.",
        ".######.............#...",
        ".#..................#...",
        ".#................###...",
        ".#........##......###...",
        ".#......######......#...",
        ".#......#....###....###.",
        ".#....###......###....#.",
        ".#....#..........#....#.",
        ".#....#..........#....#.",
        ".#....#..........#....#.",
        ".######..........######.",
        "........................",
    ],
    [
        "...........####.........",
        "...........#..#.........",
        "...........#..#.........",
        "...........#..#######...",
        "...........###......###.",
        "...........###........#.",
        "...........#..##......#.",
        ".........###..##......#.",
        ".......###..........###.",
        ".....###............#...",
        "...###..............#...",
        "...####.............#...",
        ".######...........###...",
        ".##..##...........#.....",
        ".######...........#.....",
        ".#..........##....#.....",
        ".#........####....#.....",
        ".#........#..#....#.....",
        ".###......#..#....#.....",
        "...########..######.....",
        "........................",
    ],
]


# ---------------------------------------------------------------- text bars

def text_cells(screen_txt):
    """Hires reverse text: dict (col,row) -> glyph code."""
    return screen_txt


def render(px, ccol, regs, texts, sprite=None, sprite_pos=None, scale=2):
    font = glyphs.font_bytes()
    bg, k, w = PAL[regs["d021"]], PAL[regs["d022"]], PAL[regs["d023"]]
    img = Image.new("RGB", (320, 200))
    p = img.load()
    for cy in range(25):
        for cx in range(40):
            if (cx, cy) in texts:
                code, ink = texts[(cx, cy)]
                block = _text_bytes(font, code)
                paper = PAL[0] if cy in (0, 24) else bg
                for y in range(8):
                    byte = block[y]
                    for x in range(8):
                        on = byte & (0x80 >> x)
                        p[cx * 8 + x, cy * 8 + y] = PAL[ink] if on else paper
                continue
            # Own colour is the low 3 bits, the same as the VIC.
            # Palette entries 8-15 are not a multicolor ink.
            own = PAL[ccol[cy][cx] & 7]
            for y in range(8):
                for x in range(4):
                    s = px[cy * 8 + y][cx * 4 + x]
                    col = {".": bg, "k": k, "w": w, "c": own}[s]
                    p[cx * 8 + x * 2, cy * 8 + y] = col
                    p[cx * 8 + x * 2 + 1, cy * 8 + y] = col
    if sprite is not None:
        sx, sy = sprite_pos
        cols = {"a": PAL[regs["d025"]], "b": PAL[regs["d026"]], "s": PAL[regs["spr"]]}
        for y, row in enumerate(sprite):
            for x, s in enumerate(row):
                if s != ".":
                    for d in (0, 1):
                        X, Y = sx + x * 2 + d, sy + y
                        if 0 <= X < 320 and 0 <= Y < 200:
                            p[X, Y] = cols[s]
    return img.resize((320 * scale, 200 * scale), Image.NEAREST)


def bars(name, status, ink=WHITE):
    """Black frame. The zone name and the status line are white."""
    t = {}
    for cx in range(40):
        t[(cx, 0)] = (32, BLACK)
        t[(cx, 23)] = (32, BLACK)
        t[(cx, 24)] = (32, BLACK)
    for cy in range(25):
        t[(0, cy)] = (32, BLACK)
        t[(39, cy)] = (32, BLACK)
    x0 = (40 - len(name)) // 2
    for i, ch in enumerate(name):
        if ch == " ":
            continue
        t[(x0 + i, 0)] = (glyphs.code_of(ch), ink)
    for i, ch in enumerate(status):
        if ch == " ":
            continue
        if ch == "*":
            code = glyphs.STAR
        elif ch == "o":
            code = glyphs.STAR_EMPTY
        else:
            code = glyphs.code_of(ch)
        t[(2 + i, 24)] = (code, ink)
    return t


# Hollow star. Set bits are the white outline. Clear bits are the
# background, the same way the other map letters are drawn.
HOLLOW_STAR = bytes((
    0b00011000,
    0b00100100,
    0b01011010,
    0b10000001,
    0b01011010,
    0b00100100,
    0b00011000,
    0b00000000,
))

TEXT_CODES = (
    [glyphs.STAR, glyphs.STAR_EMPTY, 32, 45, 46, 61]
    + list(range(48, 58))
    + list(range(65, 91))
)


def _text_bytes(font, code):
    """Hires glyph. A set bit is the ink. Space is a solid black bar."""
    if code == glyphs.STAR_EMPTY:
        return HOLLOW_STAR
    if code == 32:
        return bytes([0xFF] * 8)
    raw = font[code * 8:code * 8 + 8]
    return raw


def encode(px, ccol, texts):
    """Screen, colour RAM, 2 KB charset, total slots, multicolor count.

    Text glyphs keep fixed screen codes so the 6502 can draw the status
    bar without knowing which multicolor patterns were allocated.
    Fails when the zone needs more than 256 characters.
    """
    font = glyphs.font_bytes()
    charset = bytearray(2048)
    reserved = set(TEXT_CODES)
    for code in TEXT_CODES:
        charset[code * 8:code * 8 + 8] = _text_bytes(font, code)
    free = [i for i in range(256) if i not in reserved]
    pats = {}
    screen = [32] * 1000
    color = [0] * 1000
    used = 0
    pair = {".": 0, "k": 1, "w": 2, "c": 3}
    for cy in range(25):
        for cx in range(40):
            off = cy * 40 + cx
            if (cx, cy) in texts:
                code, ink = texts[(cx, cy)]
                if code not in reserved:
                    raise SystemExit("text code %d is not in the map charset" % code)
                screen[off] = code
                color[off] = ink & 7
                continue
            packed = []
            for y in range(8):
                bits = 0
                for x in range(4):
                    bits = (bits << 2) | pair[px[cy * 8 + y][cx * 4 + x]]
                packed.append(bits)
            pat = tuple(packed)
            if pat not in pats:
                if used >= len(free):
                    raise SystemExit("zone needs more than 256 characters")
                code = free[used]
                used += 1
                pats[pat] = code
                charset[code * 8:code * 8 + 8] = bytes(pat)
            screen[off] = pats[pat]
            color[off] = (ccol[cy][cx] & 7) | 8
    total = used + len(reserved)
    if total > 256:
        raise SystemExit("zone needs %d characters" % total)
    return screen, color, bytes(charset), total, used


def render_packed(screen, color, charset, regs, sprite=None, sprite_pos=None, scale=2):
    """PNG from the bytes the VIC will see, including the hollow star."""
    bg = PAL[regs["d021"]]
    kcol = PAL[regs["d022"]]
    wcol = PAL[regs["d023"]]
    img = Image.new("RGB", (320, 200))
    pix = img.load()
    for cy in range(25):
        for cx in range(40):
            off = cy * 40 + cx
            code = screen[off]
            ink = color[off] & 15
            block = charset[code * 8:code * 8 + 8]
            if ink & 8:
                # Bit 3 selects multicolor. The ink is only 0-7.
                own = PAL[ink & 7]
                for y in range(8):
                    byte = block[y]
                    for x in range(4):
                        bits = (byte >> (6 - 2 * x)) & 3
                        col = (bg, kcol, wcol, own)[bits]
                        pix[cx * 8 + x * 2, cy * 8 + y] = col
                        pix[cx * 8 + x * 2 + 1, cy * 8 + y] = col
            else:
                ink_c = PAL[ink & 7]
                # Rows 0 and 24 are the title and the status line. The
                # IRQ holds $D021 black there, so clear bits are black.
                paper = PAL[0] if cy in (0, 24) else bg
                for y in range(8):
                    byte = block[y]
                    for x in range(8):
                        on = byte & (0x80 >> x)
                        pix[cx * 8 + x, cy * 8 + y] = ink_c if on else paper
    if sprite is not None:
        sx, sy = sprite_pos
        cols = {"a": PAL[regs["d025"]], "b": PAL[regs["d026"]], "s": PAL[regs["spr"]]}
        for y, row in enumerate(sprite):
            for x, s in enumerate(row):
                if s != ".":
                    for d in (0, 1):
                        X, Y = sx + x * 2 + d, sy + y
                        if 0 <= X < 320 and 0 <= Y < 200:
                            pix[X, Y] = cols[s]
    return img.resize((320 * scale, 200 * scale), Image.NEAREST)


def save_png(path, layout, colours, style, name, regs, status="START"):
    """One reference-style picture with the traveller on the start panel."""
    px, ccol = build(layout, colours, style)
    texts = bars(name, status)
    screen, color, charset, _total, _mc = encode(px, ccol, texts)
    gx, gy = 0, 0
    for gy, row in enumerate(layout):
        if "S" in row:
            gx = row.index("S")
            break
    sx = (MAP_X * 4 + gx * MT_W) * 2 + 2
    sy = (MAP_Y * 8 + gy * MT_H) - 10
    img = render_packed(
        screen, color, charset, regs, TRAVELLER[0], (sx, sy))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.save(path)


def main():
    """Write build/shots/zoneN-art.png for every zone."""
    import gen_map
    shot_dir = os.path.join(ROOT, "build", "shots")
    os.makedirs(shot_dir, exist_ok=True)
    for zone, fname in ((1, "zone1-art.png"), (2, "zone2-art.png"),
                        (3, "zone3-art.png")):
        path = os.path.join(ROOT, "maps", "zone%d.txt" % zone)
        built = gen_map.build(path)
        regs = {
            "d021": built["bg"], "d022": built["mc1"], "d023": built["mc2"],
            "d025": 0, "d026": 10, "spr": 14,
        }
        out = os.path.join(shot_dir, fname)
        save_png(
            out, built["rows"], built["colours"], built["style"],
            built["name"], regs, "START")
        print("%s characters %d (%d multicolor + %d text)" % (
            fname, built["chars"], built["mc"], built["text"]))
        print(out)


if __name__ == "__main__":
    main()
