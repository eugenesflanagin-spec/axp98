/* axp98 - loader for Alpha PE32 images
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 *
 * Written from the Microsoft Portable Executable and Common Object File Format Specification, revision 6.0 (1999).
 * Section numbers refer to it.
 */
#define _GNU_SOURCE
#include "peload.h"
#include <errno.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>

#define HOST_PAGE    0x1000u
#define ALPHA_PAGE   0x2000u
#define GRANULE      0x10000u           /* Windows places images on 64 KB boundaries */
#define LIMIT        0x7fff0000u        /* end of the usable guest range */
#define MAX_IMAGE    0x40000000u
#define MAX_SECTIONS 96
#define MAX_IMPORTS  16384u
#define MAX_DLLS     1024u
#define MAX_NAME     4096u              /* decorated C++ names are long */

#ifndef MAP_FIXED_NOREPLACE
#define MAP_FIXED_NOREPLACE 0x100000
#endif

typedef struct { uint32_t rva, size, flags; } section;

struct axp_pe_private {
    axp_pe_memory mem;
    section       sections[MAX_SECTIONS];
    unsigned      nsections;
    uint32_t      headers_size;
    char        **strings;              /* own copies: the image may change under us */
    uint32_t      nstrings, strings_cap;
};

static int fail(char *err, size_t err_size, const char *fmt, ...)
{
    va_list ap;

    if (err && err_size) {
        va_start(ap, fmt);
        vsnprintf(err, err_size, fmt, ap);
        va_end(ap);
    }
    return 0;
}

/* ---- memory ---------------------------------------------------------------------------------------------- */

static uint32_t try_map(uint32_t addr, uint32_t size)
{
    void *want = (void *)(uintptr_t)addr;
    void *p = mmap(want, size, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE | MAP_FIXED_NOREPLACE, -1, 0);

    if (p == MAP_FAILED) return 0;
    if (p == want) return addr;
    munmap(p, size);                    /* a kernel older than 4.17 took the address as a hint */
    return 0;
}

static uint32_t default_reserve(void *user, uint32_t addr, uint32_t size)
{
    (void)user;
    if (addr) return try_map(addr, size);
    for (uint32_t a = 0x10000000u; a <= LIMIT - size; a += 0x100000u)
        if ((addr = try_map(a, size))) return addr;
    return 0;
}

static void default_release(void *user, uint32_t addr, uint32_t size)
{
    (void)user;
    munmap((void *)(uintptr_t)addr, size);
}

/* Image bytes at an RVA, or NULL if any of them is outside the image */
static uint8_t *at(const axp_pe *pe, uint32_t rva, uint32_t size)
{
    if (rva > pe->size || size > pe->size - rva) return NULL;
    return (uint8_t *)(uintptr_t)(pe->base + rva);
}

static uint16_t get16(const uint8_t *p) { uint16_t v; memcpy(&v, p, 2); return v; }
static uint32_t get32(const uint8_t *p) { uint32_t v; memcpy(&v, p, 4); return v; }
static uint64_t get64(const uint8_t *p) { uint64_t v; memcpy(&v, p, 8); return v; }
static void put16(uint8_t *p, uint16_t v) { memcpy(p, &v, 2); }
static void put32(uint8_t *p, uint32_t v) { memcpy(p, &v, 4); }
static void put64(uint8_t *p, uint64_t v) { memcpy(p, &v, 8); }

/* A string inside the image, or NULL if it is not terminated there or too long */
static const char *string_at(const axp_pe *pe, uint32_t rva)
{
    const char *s;
    uint32_t room;

    if (rva == 0 || rva >= pe->size) return NULL;
    s = (const char *)at(pe, rva, 1);
    room = pe->size - rva;
    return memchr(s, 0, room < MAX_NAME ? room : MAX_NAME) ? s : NULL;
}

