#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""Write known.json: what clean.py must not find.

    make_known.py NEETAN_CHECKOUT > known.json

It reads Neetan (https://github.com/neetandev/neetan) at commit fe9cca4 and
writes checksums only: of the original ROMs in Neetan's own list, of its font
and drum files, and of short pieces of the font, the drums and the four byte
tables that patch E6 deletes. The first byte or two of a piece are written
openly, so that a search is fast.
"""

import hashlib
import json
import os
import re
import sys

COMMIT = "fe9cca4736f3090c93dc55ef7bda036915142ae6"
MACHINE = "crates/machine_98/src/"
SIZES = {"KIB_16": 0x4000, "KIB_32": 0x8000, "FLASH_ROM_SIZE": 0x80000}
FILES = (("neetan-font", "utils/bios/fonts"), ("neetan-drums", "utils/rhythm"))


def read(root, name):
    with open(os.path.join(root, name), "rb") as source:
        return source.read()


def original_roms(text):
    """[(name, size, BLAKE3)] from Neetan's rom.rs."""
    found = []
    for name, digest, size in re.findall(
            r'const (\w+): Chip = Chip \{\s*digest: "([0-9a-f]{64})",\s*'
            r"size: (\w+),", text):
        found.append((name, SIZES.get(size) or int(size, 0), digest))
    for name, digest in re.findall(r'const (\w+): &str = "([0-9a-f]{64})";',
                                   text):
        size = 0x4000 if name.startswith("SOUND") else \
            0x46800 if name.startswith("FONT") else 0x30000
        found.append((name, size, digest))
    listed = set(re.findall(r'"([0-9a-f]{64})"', text))
    if {digest for _, _, digest in found} != listed:
        raise SystemExit("make_known.py: rom.rs has another form than expected")
    return found


def window(data, first):
    return {"first": data[:first].hex(), "length": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}


def table_windows(text):
    """Pieces of the four tables. A piece never begins with 00: long runs of
    zeros would make the search slow."""
    tables = re.findall(r"const F_BIOS_" r"BYTES_\w+: \[u8; \d+\] = \[(.*?)\];",
                        text, re.S)
    if len(tables) != 4:
        raise SystemExit("make_known.py: memory.rs has not four tables")
    found = []
    for table in tables:
        data = bytes(int(n, 16) for n in re.findall(r"0x(\w\w)", table))
        if len(data) == 8:
            data = data.lstrip(b"\0")
            found.append(window(data, 1))
        else:
            found += [window(data[at:at + 16], 1) for at in (0, 8, 16)]
    return found


def spread(data, begin, end, length, count):
    """`count` pieces with many different bytes, evenly spread."""
    found, step = [], (end - begin) // count
    for part in range(count):
        places = range(begin + part * step,
                       min(begin + (part + 1) * step, end) - length, length)
        best = max(places, key=lambda at: (len(set(data[at:at + length])),
                                           data[at] not in (0, 0xFF)))
        found.append(window(data[best:best + length], 2))
    return found


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    root = sys.argv[1]
    files = {}
    for rule, folder in FILES:
        for name in sorted(os.listdir(os.path.join(root, folder))):
            if name != "LICENSE-0BSD":
                data = read(root, folder + "/" + name)
                files[hashlib.sha256(data).hexdigest()] = rule
    memory = read(root, MACHINE + "memory.rs").decode()
    font = read(root, "utils/bios/fonts/font.rom")
    drums = read(root, "utils/rhythm/rhythm.bin")
    json.dump({
        "$comment": "axp98 is Copyright (C) 2026 by Eugene Flanagin. "
                    "Licensed under LGPL-2.1-or-later. The checksums and "
                    "pieces in this list were taken from the source below.",
        "format": 1,
        "source": "Neetan, Copyright (c) Nils Hasenbanck, BSD-3-Clause, "
                  "https://github.com/neetandev/neetan, commit " + COMMIT,
        "made_by": "make_known.py",
        "original_roms": [
            {"name": name, "size": size, "blake3": digest} for name, size,
            digest in original_roms(read(root, MACHINE + "rom.rs").decode())],
        "files": files,
        "windows": {
            "f-bios-bytes": table_windows(memory),
            # The kanji, from row 30h on. The rows before them have lines and
            # simple signs that look the same in many fonts.
            "neetan-font": spread(font, 0x1800 + 15 * 3072, len(font), 64, 32),
            "neetan-drums": spread(drums, 0, len(drums), 32, 16)},
    }, sys.stdout, indent=1)
    print()


if __name__ == "__main__":
    main()
