#!/usr/bin/env python3
"""Map studies for Home Meadow and Top Ridge. Not shipped.

C64 multicolor character rules: a cell is 4 dots by 8 rows. Dot 0 is
the background, 1 is the shared outline ($D022, black), 2 is the other
shared colour, and 3 is that cell's colour (0-7, because bit 3 of the
colour byte selects multicolor). Hires cells are the existing font.
A hires outline sprite sits over a multicolor body for the traveller.

Two options, each drawn on both zones with one tile set. The pictures
are studies. They do not replace the map on the disk.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PIL import Image

import gen_map
import glyphs

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "plans", "mockups-map2")

# Pepto. Same values as tools/mockups.py.
PAL = (
    (0x00, 0x00, 0x00), (0xFF, 0xFF, 0xFF), (0x68, 0x37, 0x2B), (0x70, 0xA4, 0xB2),
    (0x6F, 0x3D, 0x86), (0x58, 0x8D, 0x43), (0x35, 0x28, 0x79), (0xB8, 0xC7, 0x6F),
    (0x6F, 0x4F, 0x25), (0x43, 0x39, 0x00), (0x9A, 0x67, 0x59), (0x44, 0x44, 0x44),
    (0x6C, 0x6C, 0x6C), (0x9A, 0xD2, 0x84), (0x6C, 0x5E, 0xB5), (0x95, 0x95, 0x95),
)

# Slots left if the current map tiles are replaced and the keyboard,
# the letters, the key legends, and the empty-star glyph stay.
FREE = [28, 29, 30, 31, 127, 147, 148, 149, 150, 151, 152, 153, 154,
        155, 157, 158, 159, 255]

ROAD = set(".S")
NODE = set("12345GXW")


def pack_mc(rows):
    """Eight strings of four digits. Returns eight bytes."""
    out = []
    for row in rows:
        if len(row) != 4:
            raise SystemExit("mc row %r" % row)
        byte = 0
        for ch in row:
            byte = (byte << 2) | int(ch)
        out.append(byte)
    return tuple(out)


def pack_hi(rows):
    """Eight strings of eight bits. A hires glyph."""
    out = []
    for row in rows:
        byte = 0
        for bit in row:
            byte = (byte << 1) | (1 if bit == "1" else 0)
        out.append(byte)
    return tuple(out)


def tiles_for(kind):
    """One option's bitmaps. kind is 'A' (round) or 'B' (square, striped)."""
    if kind == "A":
        road_h = ["1111", "1331", "3333", "3333", "3333", "3333", "1331", "1111"]
        road_v = ["1331"] * 8
        corner_ne = ["1331", "1331", "1333", "3333", "3333", "1331", "1111", "1111"]
        corner_nw = ["1331", "1331", "3331", "3333", "3333", "1331", "1111", "1111"]
        corner_se = ["1111", "1111", "1331", "3333", "3333", "1333", "1331", "1331"]
        corner_sw = ["1111", "1111", "1331", "3333", "3333", "3331", "1331", "1331"]
        tree = ["0110", "1331", "1331", "1331", "1331", "1331", "0110", "0110"]
        rock = ["0110", "1331", "3333", "3313", "1333", "3331", "1331", "0110"]
        panel_tl = ["0011", "0133", "0133", "0133", "0133", "0133", "0133", "0133"]
        panel_tr = ["1100", "3310", "3310", "3310", "3310", "3310", "3310", "3310"]
        panel_bl = ["0133", "0133", "0133", "0133", "0133", "0133", "0130", "0011"]
        water = ["3333", "3333", "3313", "3333", "3133", "3333", "3333", "3333"]
        water_edge = ["3333", "3333", "3313", "3333", "3133", "3333", "3311", "1111"]
        ground = ["3000", "0003", "0300", "0000", "0030", "0000", "3000", "0030"]
    else:
        road_h = ["1111", "1111", "3223", "3333", "3333", "3223", "1111", "1111"]
        road_v = ["1321"] * 8
        corner_ne = ["1321", "1321", "1323", "3323", "3333", "3223", "1111", "1111"]
        corner_nw = ["1321", "1321", "3231", "3233", "3333", "3223", "1111", "1111"]
        corner_se = ["1111", "1111", "3223", "3333", "3323", "1323", "1321", "1321"]
        corner_sw = ["1111", "1111", "3223", "3333", "3233", "3231", "1321", "1321"]
        tree = ["0130", "1331", "1331", "1331", "0330", "0110", "0110", "0110"]
        rock = ["1111", "1331", "3333", "3313", "1333", "3331", "1331", "1111"]
        panel_tl = ["1111", "1333", "1333", "1333", "1333", "1333", "1333", "1333"]
        panel_tr = ["1111", "3331", "3331", "3331", "3331", "3331", "3331", "3331"]
        panel_bl = ["1333", "1333", "1333", "1333", "1333", "1333", "1333", "1111"]
        water = ["3333", "3313", "3333", "3133", "3333", "3313", "3333", "3333"]
        water_edge = ["3333", "3313", "3333", "3133", "3333", "3313", "3311", "1111"]
        ground = ["3030", "0303", "3030", "0303", "3030", "0303", "3030", "0303"]
    raw = {
        "ground": pack_mc(ground),
        "road_h": pack_mc(road_h),
        "road_v": pack_mc(road_v),
        "corner_ne": pack_mc(corner_ne),
        "corner_nw": pack_mc(corner_nw),
        "corner_se": pack_mc(corner_se),
        "corner_sw": pack_mc(corner_sw),
        "water": pack_mc(water),
        "water_edge": pack_mc(water_edge),
        "tree": pack_mc(tree),
        "rock": pack_mc(rock),
        "border": pack_mc(["1111", "1331", "1331", "1331", "1331", "1331", "1331", "1111"]),
        "panel_tl": pack_mc(panel_tl),
        "panel_tr": pack_mc(panel_tr),
        "panel_bl": pack_mc(panel_bl),
        # Merlons, a short wall, then a black mouth. The base under it is
        # the border glyph in the stone colour, so the fort sits in the frame.
        "gate": pack_mc([
            "3131", "3131", "3131", "1331", "1331", "1331", "1111", "1111",
        ]),
        "tunnel_l": pack_mc(["0333", "0331", "0311", "0311", "0311", "0311", "0331", "0333"]),
        "tunnel_r": pack_mc(["3330", "1330", "1130", "1130", "1130", "1130", "1330", "3330"]),
    }
    return raw, set()


