#!/usr/bin/env python3
# axp98 - compare the axp98 engine with qemu-alpha
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
"""compare.py --caserun PATH --work DIR [--seed N] [--seconds N | --rounds N] [--groups LIST] [--self-test]

Groups: operands (all integer operates on edge values), moves (FP moves, FP memory, branches), random
(sequences), fp (IEEE arithmetic). A difference in the first three is a failure. A difference in fp is only
information, because qemu-alpha 11.2.0 lacks several FP fixes; there the exact arithmetic in fpmodel.py is asked
which side is right.

Each kind of failure is reduced to a minimal case and printed with the seed of its batch (for REDUCE_SECONDS, then
only counted). The same seed and group always give the same cases: compare.py --seed N --rounds 1 --groups random repeats a batch.
"""
import argparse
import collections
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engines import (MEM_MID, MEM_SIZE, SIGFPE, SIGILL, SIGLIMIT, SIGNAMES, SIGTRAP, Engines)
import axpasm
import fpmodel
import generate as g

FPCR_SAFE = 0x600E800000000000          # all traps disabled (INED UNFD OVFD DZED INVD DNOD), rounding bits zero
REDUCE_SECONDS = 15                      # after this time further kinds of difference are counted, not reduced


def differences(c, q, a):
    """Text for each difference between qemu (q) and the engine (a)"""
    out = []
    if q.sig != a.sig:
        out.append('stop: qemu %s, engine %s' % (SIGNAMES.get(q.sig, q.sig), SIGNAMES.get(a.sig, a.sig)))
    if q.pc != a.pc:
        out.append('stops at instruction: qemu %d, engine %d' % (q.pc, a.pc))
    for i in range(31):
        if q.r[i] != a.r[i]:
            out.append('r%d: qemu %016x, engine %016x' % (i, q.r[i], a.r[i]))
    for i in range(31):
        if q.f[i] != a.f[i]:
            out.append('f%d: qemu %016x, engine %016x' % (i, q.f[i], a.f[i]))
    if q.fpcr != a.fpcr:
        out.append('fpcr: qemu %016x, engine %016x' % (q.fpcr, a.fpcr))
    if q.mem != a.mem:
        i = next(i for i in range(MEM_SIZE) if q.mem[i] != a.mem[i])
        out.append('memory at +%d: qemu %s, engine %s' % (i - MEM_MID, q.mem[i:i + 8].hex(), a.mem[i:i + 8].hex()))
    if a.zero:
        out.append('engine: r31 or f31 is not zero')
    if a.sig == SIGFPE and q.sig == SIGFPE and not a.exc:
        out.append('engine: no exception summary')
    return out


