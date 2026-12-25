#!/usr/bin/env python3
"""Lesson text for the zones that have maps.

The text is appended to that zone's packed file. A lesson is only
needed while its zone is loaded. Drills use the new keys. Lesson 5
and the gate use data/words.txt, which we wrote. No third-party list.

PC home row is a s d f j k l ; and C64 uses : for that same pinky key.
Zone 2 adds the top row in the same finger order as zone 1: index,
middle, ring, pinky. Zone 3 adds the bottom row in that same order.
Words use letters only, so both layouts share them. Zone 4 reviews the
home row again in capitals: the drills, the words, and the gate filler
all come out in capitals, which shift produces. Zone 5 is the number
row: each drill pairs the two keys one finger covers, digits are plain
on both layouts, and the lesson words and the gate text are number
strings. The gate repeats those words and the pinky key until it is
long enough for a one-minute test, and never past 240 characters.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import consts
import keys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REC = 10
FLAG_GATE = 1
MAX_LEN = 240
GATE_MIN = 160

# Zone 1 mirrors the home-row introduction. Zone 2 introduces the key
# above each of those, in the same order. Zone 3 introduces the bottom
# row, same finger order: index, middle, ring, pinky. The comma, the
# period, and the slash have the same plain characters on the PC and
# the C64 at those positions, so both layouts share the drill text.
PAIRS = {
    1: ("fj", "dk", "sl", "a;"),
    2: ("ru", "ei", "wo", "qp"),
    3: ("vm", "c,", "x.", "z/"),
    4: ("FJ", "DK", "SL", "A;"),
    # Zone 5 is the number row: each drill pairs the two keys one
    # finger covers. Digits are plain on both layouts, so the drills
    # are shared and the C64 pinky drill is the same pair.
    5: ("47", "38", "29", "10"),
}
C64_PINKY = {1: "a:", 2: "qp", 3: "z/", 4: "A:", 5: "10"}
# The gate's spice is the zone's pinky letter, never the punctuation.
GATE_PINKY = {1: ";", 2: "p", 3: "z", 4: "A", 5: "1"}
# Zone 4 reviews the home row in capitals: the drills and the zone 3
# words both come out in capitals, and the gate filler follows suit.
CAPS = {4}
# Zone 5's keys, in finger order: index, middle, ring, pinky. The
# lesson words and the gate text are built from these digits.
DIGITS = "47382910"
HOME = set("asdfjkl")
TOP = set("qwertyuiop")
BOTTOM = set("zxcvbnm")


def load_words():
    path = os.path.join(ROOT, "data", "words.txt")
    words = []
    for line in open(path):
        word = line.strip().lower()
        if word and word not in words:
            words.append(word)
    return words


def drill(pair):
    """Four of each key, then alternating groups, repeated to about 100.

    pair is two characters. The pattern stays under 110 so three copies
    still fit the lesson length limit.
    """
    left, right = pair[0], pair[1]
    once = " ".join([
        left * 4,
        right * 4,
        (left + right) * 4,
        (right + left) * 4,
        left + left + right + right + left + right,
    ])
    text = once
    while len(text) < 100 and len(text) + 1 + len(once) <= 110:
        text += " " + once
    return text


def words_for(letters, limit):
    chosen = []
    size = 0
    for word in load_words():
        if not set(word) <= letters:
            continue
        extra = len(word) if not chosen else len(word) + 1
        if size + extra > limit:
            continue
        chosen.append(word)
        size += extra
    if len(chosen) < 4:
        raise SystemExit("not enough words for %s" % "".join(sorted(letters)))
    return " ".join(chosen)


def digit_pool():
    """Number strings from zone 5's eight digits. Every two-digit pair
    in finger order, then six three-digit mixes, interleaved so a short
    cut still holds both lengths."""
    pairs = [a + b for a in DIGITS for b in DIGITS if a != b]
    trios = ["438", "729", "810", "374", "921", "280"]
    words = []
    for i in range(max(len(pairs), len(trios))):
        if i < len(pairs):
            words.append(pairs[i])
        if i < len(trios):
            words.append(trios[i])
    return words


def digits_for(limit):
    """Digit words up to limit characters, the shape words_for has."""
    chosen = []
    size = 0
    for word in digit_pool():
        extra = len(word) if not chosen else len(word) + 1
        if size + extra > limit:
            continue
        chosen.append(word)
        size += extra
    if len(chosen) < 4:
        raise SystemExit("not enough digit words")
    return " ".join(chosen)


def letters_for(zone):
    if zone == 1:
        return set(HOME)
    if zone == 2:
        return set(HOME) | set(TOP)
    # Zone 3 and the zone 4 review share every letter.
    return set(HOME) | set(TOP) | set(BOTTOM)


def gate_text(zone, pinky):
    """Long enough that a careful typist is still going at one minute."""
    if zone == 5:
        # Numbers only: the digit words, then a digit filler, because
        # the zone teaches the number row and nothing else.
        base = digits_for(80)
        spice = " " + (pinky * 3) + " " + pinky + " " + pinky * 2 + " "
        text = base
        while len(text) < GATE_MIN:
            text += spice + base
        return text[:MAX_LEN]
    base = words_for(letters_for(zone), 80)
    spice = " " + (pinky * 3) + " a" + pinky + " "
    if zone in CAPS:
        base = base.upper()
        # A capitals zone takes capitals filler too, not the plain " a".
        spice = spice.upper()
    text = base
    while len(text) < GATE_MIN:
        text += spice + base
    return text[:MAX_LEN]


def lesson_strings(zone):
    """Six pairs of (id, flags, pc, c64). Id 0 is the gate."""
    if zone not in PAIRS:
        raise SystemExit("no lessons for zone %d" % zone)
    pinky_pc = GATE_PINKY[zone]
    pinky_c64 = C64_PINKY[zone][1]
    out = []
    for index, pair in enumerate(PAIRS[zone]):
        pc = drill(pair)
        c64_pair = pair
        if index == 3:
            c64_pair = C64_PINKY[zone]
        c64 = drill(c64_pair)
        out.append((index + 1, 0, pc, c64))
    if zone == 5:
        words = digits_for(120)
    else:
        words = words_for(letters_for(zone), 120)
        if zone in CAPS:
            words = words.upper()
    out.append((5, 0, words, words))
    out.append((0, FLAG_GATE, gate_text(zone, pinky_pc), gate_text(zone, pinky_c64)))
    return out


def text_for(zone, lesson_id, layout):
    """One layout's string. lesson_id 0 is the gate. layout is 'pc' or 'c64'."""
    for ident, _flags, pc, c64 in lesson_strings(zone):
        if ident == lesson_id:
            return pc if layout == "pc" else c64
    raise SystemExit("no lesson %s in zone %d" % (lesson_id, zone))


