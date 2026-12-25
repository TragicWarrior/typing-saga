#!/usr/bin/env python3
"""Build a zone map into the binary load_module unpacks at MAP_BASE.

maps/zoneN.txt is a 19x11 metatile layout. The binary is a 16-byte
header, a 1000-byte screen, a 1000-byte colour RAM image, then one
18-byte record per node, a route blob, and the lesson text. The
charset is a separate 2 KB file, src/gen/zoneN.chr.

A node is stored as the top-left screen cell of its metatile. One
route step is one metatile, which is a 16-pixel walk.
"""

import os
import sys
from collections import deque

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import gen_lessons
import gen_mapart
import gen_words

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

# North, south, west, east. Same order as DIR_UP .. DIR_RIGHT.
DELTAS = ((0, -1), (0, 1), (-1, 0), (1, 0))

COLOUR_KEYS = (
    "ground", "tuft", "bush", "tree", "flowers", "hill", "water",
    "road", "fort", "cave", "panel", "start", "game", "passed",
)


def parse(path):
    """Return name, palette, style, colour classes, and 19x11 rows."""
    name = "ZONE"
    d021, d022, d023 = 0, 0, 1
    style = "meadow"
    colours = {}
    rows = []
    layout = False
    for raw in open(path):
        line = raw.rstrip("\n")
        if not line or line.startswith("#"):
            continue
        if line == "layout":
            layout = True
            continue
        if layout:
            if len(line) != gen_mapart.GRID_W:
                raise SystemExit("%s row is %d wide" % (path, len(line)))
            rows.append(line)
            continue
        if line.startswith("name "):
            name = line[5:].strip()
            continue
        parts = line.split()
        key = parts[0]
        if key == "d021":
            d021 = int(parts[1])
        elif key == "d022":
            d022 = int(parts[1])
        elif key == "d023":
            d023 = int(parts[1])
        elif key == "style":
            style = parts[1]
        elif key == "col" and len(parts) == 3:
            colours[parts[1]] = int(parts[2])
        else:
            raise SystemExit("%s bad header %r" % (path, line))
    if len(rows) != gen_mapart.GRID_H:
        raise SystemExit("%s has %d rows" % (path, len(rows)))
    missing = [key for key in COLOUR_KEYS if key not in colours]
    if missing:
        raise SystemExit("%s missing %s" % (path, ", ".join(missing)))
    return name, d021, d022, d023, style, colours, rows


def _add_node(nodes, at, kind, gx, gy, number=0):
    at[(gx, gy)] = len(nodes)
    nodes.append({
        "type": kind,
        "gx": gx,
        "gy": gy,
        "col": gen_mapart.MAP_X + gx * 2,
        "row": gen_mapart.MAP_Y + gy * 2,
        "number": number,
        "pass": NONE,
        "n": [NONE, NONE, NONE, NONE],
        "off": [0, 0, 0, 0],
        "ln": [0, 0, 0, 0],
    })


def _nodes_of(rows):
    """Lessons, game, tunnel, start, and the top-left cell of the gate."""
    nodes = []
    at = {}
    covered = set()
    for gy, row in enumerate(rows):
        for gx, ch in enumerate(row):
            if (gx, gy) in covered:
                continue
            if ch == "X":
                block = ((0, 0), (1, 0), (0, 1), (1, 1))
                if any(gy + dy >= len(rows) or gx + dx >= len(row)
                       or rows[gy + dy][gx + dx] != "X" for dx, dy in block):
                    raise SystemExit("gate at %d,%d is not a 2x2" % (gx, gy))
                for dx, dy in block:
                    covered.add((gx + dx, gy + dy))
                _add_node(nodes, at, GATE, gx, gy)
            elif ch in "123456789":
                _add_node(nodes, at, LESSON, gx, gy, int(ch))
            elif ch == "G":
                _add_node(nodes, at, GAME, gx, gy)
            elif ch == "U":
                _add_node(nodes, at, TUNNEL, gx, gy)
            elif ch == "S":
                _add_node(nodes, at, START, gx, gy)
            elif ch not in ". ,BTFHW=+":
                raise SystemExit("bad metatile %r" % ch)
    return nodes, at


