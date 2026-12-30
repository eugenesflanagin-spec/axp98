/* axp98 - stand-in for fp.c, for builds without floating point arithmetic
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 *
 * Everything is weak, so the real fp.c wins if both are linked. Only what ordinary integer programs use is here:
 * copies (compilers use CPYS as a move and as a no-op), FPCR moves, and the LDS/STS image conversions.
 */
#include "axp.h"

#define WEAK __attribute__((weak))

WEAK uint64_t axp_s_to_reg(uint32_t mem)
{
    uint64_t exp = mem >> 23 & 0xff;

    if (exp == 0xff) exp = 0x7ff;
    else if (exp) exp += 0x380;
    return (uint64_t)(mem >> 31) << 63 | exp << 52 | (uint64_t)(mem & 0x7fffff) << 29;
}

WEAK uint32_t axp_reg_to_s(uint64_t reg)
{
    return (uint32_t)(reg >> 32 & 0xc0000000) | (uint32_t)(reg >> 29 & 0x3fffffff);
}

WEAK uint32_t axp_fp_execute(axp_cpu *cpu, uint32_t insn)
{
    const uint64_t sign = 1ull << 63, sign_exp = 0xfffull << 52;
    uint64_t a = cpu->f[insn >> 21 & 31], b = cpu->f[insn >> 16 & 31];
    unsigned rc = insn & 31;
    uint64_t c;

    if (insn >> 26 != 0x17) return AXP_FP_ILLEGAL;
    switch (insn >> 5 & 0x7ff) {
    case 0x020: c = (a & sign) | (b & ~sign); break;             /* CPYS */
    case 0x021: c = (~a & sign) | (b & ~sign); break;            /* CPYSN */
    case 0x022: c = (a & sign_exp) | (b & ~sign_exp); break;     /* CPYSE */
    case 0x024: cpu->fpcr = a; return 0;                         /* MT_FPCR */
    case 0x025: c = cpu->fpcr; rc = insn >> 21 & 31; break;      /* MF_FPCR writes Fa */
    default: return AXP_FP_ILLEGAL;
    }
    if (rc != 31) cpu->f[rc] = c;
    return 0;
}
