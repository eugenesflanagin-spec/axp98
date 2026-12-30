/* axp98 - tests for the Alpha floating point operates (alpha/src/fp.c)
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 *
 * Usage: test_fp [random cases, default 1000000] [seed]
 *
 * Three independent checks:
 *  1. every function code of the four opcodes is legal or illegal as in tables C-3 and C-5 of the manual;
 *  2. cases worked out by hand from the manual, each with its reason;
 *  3. random instructions and operands against a reference model. The model does not round by shifting, as
 *     fp.c does: it searches the ordered list of all S or T values for the two neighbours of the exact result
 *     and compares exactly, with wide fixed point integers. With -DHAVE_MPFR the arithmetic results are also
 *     compared with MPFR.
 * The host's rounding mode changes all the time while the tests run, and its state must come back untouched.
 */
#include "axp.h"
#include <fenv.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef HAVE_MPFR
#include <math.h>
#include <mpfr.h>
#endif

__extension__ typedef unsigned __int128 u128;

static unsigned long failures, checks;

/* ---- encodings ------------------------------------------------------------------------------------------ */

#define OP(opcode, fn, a, b, c) ((uint32_t)(opcode) << 26 | (a) << 21 | (b) << 16 | (uint32_t)(fn) << 5 | (c))

/* Table C-3, by row: base codes for "no qualifier, /C, /M, /D" follow from the rounding field, so the rows
 * list the codes with /C and the trap columns that exist. */
static int listed(unsigned opcode, unsigned fn)
{
    static const unsigned arith[] = { 0x000, 0x020, 0x001, 0x021, 0x002, 0x022, 0x003, 0x023, 0x02c, 0x02f };
    static const unsigned fltl[] = { 0x020, 0x021, 0x022, 0x010, 0x030, 0x130, 0x530, 0x02a, 0x02b, 0x02c,
                                     0x02d, 0x02e, 0x02f, 0x024, 0x025 };
    static const unsigned traps[] = { 0x000, 0x100, 0x500, 0x700 };
    unsigned i, t, r;

    if (opcode == 0x17) {
        for (i = 0; i < sizeof fltl / sizeof *fltl; i++) if (fn == fltl[i]) return 1;
        return 0;
    }
    if (opcode == 0x14 && (fn == 0x004 || fn == 0x024)) return 1;
    for (t = 0; t < 4; t++) for (r = 0; r < 0x100; r += 0x40) {
        if (opcode == 0x14 && (fn == (0x00b | traps[t] | r) || fn == (0x02b | traps[t] | r))) return 1;
        if (opcode != 0x16) continue;
        for (i = 0; i < sizeof arith / sizeof *arith; i++) if (fn == (arith[i] | traps[t] | r)) return 1;
        if ((t == 0 || t == 3) && (fn == (0x03c | traps[t] | r) || fn == (0x03e | traps[t] | r))) return 1;
    }
    if (opcode == 0x16)
        for (i = 0x0a4; i <= 0x0a7; i++) if (fn == i || fn == (i | 0x500)) return 1;
    return opcode == 0x16 && (fn == 0x2ac || fn == 0x6ac);
}

static void test_encodings(void)
{
    unsigned opcode, fn;

    for (opcode = 0x14; opcode <= 0x17; opcode++) for (fn = 0; fn < 0x800; fn++) {
        axp_cpu cpu, before;
        uint32_t ret;
        memset(&cpu, 0, sizeof cpu);
        cpu.f[1] = UINT64_C(0x4000000000000000);
        cpu.f[2] = UINT64_C(0x3ff0000000000000);
        cpu.fpcr = UINT64_C(2) << 58;
        before = cpu;
        ret = axp_fp_execute(&cpu, OP(opcode, fn, 1, 2, 3));
        checks++;
        if ((ret != AXP_FP_ILLEGAL) != listed(opcode, fn) ||
            (ret == AXP_FP_ILLEGAL && memcmp(&cpu, &before, sizeof cpu))) {
            printf("FAIL encoding %02x.%03x: returned %x, listed %d\n", opcode, fn, ret, listed(opcode, fn));
            failures++;
        }
    }
}

/* ---- cases by hand -------------------------------------------------------------------------------------- */

/* Trap summary bits; the FPCR status byte uses the same order from bit 52 */
enum { SWC = 1, INV = 2, DZE = 4, OVF = 8, UNF = 16, INE = 32, IOV = 64 };

#define DYN_C    UINT64_C(0)
#define DYN_M    (UINT64_C(1) << 58)
#define DYN_N    (UINT64_C(2) << 58)
#define DYN_P    (UINT64_C(3) << 58)
#define F_INED   (UINT64_C(1) << 62)
#define F_UNFD   (UINT64_C(1) << 61)
#define F_UNDZ   (UINT64_C(1) << 60)
#define F_OVFD   (UINT64_C(1) << 51)
#define F_DZED   (UINT64_C(1) << 50)
#define F_INVD   (UINT64_C(1) << 49)
#define F_DNZ    (UINT64_C(1) << 48)
#define F_DNOD   (UINT64_C(1) << 47)
#define ALL_OFF  (F_INED | F_UNFD | F_OVFD | F_DZED | F_INVD | DYN_N) /* every trap disabled, IEEE denormals */
#define NT_RESET UINT64_C(0x1801000000000000)                        /* what the NT C library's _fpreset sets */

#define X(h) UINT64_C(0x##h)
#define P0   X(0000000000000000)
#define N0   X(8000000000000000)
#define ONE  X(3ff0000000000000)
#define NONE X(bff0000000000000)
#define TWO  X(4000000000000000)
#define THREE X(4008000000000000)
#define PINF X(7ff0000000000000)
#define NINF X(fff0000000000000)
#define QN1  X(7ff8000000000001)
#define QN2  X(fff8000000000002)
#define SN1  X(7ff0000000000001)
#define SN2  X(fff4000000000002)
#define CQN  X(fff8000000000000)
#define TMAX X(7fefffffffffffff)
#define TMIN X(0010000000000000)
#define TDEN X(0000000000000001)
#define TDMX X(000fffffffffffff)
#define SMAX X(47efffffe0000000)
#define SMIN X(3810000000000000)
#define SDEN X(0000000020000000) /* smallest S denormal, 2^-149, as LDS puts it in a register */

/* function codes */
enum { ADDS = 0x080, SUBS, MULS, DIVS, ADDT = 0x0a0, SUBT, MULT, DIVT, CMPTUN, CMPTEQ, CMPTLT, CMPTLE,
       CVTTS = 0x0ac, CVTTQ = 0x0af, CVTQS = 0x0bc, CVTQT = 0x0be, CVTST = 0x2ac, CVTST_S = 0x6ac,
       SQRTS = 0x08b, SQRTT = 0x0ab,
       U = 0x100, V = 0x100, SU = 0x500, SV = 0x500, SUI = 0x700, SVI = 0x700,
       C = -0x080, M = -0x040, D = 0x040 };

typedef struct {
    int opcode, fn;
    uint64_t a, b, fpcr, result;
    unsigned status, summary; /* exceptions recorded in the FPCR, value returned */
    const char *why;
} hand;

