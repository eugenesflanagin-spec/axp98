#!/usr/bin/env python3
# axp98 - directed tests with expected values worked out from the manual
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
"""directed.py --work DIR [--caserun PATH]

Every test runs under qemu-alpha, which checks the expected values, and in our engine if --caserun is given.
A register or memory quadword that a test does not mention must keep its value. r16 points at scratch memory.
"""
import argparse
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'compare'))
from engines import (MEM_MID, MEM_SIZE, SIGBUS, SIGFPE, SIGILL, SIGNAMES, SIGSEGV, SIGTRAP, Case, Engines)
from axpasm import Assembler

M64 = (1 << 64) - 1
SCRATCH = 'scratch'                       # in expected values: (SCRATCH, n) is r16 + n
CODE = 'code'                             # (CODE, n): address of instruction n of the test
BAD = 0x7F000000                          # never mapped
END, TRAP, FAULT, ILLEGAL = SIGTRAP, SIGFPE, SIGSEGV, SIGILL
BYTES = bytes(range(0x80, 0x80 + 32))     # memory for the unaligned tests: every byte differs, all are negative


class Test:
    def __init__(self, name, code, regs=None, want=None, mem=None, want_mem=None, stop=END, at=None, cpu='ev67',
                 only=None, note=False):
        self.note = note                  # a difference is worth knowing but no failure
        self.name, self.stop, self.at, self.cpu, self.only = name, stop, at, cpu, only
        obj = Assembler(code.replace('|', '\n'), name).link({'text': 0})
        text = obj.sections['text']
        self.words = list(struct.unpack('<%dI' % (len(text) // 4), text))
        self.regs, self.want = regs or {}, want or {}
        self.mem, self.want_mem = mem or {}, want_mem or {}

    def case(self):
        r = [0x1111000000000000 + i * 0x01010101 for i in range(31)]
        f = [0x3FF0000000000000 + (i << 40) for i in range(31)]
        for k, v in self.regs.items():
            (r if k[0] == 'r' else f)[int(k[1:])] = v & M64
        m = bytearray(b'\xA5' * MEM_SIZE)
        for off, v in self.mem.items():
            data = v if isinstance(v, bytes) else struct.pack('<Q', v & M64)
            m[MEM_MID + off:MEM_MID + off + len(data)] = data
        return Case(self.words, r, f, mem=m, bases={16: MEM_MID}, name=self.name)

    def check(self, case, res):
        def real(v):
            if isinstance(v, tuple):
                return (res.mem_addr + MEM_MID if v[0] == SCRATCH else res.code_addr) + v[1] * \
                    (1 if v[0] == SCRATCH else 4)
            return v & M64
        bad = []
        if res.sig != self.stop:
            bad.append('stopped by %s, expected %s' % (SIGNAMES.get(res.sig, res.sig), SIGNAMES[self.stop]))
        at = len(self.words) if self.at is None else self.at
        pc = (res.code_addr + 4 * res.pc) & M64
        if at == BAD and pc != BAD or at != BAD and res.pc != at:
            bad.append('stopped at instruction %d, expected %d' % (res.pc, at))
        r, f = list(case.r), list(case.f)
        r[16] = res.mem_addr + MEM_MID
        for k, v in self.want.items():
            (r if k[0] == 'r' else f)[int(k[1:])] = real(v)
        for i in range(31):
            if res.r[i] != r[i]:
                bad.append('r%d = %016x, expected %016x' % (i, res.r[i], r[i]))
            if res.f[i] != f[i]:
                bad.append('f%d = %016x, expected %016x' % (i, res.f[i], f[i]))
        m = bytearray(case.mem)
        for off, v in self.want_mem.items():
            data = v if isinstance(v, bytes) else struct.pack('<Q', v & M64)
            m[MEM_MID + off:MEM_MID + off + len(data)] = data
        if res.mem != bytes(m):
            i = next(i for i in range(MEM_SIZE) if res.mem[i] != m[i]) & ~7
            bad.append('memory at %+d = %s, expected %s' % (i - MEM_MID, res.mem[i:i + 8].hex(), m[i:i + 8].hex()))
        if res.zero:
            bad.append('r31 or f31 is not zero')
        return bad


def sext(v, bits):
    return v - (1 << bits) if v >> (bits - 1) & 1 else v


def unaligned():
    """The sequences of sections 4.6.2 and 4.6.4 at all eight alignments, on a CPU without byte instructions"""
    mem = {0: BYTES}
    for x in range(8):
        def at(n, first=x):
            return int.from_bytes(BYTES[first:first + n], 'little')

        def quad(first):
            return int.from_bytes(BYTES[first & ~7:(first & ~7) + 8], 'little')
        ea = {'r3': (SCRATCH, x)}
        for s, n, last in (('w', 2, 1), ('l', 4, 3), ('q', 8, 7)):
            code = 'ldq_u r1, {0}(r16)|ldq_u r2, {1}(r16)|lda r3, {0}(r16)|ext{2}l r1, r3, r1|ext{2}h r2, r3, r2' \
                   '|bis r2, r1, r1'.format(x, x + last, s)
            # the high part: what lies in the second quadword, zero when the first one has everything
            second = quad(x + last)
            shift = 8 * (8 - x & 7)
            high = second << shift & ((1 << 8 * n) - 1) & M64
            want = dict(ea, r1=at(n), r2=high)
            yield Test('load %s unaligned +%d' % (s, x), code, want=want, mem=mem, cpu='ev4')
            if s == 'l':
                yield Test('load signed l unaligned +%d' % x, code + '|addl r31, r1, r1',
                           want=dict(want, r1=sext(at(4), 32)), mem=mem, cpu='ev4')
            value = 0x0123456789ABCDEF
            after = bytearray(BYTES)
            after[x:x + n] = (value & ((1 << 8 * n) - 1)).to_bytes(n, 'little')
            store = 'lda r6, {0}(r16)|ldq_u r2, {1}(r16)|ldq_u r1, {0}(r16)|ins{2}h r5, r6, r4|ins{2}l r5, r6, r3' \
                    '|msk{2}h r2, r6, r2|msk{2}l r1, r6, r1|bis r2, r4, r2|bis r1, r3, r1|stq_u r2, {1}(r16)' \
                    '|stq_u r1, {0}(r16)|clr r1|clr r2|clr r3|clr r4'.format(x, x + last, s)
            yield Test('store %s unaligned +%d' % (s, x), store, regs={'r5': value},
                       want={'r1': 0, 'r2': 0, 'r3': 0, 'r4': 0, 'r6': (SCRATCH, x)}, mem=mem,
                       want_mem={0: bytes(after)}, cpu='ev4')
        yield Test('load byte without BWX +%d' % x, 'ldq_u r1, {0}(r16)|lda r3, {0}(r16)|extbl r1, r3, r1'.format(x),
                   want=dict(ea, r1=at(1)), mem=mem, cpu='ev4')
        yield Test('load signed byte without BWX +%d' % x,
                   'ldq_u r1, {0}(r16)|lda r3, {1}(r16)|extqh r1, r3, r1|sra r1, #56, r1'.format(x, x + 1),
                   want={'r1': sext(at(1), 8), 'r3': (SCRATCH, x + 1)}, mem=mem, cpu='ev4')
        after = bytearray(BYTES)
        after[x] = 0xEF
        yield Test('store byte without BWX +%d' % x,
                   'lda r6, {0}(r16)|ldq_u r1, {0}(r16)|insbl r5, r6, r3|mskbl r1, r6, r1|bis r1, r3, r1|'
                   'stq_u r1, {0}(r16)|clr r1|clr r3'.format(x), regs={'r5': 0x0123456789ABCDEF},
                   want={'r1': 0, 'r3': 0, 'r6': (SCRATCH, x)}, mem=mem, want_mem={0: bytes(after)}, cpu='ev4')
        # BWX, and what NT does with misaligned plain accesses: complete them
        yield Test('BWX bytes +%d' % x, 'ldbu r1, %d(r16)|sextb r1, r2|stb r2, 16(r16)' % x,
                   want={'r1': at(1), 'r2': sext(at(1), 8)}, mem=mem,
                   want_mem={16: BYTES[x:x + 1]})
        yield Test('misaligned ldwu ldl ldq +%d' % x,
                   'ldwu r1, {0}(r16)|ldl r2, {0}(r16)|ldq r3, {0}(r16)'.format(x),
                   want={'r1': at(2), 'r2': sext(at(4), 32), 'r3': at(8)}, mem=mem,
                   only=None if x == 0 else 'axp')
        after = bytearray(BYTES)
        after[x:x + 8] = (0x0123456789ABCDEF).to_bytes(8, 'little')
        yield Test('misaligned stq +%d' % x, 'stq r5, %d(r16)' % x, regs={'r5': 0x0123456789ABCDEF}, mem=mem,
                   want_mem={0: bytes(after)}, only=None if x == 0 else 'axp')


BIG, SMALL = 0x7FFFFFFFFFFFFFFF, 0x8000000000000000


def overflow():
    """(instruction, a, b, result, traps). On overflow the low bits of the true result are still written (4.4)."""
    table = [
        ('addl/v', 0x7FFFFFFF, 0, 0x7FFFFFFF, False), ('addl/v', 0x7FFFFFFF, 1, -0x80000000, True),
        ('addl/v', -0x80000000, -1, 0x7FFFFFFF, True), ('addl/v', 0xFFFFFFFF, 1, 0, False),
        ('addl/v', 0x1234567800000001, 0x8765432100000002, 3, False),
        ('subl/v', -0x80000000, 1, 0x7FFFFFFF, True), ('subl/v', 0, -0x80000000, -0x80000000, True),
        ('subl/v', -1, -0x80000000, 0x7FFFFFFF, False),
        ('mull/v', 0x10000, 0x7FFF, 0x7FFF0000, False), ('mull/v', 0x10000, 0x8000, -0x80000000, True),
        ('mull/v', 0x10000, -0x8000, -0x80000000, False), ('mull/v', 0x10000, 0x10000, 0, True),
        ('mull/v', -0x80000000, -1, -0x80000000, True),
        ('addq/v', BIG, 0, BIG, False), ('addq/v', BIG, 1, SMALL, True), ('addq/v', SMALL, SMALL, 0, True),
        ('addq/v', -1, 1, 0, False), ('subq/v', SMALL, 1, BIG, True), ('subq/v', 0, SMALL, SMALL, True),
        ('subq/v', -1, SMALL, BIG, False), ('mulq/v', 1 << 32, 1 << 31, SMALL, True),
        ('mulq/v', 1 << 32, -(1 << 31), SMALL, False), ('mulq/v', SMALL, -1, SMALL, True),
        ('mulq/v', 1 << 32, 1 << 32, 0, True), ('mulq/v', 3, -5, -15, False),
    ]
    for op, a, b, c, traps in table:
        name = '%s %#x, %#x' % (op, a & M64, b & M64)
        yield Test(name, 'mov 1, r7|%s r1, r2, r3|mov 2, r7' % op, regs={'r1': a, 'r2': b},
                   want={'r3': c, 'r7': 1 if traps else 2}, stop=TRAP if traps else END, at=1 if traps else None)
    yield Test('overflow with source as target', 'addq/v r1, r1, r1', regs={'r1': BIG}, want={'r1': -2},
               stop=TRAP, at=0)


def faults():
    """A memory fault names the faulting instruction and changes no register"""
    for op in ('ldq', 'ldl', 'ldq_u', 'ldbu', 'ldwu', 'ldl_l', 'ldq_l'):
        yield Test('fault in %s, target is the base' % op, 'mov 1, r7|%s r1, 8(r1)|mov 2, r7' % op,
                   regs={'r1': BAD}, want={'r7': 1}, stop=FAULT, at=1)
        yield Test('fault in %s at a very high address' % op, '%s r2, 0(r1)' % op,
                   regs={'r1': 0x0000700000000000 if op == 'ldq' else BAD + 0x10000}, stop=FAULT, at=0)
    for op in ('lds', 'ldt'):
        yield Test('fault in ' + op, '%s f2, 8(r1)' % op, regs={'r1': BAD}, stop=FAULT, at=0)
    for op in ('stq r2', 'stl r2', 'stq_u r2', 'stb r2', 'stw r2', 'sts f2', 'stt f2'):
        yield Test('fault in ' + op, 'mov 1, r7|%s, 8(r1)' % op, regs={'r1': BAD}, want={'r7': 1}, stop=FAULT, at=1)
        yield Test('%s into read-only memory' % op, 'br r1, a_|a_: %s, 0(r1)' % op,
                   want={'r1': (CODE, 1)}, stop=FAULT, at=1)
    yield Test('loads into r31 and f31 never fault', 'ldq r31, 0(r1)|ldl r31, 0(r1)|ldq_u r31, 0(r1)|'
               'ldbu r31, 0(r1)|ldwu r31, 0(r1)|lds f31, 0(r1)|ldt f31, 0(r1)|mov 3, r7', regs={'r1': BAD},
               want={'r7': 3})
    yield Test('jsr to an unmapped address', 'mov 1, r7|jsr r26, (r1)', regs={'r1': BAD},
               want={'r7': 1, 'r26': (CODE, 2)}, stop=FAULT, at=BAD)
    yield Test('fault in the middle of a sequence', 'addq r2, #1, r2|stq r2, 0(r16)|ldq r3, 0(r1)|stq r2, 8(r16)',
               regs={'r1': BAD, 'r2': 41}, want={'r2': 42}, want_mem={0: 42}, stop=FAULT, at=2)


def locked():
    yield Test('ldq_l stq_c', 'ldq_l r1, 0(r16)|addq r1, #1, r1|stq_c r1, 0(r16)', mem={0: M64},
               want={'r1': 1}, want_mem={0: 0})
    yield Test('ldl_l stl_c, upper longword', 'ldl_l r1, 4(r16)|addl r1, #1, r2|stl_c r2, 4(r16)',
               mem={0: 0xFFFFFFFE12345678}, want={'r1': -2, 'r2': 1}, want_mem={0: 0xFFFFFFFF12345678})
    yield Test('second stq_c fails', 'ldq_l r1, 0(r16)|mov 5, r2|stq_c r2, 0(r16)|mov 6, r3|stq_c r3, 0(r16)',
               mem={0: 7}, want={'r1': 7, 'r2': 1, 'r3': 0}, want_mem={0: 5})
    yield Test('second stq_c fails, memory as before', 'ldq_l r1, 0(r16)|mov 7, r2|stq_c r2, 0(r16)|mov 7, r3|'
               'stq_c r3, 0(r16)', mem={0: 7}, want={'r1': 7, 'r2': 1, 'r3': 0}, want_mem={0: 7})
    yield Test('stq_c in another block of equal contents', 'ldq_l r1, 0(r16)|mov 9, r2|stq_c r2, 32(r16)',
               mem={0: 7, 32: 7}, want={'r1': 7, 'r2': 0}, want_mem={0: 7, 32: 7}, only='axp')
    # allowed by 4.2.5: any address inside the same aligned 16-byte block
    yield Test('ldl_l, stl_c 4 bytes further', 'ldl_l r1, 0(r16)|mov 9, r2|stl_c r2, 4(r16)', mem={0: 7},
               want={'r1': 7, 'r2': 1}, want_mem={0: 0x900000007}, only='axp')
    yield Test('ldq_l, stq_c 8 bytes further', 'ldq_l r1, 0(r16)|mov 9, r2|stq_c r2, 8(r16)', mem={0: 7, 8: 8},
               want={'r1': 7, 'r2': 1}, want_mem={8: 9}, only='axp')


    for op, at in (('ldl_l', 2), ('ldq_l', 4), ('stl_c', 1), ('stq_c', 4)):
        yield Test('misaligned ' + op, 'mov 1, r7|%s r1, %d(r16)' % (op, at), want={'r7': 1}, stop=SIGBUS, at=1,
                   only='axp' if op.startswith('st') else None)     # qemu: no reservation, so the store just fails


def jumps():
    yield Test('bsr and ret', 'bsr r26, f_|mov 2, r3|br r31, e_|f_: mov 1, r2|ret r31, (r26), 1|e_: nop',
               want={'r26': (CODE, 1), 'r2': 1, 'r3': 2})
    yield Test('jsr with link in its own register', 'br r1, a_|a_: lda r1, 14(r1)|jsr r1, (r1)|mov 9, r2|nop',
               want={'r1': (CODE, 3)})
    yield Test('jsr_coroutine', 'br r1, a_|a_: lda r1, 12(r1)|jsr_coroutine r1, (r1)|mov 9, r2|nop',
               want={'r1': (CODE, 3)})
    yield Test('br with r31', 'br r31, a_|mov 9, r2|a_: mov 1, r3', want={'r3': 1})
    yield Test('loop of 1000', 'li r1, 1000|clr r2|a_: addq r2, r1, r2|subq r1, #1, r1|bne r1, a_',
               want={'r1': 0, 'r2': 500500})


def values():
    """Single results worked out by hand from the operation descriptions"""
    a, b = 0x8000000000000000, 0xFEDCBA9876543210
    for line, regs, want in [
        ('lda r3, -1(r1)', {'r1': 0}, -1), ('ldah r3, -0x8000(r31)', {}, -0x80000000),
        ('ldah r3, 0x7fff(r1)', {'r1': 0x8000}, 0x7FFF8000),
        ('s4addl r1, r2, r3', {'r1': 0x20000000, 'r2': 1}, -0x7FFFFFFF),
        ('s8addq r1, #7, r3', {'r1': 1 << 61}, 7), ('s4subl r1, r2, r3', {'r1': 1, 'r2': 5}, -1),
        ('s8subq r1, r2, r3', {'r1': 1, 'r2': 9}, -1), ('s4subq r1, #4, r3', {'r1': 1}, 0),
        ('addl r1, #0, r3', {'r1': 0x1234567880000000}, -0x80000000),
        ('cmpbge r31, r1, r3', {'r1': 0x0041420043004400}, 0b10010101),
        ('cmpbge r1, r2, r3', {'r1': 0x80FF00017F000201, 'r2': 0x7FFF01017F010102}, 0b11011010),
        ('cmpult r1, r2, r3', {'r1': 1, 'r2': a}, 1), ('cmplt r1, r2, r3', {'r1': 1, 'r2': a}, 0),
        ('cmple r1, r2, r3', {'r1': a, 'r2': a}, 1), ('cmpule r1, #255, r3', {'r1': 256}, 0),
        ('umulh r1, r2, r3', {'r1': M64, 'r2': M64}, M64 - 1), ('umulh r1, #4, r3', {'r1': a}, 2),
        ('mull r1, r2, r3', {'r1': 0x10001, 'r2': 0xFFFF}, -1), ('mulq r1, r2, r3', {'r1': M64, 'r2': M64}, 1),
        ('eqv r1, r2, r3', {'r1': 0xF0, 'r2': 0xFF}, ~0x0F), ('ornot r31, r1, r3', {'r1': 0}, -1),
        ('bic r1, #15, r3', {'r1': 0xFF}, 0xF0),
        ('srl r1, #63, r3', {'r1': a}, 1), ('sra r1, #63, r3', {'r1': a}, -1), ('sll r1, r2, r3',
                                                                               {'r1': 3, 'r2': 127}, a),
        ('zap r1, #0x81, r3', {'r1': b}, 0x00DCBA9876543200), ('zapnot r1, #0x0F, r3', {'r1': b}, 0x76543210),
        ('extbl r1, #7, r3', {'r1': b}, 0xFE), ('extwl r1, #7, r3', {'r1': b}, 0xFE),
        ('extll r1, #2, r3', {'r1': b}, 0xBA987654), ('extwh r1, #7, r3', {'r1': b}, 0x1000),
        ('extlh r1, #5, r3', {'r1': b}, 0x10000000), ('extqh r1, #0, r3', {'r1': b}, b),
        ('insbl r1, #7, r3', {'r1': b}, 0x10 << 56), ('inswh r1, #7, r3', {'r1': b}, 0x32),
        ('inslh r1, #4, r3', {'r1': b}, 0), ('inslh r1, #6, r3', {'r1': b}, 0x7654), ('insqh r1, #0, r3', {'r1': b}, 0),
        ('mskwh r1, #7, r3', {'r1': b}, 0xFEDCBA9876543200), ('mskqh r1, #0, r3', {'r1': b}, b),
        ('mskql r1, #0, r3', {'r1': b}, 0), ('mskll r1, #6, r3', {'r1': b}, 0x0000BA9876543210),
        ('cmoveq r1, #5, r3', {'r1': 0}, 5), ('cmovlbs r1, #5, r3', {'r1': 3}, 5),
        ('cmovlt r1, #5, r3', {'r1': 1, 'r3': 7}, 7), ('cmovge r1, #5, r3', {'r1': a, 'r3': 7}, 7),
        ('cmovle r31, #5, r3', {}, 5), ('cmovgt r31, #5, r3', {'r3': 7}, 7),
        ('sextb r1, r3', {'r1': 0x180}, -0x80), ('sextw r1, r3', {'r1': 0x18000}, -0x8000),
        ('ctpop r1, r3', {'r1': 0xF0F0}, 8), ('ctlz r1, r3', {'r1': 1}, 63), ('ctlz r31, r3', {}, 64),
        ('cttz r1, r3', {'r1': a}, 63), ('cttz r31, r3', {}, 64),
        ('perr r1, r2, r3', {'r1': 0x00FF000000000005, 'r2': 0xFF00000000000007}, 512),
        ('unpkbw r1, r3', {'r1': 0xFFFFFFFF04030201}, 0x0004000300020001),
        ('unpkbl r1, r3', {'r1': 0xFFFFFFFF04030201}, 0x0000000200000001),
        ('pkwb r1, r3', {'r1': 0xAA04AA03AA02AA01}, 0x04030201),
        ('pklb r1, r3', {'r1': 0xAAAAAA02AAAAAA01}, 0x0201),
        ('minsb8 r1, r2, r3', {'r1': 0x80FF017F00000000, 'r2': 0x7F0002FF00000000}, 0x80FF01FF00000000),
        ('maxub8 r1, r2, r3', {'r1': 0x80FF017F00000000, 'r2': 0x7F0002FF00000000}, 0x80FF02FF00000000),
        ('maxsw4 r1, #1, r3', {'r1': 0x8000FFFF00010000}, 0x0000000000010001),
        ('minuw4 r1, r2, r3', {'r1': 0x8000FFFF00010005, 'r2': 0x7FFF000100020005}, 0x7FFF000100010005),
        ('amask #7, r3', {}, 0), ('implver r3', {}, 2),
    ]:
        yield Test(line, line, regs=regs, want={'r3': want})
    for op, reg, taken in [('beq', 0, 1), ('beq', a, 0), ('bne', a, 1), ('blt', a, 1), ('blt', 0, 0), ('ble', 0, 1),
                           ('bgt', 0, 0), ('bgt', 1, 1), ('bge', 0, 1), ('bge', M64, 0), ('blbc', 2, 1),
                           ('blbs', 2, 0), ('blbs', 1 | a, 1), ('blbc', 1, 0)]:
        yield Test('%s with %#x' % (op, reg), 'mov 1, r3|%s r1, a_|mov 0, r3|a_: nop' % op, regs={'r1': reg},
                   want={'r3': taken})
    nan, minus0 = 0x7FF8000000000000, SMALL
    for op, reg, taken in [('fbeq', minus0, 1), ('fbeq', 1, 0), ('fblt', minus0, 0), ('fbge', minus0, 1),
                           ('fble', minus0, 1), ('fbgt', minus0, 0), ('fbne', minus0, 0), ('fbgt', nan, 1),
                           ('fblt', nan | SMALL, 1), ('fbgt', 1, 1), ('fbne', nan, 1)]:
        yield Test('%s with %#x' % (op, reg), 'mov 1, r3|%s f1, a_|mov 0, r3|a_: nop' % op, regs={'f1': reg},
                   want={'r3': taken})
    yield Test('lds and sts', 'lds f1, 0(r16)|lds f2, 4(r16)|sts f1, 8(r16)|sts f2, 12(r16)',
               mem={0: 0x7F80000180000001}, want={'f1': 0x8000000020000000, 'f2': 0x7FF0000020000000},
               want_mem={8: 0x7F80000180000001})
    yield Test('lds of ordinary numbers', 'lds f1, 0(r16)|lds f2, 4(r16)', mem={0: 0xC04000003F800000},
               want={'f1': 0x3FF0000000000000, 'f2': 0xC008000000000000})
    yield Test('ldt and stt', 'ldt f1, 0(r16)|stt f1, 8(r16)', mem={0: b}, want={'f1': b}, want_mem={8: b})
    yield Test('ftoit and ftois', 'ftoit f1, r1|ftois f2, r2', regs={'f1': b, 'f2': 0xC008000000000000},
               want={'r1': b, 'r2': -0x3FC00000})


def missing():
    """Extensions that the CPU does not have; reserved opcodes"""
    for line in ('ldbu r1, 0(r16)', 'ldwu r1, 0(r16)', 'stb r1, 0(r16)', 'stw r1, 0(r16)', 'sextb r1, r2',
                 'ctpop r1, r2', 'maxub8 r1, r2, r3', 'ftoit f1, r2'):
        yield Test(line + ' on EV4', 'mov 1, r7|%s|mov 2, r7' % line, want={'r7': 1}, stop=ILLEGAL, at=1, cpu='ev4')
    yield Test('amask and implver on EV4', 'amask #7, r1|implver r2', want={'r1': 7, 'r2': 0}, cpu='ev4')
    for op in (0x01, 0x07, 0x19, 0x1B, 0x1D, 0x1F):
        yield Test('reserved opcode %02x' % op, 'mov 1, r7|.insn %#x|mov 2, r7' % (op << 26 | 0x3FFFFF),
                   want={'r7': 1}, stop=ILLEGAL, at=1)


CPUS = {'ev67': (2, 0x107), 'ev4': (0, 0)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--work', required=True)
    ap.add_argument('--caserun')
    args = ap.parse_args()
    tests = [t for part in (values(), unaligned(), overflow(), faults(), locked(), jumps(), missing())
             for t in part]
    bad = 0
    for engine in ('qemu', 'axp') if args.caserun else ('qemu',):
        ran = failed = 0
        for cpu, (implver, features) in CPUS.items():
            eng = Engines(args.work, args.caserun, cpu=cpu, implver=implver, features=features)
            group = [t for t in tests if t.cpu == cpu and t.only in (None, engine)]
            cases = [t.case() for t in group]
            for t, c, r in zip(group, cases, eng.run(cases, which=(engine,))[engine]):
                ran += 1
                problems = t.check(c, r)
                if engine == 'axp' and t.stop == TRAP and r.exc != 1 << 6:
                    problems.append('exception summary %#x, expected 0x40' % r.exc)
                if problems and t.note:
                    print('NOTE for %s: %s: %s' % (engine, t.name, '; '.join(problems)))
                elif problems:
                    failed += 1
                    print('FAILED in %s: %s: %s' % (engine, t.name, '; '.join(problems)))
        print('directed tests in %-4s: %d run, %d failed' % (engine, ran, failed))
        bad += failed
    return bad != 0


if __name__ == '__main__':
    sys.exit(main())
