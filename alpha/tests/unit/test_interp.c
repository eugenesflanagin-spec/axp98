/* axp98 - unit tests of the interpreter: results, stops, faults, reservations between threads
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 *
 * Expected values come from the definitions in the Alpha Architecture Handbook, written down a second time here in a
 * plain way. The comparison with another implementation is a separate test.
 */
#define _GNU_SOURCE
#include "axp.h"
#include "check.h"
#include <pthread.h>
#include <setjmp.h>
#include <signal.h>
#include <stdlib.h>
#include <sys/mman.h>

#define ALL (AXP_FEAT_BWX | AXP_FEAT_FIX | AXP_FEAT_CIX | AXP_FEAT_MVI)
#define G(p) ((uint64_t)(uintptr_t)(p))
#define RET 0x6bfa8001u

/* Encoders: operate with a register, with a literal, memory, branch */
static uint32_t op3(unsigned op, unsigned fn, unsigned a, unsigned b, unsigned c)
{
    return op << 26 | a << 21 | b << 16 | fn << 5 | c;
}
static uint32_t opl(unsigned op, unsigned fn, unsigned a, unsigned lit, unsigned c)
{
    return op << 26 | a << 21 | lit << 13 | 1u << 12 | fn << 5 | c;
}
static uint32_t mem(unsigned op, unsigned a, int disp, unsigned b)
{
    return op << 26 | a << 21 | b << 16 | (uint32_t)(disp & 0xffff);
}
static uint32_t bra(unsigned op, unsigned a, int disp) { return op << 26 | a << 21 | (uint32_t)(disp & 0x1fffff); }

static uint32_t *code;                  /* guest code */
static uint8_t *data;                   /* guest data: 8 KB, then 8 KB without access */
static axp_cpu cpu;                     /* static: must survive siglongjmp */
static sigjmp_buf fault;
static void on_fault(int sig) { siglongjmp(fault, sig); }

static axp_stop step(uint32_t insn, uint32_t flags, uint32_t *info)
{
    axp_run_params p = { .max_insns = 1, .flags = flags };
    code[0] = insn;
    cpu.pc = G(code);
    return axp_run(&cpu, &p, info);
}

/* One operate instruction with a, b in r1, r2 and the old destination in r3 */
static uint64_t one(uint32_t insn, uint64_t a, uint64_t b, uint64_t old, axp_stop *why)
{
    axp_stop w;
    axp_init(&cpu, 2, ALL);
    cpu.r[1] = a; cpu.r[2] = b; cpu.r[3] = old;
    w = step(insn, 0, NULL);
    if (why) *why = w;
    else CHECK(w == AXP_STOP_LIMIT);
    return cpu.r[3];
}

/* ---- integer operates -------------------------------------------------------------------------------------- */

static uint64_t sx(uint64_t v) { return (uint64_t)(int64_t)(int32_t)v; }

static uint64_t bytes_reference(unsigned fn, uint64_t a, uint64_t b)
{
    int n = 1 << (fn >> 4 & 3), s = b & 7, high = fn >> 6 & 1;
    unsigned select = ((1u << n) - 1) << s;                  /* 15 bits: low quadword, then high quadword */
    uint64_t r = 0;

    select = high ? select >> 8 : select & 0xff;
    for (int i = 0; i < 8; i++) {
        int from = -1;                                       /* which byte of a goes to position i */
        switch (fn & 15) {
        case 0x2: from = select >> i & 1 ? -1 : i; break;                                /* MSK */
        case 0xb: from = select >> i & 1 ? i - s : -1; break;                            /* INSxL */
        case 0x7: from = select >> i & 1 ? i + 8 - s : -1; break;                        /* INSxH */
        case 0x6: from = i < n && i + s < 8 ? i + s : -1; break;                         /* EXTxL */
        case 0xa: from = i < n && i >= ((8 - s) & 7) ? i - ((8 - s) & 7) : -1; break;    /* EXTxH */
        }
        if (from >= 0) r |= (a >> 8 * from & 0xff) << 8 * i;
    }
    return r;
}

