"""List 2D Q4_K offsets from a trusted local GGUF v3 without reading weights."""

import struct
import sys


def tensors(file):
    def number(code="Q"):
        return struct.unpack("<" + code, file.read(struct.calcsize("<" + code)))[0]

    def string():
        return file.read(number()).decode()

    def skip(kind, count=1):
        if kind == 8:
            for _ in range(count):
                file.seek(number(), 1)
        elif kind == 9:
            for _ in range(count):
                skip(number("I"), number())
        else:
            file.seek(count * (1, 1, 2, 2, 4, 4, 4, 1, 0, 0, 8, 8, 8)[kind], 1)

    if file.read(4) != b"GGUF" or number("I") != 3:
        raise ValueError("Expected GGUF version 3")
    total, fields = number(), number()
    alignment = 32
    for _ in range(fields):
        name, kind = string(), number("I")
        if name == "general.alignment" and kind == 4:
            alignment = number("I")
        else:
            skip(kind)
    rows = []
    for _ in range(total):
        name = string()
        dims = [number() for _ in range(number("I"))]
        kind, offset = number("I"), number()
        if kind == 12 and len(dims) == 2:
            rows.append((name, *dims, offset))
    start = (file.tell() + alignment - 1) // alignment * alignment
    for name, k, n, offset in rows:
        yield name, k, n, start + offset


if __name__ == "__main__":
    with open(sys.argv[1], "rb") as model:
        for tensor in tensors(model):
            print(*tensor)
