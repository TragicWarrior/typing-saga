#!/usr/bin/env python3
"""Build a zone map into the binary load_module unpacks at MAP_BASE.

maps/zoneN.txt is grass, water, trees, rocks, a path, and nodes.
The binary is a 16-byte header, a 1000-byte screen, a 1000-byte
colour RAM image, then one 18-byte record per node, a route blob,
and the lesson text for this zone. Header bytes 10 and 11 point at
that text. The lessons are only needed while the zone is resident.
"""

import os
import sys
from collections import deque

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import gen_lessons
import glyphs

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAP_BASE = 0x6000
HDR = 16
NODE_SIZE = 18
NONE = 0xFF

LESSON = 1
GAME = 2
GATE = 3
TUNNEL = 4
START = 5

DELTAS = ((0, -1), (0, 1), (-1, 0), (1, 0))

TILE = {
    ",": (glyphs.TILE_GRASS, 5 | 8),
    "~": (glyphs.TILE_WATER, 6 | 8),
    "^": (glyphs.TILE_TREE, 5 | 8),
    "o": (glyphs.TILE_ROCK, 7 | 8),
    # Ink is unused: the specks are multicolor 1 and 2, not a white square.
    ".": (glyphs.TILE_PATH, 9 | 8),
}

MARK = {
    "1": (glyphs.PLATE_1, 7),
    "2": (glyphs.PLATE_2, 7),
    "3": (glyphs.PLATE_3, 7),
    "4": (glyphs.PLATE_4, 7),
    "5": (glyphs.PLATE_5, 7),
    "G": (glyphs.ICON_GAME, 3),
    "X": (glyphs.ICON_GATE, 1),
    "W": (glyphs.ICON_TUNNEL, 4),
    "S": (glyphs.ICON_START, 1),
}


def parse(path):
    """Return name, palette, and a list of 40-character rows."""
    bg, mc1, mc2 = 0, 15, 11
    name = "ZONE"
    rows = []
    for raw in open(path):
        line = raw.rstrip("\n")
        if not line or line.startswith("#"):
            continue
        if line.startswith("bg "):
            bg = int(line.split()[1])
            continue
        if line.startswith("mc1 "):
            mc1 = int(line.split()[1])
            continue
        if line.startswith("mc2 "):
            mc2 = int(line.split()[1])
            continue
        if line.startswith("name "):
            name = line[5:].strip()
            continue
        if len(line) > 40:
            raise SystemExit("%s row longer than 40: %r" % (path, line))
        rows.append(line.ljust(40, ","))
    if len(rows) > 23:
        raise SystemExit("%s has %d rows" % (path, len(rows)))
    while len(rows) < 23:
        rows.append("," * 40)
    return name, bg, mc1, mc2, rows


def _nodes_of(rows):
    nodes = []
    at = {}
    for r, row in enumerate(rows):
        for c, ch in enumerate(row):
            kind = None
            number = 0
            if ch in "123456789":
                kind = LESSON
                number = int(ch)
            elif ch == "G":
                kind = GAME
            elif ch == "X":
                kind = GATE
            elif ch == "W":
                kind = TUNNEL
            elif ch == "S":
                kind = START
            elif ch not in TILE:
                raise SystemExit("bad cell %r" % ch)
            if kind is None:
                continue
            at[(c, r)] = len(nodes)
            nodes.append({
                "type": kind, "col": c, "row": r + 1, "number": number,
                "pass": NONE, "n": [NONE, NONE, NONE, NONE],
                "off": [0, 0, 0, 0], "ln": [0, 0, 0, 0],
            })
    return nodes, at


def _walkable(rows, c, r):
    if r < 0 or c < 0 or r >= len(rows) or c >= 40:
        return False
    return rows[r][c] == "."


