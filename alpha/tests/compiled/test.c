/* axp98 - one C program, compiled for Alpha (Windows) and for the host; both must print the same
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 *
 * Built and run by run.py. Every group prints one check value. run.py writes the seed and the mode into `control` in
 * the finished program, so one build serves many seeds. With control.detail the named group prints each value and
 * its source line, which shows the first one that differs.
 *
 * Only defined C is allowed here, apart from what -fwrapv and -fno-strict-aliasing define. Where Alpha defines a
 * result that C leaves open (conversion out of range), the host computes the Alpha rule with integers.
 */
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef long long s64;
typedef unsigned long long u64;

#define NOINLINE __attribute__((noinline))
#define PACKED __attribute__((packed))
typedef int order_fn(const void *, const void *);

struct control { char magic[16]; u64 seed, modes, detail; };
enum { MODE_IEEE = 1, MODE_SQRT = 2 };
volatile struct control control = { "axp98-control-1", 1, 0, 0 };

#ifdef HOST
#include <stdio.h>
#include <stdlib.h>
static void flush_text(const char *s, u32 n) { fwrite(s, 1, n, stdout); }
#else
__declspec(dllimport) void *GetStdHandle(u32);
__declspec(dllimport) int WriteFile(void *, const void *, u32, u32 *, void *);
__declspec(dllimport) void ExitProcess(u32);
__declspec(dllimport) void qsort(void *, u32, u32, order_fn *);
int _fltused = 1;

static void flush_text(const char *s, u32 n)
{
    u32 written;
    WriteFile(GetStdHandle((u32)-11), s, n, &written, 0);
}

/* Alpha has no divide instruction: the compiler calls these */
static u64 divide(u64 a, u64 b, u64 *rest)
{
    u64 q = 0, m = 0;
    for (int i = 63; i >= 0; i--) {
        u64 carry = m >> 63;
        m = m << 1 | (a >> i & 1);
        if (carry || m >= b) { m -= b; q |= 1ull << i; }
    }
    *rest = m;
    return q;
}
u64 _OtsDivide64Unsigned(u64 a, u64 b) { u64 m; return divide(a, b, &m); }
u64 _OtsRemainder64Unsigned(u64 a, u64 b) { u64 m; divide(a, b, &m); return m; }
s64 _OtsDivide64(s64 a, s64 b)
{
    u64 m, q = divide(a < 0 ? -(u64)a : (u64)a, b < 0 ? -(u64)b : (u64)b, &m);
    return (s64)((a < 0) != (b < 0) ? -q : q);
}
s64 _OtsRemainder64(s64 a, s64 b)
{
    u64 m;
    divide(a < 0 ? -(u64)a : (u64)a, b < 0 ? -(u64)b : (u64)b, &m);
    return (s64)(a < 0 ? -m : m);
}
int _OtsDivide32(int a, int b) { return (int)_OtsDivide64(a, b); }
int _OtsRemainder32(int a, int b) { return (int)_OtsRemainder64(a, b); }
u32 _OtsDivide32Unsigned(u32 a, u32 b) { return (u32)_OtsDivide64Unsigned(a, b); }
u32 _OtsRemainder32Unsigned(u32 a, u32 b) { return (u32)_OtsRemainder64Unsigned(a, b); }

void *memcpy(void *d, const void *s, u32 n)
{
    volatile u8 *p = d;
    const u8 *q = s;
    while (n--) *p++ = *q++;
    return d;
}
void *memset(void *d, int c, u32 n)
{
    volatile u8 *p = d;
    while (n--) *p++ = (u8)c;
    return d;
}
#endif

/* ---- output and check values ---------------------------------------------------------------------------- */

static char text[4096];
static u32 text_size;
static u64 hash, count;
static int group, detail;

static void put(char c)
{
    if (text_size == sizeof text) { flush_text(text, text_size); text_size = 0; }
    text[text_size++] = c;
}
static void put_string(const char *s) { while (*s) put(*s++); }
static void put_hex(u64 v, int digits) { while (digits--) put("0123456789abcdef"[v >> 4 * digits & 15]); }