class Reducer:
    def __init__(self, engines):
        self.engines = engines

    def bad(self, cases):
        """Which cases still show the difference being reduced"""
        res = self.engines.run(cases)
        # a changed case that runs wild or never ends in qemu proves nothing
        return [q.sig != SIGLIMIT and q.pc <= len(c.words) and bool(differences(c, q, a))
                and self.wanted in ('other', signature(c, q, a))
                for c, q, a in zip(cases, res['qemu'], res['axp'])]

    def try_all(self, case, candidates):
        """Apply every candidate change that still shows a difference, as far as they work together"""
        good = [c for c, b in zip(candidates, self.bad([f(case) for f in candidates])) if b] if candidates else []
        if not good:
            return case, False
        while good and time.time() < self.deadline:
            trials = [case]
            for f in good:                              # one change more in each trial
                trials.append(f(trials[-1]))
            works = self.bad(trials[1:]) + [False]
            n = works.index(False)
            case, good = trials[n], good[n + 1:]        # leave out the first change that does not fit
        return case, True

    def reduce(self, case, wanted):
        nop, nop_text = g.NOP
        self.wanted = wanted
        self.deadline = time.time() + REDUCE_SECONDS / 2      # then the case may stay larger than necessary

        def without(lo, hi):
            def f(c):
                w = c.words[:lo] + [nop] * (hi - lo) + c.words[hi:]
                return c.copy(words=w, extra=c.extra[:lo] + [nop_text] * (hi - lo) + c.extra[hi:])
            return f
        size = len(case.words)
        while size:
            changed = True
            while changed and time.time() < self.deadline:
                live = [i for i in range(0, len(case.words), size)
                        if any(w != nop for w in case.words[i:i + size])]
                n = len(case.words)
                case, changed = self.try_all(case, [without(i, min(i + size, n)) for i in live])
                changed = changed and size == 1
            size //= 2

        def set_reg(which, i, v):
            def f(c):
                regs = list(getattr(c, which))
                regs[i] = v
                return c.copy(**{which: regs})
            return f

        def set_mem(i):
            return lambda c: c.copy(mem=c.mem[:i] + bytes(8) + c.mem[i + 8:])

        def no_base(reg):
            return lambda c: c.copy(bases={k: v for k, v in c.bases.items() if k != reg})
        case, _ = self.try_all(case, [no_base(r) for r in case.bases])
        case, _ = self.try_all(case, [set_reg(w, i, 0) for w in 'rf' for i in range(31) if getattr(case, w)[i]])
        case, _ = self.try_all(case, [set_mem(i) for i in range(0, MEM_SIZE, 8) if any(case.mem[i:i + 8])])
        for simple in (1, 0xFF):
            case, _ = self.try_all(case, [set_reg('r', i, simple) for i in range(31)
                                          if case.r[i] > simple and i not in case.bases])
        if not any(w >> 26 >= 0x30 or w >> 26 == 0x1A for w in case.words):     # no branches: close the gaps
            keep = [i for i, w in enumerate(case.words) if w != nop]
            short = case.copy(words=[case.words[i] for i in keep], extra=[case.extra[i] for i in keep])
            if self.bad([short])[0]:
                case = short
        while case.words and case.words[-1] == nop:             # a nop at the end has no purpose
            case = case.copy(words=case.words[:-1], extra=case.extra[:-1])
        while case.words and case.words[0] == nop and time.time() < self.deadline:
            shorter = case.copy(words=case.words[1:], extra=case.extra[1:])
            if not self.bad([shorter])[0]:
                break
            case = shorter
        return case


def describe(c, q, a):
    out = []
    for i, (w, t) in enumerate(zip(c.words, c.extra)):
        out.append('    %3d  %08x  %s' % (i, w, t))
    regs = ['r%d=%#x' % (i, v) for i, v in enumerate(c.r) if v and i not in c.bases]
    regs += ['r%d=scratch%+d' % (r, o - MEM_MID) for r, o in c.bases.items()]
    regs += ['f%d=%#x' % (i, v) for i, v in enumerate(c.f) if v]
    if c.fpcr:
        regs.append('fpcr=%#x' % c.fpcr)
    for i in range(0, MEM_SIZE, 8):
        if any(c.mem[i:i + 8]):
            regs.append('quad at scratch%+d = %#x' % (i - MEM_MID, int.from_bytes(c.mem[i:i + 8], 'little')))
    out.append('    with ' + (', '.join(regs) or 'all registers zero'))
    out += ['    ' + d for d in differences(c, q, a)[:8]]
    return '\n'.join(out)


def signature(c, q, a):
    """Differences with the same signature are counted, and only the first is reduced"""
    at = min(q.pc, a.pc)
    here = c.extra[at].split()[0] if at < len(c.extra) else 'end'
    if q.sig == a.sig == SIGFPE and q.pc == a.pc:
        state = [x.r[i] for x in (q, a) for i in range(31)]
        changed = [i for i in range(31) if state[i] != state[31 + i]]
        rest = q.f == a.f and q.mem == a.mem and q.fpcr == a.fpcr
        target = c.words[q.pc] & 31 if q.pc < len(c.words) else -1
        return ('trap result of ' if rest and changed == [target] else 'trap state of ') + here
    if q.sig != a.sig or q.pc != a.pc:
        return 'stop at %s (%s / %s)' % (here, SIGNAMES.get(q.sig), SIGNAMES.get(a.sig))
    if len(c.extra) == 1:
        return 'result of ' + here
    for i in range(31):
        for field, letter in ((0, 'r'), (1, 'f')):
            x, y = (q.r, a.r) if field == 0 else (q.f, a.f)
            if x[i] != y[i]:
                writers = [t.split()[0] for t in c.extra if t.endswith(' %s%d' % (letter, i))]
                if len(writers) == 1:
                    return 'result of ' + writers[0]
    return 'other'


