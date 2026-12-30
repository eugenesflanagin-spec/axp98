/* axp98 - unit tests of the loader: a small image made here, then every way to damage it
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 */
#define _GNU_SOURCE
#include "lowmem.h"
#include "modules.h"
#include "check.h"
#include <setjmp.h>
#include <signal.h>
#include <stdlib.h>
#include <sys/mman.h>

#define BASE 0x01450000u
#define FILE_SIZE 0x1000u

/* Places in the file: PE header at 0x80, optional header at 0x98, section table at 0x178 */
enum { COFF = 0x84, OPT = 0x98, DIRS = OPT + 96, SECT = 0x178 };

typedef struct { uint8_t b[FILE_SIZE]; } image;

static void put(uint8_t *p, uint64_t v, unsigned n) { memcpy(p, &v, n); }
#define P16(o, v) put(im->b + (o), v, 2)
#define P32(o, v) put(im->b + (o), v, 4)
#define P64(o, v) put(im->b + (o), v, 8)

/* File offset for an RVA: .text 2000 at 400, .data 4000 at 600, .reloc 6000 at E00 */
static unsigned off(uint32_t rva) { return rva < 0x4000 ? rva - 0x1c00 : rva < 0x6000 ? rva - 0x3a00 : rva - 0x5200; }

static void build(image *im, const char *dll, const char *function, const char *forward)
{
    static const uint16_t entry[] = { 0x3280, 0x1284, 0x2286, 0x4288, 0xc000 /* low half */, 0x4290, 0x1234,
                                      0xa298, 0xb2a0, 0x5678, 0x8000 /* low 32 bits: 80005678 */, 0 };
    memset(im, 0, sizeof(*im));
    memcpy(im->b, "MZ", 2);
    P32(0x3c, 0x80);
    memcpy(im->b + 0x80, "PE\0\0", 4);
    P16(COFF, 0x184); P16(COFF + 2, 3); P16(COFF + 16, 224); P16(COFF + 18, 0x2102);
    P16(OPT, 0x10b); P32(OPT + 16, 0x2000); P32(OPT + 28, BASE); P32(OPT + 32, 0x2000); P32(OPT + 36, 0x200);
    P32(OPT + 56, 0x8000); P32(OPT + 60, 0x400); P16(OPT + 68, 3); P32(OPT + 72, 0x100000); P32(OPT + 92, 16);
#define DIR(i, rva, size) (P32(DIRS + 8 * (i), rva), P32(DIRS + 8 * (i) + 4, size))
    DIR(AXP_DIR_EXPORT, 0x4100, 0x100); DIR(AXP_DIR_IMPORT, 0x4000, 40); DIR(AXP_DIR_EXCEPTION, 0x4200, 40);
    DIR(AXP_DIR_RELOC, 0x6000, 32); DIR(AXP_DIR_GLOBALPTR, 0x4400, 0);
#define SECTION(i, name, vs, rva, rs, ro, fl) (memcpy(im->b + SECT + 40 * (i), name, sizeof(name) - 1), \
        P32(SECT + 40 * (i) + 8, vs), P32(SECT + 40 * (i) + 12, rva), P32(SECT + 40 * (i) + 16, rs), \
        P32(SECT + 40 * (i) + 20, ro), P32(SECT + 40 * (i) + 36, fl))
    SECTION(0, ".text", 0x100, 0x2000, 0x200, 0x400, 0x60000020);
    SECTION(1, ".data", 0x1800, 0x4000, 0x800, 0x600, 0xc0000040);
    SECTION(2, ".reloc", 0x100, 0x6000, 0x200, 0xe00, 0x42000040);
    P32(off(0x2000), 0x6bfa8001);                                          /* ret */

    P32(off(0x4000), 0x4040); P32(off(0x400c), 0x40a0); P32(off(0x4010), 0x4060);
    for (unsigned list = 0x4040; list <= 0x4060; list += 0x20) {           /* one by name, one by ordinal */
        P32(off(list), 0x4080);
        P32(off(list + 4), 0x80000007);
    }
    P16(off(0x4080), 5);
    strcpy((char *)im->b + off(0x4082), function);
    strcpy((char *)im->b + off(0x40a0), dll);

    P32(off(0x4110), 5); P32(off(0x4114), 3); P32(off(0x4118), 2);         /* ordinals 5 to 7, two names */
    P32(off(0x411c), 0x4140); P32(off(0x4120), 0x4150); P32(off(0x4124), 0x4160);
    P32(off(0x4140), 0x2000); P32(off(0x4144), 0x41c0); P32(off(0x4148), 0x4300);
    P32(off(0x4150), 0x4190); P32(off(0x4154), 0x41a0);
    P16(off(0x4160), 0); P16(off(0x4162), 1);
    strcpy((char *)im->b + off(0x4190), "alpha");
    strcpy((char *)im->b + off(0x41a0), "fwd");
    strcpy((char *)im->b + off(0x41c0), forward);

    P32(off(0x4200), BASE + 0x2000); P32(off(0x4204), BASE + 0x2010); P32(off(0x4210), BASE + 0x2004);
    P32(off(0x4214), BASE + 0x2020); P32(off(0x4218), BASE + 0x2030); P32(off(0x4224), BASE + 0x2024);
    for (unsigned f = 0; f < 2; f++)                                       /* those are addresses, so move them too */
        for (unsigned k = 0; k < 5; k++) P16(off(0x6028 + 2 * (5 * f + k)), k == 2 || k == 3 ? 0 : 0x3200 + 20 * f + 4 * k);
    P32(off(0x6020), 0x4000); P32(off(0x6024), 28);
    DIR(AXP_DIR_RELOC, 0x6000, 0x20 + 28);

    P32(off(0x4280), BASE + 0x1234);                                       /* HIGHLOW */
    P16(off(0x4284), BASE >> 16);                                          /* HIGH */
    P16(off(0x4286), 0x4321);                                              /* LOW */
    P16(off(0x4288), (BASE >> 16) + 1);                                    /* HIGHADJ, low half C000 */
    P16(off(0x4290), BASE >> 16);                                          /* HIGHADJ, low half 1234 */
    P64(off(0x4298), 0xffffffff00000000ull + BASE);                        /* DIR64 */
    P16(off(0x42a0), 1);                                                   /* HIGH3ADJ: 1_0000_0000 + sext(80005678) */
    P32(off(0x6000), 0x4000); P32(off(0x6004), 32);
    for (unsigned i = 0; i < 12; i++) P16(off(0x6008 + 2 * i), entry[i]);
}

