# axp98 - random but well-defined Alpha instruction sequences
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
"""An instruction is a pair (word, text). What is left out because the manual calls it UNPREDICTABLE, or because
the two engines may rightly differ:
  - /V and floating operates with register 31 as destination; LDx_L and STx_C with r31
  - STx_C without a LDx_L to the same address just before it (no branch and no memory access in between)
  - AMASK with bits outside BWX, FIX, CIX and MVI; RPCC, RC, RS
  - misaligned accesses other than LDQ_U and STQ_U (qemu faults, our engine completes them like NT does)
  - a literal operand where the manual has no such form (PERR, CTxx, PKxx, UNPKxx)
  - unused function codes, and nonzero SBZ fields
  - floating point: non-canonical S operands, rounding /D with a random FPCR, MT_FPCR with reserved bits
"""
import random
import struct

import axpasm
from axpasm import BRANCH, FBRANCH, FMEM, MEM, NO_LITERAL, OPR, OPR1, enc_branch, enc_fp, enc_mem, enc_opr
from engines import MEM_MID, MEM_SIZE, Case

M64 = (1 << 64) - 1
OVF_OPS = [n for n in OPR if n.endswith('/v')]
INT_OPS = [n for n in OPR if not n.endswith('/v')]
INT1_OPS = [n for n in OPR1 if n != 'amask']
CMOVS = [n for n in OPR if n.startswith('cmov')]
FMOVES = [n for n, v in axpasm.FOPR.items() if v[0] == 0x17 and v[2] == 3]
AMASK_BITS = ~(1 << 9 | 1 << 10 | 1 << 11 | 1 << 12) & M64

EDGE = [0, 1, 2, 3, 7, 8, 63, 64, 0x7F, 0x80, 0xFF, 0x100, 0x7FFF, 0x8000, 0xFFFF, 0x7FFFFFFF, 0x80000000,
        0xFFFFFFFF, 0x100000000, 0x7FFFFFFFFFFFFFFF, 0x8000000000000000, 0x8000000000000001,
        M64, M64 - 1, 0xFFFFFFFF80000000, 0xFFFFFFFF7FFFFFFF, 0xFFFFFFFF00000000, 0x00FF00FF00FF00FF,
        0xFF00FF00FF00FF00, 0x8080808080808080, 0x7F7F7F7F7F7F7F7F, 0x0101010101010101, 0x0123456789ABCDEF,
        0xFEDCBA9876543210, 0x5555555555555555, 0xAAAAAAAAAAAAAAAA, 0xB504F333, 0xFFFFFFFF4AFB0CCD]
# T images: zeros, ones, small and large, denormals, infinities, NaNs
FEDGE = [0, 1 << 63, 0x3FF0000000000000, 0xBFF0000000000000, 0x4000000000000000, 0x3FE0000000000000,
         0x0010000000000000, 0x000FFFFFFFFFFFFF, 0x0000000000000001, 0x8000000000000001, 0x7FEFFFFFFFFFFFFF,
         0xFFEFFFFFFFFFFFFF, 0x7FF0000000000000, 0xFFF0000000000000, 0x7FF8000000000000, 0xFFF8000000000000,
         0x7FF0000000000001, 0x3FF0000000000001, 0x3FEFFFFFFFFFFFFF, 0x43E0000000000000, 0xC3E0000000000000,
         0x43DFFFFFFFFFFFFF, 0x43F0000000000000, 0x4340000000000000, 0x4330000000000001, 0x3FB999999999999A,
         0x41DFFFFFFFC00000, 0xC1E0000000000000, 0x3CA0000000000000, 0x3C90000000000001]
# register images of S values: largest, smallest normal, denormals, and the T values that are halfway cases for S
SEDGE = [0, 1 << 63, 0x3FF0000000000000, 0xBFF0000000000000, 0x47EFFFFFE0000000, 0xC7EFFFFFE0000000,
         0x3810000000000000, 0x3FF0000020000000, 0x3FEFFFFFE0000000, 0x3FB99999A0000000, 0x7FF0000000000000,
         0xFFF0000000000000, 0x7FF8000000000000, 0x4170000000000000, 0x3E60000000000000, 0x3E70000000000000,
         0x0000000020000000, 0x800FFFFFE0000000, 0x0008000000000000]