class Totals:
    def __init__(self):
        self.cases = collections.Counter()
        self.insns = collections.Counter()
        self.kinds = {}               # signature -> [count, text of the first one]
        self.stops = collections.Counter()
        self.fp = collections.Counter()
        self.fp_samples = {}
        self.skipped = 0
        self.reducing = 0.0           # seconds spent on making cases small
        self.partial = False          # engine without floating point: skip cases that need it


def check_batch(group, seed, cases, eng, red, tot):
    res = eng.run(cases)
    tot.cases[group] += len(cases)
    for c, q, a in zip(cases, res['qemu'], res['axp']):
        tot.insns[group] += min(q.pc + 1, len(c.words))
        tot.stops[q.sig] += 1
        if group == 'fp':
            fp_check(c, q, a, tot)
            continue
        if q.key() == a.key() and not a.zero:
            continue
        if tot.partial and a.sig == SIGILL and c.words[a.pc] >> 26 in (0x14, 0x15, 0x16, 0x17):
            tot.skipped += 1
            continue
        sig = signature(c, q, a)
        if sig not in tot.kinds or sig == 'other' and tot.kinds[sig][0] < 20:
            if tot.reducing > REDUCE_SECONDS:       # one serious bug shows up in many ways: only count the rest
                tot.kinds.setdefault('not reduced, perhaps the same causes', [0, ''])[0] += 1
                continue
            begin = time.time()
            small = red.reduce(c, sig)
            tot.reducing += time.time() - begin
            r = eng.run([small])
            if sig == 'other':                      # the small case says what it was
                sig = signature(small, r['qemu'][0], r['axp'][0])
                tot.kinds.setdefault('other', [0, ''])[0] += 1
            if sig not in tot.kinds:
                text = '  %s (group %s, seed %d)\n%s' % (sig, group, seed,
                                                       describe(small, r['qemu'][0], r['axp'][0]))
                tot.kinds[sig] = [0, text]
                print('DIFFERENCE', text, flush=True)
        tot.kinds[sig][0] += 1


def fp_check(c, q, a, tot):
    name = c.extra[0].split()[0]
    if a.sig == SIGILL and q.sig != SIGILL:
        tot.fp['not implemented in the engine'] += 1
        return
    fa, fb, fc = c.name
    va, vb = (0 if i == 31 else c.f[i] for i in (fa, fb))
    model = fpmodel.evaluate(name, va, vb, c.fpcr)
    # not compared: FPCR<63>, which qemu 11.2.0 leaves out, and the UNPREDICTABLE result of a trapping operate
    if q.sig == a.sig == SIGFPE:
        q.f = a.f
    same = (q.sig, q.f, q.fpcr & ~(1 << 63)) == (a.sig, a.f, a.fpcr & ~(1 << 63))

    def right(r):
        """None if the model has no opinion"""
        if model is None:
            return None
        if model.trap:
            return r.sig == SIGFPE
        return r.sig == SIGTRAP and r.f[fc] == model.value and r.f[:fc] + r.f[fc + 1:] == c.f[:fc] + c.f[fc + 1:]
    ok_a, ok_q = right(a), right(q)
    kind = 'same' if same else 'differ'
    if ok_a is False:
        kind += ', engine against the model'
    elif ok_a is None:
        kind += ', not judged'
    elif ok_q is False:
        kind += ', qemu against the model'
    elif not same:
        kind += ' in flags only'
    tot.fp[kind] += 1
    if kind != 'same' and (ok_a is False or not same):
        key = kind, name.partition('/')[0]
        n, text = tot.fp_samples.get(key, (0, None))
        if text is None:
            text = '%s fa=%016x fb=%016x fpcr=%016x: qemu %s %016x fpcr %016x; engine %s %016x fpcr %016x%s' % (
                c.extra[0], va, vb, c.fpcr, SIGNAMES[q.sig], q.f[fc], q.fpcr, SIGNAMES.get(a.sig), a.f[fc], a.fpcr,
                '' if model is None else '; model ' + ('trap' if model.trap else '%016x' % model.value))
        tot.fp_samples[key] = n + 1, text


