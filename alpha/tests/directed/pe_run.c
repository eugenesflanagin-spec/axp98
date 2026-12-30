/* axp98 - runs the free test programs of tests/programs with the engine's own PE loader
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 *
 * pe_run [--cpu ev4|ev56|ev6] [--relocate] FILE.exe
 * The exit code is that of the program, or 100 and up for an error of ours. The default processor is ev56.
 * It provides GetStdHandle, WriteFile, ExitProcess and qsort. qsort calls back into the guest.
 */
#include "axp.h"
#include "peload.h"
#include <setjmp.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

#define THUNKS 0x7F000000u                      /* never mapped: calls into it stop the engine */
#define BACK   (THUNKS + 0x800)

static const char *const names[] = { "GetStdHandle", "WriteFile", "ExitProcess", "qsort" };
enum { NAMES = sizeof names / sizeof names[0] };
static const axp_run_params params = { .stop_lo = THUNKS, .stop_hi = THUNKS + 0x1000 };
static axp_cpu cpu;

static void fail(const char *what, unsigned long long v)
{
    fprintf(stderr, "pe_run: %s (%#llx)\n", what, v);
    exit(100);
}

static uint32_t resolve(void *user, const axp_pe_import *imp)
{
    (void)user;
    for (uint32_t i = 0; i < NAMES; i++)
        if (imp->name && !strcmp(imp->name, names[i])) return THUNKS + 8 * i;
    return 0;
}

static void run(uint32_t back);

static int compare(const void *a, const void *b)            /* called by the host's qsort */
{
    static int32_t *pair;
    axp_cpu saved = cpu;

    if (!pair) pair = mmap((void *)0x7E000000, 0x1000, PROT_READ | PROT_WRITE,
                           MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE, -1, 0);
    if (pair != (void *)0x7E000000) fail("no memory for the callback", 0);
    memcpy(&pair[0], a, 4);
    memcpy(&pair[1], b, 4);
    cpu.pc = cpu.r[AXP_A0 + 3];
    cpu.r[AXP_A0] = 0x7E000000;
    cpu.r[AXP_A0 + 1] = 0x7E000004;
    cpu.r[AXP_RA] = BACK + 4;
    run(BACK + 4);
    int result = (int)cpu.r[AXP_V0];
    if (cpu.r[AXP_SP] != saved.r[AXP_SP]) fail("the callback changed sp", cpu.r[AXP_SP]);
    cpu = saved;
    return result;
}

static void host_call(unsigned n)
{
    uint64_t *a = &cpu.r[AXP_A0], result = 0;

    switch (n) {
    case 0: result = a[0] == (uint64_t)-11 ? 0x44 : (uint64_t)-1; break;
    case 1: {
        ssize_t written = a[0] == 0x44 ? write(1, (void *)a[1], (uint32_t)a[2]) : -1;
        *(uint32_t *)a[3] = written < 0 ? 0 : (uint32_t)written;
        result = written >= 0;
        break;
    }
    case 2: exit((int)a[0] & 0x7f);
    case 3: qsort((void *)a[0], (uint32_t)a[1], (uint32_t)a[2], compare); break;
    }
    for (int i = 1; i <= 28; i++)                           /* a call may destroy these */
        if (i < 9 || (i > 15 && i != AXP_RA)) cpu.r[i] = 0xDEADDEAD;
    cpu.r[AXP_V0] = result;
    cpu.pc = cpu.r[AXP_RA];
}

static void run(uint32_t back)
{
    uint32_t info = 0;
    for (;;) {
        axp_stop why = axp_run(&cpu, &params, &info);
        if (why == AXP_STOP_ARITH && !axp_nt_trap_wanted(cpu.exc_summary, 0)) {
            cpu.pc += 4;                                    /* like NT when the program has masked all exceptions */
            continue;
        }
        if (why != AXP_STOP_ADDRESS) {
            fprintf(stderr, "pe_run: stop %d at %#llx, instruction or code %08x, exc_summary %#x\n", why,
                    (unsigned long long)cpu.pc, info, cpu.exc_summary);
            exit(100);
        }
        if (cpu.pc == back) return;
        if ((cpu.pc - THUNKS) / 8 >= NAMES) fail("jump to a strange address", cpu.pc);
        host_call((unsigned)(cpu.pc - THUNKS) / 8);
    }
}

int main(int argc, char **argv)
{
    int relocate = 0;
    uint32_t implver = 1, features = AXP_FEAT_BWX;
    static unsigned char file[1 << 20];
    char err[AXP_PE_ERR_SIZE] = "";

    for (int i = 1; i < argc - 1; i++) {
        if (!strcmp(argv[i], "--relocate")) relocate = 1;
        else if (!strcmp(argv[i], "--cpu") && i + 1 < argc - 1) {
            const char *name = argv[++i];
            if (!strcmp(name, "ev4")) implver = 0, features = 0;
            else if (!strcmp(name, "ev6")) implver = 2, features = AXP_FEAT_BWX | AXP_FEAT_FIX | AXP_FEAT_CIX;
            else if (strcmp(name, "ev56")) fail("unknown processor", 0);
        } else fail("unknown option", 0);
    }
    FILE *f = argc > 1 ? fopen(argv[argc - 1], "rb") : NULL;

    if (!f) fail("cannot open the file", 0);
    size_t size = fread(file, 1, sizeof file, f);
    fclose(f);
    axp_pe *pe = axp_pe_load(file, size, NULL, relocate ? AXP_PE_FORCE_RELOCATE : 0, err, sizeof err);
    if (!pe || !axp_pe_bind(pe, resolve, NULL, err, sizeof err) || !axp_pe_protect(pe, err, sizeof err)) {
        fprintf(stderr, "pe_run: %s\n", err);
        return 101;
    }
    if (relocate == (pe->base == pe->preferred_base)) fail("unexpected base address", pe->base);
    if (!axp_pe_find_function(pe, pe->entry)) fail("no .pdata entry for the entry point", pe->entry);
    char *stack = mmap((void *)0x7D000000, 0x10000, PROT_READ | PROT_WRITE,
                       MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE, -1, 0);
    if (stack != (void *)0x7D000000) fail("no memory for the stack", 0);
    axp_init(&cpu, implver, features);
    cpu.r[AXP_SP] = 0x7D010000;
    cpu.r[AXP_RA] = BACK;
    cpu.pc = pe->entry;
    run(BACK);
    return 102;                                             /* the test programs end with ExitProcess */
}
