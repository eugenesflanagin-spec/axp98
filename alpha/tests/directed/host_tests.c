/* axp98 - tests of the engine interface that need a host program: threads, host calls, limits, faults
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 *
 * host_tests [ROUNDS]      rounds for the thread tests, in thousands
 */
#define _GNU_SOURCE
#include "axp.h"
#include "guest_code.h"
#include <pthread.h>
#include <setjmp.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>

#define DATA   0x21000000ull
#define STACK  0x22000000ull          /* 64 KB for each guest thread */
#define PAGE   0x23000000ull          /* protected on purpose */
#define RETURN (HOST + 0x100)
#define ALL    (AXP_FEAT_BWX | AXP_FEAT_FIX | AXP_FEAT_CIX | AXP_FEAT_MVI)

static int checks, failures;

static void check(int ok, const char *what, unsigned long long got, unsigned long long want)
{
    checks++;
    if (ok) return;
    failures++;
    printf("FAILED: %s: got %#llx, expected %#llx\n", what, got, want);
}
#define EQUAL(what, got, want) do { unsigned long long g_ = (unsigned long long)(got), w_ = (unsigned long long)(want); \
                                    check(g_ == w_, what, g_, w_); } while (0)

static void *map(uint64_t at, size_t size)
{
    void *p = mmap((void *)at, size, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE, -1, 0);
    if (p != (void *)at) {
        perror("mmap");
        exit(2);
    }
    return p;
}

static const axp_run_params normal = { .stop_lo = HOST, .stop_hi = HOST + 0x1000 };

static void start(axp_cpu *cpu, int thread, uint64_t pc)
{
    axp_init(cpu, 2, ALL);
    for (int i = 0; i < 31; i++) cpu->r[i] = 0xDEAD000000000000ull + (unsigned)i;
    cpu->r[AXP_SP] = STACK + 0x10000 * (uint64_t)(thread + 1);
    cpu->r[AXP_RA] = RETURN;
    cpu->pc = pc;
}

/* ---- threads -------------------------------------------------------------------------------------------- */

typedef struct job { pthread_t t; int id; uint64_t pc, a0, a1, a2; int native; axp_stop why; uint64_t end; } job;
static pthread_barrier_t gate;

static void *run_job(void *arg)
{
    job *j = arg;
    pthread_barrier_wait(&gate);
    if (j->native) {
        for (uint64_t i = 0; i < j->a1; i++) {
            if (j->native == 8) __atomic_fetch_add((uint64_t *)j->a0, 1, __ATOMIC_SEQ_CST);
            else                __atomic_fetch_add((uint32_t *)j->a0, 1, __ATOMIC_SEQ_CST);
        }
        j->why = AXP_STOP_ADDRESS;
        j->end = RETURN;
        return NULL;
    }
    axp_cpu cpu;
    start(&cpu, j->id, j->pc);
    cpu.r[AXP_A0] = j->a0;
    cpu.r[AXP_A0 + 1] = j->a1;
    cpu.r[AXP_A0 + 2] = j->a2;
    j->why = axp_run(&cpu, &normal, NULL);
    j->end = cpu.pc;
    return NULL;
}

static void run_jobs(job *j, int n)
{
    pthread_barrier_init(&gate, NULL, (unsigned)n);
    for (int i = 0; i < n; i++) {
        j[i].id = i;
        if (pthread_create(&j[i].t, NULL, run_job, &j[i])) exit(2);
    }
    for (int i = 0; i < n; i++) {
        pthread_join(j[i].t, NULL);
        EQUAL("thread stops at its return address", j[i].why, AXP_STOP_ADDRESS);
        EQUAL("thread return address", j[i].end, RETURN);
    }
    pthread_barrier_destroy(&gate);
}

