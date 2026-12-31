/* axp98 - CPU module for Wine's WoW64: status codes of the traps
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 *
 * Both functions only translate numbers. wow64axp.c makes the exception records.
 */
#include <stdarg.h>

#include "ntstatus.h"
#define WIN32_NO_STATUS
#include "windef.h"
#include "winnt.h"
#include "winternl.h"

#include "axp.h"
#include "trapcodes.h"

/* The reasons are the GENTRAP_ constants of the Windows NT for Alpha Calling Standard 1.11, section 5.1.8, and of
 * KSALPHA.H, a header file of Visual C++ 4.0 for Alpha. The two disagree about -3 and -4. KSALPHA.H is followed there:
 * the Tru64 UNIX Calling Standard (table 5-1) has the same order for the same PAL call, and existing programs and
 * libraries agree with it. */
NTSTATUS gentrap_status( INT reason )
{
    switch (reason)
    {
    case -1:  return STATUS_INTEGER_OVERFLOW;
    case -2:  return STATUS_INTEGER_DIVIDE_BY_ZERO;
    case -3:  return STATUS_FLOAT_OVERFLOW;
    case -4:  return STATUS_FLOAT_DIVIDE_BY_ZERO;
    case -5:  return STATUS_FLOAT_UNDERFLOW;
    case -6:  return STATUS_FLOAT_INVALID_OPERATION;
    case -7:  return STATUS_FLOAT_INEXACT_RESULT;
    /* These two follow the calling standard. Examining existing libraries showed that Windows NT itself treats them
     * like an unknown reason. */
    case -14: return STATUS_STACK_OVERFLOW;
    case -18: return STATUS_ARRAY_BOUNDS_EXCEEDED;
    /* C00000AA. On Alpha this number is STATUS_ALPHA_GENTRAP (KSALPHA.H), "any other reason". */
    default:  return STATUS_INSTRUCTION_MISALIGNMENT;
    }
}

/* The bits are those of the exception summary register, Alpha Architecture Reference Manual, table F-14. The manual
 * gives no order for several bits at once. That the lowest one decides was found by examining existing programs and
 * libraries; it also puts the inexact result, which comes with nearly every overflow and underflow, behind both.
 * AXP_EXC_SWC says how the instruction was compiled and is not a cause. */
NTSTATUS arithmetic_status( UINT summary )
{
    static const struct { UINT bit; NTSTATUS status; } causes[] =
    {
        { AXP_EXC_INV, STATUS_FLOAT_INVALID_OPERATION },
        { AXP_EXC_DZE, STATUS_FLOAT_DIVIDE_BY_ZERO },
        { AXP_EXC_OVF, STATUS_FLOAT_OVERFLOW },
        { AXP_EXC_UNF, STATUS_FLOAT_UNDERFLOW },
        { AXP_EXC_INE, STATUS_FLOAT_INEXACT_RESULT },
        { AXP_EXC_IOV, STATUS_INTEGER_OVERFLOW },
    };
    UINT i;

    for (i = 0; i < ARRAYSIZE(causes); i++)
        if (summary & causes[i].bit) return causes[i].status;

    /* C0000092, the general code for an arithmetic trap on Alpha: STATUS_ALPHA_ARITHMETIC_EXCEPTION in KSALPHA.H */
    return STATUS_FLOAT_STACK_CHECK;
}