static char err[AXP_PE_ERR_SIZE];
static image good;

static const char *load_error(const image *im, size_t size, unsigned flags)
{
    void *copy = malloc(size ? size : 1);                                  /* exact size, for the address sanitizer */
    axp_pe *pe;

    memcpy(copy, im, size);
    strcpy(err, "loaded");
    pe = axp_pe_load(copy, size, NULL, flags, err, sizeof(err));
    free(copy);
    axp_pe_free(pe);
    return err;
}

static uint32_t peek(const axp_pe *pe, uint32_t rva, unsigned n)
{
    uint32_t v = 0;
    memcpy(&v, (void *)(uintptr_t)(pe->base + rva), n);
    return v;
}

static uint32_t resolve(void *user, const axp_pe_import *imp)
{
    (void)user;
    CHECK(!strcmp(imp->dll, "KERNEL32.dll"));
    return imp->name ? !strcmp(imp->name, "Beep") && imp->ordinal == 5 ? 0x7000 : 0 : imp->ordinal * 0x100u;
}
static uint32_t refuse_ordinal(void *user, const axp_pe_import *imp) { (void)user; return imp->name ? 4 : 0; }
static uint32_t refuse_name(void *user, const axp_pe_import *imp) { (void)user; (void)imp; return 0; }

static void check_good(unsigned flags)
{
    axp_pe *pe = axp_pe_load(&good, sizeof(good), NULL, flags, err, sizeof(err));
    const axp_pdata *f;
    const char *forward;
    uint32_t delta, addr;

    if (!pe) { CHECK(!"the good image loads"); fprintf(stderr, "%s\n", err); return; }
    delta = pe->base - BASE;
    EQUAL(delta != 0, flags != 0);
    EQUAL(pe->base & 0xffff, 0); EQUAL(pe->entry, pe->base + 0x2000); EQUAL(pe->global_ptr, pe->base + 0x4400);
    EQUAL(pe->stack_reserve, 0x100000); EQUAL(pe->subsystem, 3);
    EQUAL(peek(pe, 0x4280, 4), pe->base + 0x1234);
    EQUAL(peek(pe, 0x4284, 2), pe->base >> 16);
    EQUAL(peek(pe, 0x4286, 2), 0x4321);
    EQUAL((peek(pe, 0x4288, 2) << 16) + (uint32_t)(int16_t)0xc000, pe->base + 0xc000);      /* what LDAH, LDA make */
    EQUAL((peek(pe, 0x4290, 2) << 16) + 0x1234, pe->base + 0x1234);
    EQUAL(peek(pe, 0x4298, 4), pe->base); EQUAL(peek(pe, 0x429c, 4), 0xffffffff);
    EQUAL(peek(pe, 0x42a0, 2), (0x80005678ull + delta + 0x80000000u) >> 32);
    EQUAL(peek(pe, 0x5000, 4), 0);                                         /* past the file data: zero */

    EQUAL(pe->import_count, 2);
    EQUAL(axp_pe_bind(pe, refuse_name, NULL, err, sizeof(err)), 0); CONTAINS(err, "KERNEL32.dll.Beep was not found");
    EQUAL(axp_pe_bind(pe, refuse_ordinal, NULL, err, sizeof(err)), 0); CONTAINS(err, "ordinal 7 was not found");
    EQUAL(axp_pe_bind(pe, resolve, NULL, err, sizeof(err)), 1);
    EQUAL(peek(pe, 0x4060, 4), 0x7000); EQUAL(peek(pe, 0x4064, 4), 0x700); EQUAL(peek(pe, 0x4040, 4), 0x4080);
    EQUAL(axp_pe_protect(pe, err, sizeof(err)), 1);

    EQUAL(axp_pe_export(pe, "alpha", 0, &addr, &forward), 1); EQUAL(addr, pe->base + 0x2000); CHECK(!forward);
    EQUAL(axp_pe_export(pe, "alpha", 0xffffffff, &addr, &forward), 1); EQUAL(addr, pe->base + 0x2000);
    EQUAL(axp_pe_export(pe, "fwd", 1, &addr, &forward), 1); EQUAL(addr, 0); CHECK(forward && !strcmp(forward, "OTHER.#12"));
    EQUAL(axp_pe_export(pe, NULL, 7, &addr, &forward), 1); EQUAL(addr, pe->base + 0x4300);
    EQUAL(axp_pe_export(pe, NULL, 4, &addr, &forward), 0); EQUAL(axp_pe_export(pe, NULL, 8, &addr, &forward), 0);
    EQUAL(axp_pe_export(pe, "beta", 0, &addr, &forward), 0);

    EQUAL(pe->pdata_count, 2);
    f = axp_pe_find_function(pe, pe->base + 0x202c); CHECK(f && f->begin == pe->base + 0x2020);
    f = axp_pe_find_function(pe, pe->base + 0x2000); CHECK(f && f->begin == pe->base + 0x2000);
    CHECK(!axp_pe_find_function(pe, pe->base + 0x2010)); CHECK(!axp_pe_find_function(pe, pe->base + 0x2030));
    CHECK(!axp_pe_find_function(pe, 0));
    axp_pe_free(pe);
}