def palette(kind, zone):
    """bg, outline, shared highlight. Outline is black on every picture."""
    if kind == "A" and zone == 1:
        return {"bg": 13, "mc1": 0, "mc2": 1,
                "ground": 5, "flower": 7, "road": 7, "water": 6,
                "tree": 5, "rock": 7, "border": 7,
                "passed": 5, "open": 7, "locked": 2, "stone": 1, "coat": 2}
    if kind == "A" and zone == 2:
        return {"bg": 15, "mc1": 0, "mc2": 9,
                "ground": 5, "flower": 7, "road": 7, "water": 6,
                "tree": 2, "rock": 7, "border": 1,
                "passed": 5, "open": 7, "locked": 2, "stone": 2, "coat": 2}
    if kind == "B" and zone == 1:
        return {"bg": 5, "mc1": 0, "mc2": 7,
                "ground": 3, "flower": 1, "road": 1, "water": 6,
                "tree": 2, "rock": 7, "border": 7,
                "passed": 1, "open": 7, "locked": 2, "stone": 1, "coat": 6}
    return {"bg": 8, "mc1": 0, "mc2": 9,
            "ground": 2, "flower": 7, "road": 1, "water": 6,
            "tree": 7, "rock": 1, "border": 7,
            "passed": 5, "open": 7, "locked": 2, "stone": 1, "coat": 6}


def cell_at(rows, c, r):
    if r < 0 or c < 0 or r >= len(rows) or c >= 40:
        return ","
    return rows[r][c]


def road_name(rows, c, r):
    """Straight or corner from the road and the stops it runs into."""
    north = cell_at(rows, c, r - 1) in ROAD or cell_at(rows, c, r - 1) in NODE
    south = cell_at(rows, c, r + 1) in ROAD or cell_at(rows, c, r + 1) in NODE
    west = cell_at(rows, c - 1, r) in ROAD or cell_at(rows, c - 1, r) in NODE
    east = cell_at(rows, c + 1, r) in ROAD or cell_at(rows, c + 1, r) in NODE
    pair = (north, south, west, east)
    table = {
        (True, True, False, False): "road_v",
        (False, False, True, True): "road_h",
        (True, False, False, True): "corner_ne",
        (True, False, True, False): "corner_nw",
        (False, True, False, True): "corner_se",
        (False, True, True, False): "corner_sw",
        (True, False, False, False): "road_v",
        (False, True, False, False): "road_v",
        (False, False, True, False): "road_h",
        (False, False, False, True): "road_h",
        (False, False, False, False): "road_h",
    }
    if pair in table:
        return table[pair]
    if north or south:
        return "road_v"
    return "road_h"