def _walkable(rows, gx, gy, at):
    if gy < 0 or gx < 0 or gy >= len(rows) or gx >= len(rows[0]):
        return False
    ch = rows[gy][gx]
    if ch in "=+":
        return True
    # Only the cell beside the gate, on its row, is corridor. The
    # cells under the gate are the tower wall, not a way around it.
    return ch == "X" and (gx, gy) not in at and (gx - 1, gy) in at


def _route_from(rows, at, src, direction):
    """Closest node reached by leaving src in this direction."""
    gx, gy = src
    dc, dy = DELTAS[direction]
    start = (gx + dc, gy + dy)
    if start[0] < 0 or start[1] < 0 or start[0] >= len(rows[0]) or start[1] >= len(rows):
        return None
    if start in at:
        return at[start], [start]
    if not _walkable(rows, start[0], start[1], at):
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
            if nxt == (gx, gy) or nxt in prev:
                continue
            if nxt in at or _walkable(rows, nxt[0], nxt[1], at):
                prev[nxt] = (c, r)
                queue.append(nxt)
    return None


def _road_passes(nodes, start):
    """Number the lesson, the game, and the gate in road order.

    A walk from the start tries neighbours north, south, west, then
    east. The first lesson, game, or gate it reaches is pass 0, the
    next new one is pass 1, and so on. Start and the tunnel stay at
    NONE, so they are always open and are not a step of progress.
    """
    seen = {start}
    queue = deque([start])
    order = []
    while queue:
        cur = queue.popleft()
        for dest in nodes[cur]["n"]:
            if dest == NONE or dest in seen:
                continue
            seen.add(dest)
            queue.append(dest)
            if nodes[dest]["type"] in (LESSON, GAME, GATE):
                order.append(nodes[dest])
    if len(seen) != len(nodes):
        raise SystemExit("road order missed a node")
    for index, node in enumerate(order):
        node["pass"] = index
    return len(order)


def build(path):
    name, d021, d022, d023, style, colours, rows = parse(path)
    nodes, at = _nodes_of(rows)
    routes = []
    for node in nodes:
        src = (node["gx"], node["gy"])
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
            for gx, gy in route:
                routes.append((
                    gen_mapart.MAP_X + gx * 2,
                    gen_mapart.MAP_Y + gy * 2,
                ))
    start = next(i for i, n in enumerate(nodes) if n["type"] == START)
    stops = _road_passes(nodes, start)
    px, ccol = gen_mapart.build(rows, colours, style)
    # Row 24 stays a blank black bar. The game draws the stop's status.
    texts = gen_mapart.bars(name, "")
    screen, color, charset, total, mc = gen_mapart.encode(px, ccol, texts)
    stem = os.path.splitext(os.path.basename(path))[0]
    zone_id = int(stem[len("zone"):])
    return {
        "name": name, "bg": d021, "mc1": d022, "mc2": d023, "zone": zone_id,
        "style": style, "colours": colours,
        "nodes": nodes, "routes": routes, "screen": screen, "color": color,
        "charset": charset, "chars": total, "mc": mc,
        "text": len(gen_mapart.TEXT_CODES),
        "start": start, "stops": stops, "rows": rows,
    }


def pack(built):
    """Bytes unpacked at MAP_BASE. The charset is not in this image."""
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
    met = b""
    if built["zone"] in (3, 4, 5):
        # Zones 3, 4, and 5 have meteor words ride in the zone file:
        # the main program has no room left for more tables. Header
        # +12/+13 is the blob's offset from MAP_BASE; zones 1 and 2
        # leave it zero.
        met = (gen_words.z3_blob() if built["zone"] == 3
               else gen_words.z4_blob() if built["zone"] == 4
               else gen_words.z5_blob())
        met_at = lesson_at + len(lessons)
        hdr[12] = met_at & 255
        hdr[13] = (met_at >> 8) & 255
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
    data = (bytes(hdr) + bytes(built["screen"]) + bytes(built["color"])
            + body + blob + lessons + met)
    if len(data) > 0x1800:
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
    seen = set([built["start"]])
    queue = deque([built["start"]])
    while queue:
        cur = queue.popleft()
        for dest in nodes[cur]["n"]:
            if dest == NONE:
                continue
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
    scored = [n for n in nodes if n["type"] in (LESSON, GAME, GATE)]
    passes = sorted(n["pass"] for n in scored)
    if passes != list(range(len(scored))):
        raise SystemExit("%s pass indexes are not the road" % built["name"])
    if any(n["pass"] != NONE for n in nodes if n["type"] in (START, TUNNEL)):
        raise SystemExit("%s start or tunnel is on the pass list" % built["name"])
    gate = next(n for n in nodes if n["type"] == GATE)
    if gate["pass"] != len(scored) - 1:
        raise SystemExit("%s gate is not the last stop" % built["name"])
    if built["chars"] > 256:
        raise SystemExit("%s uses %d characters" % (built["name"], built["chars"]))