static void test_damage(void)
{
    static const struct { uint32_t at, n, value; const char *message; unsigned flags; } list[] = {
        { 0, 2, 0, "not an MZ file", 0 },
        { 0x3c, 4, 0xffffffff, "PE header is outside", 0 }, { 0x3c, 4, FILE_SIZE - 23, "PE header is outside", 0 },
        { 0x80, 4, 0x454e, "not a PE file", 0 },
        { COFF, 2, 0x284, "64-bit Alpha", 0 }, { COFF, 2, 0x14c, "not an Alpha image (machine 0x14c)", 0 },
        { COFF + 2, 2, 0, "bad number of sections", 0 }, { COFF + 2, 2, 97, "bad number of sections", 0 },
        { COFF + 2, 2, 96, "section table is outside the file", 0 }, { COFF + 2, 2, 40, "bad header size", 0 },
        { COFF + 16, 2, 95, "bad optional header size", 0 }, { COFF + 16, 2, 0xffff, "bad optional header size", 0 },
        { COFF + 16, 2, 96, "data directories are cut off", 0 },
        { COFF + 18, 2, 0, "not marked as executable", 0 },
        { OPT, 2, 0x20b, "not PE32", 0 },
        { OPT + 16, 4, 0x8000, "entry point is outside", 0 }, { OPT + 16, 4, 0x2002, "entry point is not aligned", 0 },
        { OPT + 28, 4, BASE + 0x1000, "not a multiple of 64 KB", 0 },
        { OPT + 32, 4, 0x200, "section alignment", 0 }, { OPT + 32, 4, 0x3000, "section alignment", 0 },
        { OPT + 32, 4, 0, "section alignment", 0 },
        { OPT + 56, 4, 0, "bad image size", 0 }, { OPT + 56, 4, 0xffffffff, "bad image size", 0 },
        { OPT + 56, 4, 0x5000, "misplaced", 0 },
        { OPT + 60, 4, 0x100, "bad header size", 0 }, { OPT + 60, 4, 0x1001, "bad header size", 0 },
        { SECT + 12, 4, 0, "section 1 is misplaced", 0 }, { SECT + 12, 4, 0x2010, "section 1 is misplaced", 0 },
        { SECT + 12, 4, 0xffffe000, "section 1 is misplaced", 0 }, { SECT + 8, 4, 0xffffffff, "section 1 is misplaced", 0 },
        { SECT + 8, 4, 0x2001, "section 2 is misplaced", 0 }, { SECT + 40 + 12, 4, 0x2000, "section 2 is misplaced", 0 },
        { SECT + 40 + 20, 4, 0xfff, "section 2 is outside the file", 0 },
        { SECT + 40 + 16, 4, 0xffffff00, "section 2 is outside the file", 0 },
        { DIRS + 8, 4, 0x7ff0, "import table is outside", 0 }, { DIRS + 8, 4, 0xfffffff0, "import table is outside", 0 },
        { 0x60c, 4, 0x9000, "bad name of an imported DLL", 0 }, { 0x600, 4, 0x7ffffffc, "is outside the image", 0 },
        { 0x610, 4, 0xfffffffc, "is outside the image", 0 }, { 0x640, 4, 0x7fffffff, "bad name in the import list", 0 },
        { DIRS + 24, 4, 0x4202, "bad .pdata", 0 }, { DIRS + 28, 4, 41, "bad .pdata", 0 },
        { DIRS + 28, 4, 0x7ffffff8, "bad .pdata", 0 },
        { DIRS + 44, 4, 0, "it has no relocations", 1 }, { DIRS + 40, 4, 0x7ff0, "relocation table is outside", 1 },
        { 0xe04, 4, 0, "bad relocation block size", 1 }, { 0xe04, 4, 9, "bad relocation block size", 1 },
        { 0xe04, 4, 0xfffffff0, "bad relocation block size", 1 },
        { 0xe00, 4, 0x8000, "relocation target is outside", 1 }, { 0xe00, 4, 0xfffff000, "relocation target is outside", 1 },
        { 0xe08, 2, 0x5280, "unknown relocation type 5", 1 }, { 0xe08, 2, 0xf280, "unknown relocation type 15", 1 },
        { 0xe04, 4, 16, "relocation entry is cut off", 1 }, { 0xe04, 4, 28, "relocation entry is cut off", 1 },
        { COFF + 18, 2, 0x2103, "it has no relocations", 1 } };

    for (size_t i = 0; i < sizeof(list) / sizeof(list[0]); i++) {
        image im = good;
        put(im.b + list[i].at, list[i].value, list[i].n);
        load_error(&im, sizeof(im), list[i].flags);
        CONTAINS(err, list[i].message);
    }
    for (size_t n = 0; n < FILE_SIZE; n++) {                               /* cut off anywhere */
        load_error(&good, n, 0);
        if (n < 0x1000 && !strcmp(err, "loaded")) { CHECK(!"a cut off file is refused"); break; }
    }
    CHECK(!axp_pe_load(&good, 10, NULL, 0, NULL, 0));                      /* no message wanted */
}

