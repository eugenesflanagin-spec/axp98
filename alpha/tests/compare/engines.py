# axp98 - run the same test cases in qemu-alpha and in the axp98 engine
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
import os
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'asm'))
import axpasm
from axpasm import MEM as OP_MEM, Assembler, enc_mem, split_hi_lo
from axpimage import R, W, X, Image, Segment, write_blob, write_elf

RUNNER_TEXT, RUNNER_DATA = 0x10000000, 0x10010000
CODE, STATE_IN, STATE_OUT, MEM = 0x11000000, 0x13000000, 0x14000000, 0x16000000
IN_SIZE, OUT_SIZE, MEM_SIZE = 512, 544, 512      # MEM_SIZE: scratch memory of one case
MEM_MID = 256                                    # base registers point near the middle of it
MAX_CASES = 8192
M64 = (1 << 64) - 1
BPT = 0x80

SIGILL, SIGTRAP, SIGFPE, SIGBUS, SIGSEGV, SIGLIMIT = 4, 5, 8, 10, 11, 100
SIGVTALRM = 26                                   # runner.s ends endless cases with a timer
SIGNAMES = {4: 'illegal instruction', 5: 'normal end', 8: 'arithmetic trap', 10: 'alignment stop',
            11: 'memory fault', 100: 'instruction limit', 101: 'unexpected stop'}


class Case:
    """words: instructions. bases: register -> offset; the register gets the case's scratch address + offset."""
    __slots__ = ('words', 'r', 'f', 'fpcr', 'mem', 'bases', 'name', 'extra')

    def __init__(self, words, r=None, f=None, fpcr=0, mem=None, bases=None, name=''):
        self.words = list(words)
        self.r = list(r) if r else [0] * 31
        self.f = list(f) if f else [0] * 31
        self.fpcr = fpcr
        self.mem = bytes(mem) if mem is not None else bytes(MEM_SIZE)
        self.bases = dict(bases or {})
        self.name = name
        self.extra = None

    def copy(self, **kw):
        c = Case(self.words, self.r, self.f, self.fpcr, self.mem, self.bases, self.name)
        c.extra = self.extra
        for k, v in kw.items():
            setattr(c, k, v)
        return c


class Result:
    """State after a case. pc is the index of the stopping instruction inside the case."""
    __slots__ = ('sig', 'pc', 'r', 'f', 'fpcr', 'mem', 'zero', 'exc', 'icount', 'mem_addr', 'code_addr')

    def key(self):
        return self.sig, self.pc, self.r, self.f, self.fpcr, self.mem


def _image(cases):
    text = open(os.path.join(HERE, 'runner.s'), encoding='ascii').read()
    text = text.replace('FREG_LOADS', '\n'.join('ldt f%d, %d(sp)' % (i, 256 + 8 * i) for i in range(1, 31)))
    # FPCR first: it travels through f0
    text = text.replace('ldt f1, ', 'ldt f0, 248(sp)\nexcb\nmt_fpcr f0\nexcb\nldt f1, ', 1)
    text = text.replace('IREG_LOADS', '\n'.join('ldq r%d, %d(sp)' % (i, 8 * i) for i in range(1, 30)))
    head = 'N_CASES = %d\nSTATE_IN = %d\nSTATE_OUT = %d\nIN_SIZE = %d\nOUT_SIZE = %d\nMEM = %d\nMEM_SIZE = %d\n' % (
        len(cases), STATE_IN, STATE_OUT, IN_SIZE, OUT_SIZE, MEM, MEM_SIZE)
    obj = Assembler(head + text, 'runner.s').link({'text': RUNNER_TEXT, 'data': RUNNER_DATA})
    code, state, mem, starts = bytearray(), bytearray(), bytearray(), []
    for n, c in enumerate(cases):
        in_addr = STATE_IN + n * IN_SIZE
        r = list(c.r)
        for reg, off in c.bases.items():
            r[reg] = MEM + n * MEM_SIZE + off
        hi, lo = split_hi_lo(in_addr)
        stub = CODE + len(code)
        words = [enc_mem(OP_MEM['ldah'], 30, 31, hi), enc_mem(OP_MEM['lda'], 30, 30, lo),
                 enc_mem(OP_MEM['ldq'], 30, 30, 240)]
        starts.append(stub + 12)
        words += c.words + [BPT, BPT]
        code += struct.pack('<%dI' % len(words), *words)
        state += struct.pack('<64Q', *[v & M64 for v in r], c.fpcr & M64, *[v & M64 for v in c.f], stub)
        if len(c.mem) != MEM_SIZE:
            raise ValueError('scratch memory size')
        mem += c.mem
    if len(code) > STATE_IN - CODE:
        raise ValueError('too much code in one batch')
    info = struct.pack('<8Q', len(cases), CODE, STATE_IN, IN_SIZE, STATE_OUT, OUT_SIZE, MEM, MEM_SIZE)
    segs = [Segment(RUNNER_TEXT, obj.sections['text'], prot=R | X),
            Segment(RUNNER_DATA, obj.sections['data'], prot=R | W),
            Segment(0x10FF0000, info, prot=R), Segment(CODE, code, prot=R | X),
            Segment(STATE_IN, state, prot=R), Segment(STATE_OUT, b'', len(cases) * OUT_SIZE, prot=R | W),
            Segment(MEM, mem, prot=R | W)]
    return Image(segs, obj.symbols['start']), starts