static uint64_t reference(unsigned op, unsigned fn, uint64_t a, uint64_t b, uint64_t old)
{
    int64_t sa = (int64_t)a, sb = (int64_t)b;
    uint64_t r = 0;

    switch (op << 8 | fn) {
    case 0x1000: case 0x1040: return sx(a + b);
    case 0x1002: return sx(a * 4 + b);
    case 0x1009: case 0x1049: return sx(a - b);
    case 0x100b: return sx(a * 4 - b);
    case 0x1012: return sx(a * 8 + b);
    case 0x101b: return sx(a * 8 - b);
    case 0x1020: case 0x1060: return a + b;
    case 0x1022: return a * 4 + b;
    case 0x1029: case 0x1069: return a - b;
    case 0x102b: return a * 4 - b;
    case 0x1032: return a * 8 + b;
    case 0x103b: return a * 8 - b;
    case 0x101d: return a < b;
    case 0x102d: return a == b;
    case 0x103d: return a <= b;
    case 0x104d: return sa < sb;
    case 0x106d: return sa <= sb;
    case 0x100f: for (int i = 0; i < 8; i++) r |= (uint64_t)((uint8_t)(a >> 8 * i) >= (uint8_t)(b >> 8 * i)) << i;
                 return r;
    case 0x1100: return a & b;
    case 0x1108: return a & ~b;
    case 0x1120: return a | b;
    case 0x1128: return a | ~b;
    case 0x1140: return a ^ b;
    case 0x1148: return ~(a ^ b);
    case 0x1114: return a & 1 ? b : old;
    case 0x1116: return a & 1 ? old : b;
    case 0x1124: return a ? old : b;
    case 0x1126: return a ? b : old;
    case 0x1144: return sa < 0 ? b : old;
    case 0x1146: return sa >= 0 ? b : old;
    case 0x1164: return sa <= 0 ? b : old;
    case 0x1166: return sa > 0 ? b : old;
    case 0x1230: case 0x1231:
        for (int i = 0; i < 8; i++) if ((b >> i & 1) == (fn & 1)) r |= a & 0xffull << 8 * i;
        return r;
    case 0x1234: return a >> (b & 63);
    case 0x1239: return a << (b & 63);
    case 0x123c:
        for (int i = 0, n = b & 63; i < 64; i++) r |= (a >> (i + n > 63 ? 63 : i + n) & 1) << i;
        return r;
    case 0x1300: case 0x1340: return sx((uint64_t)((int64_t)(int32_t)a * (int32_t)b));
    case 0x1320: case 0x1360: return a * b;
    case 0x1330: {
        uint64_t al = (uint32_t)a, ah = a >> 32, bl = (uint32_t)b, bh = b >> 32;
        uint64_t mid = ah * bl + (al * bl >> 32), mid2 = al * bh + (uint32_t)mid;
        return ah * bh + (mid >> 32) + (mid2 >> 32);
    }
    }
    return bytes_reference(fn, a, b);
}

static int overflows(unsigned op, unsigned fn, uint64_t a, uint64_t b)
{
    __extension__ typedef __int128 wide;
    int quad = fn & 0x20;
    wide x = quad ? (wide)(int64_t)a : (int32_t)a, y = quad ? (wide)(int64_t)b : (int32_t)b;
    wide r = op == 0x13 ? x * y : fn & 9 ? x - y : x + y;
    return quad ? r != (int64_t)r : r != (int32_t)r;
}

static void test_operates(void)
{
    static const uint16_t list[] = {
        0x1000, 0x1002, 0x1009, 0x100b, 0x100f, 0x1012, 0x101b, 0x101d, 0x1020, 0x1022, 0x1029, 0x102b, 0x102d,
        0x1032, 0x103b, 0x103d, 0x1040, 0x1049, 0x104d, 0x1060, 0x1069, 0x106d,
        0x1100, 0x1108, 0x1114, 0x1116, 0x1120, 0x1124, 0x1126, 0x1128, 0x1140, 0x1144, 0x1146, 0x1148, 0x1164, 0x1166,
        0x1202, 0x1206, 0x120b, 0x1212, 0x1216, 0x121b, 0x1222, 0x1226, 0x122b, 0x1230, 0x1231, 0x1232, 0x1234,
        0x1236, 0x1239, 0x123b, 0x123c, 0x1252, 0x1257, 0x125a, 0x1262, 0x1267, 0x126a, 0x1272, 0x1277, 0x127a,
        0x1300, 0x1320, 0x1330, 0x1340, 0x1360 };
    static const uint64_t edge[] = { 0, 1, 2, 7, 8, 0x7f, 0x80, 0xff, 0x7fff, 0x8000, 0x7fffffff, 0x80000000,
                                     0xffffffff, 0x100000000, 0x7fffffffffffffff, 0x8000000000000000,
                                     0xffffffff80000000, 0xffffffffffffffff, 0x0123456789abcdef, 0xfedcba9876543210 };
    const size_t n = sizeof(edge) / sizeof(edge[0]);

    for (size_t f = 0; f < sizeof(list) / sizeof(list[0]); f++) {
        unsigned op = list[f] >> 8, fn = list[f] & 0xff;
        int v = (op == 0x10 && (fn & 0x56) == 0x40 && (fn & 0xf) != 0xd) || (op == 0x13 && fn >= 0x40);
        for (size_t i = 0; i < n * n + 2000; i++) {
            uint64_t a = i < n * n ? edge[i / n] : next_random();
            uint64_t b = i < n * n ? edge[i % n] : next_random() >> (i % 64);
            int lit = i >= n * n && (i & 1);
            axp_stop why, expected;
            uint64_t got, want;

            if (lit) b &= 0xff;
            want = reference(op, fn, a, b, 0x55);
            expected = v && overflows(op, fn, a, b) ? AXP_STOP_ARITH : AXP_STOP_LIMIT;
            got = one(lit ? opl(op, fn, 1, (unsigned)b, 3) : op3(op, fn, 1, 2, 3), a, b, 0x55, &why);
            checks++;
            if (got != want || why != expected) {
                fprintf(stderr, "op %02x.%02x a %llx b %llx: got %llx, expected %llx, stop %d\n", op, fn,
                        (unsigned long long)a, (unsigned long long)b, (unsigned long long)got,
                        (unsigned long long)want, why);
                if (++failures > 20) exit(1);
            }
        }
    }
}

