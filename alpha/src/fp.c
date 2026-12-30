/* axp98 - Alpha user-mode CPU engine, IEEE floating point operates and the FPCR
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 *
 * Written from the Alpha Architecture Reference Manual, 4th edition (called ARM below), sections 4.7, 4.10,
 * appendix B and C, and the Compiler Writer's Guide for the 21264/21364 (called CWG), appendix C.
 *
 * WHY INTEGER ARITHMETIC AND NOT SSE2
 * All arithmetic here is done on integers; the file contains no float or double. So the host's rounding mode
 * and exception flags can neither influence a result nor be changed, and a compiler has no floating point
 * expression to move across an MXCSR write (neither gcc nor clang fully honours FENV_ACCESS). Alpha also
 * differs from SSE2 in ways that would need a slow path anyway: when a result counts as tiny, +0 after an
 * underflow, NaN choice, denormal operands and integer overflow. A later fast path can use this file as its
 * reference.
 *
 * WHAT HAPPENS ON A TRAP
 * There are two kinds of instruction:
 *
 * 1. Without /S (default code of the NT compilers, /QAieee0). An operand that is a denormal, infinity or NaN,
 *    and overflow, division by zero and invalid operations always trap; the FPCR disable bits do not apply.
 *    The summary is returned with SWC clear. ARM calls the result UNPREDICTABLE; we store the IEEE result, or
 *    +0 for an underflow. NT raises an exception here and programs expect it, so nothing is hidden.
 *
 * 2. With /S (/QAieee1, /QAieee2). Real processors trap to the operating system whenever they cannot finish,
 *    and the system completes the instruction. We complete it here: the result register always receives the
 *    IEEE nontrapping result, as ARM B.2 recommends to a completion handler. An exception whose disable
 *    bit in the FPCR is clear is then returned with SWC set. The caller must NOT turn this straight into an NT
 *    exception: NT keeps the program's own exception enables in a software FPCR, and the C library sets a
 *    hardware FPCR with every disable bit clear while all exceptions are masked. If the software FPCR masks
 *    the exception, continue with the next instruction; the result is already in place.
 *
 *    A denormal operand of a /S instruction is a trap on every real processor unless DNZ is set, even with
 *    everything masked. NT has no exception for it, so we compute with the denormal and report nothing.
 *    DNOD (which no processor implements) is stored and has no effect.
 *
 * WHERE THE MANUALS LEAVE ROOM
 * - Tininess: ARM 4.7.5 gives the limits MIN - 1/2 LSB (nearest) and MIN - 1 LSB (directed). So a result is
 *   tiny when the rounded result, in the format with its denormals, is below MIN. This is not the usual "after
 *   rounding with unbounded exponent". Measurements on a 21364 published with QEMU commits 05dfa5efc8 and
 *   c5a643809b agree. Whether NT's completion code used the same rule for denormal operands is unknown.
 * - UNF is recorded for every tiny result, also an exact one (ARM 4.7.7.7). Replacing it by zero is inexact.
 * - With UNFD clear and UNDZ set we deliver +0. ARM defines UNDZ only together with UNFD, but the NT C library
 *   always sets UNDZ to match the denormal mode that the system would apply.
 * - Integer overflow records IOV and INE, not INV. For /SV it is masked by INVD (ARM appendix B: the INVE
 *   enable controls it). Whether NT also cleared INE and set INV afterwards, as Linux does, is unknown.
 * - Destination F31: ARM leaves traps UNPREDICTABLE; the 21264 drops the instruction (CWG 2.7). So do we.
 * - S operations on a register that holds no canonical S value are UNPREDICTABLE; we use the T value.
 * - Function codes that ARM lists as UNPREDICTABLE or reserved are illegal here.
 * - SQRT and ITOF are executed whatever cpu->features says, because the manual lets systems emulate them.
 */
#include "axp.h"

#ifndef __SIZEOF_INT128__
#error "fp.c needs a compiler with a 128-bit integer type (gcc or clang for a 64-bit host)"
#endif
__extension__ typedef unsigned __int128 u128;