static void test_threads(uint64_t n)
{
    volatile uint64_t *d = (volatile uint64_t *)DATA;

    d[0] = 0;
    run_jobs((job[2]){ { .pc = G_add_quad, .a0 = DATA, .a1 = n }, { .pc = G_add_quad, .a0 = DATA, .a1 = n } }, 2);
    EQUAL("two threads add to one quadword", d[0], 2 * n);

    d[0] = 0;
    run_jobs((job[2]){ { .pc = G_add_long, .a0 = DATA, .a1 = n }, { .pc = G_add_long, .a0 = DATA + 4, .a1 = n } }, 2);
    EQUAL("two threads add to neighbouring longwords", d[0], n << 32 | n);

    d[0] = 0;
    run_jobs((job[2]){ { .pc = G_add_quad, .a0 = DATA, .a1 = n }, { .native = 8, .a0 = DATA, .a1 = n } }, 2);
    EQUAL("guest thread and host atomic add, quadword", d[0], 2 * n);

    d[0] = 0;
    run_jobs((job[2]){ { .pc = G_add_long, .a0 = DATA + 4, .a1 = n }, { .native = 4, .a0 = DATA + 4, .a1 = n } }, 2);
    EQUAL("guest thread and host atomic add, longword", d[0], (2 * n) << 32);

    d[0] = 0;
    run_jobs((job[2]){ { .pc = G_add_byte, .a0 = DATA + 1, .a1 = n }, { .pc = G_add_byte, .a0 = DATA + 6, .a1 = n } }, 2);
    EQUAL("two threads add to two bytes of a quadword", d[0], (n & 255) << 8 | (n & 255) << 48);

    d[0] = d[8] = 0;
    run_jobs((job[2]){ { .pc = G_with_lock, .a0 = DATA, .a1 = DATA + 64, .a2 = n },
                       { .pc = G_with_lock, .a0 = DATA, .a1 = DATA + 64, .a2 = n } }, 2);
    EQUAL("counter behind a guest spin lock", d[8], 2 * n);
}

/* Store, MB, load in two threads: at least one of them must see the other's store */
static struct { pthread_barrier_t b; uint64_t seen[2]; uint64_t rounds; } lit;

static void *litmus(void *arg)
{
    int me = arg != NULL;
    axp_cpu cpu;

    axp_init(&cpu, 2, ALL);
    for (uint64_t i = 1; i <= lit.rounds; i++) {
        start(&cpu, me, G_store_load);
        cpu.r[AXP_A0] = DATA + 0x100 + 0x80 * (uint64_t)me;
        cpu.r[AXP_A0 + 1] = DATA + 0x100 + 0x80 * (uint64_t)!me;
        cpu.r[AXP_A0 + 2] = i;
        pthread_barrier_wait(&lit.b);
        axp_run(&cpu, &normal, NULL);
        lit.seen[me] = cpu.r[AXP_V0];
        pthread_barrier_wait(&lit.b);
        if (!me && lit.seen[0] != i && lit.seen[1] != i) {
            check(0, "store, mb, load: both threads missed the other store in round", i, 0);
            lit.rounds = i;             /* the other thread waits at the barrier before it reads this */
        }
        pthread_barrier_wait(&lit.b);
    }
    return NULL;
}

static void test_litmus(uint64_t n)
{
    pthread_t t;
    lit.rounds = n;
    pthread_barrier_init(&lit.b, NULL, 2);
    if (pthread_create(&t, NULL, litmus, &lit)) exit(2);
    litmus(NULL);
    pthread_join(t, NULL);
    checks++;
}

/* ---- host calls and callbacks --------------------------------------------------------------------------- */

static int depth, deepest, host_calls;