static void test_extensions(void)
{
    const uint64_t a = 0x01ff7f8000fe1234, b = 0x80007fff01ff5678;
    const struct { uint32_t insn, feature; } needs[] = {
        { op3(0x1c, 0x00, 31, 2, 3), AXP_FEAT_BWX }, { mem(0x0a, 1, 0, 2), AXP_FEAT_BWX },
        { op3(0x1c, 0x70, 1, 31, 3), AXP_FEAT_FIX }, { op3(0x14, 0x24, 1, 31, 3), AXP_FEAT_FIX },
        { op3(0x1c, 0x30, 31, 2, 3), AXP_FEAT_CIX }, { op3(0x1c, 0x31, 1, 2, 3), AXP_FEAT_MVI } };

#define B(fn, v) one(op3(0x1c, fn, 31, 2, 3), 0, v, 0, NULL)
#define AB(fn) one(op3(0x1c, fn, 1, 2, 3), a, b, 0, NULL)
    EQUAL(B(0x00, 0x180), 0xffffffffffffff80);                             /* SEXTB */
    EQUAL(B(0x01, 0x18000), 0xffffffffffff8000);                           /* SEXTW */
    EQUAL(B(0x30, 0xf0f0000000000001), 9);                                 /* CTPOP */
    EQUAL(B(0x32, 0), 64); EQUAL(B(0x32, 1), 63);                          /* CTLZ */
    EQUAL(B(0x33, 0), 64); EQUAL(B(0x33, 0x8000000000000000), 63);         /* CTTZ */
    EQUAL(B(0x34, 0xaabbccdd11223344), 0x0011002200330044);                /* UNPKBW */
    EQUAL(B(0x35, 0xaabbccdd11223344), 0x0000003300000044);                /* UNPKBL */
    EQUAL(B(0x36, 0x1122334455667788), 0x22446688);                        /* PKWB */
    EQUAL(B(0x37, 0x1122334455667788), 0x4488);                            /* PKLB */
    EQUAL(AB(0x31), 0x7f + 0xff + 0 + 0x7f + 1 + 1 + 0x44 + 0x44);         /* PERR */
    EQUAL(AB(0x38), 0x80ff7f8000fe1234);                                   /* MINSB8 */
    EQUAL(AB(0x3a), 0x01007f8000fe1234);                                   /* MINUB8 */
    EQUAL(AB(0x3c), 0x80ff7fff01ff5678);                                   /* MAXUB8 */
    EQUAL(AB(0x3e), 0x01007fff01ff5678);                                   /* MAXSB8 */
    EQUAL(AB(0x39), 0x80007f8000fe1234);                                   /* MINSW4 */
    EQUAL(AB(0x3b), 0x01ff7f8000fe1234);                                   /* MINUW4 */
    EQUAL(AB(0x3d), 0x80007fff01ff5678);                                   /* MAXUW4 */
    EQUAL(AB(0x3f), 0x01ff7fff01ff5678);                                   /* MAXSW4 */

    for (size_t i = 0; i < sizeof(needs) / sizeof(needs[0]); i++) {
        uint32_t info = 0;
        axp_init(&cpu, 2, ALL & ~needs[i].feature);
        cpu.r[2] = G(data);
        EQUAL(step(needs[i].insn, 0, &info), AXP_STOP_ILLEGAL);
        EQUAL(info, needs[i].insn); EQUAL(cpu.pc, G(code));
        axp_init(&cpu, 2, needs[i].feature);
        cpu.r[2] = G(data);
        EQUAL(step(needs[i].insn, 0, &info), AXP_STOP_LIMIT);
        cpu.r[2] = ~0ull;
        step(op3(0x11, 0x61, 31, 2, 3), 0, NULL); EQUAL(cpu.r[3], ~(uint64_t)needs[i].feature);   /* AMASK */
        step(opl(0x11, 0x6c, 31, 1, 4), 0, NULL); EQUAL(cpu.r[4], 2);                             /* IMPLVER */
    }
}

/* ---- memory, branches, stops ------------------------------------------------------------------------------ */

