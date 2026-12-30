/* axp98 - calls functions of a real Alpha C library and compares with the C library of the host
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 *
 * Needs msvcrt.dll or crtdll.dll from Windows NT for Alpha in the directory that AXP_DLL_DIR names. They are not part
 * of this project; without them the test reports that it was skipped. Every library is tried twice: at the address it
 * was linked for, and with that address taken, which exercises the relocations of real files.
 */
#define _GNU_SOURCE
#include "host.h"
#include "check.h"
#include <math.h>
#include <stdlib.h>

static host h;
static const char *library;

static uint64_t call(const char *function, unsigned n, const uint64_t *args)
{
    char err[AXP_PE_ERR_SIZE];
    uint32_t f = axp_space_export(&h.space, library, function, 0, err, sizeof(err));
    uint64_t v = 0;

    checks++;
    if (!f || !host_call(&h, f, n, args, &v)) {
        failures++;
        fprintf(stderr, "%s.%s: %s\n", library, function, f ? h.stop_reason : err);
    }
    return v;
}
#define CALL(name, ...) call(name, sizeof((uint64_t[]){ __VA_ARGS__ }) / 8, (uint64_t[]){ __VA_ARGS__ })
#define L(v) ((uint64_t)(int64_t)(int32_t)(v))               /* a 32-bit argument as Alpha code passes it */

static uint32_t text(const char *s)
{
    uint32_t a = host_alloc(&h, (uint32_t)strlen(s) + 1);
    if (!a) exit(2);
    strcpy(host_ptr(a), s);
    return a;
}
static uint64_t bits(double d) { uint64_t u; memcpy(&u, &d, 8); return u; }

static void test_strings(void)
{
    static const char *const words[] = { "", "a", "ab", "abcdefg", "abcdefgh", "abcdefghi", "The quick brown fox",
                                         "abcdefgx", "ABCDEFGH", "\x80\xff high" };
    static const char *const numbers[] = { "0", "42", "-17", "  +99x", "2147483647", "-2147483648", "junk", "007" };
    uint32_t room = host_alloc(&h, 256), a[10];

    for (int i = 0; i < 10; i++) {
        a[i] = text(words[i]);
        for (uint32_t k = 0; k <= strlen(words[i]); k++) EQUAL(CALL("strlen", a[i] + k), strlen(words[i] + k));
    }
    for (int i = 0; i < 10; i++) {
        for (int k = 0; k < 10; k++) {
            int got = (int)CALL("strcmp", a[i], a[k]), want = strcmp(words[i], words[k]);
            EQUAL((got > 0) - (got < 0), (want > 0) - (want < 0));
        }
        memset(host_ptr(room), 0x5a, 256);
        EQUAL((uint32_t)CALL("strcpy", room + 3, a[i]), room + 3);
        CHECK(!strcmp(host_ptr(room + 3), words[i]));
        EQUAL(*(uint8_t *)host_ptr(room + 4 + (uint32_t)strlen(words[i])), 0x5a);
        CALL("strcat", room + 3, a[6]);
        CHECK(strlen(host_ptr(room + 3)) == strlen(words[i]) + strlen(words[6]));
        CALL("_strupr", room + 3);
        CHECK(strstr(host_ptr(room + 3), "THE QUICK BROWN FOX"));
    }
    EQUAL((uint32_t)CALL("strchr", a[6], 'q'), a[6] + 4); EQUAL(CALL("strchr", a[6], 'z'), 0);
    EQUAL((uint32_t)CALL("strstr", a[6], text("brown")), a[6] + 10);
    for (uint32_t d = 0; d < 9; d++)                                       /* every alignment, both directions */
        for (uint32_t s = 0; s < 9; s++)
            for (uint32_t n = 0; n < 40; n += 13) {
                uint8_t want[128];
                for (int i = 0; i < 128; i++) want[i] = (uint8_t)(i * 7);
                memcpy(host_ptr(room), want, 128);
                memmove(want + 8 + d, want + 12 + s, n);
                CALL("memmove", room + 8 + d, room + 12 + s, n);
                memset(want + 90 + d, 0xa5, n / 2);
                CALL("memset", room + 90 + d, 0xa5, n / 2);
                CHECK(!memcmp(host_ptr(room), want, 128));
            }
    for (int i = 0; i < 8; i++) {
        EQUAL(CALL("atoi", text(numbers[i])), L(atoi(numbers[i])));
        EQUAL(CALL("strtol", text(numbers[i]), 0, 0), L(strtol(numbers[i], NULL, 0)));
    }
    EQUAL(CALL("strtol", text("0x7fff"), 0, 16), 0x7fff);
}