/* Runs guest code until it returns to 'back'. A call to HOST re-enters axp_run for fib(a0), as a callback does. */
static void guest(axp_cpu *cpu, uint64_t back)
{
    uint32_t info;

    if (++depth > deepest) deepest = depth;
    for (;;) {
        axp_stop why = axp_run(cpu, &normal, &info);
        if (why != AXP_STOP_ADDRESS) {
            check(0, "stop inside a host call", why, AXP_STOP_ADDRESS);
            exit(1);
        }
        if (cpu->pc == back) break;
        host_calls++;
        axp_cpu saved = *cpu;
        if (cpu->pc == HOST) {
            for (int i = 1; i < 9; i++) cpu->r[i] = 0xBAD;        /* the callback starts with rubbish */
            cpu->r[AXP_RA] = RETURN + 4 * (uint64_t)depth;
            cpu->pc = G_fib;
            guest(cpu, RETURN + 4 * (uint64_t)depth);
            EQUAL("callback keeps sp", cpu->r[AXP_SP], saved.r[AXP_SP]);
            for (int i = 9; i < 15; i++) EQUAL("callback keeps s0-s5", cpu->r[i], saved.r[i]);
        }
        cpu->pc = saved.r[AXP_RA];
        cpu->r[AXP_RA] = 0xBAD;
    }
    depth--;
}

static void test_reentry(void)
{
    axp_cpu cpu;
    start(&cpu, 0, G_fib);
    cpu.r[AXP_A0] = 12;
    guest(&cpu, RETURN);
    EQUAL("fib(12) through nested axp_run", cpu.r[AXP_V0], 144);
    EQUAL("fib(12) nesting", deepest, 12);
    EQUAL("fib(12) host calls", host_calls, 464);
    EQUAL("fib(12) stack pointer", cpu.r[AXP_SP], STACK + 0x10000);

    volatile uint64_t *d = (volatile uint64_t *)DATA;
    d[0] = 5;
    start(&cpu, 0, G_lock_over_call);
    cpu.r[AXP_A0] = DATA;
    guest(&cpu, RETURN);
    EQUAL("stq_c after a host call fails", cpu.r[AXP_V0], 0);
    EQUAL("stq_c after a host call stores nothing", d[0], 5);
}

/* ---- the reservation, seen by a host that looks in between ------------------------------------------------- */

static void test_pairs(void)
{
    /* load and store offset in the block, offset of the quadword that the host changes (-1: none), expected result */
    static const struct { uint64_t pc; int load, store, change, ok; } t[] = {
        { G_pair_qq, 0, 0, -1, 1 }, { G_pair_qq, 0, 0, 0, 0 }, { G_pair_qq, 8, 8, 8, 0 },
        { G_pair_qq, 0, 8, -1, 1 }, { G_pair_qq, 0, 8, 8, 0 }, { G_pair_qq, 0, 8, 0, 0 }, { G_pair_qq, 8, 0, -1, 1 },
        { G_pair_qq, 8, 16, -1, 0 }, { G_pair_qq, 16, 8, -1, 0 },
        { G_pair_ll, 4, 4, -1, 1 }, { G_pair_ll, 4, 4, 0, 0 }, { G_pair_ll, 0, 4, -1, 1 }, { G_pair_ll, 4, 8, -1, 1 },
        { G_pair_ll, 12, 0, -1, 1 }, { G_pair_ll, 12, 0, 0, 0 }, { G_pair_ll, 12, 16, -1, 0 },
        { G_pair_ql, 0, 4, -1, 1 }, { G_pair_ql, 0, 12, -1, 1 }, { G_pair_ql, 0, 12, 8, 0 },
    };
    uint64_t *d = (uint64_t *)(DATA + 0x400);
    axp_run_params one = normal;

    one.max_insns = 1;
    for (size_t i = 0; i < sizeof t / sizeof t[0]; i++) {
        uint64_t want[4];
        axp_cpu cpu;
        for (int k = 0; k < 4; k++) d[k] = 0x8000000180000001ull * (unsigned)(k + 1);
        start(&cpu, 0, t[i].pc);
        cpu.r[AXP_A0] = DATA + 0x400 + (unsigned)t[i].load;
        cpu.r[AXP_A0 + 1] = DATA + 0x400 + (unsigned)t[i].store;
        cpu.r[2] = 0x1122334455667788;
        EQUAL("pair: limit after the load", axp_run(&cpu, &one, NULL), AXP_STOP_LIMIT);
        if (t[i].change >= 0) __atomic_fetch_xor(&d[t[i].change / 8], 0x100000001ull, __ATOMIC_SEQ_CST);
        memcpy(want, d, sizeof want);
        if (t[i].ok) memcpy((char *)want + t[i].store, &cpu.r[2], t[i].pc == G_pair_qq ? 8 : 4);
        EQUAL("pair: end", axp_run(&cpu, &normal, NULL), AXP_STOP_ADDRESS);
        EQUAL("pair: result of STx_C, test", cpu.r[2] << 32 | i, (uint64_t)t[i].ok << 32 | i);
        check(!memcmp(d, want, sizeof want), "pair: memory", i, i);
    }
}