static const char *keep_string(axp_pe *pe, const char *s)
{
    struct axp_pe_private *priv = pe->priv;
    char *copy;

    if (priv->nstrings == priv->strings_cap) {
        uint32_t cap = priv->strings_cap ? priv->strings_cap * 2 : 64;
        char **grown = realloc(priv->strings, cap * sizeof(*grown));
        if (!grown) return NULL;
        priv->strings = grown;
        priv->strings_cap = cap;
    }
    if (!(copy = strdup(s))) return NULL;
    return priv->strings[priv->nstrings++] = copy;
}

/* ---- headers (chapters 3 and 4) -------------------------------------------------------------------------- */

typedef struct { uint32_t raw_offset, raw_size; } raw_range;

static int read_headers(axp_pe *pe, const uint8_t *d, size_t size, raw_range *raw, char *err, size_t err_size)
{
    struct axp_pe_private *priv = pe->priv;
    uint32_t pe_off, opt_size, align, ndirs, sect_off, end;
    const uint8_t *coff, *opt;

    if (size < 64 || d[0] != 'M' || d[1] != 'Z') return fail(err, err_size, "not an MZ file");
    pe_off = get32(d + 0x3c);
    if (pe_off > size || size - pe_off < 24) return fail(err, err_size, "PE header is outside the file");
    if (memcmp(d + pe_off, "PE\0\0", 4)) return fail(err, err_size, "not a PE file");
    coff = d + pe_off + 4;
    if (get16(coff) == 0x284) return fail(err, err_size, "64-bit Alpha image (AXP64), only 32-bit ones can run");
    if (get16(coff) != 0x184) return fail(err, err_size, "not an Alpha image (machine 0x%x)", get16(coff));

    priv->nsections = get16(coff + 2);
    opt_size = get16(coff + 16);
    pe->characteristics = get16(coff + 18);
    opt = coff + 20;
    if (opt_size < 96 || opt_size > size - pe_off - 24) return fail(err, err_size, "bad optional header size");
    if (get16(opt) != 0x10b) return fail(err, err_size, "optional header is not PE32 (magic 0x%x)", get16(opt));
    if (!(pe->characteristics & 0x0002)) return fail(err, err_size, "file is not marked as executable");

    pe->entry = get32(opt + 16);
    pe->preferred_base = get32(opt + 28);
    align = get32(opt + 32);
    pe->size = get32(opt + 56);
    priv->headers_size = get32(opt + 60);
    pe->subsystem = get16(opt + 68);
    pe->stack_reserve = get32(opt + 72);
    ndirs = get32(opt + 92);
    if (ndirs > AXP_DIR_COUNT) ndirs = AXP_DIR_COUNT;
    if (ndirs > (opt_size - 96) / 8) return fail(err, err_size, "data directories are cut off");
    for (uint32_t i = 0; i < ndirs; i++) {
        pe->dir[i].rva = get32(opt + 96 + 8 * i);
        pe->dir[i].size = get32(opt + 100 + 8 * i);
    }

    if (align < HOST_PAGE || align & (align - 1))
        return fail(err, err_size, "section alignment 0x%x is not supported", align);
    if (pe->preferred_base & (GRANULE - 1)) return fail(err, err_size, "image base 0x%x is not a multiple of 64 KB",
                                                        pe->preferred_base);
    if (pe->size == 0 || pe->size > MAX_IMAGE) return fail(err, err_size, "bad image size 0x%x", pe->size);
    pe->size = (pe->size + ALPHA_PAGE - 1) & ~(ALPHA_PAGE - 1);
    if (pe->entry >= pe->size) return fail(err, err_size, "entry point is outside the image");
    if (pe->entry & 3) return fail(err, err_size, "entry point is not aligned");
    if (priv->nsections == 0 || priv->nsections > MAX_SECTIONS)
        return fail(err, err_size, "bad number of sections (%u)", priv->nsections);

    sect_off = pe_off + 24 + opt_size;
    if (priv->nsections * 40u > size - sect_off) return fail(err, err_size, "section table is outside the file");
    end = sect_off + priv->nsections * 40u;
    if (priv->headers_size < end || priv->headers_size > size || priv->headers_size > pe->size)
        return fail(err, err_size, "bad header size 0x%x", priv->headers_size);

    end = priv->headers_size;           /* sections must follow each other in memory without overlap */
    for (unsigned i = 0; i < priv->nsections; i++) {
        const uint8_t *h = d + sect_off + 40 * i;
        section *s = &priv->sections[i];
        uint32_t vsize = get32(h + 8), rsize = get32(h + 16), roff = get32(h + 20), room;

        s->rva = get32(h + 12);
        s->flags = get32(h + 36);
        s->size = vsize ? vsize : rsize;
        if (s->rva & (align - 1) || s->rva < end || s->rva > pe->size || s->size > pe->size - s->rva)
            return fail(err, err_size, "section %u is misplaced", i + 1);
        end = s->rva + s->size;

        if (s->flags & 0x80 && !roff) rsize = 0;                 /* uninitialised data */
        if (rsize && (roff > size || rsize > size - roff))
            return fail(err, err_size, "section %u is outside the file (cut off?)", i + 1);
        room = ((s->size + HOST_PAGE - 1) & ~(HOST_PAGE - 1));   /* file padding never goes past the last page */
        raw[i].raw_offset = roff;
        raw[i].raw_size = rsize < room ? rsize : room;
    }
    return 1;
}

