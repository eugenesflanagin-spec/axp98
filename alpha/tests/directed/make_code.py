#!/usr/bin/env python3
# axp98 - turns guest.s into a C header
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'asm'))
from axpasm import Assembler

CODE, HOST = 0x20000000, 0x30000000


def main():
    with open(os.path.join(HERE, 'guest.s'), encoding='ascii') as f:
        obj = Assembler('HOST = %d\n' % HOST + f.read(), 'guest.s').link({'text': CODE})
    text = obj.sections['text']
    out = ['/* made by make_code.py */', '#define GUEST_CODE %#xull' % CODE, '#define HOST %#xull' % HOST]
    out += ['#define G_%s %#xull' % kv for kv in sorted(obj.symbols.items())]
    words = struct.unpack('<%dI' % (len(text) // 4), text)
    out.append('static const uint32_t guest_code[] = { %s };' % ', '.join('%#x' % w for w in words))
    with open(sys.argv[1], 'w', encoding='ascii') as f:
        f.write('\n'.join(out) + '\n')


if __name__ == '__main__':
    main()