static const hand hands[] = {
/* no qualifiers: finite numbers */
{ 0x16, ADDT, ONE, TWO, DYN_N, THREE, 0, 0, "1 + 2 = 3, exact" },
{ 0x16, SUBT, ONE, THREE, DYN_N, X(c000000000000000), 0, 0, "1 - 3 = -2" },
{ 0x16, MULT, THREE, THREE, DYN_N, X(4022000000000000), 0, 0, "3 * 3 = 9" },
{ 0x16, DIVT, ONE, THREE, DYN_N, X(3fd5555555555555), INE, 0, "1/3 = 0.0101..., next bits 01: down; no /I, no trap" },
{ 0x16, DIVT, TWO, THREE, DYN_N, X(3fe5555555555555), INE, 0, "2/3 has the same fraction as 1/3" },
{ 0x16, DIVT + C, ONE, THREE, DYN_N, X(3fd5555555555555), INE, 0, "chopped" },
{ 0x16, DIVT + M, NONE, THREE, DYN_N, X(bfd5555555555556), INE, 0, "-1/3 to minus infinity: magnitude up" },
{ 0x16, DIVT + D, ONE, THREE, DYN_P, X(3fd5555555555556), INE, 0, "FPCR 11: plus infinity" },
{ 0x16, DIVT + D, ONE, THREE, DYN_C, X(3fd5555555555555), INE, 0, "FPCR 00: chopped" },
{ 0x16, DIVT + D, NONE, THREE, DYN_M, X(bfd5555555555556), INE, 0, "FPCR 01: minus infinity" },
{ 0x16, DIVT + D, NONE, THREE, DYN_N, X(bfd5555555555555), INE, 0, "FPCR 10: nearest" },
{ 0x16, DIVT, ONE, THREE, DYN_P, X(3fd5555555555555), INE, 0, "without /D the FPCR mode is ignored" },
{ 0x16, DIVS, ONE, THREE, DYN_N, X(3fd5555560000000), INE, 0, "1/3 in S: 0x3eaaaaab" },
{ 0x16, ADDT, ONE, X(3ca0000000000000), DYN_N, ONE, INE, 0, "1 + 2^-53: tie, even stays" },
{ 0x16, ADDT, X(3ff0000000000001), X(3ca0000000000000), DYN_N, X(3ff0000000000002), INE, 0, "tie, odd goes up" },
{ 0x16, ADDT, ONE, X(3ca0000000000001), DYN_N, X(3ff0000000000001), INE, 0, "just above the tie" },
{ 0x16, SUBT, ONE, X(3c90000000000000), DYN_N, ONE, INE, 0, "1 - 2^-54: tie between 1-2^-53 and 1, even is 1" },
{ 0x16, SUBT + C, ONE, X(0010000000000000), DYN_N, X(3fefffffffffffff), INE, 0, "1 - MIN chopped is just below 1" },
{ 0x16, ADDS, ONE, X(3e70000000000000), DYN_N, ONE, INE, 0, "S: 1 + 2^-24 is a tie, even stays" },
/* signs of zero */
{ 0x16, SUBT, ONE, ONE, DYN_N, P0, 0, 0, "x - x = +0" },
{ 0x16, SUBT + M, ONE, ONE, DYN_N, N0, 0, 0, "x - x = -0 to minus infinity" },
{ 0x16, ADDT, N0, N0, DYN_N, N0, 0, 0, "-0 + -0" },
{ 0x16, ADDT, P0, N0, DYN_N, P0, 0, 0, "+0 + -0" },
{ 0x16, ADDT + M, P0, N0, DYN_N, N0, 0, 0, "+0 + -0 to minus infinity" },
{ 0x16, SUBT + M, P0, N0, DYN_N, P0, 0, 0, "+0 - -0 has equal signs: +0 in every mode" },
{ 0x16, MULT, N0, THREE, DYN_N, N0, 0, 0, "-0 * 3" },
{ 0x16, DIVT, P0, NONE, DYN_N, N0, 0, 0, "0 / -1" },
/* without /S everything not finite traps, whatever the disable bits say */
{ 0x16, ADDT, PINF, ONE, ALL_OFF, PINF, INV, INV, "infinity operand without /S (4.7.7.2)" },
{ 0x16, ADDT, QN1, ONE, ALL_OFF, QN1, INV, INV, "quiet NaN operand without /S" },
{ 0x16, ADDT, TDEN, ONE, ALL_OFF, ONE, INV, INV, "denormal operand: only INV, operand traps come first" },
{ 0x16, ADDT + U, TDEN, P0, ALL_OFF | F_DNZ, P0, INV, INV, "DNZ needs /S; the tiny sum is still a true zero" },
{ 0x16, DIVT, ONE, P0, ALL_OFF, PINF, DZE, DZE, "1/0 without /S" },
{ 0x16, DIVT, P0, P0, DYN_N, CQN, INV, INV, "0/0 is invalid, not division by zero" },
{ 0x16, MULT, TMAX, TWO, ALL_OFF, PINF, OVF | INE, OVF, "overflow without /S; INE recorded, not trapped" },
{ 0x16, CMPTLT, PINF, ONE, DYN_N, P0, 0, 0, "compares take infinities without /S (4.7.7.4)" },
{ 0x16, CMPTLT, NINF, PINF, DYN_N, TWO, 0, 0, "-inf < +inf; true is 2.0" },
{ 0x16, CMPTEQ, QN1, ONE, DYN_N, P0, INV, INV, "NaN compare without /S" },
{ 0x16, CMPTEQ, TDEN, ONE, DYN_N, P0, INV, INV, "denormal compare without /S" },
{ 0x16, CVTTQ, PINF, PINF, DYN_N, P0, INV, INV, "infinity to integer is 0" },
{ 0x16, CVTST, P0, PINF, DYN_N, PINF, INV, INV, "CVTST without /S on infinity" },
{ 0x16, CVTST, P0, SDEN, DYN_N, X(36a0000000000000), INV, INV, "CVTST without /S on a denormal" },
/* underflow */
{ 0x16, MULT, TMIN, X(3fe0000000000000), DYN_N, P0, UNF | INE, 0, "MIN/2 is a denormal: +0, silent without /U" },
{ 0x16, MULT, X(8010000000000000), X(3fd0000000000000), DYN_N, P0, UNF | INE, 0, "negative underflow is +0 too" },
{ 0x16, MULT + U, TMIN, X(3fd0000000000000), ALL_OFF, P0, UNF | INE, UNF, "/U traps; UNFD needs /S" },
{ 0x16, MULT, TMIN, X(3fefffffffffffff), DYN_N, TMIN, INE, 0, "MIN(1-2^-53) rounds to MIN: not tiny (4.7.5)" },
{ 0x16, MULT + C, TMIN, X(3fefffffffffffff), DYN_N, P0, UNF | INE, 0, "the same chopped is below MIN" },
{ 0x16, DIVT + D + SU, TMIN, X(3ff0000000000001), (ALL_OFF & ~DYN_N) | DYN_P, TMIN, INE, 0,
  "MIN/(1+2^-52) to plus infinity delivers MIN: no underflow" },
{ 0x16, MULT + SU, TMIN, X(3fe0000000000000), ALL_OFF, X(0008000000000000), UNF, 0, "exact denormal: UNF, not INE" },
{ 0x16, MULT + SU, TMIN, X(3fe0000000000000), ALL_OFF & ~F_UNFD, X(0008000000000000), UNF, UNF | SWC,
  "UNFD clear: reported with SWC, IEEE result in place" },
{ 0x16, MULT + SU, TMIN, X(3fe0000000000000), ALL_OFF | F_UNDZ, P0, UNF | INE, 0, "UNDZ: true zero, inexact" },
{ 0x16, MULT + SU, TMIN, X(bfe0000000000000), ALL_OFF | F_UNDZ, P0, UNF | INE, 0, "UNDZ: +0 for a negative result" },
{ 0x16, MULT + SUI, TMIN, X(3fe0000000000000), (ALL_OFF & ~F_INED) | F_UNDZ, P0, UNF | INE, INE | SWC,
  "UNDZ makes it inexact, /I reports that" },
{ 0x16, MULT + SU, TMIN, X(8010000000000000), ALL_OFF, N0, UNF | INE, 0, "far below: -0 by IEEE" },
{ 0x16, MULT + D + SU, TMIN, X(8010000000000000), (ALL_OFF & ~DYN_N) | DYN_M, X(8000000000000001), UNF | INE, 0,
  "far below, to minus infinity: smallest denormal" },
{ 0x16, MULT + SU, TMIN, X(3ca0000000000000), ALL_OFF, P0, UNF | INE, 0, "2^-1075 is a tie with 0: even" },
{ 0x16, MULT + SU, TMIN, X(3ca0000000000001), ALL_OFF, TDEN, UNF | INE, 0, "just above that tie" },
{ 0x16, ADDS + SU, SMIN, X(b810000020000000), ALL_OFF, X(8000000020000000), UNF, 0,
  "S: MIN - (MIN + 2^-149) = -2^-149, exact; stored with exponent field 0" },
{ 0x16, MULT, TMIN, X(3fe0000000000000), NT_RESET, P0, UNF | INE, 0, "FPCR of the NT library, code without /S" },
{ 0x16, MULT + SU, TMIN, X(3fe0000000000000), NT_RESET, P0, UNF | INE, UNF | SWC, "the same with /SU: +0" },
/* overflow results by rounding mode, 754 section 7.3 */
{ 0x16, ADDT + SU, TMAX, TMAX, ALL_OFF, PINF, OVF | INE, 0, "nearest: infinity" },
{ 0x16, ADDT + SU + C, TMAX, TMAX, ALL_OFF, TMAX, OVF | INE, 0, "chopped: MAX" },
{ 0x16, ADDT + SU + M, TMAX, TMAX, ALL_OFF, TMAX, OVF | INE, 0, "minus infinity, positive: MAX" },
{ 0x16, ADDT + SU + M, X(ffefffffffffffff), X(ffefffffffffffff), ALL_OFF, NINF, OVF | INE, 0,
  "minus infinity, negative: -infinity" },
{ 0x16, ADDT + SU + D, X(ffefffffffffffff), X(ffefffffffffffff), ALL_OFF | DYN_P, X(ffefffffffffffff), OVF | INE, 0,
  "plus infinity, negative: -MAX" },
{ 0x16, ADDT + SU, TMAX, X(7c90000000000000), ALL_OFF, PINF, OVF | INE, 0, "MAX + 1/2 LSB is a tie: overflow (4.7.5)" },
{ 0x16, ADDT + SU, TMAX, X(7c8fffffffffffff), ALL_OFF, TMAX, INE, 0, "just less than 1/2 LSB more: MAX" },
{ 0x16, ADDT + SU + C, TMAX, X(7c90000000000000), ALL_OFF, TMAX, INE, 0, "chopped below MAX + 1 LSB: no overflow" },
{ 0x16, ADDT + SU, TMAX, TMAX, NT_RESET, PINF, OVF | INE, OVF | SWC, "OVFD clear: reported, result in place" },
{ 0x16, CVTTS + SU, P0, TMAX, ALL_OFF, PINF, OVF | INE, 0, "T MAX does not fit in S" },
{ 0x16, CVTTS + SU + C, P0, TMAX, ALL_OFF, SMAX, OVF | INE, 0, "chopped: S MAX" },
{ 0x16, MULS + SU, SMAX, TWO, ALL_OFF, PINF, OVF | INE, 0, "S overflows at 2^128" },
/* /S: infinities, invalid operations, NaNs */
{ 0x16, ADDT + SU, PINF, ONE, NT_RESET, PINF, 0, 0, "infinity is a valid operand with /S" },
{ 0x16, ADDT + SU, PINF, NINF, ALL_OFF, CQN, INV, 0, "inf - inf: canonical NaN, sign set" },
{ 0x16, SUBT + SU, PINF, PINF, ALL_OFF, CQN, INV, 0, "inf - inf by SUBT" },
{ 0x16, SUBT + SU, PINF, NINF, ALL_OFF, PINF, 0, 0, "inf - -inf" },
{ 0x16, ADDT + SU, PINF, NINF, ALL_OFF & ~F_INVD, CQN, INV, INV | SWC, "INVD clear: reported" },
{ 0x16, MULT + SU, P0, NINF, ALL_OFF, CQN, INV, 0, "0 * inf" },
{ 0x16, MULT + SU, TDEN, NINF, ALL_OFF, NINF, 0, 0, "denormal * inf is fine" },
{ 0x16, MULT + SU, TDEN, NINF, ALL_OFF | F_DNZ, CQN, INV, 0, "DNZ makes it 0 * inf (4.7.7.11)" },
{ 0x16, DIVT + SU, PINF, NINF, ALL_OFF, CQN, INV, 0, "inf / inf" },
{ 0x16, DIVT + SU, ONE, NINF, ALL_OFF, N0, 0, 0, "1 / -inf = -0" },
{ 0x16, DIVT + SU, NONE, P0, ALL_OFF, NINF, DZE, 0, "-1 / 0 = -inf" },
{ 0x16, DIVT + SU, PINF, P0, ALL_OFF, PINF, 0, 0, "inf / 0 is exact, no exception" },
{ 0x16, DIVT + SU, ONE, TDEN, ALL_OFF | F_DNZ, PINF, DZE, 0, "DNZ: dividing by a denormal is dividing by zero" },
{ 0x16, DIVT + SU, TDEN, TDEN, ALL_OFF, ONE, 0, 0, "equal denormals" },
{ 0x16, DIVT + SU, TDEN, TDEN, ALL_OFF | F_DNZ, CQN, INV, 0, "DNZ: 0/0" },
{ 0x16, DIVT + SU, ONE, P0, NT_RESET, PINF, DZE, DZE | SWC, "DZED clear: reported, infinity in place" },
{ 0x16, ADDT + SU, QN1, QN2, ALL_OFF, QN2, 0, 0, "two quiet NaNs: Fb (4.7.10.4)" },
{ 0x16, ADDT + SU, QN1, ONE, ALL_OFF, QN1, 0, 0, "one quiet NaN" },
{ 0x16, ADDT + SU, SN1, ONE, ALL_OFF, QN1, INV, 0, "signaling Fa is made quiet" },
{ 0x16, ADDT + SU, QN1, SN2, ALL_OFF, X(fffc000000000002), INV, 0, "signaling Fb wins over quiet Fa" },
{ 0x16, MULT + SU, SN1, QN2, ALL_OFF, QN2, INV, 0, "quiet Fb wins, signaling Fa still invalid" },
{ 0x16, SUBT + SU, ONE, QN2, ALL_OFF, QN2, 0, 0, "SUBT does not flip the sign of a NaN" },
{ 0x16, ADDT + SU, TDEN, TDEN, ALL_OFF, X(0000000000000002), UNF, 0, "denormal arithmetic, DNOD not needed" },
{ 0x16, ADDT + SU, TDEN, X(8000000000000001), ALL_OFF | F_DNZ, P0, 0, 0, "DNZ: +0 + -0" },
{ 0x16, ADDT + SU, TDEN, ONE, ALL_OFF | F_DNZ, ONE, 0, 0, "DNZ: no inexact from a denormal operand" },
{ 0x16, ADDT + SU, TDEN, ONE, ALL_OFF, ONE, INE, 0, "the same without DNZ is inexact" },
{ 0x16, ADDS + SU, SDEN, SDEN, ALL_OFF, X(0000000040000000), UNF, 0, "S denormals count in units of 2^-149" },
{ 0x16, ADDS + SU, SDEN, SMIN, ALL_OFF, X(3810000020000000), 0, 0, "MIN + 2^-149 is the next S value" },
/* inexact */
{ 0x16, DIVT + SUI, ONE, THREE, ALL_OFF, X(3fd5555555555555), INE, 0, "INED set" },
{ 0x16, DIVT + SUI, ONE, THREE, ALL_OFF & ~F_INED, X(3fd5555555555555), INE, INE | SWC, "/SUI with INED clear" },
{ 0x16, DIVT + SU, ONE, THREE, ALL_OFF & ~F_INED, X(3fd5555555555555), INE, 0, "/SU never traps inexact" },
/* compares */
{ 0x16, CMPTEQ + SU, P0, N0, ALL_OFF, TWO, 0, 0, "+0 = -0" },
{ 0x16, CMPTLT + SU, N0, P0, ALL_OFF, P0, 0, 0, "-0 < +0 is false" },
{ 0x16, CMPTLE + SU, N0, P0, ALL_OFF, TWO, 0, 0, "-0 <= +0" },
{ 0x16, CMPTLT + SU, X(c008000000000000), X(c000000000000000), ALL_OFF, TWO, 0, 0, "-3 < -2" },
{ 0x16, CMPTLE + SU, TWO, ONE, ALL_OFF, P0, 0, 0, "2 <= 1" },
{ 0x16, CMPTUN + SU, QN1, ONE, ALL_OFF, TWO, 0, 0, "unordered with a quiet NaN is silent" },
{ 0x16, CMPTUN + SU, ONE, SN1, ALL_OFF, TWO, INV, 0, "a signaling NaN is invalid even here" },
{ 0x16, CMPTUN + SU, ONE, PINF, ALL_OFF, P0, 0, 0, "ordered" },
{ 0x16, CMPTEQ + SU, QN1, QN1, ALL_OFF, P0, 0, 0, "NaN is not equal to itself, silent" },
{ 0x16, CMPTLT + SU, QN1, ONE, ALL_OFF, P0, INV, 0, "LT with a quiet NaN is invalid" },
{ 0x16, CMPTLE + SU, ONE, QN1, NT_RESET, P0, INV, INV | SWC, "LE too; INVD clear" },
{ 0x16, CMPTLT + SU, P0, TDEN, ALL_OFF, TWO, 0, 0, "0 < denormal" },
{ 0x16, CMPTLT + SU, P0, TDEN, ALL_OFF | F_DNZ, P0, 0, 0, "DNZ: 0 < 0" },
{ 0x16, CMPTEQ + SU, TDEN, X(8000000000000005), ALL_OFF | F_DNZ, TWO, 0, 0, "DNZ: +0 = -0" },
/* CVTTQ */
{ 0x16, CVTTQ, P0, X(4004000000000000), DYN_N, 2, INE, 0, "2.5 to nearest: even" },
{ 0x16, CVTTQ, P0, X(400c000000000000), DYN_N, 4, INE, 0, "3.5 to nearest: even" },
{ 0x16, CVTTQ + C, P0, X(c00c000000000000), DYN_N, (uint64_t)-3, INE, 0, "-3.5 chopped" },
{ 0x16, CVTTQ + M, P0, X(c00c000000000000), DYN_N, (uint64_t)-4, INE, 0, "-3.5 to minus infinity" },
{ 0x16, CVTTQ + D, P0, X(400c000000000000), DYN_P, 4, INE, 0, "3.5 to plus infinity" },
{ 0x16, CVTTQ, P0, X(3fe0000000000000), DYN_N, 0, INE, 0, "0.5 to nearest: 0" },
{ 0x16, CVTTQ, P0, X(3fe0000000000001), DYN_N, 1, INE, 0, "just above 0.5" },
{ 0x16, CVTTQ + M, P0, X(8010000000000000), DYN_N, (uint64_t)-1, INE, 0, "-MIN to minus infinity" },
{ 0x16, CVTTQ + V, P0, X(43dfffffffffffff), DYN_N, X(7ffffffffffffc00), 0, 0, "largest T below 2^63" },
{ 0x16, CVTTQ + V, P0, X(c3e0000000000000), DYN_N, X(8000000000000000), 0, 0, "-2^63 fits" },
{ 0x16, CVTTQ, P0, X(43e0000000000000), DYN_N, X(8000000000000000), IOV | INE, 0, "2^63: low bits, silent without /V" },
{ 0x16, CVTTQ + V, P0, X(43e0000000000000), ALL_OFF, X(8000000000000000), IOV | INE, IOV, "/V traps" },
{ 0x16, CVTTQ + SV, P0, X(43e0000000000000), ALL_OFF, X(8000000000000000), IOV | INE, 0, "/SV: INVD masks it" },
{ 0x16, CVTTQ + SV, P0, X(43e0000000000000), NT_RESET, X(8000000000000000), IOV | INE, IOV | SWC, "INVD clear" },
{ 0x16, CVTTQ, P0, X(c3f8000000000001), DYN_N, X(7ffffffffffff000), IOV | INE, 0,
  "-(1.5*2^64 + 2^12) modulo 2^64 = 2^63 - 2^12" },
{ 0x16, CVTTQ, P0, X(4430000000000001), DYN_N, X(0000000000010000), IOV | INE, 0, "2^68 + 2^16: low 64 bits" },
{ 0x16, CVTTQ, P0, X(7fe0000000000001), DYN_N, 0, IOV | INE, 0, "far too large: low bits are 0" },
{ 0x16, CVTTQ + SV, P0, QN1, ALL_OFF, 0, INV, 0, "NaN to integer is 0 and invalid (4.7.7.4)" },
{ 0x16, CVTTQ + SV, P0, NINF, NT_RESET, 0, INV, INV | SWC, "infinity to integer" },
{ 0x16, CVTTQ + SVI, P0, TDEN, ALL_OFF & ~F_INED, 0, INE, INE | SWC, "denormal rounds to 0, inexact" },
{ 0x16, CVTTQ + SVI, P0, TDEN, (ALL_OFF & ~F_INED) | F_DNZ, 0, 0, 0, "DNZ: 0 is exact" },
/* integer to floating */
{ 0x16, CVTQT, P0, (uint64_t)-1, DYN_N, NONE, 0, 0, "-1" },
{ 0x16, CVTQT, P0, 0, DYN_M, P0, 0, 0, "integer 0 is +0 in every mode" },
{ 0x16, CVTQT, P0, X(8000000000000000), DYN_N, X(c3e0000000000000), 0, 0, "-2^63" },
{ 0x16, CVTQT, P0, X(7fffffffffffffff), DYN_N, X(43e0000000000000), INE, 0, "2^63 - 1 rounds up" },
{ 0x16, CVTQT + C, P0, X(7fffffffffffffff), DYN_N, X(43dfffffffffffff), INE, 0, "chopped" },
{ 0x16, CVTQT, P0, X(0020000000000001), DYN_N, X(4340000000000000), INE, 0, "2^53 + 1 is a tie: even" },
{ 0x16, CVTQS, P0, X(0000000001000001), DYN_N, X(4170000000000000), INE, 0, "S: 2^24 + 1 is a tie: even" },
{ 0x16, CVTQS, P0, X(0020000020000001), DYN_N, X(4340000020000000), INE, 0,
  "2^53 + 2^29 + 1 is just above the S tie: up. Rounding to T first would lose the 1 and go down" },
{ 0x16, CVTQS + SUI, P0, X(0000000001000001), ALL_OFF & ~F_INED, X(4170000000000000), INE, INE | SWC, "/SUI" },
/* S and T conversion */
{ 0x16, CVTTS, P0, X(3ff0000010000000), DYN_N, ONE, INE, 0, "1 + 2^-24: tie, even" },
{ 0x16, CVTTS, P0, X(3ff0000010000001), DYN_N, X(3ff0000020000000), INE, 0, "just above the tie" },
{ 0x16, CVTTS + SU, P0, X(36a0000000000000), ALL_OFF, SDEN, UNF, 0, "2^-149 is an exact S denormal" },
{ 0x16, CVTTS + SU, P0, X(3690000000000000), ALL_OFF, P0, UNF | INE, 0, "2^-150: tie with 0" },
{ 0x16, CVTTS, P0, X(b6a0000000000000), DYN_N, P0, UNF | INE, 0, "without /S: +0" },
{ 0x16, CVTTS + SU, P0, X(380fffffffffffff), ALL_OFF, SMIN, INE, 0, "rounds up to S MIN: not tiny" },
{ 0x16, CVTTS + SU, P0, TDEN, ALL_OFF, P0, UNF | INE, 0, "T denormal is far below S" },
{ 0x16, CVTTS + SU, P0, X(8000000000000001), ALL_OFF | F_DNZ, N0, 0, 0, "DNZ: -0, exact" },
{ 0x16, CVTTS + SU, P0, X(7ff0000000000001), ALL_OFF, X(7ff8000000000000), INV, 0, "NaN: quiet, bits 28-0 clear" },
{ 0x16, CVTTS + SU, P0, NINF, ALL_OFF, NINF, 0, 0, "infinity" },
{ 0x16, CVTST_S, P0, SDEN, ALL_OFF, X(36a0000000000000), 0, 0, "S denormal becomes a normal T value" },
{ 0x16, CVTST_S, P0, X(800fffffe0000000), ALL_OFF, X(b80fffffc0000000), 0, 0, "largest negative S denormal" },
{ 0x16, CVTST_S, P0, X(8000000020000000), ALL_OFF | F_DNZ, N0, 0, 0, "DNZ: -0" },
{ 0x16, CVTST_S, P0, X(fff4000020000000), ALL_OFF, X(fffc000020000000), INV, 0, "signaling NaN made quiet" },
{ 0x16, CVTST, P0, X(c00921fb60000000), DYN_N, X(c00921fb60000000), 0, 0, "identity for finite values" },
/* square root */
{ 0x14, SQRTT, P0, X(4022000000000000), DYN_N, THREE, 0, 0, "sqrt 9" },
{ 0x14, SQRTT, P0, TWO, DYN_N, X(3ff6a09e667f3bcd), INE, 0, "sqrt 2, known constant" },
{ 0x14, SQRTT + C, P0, TWO, DYN_N, X(3ff6a09e667f3bcc), INE, 0, "chopped" },
{ 0x14, SQRTS, P0, TWO, DYN_N, X(3ff6a09e60000000), INE, 0, "S: 0x3fb504f3" },
{ 0x14, SQRTT, P0, N0, DYN_N, N0, 0, 0, "sqrt -0 = -0, no exception" },
{ 0x14, SQRTT, P0, NONE, DYN_N, CQN, INV, INV, "negative" },
{ 0x14, SQRTT + SU, P0, NINF, ALL_OFF, CQN, INV, 0, "-infinity" },
{ 0x14, SQRTT + SU, P0, PINF, ALL_OFF, PINF, 0, 0, "+infinity" },
{ 0x14, SQRTT + SU, P0, TDEN, ALL_OFF, X(1e60000000000000), 0, 0, "sqrt 2^-1074 = 2^-537" },
{ 0x14, SQRTT + SU, P0, X(8000000000000001), ALL_OFF, CQN, INV, 0, "negative denormal" },
{ 0x14, SQRTT + SU, P0, X(8000000000000001), ALL_OFF | F_DNZ, N0, 0, 0, "DNZ: -0 (4.7.7.11)" },
{ 0x14, SQRTS + SU, P0, SDEN, ALL_OFF, X(3b46a09e60000000), INE, 0, "sqrt 2^-149 = sqrt 2 * 2^-75" },
/* opcode 17: no checks at all */
{ 0x17, 0x020, N0, SN1, DYN_N, X(fff0000000000001), 0, 0, "CPYS leaves a signaling NaN alone" },
{ 0x17, 0x021, N0, X(c008000000000000), DYN_N, THREE, 0, 0, "CPYSN" },
{ 0x17, 0x022, X(c00fffffffffffff), X(3ff0000000000005), DYN_N, X(c000000000000005), 0, 0, "CPYSE" },
{ 0x17, 0x010, P0, X(c000000000000000), DYN_N, X(ffffffffc0000000), 0, 0, "CVTLQ: bits 63:62 are 31:30" },
{ 0x17, 0x010, P0, X(7fffffffffffffff), DYN_N, X(000000007fffffff), 0, 0, "CVTLQ ignores 61:59 and 28:0" },
{ 0x17, 0x030, P0, X(00000000ffffffff), DYN_N, X(c7ffffffe0000000), IOV | INE, 0, "CVTQL 2^32-1: overflow, silent" },
{ 0x17, 0x030, P0, X(ffffffffffffffff), DYN_N, X(c7ffffffe0000000), 0, 0, "CVTQL -1" },
{ 0x17, 0x130, P0, X(0000000080000000), DYN_N, X(8000000000000000), IOV | INE, IOV, "CVTQL/V 2^31" },
{ 0x17, 0x130, P0, X(ffffffff80000000), DYN_N, X(8000000000000000), 0, 0, "CVTQL/V -2^31 fits" },
{ 0x17, 0x530, P0, X(ffffffff7fffffff), NT_RESET, X(47ffffffe0000000), IOV | INE, IOV | SWC, "CVTQL/SV -2^31-1" },
{ 0x17, 0x530, P0, X(0000000080000000), ALL_OFF, X(8000000000000000), IOV | INE, 0, "CVTQL/SV with INVD" },
};

