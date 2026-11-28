"""Render the CueToCut play mark as an ICO without external image libraries."""

import struct
import sys
from pathlib import Path


def frame(size):
    bitmap = bytearray()
    mask = bytearray()
    mask_stride = ((size + 31) // 32) * 4
    for y in reversed(range(size)):
        row_mask = bytearray(mask_stride)
        for x in range(size):
            px, py = (x + 0.5) / size, (y + 0.5) / size
            dx = max(0, 0.19 - px, px - 0.81)
            dy = max(0, 0.19 - py, py - 0.81)
            if dx * dx + dy * dy > 0.14**2:
                bitmap.extend((0, 0, 0, 0))
                row_mask[x // 8] |= 1 << (7 - x % 8)
            elif px >= 0.38 and px <= 0.72 - abs(py - 0.5) * 1.5:
                bitmap.extend((63, 22, 32, 255))
            else:
                bitmap.extend((255, 168, 185, 255))
        mask.extend(row_mask)
    header = struct.pack("<IiiHHIIiiII", 40, size, 2 * size, 1, 32, 0, len(bitmap), 0, 0, 0, 0)
    return header + bitmap + mask


sizes = (16, 32, 48, 64)
payloads = [frame(size) for size in sizes]
directory = bytearray(struct.pack("<HHH", 0, 1, len(payloads)))
offset = 6 + 16 * len(payloads)
for size, payload in zip(sizes, payloads, strict=True):
    directory.extend(struct.pack("<BBBBHHII", size, size, 0, 0, 1, 32, len(payload), offset))
    offset += len(payload)
Path(sys.argv[1]).write_bytes(directory + b"".join(payloads))
