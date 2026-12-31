/* axp98 - minimal host functions for running Alpha console programs in tests
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 *
 * Every import that is not guest code gets its own address in a range that is never readable. When the guest jumps
 * there, axp_run stops, the function for that address runs here, and the guest continues at its return address.
 * Files can be read but not created, changed or deleted.
 */
#define _GNU_SOURCE
#include "host.h"
#include <ctype.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#define THUNK_SIZE   16u
#define THUNK_RANGE  0x100000u
#define HEAP_SIZE    0x10000000u
#define GUARD        0x4000u            /* two Alpha pages: stack probes step by 8 KB */
#define BAD_HANDLE   0xffffffffu

enum { ERR_FILE_NOT_FOUND = 2, ERR_ACCESS_DENIED = 5, ERR_INVALID_HANDLE = 6, ERR_NO_MEMORY = 8,
       ERR_NO_MORE_FILES = 18, ERR_INVALID_PARAMETER = 87, ERR_SMALL_BUFFER = 122, ERR_MOD_NOT_FOUND = 126,
       ERR_PROC_NOT_FOUND = 127 };

/* Offsets in the 32-bit TEB */
enum { TEB_STACK_BASE = 0x04, TEB_STACK_LIMIT = 0x08, TEB_SELF = 0x18, TEB_THREAD_ID = 0x24, TEB_PEB = 0x30,
       TEB_LAST_ERROR = 0x34, TEB_SOFT_FPCR = 0xc8 };

void *host_ptr(uint32_t addr) { return (void *)(uintptr_t)addr; }

static void put32(uint32_t addr, uint32_t v) { memcpy(host_ptr(addr), &v, 4); }
static uint32_t get32(uint32_t addr) { uint32_t v; memcpy(&v, host_ptr(addr), 4); return v; }

/* ---- leaving the guest ----------------------------------------------------------------------------------- */

static __attribute__((noreturn, format(printf, 2, 3))) void stop(host *h, const char *fmt, ...)
{
    va_list ap;

    va_start(ap, fmt);
    vsnprintf(h->stop_reason, sizeof(h->stop_reason), fmt, ap);
    va_end(ap);
    longjmp(h->leave, 1);
}

/* The engine reports a guest memory fault as an ordinary host fault; the guest pc is in the cpu structure. */
static _Thread_local host *current;

static void on_fault(int sig, siginfo_t *si, void *context)
{
    host *h = current;
    unsigned long long bad = (uintptr_t)si->si_addr, pc;
    uint32_t index;

    (void)context;
    if (!h || !h->running) {
        signal(sig, SIG_DFL);           /* a fault of our own: let it happen again and be reported */
        return;
    }
    pc = h->cpu.pc;
    index = (uint32_t)(bad - h->thunks) / THUNK_SIZE;
    if (bad >= h->thunks && bad < h->thunks + THUNK_RANGE && index < h->thunk_count)
        stop(h, "data import %s is not supported (used at pc 0x%llx)", h->thunk_names[index], pc);
    stop(h, "memory fault at address 0x%llx, pc 0x%llx", bad, pc);
}

/* ---- guest memory ---------------------------------------------------------------------------------------- */

static uint32_t map(host *h, uint32_t size)
{
    uint32_t a = axp_lowmem_reserve(h->low, 0, size);

    if (a && mprotect(host_ptr(a), size, PROT_READ | PROT_WRITE)) return 0;
    return a;
}

/* Blocks are powers of two with a 16-byte header that holds the power and the requested size */
uint32_t host_alloc(host *h, uint32_t size)
{
    unsigned k = 5;
    uint32_t a;

    if (size > HEAP_SIZE / 2) return 0;
    while ((1u << k) < size + 16) k++;
    if ((a = h->free_list[k])) {
        h->free_list[k] = get32(a + 16);
    } else {
        if ((1u << k) > HEAP_SIZE - h->heap_used) return 0;
        a = h->heap + h->heap_used;
        h->heap_used += 1u << k;
    }
    put32(a, k);
    put32(a + 4, size);
    memset(host_ptr(a + 16), 0, (1u << k) - 16);
    return a + 16;
}

static int is_block(const host *h, uint32_t p)
{
    return p >= h->heap + 16 && p < h->heap + h->heap_used && !(p & 15) && get32(p - 16) - 5 < 27 &&
           get32(p - 12) != BAD_HANDLE;
}

void host_release(host *h, uint32_t p)
{
    uint32_t k;

    if (!is_block(h, p)) return;
    k = get32(p - 16);
    put32(p, h->free_list[k]);
    put32(p - 12, BAD_HANDLE);          /* marks it as free */
    h->free_list[k] = p - 16;
}

static uint32_t new_string(host *h, const char *s, size_t n)
{
    uint32_t a = host_alloc(h, (uint32_t)n);
    if (a) memcpy(host_ptr(a), s, n);
    return a;
}

static uint32_t new_wide(host *h, const char *s, size_t n)
{
    uint32_t a = host_alloc(h, (uint32_t)n * 2);
    for (size_t i = 0; a && i < n; i++) ((uint16_t *)host_ptr(a))[i] = (uint8_t)s[i];
    return a;
}

/* ---- host functions -------------------------------------------------------------------------------------- */