/* ---- base relocations (6.6) ------------------------------------------------------------------------------- */

static int relocate(axp_pe *pe, char *err, size_t err_size)
{
    uint32_t delta = pe->base - pe->preferred_base;
    uint32_t rva = pe->dir[AXP_DIR_RELOC].rva, left = pe->dir[AXP_DIR_RELOC].size;

    if (delta == 0) return 1;
    if (pe->characteristics & AXP_PE_RELOCS_STRIPPED || !rva || !left)
        return fail(err, err_size, "image must be at 0x%x: it has no relocations", pe->preferred_base);
    if (!at(pe, rva, left)) return fail(err, err_size, "relocation table is outside the image");

    while (left >= 8) {
        uint32_t page = get32(at(pe, rva, 4)), block = get32(at(pe, rva + 4, 4));

        if (page == 0 && block == 0) break;                      /* padding */
        if (block < 8 || block & 1 || block > left) return fail(err, err_size, "bad relocation block size");
        for (uint32_t i = 8; i < block; i += 2) {
            uint32_t word = get16(at(pe, rva + i, 2)), type = word >> 12, target = page + (word & 0xfff);
            static const uint8_t width[16] = { 0, 2, 2, 4, 2, 0, 0, 0, 0, 0, 8, 2 };
            uint8_t *p;

            if (type == 0) continue;                             /* ABSOLUTE: padding */
            if (!width[type]) return fail(err, err_size, "unknown relocation type %u", type);
            if (target < page || !(p = at(pe, target, width[type])))
                return fail(err, err_size, "relocation target is outside the image");
            switch (type) {
            case 1: put16(p, (uint16_t)(get16(p) + (delta >> 16))); break;            /* HIGH */
            case 2: put16(p, (uint16_t)(get16(p) + delta)); break;                    /* LOW */
            case 3: put32(p, get32(p) + delta); break;                                /* HIGHLOW */
            case 10: put64(p, get64(p) + (uint64_t)(int64_t)(int32_t)delta); break;   /* DIR64 */
            case 4: {
                /* HIGHADJ: the 16-bit field is the high half of an LDAH/LDA pair and the next slot is the signed
                 * low half. Rebuild the address, move it, and round so that adding the low half gives it again. */
                uint32_t v;
                if (block - i < 4) return fail(err, err_size, "relocation entry is cut off");
                i += 2;
                v = ((uint32_t)get16(p) << 16) + (uint32_t)(int32_t)(int16_t)get16(at(pe, rva + i, 2));
                put16(p, (uint16_t)((v + delta + 0x8000) >> 16));
                break;
            }
            case 11: {
                /* HIGH3ADJ: the same for bits 32-47 of a 48-bit value; the next two slots hold the low 32 bits */
                uint64_t v;
                if (block - i < 6) return fail(err, err_size, "relocation entry is cut off");
                v = ((uint64_t)get16(p) << 32) + (uint64_t)(int64_t)(int32_t)get32(at(pe, rva + i + 2, 4));
                i += 4;
                put16(p, (uint16_t)((v + (uint64_t)(int64_t)(int32_t)delta + 0x80000000u) >> 32));
                break;
            }
            }
        }
        rva += block;
        left -= block;
    }
    return 1;
}

