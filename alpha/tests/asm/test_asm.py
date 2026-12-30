#!/usr/bin/env python3
# axp98 - test of the assembler encodings
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
"""Compares every encoding with the opcode tables of the Alpha Architecture Reference Manual, 4th edition,
appendix C (tables C-2 to C-5 and C-15). The numbers below were taken from those tables, not from axpasm.py,
which computes floating point function codes from the qualifier bits.

    test_asm.py [--manual FILE]     FILE = text of the manual (pdftotext -layout): also read the tables from it
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import axpasm
from axpasm import Assembler, encode

# table C-2, "mnemonic opcode[.function]"
C2_OPR = """addl 10.00 addl/v 10.40 addq 10.20 addq/v 10.60 amask 11.61 and 11.00 bic 11.08 bis 11.20 cmoveq 11.24
cmovge 11.46 cmovgt 11.66 cmovlbc 11.16 cmovlbs 11.14 cmovle 11.64 cmovlt 11.44 cmovne 11.26 cmpbge 10.0F
cmpeq 10.2D cmple 10.6D cmplt 10.4D cmpule 10.3D cmpult 10.1D ctlz 1C.32 ctpop 1C.30 cttz 1C.33 eqv 11.48
extbl 12.06 extlh 12.6A extll 12.26 extqh 12.7A extql 12.36 extwh 12.5A extwl 12.16 insbl 12.0B inslh 12.67
insll 12.2B insqh 12.77 insql 12.3B inswh 12.57 inswl 12.1B maxsb8 1C.3E maxsw4 1C.3F maxub8 1C.3C maxuw4 1C.3D
minsb8 1C.38 minsw4 1C.39 minub8 1C.3A minuw4 1C.3B mskbl 12.02 msklh 12.62 mskll 12.22 mskqh 12.72 mskql 12.32
mskwh 12.52 mskwl 12.12 mull 13.00 mull/v 13.40 mulq 13.20 mulq/v 13.60 ornot 11.28 perr 1C.31 pklb 1C.37
pkwb 1C.36 s4addl 10.02 s4addq 10.22 s4subl 10.0B s4subq 10.2B s8addl 10.12 s8addq 10.32 s8subl 10.1B
s8subq 10.3B sextb 1C.00 sextw 1C.01 sll 12.39 sra 12.3C srl 12.34 subl 10.09 subl/v 10.49 subq 10.29
subq/v 10.69 umulh 13.30 unpkbl 1C.35 unpkbw 1C.34 xor 11.40 zap 12.30 zapnot 12.31"""
C2_MEM = """lda 08 ldah 09 ldbu 0A ldwu 0C ldf 20 ldg 21 ldl 28 ldl_l 2A ldq 29 ldq_l 2B ldq_u 0B lds 22 ldt 23 stb 0E
stf 24 stg 25 sts 26 stl 2C stl_c 2E stq 2D stq_c 2F stq_u 0F stt 27 stw 0D"""
C2_BRA = """beq 39 bge 3E bgt 3F blbc 38 blbs 3C ble 3B blt 3A bne 3D br 30 bsr 34 fbeq 31 fbge 36 fbgt 37 fble 33
fblt 32 fbne 35"""
C2_MFC = """ecb E800 excb 0400 fetch 8000 fetch_m A000 mb 4000 rc E000 rpcc C000 rs F000 trapb 0000 wh64 F800
wh64en FC00 wmb 4400"""
C2_FP = """cpys 17.020 cpyse 17.022 cpysn 17.021 cvtlq 17.010 cvtql 17.030 cvtql/v 17.130 cvtql/sv 17.530
fcmoveq 17.02A fcmovge 17.02D fcmovgt 17.02F fcmovle 17.02E fcmovlt 17.02C fcmovne 17.02B mf_fpcr 17.025
mt_fpcr 17.024 itoff 14.014 itofs 14.004 itoft 14.024 cvtst 16.2AC cvtst/s 16.6AC
cmpteq 16.0A5 cmptlt 16.0A6 cmptle 16.0A7 cmptun 16.0A4 cmpteq/su 16.5A5 cmptlt/su 16.5A6 cmptle/su 16.5A7
cmptun/su 16.5A4 cmpgeq 15.0A5 cmpglt 15.0A6 cmpgle 15.0A7 cmpgeq/s 15.4A5 cmpglt/s 15.4A6 cmpgle/s 15.4A7
cvtqf 15.0BC cvtqf/c 15.03C cvtqg 15.0BE cvtqg/c 15.03E"""
# table C-3; opcode 16, sqrt opcode 14
C3_HEAD = 'n c m d u uc um ud su suc sum sud sui suic suim suid'.split()
C3 = """adds 080 000 040 0C0 180 100 140 1C0 580 500 540 5C0 780 700 740 7C0
addt 0A0 020 060 0E0 1A0 120 160 1E0 5A0 520 560 5E0 7A0 720 760 7E0
cvtts 0AC 02C 06C 0EC 1AC 12C 16C 1EC 5AC 52C 56C 5EC 7AC 72C 76C 7EC
divs 083 003 043 0C3 183 103 143 1C3 583 503 543 5C3 783 703 743 7C3
divt 0A3 023 063 0E3 1A3 123 163 1E3 5A3 523 563 5E3 7A3 723 763 7E3
muls 082 002 042 0C2 182 102 142 1C2 582 502 542 5C2 782 702 742 7C2
mult 0A2 022 062 0E2 1A2 122 162 1E2 5A2 522 562 5E2 7A2 722 762 7E2
sqrts 08B 00B 04B 0CB 18B 10B 14B 1CB 58B 50B 54B 5CB 78B 70B 74B 7CB
sqrtt 0AB 02B 06B 0EB 1AB 12B 16B 1EB 5AB 52B 56B 5EB 7AB 72B 76B 7EB
subs 081 001 041 0C1 181 101 141 1C1 581 501 541 5C1 781 701 741 7C1
subt 0A1 021 061 0E1 1A1 121 161 1E1 5A1 521 561 5E1 7A1 721 761 7E1
cvtqs 0BC 03C 07C 0FC - - - - - - - - 7BC 73C 77C 7FC
cvtqt 0BE 03E 07E 0FE - - - - - - - - 7BE 73E 77E 7FE"""
C3_CVTTQ = """n 0AF c 02F v 1AF vc 12F sv 5AF svc 52F svi 7AF svic 72F d 0EF vd 1EF svd 5EF svid 7EF m 06F
vm 16F svm 56F svim 76F"""
# table C-4; opcode 15, sqrt opcode 14
C4_HEAD = 'n c u uc s sc su suc'.split()
C4 = """addf 080 000 180 100 480 400 580 500
cvtdg 09E 01E 19E 11E 49E 41E 59E 51E
addg 0A0 020 1A0 120 4A0 420 5A0 520
cvtgf 0AC 02C 1AC 12C 4AC 42C 5AC 52C
cvtgd 0AD 02D 1AD 12D 4AD 42D 5AD 52D
divf 083 003 183 103 483 403 583 503
divg 0A3 023 1A3 123 4A3 423 5A3 523
mulf 082 002 182 102 482 402 582 502
mulg 0A2 022 1A2 122 4A2 422 5A2 522
sqrtf 08A 00A 18A 10A 48A 40A 58A 50A
sqrtg 0AA 02A 1AA 12A 4AA 42A 5AA 52A
subf 081 001 181 101 481 401 581 501
subg 0A1 021 1A1 121 4A1 421 5A1 521"""
C4_CVTGQ = "n 0AF c 02F v 1AF vc 12F s 4AF sc 42F sv 5AF svc 52F"

# whole instruction words that are well known from published listings
WORDS = [
    ('bis r31, r31, r31', 0x47FF041F),       # nop
    ('cpys f31, f31, f31', 0x5FFF041F),      # fnop
    ('ldq_u r31, 0(sp)', 0x2FFE0000),        # unop
    ('ret r31, (ra), 1', 0x6BFA8001),
    ('jsr ra, (t12), 0', 0x6B5B4000),
    ('jmp r31, (at), 0', 0x6BFC0000),
    ('trapb', 0x60000000), ('excb', 0x60000400), ('mb', 0x60004000), ('wmb', 0x60004400),
    ('lda sp, -16(sp)', 0x23DEFFF0), ('stq ra, 0(sp)', 0xB75E0000), ('ldq ra, 0(sp)', 0xA75E0000),
    ('ldah gp, 1(t12)', 0x27BB0001), ('mov r16, r9', 0x47F00409), ('mov 1, r0', 0x47E03400),
    ('call_pal 0x83', 0x00000083), ('rdteb', 0x000000AB), ('clr r0', 0x47FF0400),
]


def pairs(text):
    t = text.split()
    return zip(t[::2], t[1::2])


def table():
    """(line, expected word) for every entry of the tables"""
    for name, code in pairs(C2_OPR):
        op, fn = (int(x, 16) for x in code.split('.'))
        if name in axpasm.OPR1:
            yield '%s r9, r23' % name, op << 26 | 31 << 21 | 9 << 16 | fn << 5 | 23
            if name in axpasm.NO_LITERAL:
                continue
            yield '%s #0xA5, r23' % name, op << 26 | 31 << 21 | 0xA5 << 13 | 0x1000 | fn << 5 | 23
        else:
            yield '%s r5, r9, r23' % name, op << 26 | 5 << 21 | 9 << 16 | fn << 5 | 23
            if name in axpasm.NO_LITERAL:
                continue
            yield '%s r5, #0xA5, r23' % name, op << 26 | 5 << 21 | 0xA5 << 13 | 0x1000 | fn << 5 | 23
    yield 'implver r7', 0x11 << 26 | 31 << 21 | 1 << 13 | 0x1000 | 0x6C << 5 | 7
    yield 'ftois f9, r3', 0x1C << 26 | 9 << 21 | 31 << 16 | 0x78 << 5 | 3
    yield 'ftoit f9, r3', 0x1C << 26 | 9 << 21 | 31 << 16 | 0x70 << 5 | 3
    for name, code in pairs(C2_MEM):
        f = 'f' if name in axpasm.FMEM else 'r'
        yield '%s %s5, -2(r9)' % (name, f), int(code, 16) << 26 | 5 << 21 | 9 << 16 | 0xFFFE
        yield '%s %s5, 0x7ffc(r9)' % (name, f), int(code, 16) << 26 | 5 << 21 | 9 << 16 | 0x7FFC
    for name, op in (('prefetch', 0x28), ('prefetch_en', 0x29), ('prefetch_m', 0x22), ('prefetch_men', 0x23)):
        yield name + ' 8(r4)', op << 26 | 31 << 21 | 4 << 16 | 8
    for name, code in pairs(C2_BRA):
        f = 'f' if name.startswith('f') else 'r'
        yield '%s %s5, 0' % (name, f), int(code, 16) << 26 | 5 << 21 | 0x1FFFFF     # to itself, pc = 0
        yield '%s %s5, 0x100' % (name, f), int(code, 16) << 26 | 5 << 21 | 0x3F
    for name, h in (('jmp', 0), ('jsr', 1), ('ret', 2), ('jsr_coroutine', 3)):
        yield name + ' r5, (r9), 0x1234', 0x1A << 26 | 5 << 21 | 9 << 16 | h << 14 | 0x1234
    for name, code in pairs(C2_MFC):
        fields = {'rpcc': (' r3', 3, 31), 'rc': (' r3', 3, 31), 'rs': (' r3', 3, 31), 'mb': ('', 0, 0),
                  'wmb': ('', 0, 0), 'trapb': ('', 0, 0), 'excb': ('', 0, 0)}.get(name, (' 0(r10)', 31, 10))
        yield name + fields[0], 0x18 << 26 | fields[1] << 21 | fields[2] << 16 | int(code, 16)
    fp = [(n, int(c[:2], 16), int(c[3:], 16)) for n, c in pairs(C2_FP)]
    for text, head, op in ((C3, C3_HEAD, 0x16), (C4, C4_HEAD, 0x15)):
        for row in text.split('\n'):
            name, *codes = row.split()
            for q, c in zip(head, codes):
                if c != '-':
                    fp.append((name + ('' if q == 'n' else '/' + q), 0x14 if 'sqrt' in name else op, int(c, 16)))
    for name, op, text in (('cvttq', 0x16, C3_CVTTQ), ('cvtgq', 0x15, C4_CVTGQ)):
        fp += [(name + ('' if q == 'n' else '/' + q), op, int(c, 16)) for q, c in pairs(text)]
    for name, op, fn in fp:
        seen_fp.add(name)
        if name.startswith('itof'):
            yield name + ' r5, f23', op << 26 | 5 << 21 | 31 << 16 | fn << 5 | 23
            continue
        n = axpasm.fp_function(name)[2]
        text, fa, fb, fc = {3: (' f5, f9, f23', 5, 9, 23), 2: (' f9, f23', 31, 9, 23),
                            1: (' f9', 9, 9, 9)}[n]
        yield name + text, op << 26 | fa << 21 | fb << 16 | fn << 5 | fc
    for name, code in (('bpt', 0x80), ('bugchk', 0x81), ('callsys', 0x83), ('imb', 0x86), ('gentrap', 0xAA),
                       ('rdunique', 0x9E), ('wrunique', 0x9F), ('halt', 0), ('draina', 2)):
        yield 'call_pal ' + name, code
        yield name, code
    yield 'call_pal 0x3ffffff', 0x3FFFFFF


seen_fp = set()


def check_manual(path):
    """Read table C-2 out of the manual's text and compare opcode and function of every row."""
    rows = {}
    active = False
    for line in open(path, encoding='utf-8', errors='replace'):
        if re.match(r'\s*Table C–2 Common Architecture Instructions', line) and '. .' not in line:
            active = True
        elif 'C.2 IEEE Floating-Point Instructions' in line:
            active = False
        m = re.match(r'\s*([A-Z][A-Z0-9_]+(?:/V)?)\s+(?:(?:Bra|F-P|Mem|Mfc|Mbr|Opr|Pcd)\s+)?'
                     r'([0-9A-F]{2})(?:\.([0-9A-F]{1,4}))?1?(?:\s|$)', line)
        if active and m:
            rows[m.group(1).lower()] = (int(m.group(2), 16), m.group(3))
    bad = 0
    for name, (op, fn) in sorted(rows.items()):
        if name == 'call_pal':
            got, want = 0, op
        else:
            forms = {'implver': ' r1', 'itofs': ' r1, f2', 'itoff': ' r1, f2', 'itoft': ' r1, f2',
                     'ftois': ' f1, r2', 'ftoit': ' f1, r2'}
            if name in forms:
                line = name + forms[name]
            elif name in axpasm.OPR:
                line = name + ' r1, r2, r3'
            elif name in axpasm.OPR1:
                line = name + ' r1, r2'
            elif name in axpasm.MEM:
                line = name + ' r1, 0(r2)'
            elif name in axpasm.FMEM:
                line = name + ' f1, 0(r2)'
            elif name in axpasm.PREFETCH:
                line = name + ' 0(r2)'
            elif name in axpasm.BRANCH:
                line = name + ' r1, 0'
            elif name in axpasm.FBRANCH:
                line = name + ' f1, 0'
            elif name in axpasm.JUMP:
                line = name + ' r1, (r2), 0'
            elif name in ('rc', 'rs', 'rpcc'):
                line = name + ' r1'
            elif name in axpasm.MISC:
                line = name + ('' if name in ('mb', 'wmb', 'excb', 'trapb') else ' 0(r1)')
            else:
                line = name + {1: ' f1', 2: ' f1, f2', 3: ' f1, f2, f3'}[axpasm.fp_function(name)[2]]
            w = encode(line)
            want, got = op, w >> 26
            if fn is not None and op != 0x1A:
                want = op, int(fn, 16)
                got = got, (w & 0xFFFF if op == 0x18 else w >> 5 & (0x7F if len(fn) == 2 else 0x7FF))
                if op == 0x1C and name.startswith('ftoi'):
                    got = got[0], w >> 5 & 0x7F
            elif fn is not None:
                want, got = (op, int(fn, 16)), (got, w >> 14 & 3)
        if want != got:
            bad += 1
            print('manual differs: %s: table %s, assembler %s' % (name, want, got))
    print('manual text: %d rows of table C-2 checked, %d differ' % (len(rows), bad))
    return bad + (len(rows) < 200)