/* ---- alignment and trap helpers -------------------------------------------------------------------------- */

static void test_alignment(void)
{
    axp_run_params strict = normal;
    axp_cpu cpu;
    uint32_t info;

    strict.flags = AXP_RUN_ALIGN_TRAPS;
    for (uint64_t pc = G_misaligned; pc < G_misaligned_end; pc += 4) {
        int locked = pc >= G_misaligned_end - 16;
        memset((void *)(DATA + 0x400), 0x11, 32);
        for (int mode = 0; mode < 2; mode++) {
            start(&cpu, 0, pc);
            cpu.r[AXP_A0] = DATA + 0x401;
            axp_cpu before = cpu;
            axp_run_params p = mode ? strict : normal;
            p.max_insns = 1;
            axp_stop why = axp_run(&cpu, &p, &info);
            if (!mode && !locked) {
                EQUAL("misaligned access is completed", why, AXP_STOP_LIMIT);
                continue;
            }
            EQUAL("misaligned access stops", why, AXP_STOP_UNALIGNED);
            EQUAL("misaligned: pc", cpu.pc, pc);
            EQUAL("misaligned: instruction", info, *(uint32_t *)pc);
            check(!memcmp(cpu.r, before.r, sizeof cpu.r) && !memcmp(cpu.f, before.f, sizeof cpu.f) &&
                  cpu.icount == before.icount, "misaligned: registers unchanged", pc, pc);
        }
    }
    start(&cpu, 0, G_misaligned_end);
    cpu.r[AXP_A0] = DATA + 0x401;
    EQUAL("byte, LDQ_U and r31 accesses are never misaligned", axp_run(&cpu, &strict, &info), AXP_STOP_ADDRESS);
}

static void test_traps(void)
{
    axp_cpu cpu;
    uint32_t info = 0, ints, fps;

    start(&cpu, 0, G_fp_trap);                    /* overflow of S_floating with /SU and no disable bits */
    cpu.f[1] = cpu.f[2] = 0x47EFFFFFE0000000ull;
    cpu.r[AXP_A0] = 1ull << 63;
    EQUAL("FP overflow stops", axp_run(&cpu, &normal, &info), AXP_STOP_ARITH);
    EQUAL("FP overflow: pc", cpu.pc, G_fp_trap);
    EQUAL("FP overflow: instruction", info, *(uint32_t *)G_fp_trap);
    EQUAL("FP overflow: result is written", cpu.f[3], 0x7FF0000000000000ull);
    EQUAL("FP overflow: summary", cpu.exc_summary & (AXP_EXC_SWC | AXP_EXC_OVF), AXP_EXC_SWC | AXP_EXC_OVF);
    axp_trap_registers(info, &ints, &fps);
    EQUAL("FP overflow: register masks", (uint64_t)fps << 32 | ints, 1ull << 35);
    cpu.pc += 4;
    EQUAL("integer overflow stops", axp_run(&cpu, &normal, &info), AXP_STOP_ARITH);
    EQUAL("integer overflow: summary", cpu.exc_summary, AXP_EXC_IOV);
    EQUAL("integer overflow: result is written", cpu.r[AXP_V0], 0);
    axp_trap_registers(info, &ints, &fps);
    EQUAL("integer overflow: register masks", (uint64_t)fps << 32 | ints, 1);
    cpu.pc += 4;
    EQUAL("continue after both traps", axp_run(&cpu, &normal, &info), AXP_STOP_ADDRESS);

    EQUAL("trap without /S is always wanted", axp_nt_trap_wanted(AXP_EXC_OVF, 0), 1);
    EQUAL("masked /S trap", axp_nt_trap_wanted(AXP_EXC_SWC | AXP_EXC_OVF, 0x3E & ~AXP_EXC_OVF), 0);
    EQUAL("enabled /S trap", axp_nt_trap_wanted(AXP_EXC_SWC | AXP_EXC_OVF, AXP_EXC_OVF), 1);
    /* integer overflow by CVTTQ/SV has no enable bit of its own: that of INV decides */
    EQUAL("integer overflow, INV enabled", axp_nt_trap_wanted(AXP_EXC_SWC | AXP_EXC_IOV, AXP_EXC_INV), 1);
    EQUAL("integer overflow, INV masked", axp_nt_trap_wanted(AXP_EXC_SWC | AXP_EXC_IOV, 0x3E & ~AXP_EXC_INV), 0);
}

