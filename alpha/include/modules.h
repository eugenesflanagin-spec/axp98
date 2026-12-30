/* axp98 - a set of Alpha modules that import from each other
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 *
 * Loads a program with the DLLs that run as guest code, follows forwarded exports, and leaves everything else to a
 * callback that supplies host functions. It does not run any code: call the entry points in init_order yourself
 * (DllMain(base, 1, reserved) for DLLs), dependencies come first. Not thread safe: the caller serialises calls.
 */
#ifndef AXP_MODULES_H
#define AXP_MODULES_H
#include "peload.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct axp_module {
    char    name[64];                   /* lower case, with extension */
    axp_pe *pe;
} axp_module;

typedef struct axp_space_ops {
    /* The contents of a guest module in *data (from malloc; freed by the module code), or 0 if this name is not a
     * guest module. The name is lower case and never contains a path. */
    int (*read_module)(void *user, const char *name, void **data, size_t *size);
    /* Address for a function of a module that is not guest code; name is NULL for an ordinal; 0 = unknown */
    uint32_t (*host_export)(void *user, const char *module, const char *name, uint16_t ordinal);
    void *user;
} axp_space_ops;

typedef struct axp_space {
    axp_space_ops ops;
    axp_pe_memory mem;
    axp_module  **modules;              /* in load order */
    axp_module  **init_order;           /* the same modules, dependencies first */
    unsigned      count, init_count, capacity;
} axp_space;

void axp_space_init(axp_space *sp, const axp_space_ops *ops, const axp_pe_memory *mem);
void axp_space_clear(axp_space *sp);    /* unloads everything */

/* Load a module and everything it needs, bind and protect it. If it is already there, that one is returned. If
 * anything fails, all modules added by this call are removed again. */
axp_module *axp_space_load(axp_space *sp, const char *name, char *err, size_t err_size);

/* The same for a file that was already read, such as the program itself */
axp_module *axp_space_load_data(axp_space *sp, const char *name, const void *data, size_t size,
                                char *err, size_t err_size);

/* Find a loaded module by name, or by a guest address inside it */
axp_module *axp_space_find(const axp_space *sp, const char *name);
axp_module *axp_space_find_address(const axp_space *sp, uint32_t addr);

/* Address of an export, following forwarders (which can load more modules); 0 when it does not exist */
uint32_t axp_space_export(axp_space *sp, const char *module, const char *name, uint16_t ordinal,
                          char *err, size_t err_size);

#ifdef __cplusplus
}
#endif
#endif