static void test_sprintf(void)
{
    static const int32_t values[] = { 0, 1, -1, 12345, -98765, 2147483647, -2147483647 - 1 };
    static const char integers[] = "%d|%u|%x|%X|%o|%8d|%-8d|%08d|%+d|%c|%s|%hd|%ld|%%";
    static const double reals[] = { 0, 1, -2.5, 3.14159265358979, 1e10, 123456.789, 0.001 };
    static const char floats[] = "%f|%.3f|%10.2f|%.0f|%g";
    uint32_t room = host_alloc(&h, 512), f = text(integers), g = text(floats), s = text("text"), n;
    char want[512];

    for (int i = 0; i < 7; i++) {
        int32_t v = values[i];
        n = (uint32_t)snprintf(want, sizeof(want), integers, v, v, v, v, v, v, v, v, v, 'x', "text", (short)v, (long)v);
        EQUAL(CALL("sprintf", room, f, L(v), L(v), L(v), L(v), L(v), L(v), L(v), L(v), L(v), 'x', s, L((short)v), L(v)), n);
        CHECK(!strcmp(host_ptr(room), want));
        if (strcmp(host_ptr(room), want)) fprintf(stderr, " got %s\nwant %s\n", (char *)host_ptr(room), want);
    }
    for (int i = 0; i < 7; i++) {                                          /* doubles in registers and on the stack */
        double v = reals[i];
        uint64_t b = bits(v);
        snprintf(want, sizeof(want), floats, v, v, v, v, v);
        /* This library rounds halves away from zero and writes three digits of exponent, the host does neither */
        if (v == -2.5) strcpy(want, "-2.500000|-2.500|     -2.50|-3|-2.5");
        if (v == 1e10) strcpy(want, "10000000000.000000|10000000000.000|10000000000.00|10000000000|1e+010");
        CALL("sprintf", room, g, b, b, b, b, b);
        CHECK(!strcmp(host_ptr(room), want));
        if (strcmp(host_ptr(room), want)) fprintf(stderr, " got %s\nwant %s\n", (char *)host_ptr(room), want);
    }
}

static int ascending(const void *a, const void *b)
{
    int32_t x = *(const int32_t *)a, y = *(const int32_t *)b;
    return (x > y) - (x < y);
}

static void test_callbacks(void)
{
    static const uint32_t comparator[] = {
        0xa0300000,                                                        /* ldl    t0, 0(a0) */
        0xa0510000,                                                        /* ldl    t1, 0(a1) */
        0x402209a3,                                                        /* cmplt  t0, t1, t2 */
        0x404109a0,                                                        /* cmplt  t1, t0, v0 */
        0x40030520,                                                        /* subq   v0, t2, v0 */
        0x6bfa8001 };                                                      /* ret    zero, (ra) */
    enum { N = 1000 };
    static int32_t want[N];
    uint32_t code = host_alloc(&h, sizeof(comparator)), v = host_alloc(&h, 4 * N), key = host_alloc(&h, 4), hit;

    memcpy(host_ptr(code), comparator, sizeof(comparator));
    for (int i = 0; i < N; i++) want[i] = (int32_t)next_random() >> (i % 24);
    memcpy(host_ptr(v), want, sizeof(want));
    CALL("qsort", v, N, 4, code);
    qsort(want, N, 4, ascending);
    CHECK(!memcmp(host_ptr(v), want, sizeof(want)));
    memcpy(host_ptr(key), &want[617], 4);
    hit = (uint32_t)CALL("bsearch", key, v, N, 4, code);
    CHECK(hit >= v && hit < v + 4 * N && !memcmp(host_ptr(hit), &want[617], 4));
    CHECK(!CALL("bsearch", (memset(host_ptr(key), 0x81, 4), key), v, 1, 4, code));
}

static void test_numbers(void)
{
    static const double x[] = { 0.5, 1, 2, 3.75, 10, 100.25 };
    static const char *const functions[] = { "sqrt", "sin", "cos", "exp", "log", "atan", "floor" };
    static double (*const host_functions[])(double) = { sqrt, sin, cos, exp, log, atan, floor };

    for (int i = 0; i < 6; i++)
        for (int k = 0; k < 7; k++) {
            double got, want = host_functions[k](x[i]);
            CALL(functions[k], bits(x[i]));
            memcpy(&got, &h.float_result, 8);
            checks++;
            if (!(fabs(got - want) <= fabs(want) * 1e-14)) {
                failures++;
                fprintf(stderr, "%s(%g) is %.17g, expected %.17g\n", functions[k], x[i], got, want);
            }
        }
    CALL("atof", text("-1234.5678e2"));
    EQUAL(h.float_result, bits(-1234.5678e2));
    CALL("srand", 1);
    EQUAL(CALL("rand", 0), 41); EQUAL(CALL("rand", 0), 18467);             /* the well-known sequence of this library */
}

static void test_library(const char *dir, const char *name, int move)
{
    char err[AXP_PE_ERR_SIZE] = "";
    static uint32_t preferred;
    axp_module *m;
    int before = checks;

    if (!host_init(&h)) { CHECK(!"set-up"); return; }
    h.dll_dirs[h.ndll_dirs++] = dir;
    h.max_insns = 2000000000;
    library = name;
    if (move) CHECK(axp_lowmem_reserve(h.low, preferred, 0x10000));
    m = axp_space_load(&h.space, name, err, sizeof(err));
    if (!m) {
        if (move) CHECK(!"the library can be moved");
        printf("%s: %s, skipped\n", name, err);
        host_free(&h);
        return;
    }
    preferred = m->pe->preferred_base;
    EQUAL(m->pe->base != preferred, move);
    if (!host_start_dlls(&h)) {
        CHECK(!"DllMain succeeds");
        fprintf(stderr, "%s\n", h.stop_reason);
    } else {
        test_strings();
        test_sprintf();
        test_callbacks();
        test_numbers();
    }
    printf("%s at 0x%x: %d checks, %llu Alpha instructions\n", name, m->pe->base, checks - before,
           (unsigned long long)h.cpu.icount);
    host_free(&h);
    if (!move) test_library(dir, name, 1);
}

int main(void)
{
    const char *dir = getenv("AXP_DLL_DIR");

    if (!dir || !*dir) { printf("skipped: AXP_DLL_DIR is not set\n"); return 0; }
    test_library(dir, "msvcrt.dll", 0);
    test_library(dir, "crtdll.dll", 0);
    return check_result();
}