static NOINLINE void mix(u32 line, u64 v)
{
    hash = (hash ^ v) * 1099511628211ull;
    hash ^= hash >> 29;
    count++;
    if (!detail) return;
    put_string("line "); put_hex(line, 4);
    put_string(" value "); put_hex(count, 8);
    put(' '); put_hex(v, 16); put('\n');
}
#define MIX(v) mix(__LINE__, (u64)(v))

static u64 state;
static NOINLINE u64 rnd(void)
{
    state ^= state << 13;
    state ^= state >> 7;
    state ^= state << 17;
    return state;
}
/* Often small, often near a power of two, else anything */
static NOINLINE u64 operand(void)
{
    u64 r = rnd(), v = rnd();
    switch (r & 7) {
    case 0: return v & 15;
    case 1: return -(v & 15);
    case 2: return (1ull << (r >> 8 & 63)) + (v & 3) - 1;
    case 3: return v >> (r >> 8 & 63);
    case 4: return (u64)((s64)v >> (r >> 8 & 63));
    case 5: return v & (r & 8 ? 0xff00ff00ff00ff00ull : 0x8080808080808080ull);
    default: return v;
    }
}

union real { double d; u64 u; };
union single { float f; u32 u; };
static double real(u64 u) { union real x; x.u = u; return x.d; }
static float single(u32 u) { union single x; x.u = u; return x.f; }
/* Which NaN comes out is not the same on every processor */
static u64 bits(double d)
{
    union real x;
    x.d = d;
    return (x.u & 0x7fffffffffffffffull) > 0x7ff0000000000000ull ? 0x7ff8000000000000ull : x.u;
}
static u32 fbits(float f)
{
    union single x;
    x.f = f;
    return (x.u & 0x7fffffff) > 0x7f800000 ? 0x7fc00000 : x.u;
}

/* ---- integers ------------------------------------------------------------------------------------------- */

static void integers(void)
{
    for (int i = 0; i < 6000; i++) {
        u64 r = operand(), q = operand();
        int a = (int)r, b = (int)q;
        MIX(a + b); MIX(a - b); MIX(a * b); MIX((s64)a * b); MIX((u64)(u32)a * (u32)b);
        MIX(r + q); MIX(r - q); MIX(r * q); MIX(r * 4 + q); MIX(r * 8 - q); MIX(a * 4 - b); MIX(a * 8 + b);
        MIX((u32)a >> (b & 31)); MIX(a >> (b & 31)); MIX(a << (b & 31));
        MIX(r >> (q & 63)); MIX((s64)r >> (q & 63)); MIX(r << (q & 63));
        MIX((s64)r < (s64)q); MIX(r < q); MIX((s64)r <= (s64)q); MIX(r <= q); MIX(r == q);
        MIX(a < b); MIX((u32)a < (u32)b); MIX(a < b ? a : b); MIX(r > q ? r : q);
        MIX(r & q); MIX(r & ~q); MIX(r | ~q); MIX(r ^ ~q); MIX(!r); MIX(r & 1 ? q : r);
        MIX((s64)(signed char)a + (short)b); MIX((u8)a ^ (u16)b); MIX((u16)r * (u8)q);
        MIX(r & 0xff00ff0000ffull); MIX(r * 1000003); MIX(a * -7);
    }
}

static void divisions(void)
{
    for (int i = 0; i < 1500; i++) {
        s64 a = (s64)operand(), b = (s64)operand();
        int c = (int)a, d = (int)b;
        if (!b) b = 3;
        if (!d) d = 7;
        MIX(a / 3); MIX(a % 1000); MIX(c / 10); MIX(c % 7); MIX((u32)c / 10); MIX((u64)a / 1000000007u);
        MIX(a / 16); MIX(c % 32);
        MIX((u64)a / (u64)b); MIX((u64)a % (u64)b); MIX((u32)c / (u32)d); MIX((u32)c % (u32)d);
        if (b != -1) { MIX(a / b); MIX(a % b); }
        if (d != -1) { MIX(c / d); MIX(c % d); }
    }
}

