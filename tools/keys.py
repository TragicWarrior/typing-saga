"""One key table for the picture and the matrix lookup.

Physical positions are the real C64 keyboard. PC mode gives those
positions PC meanings. C64 mode gives them C64 meanings. Fingers are a
property of the position, so both modes share them.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import consts
import glyphs

# Matrix row, column. None is drawn but not scanned (RESTORE, SHIFT LOCK).
# Finger names match constants.inc.
PINKY = "pinky"
RING = "ring"
MIDDLE = "middle"
INDEX = "index"
THUMB = "thumb"


def _spec():
    """66 keys in addendum order. (name, row, col, finger, pc legend,
    c64 legend, pc chars, c64 chars, action). Chars are (plain, shifted)
    or None. Action is ACT_DEL / ACT_RET / ACT_F1 or 0.
    """
    L = glyphs.code_of
    def ch(a, b):
        return (L(a), L(b) if b else 0)
    def letter(c):
        return ch(c.lower(), c.upper())
    # Actions filled in by the caller from constants, so this stays data.
    rows = []
    # Number row.
    num = [
        ("left", 7, 1, PINKY, "`", "←", ch("`", "~"), ch("←", "←"), 0),
        ("1", 7, 0, PINKY, "1", "1", ch("1", "!"), ch("1", "!"), 0),
        ("2", 7, 3, RING, "2", "2", ch("2", "@"), ch("2", '"'), 0),
        ("3", 1, 0, MIDDLE, "3", "3", ch("3", "#"), ch("3", "#"), 0),
        ("4", 1, 3, INDEX, "4", "4", ch("4", "$"), ch("4", "$"), 0),
        ("5", 2, 0, INDEX, "5", "5", ch("5", "%"), ch("5", "%"), 0),
        ("6", 2, 3, INDEX, "6", "6", ch("6", "^"), ch("6", "&"), 0),
        ("7", 3, 0, INDEX, "7", "7", ch("7", "&"), ch("7", "'"), 0),
        ("8", 3, 3, MIDDLE, "8", "8", ch("8", "*"), ch("8", "("), 0),
        ("9", 4, 0, RING, "9", "9", ch("9", "("), ch("9", ")"), 0),
        ("0", 4, 3, PINKY, "0", "0", ch("0", ")"), ch("0", "0"), 0),
        ("plus", 5, 0, PINKY, "-", "+", ch("-", "_"), ch("+", "+"), 0),
        ("minus", 5, 3, PINKY, "=", "-", ch("=", "+"), ch("-", "-"), 0),
        ("pound", 6, 0, PINKY, "▪", "£", None, ch("£", "£"), 0),
        ("home", 6, 3, PINKY, "▪", "⌂", None, None, 0),
        ("del", 0, 0, PINKY, "⌫", "⌫", None, None, "del"),
    ]
    qrow = [
        ("ctrl", 7, 2, PINKY, "⌃", "⌃", None, None, 0),
        ("Q", 7, 6, PINKY, "Q", "Q", letter("Q"), letter("Q"), 0),
        ("W", 1, 1, RING, "W", "W", letter("W"), letter("W"), 0),
        ("E", 1, 6, MIDDLE, "E", "E", letter("E"), letter("E"), 0),
        ("R", 2, 1, INDEX, "R", "R", letter("R"), letter("R"), 0),
        ("T", 2, 6, INDEX, "T", "T", letter("T"), letter("T"), 0),
        ("Y", 3, 1, INDEX, "Y", "Y", letter("Y"), letter("Y"), 0),
        ("U", 3, 6, INDEX, "U", "U", letter("U"), letter("U"), 0),
        ("I", 4, 1, MIDDLE, "I", "I", letter("I"), letter("I"), 0),
        ("O", 4, 6, RING, "O", "O", letter("O"), letter("O"), 0),
        ("P", 5, 1, PINKY, "P", "P", letter("P"), letter("P"), 0),
        ("at", 5, 6, PINKY, "[", "@", ch("[", "{"), ch("@", "@"), 0),
        ("star", 6, 1, PINKY, "]", "*", ch("]", "}"), ch("*", "*"), 0),
        ("up", 6, 6, PINKY, "\\", "↑", ch("\\", "|"), ch("↑", "π"), 0),
        ("restore", None, None, PINKY, "▪", "R", None, None, 0),
    ]
    arow = [
        ("stop", 7, 7, PINKY, "▪", "▣", None, None, 0),
        ("lock", None, None, PINKY, "⇪", "⇪", None, None, 0),
        ("A", 1, 2, PINKY, "A", "A", letter("A"), letter("A"), 0),
        ("S", 1, 5, RING, "S", "S", letter("S"), letter("S"), 0),
        ("D", 2, 2, MIDDLE, "D", "D", letter("D"), letter("D"), 0),
        ("F", 2, 5, INDEX, "F", "F", letter("F"), letter("F"), 0),
        ("G", 3, 2, INDEX, "G", "G", letter("G"), letter("G"), 0),
        ("H", 3, 5, INDEX, "H", "H", letter("H"), letter("H"), 0),
        ("J", 4, 2, INDEX, "J", "J", letter("J"), letter("J"), 0),
        ("K", 4, 5, MIDDLE, "K", "K", letter("K"), letter("K"), 0),
        ("L", 5, 2, RING, "L", "L", letter("L"), letter("L"), 0),
        ("colon", 5, 5, PINKY, ";", ":", ch(";", ":"), ch(":", "["), 0),
        ("semi", 6, 2, PINKY, "'", ";", ch("'", '"'), ch(";", "]"), 0),
        ("equal", 6, 5, PINKY, "▪", "=", None, ch("=", "="), 0),
        ("return", 0, 1, PINKY, "⏎", "⏎", None, None, "ret"),
    ]
    zrow = [
        ("cbm", 7, 5, PINKY, "▪", "⌘", None, None, 0),
        ("lshift", 1, 7, PINKY, "⇧", "⇧", None, None, 0),
        ("Z", 1, 4, PINKY, "Z", "Z", letter("Z"), letter("Z"), 0),
        ("X", 2, 7, RING, "X", "X", letter("X"), letter("X"), 0),
        ("C", 2, 4, MIDDLE, "C", "C", letter("C"), letter("C"), 0),
        ("V", 3, 7, INDEX, "V", "V", letter("V"), letter("V"), 0),
        ("B", 3, 4, INDEX, "B", "B", letter("B"), letter("B"), 0),
        ("N", 4, 7, INDEX, "N", "N", letter("N"), letter("N"), 0),
        ("M", 4, 4, INDEX, "M", "M", letter("M"), letter("M"), 0),
        ("comma", 5, 7, MIDDLE, ",", ",", ch(",", "<"), ch(",", "<"), 0),
        ("dot", 5, 4, RING, ".", ".", ch(".", ">"), ch(".", ">"), 0),
        ("slash", 6, 7, PINKY, "/", "/", ch("/", "?"), ch("/", "?"), 0),
        ("rshift", 6, 4, PINKY, "⇧", "⇧", None, None, 0),
        ("cud", 0, 7, PINKY, "↕", "↕", None, None, 0),
        ("clr", 0, 2, PINKY, "↔", "↔", None, None, 0),
    ]
    space = [("space", 7, 4, THUMB, "", "", ch(" ", " "), ch(" ", " "), 0)]
    fkeys = [
        ("f1", 0, 4, PINKY, "F1", "F1", None, None, "f1"),
        ("f3", 0, 5, PINKY, "F3", "F3", None, None, 0),
        ("f5", 0, 6, PINKY, "F5", "F5", None, None, 0),
        ("f7", 0, 3, PINKY, "F7", "F7", None, None, 0),
    ]
    return num, qrow, arow, zrow, space, fkeys


def _ink(c, finger):
    return {
        PINKY: c["COL_PINKY"],
        RING: c["COL_RING"],
        MIDDLE: c["COL_MIDDLE"],
        INDEX: c["COL_INDEX"],
        THUMB: c["COL_THUMB"],
    }[finger]


def _place(screen, color, legends, key, c):
    """Paint one key. Legends are hires; the rest is multicolor plastic."""
    x, y, w, h = key["x"], key["y"], key["w"], key["h"]
    ink = key["ink"]
    hires_n = key["hires"]
    cells = []
    for dy in range(h):
        for dx in range(w):
            off = (y + dy) * 40 + (x + dx)
            if dy == 0 and dx < hires_n:
                glyph_pc = key["pc_legend"][dx]
                glyph_c64 = key["c64_legend"][dx]
                # Resting legend is the reverse bitmap at code+128.
                screen[off] = glyph_pc | 128
                color[off] = ink
                legends.append((off, glyph_pc, glyph_c64))
            else:
                last = dx == w - 1
                if dy == 0:
                    tile = glyphs.TILE_TR if last else glyphs.TILE_TOP
                else:
                    if last:
                        tile = glyphs.TILE_BR
                    elif dx == 0:
                        tile = glyphs.TILE_BL
                    else:
                        tile = glyphs.TILE_BM
                screen[off] = tile
                color[off] = ink | 8
            cells.append((off, color[off]))
    key["cells"] = cells


def _layout(c):
    num, qrow, arow, zrow, space, fkeys = _spec()
    bands = [
        (num, 0, c["KB_ROW"]),
        (qrow, c["ROW_INDENT"], c["KB_ROW"] + c["KEY_H"]),
        (arow, c["ROW_INDENT"], c["KB_ROW"] + 2 * c["KEY_H"]),
        (zrow, c["ROW_INDENT"], c["KB_ROW"] + 3 * c["KEY_H"]),
    ]
    keys = []
    for band, x0, y in bands:
        x = x0
        for item in band:
            name, row, col, finger, pc_l, c64_l, pc, c64, action = item
            w = c["KEY_W"]
            h = c["KEY_H"]
            keys.append({
                "name": name, "row": row, "col": col, "finger": finger,
                "x": x, "y": y, "w": w, "h": h,
                "pc_legend": [glyphs.code_of(ch) for ch in pc_l],
                "c64_legend": [glyphs.code_of(ch) for ch in c64_l],
                "pc": pc or (0, 0), "c64": c64 or (0, 0),
                "action": action, "hires": max(1, len(pc_l)) if pc_l else 0,
                "ink": _ink(c, finger),
            })
            # A legend shorter than the hires count cannot happen: hires
            # follows the legend string. Function keys pass two letters.
            if pc_l and len(pc_l) != len(c64_l):
                raise SystemExit("legend length %s" % name)
            x += w
    # Space and the function keys are not on the letter grid.
    for item in space:
        name, row, col, finger, pc_l, c64_l, pc, c64, action = item
        keys.append({
            "name": name, "row": row, "col": col, "finger": finger,
            "x": c["SPACE_X"], "y": c["KB_ROW"] + 4 * c["KEY_H"],
            "w": c["SPACE_W"], "h": c["KEY_H"],
            "pc_legend": [], "c64_legend": [],
            "pc": pc or (0, 0), "c64": c64 or (0, 0),
            "action": action, "hires": 0, "ink": _ink(c, finger),
        })
    for i, item in enumerate(fkeys):
        name, row, col, finger, pc_l, c64_l, pc, c64, action = item
        keys.append({
            "name": name, "row": row, "col": col, "finger": finger,
            "x": c["FKEY_X"], "y": c["KB_ROW"] + i * c["KEY_H"],
            "w": c["KEY_W"], "h": c["KEY_H"],
            "pc_legend": [glyphs.code_of(ch) for ch in pc_l],
            "c64_legend": [glyphs.code_of(ch) for ch in c64_l],
            "pc": pc or (0, 0), "c64": c64 or (0, 0),
            "action": action, "hires": len(pc_l), "ink": _ink(c, finger),
        })
    return keys


def _stamp(screen, color, row, col, text, ink):
    for i, ch in enumerate(text):
        off = row * 40 + col + i
        screen[off] = glyphs.code_of(ch)
        color[off] = ink


def build(over=None):
    c = consts.load()
    if over:
        c.update(over)
    screen = [0] * 1000
    color = [0] * 1000
    title = "TYPING SAGA"
    _stamp(screen, color, c["TITLE_ROW"], (40 - len(title)) // 2, title,
           c["COL_TITLE"])
    _stamp(screen, color, c["STATUS_ROW"], c["STATUS_COL"],
           "Mimic PC layout (default)", c["COL_STATUS"])
    _stamp(screen, color, c["HINT_ROW"], c["HINT_COL"],
           "F1 SWITCHES LAYOUT", c["COL_HINT"])
    stage = "STAGE 1"
    _stamp(screen, color, c["STAGE_ROW"], (40 - len(stage)) // 2, stage,
           c["COL_STAGE"])
    for col in range(40):
        off = c["RULE_ROW"] * 40 + col
        screen[off] = glyphs.code_of("-")
        color[off] = c["COL_RULE"]
    # One-row placeholder: sky, a sun, ground, a road.
    art = c["ART_ROW"]
    for col in range(2, 19):
        off = art * 40 + col
        screen[off] = glyphs.TILE_SUN if col == 9 else glyphs.TILE_SKY
        ink = c["COL_TITLE"] if col == 9 else 6
        color[off] = ink | 8
    for col in range(19, 27):
        off = art * 40 + col
        screen[off] = glyphs.TILE_GND
        color[off] = c["COL_MIDDLE"] | 8
    for col in range(27, 34):
        off = art * 40 + col
        screen[off] = glyphs.TILE_ROAD
        color[off] = 8  # black ink, the road is the shared greys
    for col in range(34, 38):
        off = art * 40 + col
        screen[off] = glyphs.TILE_GND
        color[off] = c["COL_MIDDLE"] | 8
    for row in range(c["TEXT_H"]):
        for col in range(c["TEXT_W"]):
            off = (c["TEXT_ROW"] + row) * 40 + c["TEXT_COL"] + col
            color[off] = c["COL_TEXT"]
    legends = []
    keys = _layout(c)
    occupied = {}
    for key in keys:
        for dy in range(key["h"]):
            for dx in range(key["w"]):
                if not (0 <= key["x"] + dx < 40 and 0 <= key["y"] + dy < 25):
                    raise SystemExit("key %s off screen" % key["name"])
                off = (key["y"] + dy) * 40 + key["x"] + dx
                if off in occupied:
                    raise SystemExit("overlap %s %s" % (occupied[off], key["name"]))
                occupied[off] = key["name"]
        _place(screen, color, legends, key, c)
    if len(keys) != 66:
        raise SystemExit("expected 66 keys, got %d" % len(keys))
    seen = {}
    for key in keys:
        if key["row"] is None:
            continue
        slot = (key["row"], key["col"])
        if slot in seen:
            raise SystemExit("matrix clash %s %s" % (seen[slot], key["name"]))
        seen[slot] = key["name"]
    if len(seen) != 64:
        raise SystemExit("expected 64 matrix keys, got %d" % len(seen))
    return {
        "screen": screen,
        "color": color,
        "legends": legends,
        "keys": keys,
        "c": c,
    }


def matrix_tables(keys, c):
    """64-entry lookup tables, index = row * 8 + col."""
    act = {
        "del": c["ACT_DEL"],
        "ret": c["ACT_RET"],
        "f1": c["ACT_F1"],
        0: 0,
    }
    plain_pc = [0] * 64
    shift_pc = [0] * 64
    plain_c64 = [0] * 64
    shift_c64 = [0] * 64
    actions = [0] * 64
    by_index = {}
    for key in keys:
        if key["row"] is None:
            continue
        index = key["row"] * 8 + key["col"]
        plain_pc[index], shift_pc[index] = key["pc"]
        plain_c64[index], shift_c64[index] = key["c64"]
        actions[index] = act[key["action"]]
        by_index[index] = key
    # SHIFT LOCK is the left-shift contact. Lighting it with left shift
    # matches the hardware, which wires the two keys in parallel.
    lock = next(k for k in keys if k["name"] == "lock")
    lshift = by_index[1 * 8 + 7]
    lshift["cells"] = lshift["cells"] + lock["cells"]
    return {
        "pc_plain": plain_pc,
        "pc_shift": shift_pc,
        "c64_plain": plain_c64,
        "c64_shift": shift_c64,
        "actions": actions,
        "by_index": by_index,
    }


def find(name):
    built = build()
    for key in built["keys"]:
        if key["name"] == name:
            return key
    raise KeyError(name)