/* Exceptions, as bits of the arithmetic trap summary (ARM table 14-4). The FPCR status bits are the same six
 * bits in the same order, 51 places higher. */
enum { SWC = 1u << 0, INV = 1u << 1, DZE = 1u << 2, OVF = 1u << 3, UNF = 1u << 4, INE = 1u << 5, IOV = 1u << 6 };
#define EXC_TO_FPCR 51

#define BIT(n)        (UINT64_C(1) << (n))
#define FPCR_SUM      BIT(63)
#define FPCR_INED     BIT(62)
#define FPCR_UNFD     BIT(61)
#define FPCR_UNDZ     BIT(60)
#define FPCR_DYN_POS  58
#define FPCR_STATUS   (UINT64_C(0x3f) << 52)
#define FPCR_OVFD     BIT(51)
#define FPCR_DZED     BIT(50)
#define FPCR_INVD     BIT(49)
#define FPCR_DNZ      BIT(48)
#define FPCR_IGNORED  (BIT(47) - 1)

#define SIGN          BIT(63)
#define EXP_MASK      UINT64_C(0x7ff0000000000000)
#define FRAC_MASK     UINT64_C(0x000fffffffffffff)
#define QUIET         BIT(51)
#define CANONICAL_NAN UINT64_C(0xfff8000000000000)
#define CMP_TRUE      UINT64_C(0x4000000000000000)

enum rounding { CHOPPED = 0, MINUS_INF = 1, NEAREST = 2, PLUS_INF = 3 }; /* RND field and FPCR<DYN> */
enum format { FMT_S = 0, FMT_T = 2, FMT_Q = 3 };                         /* SRC field */
enum kind { ZERO, FINITE, INFINITE, NAN_VALUE };

/* An operand. For FINITE the value is sig * 2^(exp - 63), and bit 63 of sig is set. */
typedef struct {
    enum kind kind;
    int sign, denormal, signaling, exp;
    uint64_t sig, bits;
} operand;

/* What one instruction asks for, and the exceptions it met */
typedef struct {
    enum format fmt;        /* result format, FMT_S or FMT_T */
    enum rounding rnd;
    int completion;         /* /S */
    int to_zero;            /* a tiny result becomes +0 */
    int denormals_as_zero;
    uint32_t exc;
} context;

uint64_t axp_s_to_reg(uint32_t mem)
{
    uint32_t e = (mem >> 23) & 0xff, e11; /* MAP_S, ARM table 2-2 */

    if (e == 0xff) e11 = 0x7ff;
    else if (e == 0) e11 = 0;
    else e11 = e + (1023 - 127);
    return (uint64_t)(mem >> 31) << 63 | (uint64_t)e11 << 52 | (uint64_t)(mem & 0x7fffff) << 29;
}

uint32_t axp_reg_to_s(uint64_t reg)
{
    return (uint32_t)(reg >> 62) << 30 | ((uint32_t)(reg >> 29) & 0x3fffffff);
}

/* Shift right; every bit shifted out is kept as a one in the lowest bit, so rounding still sees it. */
static uint64_t shift_right_sticky(uint64_t v, unsigned n)
{
    if (n == 0) return v;
    if (n > 63) return v != 0;
    return v >> n | ((v << (64 - n)) != 0);
}

static u128 shift_right_sticky128(u128 v, unsigned n)
{
    if (n == 0) return v;
    if (n > 127) return v != 0;
    return v >> n | ((v << (128 - n)) != 0);
}

/* Bring v, which is not zero, to 64 bits with the top bit set. *exp is the exponent of bit 127 of v on entry
 * and of bit 63 of the result on return. */
static uint64_t normalize128(u128 v, int *exp)
{
    uint64_t high = (uint64_t)(v >> 64);
    int n = high ? __builtin_clzll(high) : 64 + __builtin_clzll((uint64_t)v);

    v <<= n;
    *exp -= n;
    return (uint64_t)(v >> 64) | ((uint64_t)v != 0);
}

