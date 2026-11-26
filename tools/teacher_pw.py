#!/usr/bin/env python3
"""Encode and check a v1 TEACHER.PW file.

The file is 16 bytes: a version, a length, the 12 folded password bytes
walked with a running add, a sum check over the first 14 bytes, a zero.
tools/vicetest.py reads the image directly and feeds the bytes back
through check. The offsets match PW_* in src/constants.inc.
"""

import sys

PW_VER = 1
PW_MIN = 4
PW_MAX = 12
PW_FILE_SIZE = 16
PW_KEY = 0xA7
PW_STEP = 29
PW_BASE = 11
PW_SUM_OFF = 14


def _fold(ch):
    code = ord(ch)
    if 0x61 <= code <= 0x7A:
        return code - 0x20
    return code


def encode(password):
    """Build a 16-byte file. Letters are folded up first."""
    folded = [_fold(ch) for ch in password]
    if not PW_MIN <= len(folded) <= PW_MAX:
        raise ValueError("password is %d letters" % len(folded))
    count = len(folded)
    buf = bytearray(PW_FILE_SIZE)
    buf[0] = PW_VER
    buf[1] = count
    for i in range(PW_MAX):
        p = folded[i] if i < count else 0x20
        buf[2 + i] = ((p ^ PW_KEY) + (PW_STEP * i + PW_BASE)) & 255
    buf[PW_SUM_OFF] = sum(buf[:PW_SUM_OFF]) & 255
    buf[PW_SUM_OFF + 1] = 0
    return bytes(buf)


def check(blob, password):
    """True when the file is a valid v1 and names this password.

    A 18-byte blob is a load address plus the file, which is what a PRG
    read would look like.
    """
    data = bytes(blob)
    if len(data) == PW_FILE_SIZE + 2:
        data = data[2:]
    if len(data) != PW_FILE_SIZE:
        return False
    if data[0] != PW_VER:
        return False
    if data[PW_SUM_OFF] != sum(data[:PW_SUM_OFF]) & 255:
        return False
    return data[1:PW_SUM_OFF] == encode(password)[1:PW_SUM_OFF]


def _self_check():
    for pw in ("ABCD", "MR. SMITH 12", "ABCDEFGHIJ12"):
        blob = encode(pw)
        if len(blob) != PW_FILE_SIZE:
            raise SystemExit("size %d for %r" % (len(blob), pw))
        if not check(blob, pw):
            raise SystemExit("round trip failed for %r" % pw)
        if check(blob, "ABCE"):
            raise SystemExit("ABCE matched %r" % pw)
        for off in (5, PW_SUM_OFF, 0):
            bad = bytearray(blob)
            bad[off] ^= 0xFF
            if check(bytes(bad), pw):
                raise SystemExit("tampered byte %d matched %r" % (off, pw))
    print("teacher_pw.py round trip ok")


if __name__ == "__main__":
    _self_check()
    if len(sys.argv) == 3:
        import student
        blob = student.read_named(sys.argv[1], sys.argv[2])
        print(len(blob))