typedef struct { host *h; const uint64_t *r; } call;         /* the caller's registers */

/* 32-bit arguments are sign-extended in their 8-byte positions; the low half is the value */
static uint32_t arg(const call *c, unsigned n)
{
    if (n < 6) return (uint32_t)c->r[AXP_A0 + n];
    return get32((uint32_t)c->r[AXP_SP] + 8 * (n - 6));
}
static uint32_t set_error(const call *c, uint32_t code) { put32(c->h->teb + TEB_LAST_ERROR, code); return 0; }

#define FN(name) static uint32_t f_##name(const call *c)
#define A(n) arg(c, n)

FN(zero) { (void)c; return 0; }
FN(one)  { (void)c; return 1; }

static __attribute__((noreturn)) void leave(host *h, uint32_t code)
{
    h->exit_code = code;
    h->stop_reason[0] = 0;
    longjmp(h->leave, 1);
}
FN(ExitProcess) { leave(c->h, A(0)); }
FN(TerminateProcess) { leave(c->h, A(1)); }
FN(GetVersion) { (void)c; return 0x05650004; }               /* Windows NT 4.0, build 1381 */
FN(GetVersionExA)
{
    uint32_t p = A(0);
    put32(p + 4, 4); put32(p + 8, 0); put32(p + 12, 1381); put32(p + 16, 2);
    memset(host_ptr(p + 20), 0, 128);
    return 1;
}
FN(GetLastError) { return get32(c->h->teb + TEB_LAST_ERROR); }
FN(SetLastError) { return set_error(c, A(0)); }
FN(GetCurrentProcess) { (void)c; return BAD_HANDLE; }
FN(GetCurrentThread) { (void)c; return 0xfffffffe; }
FN(GetCurrentThreadId) { return get32(c->h->teb + TEB_THREAD_ID); }
FN(GetCommandLineA) { return c->h->cmdline_a; }
FN(GetCommandLineW) { return c->h->cmdline_w; }
FN(GetEnvironmentStringsA) { return c->h->env_a; }
FN(GetEnvironmentStringsW) { return c->h->env_w; }
FN(GetACP) { (void)c; return 1252; }
FN(GetCPInfo)
{
    uint32_t p = A(1);
    memset(host_ptr(p), 0, 20);
    put32(p, 1);
    *(char *)host_ptr(p + 4) = '?';
    return 1;
}
FN(GetStartupInfoA)
{
    memset(host_ptr(A(0)), 0, 68);
    put32(A(0), 68);
    return 0;
}
FN(GetModuleFileNameA)
{
    const axp_module *m = A(0) ? axp_space_find_address(&c->h->space, A(0)) : NULL;
    const char *s = m ? m->name : c->h->program;
    uint32_t n = (uint32_t)strlen(s), size = A(2);

    if (!size) return 0;
    if (n >= size) n = size - 1;
    memcpy(host_ptr(A(1)), s, n);
    ((char *)host_ptr(A(1)))[n] = 0;
    return n;
}
FN(GetModuleHandleA)
{
    const axp_module *m;
    if (!A(0)) return c->h->space.count ? c->h->space.modules[0]->pe->base : 0;
    m = axp_space_find(&c->h->space, host_ptr(A(0)));
    return m ? m->pe->base : set_error(c, ERR_MOD_NOT_FOUND);
}
FN(GetProcAddress)
{
    const axp_module *m = axp_space_find_address(&c->h->space, A(0));
    uint32_t n = A(1), a = 0;

    if (m) a = axp_space_export(&c->h->space, m->name, n >> 16 ? host_ptr(n) : NULL, (uint16_t)n, NULL, 0);
    return a ? a : set_error(c, ERR_PROC_NOT_FOUND);
}
FN(LoadLibraryA) { return set_error(c, ERR_MOD_NOT_FOUND); }
FN(Sleep) { struct timespec t = { A(0) / 1000, (long)(A(0) % 1000) * 1000000 }; nanosleep(&t, NULL); return 0; }

FN(TlsAlloc) { return c->h->tls_used == 64 ? BAD_HANDLE : c->h->tls_used++; }
FN(TlsGetValue) { set_error(c, 0); return A(0) < 64 ? c->h->tls[A(0)] : 0; }
FN(TlsSetValue) { if (A(0) >= 64) return 0; c->h->tls[A(0)] = A(1); return 1; }

FN(HeapCreate) { return c->h->heap; }
FN(HeapAlloc) { return host_alloc(c->h, A(2)); }             /* always zeroed */
FN(HeapFree) { host_release(c->h, A(2)); return 1; }
FN(HeapSize) { return is_block(c->h, A(2)) ? get32(A(2) - 12) : BAD_HANDLE; }
FN(HeapReAlloc)
{
    uint32_t old = A(2), size = A(3), n, a;

    if (!is_block(c->h, old)) return 0;
    n = get32(old - 12);
    if (!(a = host_alloc(c->h, size))) return 0;
    memcpy(host_ptr(a), host_ptr(old), n < size ? n : size);
    host_release(c->h, old);
    return a;
}
FN(VirtualAlloc)
{
    uint32_t addr = A(0), size = A(1), type = A(2), from, to;

    if (!size || size > 0x40000000) return set_error(c, ERR_INVALID_PARAMETER);
    if (!addr || type & 0x2000) {                            /* MEM_RESERVE */
        from = axp_lowmem_reserve(c->h->low, addr & ~0xffffu, size + (addr & 0xffff));
        if (!from) return set_error(c, ERR_NO_MEMORY);
        addr = from + (addr & 0xffff);
    }
    if (type & 0x1000) {                                     /* MEM_COMMIT, whole Alpha pages */
        from = addr & ~0x1fffu;
        to = (addr + size + 0x1fff) & ~0x1fffu;
        if (to <= from || to > 0x7fff0000) return set_error(c, ERR_INVALID_PARAMETER);
        if (mprotect(host_ptr(from), to - from, PROT_READ | PROT_WRITE)) return set_error(c, ERR_INVALID_PARAMETER);
        return from;
    }
    return addr;
}