/* ---- imports (6.4) --------------------------------------------------------------------------------------- */

static int read_imports(axp_pe *pe, char *err, size_t err_size)
{
    uint32_t rva = pe->dir[AXP_DIR_IMPORT].rva, cap = 0, ndlls = 0;

    if (!rva) return 1;
    for (;; rva += 20) {
        const uint8_t *d = at(pe, rva, 20);
        uint32_t names, slots;
        const char *dll;

        if (!d) return fail(err, err_size, "import table is outside the image");
        if (!get32(d + 12) || !get32(d + 16)) return 1;          /* end of the list */
        if (ndlls++ == MAX_DLLS) return fail(err, err_size, "too many imported DLLs");
        names = get32(d);
        slots = get32(d + 16);
        if (!names) names = slots;                               /* old linkers have only one list */
        if (!(dll = string_at(pe, get32(d + 12)))) return fail(err, err_size, "bad name of an imported DLL");
        if (!(dll = keep_string(pe, dll))) return fail(err, err_size, "out of memory");

        for (;; names += 4, slots += 4) {
            const uint8_t *n = at(pe, names, 4), *s = at(pe, slots, 4);
            axp_pe_import *imp;
            uint32_t v;

            if (!n || !s) return fail(err, err_size, "import list of %s is outside the image", dll);
            if (!(v = get32(n))) break;
            if (pe->import_count == MAX_IMPORTS) return fail(err, err_size, "too many imports");
            if (pe->import_count == cap) {
                axp_pe_import *grown = realloc(pe->imports, (cap = cap ? cap * 2 : 64) * sizeof(*grown));
                if (!grown) return fail(err, err_size, "out of memory");
                pe->imports = grown;
            }
            imp = &pe->imports[pe->import_count];
            imp->dll = dll;
            imp->name = NULL;
            imp->slot = pe->base + slots;
            if (v >> 31) {
                imp->ordinal = (uint16_t)v;
            } else {
                const uint8_t *hint = at(pe, v, 2);
                const char *name = hint ? string_at(pe, v + 2) : NULL;
                if (!name) return fail(err, err_size, "bad name in the import list of %s", dll);
                imp->ordinal = get16(hint);
                if (!(imp->name = keep_string(pe, name))) return fail(err, err_size, "out of memory");
            }
            pe->import_count++;
        }
    }
}

int axp_pe_bind(axp_pe *pe, axp_pe_resolve resolve, void *user, char *err, size_t err_size)
{
    for (uint32_t i = 0; i < pe->import_count; i++) {
        const axp_pe_import *imp = &pe->imports[i];
        uint32_t addr = resolve(user, imp);

        if (!addr && imp->name) return fail(err, err_size, "%s.%s was not found", imp->dll, imp->name);
        if (!addr) return fail(err, err_size, "%s ordinal %u was not found", imp->dll, imp->ordinal);
        put32((uint8_t *)(uintptr_t)imp->slot, addr);
    }
    return 1;
}

/* ---- exports (6.3) --------------------------------------------------------------------------------------- */

