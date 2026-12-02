import sys
from pathlib import Path

src = Path("src/gen/color.bin")
dst = Path("src/gen/color_rle.inc")

data = src.read_bytes()
assert len(data) == 1000, "color.bin must be 1000 bytes"

pairs = []
i = 0
while i < len(data):
    val = data[i]
    run = 1
    while i + run < len(data) and data[i + run] == val and run < 255:
        run += 1
    pairs.append((run, val))
    i += run

pairs.append((0, 0))

rows = []
for j in range(0, len(pairs), 16):
    chunk = pairs[j:j + 16]
    vals = []
    for count, val in chunk:
        vals.append("$%02X" % count)
        vals.append("$%02X" % val)
    rows.append("\t.byte " + ",".join(vals))

dst.write_text("\n".join(rows) + "\n")

# Verify round-trip
out = bytearray()
for count, val in pairs:
    if count == 0:
        break
    out.extend([val] * count)

assert bytes(out) == data, "RLE round-trip mismatch: %d vs %d bytes" % (len(out), len(data))
packed = len(pairs) * 2
print("color_rle.inc: %d pairs, %d bytes (was %d)" % (len(pairs) - 1, packed, len(data)))