static void test_memory(void)
{
    uint64_t v = 0x8899aabbccddeeff;
    uint64_t w; uint32_t info;

    axp_init(&cpu, 2, ALL);
    memset(data, 0x11, 64);
    memcpy(data + 8, &v, 8);
    cpu.r[2] = G(data) + 8;
#define LOAD(op, disp) (step(mem(op, 1, disp, 2), 0, NULL), cpu.r[1])
    EQUAL(LOAD(0x0a, 7), 0x88);                                            /* LDBU */
    EQUAL(LOAD(0x0c, 6), 0x8899);                                          /* LDWU */
    EQUAL(LOAD(0x28, 0), 0xffffffffccddeeff);                              /* LDL */
    EQUAL(LOAD(0x29, 0), v);                                               /* LDQ */
    EQUAL(LOAD(0x0b, 7), v);                                               /* LDQ_U drops the low bits */
    EQUAL(LOAD(0x28, 3), 0xffffffff99aabbcc);                              /* misaligned LDL just works */
    EQUAL(LOAD(0x08, -8), G(data));                                        /* LDA */
    EQUAL(LOAD(0x09, -1), G(data) + 8 - 65536);                            /* LDAH */

    memset(data, 0, 64);
    cpu.r[1] = 0x1122334455667788;
    cpu.f[5] = 0x3ff8000000000000;                                         /* 1.5 */
#define STORE(op, a, disp, back, size) (step(mem(op, a, disp, 2), 0, NULL), v = 0, memcpy(&v, data + (back), size), v)
    EQUAL(STORE(0x0e, 1, 0, 8, 8), 0x88);                                  /* STB */
    EQUAL(STORE(0x0d, 1, 2, 8, 8), 0x77880088);                            /* STW */
    EQUAL(STORE(0x2c, 1, 4, 8, 8), 0x5566778877880088);                    /* STL */
    EQUAL(STORE(0x0f, 1, 15, 16, 8), 0x1122334455667788);                  /* STQ_U */
    EQUAL(STORE(0x2d, 31, 8, 16, 8), 0);                                   /* STQ of r31 */
    EQUAL(STORE(0x26, 5, 0, 8, 4), 0x3fc00000);                            /* STS */
    EQUAL(STORE(0x27, 5, 0, 8, 8), 0x3ff8000000000000);                    /* STT */
    step(mem(0x23, 6, 0, 2), 0, NULL); EQUAL(cpu.f[6], 0x3ff8000000000000);        /* LDT */
    w = 0xbfc00000; memcpy(data + 8, &w, 4);
    step(mem(0x22, 7, 0, 2), 0, NULL); EQUAL(cpu.f[7], 0xbff8000000000000);        /* LDS */
    step(op3(0x1c, 0x78, 7, 31, 3), 0, NULL); EQUAL(cpu.r[3], 0xffffffffbfc00000); /* FTOIS */
    step(op3(0x1c, 0x70, 7, 31, 3), 0, NULL); EQUAL(cpu.r[3], 0xbff8000000000000); /* FTOIT */
    /* VAX formats: only the moves exist. G_floating has its words reversed; F_floating 1.0 is 0x00004080 */
    cpu.r[2] = G(data); w = 0x1122334455667788; memcpy(data, &w, 8);
    EQUAL(step(mem(0x21, 8, 0, 2), 0, NULL), AXP_STOP_LIMIT); EQUAL(cpu.f[8], 0x7788556633441122);     /* LDG */
    memset(data, 0, 8);
    EQUAL(step(mem(0x25, 8, 0, 2), 0, NULL), AXP_STOP_LIMIT);                                          /* STG */
    memcpy(&w, data, 8); EQUAL(w, 0x1122334455667788);
    static const struct { uint32_t memory; uint64_t reg; } vax_f[] = {
        { 0x00004080, 0x4010000000000000 }, { 0x0000c080, 0xc010000000000000 }, { 0x00000000, 0 },
        { 0x00003f80, 0x3ff0000000000000 }, { 0xffff7fff, 0x47ffffffe0000000 }, { 0x00000080, 0x3810000000000000 },
        { 0x12344049, 0x4009224680000000 } };
    for (size_t i = 0; i < sizeof(vax_f) / sizeof(vax_f[0]); i++) {
        memcpy(data, &vax_f[i].memory, 4);
        EQUAL(step(mem(0x20, 8, 0, 2), 0, NULL), AXP_STOP_LIMIT); EQUAL(cpu.f[8], vax_f[i].reg);       /* LDF */
        memset(data, 0x55, 4);
        EQUAL(step(mem(0x24, 8, 0, 2), 0, NULL), AXP_STOP_LIMIT);                                      /* STF */
        w = 0; memcpy(&w, data, 4); EQUAL(w, vax_f[i].memory);
    }

    /* Alignment stops on request; LDQ_U and prefetches never stop, locked accesses always do */
    static const struct { uint8_t op, ra, disp, flags, stops; } al[] = {
        { 0x29, 1, 1, 1, 1 }, { 0x2c, 1, 2, 1, 1 }, { 0x0c, 1, 1, 1, 1 }, { 0x0d, 1, 1, 1, 1 }, { 0x23, 1, 4, 1, 1 },
        { 0x26, 1, 2, 1, 1 }, { 0x28, 1, 4, 1, 0 }, { 0x0b, 1, 1, 1, 0 }, { 0x29, 31, 1, 1, 0 }, { 0x29, 1, 1, 0, 0 },
        { 0x2a, 1, 2, 0, 1 }, { 0x2b, 1, 4, 0, 1 }, { 0x2e, 1, 2, 0, 1 }, { 0x2f, 1, 4, 0, 1 } };
    for (size_t i = 0; i < sizeof(al) / sizeof(al[0]); i++) {
        uint32_t insn = mem(al[i].op, al[i].ra, al[i].disp, 2);
        cpu.r[1] = 0x4242;
        EQUAL(step(insn, al[i].flags, &info), al[i].stops ? AXP_STOP_UNALIGNED : AXP_STOP_LIMIT);
        if (al[i].stops) { EQUAL(info, insn); EQUAL(cpu.pc, G(code)); EQUAL(cpu.r[1], 0x4242); }
    }
}