def anchor(col, row, taken):
    """Top-left of a 2x2 that covers this stop and does not cover another."""
    options = [(col, row), (col, row - 1), (col - 1, row), (col - 1, row - 1)]
    for ac, ar in options:
        cells = [(ac, ar), (ac + 1, ar), (ac, ar + 1), (ac + 1, ar + 1)]
        if (col, row) not in cells:
            continue
        if any(c < 1 or c > 38 or r < 1 or r > 24 for c, r in cells):
            continue
        if any(cell in taken for cell in cells):
            continue
        return ac, ar
    return col, row


class Board:
    def __init__(self, tiles, hires_names):
        self.tiles = tiles
        self.hires_names = hires_names
        self.name = [[None] * 40 for _ in range(25)]
        self.ink = [[0] * 40 for _ in range(25)]
        self.multi = [[False] * 40 for _ in range(25)]
        self.glyph = [[None] * 40 for _ in range(25)]
        self.badge = [[None] * 40 for _ in range(25)]

    def put(self, col, row, name, ink):
        if not (0 <= col < 40 and 0 <= row < 25):
            return
        self.name[row][col] = name
        self.ink[row][col] = ink & 7
        self.multi[row][col] = name not in self.hires_names
        self.glyph[row][col] = None
        self.badge[row][col] = None

    def put_font(self, col, row, code, ink):
        if not (0 <= col < 40 and 0 <= row < 25):
            return
        self.name[row][col] = None
        self.badge[row][col] = None
        self.glyph[row][col] = code
        self.ink[row][col] = ink & 7
        self.multi[row][col] = False

    def put_badge(self, col, row, code, ink):
        """Hires glyph inverted, so the panel colour is the field."""
        if not (0 <= col < 40 and 0 <= row < 25):
            return
        self.name[row][col] = None
        self.glyph[row][col] = None
        self.badge[row][col] = code
        self.ink[row][col] = ink & 7
        self.multi[row][col] = False

    def used(self):
        found = []
        seen = set()
        for row in self.name:
            for name in row:
                if name and name not in seen:
                    seen.add(name)
                    found.append(name)
        return found


