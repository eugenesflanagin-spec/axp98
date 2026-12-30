/* axp98 - a set of Alpha modules that import from each other
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 */
#include "modules.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MAX_FORWARD 8                   /* forwarders can point at each other in a bad file */
#define MAX_DEPTH   32                  /* chain of DLLs loading DLLs */
#define MAX_MODULES 1024

typedef struct { axp_space *sp; unsigned depth, hops; char *err; size_t err_size; } context;

static axp_module *load(context *cx, const char *name, const void *data, size_t size);
static uint32_t find_export(context *cx, const char *module, const char *name, uint16_t ordinal);

/* Lower case, with ".dll" when there is no extension. Names with a path are refused: they come from the file. */
static int normalise(char out[64], const char *name)
{
    size_t n = strlen(name);

    if (n == 0 || n > 59 || name[0] == '.' || strpbrk(name, "/\\:")) return 0;
    for (size_t i = 0; i <= n; i++)
        out[i] = name[i] >= 'A' && name[i] <= 'Z' ? (char)(name[i] + 32) : name[i];
    if (!strchr(out, '.')) memcpy(out + n, ".dll", 5);
    return 1;
}

void axp_space_init(axp_space *sp, const axp_space_ops *ops, const axp_pe_memory *mem)
{
    memset(sp, 0, sizeof(*sp));
    sp->ops = *ops;
    if (mem) sp->mem = *mem;
}

static void truncate_space(axp_space *sp, unsigned count, unsigned init_count)
{
    while (sp->count > count) {
        axp_module *m = sp->modules[--sp->count];
        axp_pe_free(m->pe);
        free(m);
    }
    sp->init_count = init_count;
}

void axp_space_clear(axp_space *sp)
{
    truncate_space(sp, 0, 0);
    free(sp->modules);
    free(sp->init_order);
    sp->modules = sp->init_order = NULL;
    sp->capacity = 0;
}

axp_module *axp_space_find(const axp_space *sp, const char *name)
{
    char norm[64];

    if (!normalise(norm, name)) return NULL;
    for (unsigned i = 0; i < sp->count; i++)
        if (!strcmp(sp->modules[i]->name, norm)) return sp->modules[i];
    return NULL;
}

axp_module *axp_space_find_address(const axp_space *sp, uint32_t addr)
{
    for (unsigned i = 0; i < sp->count; i++)
        if (addr - sp->modules[i]->pe->base < sp->modules[i]->pe->size) return sp->modules[i];
    return NULL;
}

/* The guest module of that name, loaded now if necessary. NULL with an empty err means: not a guest module. */
static axp_module *need_module(context *cx, const char *name)
{
    axp_module *m = axp_space_find(cx->sp, name);
    char norm[64];
    void *data = NULL;
    size_t size = 0;

    if (m || !normalise(norm, name) || !cx->sp->ops.read_module(cx->sp->ops.user, norm, &data, &size)) return m;
    m = load(cx, norm, data, size);
    free(data);
    return m;
}

static uint32_t find_export(context *cx, const char *module, const char *name, uint16_t ordinal)
{
    axp_module *m;
    const char *forward, *dot;
    uint32_t addr = 0;
    char target[64], norm[64];

    cx->err[0] = 0;
    m = need_module(cx, module);
    if (!m) {
        if (cx->err[0] || !normalise(norm, module)) return 0;
        return cx->sp->ops.host_export(cx->sp->ops.user, norm, name, ordinal);
    }
    if (!axp_pe_export(m->pe, name, ordinal, &addr, &forward)) return 0;
    if (!forward) return addr;

    /* "NTDLL.RtlAllocateHeap" or "OTHER.#12" */
    dot = strrchr(forward, '.');
    if (!dot || dot == forward || (size_t)(dot - forward) >= sizeof(target) || ++cx->hops > MAX_FORWARD) return 0;
    memcpy(target, forward, (size_t)(dot - forward));
    target[dot - forward] = 0;
    addr = dot[1] == '#' ? find_export(cx, target, NULL, (uint16_t)atoi(dot + 2)) : find_export(cx, target, dot + 1, 0);
    cx->hops--;
    return addr;
}