FN(RtlMoveMemory) { memmove(host_ptr(A(0)), host_ptr(A(1)), A(2)); return 0; }
FN(RtlFillMemory) { memset(host_ptr(A(0)), (int)A(2), A(1)); return 0; }

/* Handles are host file descriptors + 0x100 */
static int fd_of(uint32_t handle) { return handle >= 0x100 && handle < 0x500 ? (int)(handle - 0x100) : -1; }

FN(GetStdHandle)
{
    uint32_t n = (uint32_t)-10 - A(0);                       /* -10 input, -11 output, -12 error */
    return n < 3 ? 0x100 + n : BAD_HANDLE;
}
FN(GetFileType)
{
    struct stat st;
    if (fd_of(A(0)) < 0 || fstat(fd_of(A(0)), &st)) return set_error(c, ERR_INVALID_HANDLE);
    return S_ISREG(st.st_mode) ? 1 : S_ISCHR(st.st_mode) ? 2 : 3;
}
FN(WriteFile)
{
    int fd = fd_of(A(0));
    ssize_t n;

    if (fd != 1 && fd != 2) return set_error(c, ERR_ACCESS_DENIED);
    n = write(fd, host_ptr(A(1)), A(2));
    if (A(3)) put32(A(3), n < 0 ? 0 : (uint32_t)n);
    return n < 0 ? set_error(c, ERR_INVALID_HANDLE) : 1;
}
FN(ReadFile)
{
    ssize_t n = read(fd_of(A(0)), host_ptr(A(1)), A(2));

    if (A(3)) put32(A(3), n < 0 ? 0 : (uint32_t)n);
    return n < 0 ? set_error(c, ERR_INVALID_HANDLE) : 1;
}
FN(CloseHandle)
{
    if (fd_of(A(0)) > 2) close(fd_of(A(0)));
    return 1;
}
FN(SetFilePointer)
{
    off_t n = lseek(fd_of(A(0)), (int32_t)A(1), A(3) == 0 ? SEEK_SET : A(3) == 1 ? SEEK_CUR : SEEK_END);

    if (n < 0) { set_error(c, ERR_INVALID_HANDLE); return BAD_HANDLE; }
    if (A(2)) put32(A(2), (uint32_t)((uint64_t)n >> 32));
    return (uint32_t)n;
}

static void host_path(char *out, size_t size, const char *guest)
{
    if (isalpha((unsigned char)guest[0]) && guest[1] == ':') guest += 2;
    snprintf(out, size, "%s", guest);
    for (; *out; out++)
        if (*out == '\\') *out = '/';
}
FN(CreateFileA)
{
    char path[1024];
    int fd;

    if (A(1) & 0x40000000 || A(4) != 3) {                    /* GENERIC_WRITE, or not OPEN_EXISTING */
        set_error(c, ERR_ACCESS_DENIED);
        return BAD_HANDLE;
    }
    host_path(path, sizeof(path), host_ptr(A(0)));
    fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0 || fd >= 0x400) {
        if (fd >= 0) close(fd);
        set_error(c, ERR_FILE_NOT_FOUND);
        return BAD_HANDLE;
    }
    return (uint32_t)fd + 0x100;
}
FN(GetFileAttributesA)
{
    char path[1024];
    struct stat st;

    host_path(path, sizeof(path), host_ptr(A(0)));
    if (stat(path, &st)) { set_error(c, ERR_FILE_NOT_FOUND); return BAD_HANDLE; }
    return S_ISDIR(st.st_mode) ? 0x10 : 0x80;
}