/* The first forbidden address stops every access with nothing done, the last permitted one works */
static void test_address_limit(void)
{
    static const uint8_t ops[] = { 0x0a, 0x0b, 0x0c, 0x0d, 0x0e, 0x0f, 0x20, 0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27,
                                   0x28, 0x29, 0x2a, 0x2b, 0x2c, 0x2d, 0x2e, 0x2f };
    const uint64_t limit = G(data) + 0x100;
    axp_run_params p = { .max_insns = 1, .addr_limit = limit > G(code) ? limit : G(code) + 0x1000 };
    uint64_t bad[] = { p.addr_limit, p.addr_limit + 0x12340, 0x8000000000000000, UINT64_MAX - 7 };
    uint32_t info;

    for (size_t i = 0; i < sizeof(ops); i++)
        for (size_t k = 0; k < sizeof(bad) / sizeof(bad[0]); k++) {
            axp_init(&cpu, 1, ALL);
            cpu.r[1] = 0x4242; cpu.f[1] = 0x4343; cpu.r[2] = bad[k];
            code[0] = mem(ops[i], 1, 0, 2); cpu.pc = G(code);
            EQUAL(axp_run(&cpu, &p, &info), AXP_STOP_FAULT);
            EQUAL(info, code[0]); EQUAL(cpu.pc, G(code)); EQUAL(cpu.r[1], 0x4242); EQUAL(cpu.f[1], 0x4343);
        }
    /* prefetches are not accesses; a jump is an access when the target is fetched */
    code[0] = mem(0x28, 31, 0, 2); cpu.pc = G(code);
    EQUAL(axp_run(&cpu, &p, &info), AXP_STOP_LIMIT);
    p.max_insns = 2;
    code[0] = 0x1au << 26 | 26u << 21 | 2u << 16; cpu.pc = G(code); cpu.r[2] = 0xffffffff80000000;
    EQUAL(axp_run(&cpu, &p, &info), AXP_STOP_FAULT);
    EQUAL(cpu.pc, 0xffffffff80000000); EQUAL(info, 0); EQUAL(cpu.r[26], G(code) + 4);
    if (G(data) < p.addr_limit) {
        p.max_insns = 1;
        p.addr_limit = G(code) > G(data) ? G(code) + 0x1000 : G(data) + 8;
        code[0] = mem(0x29, 1, 0, 2); cpu.pc = G(code); cpu.r[2] = G(data);
        EQUAL(axp_run(&cpu, &p, &info), AXP_STOP_LIMIT);
    }
}

static void test_faults(void)
{
    static const uint8_t ops[] = { 0x0a, 0x0b, 0x0c, 0x0d, 0x0e, 0x0f, 0x22, 0x23, 0x26, 0x27,
                                   0x28, 0x29, 0x2a, 0x2b, 0x2c, 0x2d };
    static const uint8_t pre[] = { 0x0a, 0x0b, 0x0c, 0x22, 0x23, 0x28, 0x29 };
    static volatile size_t i;
    static axp_cpu before;
    axp_run_params two = { .max_insns = 2 };

    /* Every access to the page without access leaves all registers alone and pc on the instruction */
    for (i = 0; i < sizeof(ops); i++) {
        axp_init(&cpu, 2, ALL);
        for (unsigned k = 0; k < 31; k++) { cpu.r[k] = next_random(); cpu.f[k] = next_random(); }
        cpu.r[2] = G(data) + 0x2000;
        cpu.icount = 7;
        code[0] = mem(0x08, 4, 1, 31);                                     /* this one completes */
        code[1] = mem(ops[i], 2, 8, 2);                                    /* Ra = Rb is the hard case */
        cpu.pc = G(code);
        before = cpu;
        before.r[4] = 1;
        if (!sigsetjmp(fault, 1)) {
            axp_run(&cpu, &two, NULL);
            CHECK(!"the access faults");
        }
        EQUAL(cpu.pc, G(code + 1));
        CHECK(!memcmp(cpu.r, before.r, 31 * 8));
        CHECK(!memcmp(cpu.f, before.f, 31 * 8));
        EQUAL(cpu.lock_addr, 1);
    }

    /* A store-conditional whose page became read-only in between */
    axp_init(&cpu, 2, ALL);
    cpu.r[2] = G(data);
    step(mem(0x2b, 1, 0, 2), 0, NULL);
    mprotect(data, 0x2000, PROT_READ);
    cpu.r[1] = 99;
    if (!sigsetjmp(fault, 1)) {
        step(mem(0x2f, 1, 0, 2), 0, NULL);
        CHECK(!"the store faults");
    }
    EQUAL(cpu.r[1], 99); EQUAL(cpu.pc, G(code));
    mprotect(data, 0x2000, PROT_READ | PROT_WRITE);

    /* A jump to nowhere: pc is the target */
    axp_init(&cpu, 2, ALL);
    cpu.r[2] = G(data) + 0x2003;
    code[0] = 0x1au << 26 | 26u << 21 | 2u << 16;
    cpu.pc = G(code);
    if (!sigsetjmp(fault, 1)) {
        axp_run(&cpu, &two, NULL);
        CHECK(!"the fetch faults");
    }
    EQUAL(cpu.pc, G(data) + 0x2000); EQUAL(cpu.r[26], G(code + 1));

    /* Prefetches there do nothing */
    if (!sigsetjmp(fault, 1)) {
        for (size_t k = 0; k < sizeof(pre); k++) EQUAL(step(mem(pre[k], 31, 0, 2), 0, NULL), AXP_STOP_LIMIT);
        EQUAL(step(0x18u << 26 | 2u << 16 | 0x8000, 0, NULL), AXP_STOP_LIMIT);           /* FETCH */
    } else CHECK(!"a prefetch does not fault");
}

