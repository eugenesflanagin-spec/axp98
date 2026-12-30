/* axp98 - runs a table of test cases in the axp98 engine; the counterpart of runner.s
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 *
 * caserun FILE.blob IMPLVER FEATURES > results
 * caserun --disasm < words > text       one line for each 32-bit word, pc = 0x1000
 * The blob format is described in axpimage.py. The block at INFO tells where the cases are; engines.py writes it.
 */
#define _GNU_SOURCE
#include "axp.h"
#include <setjmp.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>

#define INFO 0x10FF0000ul
enum { R_ILL = 4, R_END = 5, R_ARITH = 8, R_BUS = 10, R_SEGV = 11, R_LIMIT = 100, R_ODD = 101 };

static sigjmp_buf fault;

static void on_fault(int sig)
{
    siglongjmp(fault, sig == SIGBUS ? R_BUS : R_SEGV);
}

static void die(const char *what)
{
    perror(what);
    exit(2);
}

static void load_blob(const char *path)
{
    FILE *f = fopen(path, "rb");
    char magic[8];
    uint32_t count[2];
    uint64_t entry, s[5];

    if (!f) die(path);
    if (fread(magic, 8, 1, f) != 1 || memcmp(magic, "AXPBLOB1", 8) || fread(count, 8, 1, f) != 1 ||
        fread(&entry, 8, 1, f) != 1) die("blob header");
    for (uint32_t i = 0; i < count[0]; i++) {
        if (fseek(f, (long)(24 + 40 * i), SEEK_SET) || fread(s, sizeof s, 1, f) != 1) die("segment");
        uint64_t lo = s[0] & ~0xffful, hi = (s[0] + s[1] + 0xfff) & ~0xffful;
        void *p = mmap((void *)lo, hi - lo, PROT_READ | PROT_WRITE,
                       MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE, -1, 0);
        if (p != (void *)lo) die("mmap");
        if (fseek(f, (long)s[3], SEEK_SET) || (s[2] && fread((void *)s[0], s[2], 1, f) != 1)) die("segment data");
        if (mprotect(p, hi - lo, (s[4] & 4 ? PROT_READ : 0) | (s[4] & 2 ? PROT_WRITE : 0))) die("mprotect");
    }
    fclose(f);
}

__attribute__((weak)) int axp_disasm(char *buf, size_t size, uint64_t pc, uint32_t insn);

static int disassemble(void)
{
    uint32_t word;
    char text[128];

    if (!axp_disasm) return 3;
    while (fread(&word, 4, 1, stdin) == 1) {
        axp_disasm(text, sizeof text, 0x1000, word);
        puts(text);
    }
    return 0;
}

int main(int argc, char **argv)
{
    if (argc == 2 && !strcmp(argv[1], "--disasm")) return disassemble();
    if (argc != 4) {
        fprintf(stderr, "usage: caserun FILE.blob IMPLVER FEATURES\n");
        return 2;
    }
    load_blob(argv[1]);
    struct sigaction sa = { .sa_handler = on_fault, .sa_flags = SA_NODEFER };
    sigaction(SIGSEGV, &sa, NULL);
    sigaction(SIGBUS, &sa, NULL);

    const uint64_t *info = (const uint64_t *)INFO;
    uint64_t count = info[0];
    static axp_cpu cpu;                           /* static: its contents must survive siglongjmp */
    static volatile uint64_t n;
    for (n = 0; n < count; n++) {
        const uint64_t *in = (const uint64_t *)(info[2] + n * info[3]);
        uint64_t *out = (uint64_t *)(info[4] + n * info[5]);
        axp_run_params params = { .max_insns = 100000 };
        uint32_t code = 0;
        uint64_t result;

        axp_init(&cpu, (uint32_t)atoi(argv[2]), (uint32_t)atoi(argv[3]));
        memcpy(cpu.r, in, 30 * 8);                /* the stub loads r30 */
        cpu.r[30] = in[63];
        memcpy(cpu.f, in + 32, 31 * 8);
        cpu.fpcr = in[31];
        cpu.pc = in[63];
        int sig = sigsetjmp(fault, 0);
        if (sig) result = (uint64_t)sig;
        else switch (axp_run(&cpu, &params, &code)) {
            case AXP_STOP_PAL:     result = code == 0x80 ? R_END : R_ODD; break;
            case AXP_STOP_ILLEGAL: result = R_ILL; break;
            case AXP_STOP_ARITH:   result = R_ARITH; break;
            case AXP_STOP_LIMIT:   result = R_LIMIT; break;
            case AXP_STOP_UNALIGNED: result = R_BUS; break;
            default:               result = R_ODD; break;
        }
        memcpy(out, cpu.r, 31 * 8);
        out[31] = cpu.fpcr;
        memcpy(out + 32, cpu.f, 31 * 8);
        out[63] = cpu.r[31] | cpu.f[31];
        out[64] = result;
        out[65] = cpu.pc;
        out[66] = cpu.exc_summary;
        out[67] = cpu.icount;
    }
    if (count && (fwrite((void *)info[4], info[5], count, stdout) != count ||
                  fwrite((void *)info[6], info[7], count, stdout) != count || fflush(stdout))) die("write");
    return 0;
}
