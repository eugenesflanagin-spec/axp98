/* axp98 - the few lines of test support that the unit tests share
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 */
#ifndef AXP_TESTS_CHECK_H
#define AXP_TESTS_CHECK_H
#include <stdio.h>
#include <string.h>

static int checks, failures;

#define CHECK(cond) do { \
    checks++; \
    if (!(cond)) { failures++; fprintf(stderr, "%s:%d: failed: %s\n", __FILE__, __LINE__, #cond); } \
} while (0)

#define EQUAL(got, want) do { \
    unsigned long long g_ = (unsigned long long)(got), w_ = (unsigned long long)(want); \
    checks++; \
    if (g_ != w_) { failures++; fprintf(stderr, "%s:%d: %s is 0x%llx, expected 0x%llx\n", __FILE__, __LINE__, \
                                        #got, g_, w_); } \
} while (0)

#define CONTAINS(text, part) do { \
    checks++; \
    if (!strstr(text, part)) { failures++; fprintf(stderr, "%s:%d: \"%s\" does not contain \"%s\"\n", __FILE__, \
                                                   __LINE__, text, part); } \
} while (0)

static inline int check_result(void)
{
    printf("%d checks, %d failures\n", checks, failures);
    return failures != 0;
}

/* xorshift: the same sequence every time */
static inline unsigned long long next_random(void)
{
    static unsigned long long s = 0x9e3779b97f4a7c15ull;
    s ^= s << 13; s ^= s >> 7; s ^= s << 17;
    return s;
}
#endif
