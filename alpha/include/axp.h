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
    uint64_t lock_addr;      /* LDx_L reservation: its address, or 1 when there is none; see below */
    uint64_t lock_block[2];  /* the aligned 16 bytes around lock_addr as LDx_L saw them */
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
    AXP_STOP_ARITH,          /* arithmetic trap; exc_summary is set, info = instruction, pc = that instruction,
                                and its result is ALREADY in the destination register; see below */
    AXP_STOP_LIMIT,          /* the instruction budget was used up */
    AXP_STOP_UNALIGNED,      /* misaligned address; info = instruction, pc = that instruction, nothing was done */
    AXP_STOP_FAULT           /* address at or above addr_limit; pc = the instruction, info = it, or 0 when pc itself is
                                such an address; nothing was done. Needs addr_limit, see ADDRESSES below */
} axp_stop;

enum { AXP_RUN_ALIGN_TRAPS = 1u << 0 };  /* axp_run_params.flags: stop at every misaligned access */

typedef struct axp_run_params {
    uint64_t stop_lo, stop_hi;   /* stop when stop_lo <= pc < stop_hi (thunk and return addresses) */
    uint64_t max_insns;          /* 0 = no limit */
    uint32_t flags;              /* AXP_RUN_* */
    uint64_t addr_limit;         /* first address that the guest must not use; 0 = no limit */
} axp_run_params;

/* ADDRESSES. Guest addresses are host addresses, so without a limit a wild 64-bit pointer reaches all memory of the
 * host process. With addr_limit every load, store and instruction fetch at or above it stops with AXP_STOP_FAULT.
 * Only the first byte is compared: the 8 bytes from addr_limit on must not be accessible in the host. 32-bit
 * Windows gives programs the addresses below 0x7fff0000; the 64 KB above are always free. */

/* ALIGNMENT. Windows NT completes misaligned loads and stores in software unless a program asks for exceptions, so
 * by default they simply work. With AXP_RUN_ALIGN_TRAPS they stop with AXP_STOP_UNALIGNED instead. LDx_L and STx_C
 * always stop there, because NT never completes those. The registers are unchanged, so the address is Rb + the
 * displacement, and opcode and register for the exception record are in info.
 *
 * LOAD LOCKED / STORE CONDITIONAL. LDx_L remembers its aligned 16-byte block and STx_C is an atomic
 * compare-and-swap, so guest threads and host code with interlocked operations can share a word.
 *  - Same address and size as the LDx_L: only the accessed 4 or 8 bytes are compared.
 *  - Another address or size in the same 16-byte block: the whole block is compared. Any change by anybody between
 *    the two instructions, also outside the word that is stored, makes the STx_C fail.
 *  - Another block: the STx_C always fails.
 * Every STx_C ends the reservation, and so does every stop except AXP_STOP_LIMIT.
 * Differences from a real processor: a change that was undone in between (A-B-A) is not noticed, nor, in the first
 * case, is one to the other bytes of the block. In the second case a plain store by the same thread into the block
 * makes the STx_C fail, which the architecture permits.
 *
 * ARITHMETIC TRAPS. Traps are exact: pc is the instruction that trapped and nothing after it has run. The result
 * has been written, truncated for integer overflow, so that execution can continue at pc + 4. Two kinds exist, told
 * apart by AXP_EXC_SWC in exc_summary:
 *  - SWC clear (integer /V, floating point without /S): always an exception for the program.
 *  - SWC set (floating point with /S): it depends on the exception enables that NT keeps per thread in software,
 *    because the disable bits of the FPCR are normally clear even when everything is masked (ARM 4.7.8.2). axp_run does
 *    not know about those; the embedder asks axp_nt_trap_wanted() and, if the answer is 0, continues at pc + 4.
 * NT reports the address of the next instruction, pc + 4, and masks of the registers written, which
 * axp_trap_registers() derives from info. */

enum { /* exc_summary, the architectural layout */
    AXP_EXC_SWC = 1u << 0, AXP_EXC_INV = 1u << 1, AXP_EXC_DZE = 1u << 2, AXP_EXC_OVF = 1u << 3,
    AXP_EXC_UNF = 1u << 4, AXP_EXC_INE = 1u << 5, AXP_EXC_IOV = 1u << 6 };

/* Zero the state, then set features and implver, no reservation, and FPCR = round to nearest with everything else
 * clear (0x0800000000000000, the value with which a program starts: Alpha Architecture Reference Manual 4.7.8.2). */
void axp_init(axp_cpu *cpu, uint32_t implver, uint32_t features);

/* Run from cpu->pc until something stops it. CALL_PAL imb and rdteb are handled inside. Memory faults are
 * normal host faults (SIGSEGV or SEH); cpu->pc then names the faulting instruction and no register changed. */
axp_stop axp_run(axp_cpu *cpu, const axp_run_params *params, uint32_t *info);

/* Must an arithmetic trap become a Windows exception? soft_fpcr is the 32-bit value at TEB + 0xC8, where bits 1 to 5
 * enable the exceptions INV, DZE, OVF, UNF and INE (Alpha Architecture Reference Manual, appendix B.2.1).
 * It has no bit for integer overflow by CVTTQ/SV; following appendix B of the architecture manual, we let INV
 * decide. That NT does the same is an assumption. */
int axp_nt_trap_wanted(uint32_t exc_summary, uint32_t soft_fpcr);

/* Bit n is set for integer or floating point register n if insn writes it as an operate instruction. */
void axp_trap_registers(uint32_t insn, uint32_t *int_mask, uint32_t *fp_mask);

/* Guest code in [start, start + size) changed. The interpreter ignores this; a JIT must not. */
void axp_flush(axp_cpu *cpu, uint64_t start, size_t size);

/* Execute one floating point instruction (opcodes 0x14, 0x15, 0x16, 0x17). It reads and writes cpu->f, cpu->r
 * (ITOF only) and cpu->fpcr. Returns 0, or an arithmetic trap summary when a trap must be delivered (the result has
 * been written all the same), or AXP_FP_ILLEGAL. Does not change pc. FP loads, stores, branches and FTOI are not
 * handled here. It ignores cpu->features; axp_run refuses opcode 0x14 when AXP_FEAT_FIX is not set. */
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