int axp_pe_export(const axp_pe *pe, const char *name, uint32_t ordinal, uint32_t *addr, const char **forward)
{
    uint32_t dir_rva = pe->dir[AXP_DIR_EXPORT].rva, dir_size = pe->dir[AXP_DIR_EXPORT].size;
    const uint8_t *d = dir_rva ? at(pe, dir_rva, 40) : NULL, *functions, *names, *ordinals;
    uint32_t nfunc, nname, index, rva;

    *addr = 0;
    *forward = NULL;
    if (!d) return 0;
    nfunc = get32(d + 20);
    nname = get32(d + 24);
    if (nfunc > pe->size / 4 || nname > pe->size / 4) return 0;
    if (!(functions = at(pe, get32(d + 28), nfunc * 4))) return 0;

    if (name) {
        /* The names should be sorted, but a file is free to lie. Try the hint, then look at all of them. */
        uint32_t i = nname, k;
        if (!(names = at(pe, get32(d + 32), nname * 4)) || !(ordinals = at(pe, get32(d + 36), nname * 2))) return 0;
        for (k = 0; k <= nname; k++) {
            const char *s;
            i = k ? k - 1 : ordinal;
            if (i < nname && (s = string_at(pe, get32(names + 4 * i))) && !strcmp(s, name)) break;
        }
        if (k > nname) return 0;
        index = get16(ordinals + 2 * i);
    } else {
        index = ordinal - get32(d + 16);
    }
    if (index >= nfunc || !(rva = get32(functions + 4 * index)) || rva >= pe->size) return 0;
    if (rva - dir_rva < dir_size) return (*forward = string_at(pe, rva)) != NULL;
    *addr = pe->base + rva;
    return 1;
}

/* ---- function table (6.5) -------------------------------------------------------------------------------- */

static int read_pdata(axp_pe *pe, char *err, size_t err_size)
{
    uint32_t rva = pe->dir[AXP_DIR_EXCEPTION].rva, size = pe->dir[AXP_DIR_EXCEPTION].size;

    pe->pdata_sorted = 1;
    if (!rva || !size) return 1;
    if (rva & 3 || size % sizeof(axp_pdata) || !at(pe, rva, size)) return fail(err, err_size, "bad .pdata table");
    pe->pdata = (const axp_pdata *)(uintptr_t)(pe->base + rva);
    pe->pdata_count = size / (uint32_t)sizeof(axp_pdata);
    while (pe->pdata_count && !pe->pdata[pe->pdata_count - 1].begin) pe->pdata_count--;   /* zero padding */
    for (uint32_t i = 1; i < pe->pdata_count; i++)
        if (pe->pdata[i].begin < pe->pdata[i - 1].begin) pe->pdata_sorted = 0;
    return 1;
}

const axp_pdata *axp_pe_find_function(const axp_pe *pe, uint32_t pc)
{
    uint32_t lo = 0, hi = pe->pdata_count;

    if (!pe->pdata_sorted) {
        for (; lo < hi; lo++)
            if (pc >= pe->pdata[lo].begin && pc < pe->pdata[lo].end) return &pe->pdata[lo];
        return NULL;
    }
    while (lo < hi) {                   /* find the last entry with begin <= pc */
        uint32_t mid = lo + (hi - lo) / 2;
        if (pe->pdata[mid].begin <= pc) lo = mid + 1;
        else                            hi = mid;
    }
    return lo && pc < pe->pdata[lo - 1].end ? &pe->pdata[lo - 1] : NULL;
}

/* ---- loading ---------------------------------------------------------------------------------------------- */