/* ---- stops ---------------------------------------------------------------------------------------------- */

static void test_stops(void)
{
    volatile uint64_t *d = (volatile uint64_t *)DATA;
    axp_cpu cpu;
    uint32_t info = 0;

    start(&cpu, 0, HOST + 0xFFC);
    EQUAL("start inside the stop range", axp_run(&cpu, &normal, &info), AXP_STOP_ADDRESS);
    EQUAL("nothing was executed", cpu.icount, 0);
    EQUAL("pc unchanged", cpu.pc, HOST + 0xFFC);

    start(&cpu, 0, G_teb);
    cpu.teb = 0x7FFDE000;
    EQUAL("rdteb", axp_run(&cpu, &normal, NULL), AXP_STOP_ADDRESS);
    EQUAL("rdteb value", cpu.r[AXP_V0], 0x7FFDE000);
    EQUAL("rdteb icount", cpu.icount, 3);

    start(&cpu, 0, G_pal);
    EQUAL("gentrap stops", axp_run(&cpu, &normal, &info), AXP_STOP_PAL);
    EQUAL("gentrap code", info, 0xAA);
    EQUAL("gentrap pc is the next instruction", cpu.pc, G_pal + 8);
    EQUAL("continue after gentrap", axp_run(&cpu, &normal, &info), AXP_STOP_ADDRESS);
    EQUAL("continued", cpu.r[AXP_V0], 5);

    start(&cpu, 0, G_illegal);
    EQUAL("illegal instruction stops", axp_run(&cpu, &normal, &info), AXP_STOP_ILLEGAL);
    EQUAL("illegal instruction word", info, 0x04000000);
    EQUAL("illegal instruction pc", cpu.pc, G_illegal + 4);

    start(&cpu, 0, G_trap);
    cpu.r[AXP_A0] = 1ull << 62;
    EQUAL("overflow stops", axp_run(&cpu, &normal, &info), AXP_STOP_ARITH);
    EQUAL("overflow summary", cpu.exc_summary, 0x40);
    EQUAL("overflow pc", cpu.pc, G_trap + 4);

    /* the budget: exact count, and running in small pieces gives the same end state */
    for (int i = 0; i < 100; i++) d[i] = (uint64_t)i * i;
    axp_cpu whole, parts;
    start(&whole, 0, G_sum);
    whole.r[AXP_A0] = DATA;
    whole.r[AXP_A0 + 1] = 100;
    parts = whole;
    EQUAL("sum", axp_run(&whole, &normal, NULL), AXP_STOP_ADDRESS);
    EQUAL("sum value", whole.r[AXP_V0], 328350);
    EQUAL("sum icount", whole.icount, 502);
    for (uint64_t piece = 1; piece < 9; piece++) {
        axp_cpu c = parts;
        axp_run_params p = normal;
        uint64_t runs = 0;
        p.max_insns = piece;
        while (axp_run(&c, &p, NULL) == AXP_STOP_LIMIT) {
            runs++;
            if (c.icount != runs * piece) break;
        }
        EQUAL("pieces: number of limits", runs, (whole.icount - 1) / piece);
        check(!memcmp(c.r, whole.r, sizeof c.r) && c.pc == whole.pc && c.icount == whole.icount,
              "pieces: same end state", piece, piece);
    }
    start(&cpu, 0, G_endless);
    cpu.r[AXP_V0] = 0;
    axp_run_params only_limit = { .max_insns = 1000001 };
    EQUAL("limit without a stop range", axp_run(&cpu, &only_limit, NULL), AXP_STOP_LIMIT);
    EQUAL("limit value", cpu.r[AXP_V0], 500001);

    /* changed code */
    start(&cpu, 0, G_patched);
    axp_run(&cpu, &normal, NULL);
    EQUAL("before the patch", cpu.r[AXP_V0], 1);
    *(uint32_t *)G_patched = 0x47E05400;                  /* mov 2, v0 */
    axp_flush(&cpu, G_patched, 4);
    cpu.pc = G_patched;
    axp_run(&cpu, &normal, NULL);
    EQUAL("after the patch", cpu.r[AXP_V0], 2);
}