static void bit_counts(void)
{
    for (int i = 0; i < 4000; i++) {
        u64 v = operand();
        int c;
        if (!v) v = 1;
        MIX(__builtin_ctzll(v)); MIX(__builtin_clzll(v)); MIX(__builtin_popcountll(v)); MIX(__builtin_bswap64(v));
        MIX(__builtin_bswap32((u32)v)); MIX(__builtin_popcount((u32)v));
        MIX(v << 13 | v >> 51); MIX((u32)v << 7 | (u32)v >> 25);
        MIX(__builtin_add_overflow((int)v, (int)(v >> 32), &c)); MIX(c);
        MIX(__builtin_sub_overflow((int)v, (int)(v >> 32), &c)); MIX(c);
    }
}

/* ---- memory --------------------------------------------------------------------------------------------- */

struct mixed { u8 a; u16 b; int c; s64 d; double e; float f; short g[3]; };
struct PACKED odd { u8 a; u16 b; u32 c; u64 d; double e; float f; short g; };
struct fields { u32 a : 3, b : 11, c : 18; int d : 5, e : 20; };

static NOINLINE struct mixed make_mixed(u64 r)
{
    struct mixed x;
    x.a = (u8)r; x.b = (u16)(r >> 8); x.c = (int)(r >> 16); x.d = (s64)r * 3;
    x.e = (double)(int)(r >> 20) / 7.0; x.f = (float)(short)(r >> 9) * 0.25f;
    x.g[0] = (short)r; x.g[1] = (short)(r >> 5); x.g[2] = (short)(r >> 11);
    return x;
}

static void structures(void)
{
    static struct odd many[5];                                  /* 29 bytes each: every alignment */
    for (int i = 0; i < 2500; i++) {
        u64 r = rnd();
        struct mixed x = make_mixed(r), y;
        struct odd *o = &many[r % 5], copy;
        struct fields f = { 0 };
        y = x;
        MIX(y.a); MIX(y.b); MIX(y.c); MIX(y.d); MIX(bits(y.e)); MIX(fbits(y.f)); MIX(y.g[0]); MIX(y.g[1]); MIX(y.g[2]);
        o->a = (u8)r; o->b = (u16)(r >> 3); o->c += (u32)(r >> 11); o->d ^= r * 5; o->e = x.e; o->f = x.f; o->g = x.g[1];
        copy = many[(r >> 8) % 5];
        MIX(copy.a); MIX(copy.b); MIX(copy.c); MIX(copy.d); MIX(bits(copy.e)); MIX(fbits(copy.f)); MIX(copy.g);
        f.a = (u32)r; f.b = (u32)(r >> 7); f.c = (u32)(r >> 13); f.d = (int)(r >> 9); f.e = (int)(r >> 21);
        MIX(f.a); MIX(f.b); MIX(f.c); MIX(f.d); MIX(f.e);
    }
}

static void byte_strings(void)
{
    static u8 a[1024] __attribute__((aligned(8))), b[1024] __attribute__((aligned(8)));
    for (int i = 0; i < 1024; i++) { a[i] = (u8)rnd(); b[i] = 0; }
    for (int i = 0; i < 1500; i++) {
        u64 r = rnd();
        u32 from = r & 511, to = r >> 10 & 511, n = r >> 20 & 63, sum = 0;
        for (u32 j = 0; j < n; j++) b[to + j] = a[from + j] ^ (u8)j;
        *(u16 *)(b + (to & ~1u)) += 257;
        *(short *)(a + (from & ~1u)) -= (short)r;
        for (u32 j = 0; j < 64 && b[to + j]; j++) sum = sum * 31 + b[to + j];
        MIX(sum); MIX((signed char)b[to]); MIX(*(short *)(b + (from & ~1u)));
        MIX(*(u32 *)(a + (from & ~3u))); MIX(*(u64 *)(b + (to & ~7u)));
    }
}

static void atomics(void)
{
    static u32 w;
    static u64 q;
    for (int i = 0; i < 2000; i++) {
        u64 r = operand();
        u32 want = r & 1 ? w : (u32)r;
        MIX(__atomic_fetch_add(&w, (u32)r, __ATOMIC_SEQ_CST)); MIX(__atomic_exchange_n(&q, r, __ATOMIC_SEQ_CST));
        MIX(__atomic_fetch_add(&q, r * 3, __ATOMIC_SEQ_CST)); MIX(__atomic_fetch_sub(&w, 5, __ATOMIC_SEQ_CST));
        MIX(__atomic_compare_exchange_n(&w, &want, (u32)i, 0, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST)); MIX(want);
        MIX(w); MIX(q);
    }
}