/* The condition of FCMOV depends on the class of Fa only. Rows: EQ NE LT GE LE GT. */
static const struct { uint64_t a; const char *moves; } fcmov[] = {
    { P0, "100110" }, { N0, "100110" }, { ONE, "010101" }, { NONE, "011010" }, { QN1, "010101" },
    { QN2, "011010" }, { TDEN, "010101" }, { X(8000000000000001), "011010" } };

static uint64_t with_status(uint64_t fpcr, unsigned status)
{
    fpcr |= (uint64_t)(status >> 1) << 52;
    return fpcr >> 52 & 0x3f ? fpcr | UINT64_C(1) << 63 : fpcr;
}

static void report(const char *what, uint32_t insn, uint64_t a, uint64_t b, uint64_t fpcr, const axp_cpu *got,
                   uint32_t ret, uint64_t result, uint64_t new_fpcr, uint32_t summary)
{
    if (++failures > 40) return;
    printf("FAIL %02x.%03x a=%016" PRIx64 " b=%016" PRIx64 " fpcr=%016" PRIx64 " (%s)\n"
           "     got  %016" PRIx64 " fpcr=%016" PRIx64 " summary=%02x\n"
           "     want %016" PRIx64 " fpcr=%016" PRIx64 " summary=%02x\n",
           insn >> 26, insn >> 5 & 0x7ff, a, b, fpcr, what, got->f[3], got->fpcr, ret, result, new_fpcr, summary);
}

