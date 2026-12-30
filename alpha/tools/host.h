/* axp98 - minimal host functions for running Alpha console programs in tests
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 *
 * A test aid only: a small, read-only and incomplete imitation of kernel32. Wine will supply the real functions.
 */
#ifndef AXP_TOOLS_HOST_H
#define AXP_TOOLS_HOST_H
#include "axp.h"
#include "lowmem.h"
#include "modules.h"
#include <setjmp.h>

typedef struct host {
    axp_cpu     cpu;                     /* the one guest thread */
    axp_lowmem *low;
    axp_space   space;
    const char *dll_dirs[8];             /* where guest DLLs are looked for */
    unsigned    ndll_dirs;
    int         trace, trace_calls;      /* to stderr */
    uint64_t    max_insns;               /* 0 = no limit */
    uint32_t    exit_code;
    uint64_t    float_result;            /* f0 after the last completed host_call */
    char        stop_reason[320];        /* why the guest stopped, when it was not ExitProcess */

    /* private from here on */
    jmp_buf     leave;
    int         running;
    uint32_t    thunks, thunk_count;
    char      **thunk_names;
    uint32_t    teb, stack, stack_size, heap, heap_used, free_list[32];
    uint32_t    cmdline_a, cmdline_w, env_a, env_w;
    uint32_t    tls_used, tls[64];
    char        program[260];
} host;

/* Reserve the low address range; call this before anything else in the process allocates much. 1 on success. */
int  host_init(host *h);
void host_free(host *h);

/* Load a program or DLL file and what it needs. args becomes the command line. */
axp_module *host_load_file(host *h, const char *path, int argc, char **args, char *err, size_t err_size);

/* Call a guest function with up to 16 arguments. Each of the first six is placed in the integer and in the floating
 * point register of its position, so a double is passed as its bits; f0 is in float_result after. Returns 1 and v0, or 0 when the guest stopped for another
 * reason: ExitProcess (stop_reason is empty) or an error. May be called from inside a host function. */
int host_call(host *h, uint32_t function, unsigned nargs, const uint64_t *args, uint64_t *result);

/* Run DllMain of every guest DLL, dependencies first. Call it once. 1 on success. */
int host_start_dlls(host *h);

/* Guest memory for tests, from the guest heap */
uint32_t host_alloc(host *h, uint32_t size);
void     host_release(host *h, uint32_t addr);
void    *host_ptr(uint32_t addr);

#endif