MEM_EDGE32 = [0, 0x80000000, 0x3F800000, 0x7F800000, 0xFF800000, 0x00800000, 0x007FFFFF, 1, 0x7FC00000,
              0x7F7FFFFF, 0xFFFFFFFF, 0x7F800001]


# ---- single instructions as (word, text)

def opr(name, ra, rb, rc, lit=False):
    return enc_opr(*OPR[name], ra, rb, rc, lit), '%s r%d, %s%d, r%d' % (name, ra, '#' if lit else 'r', rb, rc)


def opr1(name, rb, rc, lit=False):
    return enc_opr(*OPR1[name], 31, rb, rc, lit), '%s %s%d, r%d' % (name, '#' if lit else 'r', rb, rc)


def mem(name, ra, disp, rb):
    if name in FMEM:
        return enc_mem(FMEM[name], ra, rb, disp), '%s f%d, %d(r%d)' % (name, ra, disp, rb)
    return enc_mem(MEM[name], ra, rb, disp), '%s r%d, %d(r%d)' % (name, ra, disp, rb)


def branch(name, ra, words):
    """words: distance in instructions from the next one"""
    if name in FBRANCH:
        return enc_branch(FBRANCH[name], ra, words), '%s f%d, .%+d' % (name, ra, words)
    return enc_branch(BRANCH[name], ra, words), '%s r%d, .%+d' % (name, ra, words)


def jump(name, ra, rb, hint=0):
    return (0x1A << 26 | ra << 21 | rb << 16 | axpasm.JUMP[name] << 14 | hint,
            '%s r%d, (r%d), %d' % (name, ra, rb, hint))


def fopr(name, fa, fb, fc):
    op, fnc, n = axpasm.fp_function(name)
    if n == 3:
        return enc_fp(op, fnc, fa, fb, fc), '%s f%d, f%d, f%d' % (name, fa, fb, fc)
    if n == 2:
        return enc_fp(op, fnc, 31, fb, fc), '%s f%d, f%d' % (name, fb, fc)
    return enc_fp(op, fnc, fc, fc, fc), '%s f%d' % (name, fc)


def ftoi(name, fa, rc):
    return enc_opr(0x1C, axpasm.FTOI[name], fa, 31, rc), '%s f%d, r%d' % (name, fa, rc)


def itof(name, ra, fc):
    return enc_fp(0x14, axpasm.ITOF[name], ra, 31, fc), '%s r%d, f%d' % (name, ra, fc)


NOP = (axpasm.encode('nop'), 'nop')


def case(insns, *args, **kw):
    c = Case([w for w, _ in insns], *args, **kw)
    c.extra = [t for _, t in insns]
    return c


# ---- operands

def value(rng):
    k = rng.random()
    if k < 0.45:
        return rng.choice(EDGE)
    if k < 0.55:
        return (rng.choice(EDGE) + rng.randint(-3, 3)) & M64
    if k < 0.65:
        return 1 << rng.randrange(64)
    if k < 0.75:
        return axpasm.M64 & -(1 << rng.randrange(64))
    if k < 0.85:
        v = rng.getrandbits(32)
        return v | (0xFFFFFFFF00000000 if v >> 31 else 0)
    return rng.getrandbits(64)


def fvalue(rng):
    k = rng.random()
    if k < 0.4:
        return rng.choice(FEDGE)
    if k < 0.6:
        return rng.choice(SEDGE)
    if k < 0.8:                                        # ordinary magnitude
        return rng.getrandbits(1) << 63 | rng.randint(1023 - 40, 1023 + 40) << 52 | rng.getrandbits(52)
    return rng.getrandbits(64)


def svalue(rng):
    """A canonical S operand in register format"""
    if rng.random() < 0.5:
        return rng.choice(SEDGE)
    if rng.random() < 0.5:
        exp = rng.randint(1023 - 30, 1023 + 30)
    else:
        exp = rng.randint(1023 - 126, 1023 + 127)
    return rng.getrandbits(1) << 63 | exp << 52 | rng.getrandbits(23) << 29