/* Absolute form of a guest path: drive C, backslashes, "." and ".." resolved. 0 if it does not fit. */
static uint32_t full_path(char *out, uint32_t size, const char *guest)
{
    char all[2100], cwd[1024];
    uint32_t n = 2;
    int drive = isalpha((unsigned char)guest[0]) && guest[1] == ':';

    if (size < 4 || strlen(guest) > 1000 || !getcwd(cwd, sizeof(cwd))) return 0;
    out[0] = drive ? guest[0] : 'C';
    out[1] = ':';
    if (drive) guest += 2;
    snprintf(all, sizeof(all), "%s/%s", *guest == '\\' || *guest == '/' ? "" : cwd, guest);
    for (char *p = strtok(all, "/\\"); p; p = strtok(NULL, "/\\")) {
        size_t len = strlen(p);
        if (!strcmp(p, ".")) continue;
        if (!strcmp(p, "..")) {
            while (n > 2 && out[--n] != '\\') ;
            continue;
        }
        if (n + len + 2 > size) return 0;
        out[n++] = '\\';
        memcpy(out + n, p, len);
        n += (uint32_t)len;
    }
    if (n == 2) out[n++] = '\\';
    out[n] = 0;
    return n;
}
FN(GetFullPathNameA)                                         /* (name, size, buffer, start of the last part) */
{
    char path[2100];
    uint32_t n = full_path(path, sizeof(path), host_ptr(A(0)));

    if (!n) return set_error(c, ERR_INVALID_PARAMETER);
    if (n >= A(1)) return n + 1;
    memcpy(host_ptr(A(2)), path, n + 1);
    if (A(3)) put32(A(3), path[n - 1] == '\\' ? 0 : A(2) + (uint32_t)(strrchr(path, '\\') + 1 - path));
    return n;
}
FN(GetCurrentDirectoryA)
{
    char path[2100];
    uint32_t n = full_path(path, sizeof(path), ".");

    if (!n) return set_error(c, ERR_INVALID_PARAMETER);
    if (n >= A(0)) return n + 1;
    memcpy(host_ptr(A(1)), path, n + 1);
    return n;
}

/* Only a plain name, no wildcards: enough for programs that look every argument up first */
FN(FindFirstFileA)
{
    char path[1024];
    struct stat st;
    const char *base;
    uint32_t p = A(1);

    host_path(path, sizeof(path), host_ptr(A(0)));
    if (stat(path, &st)) { set_error(c, ERR_FILE_NOT_FOUND); return BAD_HANDLE; }
    base = strrchr(path, '/') ? strrchr(path, '/') + 1 : path;
    memset(host_ptr(p), 0, 318);
    put32(p, S_ISDIR(st.st_mode) ? 0x10 : 0x80);
    put32(p + 28, (uint32_t)((uint64_t)st.st_size >> 32));
    put32(p + 32, (uint32_t)st.st_size);
    snprintf(host_ptr(p + 44), 260, "%.259s", base);
    return 0x1000;
}
FN(FindNextFileA) { return set_error(c, ERR_NO_MORE_FILES); }

/* Text functions for characters below 256, treating the code page as Latin-1 */
FN(MultiByteToWideChar)
{
    const uint8_t *s = host_ptr(A(2));
    uint32_t n = A(3) == BAD_HANDLE ? (uint32_t)strlen((const char *)s) + 1 : A(3), room = A(5);

    if (!room) return n;
    if (room < n) return set_error(c, ERR_SMALL_BUFFER);
    for (uint32_t i = 0; i < n; i++) ((uint16_t *)host_ptr(A(4)))[i] = s[i];
    return n;
}
FN(WideCharToMultiByte)
{
    const uint16_t *s = host_ptr(A(2));
    uint32_t n = A(3), room = A(5);

    if (n == BAD_HANDLE) for (n = 1; s[n - 1]; n++) ;
    if (A(7)) put32(A(7), 0);
    if (!room) return n;
    if (room < n) return set_error(c, ERR_SMALL_BUFFER);
    for (uint32_t i = 0; i < n; i++) ((uint8_t *)host_ptr(A(4)))[i] = s[i] < 256 ? (uint8_t)s[i] : '?';
    return n;
}
static uint16_t char_type(uint32_t ch)                       /* CT_CTYPE1 bits, ASCII only */
{
    int i = (int)ch;
    unsigned t = 0;

    if (ch > 127) return 0;
    if (isupper(i)) t |= 0x01;
    if (islower(i)) t |= 0x02;
    if (isdigit(i)) t |= 0x04;
    if (isspace(i)) t |= 0x08;
    if (ispunct(i)) t |= 0x10;
    if (iscntrl(i)) t |= 0x20;
    if (i == ' ' || i == '\t') t |= 0x40;
    if (isxdigit(i)) t |= 0x80;
    if (isalpha(i)) t |= 0x100;
    return (uint16_t)t;
}
FN(GetStringTypeW)
{
    for (uint32_t i = 0; i < A(2); i++)
        ((uint16_t *)host_ptr(A(3)))[i] = char_type(((uint16_t *)host_ptr(A(1)))[i]);
    return 1;
}
FN(GetStringTypeA)                                           /* (locale, type, string, count, out) */
{
    for (uint32_t i = 0; i < A(3); i++)
        ((uint16_t *)host_ptr(A(4)))[i] = char_type(((uint8_t *)host_ptr(A(2)))[i]);
    return 1;
}
static uint32_t map_case(uint32_t flags, uint32_t ch)
{
    if (ch > 127) return ch;
    return (uint32_t)(flags & 0x100 ? tolower((int)ch) : flags & 0x200 ? toupper((int)ch) : (int)ch);
}
FN(LCMapStringW)
{
    uint32_t n = A(3);
    if (A(5) && A(5) < n) return 0;
    for (uint32_t i = 0; A(5) && i < n; i++)
        ((uint16_t *)host_ptr(A(4)))[i] = (uint16_t)map_case(A(1), ((uint16_t *)host_ptr(A(2)))[i]);
    return n;
}
FN(LCMapStringA)
{
    uint32_t n = A(3);
    if (A(5) && A(5) < n) return 0;
    for (uint32_t i = 0; A(5) && i < n; i++)
        ((uint8_t *)host_ptr(A(4)))[i] = (uint8_t)map_case(A(1), ((uint8_t *)host_ptr(A(2)))[i]);
    return n;
}
/* (locale, flags, string 1, length 1, string 2, length 2); plain character order, 1 = less, 2 = equal, 3 = greater */
static uint32_t compare(const call *c, int wide)
{
    const uint8_t *s[2] = { host_ptr(A(2)), host_ptr(A(4)) };
    int32_t left[2] = { (int32_t)A(3), (int32_t)A(5) };

    for (;;) {
        uint32_t ch[2];
        for (int i = 0; i < 2; i++) {
            ch[i] = !left[i] ? 0 : wide ? (uint32_t)(s[i][0] | s[i][1] << 8) : s[i][0];
            if (ch[i]) {
                s[i] += 1 + wide;
                if (left[i] > 0) left[i]--;
            }
            if (A(1) & 1) ch[i] = map_case(0x100, ch[i]);    /* NORM_IGNORECASE */
        }
        if (ch[0] != ch[1]) return ch[0] < ch[1] ? 1 : 3;
        if (!ch[0]) return 2;
    }
}
FN(CompareStringA) { return compare(c, 0); }
FN(CompareStringW) { return compare(c, 1); }
static uint32_t system_time(uint32_t p, int local)
{
    struct timespec now;
    struct tm tm;

    clock_gettime(CLOCK_REALTIME, &now);
    if (local) localtime_r(&now.tv_sec, &tm);
    else       gmtime_r(&now.tv_sec, &tm);
    uint16_t v[8] = { (uint16_t)(tm.tm_year + 1900), (uint16_t)(tm.tm_mon + 1), (uint16_t)tm.tm_wday,
                      (uint16_t)tm.tm_mday, (uint16_t)tm.tm_hour, (uint16_t)tm.tm_min, (uint16_t)tm.tm_sec,
                      (uint16_t)(now.tv_nsec / 1000000) };
    memcpy(host_ptr(p), v, sizeof(v));
    return 0;
}
FN(GetSystemTime) { return system_time(A(0), 0); }
FN(GetLocalTime) { return system_time(A(0), 1); }
FN(GetSystemTimeAsFileTime)                                  /* 100 ns units since 1601 */
{
    struct timespec now;
    uint64_t t;

    clock_gettime(CLOCK_REALTIME, &now);
    t = ((uint64_t)now.tv_sec + 11644473600u) * 10000000u + (uint64_t)now.tv_nsec / 100;
    memcpy(host_ptr(A(0)), &t, 8);
    return 0;
}
/* The host's offset from UTC as it is now, summer time included, as a zone without summer time: right for the present,
 * one hour off for dates in the other half of the year. */