/* ---- calls ---------------------------------------------------------------------------------------------- */

static NOINLINE int choose(int v)
{
    switch (v) {
    case 0: return 5;
    case 1: return 17;
    case 2: return -3;
    case 3: return 99;
    case 4: return 1;
    case 5: return 42;
    case 6: return 8;
    case 7: return -77;
    default: return v * 3;
    }
}

static NOINLINE s64 ten(int a, double b, s64 c, float d, u8 e, short f, int g, double i, s64 j, float k)
{
    return a + (s64)(b * 2) + c + (s64)(d * 4) + e + f + g + (s64)i + j + (s64)k;
}

static NOINLINE s64 variable(int n, ...)
{
    __builtin_va_list ap;
    s64 t = 0;
    __builtin_va_start(ap, n);
    for (int i = 0; i < n; i++) {
        t = t * 31 + __builtin_va_arg(ap, int);
        t += (s64)(__builtin_va_arg(ap, double) * 8);
        t ^= __builtin_va_arg(ap, s64);
    }
    __builtin_va_end(ap);
    return t;
}

static NOINLINE u32 ackermann(u32 m, u32 n)
{
    if (!m) return n + 1;
    return ackermann(m - 1, n ? ackermann(m, n - 1) : 1);
}

static int up(const void *a, const void *b)
{
    int x = *(const int *)a, y = *(const int *)b;
    return x < y ? -1 : x > y;
}
static int down(const void *a, const void *b) { return up(b, a); }
static order_fn *const orders[2] = { up, down };

static NOINLINE void sort(int *v, int lo, int hi, order_fn *order)
{
    int middle, i = lo, j = hi;
    if (lo >= hi) return;
    middle = v[(lo + hi) / 2];
    while (i <= j) {
        while (order(&v[i], &middle) < 0) i++;
        while (order(&v[j], &middle) > 0) j--;
        if (i <= j) { int t = v[i]; v[i++] = v[j]; v[j--] = t; }
    }
    sort(v, lo, j, order);
    sort(v, i, hi, order);
}

static void calls(void)
{
    static int v[1000];
    for (int i = 0; i < 1500; i++) {
        u64 r = rnd();
        MIX(ten((int)r, (int)r * 0.5, (s64)r >> 3, (short)r * 0.25f, (u8)r, (short)(r >> 3), (int)(r >> 7),
                (int)(r >> 9), (s64)r >> 5, (short)(r >> 1)));
        MIX(variable(3, (int)r, 1.5, (s64)r, (int)(r >> 8), -2.25, (s64)r >> 9, 7, 0.125, 11ll));
        MIX(choose((int)(r % 12)));
    }
    MIX(ackermann(2, 60));
    for (int k = 0; k < 4; k++) {
        for (int i = 0; i < 1000; i++) v[i] = (int)rnd();
        if (k < 2) sort(v, 0, 999, orders[k]);
        else qsort(v, 1000, sizeof v[0], orders[k - 2]);        /* calls back from the host */
        for (int i = 0; i < 1000; i++) MIX(v[i]);
    }
}

/* ---- floating point ------------------------------------------------------------------------------------- */

/* Without IEEE code generation, only finite values far from the limits are allowed */
static void ordinary_reals(void)
{
    for (int i = 0; i < 5000; i++) {
        double a = (double)(s64)rnd() / 4096.0, b = (double)((int)rnd() | 1);
        float f = (float)a, g = (float)b;
        MIX(bits(a + b)); MIX(bits(a - b)); MIX(bits(a * b)); MIX(bits(a / b)); MIX(bits(-a)); MIX(bits(a * b + 1.0));
        MIX(fbits(f + g)); MIX(fbits(f - g)); MIX(fbits(f * g)); MIX(fbits(f / g)); MIX(bits(f)); MIX(bits((double)f * g));
        MIX((s64)(b * 0.75)); MIX((int)(b / 3)); MIX((u64)__builtin_fabs(a)); MIX((u32)__builtin_fabs(b));
        MIX(a < b); MIX(a <= b); MIX(a == b); MIX(a != b); MIX(a > b); MIX(a >= b); MIX(bits(a > b ? a : b));
        MIX(fbits((float)(int)rnd())); MIX(fbits((float)(s64)rnd())); MIX(bits((double)rnd()));
        MIX(bits(__builtin_copysign(a, b)));
    }
}