static void check(const char *what, uint32_t insn, uint64_t a, uint64_t b, uint64_t fpcr,
                  uint64_t result, unsigned status, uint32_t summary)
{
    axp_cpu cpu;
    uint32_t ret;
    uint64_t want = with_status(fpcr, status);

    memset(&cpu, 0, sizeof cpu);
    cpu.f[1] = a;
    cpu.f[2] = b;
    cpu.f[3] = X(1234567812345678);
    cpu.fpcr = fpcr;
    ret = axp_fp_execute(&cpu, insn);
    checks++;
    if (cpu.f[3] != result || cpu.fpcr != want || ret != summary || cpu.f[1] != a || cpu.f[2] != b)
        report(what, insn, a, b, fpcr, &cpu, ret, result, want, summary);
}

static void expect(int ok, const char *what)
{
    checks++;
    if (!ok) {
        failures++;
        printf("FAIL %s\n", what);
    }
}

static void test_by_hand(void)
{
    static const struct { uint32_t mem; uint64_t reg; } s[] = {
        { 0x00000000, P0 }, { 0x80000000, N0 }, { 0x3f800000, ONE }, { 0x7f800000, PINF }, { 0xffc00000, CQN },
        { 0x00000001, SDEN }, { 0x00800000, SMIN }, { 0x7f7fffff, SMAX }, { 0x40000000, TWO },
        { 0x7f800001, X(7ff0000020000000) } }; /* table 2-2 */
    axp_cpu cpu;
    unsigned i, k;
    uint64_t v;

    for (i = 0; i < sizeof hands / sizeof *hands; i++) {
        const hand *h = &hands[i];
        check(h->why, OP(h->opcode, h->fn, 1, 2, 3), h->a, h->b, h->fpcr, h->result, h->status, h->summary);
    }
    for (i = 0; i < sizeof fcmov / sizeof *fcmov; i++) {
        static const int fn[] = { 0x2a, 0x2b, 0x2c, 0x2d, 0x2e, 0x2f };
        for (k = 0; k < 6; k++)
            check("FCMOV", OP(0x17, fn[k], 1, 2, 3), fcmov[i].a, SN1, DYN_N,
                  fcmov[i].moves[k] == '1' ? SN1 : X(1234567812345678), 0, 0);
    }
    for (i = 0; i < sizeof s / sizeof *s; i++) {
        expect(axp_s_to_reg(s[i].mem) == s[i].reg, "axp_s_to_reg");
        expect(axp_reg_to_s(s[i].reg) == s[i].mem, "axp_reg_to_s");
    }
    for (v = 0; v <= UINT32_MAX; v += 4093) /* STS undoes LDS for every pattern */
        expect(axp_reg_to_s(axp_s_to_reg((uint32_t)v)) == (uint32_t)v, "LDS then STS");
    expect(axp_reg_to_s(X(7800000000000000) | 1) == 0x40000000, "STS ignores bits 61:59 and 28:0");

    memset(&cpu, 0, sizeof cpu);
    cpu.f[1] = ~UINT64_C(0);
    axp_fp_execute(&cpu, OP(0x17, 0x024, 1, 1, 1));
    expect(cpu.fpcr == X(ffff800000000000), "MT_FPCR: bits 46:0 read as zero");
    cpu.f[1] = F_INED | F_DNOD | UINT64_C(1) << 63;
    axp_fp_execute(&cpu, OP(0x17, 0x024, 1, 1, 1));
    expect(cpu.fpcr == (F_INED | F_DNOD), "MT_FPCR: SUM cannot be written, it follows bits 57:52");
    cpu.f[1] = UINT64_C(1) << 57;
    axp_fp_execute(&cpu, OP(0x17, 0x024, 1, 1, 1));
    axp_fp_execute(&cpu, OP(0x17, 0x025, 4, 4, 4));
    expect(cpu.f[4] == X(8200000000000000), "MF_FPCR shows SUM");

    cpu.r[5] = X(ffffffff3f800000);
    axp_fp_execute(&cpu, OP(0x14, 0x004, 5, 31, 6));
    expect(cpu.f[6] == ONE, "ITOFS uses the low longword");
    axp_fp_execute(&cpu, OP(0x14, 0x024, 5, 31, 6));
    expect(cpu.f[6] == X(ffffffff3f800000), "ITOFT copies");
    cpu.r[31] = 77;
    axp_fp_execute(&cpu, OP(0x14, 0x024, 31, 31, 6));
    expect(cpu.f[6] == 0, "ITOFT from R31");

    cpu.f[31] = ONE; /* must be ignored as a source and never written */
    cpu.f[1] = ONE;
    cpu.fpcr = DYN_N;
    axp_fp_execute(&cpu, OP(0x16, ADDT, 31, 1, 6));
    expect(cpu.f[6] == ONE, "F31 reads as zero");
    expect(axp_fp_execute(&cpu, OP(0x16, DIVT, 1, 31, 31)) == 0 && cpu.f[31] == ONE && cpu.fpcr == DYN_N,
           "destination F31: no trap, no status, no write");
    cpu.f[1] = THREE;
    axp_fp_execute(&cpu, OP(0x16, MULT, 1, 1, 1));
    expect(cpu.f[1] == X(4022000000000000), "source and destination may be the same register");
    cpu.fpcr = with_status(DYN_N, INE);
    axp_fp_execute(&cpu, OP(0x16, ADDT, 1, 1, 1));
    expect(cpu.fpcr == with_status(DYN_N, INE), "status bits are never cleared by arithmetic");
}