def blob(zone, base):
    """Directory plus strings. Offsets are from MAP_BASE, so base is where
    this blob will sit in the unpacked image."""
    items = lesson_strings(zone)
    directory = 1 + len(items) * REC
    raw = bytearray([len(items)])
    cursor = base + directory
    body = bytearray()
    for ident, flags, pc, c64 in items:
        for text in (pc, c64):
            if not text or len(text) > MAX_LEN:
                raise SystemExit("lesson %s zone %d is %d" % (ident, zone, len(text)))
        rec = bytearray(REC)
        rec[0] = ident
        rec[1] = flags
        rec[2] = cursor & 255
        rec[3] = (cursor >> 8) & 255
        rec[4] = len(pc) & 255
        rec[5] = 0
        cursor += len(pc)
        rec[6] = cursor & 255
        rec[7] = (cursor >> 8) & 255
        rec[8] = len(c64) & 255
        rec[9] = 0
        cursor += len(c64)
        raw += rec
        body += pc.encode("ascii")
        body += c64.encode("ascii")
    return bytes(raw) + bytes(body)


def grade(typed, correct, errors, seconds, zone):
    """Integer grading, the same truncating division the 6502 uses.

    Gross WPM is characters / 5 / minutes, which is (typed * 12) / seconds.
    A mistake changes accuracy only. Accuracy is correct / typed even
    when the clock is still stopped. A star needs both the gross WPM
    and the accuracy for that star. errors is accepted so callers can
    keep the old argument list; it is not part of the score.
    """
    del errors
    if typed <= 0:
        return {"gross": 0, "acc": 0, "stars": 0}
    acc = (correct * 100) // typed
    if seconds <= 0:
        gross = 0
    else:
        gross = (typed * 12) // seconds
    stars = 0
    c = consts.load()
    if zone <= 1:
        z = 1
    elif zone >= 8:
        z = 8
    else:
        z = zone
    prefix = "Z%d_" % z
    ladder = (
        (3, c[prefix + "STAR3_WPM"], c[prefix + "STAR3_ACC"]),
        (2, c[prefix + "STAR2_WPM"], c[prefix + "STAR2_ACC"]),
        (1, c[prefix + "PASS_WPM"], c[prefix + "PASS_ACC"]),
    )
    for count, wpm, need in ladder:
        if gross >= wpm and acc >= need:
            stars = count
            break
    return {"gross": gross, "acc": acc, "stars": stars}


def _check():
    built = keys.build()
    tables = keys.matrix_tables(built["keys"], built["c"])
    plain = {
        "pc": set(tables["pc_plain"]),
        "c64": set(tables["c64_plain"]),
    }
    for zone in (1, 2, 3, 4, 5):
        for ident, _flags, pc, c64 in lesson_strings(zone):
            for layout, text in (("pc", pc), ("c64", c64)):
                # A capital is legal when its lowercase letter is on
                # that layout: shift produces the capital.
                missing = [ch for ch in text
                           if ord(ch) not in plain[layout]
                           and ord(ch.lower()) not in plain[layout]]
                if missing:
                    raise SystemExit(
                        "zone %d lesson %s %s missing %s" % (
                            zone, ident, layout, "".join(sorted(set(missing)))))
            print("zone %d id %s pc %d c64 %d" % (zone, ident, len(pc), len(c64)))


if __name__ == "__main__":
    _check()