/* The preferred address is in use: a program without relocations gives a clear message, another one moves */
static void test_address_taken(void)
{
    axp_pe *first = axp_pe_load(&good, sizeof(good), NULL, 0, err, sizeof(err)), *second;
    image im = good;

    put(im.b + COFF + 18, 0x0103, 2);
    CHECK(first);
    load_error(&im, sizeof(im), 0);
    CONTAINS(err, "can only run at 0x1450000-0x1457fff"); CONTAINS(err, "in use");
    second = axp_pe_load(&good, sizeof(good), NULL, 0, err, sizeof(err));
    CHECK(second && first && second->base != first->base);
    axp_pe_free(second);
    axp_pe_free(first);
    CONTAINS(load_error(&im, sizeof(im), 0), "loaded");
}

static sigjmp_buf fault;
static void on_fault(int sig) { siglongjmp(fault, sig); }
static int readable(uint32_t a) { return sigsetjmp(fault, 1) ? 0 : (*(volatile uint8_t *)(uintptr_t)a, 1); }
static int writable(uint32_t a) { volatile uint8_t *p = (void *)(uintptr_t)a; return sigsetjmp(fault, 1) ? 0 : (*p = *p, 1); }

static void test_protection(void)
{
    static const uint32_t flags[] = { 0, 0x20000020 };
    axp_pe *pe = axp_pe_load(&good, sizeof(good), NULL, 0, err, sizeof(err));
    const char *forward;
    uint32_t addr;

    CHECK(pe && axp_pe_protect(pe, err, sizeof(err)));
    if (!pe) return;
    CHECK(readable(pe->base)); CHECK(!writable(pe->base));
    CHECK(readable(pe->base + 0x2000)); CHECK(!writable(pe->base + 0x2000));
    CHECK(writable(pe->base + 0x4000)); CHECK(!writable(pe->base + 0x6000));
    axp_pe_free(pe);

    /* The tables lie in a section that the program itself could not read: the loader still must not crash */
    for (int i = 0; i < 2; i++) {
        image im = good;
        put(im.b + SECT + 40 + 36, flags[i], 4);
        pe = axp_pe_load(&im, sizeof(im), NULL, 0, err, sizeof(err));
        CHECK(pe && axp_pe_protect(pe, err, sizeof(err)));
        if (!pe) continue;
        if (!sigsetjmp(fault, 1)) {
            EQUAL(axp_pe_export(pe, "alpha", 0, &addr, &forward), 1);
            CHECK(axp_pe_find_function(pe, pe->base + 0x2000));
        } else CHECK(!"looking at the tables does not fault");
        axp_pe_free(pe);
    }
}