def build_board(kind, zone, rows, name, progress):
    """progress is the set of passed lesson numbers. The next one is open."""
    tiles, hires_names = tiles_for(kind)
    pal = palette(kind, zone)
    board = Board(tiles, hires_names)
    nodes = {}
    for r, row in enumerate(rows):
        for c, ch in enumerate(row):
            if ch in NODE or ch == "S":
                nodes[(c, r + 1)] = ch
    for r, row in enumerate(rows):
        sr = r + 1
        for c, ch in enumerate(row):
            if c == 0 or c == 39:
                continue
            if ch == "~":
                # One shore glyph: a black bank on the near (south) side.
                shore = cell_at(rows, c, r + 1) != "~"
                tile = "water_edge" if shore else "water"
                board.put(c, sr, tile, pal["water"])
            elif ch == "^":
                board.put(c, sr, "tree", pal["tree"])
            elif ch == "o":
                board.put(c, sr, "rock", pal["rock"])
            elif ch in ROAD:
                board.put(c, sr, road_name(rows, c, r), pal["road"])
            elif ch == ",":
                ink = pal["flower"] if (c * 3 + sr) % 11 == 0 else pal["ground"]
                board.put(c, sr, "ground", ink)
    passed = progress["passed"]
    open_n = progress["open"]
    taken = set()
    for (c, sr), ch in nodes.items():
        if ch == "S":
            continue
        if ch == "W":
            board.put(c, sr, "tunnel_l", pal["stone"])
            board.put(min(c + 1, 38), sr, "tunnel_r", pal["stone"])
            taken.add((c, sr))
            taken.add((min(c + 1, 38), sr))
            continue
        ac, ar = anchor(c, sr, taken)
        cells = [(ac, ar), (ac + 1, ar), (ac, ar + 1), (ac + 1, ar + 1)]
        taken.update(cells)
        if ch in "12345":
            number = int(ch)
            if number in passed:
                ink = pal["passed"]
                mark = glyphs.CHECK
            elif number == open_n:
                ink = pal["open"]
                mark = ord(ch)
            else:
                ink = pal["locked"]
                mark = ord(ch)
        elif ch == "G":
            ink = pal["open"]
            mark = glyphs.STAR
        else:
            ink = pal["stone"]
            mark = None
        if ch == "X":
            # Two merlon cells over the frame glyph, in the stone colour.
            board.put(ac, ar, "gate", pal["stone"])
            board.put(ac + 1, ar, "gate", pal["stone"])
            board.put(ac, ar + 1, "border", pal["stone"])
            board.put(ac + 1, ar + 1, "border", pal["stone"])
        else:
            board.put(ac, ar, "panel_tl", ink)
            board.put(ac + 1, ar, "panel_tr", ink)
            board.put(ac, ar + 1, "panel_bl", ink)
            board.put_badge(ac + 1, ar + 1, mark, ink)
    for row in range(25):
        for col in range(40):
            edge = row == 24 or col == 0 or col == 39
            empty = (board.glyph[row][col] is None and board.name[row][col] is None
                     and board.badge[row][col] is None)
            if edge and empty:
                board.put(col, row, "border", pal["border"])
    title = name
    col0 = max(1, (40 - len(title)) // 2)
    for col in range(40):
        if board.glyph[0][col] is None:
            board.put(col, 0, "border", pal["border"])
    for i, ch in enumerate(title):
        board.put_font(col0 + i, 0, ord(ch), 0)
    return board, pal, nodes


def paint(board, pal, font):
    """320x200, then the caller scales. MC dots are two hires pixels."""
    img = Image.new("RGB", (320, 200), PAL[pal["bg"]])
    pix = img.load()
    bg = PAL[pal["bg"]]
    mc1 = PAL[pal["mc1"]]
    mc2 = PAL[pal["mc2"]]
    for row in range(25):
        for col in range(40):
            if board.badge[row][col] is not None:
                raw = font[board.badge[row][col] * 8:board.badge[row][col] * 8 + 8]
                bitmap = [((~byte) & 0xFF) for byte in raw]
                # The font's last row is padding. Nick that corner so the
                # quadrant follows the panel, and leave the mark intact.
                bitmap[7] &= 0xF0
                multi = False
            elif board.glyph[row][col] is not None:
                bitmap = font[board.glyph[row][col] * 8:board.glyph[row][col] * 8 + 8]
                multi = False
            elif board.name[row][col]:
                bitmap = board.tiles[board.name[row][col]]
                multi = board.multi[row][col]
            else:
                continue
            fg = PAL[board.ink[row][col]]
            for y in range(8):
                byte = bitmap[y]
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
    return img


def traveller(img, col, row, coat):
    """Hires black outline over a multicolor body. 24 by 21 hires pixels."""
    # 12 MC dots. 0 empty, 1 white, 2 yellow, 3 coat.
    rows = [
        "000011110000",
        "000111111000",
        "001122221100",
        "001122221100",
        "001112221100",
        "000111111000",
        "000033330000",
        "000333333000",
        "003333333300",
        "003333333300",
        "003333333300",
        "000333333000",
        "000330033000",
        "000330033000",
        "000330033000",
        "000330033000",
        "001110011100",
        "001110011100",
        "000000000000",
        "000000000000",
        "000000000000",
    ]
    pix = img.load()
    ox = col * 8 - 4
    oy = row * 8 - 14
    body = []
    for dy, row_s in enumerate(rows):
        for dx, ch in enumerate(row_s):
            if ch == "0":
                continue
            for half in (0, 1):
                x = ox + dx * 2 + half
                y = oy + dy
                body.append((x, y))
    opaque = set(body)
    for x, y in list(opaque):
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if (nx, ny) in opaque:
                continue
            if 0 <= nx < 320 and 0 <= ny < 200:
                pix[nx, ny] = PAL[0]
    tones = {"1": PAL[1], "2": PAL[7], "3": PAL[coat]}
    for dy, row_s in enumerate(rows):
        for dx, ch in enumerate(row_s):
            if ch == "0":
                continue
            tone = tones[ch]
            for half in (0, 1):
                x = ox + dx * 2 + half
                y = oy + dy
                if 0 <= x < 320 and 0 <= y < 200:
                    pix[x, y] = tone


def stand_on(rows, nodes, open_n):
    """A road cell beside the open lesson, for the traveller's feet."""
    goal = None
    for (c, sr), ch in nodes.items():
        if ch == str(open_n):
            goal = (c, sr)
    if goal is None:
        return 4, 6
    c, sr = goal
    fr = sr - 1
    for dc, dr in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        if cell_at(rows, c + dc, fr + dr) in ROAD:
            return c + dc, sr + dr
    return c, sr


def unique_maps(kind):
    tiles, _hires = tiles_for(kind)
    found = {}
    for name, bitmap in tiles.items():
        found.setdefault(bitmap, []).append(name)
    return found


def render_one(kind, zone, font):
    path = os.path.join(ROOT, "maps", "zone%d.txt" % zone)
    parsed = gen_map.parse(path)
    if len(parsed) != 5:
        raise SystemExit("mockups_map2 reads the old cell maps")
    name, _bg, _mc1, _mc2, rows = parsed
    progress = {1: {"passed": {1, 2}, "open": 3},
                2: {"passed": {1, 2, 3}, "open": 4}}[zone]
    board, pal, nodes = build_board(kind, zone, rows, name, progress)
    img = paint(board, pal, font)
    col, row = stand_on(rows, nodes, progress["open"])
    traveller(img, col, row, pal["coat"])
    scaled = img.resize((640, 400), Image.NEAREST)
    out = os.path.join(OUT, "%s-zone%d.png" % (kind, zone))
    scaled.save(out)
    return out, board.used()


def main():
    os.makedirs(OUT, exist_ok=True)
    font = glyphs.font_bytes()
    lines = ["# Map studies, round 2", ""]
    lines.append(
        "Classic console world-map *style*: thick frame, a banner, a solid "
        "road with corners, 2x2 stop panels, clustered scenery. The shapes "
        "are ours. Nothing here is a Nintendo tile, character, or layout.")
    lines.append("")
    lines.append(
        "Each picture is a 40x25 C64 screen at 2x (640x400). Multicolor "
        "cells are 4x8 dots. $D022 is black on every option, so the outline "
        "is shared. The fourth colour of a cell is 0-7. The traveller is a "
        "hires black outline drawn over a three-colour body.")
    lines.append("")
    lines.append(
        "These are studies. The disk keeps today's maps. Q16 is still open.")
    lines.append("")
    lines.append(
        "A later art pass can replace the current map glyphs and keep the "
        "letters, the keyboard tiles (19-27), their legend reverses, and "
        "the empty star (156). That leaves 18 slots: 28-31, 127, 147-155, "
        "157-159, 255.")
    lines.append("")
    for kind in ("A", "B"):
        used = []
        for zone in (1, 2):
            path, names = render_one(kind, zone, font)
            for name in names:
                if name not in used:
                    used.append(name)
            print(path)
        tiles, hires_names = tiles_for(kind)
        blobs = {}
        for name in used:
            blobs.setdefault(tiles[name], []).append(name)
        if len(blobs) > len(FREE):
            raise SystemExit("option %s needs %d glyphs" % (kind, len(blobs)))
        label = "round panels, speckled ground" if kind == "A" else (
            "square panels, striped road, checker ground")
        lines.append("## Option %s — %s" % (kind, label))
        lines.append("")
        lines.append(
            "Unique glyphs: %d of 18. Both zones share this set; zone 2 "
            "only changes the palette." % len(blobs))
        lines.append("")
        slot = 0
        for bitmap, names in blobs.items():
            mode = "hires" if any(n in hires_names for n in names) else "mc"
            lines.append("- `%d` %s (%s)" % (FREE[slot], ", ".join(names), mode))
            slot += 1
        lines.append("")
        lines.append(
            "Also uses the existing font, not new slots: the zone name, "
            "digits 1-5, the check on a passed panel, and the star on the "
            "game stop. The name is hires on the background, with the "
            "border bar on either side. A plate under those letters would "
            "need one glyph per letter. The fort's threshold reuses the "
            "border glyph, in the stone colour.")
        lines.append("")
    text = "\n".join(lines)
    readme = os.path.join(OUT, "README.md")
    with open(readme, "w") as fh:
        fh.write(text)
    print(readme)
    for kind in ("A", "B"):
        print("option %s unique %d" % (kind, len(unique_maps(kind))))


if __name__ == "__main__":
    main()
