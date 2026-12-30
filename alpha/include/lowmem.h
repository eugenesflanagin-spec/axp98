/* axp98 - keeps the address range below 2 GB for the guest
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 *
 * For stand-alone tools; inside Wine, Wine manages this range. axp_lowmem_new reserves everything that is still free
 * below 2 GB, so call it first thing in main: host heap and libraries can then no longer land there. Programs
 * without relocations need this. Not thread safe: the caller serialises calls.
 */
#ifndef AXP_LOWMEM_H
#define AXP_LOWMEM_H
#include "peload.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct axp_lowmem axp_lowmem;

axp_lowmem *axp_lowmem_new(void);
void axp_lowmem_free(axp_lowmem *lm);           /* unmaps the whole range */

/* Same contract as axp_pe_memory.reserve/release. The memory is inaccessible until mprotect is used on it. */
uint32_t axp_lowmem_reserve(void *lm, uint32_t addr, uint32_t size);
void     axp_lowmem_release(void *lm, uint32_t addr, uint32_t size);

/* Ready to be passed to axp_pe_load */
axp_pe_memory axp_lowmem_ops(axp_lowmem *lm);

#ifdef __cplusplus
}
#endif
#endif