static operand unpack(uint64_t bits, enum format fmt, const context *c)
{
    operand o = { ZERO, (int)(bits >> 63), 0, 0, 0, 0, bits };
    uint64_t frac = bits & FRAC_MASK;
    int e = (int)(bits >> 52) & 0x7ff;

    if (e == 0x7ff) {
        o.kind = frac ? NAN_VALUE : INFINITE;
        o.signaling = frac && !(frac & QUIET);
    } else if (e) {
        o.kind = FINITE;
        o.exp = e - 1023;
        o.sig = BIT(63) | frac << 11;
    } else if (frac) {
        o.denormal = 1;
        if (!c->denormals_as_zero) {
            /* 0.frac * 2^MINEXP. An S denormal sits in the register with a zero exponent field too. */
            int n = __builtin_clzll(frac);
            o.kind = FINITE;
            o.exp = (fmt == FMT_S ? -126 : -1022) + 11 - n;
            o.sig = frac << n;
        }
    }
    return o;
}

static int round_up(enum rounding rnd, int sign, int odd, uint64_t rest, uint64_t half)
{
    switch (rnd) {
    case CHOPPED:   return 0;
    case MINUS_INF: return sign && rest;
    case PLUS_INF:  return !sign && rest;
    default:        return rest > half || (rest == half && odd);
    }
}

/* Round sig * 2^(exp - 63), bit 63 of sig set, to the result format and build the register image. */
static uint64_t round_pack(context *c, int sign, int exp, uint64_t sig)
{
    int precision = c->fmt == FMT_S ? 24 : 53;
    int emax = c->fmt == FMT_S ? 127 : 1023, emin = 1 - emax;
    int drop = 64 - precision;
    uint64_t s = (uint64_t)sign << 63, rest, q;

    /* Below MIN the spacing stays that of MIN: round on the grid of the denormals. */
    int below = exp < emin;
    if (below) {
        sig = shift_right_sticky(sig, (unsigned)(emin - exp));
        exp = emin;
    }
    rest = sig & (BIT(drop) - 1);
    q = sig >> drop;
    q += (uint64_t)round_up(c->rnd, sign, (int)(q & 1), rest, BIT(drop - 1));
    if (q >> precision) {
        q >>= 1;
        exp++;
    }

    if (q < BIT(precision - 1)) { /* tiny */
        c->exc |= UNF;
        if (c->to_zero) {
            c->exc |= INE;
            return 0; /* true zero, whatever the sign (ARM 4.7.7.7) */
        }
        if (rest) c->exc |= INE;
        return s | q << (53 - precision);
    }
    if (exp > emax) {
        c->exc |= OVF | INE;
        if (c->rnd == NEAREST || c->rnd == (sign ? MINUS_INF : PLUS_INF)) return s | EXP_MASK;
        return s | (uint64_t)(emax + 1023) << 52 | (FRAC_MASK >> (53 - precision) << (53 - precision));
    }
    if (rest) c->exc |= INE;
    return s | (uint64_t)(exp + 1023) << 52 | (q << (53 - precision) & FRAC_MASK);
}

static uint64_t invalid(context *c)
{
    c->exc |= INV;
    return CANONICAL_NAN;
}

/* Result when at least one operand is a NaN: the one in Fb wins, then Fa (ARM 4.7.10.4). Pass a = NULL for
 * instructions with one operand. */
static uint64_t propagate_nan(context *c, const operand *a, const operand *b)
{
    uint64_t v = (b->kind == NAN_VALUE ? b : a)->bits | QUIET;

    if (b->signaling || (a && a->signaling)) c->exc |= INV;
    return c->fmt == FMT_S ? v & ~(BIT(29) - 1) : v;
}