static void test_control(void)
{
    static const struct { uint8_t op, taken[4]; } cond[] = {               /* for: negative even, 0, 2, 3 */
        { 0x38, { 1, 1, 1, 0 } }, { 0x39, { 0, 1, 0, 0 } }, { 0x3a, { 1, 0, 0, 0 } }, { 0x3b, { 1, 1, 0, 0 } },
        { 0x3c, { 0, 0, 0, 1 } }, { 0x3d, { 1, 0, 1, 1 } }, { 0x3e, { 0, 1, 1, 1 } }, { 0x3f, { 0, 0, 1, 1 } } };
    static const struct { uint8_t op, taken[4]; } fcond[] = {              /* for: -1.0, -0.0, +0.0, positive */
        { 0x31, { 0, 1, 1, 0 } }, { 0x32, { 1, 0, 0, 0 } }, { 0x33, { 1, 1, 1, 0 } },
        { 0x35, { 1, 0, 0, 1 } }, { 0x36, { 0, 1, 1, 1 } }, { 0x37, { 0, 0, 0, 1 } } };
    static const uint64_t val[] = { 0x8000000000000002, 0, 2, 3 }, fval[] = { 0xbff0000000000000, 1ull << 63, 0, 1 };
    static const uint16_t misc[] = { 0x0000, 0x0400, 0x4000, 0x4400, 0x4800, 0x4c00, 0x8000, 0xa000, 0xe800, 0xf800 };
    axp_run_params range = { .stop_lo = G(code + 100), .stop_hi = G(code + 102) };
    uint32_t info = 0;

    axp_init(&cpu, 2, ALL);
    for (int i = 0; i < 8; i++)
        for (int k = 0; k < 4; k++) {
            cpu.r[1] = val[k];
            step(bra(cond[i].op, 1, 10), 0, NULL);
            EQUAL(cpu.pc, G(code + (cond[i].taken[k] ? 11 : 1)));
        }
    for (int i = 0; i < 6; i++)
        for (int k = 0; k < 4; k++) {
            cpu.f[1] = fval[k];
            step(bra(fcond[i].op, 1, 10), 0, NULL);
            EQUAL(cpu.pc, G(code + (fcond[i].taken[k] ? 11 : 1)));
        }
    step(bra(0x34, 26, -3), 0, NULL);                                      /* BSR backwards */
    EQUAL(cpu.pc, G(code - 2)); EQUAL(cpu.r[26], G(code + 1));
    cpu.r[27] = 0x12345677;
    step(0x1au << 26 | 27u << 21 | 27u << 16 | 0x4000, 0, NULL);           /* JSR r27, (r27) */
    EQUAL(cpu.pc, 0x12345674); EQUAL(cpu.r[27], G(code + 1));

    code[0] = bra(0x30, 31, 99);
    cpu.pc = G(code);
    cpu.icount = 0;
    EQUAL(axp_run(&cpu, &range, NULL), AXP_STOP_ADDRESS);
    EQUAL(cpu.pc, G(code + 100)); EQUAL(cpu.icount, 1);
    code[0] = bra(0x30, 31, -1);                                           /* endless loop */
    cpu.pc = G(code);
    range.max_insns = 1000;
    EQUAL(axp_run(&cpu, &range, NULL), AXP_STOP_LIMIT);
    EQUAL(cpu.icount, 1001);

    cpu.teb = 0x7ffde000;
    cpu.r[1] = 5;
    EQUAL(step(0xab, 0, NULL), AXP_STOP_LIMIT); EQUAL(cpu.r[0], 0x7ffde000); EQUAL(cpu.r[1], 5);     /* rdteb */
    EQUAL(step(0x86, 0, NULL), AXP_STOP_LIMIT);                                                      /* imb */
    EQUAL(step(0xaa, 0, &info), AXP_STOP_PAL); EQUAL(info, 0xaa); EQUAL(cpu.pc, G(code + 1));        /* gentrap */
    EQUAL(step(0x04000000, 0, &info), AXP_STOP_ILLEGAL); EQUAL(info, 0x04000000); EQUAL(cpu.pc, G(code));
    for (size_t i = 0; i < sizeof(misc) / 2; i++) EQUAL(step(0x60000000u | misc[i], 0, NULL), AXP_STOP_LIMIT);
    EQUAL(step(0x60001234, 0, NULL), AXP_STOP_ILLEGAL);

    cpu.r[31] = 5;                                                         /* r31 reads as zero whatever is there */
    step(op3(0x10, 0x20, 31, 31, 3), 0, NULL); EQUAL(cpu.r[3], 0);
    step(opl(0x10, 0x20, 31, 9, 31), 0, NULL);
    step(op3(0x10, 0x20, 31, 31, 3), 0, NULL); EQUAL(cpu.r[3], 0);
}