/* ---- reference model ------------------------------------------------------------------------------------ */

/* Unsigned fixed point: word UNIT holds the integer bits 0 to 63, lower words the fraction. Wide enough for
 * the product of two denormals and of two huge numbers. */
enum { WORDS = 70, UNIT = 36 };
typedef struct { uint64_t w[WORDS]; } wide;

static wide wide_of(u128 m, int e) /* m * 2^e, exact */
{
    wide r;
    int pos = UNIT * 64 + e, i = pos / 64, sh = pos % 64;
    u128 lo = (u128)(uint64_t)m << sh, hi = (u128)(uint64_t)(m >> 64) << sh;

    memset(&r, 0, sizeof r);
    if (pos < 0 || i + 3 > WORDS) abort();
    r.w[i] = (uint64_t)lo;
    hi += (uint64_t)(lo >> 64);
    r.w[i + 1] = (uint64_t)hi;
    r.w[i + 2] = (uint64_t)(hi >> 64);
    return r;
}

static int wide_cmp(const wide *a, const wide *b)
{
    int i;
    for (i = WORDS - 1; i >= 0; i--) if (a->w[i] != b->w[i]) return a->w[i] < b->w[i] ? -1 : 1;
    return 0;
}

static wide wide_add(const wide *a, const wide *b, int subtract) /* subtract needs a >= b */
{
    wide r;
    u128 carry = subtract ? 1 : 0;
    int i;
    for (i = 0; i < WORDS; i++) {
        carry += (u128)a->w[i] + (subtract ? ~b->w[i] : b->w[i]);
        r.w[i] = (uint64_t)carry;
        carry >>= 64;
    }
    return r;
}

