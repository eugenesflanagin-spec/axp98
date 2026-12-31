# SPDX-License-Identifier: LGPL-2.1-or-later
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
"""BLAKE3 in plain Python, only for this check.

Neetan's list of original ROMs is in BLAKE3, and Python has no BLAKE3 of its
own. Written from the specification of the BLAKE3 authors,
https://github.com/BLAKE3-team/BLAKE3-specs. About 0.5 MB a second, so
clean.py asks only for files that have the size of a ROM.
"""

import struct

IV = (0x6A09E667, 0xBB67AE85, 0x3C6EF372, 0xA54FF53A,
      0x510E527F, 0x9B05688C, 0x1F83D9AB, 0x5BE0CD19)
ORDER = (2, 6, 3, 10, 7, 0, 4, 13, 1, 11, 12, 5, 9, 14, 15, 8)
CHUNK_START, CHUNK_END, PARENT, ROOT = 1, 2, 4, 8
MASK = 0xFFFFFFFF


def _schedule():
    """The places of the 16 message words in each of the seven rounds."""
    rounds, row = [], list(range(16))
    for _ in range(7):
        rounds.append(tuple(row))
        row = [row[place] for place in ORDER]
    return rounds


ROUNDS = _schedule()
MIXES = ((0, 4, 8, 12), (1, 5, 9, 13), (2, 6, 10, 14), (3, 7, 11, 15),
         (0, 5, 10, 15), (1, 6, 11, 12), (2, 7, 8, 13), (3, 4, 9, 14))


def _compress(chain, block, counter, length, flags):
    words = struct.unpack("<16I", block.ljust(64, b"\0"))
    v = list(chain) + [IV[0], IV[1], IV[2], IV[3], counter & MASK,
                       counter >> 32 & MASK, length, flags]
    for places in ROUNDS:
        at = 0
        for a, b, c, d in MIXES:
            va, vb, vc = v[a], v[b], v[c]
            va = va + vb + words[places[at]] & MASK
            x = v[d] ^ va
            x = x >> 16 | x << 16 & MASK
            vc = vc + x & MASK
            vb ^= vc
            vb = vb >> 12 | vb << 20 & MASK
            va = va + vb + words[places[at + 1]] & MASK
            x ^= va
            x = x >> 8 | x << 24 & MASK
            vc = vc + x & MASK
            vb ^= vc
            v[a], v[b], v[c], v[d] = va, vb >> 7 | vb << 25 & MASK, vc, x
            at += 2
    return [v[i] ^ v[i + 8] for i in range(8)]


def _chunk(data, counter, root):
    chain = IV
    blocks = [data[at:at + 64] for at in range(0, len(data), 64)] or [b""]
    for number, block in enumerate(blocks):
        flags = CHUNK_START if number == 0 else 0
        if number == len(blocks) - 1:
            flags |= CHUNK_END | root
        chain = _compress(chain, block, counter, len(block), flags)
    return chain


def _tree(data, counter, root):
    if len(data) <= 1024:
        return _chunk(data, counter, root)
    left = 1024                     # the largest power of two that leaves some
    while left * 2 < len(data):
        left *= 2
    pair = _tree(data[:left], counter, 0) + \
        _tree(data[left:], counter + left // 1024, 0)
    return _compress(IV, struct.pack("<16I", *pair), 0, 64, PARENT | root)


def hexdigest(data):
    """BLAKE3 of `data`, 32 bytes, in hexadecimal digits."""
    return struct.pack("<8I", *_tree(bytes(data), 0, ROOT)).hex()