static uint64_t add(context *c, const operand *a, const operand *b, int subtract)
{
    int bsign = b->sign ^ subtract, exp;
    const operand *big = a, *small = b;
    int big_sign = a->sign, small_sign = bsign;
    u128 x, y;

    if (a->kind == NAN_VALUE || b->kind == NAN_VALUE) return propagate_nan(c, a, b);
    if (a->kind == INFINITE || b->kind == INFINITE) {
        if (a->kind == b->kind && a->sign != bsign) return invalid(c);
        return (uint64_t)(a->kind == INFINITE ? a->sign : bsign) << 63 | EXP_MASK;
    }
    if (a->kind == ZERO && b->kind == ZERO) {
        if (a->sign == bsign) return (uint64_t)bsign << 63;
        return c->rnd == MINUS_INF ? SIGN : 0;
    }
    if (b->kind == ZERO) return round_pack(c, a->sign, a->exp, a->sig);
    if (a->kind == ZERO) return round_pack(c, bsign, b->exp, b->sig);

    if (a->exp < b->exp || (a->exp == b->exp && a->sig < b->sig)) {
        big = b;
        small = a;
        big_sign = bsign;
        small_sign = a->sign;
    }
    /* One spare bit on top for the carry, 63 below: far more than rounding needs. */
    x = (u128)big->sig << 63;
    y = shift_right_sticky128((u128)small->sig << 63, (unsigned)(big->exp - small->exp));
    x = big_sign == small_sign ? x + y : x - y;
    if (!x) return c->rnd == MINUS_INF ? SIGN : 0;
    exp = big->exp + 1;
    {
        uint64_t sig = normalize128(x, &exp);
        return round_pack(c, big_sign, exp, sig);
    }
}

static uint64_t multiply(context *c, const operand *a, const operand *b)
{
    int sign = a->sign ^ b->sign, exp;
    uint64_t sig;

    if (a->kind == NAN_VALUE || b->kind == NAN_VALUE) return propagate_nan(c, a, b);
    if (a->kind == INFINITE || b->kind == INFINITE) {
        if (a->kind == ZERO || b->kind == ZERO) return invalid(c);
        return (uint64_t)sign << 63 | EXP_MASK;
    }
    if (a->kind == ZERO || b->kind == ZERO) return (uint64_t)sign << 63;
    exp = a->exp + b->exp + 1;
    sig = normalize128((u128)a->sig * b->sig, &exp);
    return round_pack(c, sign, exp, sig);
}

static uint64_t divide(context *c, const operand *a, const operand *b)
{
    int sign = a->sign ^ b->sign, exp;
    uint64_t s = (uint64_t)sign << 63, q;
    u128 n;

    if (a->kind == NAN_VALUE || b->kind == NAN_VALUE) return propagate_nan(c, a, b);
    if (a->kind == b->kind && a->kind != FINITE) return invalid(c); /* 0/0, infinity/infinity */
    if (a->kind == INFINITE) return s | EXP_MASK;
    if (b->kind == INFINITE || a->kind == ZERO) return s;
    if (b->kind == ZERO) {
        c->exc |= DZE;
        return s | EXP_MASK;
    }
    n = (u128)a->sig << 63;
    q = (uint64_t)(n / b->sig); /* 1/2 < a/b < 2, so the quotient has 63 or 64 bits */
    q |= (u128)q * b->sig != n;
    exp = a->exp - b->exp;
    if (!(q >> 63)) {
        q <<= 1;
        exp--;
    }
    return round_pack(c, sign, exp, q);
}

static uint64_t square_root(context *c, const operand *b)
{
    uint64_t root = 0, bit;
    u128 n;

    if (b->kind == NAN_VALUE) return propagate_nan(c, NULL, b);
    if (b->kind == ZERO) return (uint64_t)b->sign << 63;
    if (b->sign) return invalid(c);
    if (b->kind == INFINITE) return EXP_MASK;
    /* sig * 2^(exp-63) = n * 2^(even - 126) with even = exp or exp - 1, so the root needs no odd power. */
    n = (u128)b->sig << (63 + (b->exp & 1));
    for (bit = BIT(63); bit; bit >>= 1) {
        uint64_t t = root | bit;
        if ((u128)t * t <= n) root = t;
    }
    root |= (u128)root * root != n;
    return round_pack(c, 0, (b->exp - (b->exp & 1)) / 2, root);
}

