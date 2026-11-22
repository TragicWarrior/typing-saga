"""Read plain NAME = number lines from src/constants.inc."""

import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INC = os.path.join(ROOT, "src", "constants.inc")


def load():
    out = {}
    for line in open(INC):
        line = line.split(";")[0]
        match = re.match(
            r"\s*([A-Z][A-Z0-9_]*)\s*=\s*(\$[0-9A-Fa-f]+|\d+)\s*$", line)
        if not match:
            continue
        raw = match.group(2)
        if raw.startswith("$"):
            out[match.group(1)] = int(raw[1:], 16)
        else:
            out[match.group(1)] = int(raw)
    return out