def memory(rng):
    out = b''
    while len(out) < MEM_SIZE:
        out += struct.pack('<Q', value(rng)) if rng.random() < 0.6 else \
            struct.pack('<II', rng.choice(MEM_EDGE32), rng.choice(MEM_EDGE32))
    return out


# ---- packed single-instruction cases: many instructions on the same two operands

def operand_cases(rng, a, b):
    """Every integer operate on (a, b), as register and as literal operand. Sources r1, r2; results r3-r29."""
    def regs():
        r = [value(rng) for _ in range(31)]
        r[1], r[2] = a, b
        return r
    ins = [opr(n, 1, 2, 0) for n in INT_OPS] + [opr1(n, 2, 0) for n in INT1_OPS]
    lit = b & 255
    ins += [opr(n, 1, lit, 0, True) for n in INT_OPS if n not in NO_LITERAL]
    ins += [opr1(n, lit, 0, True) for n in INT1_OPS if n not in NO_LITERAL]
    out = []
    for i in range(0, len(ins), 27):
        part = []
        for rc, (w, t) in enumerate(ins[i:i + 27], 3):
            part.append((w | rc, t[:-2] + 'r%d' % rc))
        out.append(case(part, regs()))
    for n in OVF_OPS:
        out.append(case([opr(n, 1, 2, 3), opr(n, 1, lit, 4, True)], regs()))
    amask = b & AMASK_BITS
    r = regs()
    r[2] = amask
    out.append(case([opr1('amask', 2, 3), opr1('amask', lit, 4, True), (axpasm.encode('implver r5'), 'implver r5')],
                    r))
    return out


def move_cases(rng, a, b):
    """Floating moves, FP loads and stores, FTOI, ITOF and all branches on (a, b) as bit patterns"""
    f = [fvalue(rng) for _ in range(31)]
    r = [value(rng) for _ in range(31)]
    f[1], f[2], r[1], r[2] = a, b, a, b
    m = bytearray(memory(rng))
    struct.pack_into('<QQ', m, MEM_MID, a, b)
    ins = [fopr(n, 1, 2, 3 + i) for i, n in enumerate(FMOVES)]
    ins += [mem('ldt', 14, 0, 30), mem('lds', 15, 0, 30), mem('lds', 16, 4, 30), mem('lds', 17, 8, 30),
            mem('lds', 18, 12, 30), mem('stt', 1, 16, 30), mem('sts', 1, 24, 30), mem('sts', 2, 28, 30),
            ftoi('ftoit', 1, 3), ftoi('ftois', 1, 4), ftoi('ftois', 2, 5), itof('itoft', 1, 19),
            itof('itofs', 1, 20), itof('itofs', 2, 21), fopr('cvtlq', 0, 15, 22)]
    out = [case(ins, r, f, mem=m, bases={30: MEM_MID})]
    ins = []                                    # every branch: taken ones leave their register unchanged
    r = [value(rng) for _ in range(31)]
    r[1], r[2] = a, b
    n = 3
    for name in list(BRANCH) + list(FBRANCH):
        if name in ('br', 'bsr'):
            continue
        for src in (1, 2):
            if n < 31:
                ins += [branch(name, src, 1), opr('bis', 31, n, n, True)]
                n += 1
    out.append(case(ins, r, f))
    return out


# ---- random sequences