/* Random damage: any answer is right except a crash or a sanitizer report */
static void test_random(int rounds)
{
    static int loaded, i;               /* static: must survive siglongjmp */

    for (i = 0; i < rounds; i++) {
        static const uint32_t special[] = { 0, 1, 8, 0x1000, 0x2000, 0x7ffc, 0x8000, 0x7fffffff, 0x80000000, 0xffffffff };
        image im = good;
        const char *forward;
        uint32_t addr;
        static axp_pe *pe;

        for (int k = 1 + (int)(next_random() % 3); k > 0; k--) {
            static const uint16_t area[][2] = { { 0x80, 0x180 }, { 0x600, 0x2b0 }, { 0xe00, 0x40 } };
            unsigned a = next_random() % 3, at = area[a][0] + (unsigned)(next_random() % area[a][1]);
            uint64_t r = next_random();
            if (r & 1) put(im.b + (at & ~3u), special[(r >> 8) % 10], 4);
            else       im.b[at] = (uint8_t)(r >> 8);
        }
        pe = axp_pe_load(&im, sizeof(im), NULL, i & 1, err, sizeof(err));
        if (!pe) continue;
        loaded++;
        if (axp_pe_protect(pe, err, sizeof(err))) {
            if (!sigsetjmp(fault, 1)) {
                axp_pe_export(pe, "fwd", (uint32_t)i % 4, &addr, &forward);
                if (forward) loaded += strlen(forward) > 0x10000;
                axp_pe_export(pe, NULL, 6, &addr, &forward);
                axp_pe_find_function(pe, pe->base + 0x2004);
            } else { CHECK(!"a damaged image does not crash the loader"); return; }
        }
        axp_pe_free(pe);
    }
    CHECK(loaded > rounds / 10);
    checks += rounds;
}

/* ---- sets of modules --------------------------------------------------------------------------------------- */