/* A number of a format by its position k in the ordered list of magnitudes; k is the IEEE bit pattern. The
 * place after MAX counts as 2^(EMAX+1). */
typedef struct { int fbits, emin; uint64_t minimum, infinity; } layout;
static const layout layout_s = { 23, -126, UINT64_C(1) << 23, UINT64_C(0xff) << 23 };
static const layout layout_t = { 52, -1022, UINT64_C(1) << 52, UINT64_C(0x7ff) << 52 };

static void magnitude(const layout *l, uint64_t k, uint64_t *m, int *e)
{
    uint64_t field = k >> l->fbits, frac = k & (l->minimum - 1);
    *m = field ? frac | l->minimum : frac;
    *e = l->emin - l->fbits + (field ? (int)field - 1 : 0);
}

enum { NAN_Q = 1, NAN_S, INFTY, NUMBER };
typedef struct { int cls, neg, den; uint64_t m; int e; uint64_t bits; } ref_operand;

static ref_operand ref_unpack(uint64_t bits, int single, int dnz)
{
    ref_operand o;
    int field = (int)(bits >> 52 & 0x7ff);

    o.bits = bits;
    o.neg = bits >> 63 != 0;
    magnitude(&layout_t, bits & ~N0, &o.m, &o.e);
    o.cls = field != 0x7ff ? NUMBER : !(bits << 12) ? INFTY : bits & QN1 & QN2 & X(0008000000000000) ? NAN_Q : NAN_S;
    o.den = field == 0 && bits << 12;
    if (o.den && single) o.e += 1022 - 126; /* register image of an S denormal */
    if (o.den && dnz) o.m = 0;
    return o;
}

enum { R_CHOP, R_MINUS, R_NEAR, R_PLUS };

/* Exact value: rhs / (f * 2^fe), or the square root of rhs. Finds the correct S or T result. */
typedef struct { wide rhs; uint64_t f; int fe, root; } exact;

static int candidate_cmp(const exact *x, uint64_t m, int e) /* sign of (m*2^e) - |value| */
{
    wide lhs = x->root ? wide_of((u128)m * m, 2 * e) : wide_of((u128)m * x->f, e + x->fe);
    return wide_cmp(&lhs, &x->rhs);
}

static uint64_t ref_round(const exact *x, int neg, int single, int mode, int zero_tiny, unsigned *exc)
{
    const layout *l = single ? &layout_s : &layout_t;
    uint64_t lo = 0, hi = l->infinity, m, k;
    int e, inexact, away = 0;

    while (lo < hi) { /* largest k whose value is not above the exact one */
        uint64_t mid = lo + (hi - lo + 1) / 2;
        magnitude(l, mid, &m, &e);
        if (candidate_cmp(x, m, e) <= 0) lo = mid; else hi = mid - 1;
    }
    magnitude(l, lo, &m, &e);
    inexact = candidate_cmp(x, m, e) != 0;
    if (inexact) {
        int c = candidate_cmp(x, 2 * m + 1, e - 1); /* the point half way to the next one */
        if (mode == R_NEAR) away = c < 0 || (c == 0 && (lo & 1));
        else away = mode == (neg ? R_MINUS : R_PLUS);
    }
    k = lo == l->infinity ? lo : lo + (uint64_t)away;
    if (k == l->infinity) {
        *exc |= OVF | INE;
        if (mode == R_CHOP || mode == (neg ? R_PLUS : R_MINUS)) k--;
    } else if (k < l->minimum) {
        *exc |= UNF | (inexact || zero_tiny ? INE : 0);
        if (zero_tiny) return 0;
    } else if (inexact) *exc |= INE;
    if (single) { /* table 2-2, written as arithmetic on the exponent field */
        uint64_t field = k >> 23, frac = k & 0x7fffff;
        k = (field == 255 ? 2047 : field ? field + 896 : 0) << 52 | frac << 29;
    }
    return k | (neg ? N0 : 0);
}

static uint64_t ref_integer(const ref_operand *o, int mode, unsigned *exc)
{
    wide x = wide_of(o->m, o->e);
    uint64_t n = x.w[UNIT];
    int i, half = x.w[UNIT - 1] >> 63 != 0, below = (x.w[UNIT - 1] << 1) != 0, large = 0;

    for (i = 0; i < UNIT - 1; i++) below |= x.w[i] != 0;
    for (i = UNIT + 1; i < WORDS; i++) large |= x.w[i] != 0;
    if (half || below) {
        *exc |= INE;
        if (mode == R_NEAR ? half && (below || (n & 1)) : mode == (o->neg ? R_MINUS : R_PLUS)) n++;
    }
    if (large || n > N0 || (n == N0 && !o->neg)) *exc |= IOV | INE;
    return o->neg ? 0 - n : n;
}

