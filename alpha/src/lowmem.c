/* axp98 - keeps the address range below 2 GB for the guest
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 */
#define _GNU_SOURCE
#include "lowmem.h"
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>

#ifndef MAP_FIXED_NOREPLACE
#define MAP_FIXED_NOREPLACE 0x100000
#endif

#define GRANULE 0x10000u
#define FIRST   1u                      /* granule numbers; the first 64 KB always stay unmapped */
#define LAST    0x7fffu                 /* one past the last usable granule */
#define SEARCH  0x2000u                 /* "anywhere" starts at 0x20000000, above the usual program addresses */

enum { FREE, USED, FOREIGN };           /* FOREIGN: something of the host was there before us */
struct axp_lowmem { unsigned char state[LAST]; };

static void *granule_ptr(uint32_t g) { return (void *)(uintptr_t)(g * GRANULE); }

static void reserve_range(axp_lowmem *lm, uint32_t first, uint32_t count)
{
    void *want = granule_ptr(first);
    void *p = mmap(want, (size_t)count * GRANULE, PROT_NONE,
                   MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE | MAP_FIXED_NOREPLACE, -1, 0);

    if (p == want) return;
    if (p != MAP_FAILED) munmap(p, (size_t)count * GRANULE);
    if (count == 1) {
        lm->state[first] = FOREIGN;
        return;
    }
    reserve_range(lm, first, count / 2);
    reserve_range(lm, first + count / 2, count - count / 2);
}

axp_lowmem *axp_lowmem_new(void)
{
    axp_lowmem *lm = calloc(1, sizeof(*lm));

    if (!lm) return NULL;
    lm->state[0] = FOREIGN;
    reserve_range(lm, FIRST, LAST - FIRST);
    return lm;
}

void axp_lowmem_free(axp_lowmem *lm)
{
    if (!lm) return;
    for (uint32_t g = FIRST; g < LAST; g++)
        if (lm->state[g] != FOREIGN) munmap(granule_ptr(g), GRANULE);
    free(lm);
}

static int is_free(const axp_lowmem *lm, uint32_t first, uint32_t count)
{
    if (first < FIRST || first >= LAST || count > LAST - first) return 0;
    for (uint32_t i = 0; i < count; i++)
        if (lm->state[first + i] != FREE) return 0;
    return 1;
}

uint32_t axp_lowmem_reserve(void *user, uint32_t addr, uint32_t size)
{
    axp_lowmem *lm = user;
    uint32_t count = size / GRANULE + (size % GRANULE != 0), first = addr / GRANULE;

    if (!count || addr % GRANULE) return 0;
    if (addr) {
        if (!is_free(lm, first, count)) return 0;
    } else {
        for (first = SEARCH; first < LAST && !is_free(lm, first, count); first++) ;
        if (first == LAST)
            for (first = FIRST; first < SEARCH && !is_free(lm, first, count); first++) ;
        if (!is_free(lm, first, count)) return 0;
    }
    memset(lm->state + first, USED, count);
    return first * GRANULE;
}

void axp_lowmem_release(void *user, uint32_t addr, uint32_t size)
{
    axp_lowmem *lm = user;
    uint32_t count = size / GRANULE + (size % GRANULE != 0), first = addr / GRANULE;

    if (!count || addr % GRANULE || first < FIRST || first >= LAST || count > LAST - first) return;
    for (uint32_t i = 0; i < count; i++)
        if (lm->state[first + i] != USED) return;
    /* New pages in place of the old ones: contents gone, range still ours */
    if (mmap(granule_ptr(first), (size_t)count * GRANULE, PROT_NONE,
             MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE | MAP_FIXED, -1, 0) != MAP_FAILED)
        memset(lm->state + first, FREE, count);
}

axp_pe_memory axp_lowmem_ops(axp_lowmem *lm)
{
    return (axp_pe_memory){ axp_lowmem_reserve, axp_lowmem_release, lm };
}
