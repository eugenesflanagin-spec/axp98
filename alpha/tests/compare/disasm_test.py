#!/usr/bin/env python3
# axp98 - test of the engine's disassembler with our assembler
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
"""disasm_test.py CASERUN     Two checks: the text of every known encoding assembles back to the same word, and the
disassembler knows exactly the function codes that the manual's tables list."""
import os
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'asm'))
import axpasm
import test_asm

PC = 0x1000


def disassemble(caserun, words):
    r = subprocess.run([caserun, '--disasm'], input=struct.pack('<%dI' % len(words), *words), stdout=subprocess.PIPE)
    if r.returncode == 3:
        return None
    return r.stdout.decode().splitlines()


def main():
    caserun = sys.argv[1]
    words = [w for _, w in list(test_asm.table()) + test_asm.WORDS]
    texts = disassemble(caserun, words)
    if texts is None:
        print('disassembler: not in this build')
        return 0
    bad = 0
    for w, t in zip(words, texts):
        op, want = w >> 26, w
        text = t.replace('jcr ', 'jsr_coroutine ')
        if op == 0x1A:                       # the text leaves the hint out
            text += ', %d' % (w & 0x3FFF)
        try:
            got = axpasm.encode(' '.join(text.split()), PC)
        except axpasm.AsmError as e:
            got = str(e)
        if got != want and not t.startswith('.long') or t.startswith('.long') and op != 0:
            bad += 1
            print('disassembler: %08x is shown as "%s"%s' % (w, t, '' if isinstance(got, str) else
                                                             ', which is %08x' % got))
    known = {(w >> 26, w >> 5 & (0x7F if w >> 26 in (0x10, 0x11, 0x12, 0x13, 0x1C) else 0x7FF)) for w in words
             if w >> 26 in (0x10, 0x11, 0x12, 0x13, 0x14, 0x15, 0x16, 0x17, 0x1C)}
    probe = [(op, fn) for op in (0x10, 0x11, 0x12, 0x13, 0x1C) for fn in range(0x80)]
    probe += [(op, fn) for op in (0x14, 0x15, 0x16, 0x17) for fn in range(0x800)]
    for (op, fn), t in zip(probe, disassemble(caserun, [op << 26 | 31 << 21 | 31 << 16 | fn << 5 | 3
                                                       for op, fn in probe])):
        if ((op, fn) in known) == t.startswith('.long'):
            bad += 1
            print('disassembler: %02x.%03x is shown as "%s"' % (op, fn, t))
    print('disassembler: %d encodings, %d function codes, %d wrong' % (len(words), len(probe), bad))
    return bad != 0


if __name__ == '__main__':
    sys.exit(main())
