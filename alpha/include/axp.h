/* axp98 - Alpha user-mode CPU engine, public interface
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 *
 * Runs Alpha user-mode code inside the host process. Guest addresses are host addresses: the caller maps
 * guest memory below 2 GB. The engine keeps no global mutable state; one axp_cpu belongs to one thread, and
 * axp_run() may be entered again for the same axp_cpu from inside a host call (callbacks).
 */
#ifndef AXP_H
#define AXP_H
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Integer registers with a fixed role on Windows NT for Alpha */
enum { AXP_V0 = 0, AXP_FP = 15, AXP_A0 = 16, AXP_A5 = 21, AXP_RA = 26, AXP_T12 = 27,
       AXP_AT = 28, AXP_GP = 29, AXP_SP = 30, AXP_ZERO = 31 };

enum { /* optional instruction groups, same bits as AMASK/IMPLVER use */
    AXP_FEAT_BWX = 1u << 0, AXP_FEAT_FIX = 1u << 1, AXP_FEAT_CIX = 1u << 2, AXP_FEAT_MVI = 1u << 8 };

typedef struct axp_cpu {
    uint64_t r[32];          /* r[31] always reads as zero */
    uint64_t f[32];          /* raw register format (T/Q image); f[31] always reads as zero */
    uint64_t pc;             /* address of the next instruction */
    uint64_t fpcr;           /* architectural FPCR layout */
    uint64_t teb;            /* value returned by CALL_PAL rdteb */
    uint64_t lock_addr;      /* LDx_L reservation: aligned address, or 1 when there is none */
    uint64_t lock_value;     /* memory contents seen by LDx_L */
    uint32_t lock_size;      /* 4 or 8 */
    uint32_t features;       /* AXP_FEAT_* made visible through AMASK */
    uint32_t implver;        /* 0 = EV4, 1 = EV5, 2 = EV6 */
    uint32_t exc_summary;    /* arithmetic trap summary for AXP_STOP_ARITH */
    uint64_t icount;         /* instructions executed */
    void    *user;           /* belongs to the embedder */
} axp_cpu;

typedef enum axp_stop {
    AXP_STOP_ADDRESS = 1,    /* pc reached an address inside the stop range; nothing there was executed */
    AXP_STOP_PAL,            /* CALL_PAL the engine does not handle; info = function code, pc = next instruction */
    AXP_STOP_ILLEGAL,        /* unknown or disabled instruction; info = instruction, pc = that instruction */
    AXP_STOP_ARITH,          /* arithmetic trap; exc_summary is set, pc = that instruction */
    AXP_STOP_LIMIT           /* the instruction budget was used up */
} axp_stop;

typedef struct axp_run_params {
    uint64_t stop_lo, stop_hi;   /* stop when stop_lo <= pc < stop_hi (thunk and return addresses) */
    uint64_t max_insns;          /* 0 = no limit */
} axp_run_params;

/* Zero the state and set FPCR, features and the lock flag to sane values. */
void axp_init(axp_cpu *cpu, uint32_t implver, uint32_t features);

/* Run from cpu->pc until something stops it. CALL_PAL imb and rdteb are handled inside. Memory faults are
 * normal host faults (SIGSEGV or SEH); cpu->pc then names the faulting instruction and no register changed. */
axp_stop axp_run(axp_cpu *cpu, const axp_run_params *params, uint32_t *info);

/* Guest code in [start, start + size) changed. The interpreter ignores this; a JIT must not. */
void axp_flush(axp_cpu *cpu, uint64_t start, size_t size);

/* Execute one floating point instruction (opcodes 0x14, 0x15, 0x16, 0x17). It reads and writes cpu->f, cpu->r
 * (ITOF only) and cpu->fpcr. Returns 0, or an arithmetic trap summary when an enabled trap must be
 * delivered, or AXP_FP_ILLEGAL. Does not change pc. FP loads, stores, branches and FTOI are not handled here. */
#define AXP_FP_ILLEGAL 0x80000000u
uint32_t axp_fp_execute(axp_cpu *cpu, uint32_t insn);

/* Register image conversions used by FP memory instructions */
uint64_t axp_s_to_reg(uint32_t mem);   /* LDS */
uint32_t axp_reg_to_s(uint64_t reg);   /* STS */

/* One instruction as text, for traces and tests. Returns the length written, as snprintf does. */
int axp_disasm(char *buf, size_t size, uint64_t pc, uint32_t insn);

#ifdef __cplusplus
}
#endif
#endif