static uint64_t compare(context *c, const operand *a, const operand *b, unsigned fnc)
{
    int less = 0, equal = 0;

    if (a->kind == NAN_VALUE || b->kind == NAN_VALUE) {
        if (fnc >= 6 || a->signaling || b->signaling) c->exc |= INV; /* LT and LE dislike quiet NaNs too */
        return fnc == 4 ? CMP_TRUE : 0;
    }
    if (a->kind == ZERO && b->kind == ZERO) equal = 1;
    else {
        /* Signed magnitude; a denormal that counts as zero must compare as zero. */
        uint64_t x = a->kind == ZERO ? 0 : a->bits & ~SIGN, y = b->kind == ZERO ? 0 : b->bits & ~SIGN;
        equal = x == y && a->sign == b->sign;
        if (a->sign != b->sign) less = a->sign;
        else less = a->sign ? x > y : x < y;
    }
    switch (fnc) {
    case 4:  return 0;
    case 5:  return equal ? CMP_TRUE : 0;
    case 6:  return less ? CMP_TRUE : 0;
    default: return less || equal ? CMP_TRUE : 0;
    }
}

static uint64_t to_quadword(context *c, const operand *b)
{
    uint64_t v, rest = 0;
    int overflow;

    if (b->kind == NAN_VALUE || b->kind == INFINITE) {
        c->exc |= INV;
        return 0;
    }
    if (b->kind == ZERO) return 0;
    if (b->exp >= 63) {
        int up = b->exp - 63;
        v = up > 63 ? 0 : b->sig << up; /* low 64 bits of the true value */
        overflow = !(b->sign && b->exp == 63 && b->sig == BIT(63));
    } else {
        int down = 63 - b->exp; /* 1 or more */
        uint64_t fixed = down > 63 ? 0 : b->sig >> down;
        /* the discarded part as a 64-bit fraction */
        rest = down > 64 ? 1 : down == 64 ? b->sig : b->sig << (64 - down);
        v = fixed + (uint64_t)round_up(c->rnd, b->sign, (int)(fixed & 1), rest, BIT(63));
        overflow = 0; /* a T value below 2^63 is an integer when it is above 2^52, so it cannot round to 2^63 */
    }
    if (overflow) c->exc |= IOV | INE;
    if (rest) c->exc |= INE;
    return b->sign ? 0 - v : v;
}

static uint64_t from_quadword(context *c, uint64_t v)
{
    int sign = (int)(v >> 63), n;

    if (!v) return 0;
    if (sign) v = 0 - v;
    n = __builtin_clzll(v);
    return round_pack(c, sign, 63 - n, v << n);
}

/* S to T is exact, so there is nothing to round. */
static uint64_t s_to_t(context *c, const operand *b)
{
    if (b->kind == NAN_VALUE) return propagate_nan(c, NULL, b);
    if (b->kind != FINITE) return b->bits & (SIGN | (b->kind == INFINITE ? EXP_MASK : 0));
    return (uint64_t)b->sign << 63 | (uint64_t)(b->exp + 1023) << 52 | (b->sig >> 11 & FRAC_MASK);
}

static uint64_t fpcr_value(uint64_t v)
{
    v &= ~(FPCR_SUM | FPCR_IGNORED);
    return v & FPCR_STATUS ? v | FPCR_SUM : v;
}

/* Record exceptions in the FPCR and work out which of them trap. trp is the TRP field. */
static uint32_t finish(axp_cpu *cpu, unsigned trp, uint32_t exc)
{
    uint32_t traps = INV | DZE | OVF;

    if (!exc) return 0;
    cpu->fpcr = fpcr_value(cpu->fpcr | (uint64_t)exc << EXC_TO_FPCR); /* also when the trap is disabled */
    if (trp & 1) traps |= UNF | IOV;
    if (trp == 7) traps |= INE;
    if (trp & 4) {
        if (cpu->fpcr & FPCR_INVD) traps &= ~(uint32_t)(INV | IOV);
        if (cpu->fpcr & FPCR_DZED) traps &= ~(uint32_t)DZE;
        if (cpu->fpcr & FPCR_OVFD) traps &= ~(uint32_t)OVF;
        if (cpu->fpcr & FPCR_UNFD) traps &= ~(uint32_t)UNF;
        if (cpu->fpcr & FPCR_INED) traps &= ~(uint32_t)INE;
    }
    exc &= traps;
    return exc && (trp & 4) ? exc | SWC : exc;
}