def check_li():
    bad = 0
    values = [0, 1, -1, 0x7FFF, 0x8000, -0x8000, -0x8001, 0x7FFF7FFF, 0x7FFF8000, 0x7FFFFFFF, 0x80000000,
              0xFFFFFFFF, -0x80000000, -0x80000001, 0x7FFFFFFFFFFFFFFF, -0x8000000000000000, 0x123456789ABCDEF0,
              0x7FFF80007FFF8000, 0x8000800080008000, 0xFFFF7FFF80008000, 0x7FFFFFFF80000000]
    values += [0x9E3779B97F4A7C15 * i & axpasm.M64 for i in range(1, 2000)]
    for v in values:
        r = 0
        for w in axpasm.li_sequence(1, v):
            op, rb = w >> 26, w >> 16 & 31
            disp = ((w & 0xFFFF) ^ 0x8000) - 0x8000
            base = 0 if rb == 31 else r
            if op == 8:
                r = base + disp
            elif op == 9:
                r = base + (disp << 16)
            else:
                r = r << 32
            r &= axpasm.M64
        bad += r != v & axpasm.M64
    print('constants: %d checked, %d wrong' % (len(values), bad))
    return bad


def main():
    bad = count = 0
    for line, want in list(table()) + WORDS:
        count += 1
        try:
            got = encode(line)
        except axpasm.AsmError as e:
            got = str(e)
        if got != want:
            bad += 1
            print('%-32s expected %08X got %s' % (line, want, '%08X' % got if isinstance(got, int) else got))
    missing = set(axpasm.fp_mnemonics()) - seen_fp
    if missing:
        bad += 1
        print('not in the tables:', ' '.join(sorted(missing)))
    print('encodings: %d checked, %d wrong' % (count, bad))
    bad += check_li()
    src = Assembler('''
        x = 5
start:  br r31, over
        .quad start, 7
over:   beq r1, start
        la r2, value + x*2
        ldah r3, hi(value)(r31)
        ldl r3, lo(value)(r3)
        .data
        .space 0x9000
value:  .long start, -1
''').link({'text': 0x10000000, 'data': 0x10010000})
    t = bytes(src.sections['text'])
    ok = t[:4] == (0xC3E00004).to_bytes(4, 'little') and t[20:24] == (0xE43FFFFA).to_bytes(4, 'little') \
        and src.symbols['value'] == 0x10019000 \
        and [r[0] for r in src.relocs] == ['quad', 'hi', 'lo', 'hi', 'lo', 'long'] \
        and t[24:28] == (0x245F1002).to_bytes(4, 'little') and t[28:32] == (0x2042900A).to_bytes(4, 'little')
    print('labels and relocations: %s' % ('ok' if ok else 'WRONG'))
    bad += not ok
    if '--manual' in sys.argv:
        bad += check_manual(sys.argv[sys.argv.index('--manual') + 1])
    return bad != 0


if __name__ == '__main__':
    sys.exit(main())