FN(GetTimeZoneInformation)
{
    time_t now = time(NULL);
    struct tm tm;

    localtime_r(&now, &tm);
    memset(host_ptr(A(0)), 0, 172);
    put32(A(0), (uint32_t)(-tm.tm_gmtoff / 60));
    for (int i = 0; i < 31 && tm.tm_zone[i]; i++) ((uint16_t *)host_ptr(A(0) + 4))[i] = (uint8_t)tm.tm_zone[i];
    return 0;                                                /* TIME_ZONE_ID_UNKNOWN: no summer time */
}
FN(GetTickCount)
{
    struct timespec now;
    (void)c;
    clock_gettime(CLOCK_MONOTONIC, &now);
    return (uint32_t)((uint64_t)now.tv_sec * 1000 + (uint64_t)now.tv_nsec / 1000000);
}
FN(GlobalMemoryStatus)                                       /* a fixed, modest machine: 64 MB, half of it free */
{
    static const uint32_t v[8] = { 32, 50, 0x4000000, 0x2000000, 0x8000000, 0x4000000, 0x7ffe0000, 0x60000000 };
    memcpy(host_ptr(A(0)), v, sizeof(v));
    return 0;
}
FN(OutputDebugStringA) { fprintf(stderr, "debug: %s", (const char *)host_ptr(A(0))); (void)c; return 0; }
FN(GetUserDefaultLCID) { (void)c; return 0x409; }