def _parse(data, cases, starts, qemu):
    if len(data) != len(cases) * (OUT_SIZE + MEM_SIZE):
        raise RuntimeError('%s wrote %d bytes, expected %d' % ('qemu-alpha' if qemu else 'engine', len(data),
                                                              len(cases) * (OUT_SIZE + MEM_SIZE)))
    out = []
    base = len(cases) * OUT_SIZE
    for n, c in enumerate(cases):
        q = struct.unpack_from('<68Q', data, n * OUT_SIZE)
        r = Result()
        r.r, r.fpcr, r.f, r.zero = list(q[:31]), q[31], list(q[32:63]), q[63]
        r.sig, pc, r.exc, r.icount = q[64:68]
        if r.sig == SIGVTALRM:
            r.sig = SIGLIMIT
        # Linux reports the next instruction for traps and the instruction itself for faults;
        # caserun reports the engine's pc unchanged
        back = 4 if r.sig == SIGTRAP or (qemu and r.sig in (SIGFPE, SIGILL)) else 0
        r.pc = ((pc - back - starts[n]) & M64) // 4
        r.mem = data[base + n * MEM_SIZE:base + (n + 1) * MEM_SIZE]
        r.mem_addr, r.code_addr = MEM + n * MEM_SIZE, starts[n]
        out.append(r)
    return out


class Engines:
    def __init__(self, workdir, caserun=None, qemu='qemu-alpha', cpu='ev67', implver=2, features=0x107):
        self.workdir = workdir
        self.caserun = caserun
        self.qemu = qemu
        self.cpu, self.implver, self.features = cpu, implver, features
        os.makedirs(workdir, exist_ok=True)

    def run(self, cases, which=('qemu', 'axp')):
        """Results of all cases as {'qemu': [...], 'axp': [...]}"""
        out = {w: [] for w in which}
        for i in range(0, len(cases), MAX_CASES):
            part = cases[i:i + MAX_CASES]
            image, starts = _image(part)
            stem = os.path.join(self.workdir, 'batch%d' % os.getpid())
            procs = {}
            if 'qemu' in which:
                write_elf(image, stem + '.elf')
                procs['qemu'] = subprocess.Popen([self.qemu, '-cpu', self.cpu, stem + '.elf'],
                                                 stdout=open(stem + '.qemu', 'wb'))
            if 'axp' in which:
                write_blob(image, stem + '.blob')
                procs['axp'] = subprocess.Popen([self.caserun, stem + '.blob', str(self.implver),
                                                 str(self.features)], stdout=open(stem + '.axp', 'wb'))
            for w, p in procs.items():
                try:
                    code = p.wait(120)
                except subprocess.TimeoutExpired:
                    p.kill()
                    raise RuntimeError(w + ' did not finish') from None
                if code:
                    raise RuntimeError('%s ended with exit code %d (files kept: %s.*)' % (w, code, stem))
                with open(stem + '.' + w, 'rb') as f:
                    out[w] += _parse(f.read(), part, starts, w == 'qemu')
            for ext in ('.elf', '.blob', '.qemu', '.axp'):
                if os.path.exists(stem + ext):
                    os.remove(stem + ext)
        return out