static int place(axp_pe *pe, unsigned flags, char *err, size_t err_size)
{
    const axp_pe_memory *mem = &pe->priv->mem;
    uint32_t want = pe->preferred_base;
    int usable = want >= GRANULE && want <= LIMIT - pe->size && !(flags & AXP_PE_FORCE_RELOCATE);
    int movable = !(pe->characteristics & AXP_PE_RELOCS_STRIPPED) && pe->dir[AXP_DIR_RELOC].size;

    if (usable) pe->base = mem->reserve(mem->user, want, pe->size);
    if (!pe->base && !movable)
        return fail(err, err_size, "the program can only run at 0x%x-0x%x (it has no relocations), and that address "
                    "range is %s", want, want + pe->size - 1, usable ? "in use" : "not available");
    if (!pe->base) pe->base = mem->reserve(mem->user, 0, pe->size);
    if (!pe->base) return fail(err, err_size, "no free address range of 0x%x bytes below 2 GB", pe->size);
    if (mprotect((void *)(uintptr_t)pe->base, pe->size, PROT_READ | PROT_WRITE))
        return fail(err, err_size, "cannot allocate the image: %s", strerror(errno));
    return 1;
}

axp_pe *axp_pe_load(const void *data, size_t size, const axp_pe_memory *mem, unsigned flags,
                    char *err, size_t err_size)
{
    raw_range raw[MAX_SECTIONS];
    axp_pe *pe = calloc(1, sizeof(*pe));

    if (!pe || !(pe->priv = calloc(1, sizeof(*pe->priv)))) {
        free(pe);
        fail(err, err_size, "out of memory");
        return NULL;
    }
    if (mem) pe->priv->mem = *mem;
    else     pe->priv->mem = (axp_pe_memory){ default_reserve, default_release, NULL };

    if (!read_headers(pe, data, size, raw, err, err_size) || !place(pe, flags, err, err_size)) goto bad;
    memcpy(at(pe, 0, pe->priv->headers_size), data, pe->priv->headers_size);
    for (unsigned i = 0; i < pe->priv->nsections; i++)
        if (raw[i].raw_size)
            memcpy(at(pe, pe->priv->sections[i].rva, raw[i].raw_size), (const uint8_t *)data + raw[i].raw_offset,
                   raw[i].raw_size);
    if (!relocate(pe, err, err_size) || !read_imports(pe, err, err_size) || !read_pdata(pe, err, err_size)) goto bad;
    if (pe->entry) pe->entry += pe->base;
    if (pe->dir[AXP_DIR_GLOBALPTR].rva && pe->dir[AXP_DIR_GLOBALPTR].rva < pe->size)
        pe->global_ptr = pe->base + pe->dir[AXP_DIR_GLOBALPTR].rva;
    return pe;
bad:
    axp_pe_free(pe);
    return NULL;
}

int axp_pe_protect(axp_pe *pe, char *err, size_t err_size)
{
    const struct axp_pe_private *priv = pe->priv;

    /* Everything off first: what no section covers stays inaccessible */
    if (mprotect((void *)(uintptr_t)pe->base, pe->size, PROT_NONE) ||
        mprotect((void *)(uintptr_t)pe->base, priv->headers_size, PROT_READ)) goto bad;
    for (unsigned i = 0; i < priv->nsections; i++) {
        const section *s = &priv->sections[i];
        int prot = s->flags & 0x80000000u ? PROT_READ | PROT_WRITE : s->flags & 0x60000000u ? PROT_READ : PROT_NONE;
        if (s->size && mprotect((void *)(uintptr_t)(pe->base + s->rva), s->size, prot)) goto bad;
    }
    return 1;
bad:
    return fail(err, err_size, "cannot protect the image: %s", strerror(errno));
}

void axp_pe_free(axp_pe *pe)
{
    if (!pe) return;
    if (pe->base) pe->priv->mem.release(pe->priv->mem.user, pe->base, pe->size);
    for (uint32_t i = 0; i < pe->priv->nstrings; i++) free(pe->priv->strings[i]);
    free(pe->priv->strings);
    free(pe->imports);
    free(pe->priv);
    free(pe);
}