static int read_module(void *user, const char *name, void **data, size_t *size)
{
    static const char *const list[][4] = {      /* name, imports from, function, forward */
        { "a.dll", "B.DLL", "alpha", "b.alpha" }, { "b.dll", "a", "alpha", "HOST.Beep" },          /* a cycle */
        { "c.dll", "b.dll", "fwd", "A.fwd" }, { "loop1.dll", "host.dll", "x", "loop2.fwd" },
        { "loop2.dll", "host.dll", "x", "loop1.fwd" }, { "broken.dll", "a.dll", "nothing", "a.alpha" },
        { "path.dll", "..\\x.dll", "f", "a.alpha" }, { "ord.dll", "host.dll", "x", "A.#5" } };
    image *im;

    (void)user;
    for (size_t i = 0; i < sizeof(list) / sizeof(list[0]); i++) {
        if (strcmp(name, list[i][0])) continue;
        if (!(im = malloc(sizeof(*im)))) exit(2);
        build(im, list[i][1], list[i][2], list[i][3]);
        *data = im;
        *size = sizeof(*im);
        return 1;
    }
    return 0;
}
static uint32_t host_export(void *user, const char *module, const char *name, uint16_t ordinal)
{
    (void)user; (void)ordinal;
    return !strncmp(module, "host", 4) && (!name || strcmp(name, "missing")) ? 0x9000 : 0;
}

static void test_modules(void)
{
    axp_space_ops ops = { read_module, host_export, NULL };
    axp_lowmem *low = axp_lowmem_new();
    axp_pe_memory mem = axp_lowmem_ops(low);
    axp_space sp;
    axp_module *a, *b, *c;

    axp_space_init(&sp, &ops, &mem);
    /* a and b import ordinal 7 and "alpha" from each other */
    a = axp_space_load(&sp, "A", err, sizeof(err));
    b = axp_space_find(&sp, "b.dll");
    CHECK(a && b);
    if (!a || !b) { fprintf(stderr, "%s\n", err); return; }
    EQUAL(sp.count, 2); EQUAL(sp.init_count, 2);
    CHECK(sp.init_order[0] == b && sp.init_order[1] == a);
    EQUAL(peek(a->pe, 0x4060, 4), b->pe->base + 0x2000); EQUAL(peek(b->pe, 0x4060, 4), a->pe->base + 0x2000);
    EQUAL(peek(a->pe, 0x4064, 4), b->pe->base + 0x4300);
    CHECK(axp_space_load(&sp, "a.dll", err, sizeof(err)) == a);
    CHECK(axp_space_find_address(&sp, b->pe->base + 0x7fff) == b); CHECK(!axp_space_find_address(&sp, 0x1000));

    /* c.fwd -> a.fwd -> b.alpha, and its own import b.fwd -> HOST.Beep */
    c = axp_space_load(&sp, "c", err, sizeof(err));
    CHECK(c && peek(c->pe, 0x4060, 4) == 0x9000);
    EQUAL(axp_space_export(&sp, "c", "fwd", 0, err, sizeof(err)), b->pe->base + 0x2000);
    EQUAL(axp_space_export(&sp, "ord.dll", "fwd", 0, err, sizeof(err)), a->pe->base + 0x2000);
    EQUAL(axp_space_export(&sp, "host", "missing", 0, err, sizeof(err)), 0);

    /* forwarders in a circle, a missing function, a path as module name: an error, and nothing stays behind */
    unsigned count = sp.count;
    EQUAL(axp_space_export(&sp, "loop1", "fwd", 0, err, sizeof(err)), 0); CHECK(err[0]);
    count = sp.count > count ? sp.count : count;
    CHECK(!axp_space_load(&sp, "broken", err, sizeof(err))); CONTAINS(err, "nothing was not found"); EQUAL(sp.count, count);
    CHECK(!axp_space_load(&sp, "path", err, sizeof(err))); EQUAL(sp.count, count);
    CHECK(!axp_space_load(&sp, "../a.dll", err, sizeof(err))); CONTAINS(err, "unusable module name");
    CHECK(!axp_space_load(&sp, "unknown", err, sizeof(err))); CONTAINS(err, "not found");
    EQUAL(axp_space_find(&sp, "a") == a, 1);
    axp_space_clear(&sp);
    axp_lowmem_free(low);
}

int main(int argc, char **argv)
{
    struct sigaction sa = { .sa_handler = on_fault };

    sigaction(SIGSEGV, &sa, NULL);
    sigaction(SIGBUS, &sa, NULL);
    build(&good, "KERNEL32.dll", "Beep", "OTHER.#12");
    check_good(0);
    check_good(AXP_PE_FORCE_RELOCATE);
    test_damage();
    test_address_taken();
    test_protection();
    test_random(argc > 1 ? atoi(argv[1]) : 20000);
    test_modules();
    return check_result();
}