static void test_traps(void)
{
    uint32_t info = 0, imask, fmask;

    axp_init(&cpu, 2, ALL);
    EQUAL(cpu.fpcr, 0x0800000000000000);
    cpu.r[1] = 0x7fffffff;
    EQUAL(step(opl(0x10, 0x40, 1, 1, 3), 0, &info), AXP_STOP_ARITH);       /* ADDL/V */
    EQUAL(cpu.exc_summary, AXP_EXC_IOV); EQUAL(cpu.pc, G(code)); EQUAL(info, code[0]);
    EQUAL(cpu.r[3], 0xffffffff80000000);                                   /* the truncated result is there */
    axp_trap_registers(info, &imask, &fmask); EQUAL(imask, 1u << 3); EQUAL(fmask, 0);
    EQUAL(step(opl(0x10, 0x40, 1, 1, 31), 0, &info), AXP_STOP_ARITH);
    axp_trap_registers(info, &imask, &fmask); EQUAL(imask, 0);

    cpu.f[1] = 0x3ff0000000000000;                                         /* 1.0 / 0.0 */
    EQUAL(step(op3(0x16, 0x0a3, 1, 31, 4), 0, &info), AXP_STOP_ARITH);     /* DIVT */
    EQUAL(cpu.exc_summary, AXP_EXC_DZE); CHECK(axp_nt_trap_wanted(cpu.exc_summary, 0));
    EQUAL(step(op3(0x16, 0x5a3, 1, 31, 4), 0, &info), AXP_STOP_ARITH);     /* DIVT/SU */
    EQUAL(cpu.exc_summary, AXP_EXC_DZE | AXP_EXC_SWC); EQUAL(cpu.f[4], 0x7ff0000000000000);
    CHECK(!axp_nt_trap_wanted(cpu.exc_summary, 0)); CHECK(!axp_nt_trap_wanted(cpu.exc_summary, 0x3a));
    CHECK(axp_nt_trap_wanted(cpu.exc_summary, 4));
    CHECK(axp_nt_trap_wanted(AXP_EXC_SWC | AXP_EXC_IOV, 2));
    CHECK(!axp_nt_trap_wanted(AXP_EXC_SWC | AXP_EXC_IOV, 0x3c));
    axp_trap_registers(info, &imask, &fmask); EQUAL(imask, 0); EQUAL(fmask, 1u << 4);
}

/* ---- load locked / store conditional ----------------------------------------------------------------------- */

static void *flip(void *p) { __atomic_xor_fetch((uint8_t *)p, 1, __ATOMIC_SEQ_CST); return NULL; }

/* LDx_L at loff, a change of one byte by another thread (or none), STx_C at soff. Did it store? */
static int locked_pair(int lsize, int loff, int ssize, int soff, int changed)
{
    static const uint64_t initial[4] = { 0x1111111122222222, 0x3333333344444444, 5, 6 };
    const uint64_t v = 0xaabbccdd99887766;
    uint8_t expect[32];
    uint64_t seen = 0;
    int stored;

    memcpy(data, initial, 32);
    axp_init(&cpu, 2, ALL);
    cpu.r[2] = G(data);
    step(mem(lsize == 8 ? 0x2b : 0x2a, 1, loff, 2), 0, NULL);
    memcpy(&seen, data + loff, (size_t)lsize);
    EQUAL(cpu.r[1], lsize == 8 ? seen : sx(seen));
    if (changed >= 0) {
        pthread_t t;
        if (pthread_create(&t, NULL, flip, data + changed)) exit(2);
        pthread_join(t, NULL);
    }
    memcpy(expect, data, 32);
    cpu.r[1] = v;
    step(mem(ssize == 8 ? 0x2f : 0x2e, 1, soff, 2), 0, NULL);
    CHECK(cpu.r[1] <= 1);
    stored = (int)cpu.r[1];
    if (stored) memcpy(expect + soff, &v, (size_t)ssize);
    CHECK(!memcmp(data, expect, 32));                                      /* exactly that field, or nothing */
    cpu.r[1] = v;
    step(mem(ssize == 8 ? 0x2f : 0x2e, 1, soff, 2), 0, NULL);
    EQUAL(cpu.r[1], 0);                                                    /* a second one always fails */
    CHECK(!memcmp(data, expect, 32));
    return stored;
}