def make_batch(group, seed, size, moves=True):
    rng = random.Random('%s %d' % (group, seed))
    out = []
    if group == 'operands':
        if seed % 4 == 0:             # all pairs of edge values, a part each time
            pairs = [(a, b) for a in g.EDGE for b in g.EDGE]
            rng.shuffle(pairs)
            pairs = pairs[:size // 14]
        else:
            pairs = [(g.value(rng), g.value(rng)) for _ in range(size // 14)]
        for a, b in pairs:
            out += g.operand_cases(rng, a, b)
    elif group == 'moves':
        for _ in range(size // 2):
            out += g.move_cases(rng, g.fvalue(rng), rng.choice((g.fvalue, g.value))(rng))
    elif group == 'random':
        for _ in range(size):
            out.append(g.Sequence(rng, rng.randint(5, 50), rng.choice((0, 0, 0.1)), moves).case())
    elif group == 'fp':
        for _ in range(size):
            fpcr = FPCR_SAFE | rng.randrange(4) << 58
            out.append(g.fp_case(rng, rng.choice(g.FP_NAMES), fpcr))
    return out


def self_test(eng):
    """Checks without the engine: words against texts, and that every generated case is well defined for qemu"""
    bad = 0
    count = 0
    for group in ('operands', 'moves', 'random', 'fp'):
        cases = make_batch(group, 1, 300)
        for c in cases:
            for w, t in zip(c.words, c.extra):
                count += 1
                text = t
                if ', .' in t:                    # relative branch
                    head, _, dist = t.rpartition('.')
                    text = head + str(4 + 4 * int(dist))
                if axpasm.encode(text) != w:
                    bad += 1
                    print('word and text differ: %08x %s' % (w, t))
        res = eng.run(cases, which=('qemu',))['qemu']
        again = eng.run(cases[7:], which=('qemu',))['qemu']      # other addresses, same results
        allowed = (SIGTRAP, SIGFPE)
        for c, r in zip(cases, res):
            if r.sig not in allowed:
                bad += 1
                print('%s: %s at instruction %d: %s' % (group, SIGNAMES[r.sig], r.pc,
                                                        c.extra[r.pc] if r.pc < len(c.extra) else '?'))
        bad += sum(x.sig != y.sig or x.pc != y.pc for x, y in zip(res[7:], again))
    print('generator: %d instructions checked, %d wrong' % (count, bad))
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--caserun')
    ap.add_argument('--work', required=True)
    ap.add_argument('--seed', type=int, default=None)
    ap.add_argument('--seconds', type=float, default=10)
    ap.add_argument('--rounds', type=int, default=0)
    ap.add_argument('--size', type=int, default=3000)
    ap.add_argument('--groups', default='operands,moves,random,fp')
    ap.add_argument('--no-fp', action='store_true', help='the engine was built without fp.c')
    ap.add_argument('--self-test', action='store_true')
    args = ap.parse_args()
    os.nice(10)
    eng = Engines(args.work, args.caserun)
    if args.self_test:
        return self_test(eng) != 0
    seed = args.seed if args.seed is not None else random.SystemRandom().randrange(1 << 31)
    print('compare: first seed %d, groups %s' % (seed, args.groups), flush=True)
    red, tot = Reducer(eng), Totals()
    tot.partial = args.no_fp
    start, n = time.time(), 0
    while n < args.rounds if args.rounds else time.time() - start < args.seconds:
        for group in args.groups.split(','):
            check_batch(group, seed + n, make_batch(group, seed + n, args.size, not args.no_fp), eng, red, tot)
        n += 1
    print('compare: seeds %d to %d' % (seed, seed + n - 1))
    for group in tot.cases:
        print('  %-9s %8d cases, %9d instructions' % (group, tot.cases[group], tot.insns[group]))
    print('  stops: ' + ', '.join('%s %d' % (SIGNAMES[k], v) for k, v in tot.stops.most_common()))
    if tot.skipped:
        print('  skipped, floating point missing in this build: %d cases' % tot.skipped)
    if tot.fp:
        print('  FP (information only): ' + '; '.join('%s %d' % kv for kv in tot.fp.most_common()))
        for (kind, base), (count, text) in sorted(tot.fp_samples.items()):
            print('    %s, %s x%d: %s' % (kind, base, count, text))
    for sig, (count, _) in tot.kinds.items():
        print('  FAILED: %s, %d cases' % (sig, count))
    print('compare: %s' % ('%d kinds of difference' % len(tot.kinds) if tot.kinds else 'no difference'))
    return bool(tot.kinds)


if __name__ == '__main__':
    sys.exit(main())