static void set_f(axp_cpu *cpu, unsigned n, uint64_t v)
{
    if (n != 31) cpu->f[n] = v;
}

static uint64_t get_f(const axp_cpu *cpu, unsigned n)
{
    return n == 31 ? 0 : cpu->f[n];
}

/* Which IEEE encodings exist: ARM table C-3. For opcode 0x14 only SQRT comes here. */
static int ieee_encoding_valid(unsigned opcode, unsigned trp, unsigned rnd, unsigned src, unsigned fnc)
{
    int trp_ok = trp == 0 || trp == 1 || trp == 5 || trp == 7;

    if (opcode == 0x14) return fnc == 0xb && trp_ok && (src == FMT_S || src == FMT_T);
    switch (fnc) {
    case 0x0: case 0x1: case 0x2: case 0x3:
        return trp_ok && (src == FMT_S || src == FMT_T);
    case 0x4: case 0x5: case 0x6: case 0x7:
        return src == FMT_T && rnd == NEAREST && (trp == 0 || trp == 5);
    case 0xc:
        if (src == FMT_T && rnd == NEAREST && (trp == 2 || trp == 6)) return 1; /* CVTST */
        return src == FMT_T ? trp_ok : src == FMT_Q && (trp == 0 || trp == 7);
    case 0xe:
        return src == FMT_Q && (trp == 0 || trp == 7);
    case 0xf:
        return src == FMT_T && trp_ok;
    default:
        return 0;
    }
}

static uint32_t execute_ieee(axp_cpu *cpu, uint32_t insn)
{
    unsigned opcode = insn >> 26, fn = insn >> 5 & 0x7ff;
    unsigned trp = fn >> 8, rnd = fn >> 6 & 3, src = fn >> 4 & 3, fnc = fn & 15;
    unsigned fc = insn & 31;
    int cvtst = opcode == 0x16 && fnc == 0xc && (trp == 2 || trp == 6);
    int two_operands = opcode == 0x16 && fnc < 8;
    uint64_t av, bv, r;
    operand a, b;
    context c;

    if (!ieee_encoding_valid(opcode, trp, rnd, src, fnc)) return AXP_FP_ILLEGAL;
    if (fc == 31) return 0;

    c.completion = trp >> 2 & 1;
    c.rnd = (enum rounding)(rnd == 3 ? cpu->fpcr >> FPCR_DYN_POS & 3 : rnd);
    c.to_zero = !c.completion || (cpu->fpcr & FPCR_UNDZ);
    c.denormals_as_zero = c.completion && (cpu->fpcr & FPCR_DNZ);
    c.exc = 0;
    /* The SRC field names the format, except that converts name their result in FNC. */
    c.fmt = src == FMT_S ? FMT_S : FMT_T;
    if (opcode == 0x16 && fnc == 0xc && !cvtst) c.fmt = FMT_S;

    bv = get_f(cpu, insn >> 16 & 31);
    if (src == FMT_Q) {
        r = from_quadword(&c, bv);
    } else {
        enum format in = cvtst ? FMT_S : (enum format)src;
        b = unpack(bv, in, &c);
        if (two_operands) {
            av = get_f(cpu, insn >> 21 & 31);
            a = unpack(av, in, &c);
        } else a = (operand){ ZERO, 0, 0, 0, 0, 0, 0 };

        if (opcode == 0x14) r = square_root(&c, &b);
        else switch (fnc) {
        case 0x0: r = add(&c, &a, &b, 0); break;
        case 0x1: r = add(&c, &a, &b, 1); break;
        case 0x2: r = multiply(&c, &a, &b); break;
        case 0x3: r = divide(&c, &a, &b); break;
        case 0x4: case 0x5: case 0x6: case 0x7: r = compare(&c, &a, &b, fnc); break;
        case 0xc:
            if (cvtst) r = s_to_t(&c, &b);
            else if (b.kind == NAN_VALUE) r = propagate_nan(&c, NULL, &b);
            else if (b.kind == FINITE) r = round_pack(&c, b.sign, b.exp, b.sig);
            else r = b.bits & (SIGN | (b.kind == INFINITE ? EXP_MASK : 0));
            break;
        default: r = to_quadword(&c, &b); break;
        }

        if (!c.completion) {
            /* Only finite numbers may enter; compares accept infinities (ARM 4.7.7.4). An operand trap comes
             * before any trap for the result (CWG C). */
            int compares = two_operands && fnc >= 4;
            int bad = a.denormal || b.denormal || a.kind == NAN_VALUE || b.kind == NAN_VALUE ||
                      (!compares && (a.kind == INFINITE || b.kind == INFINITE));
            if (bad) c.exc = INV;
        }
    }
    cpu->f[fc] = r;
    return finish(cpu, trp, c.exc);
}

