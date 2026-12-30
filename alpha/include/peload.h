/* axp98 - loader for Alpha PE32 images (machine 0x184)
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 *
 * Maps one image below 2 GB in four steps: axp_pe_load (map and relocate), axp_pe_bind (imports),
 * axp_pe_protect (section protection), and the caller's own call of the entry point. Files are not trusted: every
 * offset, size and count is checked, and a bad file gives an error text, never a wild access.
 *
 * Several modules with imports between them are handled by modules.h. Nothing here is locked; two threads must not
 * work on the same axp_pe while it is being loaded or bound. Afterwards it is only read.
 */
#ifndef AXP_PELOAD_H
#define AXP_PELOAD_H
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define AXP_PE_ERR_SIZE 256             /* suggested size for the err buffers below */

enum { AXP_DIR_EXPORT = 0, AXP_DIR_IMPORT = 1, AXP_DIR_RESOURCE = 2, AXP_DIR_EXCEPTION = 3, AXP_DIR_RELOC = 5,
       AXP_DIR_GLOBALPTR = 8, AXP_DIR_TLS = 9, AXP_DIR_COUNT = 16 };

enum { AXP_PE_RELOCS_STRIPPED = 0x0001, AXP_PE_DLL = 0x2000 };   /* bits of axp_pe.characteristics */

/* One .pdata entry. All fields are absolute guest addresses, already relocated. The low two bits of handler and
 * prolog_end can carry flags. If prolog_end is outside [begin, end), it names the primary function's entry. */
typedef struct axp_pdata { uint32_t begin, end, handler, handler_data, prolog_end; } axp_pdata;

typedef struct axp_pe_import {
    const char *dll;                    /* as spelled in the file */
    const char *name;                   /* NULL for an import by ordinal */
    uint16_t    ordinal;                /* the ordinal, or the hint when there is a name */
    uint32_t    slot;                   /* guest address of the import address table entry */
} axp_pe_import;

typedef struct axp_pe {
    uint32_t base, size;                /* where the image is */
    uint32_t preferred_base;
    uint32_t entry;                     /* guest address, or 0 */
    uint32_t global_ptr;                /* start value for gp (r29), or 0. For a program the caller must set gp to this
                                           before the entry point: some use gp and none sets it. */
    uint32_t stack_reserve;
    uint16_t characteristics, subsystem;
    struct { uint32_t rva, size; } dir[AXP_DIR_COUNT];
    const axp_pdata *pdata;
    uint32_t pdata_count;
    int      pdata_sorted;
    axp_pe_import *imports;
    uint32_t import_count;
    struct axp_pe_private *priv;
} axp_pe;

/* Where image memory comes from. reserve() returns a guest address that is a multiple of 64 KB and lies below 2 GB,
 * or 0. If addr is not 0, only that address will do. The memory must read as zero once made accessible with
 * mprotect. With a NULL axp_pe_memory the loader calls mmap itself. */
typedef struct axp_pe_memory {
    uint32_t (*reserve)(void *user, uint32_t addr, uint32_t size);
    void     (*release)(void *user, uint32_t addr, uint32_t size);
    void      *user;
} axp_pe_memory;

enum { AXP_PE_FORCE_RELOCATE = 1 };     /* flag for tests: do not use the preferred address */

/* Map and relocate. Returns NULL and a message in err on failure. The file data is not needed afterwards. */
axp_pe *axp_pe_load(const void *data, size_t size, const axp_pe_memory *mem, unsigned flags,
                    char *err, size_t err_size);

/* Ask the callback for the guest address of every import and store it. The callback returns 0 to refuse. */
typedef uint32_t (*axp_pe_resolve)(void *user, const axp_pe_import *imp);
int axp_pe_bind(axp_pe *pe, axp_pe_resolve resolve, void *user, char *err, size_t err_size);

/* Apply the section protections: writable sections stay writable, the rest of the image becomes read-only. Nothing
 * is executable for the host, and nothing is unreadable, unlike Windows, because the functions below read tables. */
int axp_pe_protect(axp_pe *pe, char *err, size_t err_size);

/* Look up an export. Returns 1 and the address in *addr, or 1 with *addr = 0 and the "module.name" text in *forward
 * for a forwarded export, or 0 when there is none. name = NULL looks up the ordinal; otherwise ordinal is the hint. */
int axp_pe_export(const axp_pe *pe, const char *name, uint32_t ordinal, uint32_t *addr, const char **forward);

/* The .pdata entry that covers a guest address, or NULL */
const axp_pdata *axp_pe_find_function(const axp_pe *pe, uint32_t pc);

/* Unmap and free. NULL is allowed. */
void axp_pe_free(axp_pe *pe);

#ifdef __cplusplus
}
#endif
#endif