static const struct host_function { const char *name; uint32_t (*fn)(const call *); } functions[] = {
#define F(n) { #n, f_##n }
#define ALIAS(n, f) { #n, f_##f }
    F(ExitProcess), F(TerminateProcess), F(GetVersion), F(GetVersionExA), F(GetLastError), F(SetLastError),
    F(GetCurrentProcess), F(GetCurrentThread), F(GetCurrentThreadId), ALIAS(GetCurrentProcessId, GetCurrentThreadId),
    F(GetCommandLineA), F(GetCommandLineW), ALIAS(GetEnvironmentStrings, GetEnvironmentStringsA),
    F(GetEnvironmentStringsA), F(GetEnvironmentStringsW), ALIAS(FreeEnvironmentStringsA, one),
    ALIAS(FreeEnvironmentStringsW, one), ALIAS(GetEnvironmentVariableA, zero), ALIAS(SetEnvironmentVariableA, one),
    F(GetACP), ALIAS(GetOEMCP, GetACP), F(GetCPInfo), F(GetStartupInfoA), F(GetModuleFileNameA), F(GetModuleHandleA),
    F(GetProcAddress), F(LoadLibraryA), F(Sleep), ALIAS(Beep, one), ALIAS(SetErrorMode, zero),
    ALIAS(SetUnhandledExceptionFilter, zero), ALIAS(SetConsoleCtrlHandler, one),
    ALIAS(InitializeCriticalSection, zero), ALIAS(DeleteCriticalSection, zero),
    ALIAS(EnterCriticalSection, zero), ALIAS(LeaveCriticalSection, zero),        /* there is one guest thread */
    F(TlsAlloc), F(TlsGetValue), F(TlsSetValue), ALIAS(TlsFree, one),
    F(HeapCreate), ALIAS(GetProcessHeap, HeapCreate), ALIAS(HeapDestroy, one), F(HeapAlloc), F(HeapFree), F(HeapSize),
    F(HeapReAlloc), ALIAS(HeapValidate, one), ALIAS(HeapCompact, zero), F(VirtualAlloc),
    ALIAS(VirtualFree, one),                                 /* keeps the memory: a test run is short */
    F(RtlMoveMemory), F(RtlFillMemory),
    F(GetStdHandle), ALIAS(SetStdHandle, one), ALIAS(SetHandleCount, one), F(GetFileType), F(WriteFile),
    ALIAS(WriteConsoleA, WriteFile), F(ReadFile), ALIAS(ReadConsoleA, ReadFile), ALIAS(FlushFileBuffers, one),
    ALIAS(GetConsoleMode, zero), ALIAS(SetConsoleMode, zero),
    F(CloseHandle), F(SetFilePointer), F(CreateFileA), F(GetFileAttributesA), F(FindFirstFileA), F(FindNextFileA),
    ALIAS(FindClose, one), F(MultiByteToWideChar), F(WideCharToMultiByte), F(GetStringTypeW), F(GetStringTypeA),
    F(LCMapStringW), F(LCMapStringA), F(CompareStringA), F(CompareStringW), F(GetSystemTimeAsFileTime),
    ALIAS(SetFileApisToOEM, zero), F(GetSystemTime), F(GetLocalTime), F(GetTimeZoneInformation),
    F(GetTickCount), F(GlobalMemoryStatus), F(OutputDebugStringA), F(GetUserDefaultLCID),
    ALIAS(GetSystemDefaultLCID, GetUserDefaultLCID), ALIAS(GetUserDefaultLangID, GetUserDefaultLCID),
    F(GetFullPathNameA), F(GetCurrentDirectoryA),
};
#define FUNCTION_COUNT (sizeof(functions) / sizeof(functions[0]))

/* ---- thunks ---------------------------------------------------------------------------------------------- */

/* Thunk 0 is the return address of host_call; the others are called "module!function" */
static uint32_t add_thunk(host *h, const char *text)
{
    char **grown;

    for (uint32_t i = 1; i < h->thunk_count; i++)
        if (!strcmp(h->thunk_names[i], text)) return h->thunks + i * THUNK_SIZE;
    if (h->thunk_count == THUNK_RANGE / THUNK_SIZE) return 0;
    if (!(grown = realloc(h->thunk_names, (h->thunk_count + 1) * sizeof(*grown)))) return 0;
    h->thunk_names = grown;
    if (!(grown[h->thunk_count] = strdup(text))) return 0;
    return h->thunks + h->thunk_count++ * THUNK_SIZE;
}

static uint32_t host_export(void *user, const char *module, const char *name, uint16_t ordinal)
{
    char text[600];

    if (name) snprintf(text, sizeof(text), "%s!%s", module, name);
    else      snprintf(text, sizeof(text), "%s!#%u", module, ordinal);
    return add_thunk(user, text);       /* unknown functions stop the program only when they are called */
}

static void call_host(host *h, uint32_t index)
{
    static const char kernel32[] = "kernel32.dll!";
    axp_cpu *cpu = &h->cpu;
    call c = { h, cpu->r };
    const char *text;
    uint32_t result;

    if (index >= h->thunk_count) stop(h, "jump to 0x%llx, ra 0x%llx", (unsigned long long)cpu->pc,
                                      (unsigned long long)cpu->r[AXP_RA]);
    text = h->thunk_names[index];
    for (size_t i = 0; !strncmp(text, kernel32, sizeof(kernel32) - 1) && i < FUNCTION_COUNT; i++) {
        if (strcmp(functions[i].name, text + sizeof(kernel32) - 1)) continue;
        if (h->trace_calls)
            fprintf(stderr, "call %s(0x%x, 0x%x, 0x%x, 0x%x)\n", functions[i].name, arg(&c, 0), arg(&c, 1),
                    arg(&c, 2), arg(&c, 3));
        result = functions[i].fn(&c);
        if (h->trace_calls) fprintf(stderr, "  %s returns 0x%x\n", functions[i].name, result);
        cpu->r[AXP_V0] = (uint64_t)(int64_t)(int32_t)result;  /* unsigned values are sign-extended as well */
        cpu->pc = cpu->r[AXP_RA];
        return;
    }
    stop(h, "unknown import %s was called from 0x%llx", text, (unsigned long long)cpu->r[AXP_RA] - 4);
}