static uint32_t resolve_import(void *user, const axp_pe_import *imp)
{
    return find_export(user, imp->dll, imp->name, imp->ordinal);
}

static axp_module *load(context *cx, const char *norm, const void *data, size_t size)
{
    axp_space *sp = cx->sp;
    axp_module *m = NULL;
    char reason[AXP_PE_ERR_SIZE] = "";

    if (cx->depth >= MAX_DEPTH || sp->count >= MAX_MODULES) {
        snprintf(cx->err, cx->err_size, "%s: too many modules need each other", norm);
        return NULL;
    }
    if (sp->count == sp->capacity) {
        unsigned cap = sp->capacity ? sp->capacity * 2 : 16;
        axp_module **a = realloc(sp->modules, cap * sizeof(*a)), **b;
        if (a) sp->modules = a;
        b = realloc(sp->init_order, cap * sizeof(*b));
        if (b) sp->init_order = b;
        if (!a || !b) goto no_memory;
        sp->capacity = cap;
    }
    if (!(m = calloc(1, sizeof(*m)))) goto no_memory;
    snprintf(m->name, sizeof(m->name), "%s", norm);
    if (!(m->pe = axp_pe_load(data, size, sp->mem.reserve ? &sp->mem : NULL, 0, reason, sizeof(reason)))) {
        snprintf(cx->err, cx->err_size, "%s: %s", norm, reason);
        free(m);
        return NULL;
    }
    sp->modules[sp->count++] = m;       /* before binding, so that DLLs may import from each other in a circle */

    cx->depth++;
    int ok = axp_pe_bind(m->pe, resolve_import, cx, reason, sizeof(reason));
    cx->depth--;
    if (!ok && cx->err[0]) return NULL; /* a deeper module already gave the real reason */
    if (!ok || !axp_pe_protect(m->pe, reason, sizeof(reason))) {
        snprintf(cx->err, cx->err_size, "%s: %s", norm, reason);
        return NULL;
    }
    sp->init_order[sp->init_count++] = m;
    return m;
no_memory:
    snprintf(cx->err, cx->err_size, "out of memory");
    return NULL;
}

static axp_module *load_top(axp_space *sp, const char *name, const void *data, size_t size, char *err, size_t err_size)
{
    char message[AXP_PE_ERR_SIZE] = "", norm[64];
    context cx = { sp, 0, 0, message, sizeof(message) };
    unsigned count = sp->count, init_count = sp->init_count;
    axp_module *m = NULL;

    if (!normalise(norm, name))
        snprintf(message, sizeof(message), "unusable module name");
    else if (!(m = axp_space_find(sp, norm)))
        m = data ? load(&cx, norm, data, size) : need_module(&cx, norm);
    if (!m) {
        truncate_space(sp, count, init_count);
        if (err && err_size) snprintf(err, err_size, "%s", message[0] ? message : "module was not found");
    }
    return m;
}

axp_module *axp_space_load(axp_space *sp, const char *name, char *err, size_t err_size)
{
    return load_top(sp, name, NULL, 0, err, err_size);
}

axp_module *axp_space_load_data(axp_space *sp, const char *name, const void *data, size_t size,
                                char *err, size_t err_size)
{
    return load_top(sp, name, data ? data : "", data ? size : 0, err, err_size);
}

uint32_t axp_space_export(axp_space *sp, const char *module, const char *name, uint16_t ordinal,
                          char *err, size_t err_size)
{
    char message[AXP_PE_ERR_SIZE] = "";
    context cx = { sp, 0, 0, message, sizeof(message) };
    unsigned count = sp->count, init_count = sp->init_count;
    uint32_t addr = find_export(&cx, module, name, ordinal);

    if (!addr) {
        truncate_space(sp, count, init_count);
        if (err && err_size) snprintf(err, err_size, "%s", message[0] ? message : "export was not found");
    }
    return addr;
}