class Sequence:
    """Random code. Two or three base registers point into the scratch memory and are never written."""
    LOADS = [('ldq', 8), ('ldl', 4), ('ldq_u', 1), ('ldbu', 1), ('ldwu', 2), ('ldt', 8), ('lds', 4)]
    STORES = [('stq', 8), ('stl', 4), ('stq_u', 1), ('stb', 1), ('stw', 2), ('stt', 8), ('sts', 4)]

    def __init__(self, rng, length, traps=0.01, moves=True):
        self.rng = rng
        self.length = length
        self.traps = traps
        self.with_moves = moves
        regs = list(range(31))
        rng.shuffle(regs)
        self.base = {r: MEM_MID + rng.choice((0, 0, 8, 16, -8, 1, 3, 5, 7)) for r in regs[:2]}
        self.counter = regs[2]
        self.free = regs[3:3 + rng.choice((4, 8, 27))]      # few registers make long dependency chains
        self.ins = []

    def src(self):
        k = self.rng.random()
        return 31 if k < 0.04 else self.rng.choice(tuple(self.base)) if k < 0.08 else self.rng.choice(self.free)

    def dst(self, zero=True):
        return 31 if zero and self.rng.random() < 0.02 else self.rng.choice(self.free)

    def freg(self):
        return self.rng.randrange(8)

    def operate(self):
        rng = self.rng
        lit = rng.random() < 0.3
        b = rng.getrandbits(8) if lit else self.src()
        if rng.random() < self.traps:
            return [opr(rng.choice(OVF_OPS), self.src(), b, self.dst(False), lit)]
        if rng.random() < 0.12:
            name = rng.choice(INT1_OPS)
            if lit and name in NO_LITERAL:
                lit, b = False, self.src()
            return [opr1(name, b, self.dst(), lit)]
        name = rng.choice(INT_OPS)
        if lit and name in NO_LITERAL:
            lit, b = False, self.src()
        return [opr(name, self.src(), b, self.dst(), lit)]

    def address(self, size):
        """(instructions, displacement, register) for an aligned address inside the scratch memory"""
        rng = self.rng
        base = rng.choice(tuple(self.base))
        off = self.base[base]
        want = rng.randrange(MEM_SIZE - 8)
        want -= want % size
        if rng.random() < 0.3:                          # computed address
            t = self.dst(False)
            mask = 255 & -size
            low = min(want, MEM_SIZE - 8 - 256)
            low -= low % size
            return [opr('and', self.src(), mask, t, True), opr('addq', t, base, t)], low - off, t
        return [], want - off, base

    def access(self):
        rng = self.rng
        name, size = rng.choice(self.LOADS + self.STORES)
        pre, disp, rb = self.address(size)
        fp = name in FMEM
        if name.startswith('ld'):
            ra = self.freg() if fp else self.dst()
        else:
            ra = self.freg() if fp else rng.choice((self.src(), 31))
        return pre + [mem(name, ra, disp, rb)]

    def unaligned(self):
        """The usual LDQ_U / EXT or INS / MSK sequences with random registers"""
        rng = self.rng
        base = rng.choice(tuple(self.base))
        at = rng.randrange(0, MEM_SIZE - 16) - self.base[base]
        if len(self.free) < 4:
            return self.operate()
        a, b, c, d = rng.sample(self.free, 4)
        size, last = rng.choice((('w', 1), ('l', 3), ('q', 7)))
        if rng.random() < 0.5:
            return [mem('ldq_u', a, at, base), mem('ldq_u', b, at + last, base), mem('lda', c, at, base),
                    opr('ext' + size + 'l', a, c, a), opr('ext' + size + 'h', b, c, b), opr('bis', a, b, a)]
        v = self.src()
        while v in (a, b, c):
            v = self.src()
        return [mem('lda', c, at, base), mem('ldq_u', b, at + last, base), mem('ldq_u', a, at, base),
                opr('ins' + size + 'h', v, c, d), opr('msk' + size + 'h', b, c, b), opr('bis', b, d, b),
                mem('stq_u', b, at + last, base), opr('ins' + size + 'l', v, c, d),
                opr('msk' + size + 'l', a, c, a), opr('bis', a, d, a), mem('stq_u', a, at, base)] \
            if v != d else self.operate()

    def locked(self):
        rng = self.rng
        size = rng.choice((4, 8))
        pre, disp, rb = self.address(size)
        s = 'l' if size == 4 else 'q'
        a = rng.choice([r for r in self.free if r != rb] or [self.counter])
        if a == self.counter:
            return self.operate()
        out = pre + [mem('ld%s_l' % s, a, disp, rb)]
        if rng.random() < 0.7:
            out.append(opr(rng.choice(('addq', 'bis', 'subl', 'xor')), a, rng.getrandbits(8), a, True))
        return out + [mem('st%s_c' % s, a, disp, rb)]

    def moves(self):
        rng = self.rng
        k = rng.randrange(4)
        if k == 0:
            return [ftoi(rng.choice(('ftoit', 'ftois')), self.freg(), self.dst())]
        if k == 1:
            return [itof(rng.choice(('itoft', 'itofs')), self.src(), self.freg())]
        return [fopr(rng.choice(FMOVES), self.freg(), self.freg(), self.freg())]

    def block(self, n, nest=True):
        out = []
        while len(out) < n:
            k = self.rng.random()
            if k < 0.52:
                out += self.operate()
            elif k < 0.58:
                rb = self.src()
                out.append(mem(self.rng.choice(('lda', 'ldah')), self.dst(), self.rng.randint(-0x8000, 0x7FFF), rb))
            elif k < 0.76:
                out += self.access()
            elif k < 0.81:
                out += self.unaligned()
            elif k < 0.84:
                out += self.locked()
            elif k < 0.89:
                out += self.moves() if self.with_moves else self.operate()
            elif not nest:
                out += self.operate()
            elif k < 0.95:                              # forward branch
                body = self.block(self.rng.randint(1, 5), False)
                name = self.rng.choice(tuple(BRANCH) + tuple(FBRANCH))
                ra = self.freg() if name in FBRANCH else self.dst() if name in ('br', 'bsr') else self.src()
                out += [branch(name, ra, len(body))] + body
            elif k < 0.97:                              # loop
                body = self.block(self.rng.randint(1, 5), False)
                out += [mem('lda', self.counter, self.rng.randint(1, 4), 31)] + body
                out += [opr('subq', self.counter, 1, self.counter, True), branch('bne', self.counter, -len(body) - 2)]
            else:                                       # computed jump over the body, low bits of the target set
                body = self.block(self.rng.randint(1, 4), False)
                t = self.dst(False)
                link = self.rng.choice((t, self.dst()))
                name = self.rng.choice(tuple(axpasm.JUMP))
                out += [branch('br', t, 0), mem('lda', t, 4 * (len(body) + 2) + self.rng.randrange(4), t),
                        jump(name, link, t, self.rng.getrandbits(14))] + body
        return out

    def case(self):
        rng = self.rng
        ins = self.block(self.length)
        return case(ins, [value(rng) for _ in range(31)], [fvalue(rng) for _ in range(31)],
                    mem=memory(rng), bases=self.base)