static uint64_t ref_execute(uint32_t insn, uint64_t av, uint64_t bv, uint64_t fpcr, unsigned *status,
                            uint32_t *summary)
{
    unsigned opcode = insn >> 26, fn = insn >> 5 & 0x7ff, op = fn & 0x3f, exc = 0, traps;
    int soft = fn >> 10, mode = (int)(fn >> 6 & 3), single, binary, compares, zero_tiny, i;
    int cvtst = fn == CVTST || fn == CVTST_S;
    static const struct { unsigned exc; int bit; } disable[] = {
        { INV, 49 }, { IOV, 49 }, { DZE, 50 }, { OVF, 51 }, { UNF, 61 }, { INE, 62 } };
    ref_operand a, b;
    uint64_t r = 0;
    exact x;

    if (mode == 3) mode = (int)(fpcr >> 58 & 3);
    single = opcode == 0x14 ? op == 0x0b : op < 4 || op == 0x3c || (op == 0x2c && !cvtst);
    binary = opcode == 0x16 && (op & 0xf) < 8;
    compares = opcode == 0x16 && op >= 0x24 && op <= 0x27;
    zero_tiny = !soft || (fpcr & F_UNDZ);
    a = ref_unpack(binary ? av : 0, op < 4, soft && (fpcr & F_DNZ));
    b = ref_unpack(bv, op < 4 || cvtst || (opcode == 0x14 && single), soft && (fpcr & F_DNZ));
    memset(&x, 0, sizeof x);
    x.f = 1;

    if (opcode == 0x16 && op >= 0x3c) { /* CVTQS, CVTQT */
        int neg = bv >> 63 != 0;
        x.rhs = wide_of(neg ? 0 - bv : bv, 0);
        r = bv ? ref_round(&x, neg, single, mode, zero_tiny, &exc) : 0;
    } else if (compares) {
        int nan = a.cls <= NAN_S || b.cls <= NAN_S, order = 0;
        if (nan) {
            if (a.cls == NAN_S || b.cls == NAN_S || op >= 0x26) exc = INV;
        } else {
            wide wa = a.cls == INFTY ? wide_of(1, 1024) : wide_of(a.m, a.e);
            wide wb = b.cls == INFTY ? wide_of(1, 1024) : wide_of(b.m, b.e);
            static const wide none;
            if (!wide_cmp(&wa, &none)) a.neg = 0;
            if (!wide_cmp(&wb, &none)) b.neg = 0;
            order = a.neg != b.neg ? (a.neg ? -1 : 1) : a.neg ? wide_cmp(&wb, &wa) : wide_cmp(&wa, &wb);
        }
        r = (op == 0x24 ? nan : !nan && (op == 0x25 ? order == 0 : op == 0x26 ? order < 0 : order <= 0)) ? TWO : 0;
    } else if (op == 0x2f && opcode == 0x16) {
        if (b.cls != NUMBER) exc = INV;
        else r = ref_integer(&b, mode, &exc);
    } else if (a.cls <= NAN_S || b.cls <= NAN_S) {
        r = (b.cls <= NAN_S ? b.bits : a.bits) | X(0008000000000000);
        if (single) r = r >> 29 << 29;
        if (a.cls == NAN_S || b.cls == NAN_S) exc = INV;
    } else {
        int kind = opcode == 0x14 ? 4 : (int)(op & 0xf), neg = b.neg, bad = 0, inf = 0;
        if (kind == 1) { neg = b.neg = !b.neg; kind = 0; }
        if (kind == 0) { /* add */
            if (a.cls == INFTY || b.cls == INFTY) {
                bad = a.cls == b.cls && a.neg != b.neg;
                inf = 1;
                neg = a.cls == INFTY ? a.neg : b.neg;
            } else {
                wide wa = wide_of(a.m, a.e), wb = wide_of(b.m, b.e);
                int c = wide_cmp(&wa, &wb);
                if (a.neg == b.neg) x.rhs = wide_add(&wa, &wb, 0);
                else if (c >= 0) { x.rhs = wide_add(&wa, &wb, 1); neg = c ? a.neg : mode == R_MINUS; }
                else x.rhs = wide_add(&wb, &wa, 1);
            }
        } else if (kind == 2) {
            neg = a.neg ^ b.neg;
            if (a.cls == INFTY || b.cls == INFTY) {
                inf = 1;
                bad = (a.cls == NUMBER && !a.m) || (b.cls == NUMBER && !b.m);
            } else x.rhs = wide_of((u128)a.m * b.m, a.e + b.e);
        } else if (kind == 3) {
            neg = a.neg ^ b.neg;
            if (a.cls == INFTY) { inf = 1; bad = b.cls == INFTY; }
            else if (b.cls == NUMBER && !b.m) { inf = 1; bad = !a.m; if (!bad) exc = DZE; }
            else if (b.cls == NUMBER) { x.rhs = wide_of(a.m, a.e); x.f = b.m; x.fe = b.e; }
        } else if (kind == 4) {
            if (b.cls == INFTY) { inf = 1; bad = b.neg; }
            else { bad = b.neg && b.m; x.root = 1; x.rhs = wide_of(b.m, b.e); }
        } else { /* CVTTS, CVTST */
            if (b.cls == INFTY) inf = 1; else x.rhs = wide_of(b.m, b.e);
        }
        if (bad) { exc = INV; r = CQN; }
        else if (inf) r = neg ? NINF : PINF;
        else {
            static const wide none;
            if (!wide_cmp(&x.rhs, &none)) r = neg ? N0 : P0;
            else r = ref_round(&x, neg, single, mode, zero_tiny, &exc);
        }
    }
    if (!soft && !(opcode == 0x16 && op >= 0x3c)) {
        int nonfinite = a.den || b.den || a.cls <= NAN_S || b.cls <= NAN_S ||
                        (!compares && (a.cls == INFTY || b.cls == INFTY));
        if (nonfinite) exc = INV;
    }

    traps = exc & (INV | DZE | OVF);
    if (fn & 0x100) traps |= exc & (UNF | IOV);
    if (fn >> 8 == 7) traps |= exc & INE;
    for (i = 0; i < 6; i++) if (soft && (fpcr >> disable[i].bit & 1)) traps &= ~disable[i].exc;
    *summary = traps ? traps | (soft ? SWC : 0) : 0;
    *status = exc;
    return r;
}

/* ---- random cases --------------------------------------------------------------------------------------- */

static uint64_t seed;
static uint64_t rnd64(void) /* splitmix64 */
{
    uint64_t z = seed += X(9e3779b97f4a7c15);
    z = (z ^ z >> 30) * X(bf58476d1ce4e5b9);
    z = (z ^ z >> 27) * X(94d049bb133111eb);
    return z ^ z >> 31;
}
static unsigned rnd(unsigned n) { return (unsigned)(rnd64() >> 32) % n; }

/* fraction bits with long runs of equal bits, to come near ties and carries */
static uint64_t random_fraction(void)
{
    uint64_t v = rnd64();
    switch (rnd(6)) {
    case 0: return 0;
    case 1: v = ~UINT64_C(0) << rnd(64); break;
    case 2: v = ~(~UINT64_C(0) << rnd(64)); break;
    case 3: v = UINT64_C(1) << rnd(64) | UINT64_C(1) << rnd(64); break;
    case 4: v = ~UINT64_C(0) - rnd(4); break;
    }
    return v & X(000fffffffffffff);
}

static uint64_t random_value(int single)
{
    static const uint64_t special[] = { P0, N0, ONE, NONE, TWO, PINF, NINF, QN1, QN2, SN1, SN2, TMAX, TMIN, TDEN,
                                        TDMX, SMAX, SMIN, SDEN, X(800fffffffffffff), X(3fefffffffffffff) };
    uint64_t sign = rnd64() & N0, v;
    unsigned emin = single ? 897 : 1, emax = single ? 1150 : 2046;

    switch (rnd(12)) {
    case 0:         v = special[rnd(sizeof special / sizeof *special)]; break;
    case 1:         v = sign | random_fraction(); break;                                           /* denormal */
    case 2:         v = sign | (uint64_t)(emin + rnd(60)) << 52 | random_fraction(); break;        /* small */
    case 3:         v = sign | (uint64_t)(emax - rnd(60)) << 52 | random_fraction(); break;        /* large */
    case 4: case 5: v = sign | (uint64_t)(emin + rnd(emax - emin + 1)) << 52 | random_fraction(); break;
    case 6:         v = sign | (uint64_t)((emin + 1023) / 2 - 40 + rnd(80)) << 52 | random_fraction(); break;
    default:        v = sign | (uint64_t)(1023 - 66 + rnd(134)) << 52 | random_fraction(); break;
    }
    return single && !(v >> 52 & 0x7ff && v << 12 && (v >> 52 & 0x7ff) != 0x7ff && !rnd(4)) ? v >> 29 << 29 : v;
}