def _route_from(rows, at, src, direction):
    """Closest node reached by leaving src in this direction."""
    sc, sr = src
    dc, dr = DELTAS[direction]
    start = (sc + dc, sr + dr)
    if start[0] < 0 or start[1] < 0 or start[0] >= 40 or start[1] >= len(rows):
        return None
    if start in at:
        return at[start], [start]
    if not _walkable(rows, start[0], start[1]):
        return None
    prev = {start: None}
    queue = deque([start])
    while queue:
        c, r = queue.popleft()
        if (c, r) in at:
            route = []
            cur = (c, r)
            while cur is not None:
                route.append(cur)
                cur = prev[cur]
            route.reverse()
            return at[(c, r)], route
        for ndc, ndr in DELTAS:
            nxt = (c + ndc, r + ndr)
            if nxt == (sc, sr) or nxt in prev:
                continue
            if nxt in at or _walkable(rows, nxt[0], nxt[1]):
                prev[nxt] = (c, r)
                queue.append(nxt)
    return None


def build(path):
    name, bg, mc1, mc2, rows = parse(path)
    nodes, at = _nodes_of(rows)
    routes = []
    for src_i, node in enumerate(nodes):
        # File row is screen row - 1. Search uses file coordinates.
        src = (node["col"], node["row"] - 1)
        for d in range(4):
            found = _route_from(rows, at, src, d)
            if not found:
                continue
            dest, route = found
            node["n"][d] = dest
            node["off"][d] = len(routes)
            node["ln"][d] = len(route)
            if node["off"][d] > 255 or node["ln"][d] > 255:
                raise SystemExit("route index does not fit one byte")
            # Route cells are file rows. Screen row is file row + 1.
            for c, r in route:
                routes.append((c, r + 1))
    lessons = sorted(
        (n for n in nodes if n["type"] == LESSON), key=lambda n: n["number"])
    order = lessons + [n for n in nodes if n["type"] == GAME]
    order += [n for n in nodes if n["type"] == GATE]
    for i, node in enumerate(order):
        node["pass"] = i
    screen = [0] * 1000
    color = [0] * 1000
    title = name
    col0 = max(0, (40 - len(title)) // 2)
    for i, ch in enumerate(title):
        screen[col0 + i] = ord(ch)
        color[col0 + i] = 1
    hint = "CRSR MOVES  RETURN  RUN/STOP = BACK"
    for i, ch in enumerate(hint):
        screen[24 * 40 + 1 + i] = ord(ch)
        color[24 * 40 + 1 + i] = 3
    for r, row in enumerate(rows):
        for c, ch in enumerate(row):
            off = (r + 1) * 40 + c
            if ch in TILE:
                screen[off], color[off] = TILE[ch]
            elif ch in MARK:
                screen[off], color[off] = MARK[ch]
    # Stars are drawn in the three cells to the right of a stop.
    for node in nodes:
        if node["type"] not in (LESSON, GAME, GATE):
            continue
        for step in (1, 2, 3):
            c = node["col"] + step
            if c >= 40 or (c, node["row"] - 1) in at:
                continue
            off = node["row"] * 40 + c
            screen[off] = glyphs.TILE_GRASS
            color[off] = 5 | 8
    start = next(i for i, n in enumerate(nodes) if n["type"] == START)
    zone_id = 1 if "zone1" in os.path.basename(path) else 2
    return {
        "name": name, "bg": bg, "mc1": mc1, "mc2": mc2, "zone": zone_id,
        "nodes": nodes, "routes": routes, "screen": screen, "color": color,
        "start": start, "stops": len(order), "rows": rows,
    }


def pack(built):
    """Bytes unpacked at MAP_BASE."""
    nodes = built["nodes"]
    hdr = bytearray(HDR)
    hdr[0] = built["zone"]
    hdr[1] = built["bg"]
    hdr[2] = built["mc1"]
    hdr[3] = built["mc2"]
    hdr[4] = len(nodes)
    hdr[5] = built["start"]
    hdr[6] = built["stops"]
    route_at = HDR + 1000 + 1000 + len(nodes) * NODE_SIZE
    hdr[8] = route_at & 255
    hdr[9] = route_at >> 8
    lesson_at = route_at + len(built["routes"]) * 2
    hdr[10] = lesson_at & 255
    hdr[11] = (lesson_at >> 8) & 255
    lessons = gen_lessons.blob(built["zone"], lesson_at)
    body = bytearray()
    for node in nodes:
        rec = bytearray(NODE_SIZE)
        rec[0] = node["type"]
        rec[1] = node["col"]
        rec[2] = node["row"]
        rec[3] = node["pass"]
        rec[4] = node["number"]
        for d in range(4):
            rec[5 + d] = node["n"][d]
            rec[9 + d] = node["off"][d]
            rec[13 + d] = node["ln"][d]
        body += rec
    blob = bytearray()
    for c, r in built["routes"]:
        blob.append(c)
        blob.append(r)
    data = bytes(hdr) + bytes(built["screen"]) + bytes(built["color"]) + body + blob + lessons
    if len(data) > 0x1F00:
        raise SystemExit("map is %d bytes" % len(data))
    return data


def check(built):
    nodes = built["nodes"]
    kinds = {}
    for node in nodes:
        kinds[node["type"]] = kinds.get(node["type"], 0) + 1
    if kinds.get(START) != 1 or kinds.get(TUNNEL) != 1:
        raise SystemExit("need one start and one tunnel")
    if kinds.get(GAME) != 1 or kinds.get(GATE) != 1:
        raise SystemExit("need one game and one gate")
    if kinds.get(LESSON) != 5:
        raise SystemExit("need 5 lessons")
    # Every node is reachable from the start, and each link has a reverse.
    seen = set([built["start"]])
    queue = deque([built["start"]])
    while queue:
        cur = queue.popleft()
        for d, dest in enumerate(nodes[cur]["n"]):
            if dest == NONE:
                continue
            # A bend can leave east and arrive heading south, so the
            # way back is whichever direction the destination actually
            # stores, not the compass opposite of the way out.
            backs = [i for i, nxt in enumerate(nodes[dest]["n"]) if nxt == cur]
            if not backs:
                raise SystemExit("one-way link %d -> %d" % (cur, dest))
            if dest not in seen:
                seen.add(dest)
                queue.append(dest)
    if len(seen) != len(nodes):
        raise SystemExit("unreached nodes in %s" % built["name"])
    dirs = set()
    for node in nodes:
        for d, dest in enumerate(node["n"]):
            if dest != NONE:
                dirs.add(d)
    if dirs != {0, 1, 2, 3}:
        raise SystemExit("%s never turns %s" % (built["name"], sorted(dirs)))
    stars = set()
    for node in nodes:
        if node["type"] not in (LESSON, GAME, GATE):
            continue
        if node["col"] + 3 >= 40:
            raise SystemExit("%s stop has no room for stars" % built["name"])
        for step in (1, 2, 3):
            stars.add((node["col"] + step, node["row"]))
    for col, row in built["routes"]:
        if (col, row) in stars:
            raise SystemExit(
                "%s path crosses a star at %d,%d" % (built["name"], col, row))


def main():
    gen = os.path.join(ROOT, "src", "gen")
    os.makedirs(gen, exist_ok=True)
    for name in ("zone1", "zone2"):
        path = os.path.join(ROOT, "maps", name + ".txt")
        built = build(path)
        check(built)
        data = pack(built)
        out = os.path.join(gen, name + ".bin")
        with open(out, "wb") as fh:
            fh.write(data)
        print("%s %s nodes=%d stops=%d bytes=%d start=%d" % (
            name, built["name"], len(built["nodes"]), built["stops"],
            len(data), built["start"]))
        for i, node in enumerate(built["nodes"]):
            print("  %d type=%d col=%d row=%d n=%s pass=%d" % (
                i, node["type"], node["col"], node["row"],
                node["n"], node["pass"]))


if __name__ == "__main__":
    main()
