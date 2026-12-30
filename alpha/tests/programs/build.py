#!/usr/bin/env python3
# axp98 - builds and checks the free Alpha NT test programs
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
"""build.py OUTDIR [--check] [--engine PE_RUN]

Writes hello.exe, reloc.exe and callback.exe. With --check each one is also run under qemu-alpha, at its own
base address and at two others, with the Windows functions replaced by shims.s. --engine runs them with our loader
and engine, at the preferred address and relocated.
"""
import os
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'asm'))
from axpasm import Assembler
from axpimage import R, W, X, Image, Segment, load_pe, pe_bytes, write_elf

PROGRAMS = {'hello': b'Hello from Alpha\r\n', 'reloc': b'Relocated line 1\r\nRelocated line 2\r\n',
            'callback': b'Sorted: 123456789\r\n'}


def read(name):
    with open(os.path.join(HERE, name + '.s'), encoding='ascii') as f:
        return f.read()


def linux_image(pe, base):
    """The PE program at 'base' plus the shims, as one image for qemu-alpha."""
    image, imports, _ = load_pe(pe, base)
    shims = Assembler(read('shims'), 'shims.s').link({'text': 0x08000000, 'data': 0x08010000})
    mem = bytearray(image.segments[0].data)
    for _, name, slot in imports:
        struct.pack_into('<I', mem, slot - base, shims.symbols[name])
    struct.pack_into('<I', shims.sections['data'], shims.symbols['program_entry'] - 0x08010000, image.entry)
    return Image([Segment(0x08000000, shims.sections['text'], prot=R | X),
                  Segment(0x08010000, shims.sections['data'], prot=R | W),
                  Segment(base, mem, prot=R | W | X)], shims.symbols['start'])


def main():
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    bad = runs = 0
    engine = sys.argv[sys.argv.index('--engine') + 1] if '--engine' in sys.argv else None
    for name, want in PROGRAMS.items():
        pe = pe_bytes(read(name), name=name + '.s')
        with open(os.path.join(out, name + '.exe'), 'wb') as f:
            f.write(pe)
        for how in ((), ('--relocate',)) if engine else ():
            r = subprocess.run([engine, *how, os.path.join(out, name + '.exe')], stdout=subprocess.PIPE, timeout=20)
            runs += 1
            if r.returncode or r.stdout != want:
                bad += 1
                print('%s in the engine %s: exit code %d, output %r' % (name, ''.join(how), r.returncode, r.stdout))
        for base in (0x00400000, 0x10000000, 0x20540000) if '--check' in sys.argv else ():
            path = os.path.join(out, '%s-%x.elf' % (name, base))
            write_elf(linux_image(pe, base), path)
            r = subprocess.run(['qemu-alpha', path], stdout=subprocess.PIPE, timeout=20)
            runs += 1
            if r.returncode or r.stdout != want:
                bad += 1
                print('%s at %#x: exit code %d, output %r' % (name, base, r.returncode, r.stdout))
    print('test programs: %d built, %d runs, %d wrong' % (len(PROGRAMS), runs, bad))
    return bad != 0


if __name__ == '__main__':
    sys.exit(main())
