/* axp98 - Alpha user-mode interpreter: integer, memory, branch and jump instructions
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 *
 * Written from the Alpha Architecture Handbook, version 4 (Compaq, 1998). Section numbers below refer to it.
 *
 * Rules kept throughout this file:
 *  - cpu->pc names the current instruction until it has completed. All guest accesses go through the accessors
 *    below, whose compiler barriers make sure that pc and the registers are in memory when the host faults.
 *  - A destination register is written only after everything that can fault. An arithmetic trap is taken after the
 *    write, as on a real processor.
 *  - r[31] and f[31] are zero in memory, so sources need no special case; they are zeroed again after a write.
 *  - No locks and no shared mutable state: guest threads are host threads, each with its own axp_cpu.
 */
#include "axp.h"
#include <stdatomic.h>
#include <string.h>

#if defined(__BYTE_ORDER__) && __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__
#error "axp98 needs a little-endian host"
#endif

#define NO_LOCK      1u
#define FPCR_DEFAULT (2ull << 58)           /* dynamic rounding = nearest */

/* ---- guest memory --------------------------------------------------------------------------------------- */

/* Guest addresses can be anything, so the sanitizers must not judge these few functions. */
#define GUEST_ACCESS static inline __attribute__((no_sanitize("address", "undefined")))
#define BARRIER() atomic_signal_fence(memory_order_seq_cst)

/* A volatile access of an unaligned type is one plain move on x86. Windows NT completes unaligned accesses in
 * software by default, so completing them here is the expected behaviour. */