def _scored(built):
    """The lesson, game, and gate nodes in road order (by pass index)."""
    return sorted(
        (n for n in built["nodes"] if n["type"] in (LESSON, GAME, GATE)),
        key=lambda n: n["pass"])


STOPS_PER_ZONE = 8          # must match constants.inc


def stop_inc(built_all):
    """src/gen/stops.inc: each zone's scored stops, in road order.

    The teacher review needs, per pass index, the stop kind (lesson /
    game / gate) and the lesson number, so the table is generated here
    from the same node list the map is built from. One block of
    STOPS_PER_ZONE bytes per zone, like prog_passed, so the same flat
    k = zone * STOPS_PER_ZONE + stop indexes both. The pad byte of a
    block is never read: stop_count bounds every loop.
    """
    lines = [
        "; Generated by tools/gen_map.py. Do not edit by hand.",
        "; The scored stops (lesson, game, gate) in road order, per zone.",
        "; stop_kind is the node type: lesson 1, game 2, gate 3. The number",
        "; is the lesson number for a lesson and 0 for a game or a gate.",
        "; One %d-byte block per zone, indexed by a flat k." % STOPS_PER_ZONE,
        "",
        "stop_count:",
    ]
    lines.append("        .byte " + ", ".join(
        str(len(_scored(b))) for b in built_all))
    for label, key in (("stop_kind", "type"), ("stop_num", "number")):
        lines.append("%s:" % label)
        for built in built_all:
            scored = _scored(built)
            row = [str(n[key]) for n in scored]
            row += ["0"] * (STOPS_PER_ZONE - len(row))
            lines.append("        .byte " + ", ".join(row))
    lines.append("")
    with open(os.path.join(ROOT, "src", "gen", "stops.inc"), "w") as fh:
        fh.write("\n".join(lines))


def main():
    gen = os.path.join(ROOT, "src", "gen")
    os.makedirs(gen, exist_ok=True)
    built_all = []
    for name in ("zone1", "zone2", "zone3", "zone4", "zone5"):
        path = os.path.join(ROOT, "maps", name + ".txt")
        built = build(path)
        check(built)
        data = pack(built)
        with open(os.path.join(gen, name + ".bin"), "wb") as fh:
            fh.write(data)
        with open(os.path.join(gen, name + ".chr"), "wb") as fh:
            fh.write(built["charset"])
        built_all.append(built)
        print("%s %s nodes=%d stops=%d bytes=%d chars=%d mc=%d start=%d" % (
            name, built["name"], len(built["nodes"]), built["stops"],
            len(data), built["chars"], built["mc"], built["start"]))
        for i, node in enumerate(built["nodes"]):
            print("  %d type=%d col=%d row=%d n=%s pass=%d" % (
                i, node["type"], node["col"], node["row"],
                node["n"], node["pass"]))
    stop_inc(built_all)
    if "--png" in sys.argv:
        shot = os.path.join(ROOT, "build", "shots")
        os.makedirs(shot, exist_ok=True)
        for built, fname in zip(built_all, (
                "zone1-art.png", "zone2-art.png", "zone3-art.png",
                "zone4-art.png", "zone5-art.png")):
            regs = {
                "d021": built["bg"], "d022": built["mc1"], "d023": built["mc2"],
                "d025": 0, "d026": 10, "spr": 14,
            }
            out = os.path.join(shot, fname)
            gen_mapart.save_png(
                out, built["rows"], built["colours"], built["style"],
                built["name"], regs, "START")
            print(out)


if __name__ == "__main__":
    main()