/* ---- running --------------------------------------------------------------------------------------------- */

static axp_stop run_traced(host *h, const axp_run_params *all, uint32_t *info)
{
    axp_run_params one = *all;
    axp_stop why;

    one.max_insns = 1;
    for (uint64_t n = 0; all->max_insns == 0 || n < all->max_insns; n++) {
        uint64_t before[32], pc = h->cpu.pc;
        int inside = pc - all->stop_lo < all->stop_hi - all->stop_lo;
        char text[80];

        memcpy(before, h->cpu.r, sizeof(before));
        if (!inside) {
            uint32_t insn = get32((uint32_t)pc);
            axp_disasm(text, sizeof(text), pc, insn);
            fprintf(stderr, "%08llx  %08x  %-32s", (unsigned long long)pc, insn, text);
        }
        why = axp_run(&h->cpu, &one, info);
        for (int i = 0; i < 31; i++)
            if (before[i] != h->cpu.r[i]) fprintf(stderr, " r%d=%llx", i, (unsigned long long)h->cpu.r[i]);
        if (!inside) fputc('\n', stderr);
        if (why != AXP_STOP_LIMIT) return why;
    }
    return AXP_STOP_LIMIT;
}

static void run_until_return(host *h, uint64_t sp)
{
    axp_run_params params = { h->thunks, h->thunks + THUNK_RANGE, 0, 0, 0 };
    axp_cpu *cpu = &h->cpu;

    for (;;) {
        uint32_t info = 0, index;
        unsigned long long pc;
        char text[80];
        axp_stop why;

        if (h->max_insns) {
            if (cpu->icount >= h->max_insns) stop(h, "instruction limit reached at pc 0x%llx",
                                                  (unsigned long long)cpu->pc);
            params.max_insns = h->max_insns - cpu->icount;
        }
        why = h->trace ? run_traced(h, &params, &info) : axp_run(cpu, &params, &info);
        pc = cpu->pc;
        switch (why) {
        case AXP_STOP_ADDRESS:
            index = (uint32_t)(pc - h->thunks) / THUNK_SIZE;
            if (index) call_host(h, index);
            else if (cpu->r[AXP_SP] == sp) return;
            else stop(h, "function returned with a wrong stack pointer");
            break;
        case AXP_STOP_ARITH:
            if (!axp_nt_trap_wanted(cpu->exc_summary, get32(h->teb + TEB_SOFT_FPCR))) {
                cpu->pc += 4;
                break;
            }
            axp_disasm(text, sizeof(text), pc, info);
            stop(h, "arithmetic exception at 0x%llx (%s), summary 0x%x", pc, text, cpu->exc_summary);
        case AXP_STOP_PAL:
            stop(h, "call_pal 0x%x at 0x%llx, v0 0x%llx, a0 0x%llx", info, pc - 4,
                 (unsigned long long)cpu->r[AXP_V0], (unsigned long long)cpu->r[AXP_A0]);
        case AXP_STOP_ILLEGAL:
        case AXP_STOP_FAULT:                 /* cannot happen, this tool sets no limit */
        case AXP_STOP_UNALIGNED:
            axp_disasm(text, sizeof(text), pc, info);
            stop(h, "%s 0x%08x (%s) at 0x%llx", why == AXP_STOP_ILLEGAL ? "illegal instruction" : "misaligned access",
                 info, text, pc);
        case AXP_STOP_LIMIT:
            break;
        }
    }
}

int host_call(host *h, uint32_t function, unsigned nargs, const uint64_t *args, uint64_t *result)
{
    const axp_cpu saved = h->cpu;
    volatile int was_running = h->running;
    const uint64_t sp = (saved.r[AXP_SP] - 128) & ~15ull;
    jmp_buf outer;

    if (nargs > 16) return 0;
    memcpy(outer, h->leave, sizeof(outer));
    h->cpu.r[AXP_SP] = sp;
    h->cpu.r[AXP_RA] = h->thunks;
    h->cpu.pc = function;
    for (unsigned i = 0; i < nargs; i++) {
        if (i < 6) h->cpu.r[AXP_A0 + i] = h->cpu.f[16 + i] = args[i];
        else memcpy(host_ptr((uint32_t)sp + 8 * (i - 6)), &args[i], 8);
    }
    if (setjmp(h->leave)) {
        memcpy(h->leave, outer, sizeof(outer));
        h->running = was_running;
        if (was_running) longjmp(h->leave, 1);               /* leave the outer calls too */
        return 0;
    }
    h->running = 1;
    current = h;
    run_until_return(h, sp);
    if (result) *result = h->cpu.r[AXP_V0];
    h->float_result = h->cpu.f[0];
    memcpy(h->leave, outer, sizeof(outer));
    h->running = was_running;
    uint64_t icount = h->cpu.icount, fpcr = h->cpu.fpcr;     /* these belong to the thread, not to the call */
    h->cpu = saved;
    h->cpu.icount = icount;
    h->cpu.fpcr = fpcr;
    return 1;
}