#ifdef HAVE_MPFR
/* Second opinion on ADD, SUB, MUL, DIV, SQRT, CVTTS and CVTQx for finite operands; T and S results. */
static void check_mpfr(uint32_t insn, uint64_t av, uint64_t bv, uint64_t fpcr, uint64_t got)
{
    static const mpfr_rnd_t modes[] = { MPFR_RNDZ, MPFR_RNDD, MPFR_RNDN, MPFR_RNDU };
    unsigned fn = insn >> 5 & 0x7ff, op = fn & 0x3f;
    int sqrt_op = insn >> 26 == 0x14, integer = !sqrt_op && op >= 0x3c, soft = fn >> 10, t, single;
    mpfr_rnd_t mode = modes[(fn >> 6 & 3) == 3 ? fpcr >> 58 & 3 : fn >> 6 & 3];
    mpfr_t a, b, r;
    double d;
    uint64_t want;

    if (!sqrt_op && !integer && op > 0x23 && op != 0x2c) return;
    if (fn == CVTST || fn == CVTST_S) return;
    if (!integer && ((av >> 52 & 0x7ff) - 1 >= 2046 || (bv >> 52 & 0x7ff) - 1 >= 2046)) return;
    single = sqrt_op ? op == 0x0b : op < 4 || op == 0x3c || op == 0x2c;
    fesetround(FE_TONEAREST);
    mpfr_set_emin(-1100);
    mpfr_set_emax(1100);
    mpfr_inits2(64, a, b, (mpfr_ptr)0);
    mpfr_init2(r, single ? 24 : 53);
    memcpy(&d, &av, 8); mpfr_set_d(a, d, MPFR_RNDN);
    memcpy(&d, &bv, 8); mpfr_set_d(b, d, MPFR_RNDN);
    if (integer) mpfr_set_sj(b, (intmax_t)(int64_t)bv, MPFR_RNDN);
    mpfr_set_emin(single ? -148 : -1073);
    mpfr_set_emax(single ? 128 : 1024);
    if (sqrt_op) t = mpfr_sqrt(r, b, mode);
    else switch (op & 0xf) {
    case 0:  t = mpfr_add(r, a, b, mode); break;
    case 1:  t = mpfr_sub(r, a, b, mode); break;
    case 2:  t = mpfr_mul(r, a, b, mode); break;
    case 3:  t = mpfr_div(r, a, b, mode); break;
    default: t = mpfr_set(r, b, mode); break;
    }
    t = mpfr_check_range(r, t, mode); /* mpfr_set does not look at the exponent range */
    t = mpfr_subnormalize(r, t, mode);
    if (mpfr_nan_p(r)) want = CQN;
    else {
        int tiny = mpfr_cmpabs(r, (mpfr_set_d(a, single ? 0x1p-126 : 0x1p-1022, MPFR_RNDN), a)) < 0;
        d = mpfr_get_d(r, MPFR_RNDN);
        memcpy(&want, &d, 8);
        /* A zero is an underflow unless it is exact */
        if (tiny && (!mpfr_zero_p(r) || t) && (!soft || (fpcr & F_UNDZ))) want = 0;
        else if (tiny && single && !mpfr_zero_p(r)) { /* S denormal: exponent field 0 in the register */
            uint64_t k = (uint64_t)(fabs(d) * 0x1p149);
            want = (want & N0) | k << 29;
        }
    }
    mpfr_clears(a, b, r, (mpfr_ptr)0);
    checks++;
    if (want != got && ++failures <= 40)
        printf("FAIL MPFR %02x.%03x a=%016" PRIx64 " b=%016" PRIx64 " got %016" PRIx64 " want %016" PRIx64 "\n",
               insn >> 26, fn, av, bv, got, want);
}
#endif

static void test_random(unsigned long count)
{
    static const int host_modes[] = { FE_TONEAREST, FE_UPWARD, FE_DOWNWARD, FE_TOWARDZERO };
    static const int host_flags[] = { 0, FE_ALL_EXCEPT, FE_INEXACT, FE_INVALID | FE_OVERFLOW };
    uint16_t codes[2048];
    unsigned n = 0, i;
    unsigned long done;

    for (i = 0; i < 0x800; i++) if (listed(0x16, i)) codes[n++] = (uint16_t)i;
    for (i = 0; i < 0x800; i++) if (listed(0x14, i) && (i & 0xf) == 0xb) codes[n++] = (uint16_t)(i | 0x8000);

    for (done = 0; done < count; done++) {
        unsigned code = codes[done % n], fn = code & 0x7ff, op = fn & 0x3f, status, flags;
        int sqrt_op = code >> 15, mode, single = op < 4 || fn == CVTST || fn == CVTST_S || (sqrt_op && op == 0x0b);
        uint32_t insn = OP(sqrt_op ? 0x14 : 0x16, fn, 1, 2, 3), summary, ret;
        uint64_t a = random_value(single), b = random_value(single), fpcr, want, want_fpcr;
        axp_cpu cpu;

        if (!sqrt_op && op >= 0x3c) b = rnd(2) ? rnd64() >> rnd(64) : (uint64_t)((int64_t)rnd64() >> rnd(64));
        if (!sqrt_op && op < 0x28 && !rnd(6)) { /* near neighbours: cancellation, equal compares, quotients near 1 */
            b = a ^ (rnd64() & N0);
            if (rnd(3)) b ^= UINT64_C(1) << (single ? 29 + rnd(24) : rnd(54));
        }
        fpcr = rnd64() & X(7c0f800000000000); /* disable bits and rounding at random, status clear */
        if (!rnd(4)) fpcr = ALL_OFF;
        if (!rnd(4)) fpcr |= F_UNDZ;
        if (!rnd(8)) fpcr = NT_RESET;
        want = ref_execute(insn, a, b, fpcr, &status, &summary);
        want_fpcr = with_status(fpcr, status);

        memset(&cpu, 0, sizeof cpu);
        cpu.f[1] = a;
        cpu.f[2] = b;
        cpu.fpcr = fpcr;
        mode = host_modes[rnd(4)];
        flags = (unsigned)host_flags[rnd(4)];
        fesetround(mode);
        feclearexcept(FE_ALL_EXCEPT);
        if (flags) feraiseexcept((int)flags);
        flags = (unsigned)fetestexcept(FE_ALL_EXCEPT);
        ret = axp_fp_execute(&cpu, insn);
        checks++;
        if (fegetround() != mode || (unsigned)fetestexcept(FE_ALL_EXCEPT) != flags) {
            failures++;
            printf("FAIL host floating point state changed by %02x.%03x\n", insn >> 26, fn);
        }
        if (cpu.f[3] != want || cpu.fpcr != want_fpcr || ret != summary)
            report("random", insn, a, b, fpcr, &cpu, ret, want, want_fpcr, summary);
#ifdef HAVE_MPFR
        check_mpfr(insn, a, b, fpcr, cpu.f[3]);
#endif
    }
    fesetround(FE_TONEAREST);
}

int main(int argc, char **argv)
{
    unsigned long count = argc > 1 ? strtoul(argv[1], NULL, 0) : 1000000;

    seed = argc > 2 ? strtoull(argv[2], NULL, 0) : 1;
    test_encodings();
    test_by_hand();
    printf("fixed: %lu checks, %lu failures\n", checks, failures);
    test_random(count);
    printf("fp: %lu checks, %lu failures (%u cases by hand, %lu random)\n", checks, failures,
           (unsigned)(sizeof hands / sizeof *hands), count);
    return failures != 0;
}