/* ---- faults --------------------------------------------------------------------------------------------- */

static sigjmp_buf fault;

static void on_fault(int sig, siginfo_t *si, void *context)
{
    (void)context;
    siglongjmp(fault, sig == SIGSEGV && ((uint64_t)si->si_addr & ~0xFFFull) == PAGE ? 1 : 2);
}

static void test_fault(void)
{
    struct sigaction sa = { .sa_sigaction = on_fault, .sa_flags = SA_SIGINFO | SA_NODEFER }, old;
    static axp_cpu cpu, before;
    static volatile int faults;

    sigaction(SIGSEGV, &sa, &old);
    uint64_t *last = (uint64_t *)(PAGE - 0x1000);
    for (int i = 0; i < 1024; i++) last[i] = 1;
    mprotect((void *)PAGE, 0x1000, PROT_NONE);
    start(&cpu, 0, G_sum);
    cpu.r[AXP_A0] = PAGE - 0x1000;
    cpu.r[AXP_A0 + 1] = 1024;
    before = cpu;
    int why = sigsetjmp(fault, 0);
    if (why) {
        faults++;
        EQUAL("host fault address", why, 1);
        EQUAL("fault pc", cpu.pc, G_sum_loop);
        EQUAL("fault: partial sum", cpu.r[AXP_V0], 512);
        EQUAL("fault: target register unchanged", cpu.r[1], 1);
        EQUAL("fault: icount", cpu.icount, 1 + 512 * 5);
        EQUAL("fault: other registers unchanged", cpu.r[9], before.r[9]);
        if (faults > 1) goto out;
        mprotect((void *)PAGE, 0x1000, PROT_READ | PROT_WRITE);
    }
    EQUAL("continue after a repaired fault", axp_run(&cpu, &normal, NULL), AXP_STOP_ADDRESS);
    EQUAL("sum after a repaired fault", cpu.r[AXP_V0], 1024);
    EQUAL("exactly one fault", faults, 1);
out:
    sigaction(SIGSEGV, &old, NULL);
}

int main(int argc, char **argv)
{
    uint64_t rounds = (argc > 1 ? strtoull(argv[1], NULL, 0) : 300) * 1000;

    memcpy(map(GUEST_CODE, 0x10000), guest_code, sizeof guest_code);
    map(DATA, 0x10000);
    map(STACK, 0x40000);
    map(PAGE - 0x1000, 0x2000);
    test_stops();
    test_pairs();
    test_alignment();
    test_traps();
    test_reentry();
    test_fault();
    test_threads(rounds);
    test_litmus(rounds / 10);
    printf("host tests: %d checks, %d failed\n", checks, failures);
    return failures != 0;
}