/* Alpha: rounded towards zero, and out of range the low 64 bits; 0 for infinities and NaN */
static NOINLINE s64 to_s64(double d)
{
#ifdef HOST
    union real x;
    int e;
    u64 m;
    x.d = d;
    e = (int)(x.u >> 52 & 0x7ff) - 1075;
    m = (x.u & 0xfffffffffffffull) | 1ull << 52;
    if (e == 0x7ff - 1075 || e >= 64 || e <= -53) m = 0;
    else m = e >= 0 ? m << e : m >> -e;
    return (s64)(x.u >> 63 ? -m : m);
#else
    return (s64)d;
#endif
}

static NOINLINE double hard_real(void)
{
    static const u64 hard[] = {
        0, 1, 0x000fffffffffffffull, 0x0010000000000000ull, 0x0010000000000001ull,          /* 0, denormals, smallest */
        0x3ff0000000000000ull, 0x3ff0000000000001ull, 0x3fefffffffffffffull, 0x3ff8000000000000ull,
        0x7fefffffffffffffull, 0x7ff0000000000000ull, 0x7ff8000000000000ull, 0x7ff0000000000001ull, /* large, inf, NaN */
        0x36a0000000000000ull, 0x3690000000000000ull, 0x3690000000000001ull, 0x380fffffffffffffull, /* float limits */
        0x3810000000000000ull, 0x380fffffc0000000ull, 0x47efffffe0000000ull, 0x47efffffefffffffull, 0x47effffff0000000ull,
        0x41dfffffffc00000ull, 0x41e0000000000000ull, 0x41efffffffe00000ull, 0x41f0000000000000ull, /* 2^31, 2^32 */
        0x43dfffffffffffffull, 0x43e0000000000000ull, 0x43efffffffffffffull, 0x43f0000000000000ull, /* 2^63, 2^64 */
        0x4330000000000001ull, 0x4340000000000001ull, 0x3fe0000000000000ull, 0x3fdfffffffffffffull, 0x44b0000000000001ull,
    };
    u64 r = rnd(), v = rnd();
    switch (r & 7) {
    case 0: case 1: case 2: case 3: return real(hard[(r >> 8) % (sizeof hard / sizeof hard[0])] | (r & 16) << 59);
    case 4: return real(v);
    case 5: return real((v & 0x800fffffffffffffull) | (0x3c0 + (r >> 8) % 128) << 52);      /* near 1 */
    case 6: return real((v & 0x800fffffffffffffull) | (0x360 + (r >> 8) % 64) << 52);       /* small as a float */
    default: return real((v & 0x8000000000000000ull) | v >> (12 + (r >> 8) % 52));          /* denormal */
    }
}

static NOINLINE float hard_single(void)
{
    static const u32 hard[] = { 0, 1, 0x007fffff, 0x00800000, 0x00800001, 0x3f800000, 0x3f800001, 0x3f7fffff, 0x7f7fffff,
                                0x7f800000, 0x7fc00000, 0x7f800001, 0x4b000001, 0x4effffff, 0x4f000000, 0x5f000000 };
    u64 r = rnd();
    return single(r & 3 ? hard[(r >> 8) & 15] | (u32)(r & 16) << 27 : (u32)(r >> 32));
}

