#!/usr/bin/env python3
"""Encode and decode a student file, and walk a d64 for the tests.

v2 is 272 bytes with the sound flag at +271; v1 is the old 271-byte
shape with no sound flag. Both take two 1541 blocks. tools/vicetest.py
reads the image directly: this VICE's c1541 `read` opens PRG files
only and returns FILE NOT FOUND for a SEQ .TS. `extract` does copy
the bytes, and the directory parser checks them.

Offsets match STU_VER in src/constants.inc.
"""

import os
import sys

STU_SIZE = 272
STU_SIZE_V1 = 271
STU_HDR = 77


def encode(doc):
    """Build a student file. Missing lists are zeros. The default is
    v2, 272 bytes with the sound flag at +271 (1, on). ver 1 keeps the
    old 271-byte shape and carries no sound flag."""
    ver = doc.get("ver", 2) & 255
    size = STU_SIZE_V1 if ver == 1 else STU_SIZE
    buf = bytearray(size)
    buf[0] = ver
    buf[1] = doc.get("layout", 0) & 255
    buf[2] = doc.get("zone", 1) & 255
    buf[3] = doc.get("node", 0xFF) & 255
    buf[4] = doc.get("open", 1) & 255
    _put(buf, 5, doc.get("passed"), 8)
    _put(buf, 13, doc.get("stars"), 64)
    _put(buf, 77, doc.get("wpm"), 64)
    _put(buf, 141, doc.get("acc"), 64)
    _put(buf, 205, doc.get("keys"), 64)
    sessions = doc.get("sessions", 0) & 0xFFFF
    buf[269] = sessions & 255
    buf[270] = (sessions >> 8) & 255
    if size == STU_SIZE:
        buf[271] = doc.get("sound", 1) & 255
    return bytes(buf)


def decode(blob):
    """Return the fields. A blob two bytes longer is treated as a load
    address plus the file, which is what a PRG read would look like.
    v1 files are 271 bytes and carry no sound flag: they read as on."""
    data = bytes(blob)
    if len(data) in (STU_SIZE + 2, STU_SIZE_V1 + 2):
        data = data[2:]
    if len(data) == STU_SIZE_V1:
        sound = 1
    elif len(data) == STU_SIZE:
        sound = data[271]
    else:
        raise ValueError("student file is %d bytes" % len(data))
    return {
        "ver": data[0],
        "layout": data[1],
        "zone": data[2],
        "node": data[3],
        "open": data[4],
        "passed": list(data[5:13]),
        "stars": list(data[13:77]),
        "wpm": list(data[77:141]),
        "acc": list(data[141:205]),
        "keys": list(data[205:269]),
        "sessions": data[269] + 256 * data[270],
        "sound": sound,
    }


def _put(buf, offset, values, count):
    if not values:
        return
    for index, value in enumerate(values[:count]):
        buf[offset + index] = value & 255


def _track_sizes():
    sizes = []
    for track in range(1, 36):
        if track <= 17:
            sizes.append(21)
        elif track <= 24:
            sizes.append(19)
        elif track <= 30:
            sizes.append(18)
        else:
            sizes.append(17)
    return sizes


def sector_offset(track, sector):
    sizes = _track_sizes()
    offset = 0
    for index in range(track - 1):
        offset += sizes[index] * 256
    return offset + sector * 256


def entries(image):
    """Directory entries. Type 0 is an empty slot and is skipped."""
    bam = image[sector_offset(18, 0):sector_offset(18, 0) + 256]
    track, sector = bam[0], bam[1]
    found = []
    guard = 0
    while track != 0 and guard < 20:
        guard += 1
        off = sector_offset(track, sector)
        block = image[off:off + 256]
        nxt_t, nxt_s = block[0], block[1]
        for slot in range(8):
            ent = block[slot * 32:(slot + 1) * 32]
            kind = ent[2]
            if kind == 0:
                continue
            raw = ent[5:21]
            cut = raw.find(0xA0)
            if cut < 0:
                cut = 16
            found.append({
                "type": kind,
                "track": ent[3],
                "sector": ent[4],
                "name": raw[:cut].decode("latin1"),
                "name_off": off + slot * 32 + 5,
            })
        track, sector = nxt_t, nxt_s
    return found


def read_chain(image, track, sector):
    """Follow a 1541 file chain. The last sector's second byte is the
    index of the last payload byte."""
    data = bytearray()
    guard = 0
    while guard < 80:
        guard += 1
        block = image[sector_offset(track, sector):][:256]
        nxt_t, nxt_s = block[0], block[1]
        if nxt_t == 0:
            if nxt_s >= 2:
                data += block[2:nxt_s + 1]
            break
        data += block[2:]
        track, sector = nxt_t, nxt_s
    return bytes(data)


def read_named(path, name):
    image = open(path, "rb").read()
    hits = [item for item in entries(image) if item["name"] == name]
    if len(hits) != 1:
        raise SystemExit("found %d files named %s" % (len(hits), name))
    return read_chain(image, hits[0]["track"], hits[0]["sector"])


def rename_entry(path, old, new):
    """Patch one directory name and leave the type and chain alone.

    c1541 rename on this VICE opens the file as a PRG, so a SEQ .TS
    comes back FILE NOT FOUND. The directory bytes are the same change
    DOS would make.
    """
    image = bytearray(open(path, "rb").read())
    new_b = new.encode("latin1")
    if not 1 <= len(new_b) <= 16:
        raise ValueError(new)
    hits = [item for item in entries(image) if item["name"] == old]
    if len(hits) != 1:
        raise SystemExit("rename found %d entries named %s" % (len(hits), old))
    off = hits[0]["name_off"]
    image[off:off + 16] = new_b + bytes([0xA0] * (16 - len(new_b)))
    open(path, "wb").write(image)


def _self_check():
    blob = encode({
        "ver": 2, "layout": 1, "zone": 2, "node": 4, "open": 3,
        "passed": [7], "stars": [2], "wpm": [36], "acc": [97],
        "keys": [0, 1], "sessions": 3,
    })
    got = decode(blob)
    if got["ver"] != 2 or got["zone"] != 2 or got["passed"][0] != 7:
        raise SystemExit("round trip header failed")
    if got["wpm"][0] != 36 or got["acc"][0] != 97 or got["stars"][0] != 2:
        raise SystemExit("round trip scores failed")
    if got["sessions"] != 3 or got["keys"][1] != 1 or got["layout"] != 1:
        raise SystemExit("round trip tail failed")
    if got["sound"] != 1:
        raise SystemExit("round trip sound failed")
    if len(blob) != STU_SIZE or STU_HDR != 77:
        raise SystemExit("size")
    if decode(encode({"sound": 0}))["sound"] != 0:
        raise SystemExit("sound off failed")
    # v1 keeps the old 271-byte shape and reads as sound on.
    blob1 = encode({"ver": 1, "sessions": 3})
    got1 = decode(blob1)
    if len(blob1) != STU_SIZE_V1 or got1["ver"] != 1 or got1["sound"] != 1:
        raise SystemExit("v1 round trip failed")
    print("student.py round trip ok")


if __name__ == "__main__":
    _self_check()
    if len(sys.argv) == 3:
        raw = read_named(sys.argv[1], sys.argv[2])
        print(len(raw), decode(raw))