#define DEFINE_ACCESS(bits)                                                                          \
    typedef volatile uint##bits##_t __attribute__((may_alias)) guest_a##bits;                        \
    typedef volatile uint##bits##_t __attribute__((may_alias, aligned(1))) guest_u##bits;            \
    GUEST_ACCESS uint##bits##_t load##bits(uint64_t ea)                                              \
    {                                                                                                \
        uint##bits##_t v;                                                                            \
        BARRIER();                                                                                   \
        if (ea & (bits / 8 - 1)) v = *(guest_u##bits *)(uintptr_t)ea;                                \
        else                     v = *(guest_a##bits *)(uintptr_t)ea;                                \
        BARRIER();                                                                                   \
        return v;                                                                                    \
    }                                                                                                \
    GUEST_ACCESS void store##bits(uint64_t ea, uint##bits##_t v)                                     \
    {                                                                                                \
        BARRIER();                                                                                   \
        if (ea & (bits / 8 - 1)) *(guest_u##bits *)(uintptr_t)ea = v;                                \
        else                     *(guest_a##bits *)(uintptr_t)ea = v;                                \
        BARRIER();                                                                                   \
    }
DEFINE_ACCESS(8)
DEFINE_ACCESS(16)
DEFINE_ACCESS(32)
DEFINE_ACCESS(64)

GUEST_ACCESS int cas32(uint64_t ea, uint32_t expected, uint32_t v)
{
    typedef uint32_t __attribute__((may_alias)) word;
    BARRIER();
    int ok = __atomic_compare_exchange_n((word *)(uintptr_t)ea, &expected, v, 0,
                                         __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST);
    BARRIER();
    return ok;
}

GUEST_ACCESS int cas64(uint64_t ea, uint64_t expected, uint64_t v)
{
    typedef uint64_t __attribute__((may_alias)) word;
    BARRIER();
    int ok = __atomic_compare_exchange_n((word *)(uintptr_t)ea, &expected, v, 0,
                                         __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST);
    BARRIER();
    return ok;
}

/* 16 aligned bytes at once; the function attribute is needed because baseline x86-64 lacks the instruction, although
 * every processor since about 2006 has it. */
#if defined(__x86_64__)
#define CAS128_TARGET __attribute__((target("cx16")))
#else
#define CAS128_TARGET
#endif
__extension__ typedef unsigned __int128 u128;

static CAS128_TARGET __attribute__((noinline, no_sanitize("address", "undefined")))
int cas128(uint64_t ea, const uint64_t expected[2], const uint64_t v[2])
{
    typedef u128 __attribute__((may_alias)) block;
    BARRIER();
    int ok = __sync_bool_compare_and_swap((block *)(uintptr_t)ea, (u128)expected[1] << 64 | expected[0],
                                          (u128)v[1] << 64 | v[0]);
    BARRIER();
    return ok;
}

/* ---- small helpers -------------------------------------------------------------------------------------- */

static inline uint64_t sext8(uint64_t v)  { return (uint64_t)(int64_t)(int8_t)v; }
static inline uint64_t sext16(uint64_t v) { return (uint64_t)(int64_t)(int16_t)v; }
static inline uint64_t sext32(uint64_t v) { return (uint64_t)(int64_t)(int32_t)v; }

/* Bit n of sel selects byte n */
static inline uint64_t byte_mask(uint64_t sel)
{
    uint64_t m = 0;
    for (int i = 0; i < 8; i++)
        if (sel >> i & 1) m |= 0xffull << (8 * i);
    return m;
}

static inline uint64_t shift_right_wide(uint64_t v, unsigned bits)   /* v >> (64 - bits), 0 <= bits < 64 */
{
    return (v >> (63 - bits)) >> 1;
}

/* ---- load locked / store conditional (4.2.4, 4.2.5) ------------------------------------------------------ */

/* The rules are described in axp.h. */
static uint64_t load_locked(axp_cpu *cpu, uint64_t ea, uint32_t size)
{
    uint64_t block = ea & ~15ull, seen[2];
    unsigned i = ea >> 3 & 1;

    /* The half that is asked for comes last: whatever happens to the other half after this is then noticed */
    seen[!i] = load64(block + 8 * !i);
    seen[i] = load64(block + 8 * i);
    cpu->lock_block[0] = seen[0];
    cpu->lock_block[1] = seen[1];
    cpu->lock_addr = ea;
    cpu->lock_size = size;
    return size == 8 ? seen[i] : sext32(seen[i] >> (ea & 4) * 8);
}

static int store_conditional(const axp_cpu *cpu, uint64_t ea, uint32_t size, uint64_t v)
{
    uint64_t seen = cpu->lock_block[ea >> 3 & 1], next[2];
    unsigned shift = (unsigned)(ea & 4) * 8;

    if (cpu->lock_addr & 3 || (cpu->lock_addr ^ ea) & ~15ull) return 0;
    if (cpu->lock_addr == ea && cpu->lock_size == size)
        return size == 8 ? cas64(ea, seen, v) : cas32(ea, (uint32_t)(seen >> shift), (uint32_t)v);

    next[0] = cpu->lock_block[0];
    next[1] = cpu->lock_block[1];
    next[ea >> 3 & 1] = size == 8 ? v : (seen & ~(0xffffffffull << shift)) | (v & 0xffffffff) << shift;
    return cas128(ea & ~15ull, cpu->lock_block, next);
}

/* ---- operate instructions -------------------------------------------------------------------------------- */

enum { OP_OK, OP_ILLEGAL, OP_OVERFLOW };

static inline int op_10(unsigned fn, uint64_t a, uint64_t b, uint64_t *c)   /* INTA: arithmetic and compare */
{
    int64_t q;
    int32_t l;
    int overflow = 0;

    switch (fn) {
    case 0x00: *c = sext32(a + b); break;                        /* ADDL */
    case 0x02: *c = sext32(a * 4 + b); break;                    /* S4ADDL */
    case 0x09: *c = sext32(a - b); break;                        /* SUBL */
    case 0x0b: *c = sext32(a * 4 - b); break;                    /* S4SUBL */
    case 0x0f: {                                                 /* CMPBGE */
        uint64_t m = 0;
        for (int i = 0; i < 64; i += 8)
            if ((a >> i & 0xff) >= (b >> i & 0xff)) m |= 1ull << (i / 8);
        *c = m;
        break;
    }
    case 0x12: *c = sext32(a * 8 + b); break;                    /* S8ADDL */
    case 0x1b: *c = sext32(a * 8 - b); break;                    /* S8SUBL */
    case 0x1d: *c = a < b; break;                                /* CMPULT */
    case 0x20: *c = a + b; break;                                /* ADDQ */
    case 0x22: *c = a * 4 + b; break;                            /* S4ADDQ */
    case 0x29: *c = a - b; break;                                /* SUBQ */
    case 0x2b: *c = a * 4 - b; break;                            /* S4SUBQ */
    case 0x2d: *c = a == b; break;                               /* CMPEQ */
    case 0x32: *c = a * 8 + b; break;                            /* S8ADDQ */
    case 0x3b: *c = a * 8 - b; break;                            /* S8SUBQ */
    case 0x3d: *c = a <= b; break;                               /* CMPULE */
    case 0x40:                                                   /* ADDL/V */
        overflow = __builtin_add_overflow((int32_t)a, (int32_t)b, &l);
        *c = (uint64_t)(int64_t)l;                           /* truncated */
        break;
    case 0x49:                                                   /* SUBL/V */
        overflow = __builtin_sub_overflow((int32_t)a, (int32_t)b, &l);
        *c = (uint64_t)(int64_t)l;                           /* truncated */
        break;
    case 0x4d: *c = (int64_t)a < (int64_t)b; break;              /* CMPLT */
    case 0x60:                                                   /* ADDQ/V */
        overflow = __builtin_add_overflow((int64_t)a, (int64_t)b, &q);
        *c = (uint64_t)q;                           /* truncated */
        break;
    case 0x69:                                                   /* SUBQ/V */
        overflow = __builtin_sub_overflow((int64_t)a, (int64_t)b, &q);
        *c = (uint64_t)q;                           /* truncated */
        break;
    case 0x6d: *c = (int64_t)a <= (int64_t)b; break;             /* CMPLE */
    default: return OP_ILLEGAL;
    }
    return overflow ? OP_OVERFLOW : OP_OK;
}

static inline int op_11(const axp_cpu *cpu, unsigned fn, uint64_t a, uint64_t b, uint64_t *c) /* INTL: logical */
{
    int take;

    switch (fn) {
    case 0x00: *c = a & b; return OP_OK;                         /* AND */
    case 0x08: *c = a & ~b; return OP_OK;                        /* BIC */
    case 0x20: *c = a | b; return OP_OK;                         /* BIS */
    case 0x28: *c = a | ~b; return OP_OK;                        /* ORNOT */
    case 0x40: *c = a ^ b; return OP_OK;                         /* XOR */
    case 0x48: *c = a ^ ~b; return OP_OK;                        /* EQV */
    case 0x61: *c = b & ~(uint64_t)cpu->features; return OP_OK;  /* AMASK */
    case 0x6c: *c = cpu->implver; return OP_OK;                  /* IMPLVER */
    case 0x14: take = a & 1; break;                              /* CMOVLBS */
    case 0x16: take = !(a & 1); break;                           /* CMOVLBC */
    case 0x24: take = a == 0; break;                             /* CMOVEQ */
    case 0x26: take = a != 0; break;                             /* CMOVNE */
    case 0x44: take = (int64_t)a < 0; break;                     /* CMOVLT */
    case 0x46: take = (int64_t)a >= 0; break;                    /* CMOVGE */
    case 0x64: take = (int64_t)a <= 0; break;                    /* CMOVLE */
    case 0x66: take = (int64_t)a > 0; break;                     /* CMOVGT */
    default: return OP_ILLEGAL;
    }
    if (take) *c = b;                                            /* *c starts as the old value of Rc */
    return OP_OK;
}

static inline int op_12(unsigned fn, uint64_t a, uint64_t b, uint64_t *c)   /* INTS: shift and byte (4.6) */
{
    static const uint64_t width[4] = { 0xff, 0xffff, 0xffffffff, ~0ull };
    unsigned bits = (unsigned)(b & 7) * 8;

    switch (fn) {
    case 0x30: *c = a & ~byte_mask(b); return OP_OK;             /* ZAP */
    case 0x31: *c = a & byte_mask(b); return OP_OK;              /* ZAPNOT */
    case 0x34: *c = a >> (b & 63); return OP_OK;                 /* SRL */
    case 0x39: *c = a << (b & 63); return OP_OK;                 /* SLL */
    case 0x3c: *c = (uint64_t)((int64_t)a >> (b & 63)); return OP_OK;  /* SRA */
    }

    /* The rest is regular: bits 4-5 give the operand size, bit 6 selects the high form (not for bytes) */
    uint64_t m = width[fn >> 4 & 3];
    switch (fn & 0x4f) {
    case 0x02: *c = a & ~(m << bits); return OP_OK;              /* MSKxL */
    case 0x06: *c = a >> bits & m; return OP_OK;                 /* EXTxL */
    case 0x0b: *c = (a & m) << bits; return OP_OK;               /* INSxL */
    }
    if (m == 0xff) return OP_ILLEGAL;
    switch (fn & 0x4f) {
    case 0x42: *c = a & ~shift_right_wide(m, bits); return OP_OK;   /* MSKxH */
    case 0x47: *c = shift_right_wide(a & m, bits); return OP_OK;    /* INSxH */
    case 0x4a: *c = a << ((64 - bits) & 63) & m; return OP_OK;      /* EXTxH */
    }
    return OP_ILLEGAL;
}

static inline int op_13(unsigned fn, uint64_t a, uint64_t b, uint64_t *c)   /* INTM: multiply */
{
    int64_t q;
    int32_t l;
    int overflow = 0;

    switch (fn) {
    case 0x00: *c = sext32(a * b); break;                        /* MULL */
    case 0x20: *c = a * b; break;                                /* MULQ */
    case 0x30: *c = (uint64_t)((unsigned __int128)a * b >> 64); break;  /* UMULH */
    case 0x40:                                                   /* MULL/V */
        overflow = __builtin_mul_overflow((int32_t)a, (int32_t)b, &l);
        *c = (uint64_t)(int64_t)l;                           /* truncated */
        break;
    case 0x60:                                                   /* MULQ/V */
        overflow = __builtin_mul_overflow((int64_t)a, (int64_t)b, &q);
        *c = (uint64_t)q;                           /* truncated */
        break;
    default: return OP_ILLEGAL;
    }
    return overflow ? OP_OVERFLOW : OP_OK;
}

static uint64_t minmax(unsigned fn, uint64_t a, uint64_t b)      /* 4.13.1; fn 0x38 to 0x3f */
{
    int words = fn & 1, is_max = fn >= 0x3c;
    int is_signed = fn == 0x38 || fn == 0x39 || fn >= 0x3e;
    unsigned step = words ? 16 : 8;
    uint64_t m = words ? 0xffff : 0xff, r = 0;

    for (unsigned i = 0; i < 64; i += step) {
        uint64_t x = a >> i & m, y = b >> i & m;
        uint64_t flip = is_signed ? 1ull << (step - 1) : 0;      /* maps signed order to unsigned order */
        int a_less = (x ^ flip) < (y ^ flip);
        r |= (a_less != is_max ? x : y) << i;
    }
    return r;
}

/* VAX formats in memory have their 16-bit words in reverse order (4.8.1, 4.8.2, 4.8.5, 4.8.6). Windows NT has no VAX
 * arithmetic, but a few programs move data with LDG and STG. */
static uint64_t swap_words(uint64_t v)
{
    v = v >> 32 | v << 32;
    return (v & 0xffff0000ffff0000ull) >> 16 | (v & 0x0000ffff0000ffffull) << 16;
}

static uint64_t f_to_reg(uint32_t mem)       /* LDF: the exponent grows from 8 to 11 bits as in LDS */
{
    uint64_t v = mem >> 16 | mem << 16, exp = v >> 23 & 0xff;
    uint64_t wide = exp & 0x80 ? 0x400 | (exp & 0x7f) : exp ? 0x380 | exp : 0;
    return v >> 31 << 63 | wide << 52 | (v & 0x7fffff) << 29;
}

static uint32_t reg_to_f(uint64_t reg)       /* STF */
{
    uint32_t v = (uint32_t)(reg >> 62 << 30 | (reg >> 29 & 0x3fffffff));
    return v >> 16 | v << 16;
}

static int op_1c(const axp_cpu *cpu, uint32_t insn, unsigned fn, uint64_t a, uint64_t b, uint64_t *c)
{
    uint32_t need = fn <= 0x01 ? AXP_FEAT_BWX
                  : fn == 0x30 || fn == 0x32 || fn == 0x33 ? AXP_FEAT_CIX
                  : fn >= 0x70 ? AXP_FEAT_FIX : AXP_FEAT_MVI;
    uint64_t f = cpu->f[insn >> 21 & 31];

    if (!(cpu->features & need)) return OP_ILLEGAL;
    switch (fn) {
    case 0x00: *c = sext8(b); break;                             /* SEXTB */
    case 0x01: *c = sext16(b); break;                            /* SEXTW */
    case 0x30: *c = (uint64_t)__builtin_popcountll(b); break;    /* CTPOP */
    case 0x32: *c = b ? (uint64_t)__builtin_clzll(b) : 64; break;  /* CTLZ */
    case 0x33: *c = b ? (uint64_t)__builtin_ctzll(b) : 64; break;  /* CTTZ */
    case 0x31: {                                                 /* PERR */
        uint64_t sum = 0;
        for (int i = 0; i < 64; i += 8) {
            uint64_t x = a >> i & 0xff, y = b >> i & 0xff;
            sum += x >= y ? x - y : y - x;
        }
        *c = sum;
        break;
    }
    case 0x34:                                                   /* UNPKBW */
        *c = (b & 0xff) | (b & 0xff00) << 8 | (b & 0xff0000) << 16 | (b & 0xff000000) << 24;
        break;
    case 0x35: *c = (b & 0xff) | (b & 0xff00) << 24; break;      /* UNPKBL */
    case 0x36:                                                   /* PKWB */
        *c = (b & 0xff) | (b >> 8 & 0xff00) | (b >> 16 & 0xff0000) | (b >> 24 & 0xff000000);
        break;
    case 0x37: *c = (b & 0xff) | (b >> 24 & 0xff00); break;      /* PKLB */
    case 0x38: case 0x39: case 0x3a: case 0x3b:
    case 0x3c: case 0x3d: case 0x3e: case 0x3f:
        *c = minmax(fn, a, b);
        break;
    case 0x70: *c = f; break;                                    /* FTOIT */
    case 0x78: *c = sext32(axp_reg_to_s(f)); break;              /* FTOIS */
    default: return OP_ILLEGAL;
    }
    return OP_OK;
}

/* ---- public functions ------------------------------------------------------------------------------------ */

void axp_init(axp_cpu *cpu, uint32_t implver, uint32_t features)
{
    memset(cpu, 0, sizeof(*cpu));
    cpu->implver = implver;
    cpu->features = features;
    cpu->fpcr = FPCR_DEFAULT;
    cpu->lock_addr = NO_LOCK;
}

void axp_flush(axp_cpu *cpu, uint64_t start, size_t size)
{
    (void)cpu; (void)start; (void)size;      /* every instruction is fetched from memory each time */
}

int axp_nt_trap_wanted(uint32_t exc_summary, uint32_t soft_fpcr)
{
    uint32_t exceptions = exc_summary & 0x3e;

    if (!(exc_summary & AXP_EXC_SWC)) return 1;
    if (exc_summary & AXP_EXC_IOV) exceptions |= AXP_EXC_INV;
    return (exceptions & soft_fpcr) != 0;
}

void axp_trap_registers(uint32_t insn, uint32_t *int_mask, uint32_t *fp_mask)
{
    uint32_t op = insn >> 26, bit = 1u << (insn & 31) & 0x7fffffff;

    *int_mask = (op >= 0x10 && op <= 0x13) || op == 0x1c ? bit : 0;
    *fp_mask = op >= 0x14 && op <= 0x17 ? bit : 0;
}

#define CHECK_ADDRESS() do { if (ea >= limit) goto fault; } while (0)
#define CHECK_ALIGNED(n) do { if (flags & AXP_RUN_ALIGN_TRAPS && ea & ((n) - 1)) goto unaligned; } while (0)

axp_stop axp_run(axp_cpu *cpu, const axp_run_params *params, uint32_t *info)
{
    uint64_t *const r = cpu->r, *const f = cpu->f;
    uint64_t stop_lo = params ? params->stop_lo : 0;
    uint64_t stop_len = params && params->stop_hi > stop_lo ? params->stop_hi - stop_lo : 0;
    uint64_t left = params && params->max_insns ? params->max_insns : UINT64_MAX;
    uint64_t limit = params && params->addr_limit ? params->addr_limit : UINT64_MAX;
    uint32_t flags = params ? params->flags : 0, insn = 0, out = 0;
    axp_stop why;

    r[31] = 0;
    f[31] = 0;
    cpu->pc &= ~3ull;

    for (;;) {
        uint64_t pc = cpu->pc, next = pc + 4;

        if (pc - stop_lo < stop_len) { why = AXP_STOP_ADDRESS; goto trapped; }
        if (left-- == 0) { why = AXP_STOP_LIMIT; goto done; }    /* keeps the reservation: this is no trap */

        if (pc >= limit) { insn = 0; goto fault; }
        insn = load32(pc);

        unsigned ra = insn >> 21 & 31, rb = insn >> 16 & 31;
        uint64_t ea = r[rb] + sext16(insn);                      /* memory format */
        uint64_t target = next + (uint64_t)((int64_t)(int32_t)(insn << 11) >> 11) * 4;  /* branch format */
        int take, res;

        switch (insn >> 26) {
        case 0x00:                                               /* CALL_PAL */
            switch (insn & 0x3ffffff) {
            case 0x86: axp_flush(cpu, 0, SIZE_MAX); break;       /* imb */
            case 0xab: r[AXP_V0] = cpu->teb; break;              /* rdteb */
            default:
                out = insn & 0x3ffffff;
                cpu->pc = next;
                cpu->icount++;
                why = AXP_STOP_PAL;
                goto trapped;
            }
            break;

        case 0x08: r[ra] = ea; break;                            /* LDA */
        case 0x09: r[ra] = r[rb] + (sext16(insn) << 16); break;  /* LDAH */

        /* A load into r31 or f31 is a prefetch or a no-op and must not fault */
        case 0x0a:                                               /* LDBU */
            if (!(cpu->features & AXP_FEAT_BWX)) goto illegal;
            if (ra == 31) break;
            CHECK_ADDRESS();
            r[ra] = load8(ea);
            break;
        case 0x0c:                                               /* LDWU */
            if (!(cpu->features & AXP_FEAT_BWX)) goto illegal;
            if (ra == 31) break;
            CHECK_ADDRESS();
            CHECK_ALIGNED(2);
            r[ra] = load16(ea);
            break;
        case 0x0b:                                               /* LDQ_U */
            if (ra == 31) break;
            CHECK_ADDRESS();
            r[ra] = load64(ea & ~7ull);
            break;
        case 0x28:                                               /* LDL */
            if (ra == 31) break;
            CHECK_ADDRESS();
            CHECK_ALIGNED(4);
            r[ra] = sext32(load32(ea));
            break;
        case 0x29:                                               /* LDQ */
            if (ra == 31) break;
            CHECK_ADDRESS();
            CHECK_ALIGNED(8);
            r[ra] = load64(ea);
            break;
        case 0x22:                                               /* LDS */
            if (ra == 31) break;
            CHECK_ADDRESS();
            CHECK_ALIGNED(4);
            f[ra] = axp_s_to_reg(load32(ea));
            break;
        case 0x23:                                               /* LDT */
            if (ra == 31) break;
            CHECK_ADDRESS();
            CHECK_ALIGNED(8);
            f[ra] = load64(ea);
            break;
        case 0x20:                                               /* LDF */
            if (ra == 31) break;
            CHECK_ADDRESS();
            CHECK_ALIGNED(4);
            f[ra] = f_to_reg(load32(ea));
            break;
        case 0x21:                                               /* LDG */
            if (ra == 31) break;
            CHECK_ADDRESS();
            CHECK_ALIGNED(8);
            f[ra] = swap_words(load64(ea));
            break;

        case 0x0d:                                               /* STW */
            if (!(cpu->features & AXP_FEAT_BWX)) goto illegal;
            CHECK_ADDRESS();
            CHECK_ALIGNED(2);
            store16(ea, (uint16_t)r[ra]);
            break;
        case 0x0e:                                               /* STB */
            if (!(cpu->features & AXP_FEAT_BWX)) goto illegal;
            CHECK_ADDRESS();
            store8(ea, (uint8_t)r[ra]);
            break;
        case 0x0f: CHECK_ADDRESS(); store64(ea & ~7ull, r[ra]); break;            /* STQ_U */
        case 0x24: CHECK_ADDRESS(); CHECK_ALIGNED(4); store32(ea, reg_to_f(f[ra])); break;            /* STF */
        case 0x25: CHECK_ADDRESS(); CHECK_ALIGNED(8); store64(ea, swap_words(f[ra])); break;          /* STG */
        case 0x26: CHECK_ADDRESS(); CHECK_ALIGNED(4); store32(ea, axp_reg_to_s(f[ra])); break;        /* STS */
        case 0x27: CHECK_ADDRESS(); CHECK_ALIGNED(8); store64(ea, f[ra]); break;                      /* STT */
        case 0x2c: CHECK_ADDRESS(); CHECK_ALIGNED(4); store32(ea, (uint32_t)r[ra]); break;            /* STL */
        case 0x2d: CHECK_ADDRESS(); CHECK_ALIGNED(8); store64(ea, r[ra]); break;                      /* STQ */

        case 0x2a: case 0x2b: {                                  /* LDL_L, LDQ_L */
            uint32_t size = insn >> 26 & 1 ? 8 : 4;
            CHECK_ADDRESS();
            if (ea & (size - 1)) goto unaligned;
            r[ra] = load_locked(cpu, ea, size);
            break;
        }
        case 0x2e: case 0x2f: {                                  /* STL_C, STQ_C */
            uint32_t size = insn >> 26 & 1 ? 8 : 4;
            CHECK_ADDRESS();
            if (ea & (size - 1)) goto unaligned;
            uint64_t ok = (uint64_t)store_conditional(cpu, ea, size, r[ra]);
            cpu->lock_addr = NO_LOCK;
            r[ra] = ok;
            break;
        }

        case 0x10: case 0x11: case 0x12: case 0x13: case 0x1c: { /* integer operate format */
            unsigned fn = insn >> 5 & 0x7f, rc = insn & 31;
            uint64_t a = r[ra], b = insn & 0x1000 ? insn >> 13 & 0xff : r[rb];
            uint64_t c = r[rc];

            switch (insn >> 26) {
            case 0x10: res = op_10(fn, a, b, &c); break;
            case 0x11: res = op_11(cpu, fn, a, b, &c); break;
            case 0x12: res = op_12(fn, a, b, &c); break;
            case 0x13: res = op_13(fn, a, b, &c); break;
            default:   res = op_1c(cpu, insn, fn, a, b, &c); break;
            }
            if (res == OP_ILLEGAL) goto illegal;
            if (rc != 31) r[rc] = c;
            if (res == OP_OVERFLOW) {
                cpu->exc_summary = AXP_EXC_IOV;
                out = insn;
                why = AXP_STOP_ARITH;
                goto trapped;
            }
            break;
        }

        case 0x14:                                               /* ITOFx, SQRTx */
            if (!(cpu->features & AXP_FEAT_FIX)) goto illegal;
            /* fall through */
        case 0x15: case 0x16: case 0x17: {                       /* floating point operate */
            uint32_t exc = axp_fp_execute(cpu, insn);
            f[31] = 0;
            if (exc & AXP_FP_ILLEGAL) goto illegal;
            if (exc) {
                cpu->exc_summary = exc;
                out = insn;
                why = AXP_STOP_ARITH;
                goto trapped;
            }
            break;
        }

        case 0x18:                                               /* miscellaneous (4.11) */
            switch (insn & 0xffff) {
            case 0x0000: case 0x0400:                            /* TRAPB, EXCB: traps are always exact here */
            case 0x8000: case 0xa000:                            /* FETCH, FETCH_M */
            case 0xe800: case 0xf800: case 0xfc00:               /* ECB, WH64, WH64EN */
                break;
            case 0x4000: case 0x4800: case 0x4c00:               /* MB and two reserved forms that act as MB */
                atomic_thread_fence(memory_order_seq_cst);
                break;
            case 0x4400: atomic_thread_fence(memory_order_release); break;  /* WMB */
            case 0xc000: r[ra] = cpu->icount & 0xffffffff; break;           /* RPCC: one cycle each */
            case 0xe000: case 0xf000: r[ra] = 0; break;          /* RC, RS: as if just interrupted */
            default: goto illegal;
            }
            break;

        case 0x1a:                                               /* JMP, JSR, RET, JSR_COROUTINE */
            target = r[rb] & ~3ull;                              /* read before Ra is written */
            r[ra] = next;
            next = target;
            break;

        case 0x30: case 0x34: r[ra] = next; next = target; break;  /* BR, BSR */

        case 0x31: take = !(f[ra] << 1); goto branch;                             /* FBEQ */
        case 0x32: take = f[ra] >> 63 && f[ra] << 1; goto branch;                 /* FBLT */
        case 0x33: take = f[ra] >> 63 || !(f[ra] << 1); goto branch;              /* FBLE */
        case 0x35: take = !!(f[ra] << 1); goto branch;                            /* FBNE */
        case 0x36: take = !(f[ra] >> 63) || !(f[ra] << 1); goto branch;           /* FBGE */
        case 0x37: take = !(f[ra] >> 63) && f[ra] << 1; goto branch;              /* FBGT */
        case 0x38: take = !(r[ra] & 1); goto branch;             /* BLBC */
        case 0x39: take = r[ra] == 0; goto branch;               /* BEQ */
        case 0x3a: take = (int64_t)r[ra] < 0; goto branch;       /* BLT */
        case 0x3b: take = (int64_t)r[ra] <= 0; goto branch;      /* BLE */
        case 0x3c: take = r[ra] & 1; goto branch;                /* BLBS */
        case 0x3d: take = r[ra] != 0; goto branch;               /* BNE */
        case 0x3e: take = (int64_t)r[ra] >= 0; goto branch;      /* BGE */
        case 0x3f: take = (int64_t)r[ra] > 0;                    /* BGT */
        branch:
            if (take) next = target;
            break;

        default:                                                 /* reserved, PALmode */
            goto illegal;
        }

        r[31] = 0;
        cpu->pc = next;
        cpu->icount++;
    }

fault:
    out = insn;
    why = AXP_STOP_FAULT;
    goto trapped;
unaligned:
    out = insn;
    why = AXP_STOP_UNALIGNED;
    goto trapped;
illegal:
    out = insn;
    why = AXP_STOP_ILLEGAL;
trapped:
    /* What follows is a host call or an exception, and both end a load-locked sequence */
    cpu->lock_addr = NO_LOCK;
done:
    if (info) *info = out;
    return why;
}