static void hard_reals(void)
{
    for (int i = 0; i < 8000; i++) {
        double a = hard_real(), b = hard_real();
        float f = hard_single(), g = hard_single();
        MIX(bits(a)); MIX(bits(b));
        MIX(bits(a + b)); MIX(bits(a - b)); MIX(bits(a * b)); MIX(bits(a / b)); MIX(fbits((float)a)); MIX(bits(f));
        MIX(fbits(f + g)); MIX(fbits(f - g)); MIX(fbits(f * g)); MIX(fbits(f / g)); MIX(bits((double)f / b));
        MIX(a < b); MIX(a <= b); MIX(a == b); MIX(a != b); MIX(a > b); MIX(a >= b); MIX(__builtin_isunordered(a, b));
        MIX(f < g); MIX(f <= g); MIX(f == g); MIX(f != g); MIX(!(f < g)); MIX(!(a >= b));
        MIX(bits(a > b ? a : b)); MIX(fbits(f < g ? f : g)); MIX(a == a ? 1 : 2); MIX(a > 0 ? 1 : a < 0 ? 2 : 3);
        MIX(bits(-a)); MIX(bits(__builtin_fabs(a))); MIX(bits(__builtin_copysign(a, b)));
        MIX(to_s64(a)); MIX(to_s64(f)); MIX((int)to_s64(b));
        if (a >= 0 && a < 18446744073709551616.0) MIX((u64)a);
        if (b > -2147483649.0 && b < 2147483648.0) MIX((int)b);
    }
}

#if defined HOST || defined SQRT
#ifdef HOST
static double root(double d) { return __builtin_sqrt(d); }
static float rootf(float f) { return __builtin_sqrtf(f); }
#else                           /* the compiler calls a library function instead of using these instructions */
static double root(double d) { double r; __asm__("sqrtt/su %1,%0" : "=&f"(r) : "f"(d)); return r; }
static float rootf(float f) { float r; __asm__("sqrts/su %1,%0" : "=&f"(r) : "f"(f)); return r; }
#endif
static void square_roots(void)
{
    for (int i = 0; i < 4000; i++) {
        double a = __builtin_fabs(hard_real());
        float f = __builtin_fabsf(hard_single());
        MIX(bits(root(a))); MIX(fbits(rootf(f)));
        if (i % 16 == 0) MIX(bits(root(-a)));
    }
}
#endif

/* Long chains, where one wrong bit grows */
static void chains(void)
{
    double x = 0.3 + (double)(control.seed % 1000) / 4096.0, sum = 0, m[6][6], t;
    float y = 0.7f;
    for (int i = 0; i < 20000; i++) { x = 3.9375 * x * (1.0 - x); sum += x; y = y * 0.99609375f + (float)x; }
    MIX(bits(x)); MIX(bits(sum)); MIX(fbits(y));
    for (int i = 0; i < 6; i++) for (int j = 0; j < 6; j++) m[i][j] = 1.0 / (i + j + 1) + (i == j ? x + 1.0 : 0.0);
    for (int k = 0; k < 6; k++)
        for (int i = k + 1; i < 6; i++) {
            t = m[i][k] / m[k][k];
            for (int j = k; j < 6; j++) m[i][j] -= t * m[k][j];
        }
    for (int i = 0; i < 6; i++) for (int j = i; j < 6; j++) MIX(bits(m[i][j]));
}

/* ---- all groups ----------------------------------------------------------------------------------------- */

static void run(const char *name, void (*f)(void))
{
    group++;
    detail = control.detail == (u64)group;
    state = control.seed * 0x9e3779b97f4a7c15ull + (u64)group * 0x2545f4914f6cdd1dull;
    if (!state) state = 1;
    hash = 1;
    count = 0;
    f();
    put_string(name); put(' '); put_hex(hash, 16); put('\n');
}

static void run_all(void)
{
    run("integers", integers);
    run("divisions", divisions);
    run("bit-counts", bit_counts);
    run("structures", structures);
    run("byte-strings", byte_strings);
    run("atomics", atomics);
    run("calls", calls);
    run("ordinary-reals", ordinary_reals);
    run("chains", chains);
    if (control.modes & MODE_IEEE) run("hard-reals", hard_reals);
#if defined HOST || defined SQRT
    if (control.modes & MODE_SQRT) run("square-roots", square_roots);
#endif
    put_string("end\n");
    flush_text(text, text_size);
}

#ifdef HOST
int main(void) { run_all(); return 0; }
#else
void start(void) { run_all(); ExitProcess(0); }
#endif