int host_start_dlls(host *h)
{
    for (unsigned i = 0; i < h->space.init_count; i++) {
        const axp_module *m = h->space.init_order[i];
        uint64_t args[3] = { m->pe->base, 1, 1 }, ok = 1;    /* DLL_PROCESS_ATTACH, loaded at program start */

        if (!m->pe->entry || !(m->pe->characteristics & AXP_PE_DLL)) continue;
        if (!host_call(h, m->pe->entry, 3, args, &ok)) return 0;
        if (!(uint32_t)ok) {
            snprintf(h->stop_reason, sizeof(h->stop_reason), "DllMain of %s reported a failure", m->name);
            return 0;
        }
    }
    return 1;
}

/* ---- set-up ---------------------------------------------------------------------------------------------- */

static int read_file(const char *path, void **data, size_t *size)
{
    FILE *f = fopen(path, "rb");
    struct stat st;

    if (!f) return 0;
    if (fstat(fileno(f), &st) || !S_ISREG(st.st_mode) || st.st_size > 0x40000000 ||
        !(*data = malloc((size_t)st.st_size + 1))) {
        fclose(f);
        return 0;
    }
    *size = fread(*data, 1, (size_t)st.st_size, f);
    fclose(f);
    return 1;
}

static int read_module(void *user, const char *name, void **data, size_t *size)
{
    host *h = user;

    for (unsigned i = 0; i < h->ndll_dirs; i++) {
        DIR *dir = opendir(h->dll_dirs[i]);
        struct dirent *e;
        char path[4096];

        if (!dir) continue;
        while ((e = readdir(dir)) && strcasecmp(e->d_name, name)) ;
        if (e) snprintf(path, sizeof(path), "%s/%s", h->dll_dirs[i], e->d_name);
        closedir(dir);
        if (e) return read_file(path, data, size);
    }
    return 0;
}

int host_init(host *h)
{
    static const char environment[] = "PATH=C:\\\0SystemRoot=C:\\WINNT\0";      /* ends with an empty string */
    struct sigaction sa = { 0 };
    axp_space_ops ops = { read_module, host_export, h };
    axp_pe_memory mem;

    memset(h, 0, sizeof(*h));
    if (!(h->low = axp_lowmem_new())) return 0;
    mem = axp_lowmem_ops(h->low);
    axp_space_init(&h->space, &ops, &mem);
    h->thunks = axp_lowmem_reserve(h->low, 0, THUNK_RANGE);  /* stays inaccessible */
    h->stack_size = 0x400000;
    h->stack = map(h, h->stack_size);
    h->heap = map(h, HEAP_SIZE);
    h->teb = map(h, 0x4000);
    if (!h->thunks || !h->stack || !h->heap || !h->teb || !add_thunk(h, "return!")) return 0;
    mprotect(host_ptr(h->stack), GUARD, PROT_NONE);

    put32(h->teb, BAD_HANDLE);                               /* no exception handlers */
    put32(h->teb + TEB_STACK_BASE, h->stack + h->stack_size);
    put32(h->teb + TEB_STACK_LIMIT, h->stack + GUARD);       /* all of the stack is there from the start */
    put32(h->teb + TEB_SELF, h->teb);
    put32(h->teb + TEB_THREAD_ID, 0x44);
    put32(h->teb + TEB_PEB, h->teb + 0x2000);

    h->env_a = new_string(h, environment, sizeof(environment));
    h->env_w = new_wide(h, environment, sizeof(environment));

    axp_init(&h->cpu, 1, AXP_FEAT_BWX);
    h->cpu.teb = h->teb;
    h->cpu.r[AXP_SP] = h->stack + h->stack_size - 0x100;

    sa.sa_sigaction = on_fault;
    sa.sa_flags = SA_SIGINFO | SA_NODEFER;                   /* the handler leaves with longjmp */
    sigaction(SIGSEGV, &sa, NULL);
    sigaction(SIGBUS, &sa, NULL);
    return 1;
}

void host_free(host *h)
{
    axp_space_clear(&h->space);
    axp_lowmem_free(h->low);
    for (uint32_t i = 0; i < h->thunk_count; i++) free(h->thunk_names[i]);
    free(h->thunk_names);
    memset(h, 0, sizeof(*h));
}

axp_module *host_load_file(host *h, const char *path, int argc, char **args, char *err, size_t err_size)
{
    const char *base = strrchr(path, '/') ? strrchr(path, '/') + 1 : path;
    char line[4096];
    size_t n, size = 0;
    void *data = NULL;
    axp_module *m;

    n = (size_t)snprintf(line, sizeof(line), "%s", base);
    for (int i = 0; i < argc && n < sizeof(line); i++)
        n += (size_t)snprintf(line + n, sizeof(line) - n, strpbrk(args[i], " \t") ? " \"%s\"" : " %s", args[i]);
    if (n >= sizeof(line)) {
        snprintf(err, err_size, "command line is too long");
        return NULL;
    }
    h->cmdline_a = new_string(h, line, n + 1);
    h->cmdline_w = new_wide(h, line, n + 1);
    snprintf(h->program, sizeof(h->program), "C:\\%.200s", base);
    if (!read_file(path, &data, &size)) {
        snprintf(err, err_size, "cannot read %s", path);
        return NULL;
    }
    m = axp_space_load_data(&h->space, base, data, size, err, err_size);
    free(data);
    return m;
}