static void test_reservation(void)
{
    for (int ls = 4; ls <= 8; ls += 4)
        for (int lo = 0; lo < 16; lo += ls)
            for (int ss = 4; ss <= 8; ss += 4)
                for (int so = 0; so < 32; so += ss) {
                    int exact = lo == so && ls == ss;
                    EQUAL(locked_pair(ls, lo, ss, so, -1), so < 16);
                    for (int ch = 0; ch < 16; ch += 3)
                        EQUAL(locked_pair(ls, lo, ss, so, ch), exact && (ch < lo || ch >= lo + ls));
                }

    /* A stop for the host in between ends the reservation; single steps, as above, do not */
    axp_init(&cpu, 2, ALL);
    cpu.r[2] = G(data);
    step(mem(0x2b, 1, 0, 2), 0, NULL);
    EQUAL(step(0xaa, 0, NULL), AXP_STOP_PAL);
    step(mem(0x2f, 1, 0, 2), 0, NULL);
    EQUAL(cpu.r[1], 0);
}

#define THREADS 4
#define ROUNDS  50000

static void *adder(void *start)
{
    axp_run_params p = { .stop_lo = 0x1000, .stop_hi = 0x1004 };
    axp_cpu c;

    axp_init(&c, 2, ALL);
    c.pc = G(start);
    c.r[2] = G(data);
    c.r[4] = ROUNDS;
    c.r[26] = 0x1000;
    return axp_run(&c, &p, NULL) == AXP_STOP_ADDRESS ? start : NULL;
}

/* Two counters in one quadword. Half of the threads lock and store A, the others lock A and store A + 4, and the host
 * adds to both with its own atomic instructions. Nothing may get lost. */
static void test_threads(void)
{
    pthread_t t[THREADS];
    uint32_t w[4];

    for (int k = 0; k < 2; k++) {
        uint32_t *c = code + 200 + 20 * k;
        c[0] = mem(0x2a, 1, 0, 2);                                         /* again: ldl_l r1, 0(r2) */
        c[1] = k ? mem(0x28, 3, 4, 2) : op3(0x11, 0x20, 31, 1, 3);         /* r3 = the counter to change */
        c[2] = opl(0x10, 0x00, 3, 1, 3);
        c[3] = mem(0x2e, 3, 4 * k, 2);                                     /* stl_c r3, 0 or 4(r2) */
        c[4] = bra(0x39, 3, -5);                                           /* beq r3, again */
        c[5] = opl(0x10, 0x29, 4, 1, 4);
        c[6] = bra(0x3d, 4, -7);                                           /* bne r4, again */
        c[7] = RET;
    }
    memset(data, 0, 32);
    for (int i = 0; i < THREADS; i++)
        if (pthread_create(&t[i], NULL, adder, code + 200 + 20 * (i & 1))) exit(2);
    for (int i = 0; i < ROUNDS; i++) {
        __atomic_fetch_add((uint32_t *)data, 1, __ATOMIC_SEQ_CST);
        __atomic_fetch_add((uint32_t *)(data + 4), 1, __ATOMIC_SEQ_CST);
    }
    for (int i = 0; i < THREADS; i++) {
        void *ok;
        pthread_join(t[i], &ok);
        CHECK(ok);
    }
    memcpy(w, data, 16);
    EQUAL(w[0], 3 * ROUNDS); EQUAL(w[1], 3 * ROUNDS); EQUAL(w[2], 0);
}

/* ---- disassembler ------------------------------------------------------------------------------------------ */

static void test_disasm(void)
{
    static const struct { uint32_t insn; const char *text; } list[] = {
        { 0x23deffe0, "lda " }, { 0x23deffe0, "(sp)" }, { 0xb75e0000, "stq " }, { 0x6bfa8001, "ret " },
        { 0x63ff0000, "trapb" }, { 0x000000ab, "rdteb" }, { 0x40201401, "addq " }, { 0x04000000, ".long" } };
    char buf[80], tiny[4];
    int bad = 0;

    for (size_t i = 0; i < sizeof(list) / sizeof(list[0]); i++) {
        int n = axp_disasm(buf, sizeof(buf), 0x1000, list[i].insn);
        EQUAL(n, strlen(buf));
        CONTAINS(buf, list[i].text);
        EQUAL(axp_disasm(tiny, sizeof(tiny), 0x1000, list[i].insn), n);
        CHECK(!strncmp(tiny, buf, 3) && !tiny[3]);
    }
    for (int i = 0; i < 300000; i++) {                                     /* anything gives some text */
        int n = axp_disasm(buf, sizeof(buf), next_random(), (uint32_t)next_random());
        bad += n <= 0 || n >= (int)sizeof(buf);
    }
    EQUAL(bad, 0);
}

int main(void)
{
    struct sigaction sa = { .sa_handler = on_fault };

    code = mmap(NULL, 0x4000, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_32BIT, -1, 0);
    data = mmap(NULL, 0x4000, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_32BIT, -1, 0);
    if (code == MAP_FAILED || data == MAP_FAILED || mprotect(data + 0x2000, 0x2000, PROT_NONE)) return 2;
    code += 16;                                                            /* room for a backward branch */
    sigaction(SIGSEGV, &sa, NULL);
    sigaction(SIGBUS, &sa, NULL);

    test_operates();
    test_extensions();
    test_memory();
    test_address_limit();
    test_faults();
    test_control();
    test_traps();
    test_reservation();
    test_threads();
    test_disasm();
    return check_result();
}