# ---- floating point arithmetic: reported as information, see compare.py

FP_NAMES = [n for n in axpasm.fp_mnemonics() if axpasm.fp_function(n)[0] == 0x16 or n.startswith(('sqrts', 'sqrtt'))] + \
    ['cvtql', 'cvtql/v', 'cvtql/sv', 'cvtlq']


def fp_case(rng, name, fpcr):
    base = name.partition('/')[0]
    single = base in ('adds', 'subs', 'muls', 'divs', 'sqrts', 'cvtst')
    f = [fvalue(rng) for _ in range(31)]
    fa, fb, fc = rng.choice(((1, 2, 3), (1, 2, 3), (1, 2, 1), (1, 2, 2), (1, 1, 3), (1, 1, 1), (31, 2, 3), (1, 31, 3)))
    if single:
        f[1], f[2] = svalue(rng), svalue(rng)
    elif base == 'cvtlq':
        f[2] = value(rng) & 0xC7FFFFFFE0000000
    elif base in ('cvtql', 'cvtqs', 'cvtqt'):
        f[2] = value(rng)
    elif base == 'cvtts' and rng.random() < 0.5:
        f[2] = (svalue(rng) + rng.choice((-1, 0, 1, 0x10000000, 0xFFFFFFF, 0x10000001))) & M64
    if fb == 1:
        f[1] = f[2]
    c = case([fopr(name, fa, fb, fc)], [0] * 31, f, fpcr=fpcr)
    c.name = fa, fb, fc
    return c