/* Opcode 0x17: format independent. None of these looks at the kind of value; only CVTQL can trap. */
static uint32_t execute_fltl(axp_cpu *cpu, uint32_t insn)
{
    unsigned fn = insn >> 5 & 0x7ff, fc = insn & 31;
    uint64_t a = get_f(cpu, insn >> 21 & 31), b = get_f(cpu, insn >> 16 & 31);
    int negative = (int)(a >> 63), zero = !(a << 1), move;

    switch (fn) {
    case 0x010: /* CVTLQ */
        set_f(cpu, fc, (uint64_t)(int64_t)(int32_t)axp_reg_to_s(b));
        return 0;
    case 0x020: set_f(cpu, fc, (a & SIGN) | (b & ~SIGN)); return 0;                          /* CPYS */
    case 0x021: set_f(cpu, fc, (~a & SIGN) | (b & ~SIGN)); return 0;                         /* CPYSN */
    case 0x022: set_f(cpu, fc, (a & (SIGN | EXP_MASK)) | (b & FRAC_MASK)); return 0;         /* CPYSE */
    case 0x024: cpu->fpcr = fpcr_value(a); return 0;                                         /* MT_FPCR */
    case 0x025: set_f(cpu, insn >> 21 & 31, fpcr_value(cpu->fpcr)); return 0;                /* MF_FPCR */
    case 0x02a: move = zero; break;                  /* FCMOVEQ; minus zero counts as zero */
    case 0x02b: move = !zero; break;                 /* FCMOVNE */
    case 0x02c: move = negative && !zero; break;     /* FCMOVLT */
    case 0x02d: move = !negative || zero; break;     /* FCMOVGE */
    case 0x02e: move = negative || zero; break;      /* FCMOVLE */
    case 0x02f: move = !negative && !zero; break;    /* FCMOVGT */
    case 0x030: case 0x130: case 0x530:              /* CVTQL, /V, /SV */
        if (fc == 31) return 0;
        cpu->f[fc] = (b >> 30 & 3) << 62 | (b & 0x3fffffff) << 29;
        return finish(cpu, fn >> 8, b + BIT(31) > UINT32_MAX ? IOV | INE : 0);
    default:
        return AXP_FP_ILLEGAL;
    }
    if (move) set_f(cpu, fc, b);
    return 0;
}

uint32_t axp_fp_execute(axp_cpu *cpu, uint32_t insn)
{
    unsigned ra = insn >> 21 & 31, fn = insn >> 5 & 0x7ff;

    switch (insn >> 26) {
    case 0x14:
        if (fn == 0x004 || fn == 0x024) { /* ITOFS, ITOFT */
            uint64_t v = ra == 31 ? 0 : cpu->r[ra];
            set_f(cpu, insn & 31, fn == 0x004 ? axp_s_to_reg((uint32_t)v) : v);
            return 0;
        }
        return execute_ieee(cpu, insn);
    case 0x16:
        return execute_ieee(cpu, insn);
    case 0x17:
        return execute_fltl(cpu, insn);
    default:
        return AXP_FP_ILLEGAL; /* 0x15 is VAX floating point, which NT programs do not use */
    }
}
