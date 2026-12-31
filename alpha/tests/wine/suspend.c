/*
 * Test of SuspendThread, GetThreadContext and SetThreadContext on another thread.
 * A thread computes, waits in a system call, or does one of both inside a callback. The first thread
 * stops it, reads its registers, changes two of them, writes them back and lets it go on. Usage: suspend [ROUNDS]
 *
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 */
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "ntstatus.h"
#define WIN32_NO_STATUS
#include "windef.h"
#include "winbase.h"
#include "wingdi.h"
#include "winuser.h"
#include "winternl.h"
#include "wine/exception.h"
#include "wine/asm.h"

static int ran, bad;
#define OK(cond, ...) do { ran++; if (!(cond)) { if (bad++ < 40) { printf( "line %d: ", __LINE__ ); printf( __VA_ARGS__ ); printf( "\n" ); } } } while (0)

struct shared
{
    volatile ULONGLONG count;    /* 00: number of turns */
    volatile ULONGLONG s0;       /* 08: what the thread sees in s0 */
    volatile ULONGLONG f2;       /* 10: and in f2 */
    volatile LONG stop;          /* 18 */
    HANDLE event;                /* 1c */
    LARGE_INTEGER timeout;       /* 20 */
    volatile ULONGLONG lock;     /* 28 */
    volatile ULONGLONG sum;      /* 30: changed with a locked sequence */
};

/* turns until stop is set; s1 = shared, s0 and f2 are only stored */
extern void compute( struct shared *shared );
extern char compute_end[];
__ASM_GLOBAL_FUNC( compute,
                   "lda $30,-48($30)\n\t"
                   "stq $26,0($30)\n\t"
                   "stq $9,8($30)\n\t"
                   "stq $10,16($30)\n\t"
                   "stt $f2,24($30)\n"
                   __ASM_ALPHA_PROLOGUE_END("compute")
                   "bis $16,$16,$10\n\t"
                   "bis $31,$31,$9\n\t"
                   "cpys $f31,$f31,$f2\n\t"
                   "bis $31,$31,$1\n"
                   "1:\taddq $1,1,$1\n\t"
                   "stq $1,0x00($10)\n\t"
                   "stq $9,0x08($10)\n\t"
                   "stt $f2,0x10($10)\n"
                   "2:\tldq_l $2,0x30($10)\n\t"
                   "addq $2,1,$2\n\t"
                   "stq_c $2,0x30($10)\n\t"
                   "beq $2,2b\n\t"
                   "ldl $2,0x18($10)\n\t"
                   "beq $2,1b\n\t"
                   "ldq $26,0($30)\n\t"
                   "ldq $9,8($30)\n\t"
                   "ldq $10,16($30)\n\t"
                   "ldt $f2,24($30)\n\t"
                   "lda $30,48($30)\n\t"
                   "ret $31,($26),1\n"
                   ".globl compute_end\ncompute_end:\n\t"
                   __ASM_ALPHA_PDATA("compute", "0", "0") )

/* the same with a system call in each turn: NtWaitForSingleObject( event, FALSE, &timeout ) */
extern void wait_loop( struct shared *shared );
__ASM_GLOBAL_FUNC( wait_loop,
                   "lda $30,-48($30)\n\t"
                   "stq $26,0($30)\n\t"
                   "stq $9,8($30)\n\t"
                   "stq $10,16($30)\n\t"
                   "stt $f2,24($30)\n"
                   __ASM_ALPHA_PROLOGUE_END("wait_loop")
                   "bis $16,$16,$10\n\t"
                   "bis $31,$31,$9\n\t"
                   "cpys $f31,$f31,$f2\n"
                   "1:\tldl $16,0x1c($10)\n\t"
                   "bis $31,$31,$17\n\t"
                   "lda $18,0x20($10)\n\t"
                   "bsr $26,NtWaitForSingleObject\n\t"
                   "stq $9,0x08($10)\n\t"
                   "stt $f2,0x10($10)\n\t"
                   "ldq $1,0x00($10)\n\t"
                   "addq $1,1,$1\n\t"
                   "stq $1,0x00($10)\n\t"
                   "ldl $2,0x18($10)\n\t"
                   "beq $2,1b\n\t"
                   "ldq $26,0($30)\n\t"
                   "ldq $9,8($30)\n\t"
                   "ldq $10,16($30)\n\t"
                   "ldt $f2,24($30)\n\t"
                   "lda $30,48($30)\n\t"
                   "ret $31,($26),1\n"
                   __ASM_ALPHA_PDATA("wait_loop", "0", "0") )

static struct shared shared;
static volatile LONG ready;
enum kind { COMPUTE, WAIT, CALLBACK_COMPUTE, CALLBACK_WAIT, KINDS };
static const char * const names[] = { "computing", "in a system call", "computing in a callback", "in a system call in a callback" };

static LRESULT CALLBACK window_proc( HWND hwnd, UINT msg, WPARAM wp, LPARAM lp )
{
    if (msg != WM_USER) return DefWindowProcA( hwnd, msg, wp, lp );
    ready = 1;
    if (wp == CALLBACK_COMPUTE) compute( &shared ); else wait_loop( &shared );
    return 0x1234;
}

static DWORD WINAPI target( void *arg )
{
    const enum kind kind = (INT_PTR)arg;
    HWND hwnd;
    DWORD ret = 0;

    switch (kind)
    {
    case COMPUTE: ready = 1; compute( &shared ); break;
    case WAIT:    ready = 1; wait_loop( &shared ); break;
    default:
        if (!(hwnd = CreateWindowA( "axp98suspend", "", 0, 0, 0, 0, 0, HWND_MESSAGE, 0, GetModuleHandleA( NULL ), NULL ))) { ready = 1; return 1; }
        if (SendMessageA( hwnd, WM_USER, kind, 0 ) != 0x1234) ret = 2;
        DestroyWindow( hwnd );
    }
    return ret;
}

static double now( void )
{
    static LARGE_INTEGER freq;
    LARGE_INTEGER t;
    if (!freq.QuadPart) QueryPerformanceFrequency( &freq );
    QueryPerformanceCounter( &t );
    return (double)t.QuadPart * 1000 / freq.QuadPart;
}

static void test_kind( enum kind kind, int rounds )
{
    const DWORD ntdll = (DWORD)GetModuleHandleA( "ntdll.dll" );
    const DWORD ntdll_end = ntdll + RtlImageNtHeader( (HMODULE)ntdll )->OptionalHeader.SizeOfImage;
    const BOOL waits = kind == WAIT || kind == CALLBACK_WAIT;
    double start, longest = 0, total = now();
    int i, late = 0, stopped_late = 0;
    HANDLE thread;
    ULONGLONG count;
    CONTEXT ctx;
    DWORD id, ret, code;

    memset( (void *)&shared, 0, sizeof(shared) );
    shared.event = CreateEventA( NULL, FALSE, FALSE, NULL );
    shared.timeout.QuadPart = -100000000;  /* 10 seconds */
    ready = 0;
    thread = CreateThread( NULL, 0, target, (void *)(INT_PTR)kind, 0, &id );
    while (!ready) Sleep( 1 );

    for (i = 1; i <= rounds; i++)
    {
        const ULONGLONG mark = 0x123456780000ull + i;
        double value = i;

        start = now();
        ret = SuspendThread( thread );
        OK( ret == 0, "%s: SuspendThread %ld, error %ld", names[kind], ret, GetLastError() );
        memset( &ctx, 0xcc, sizeof(ctx) );
        ctx.ContextFlags = CONTEXT_FULL;
        ret = GetThreadContext( thread, &ctx );
        OK( ret, "%s: GetThreadContext error %ld", names[kind], GetLastError() );
        if (!ret) { ResumeThread( thread ); break; }
        OK( ctx.ContextFlags == CONTEXT_FULL, "%s: flags %lx", names[kind], ctx.ContextFlags );
        OK( ctx.IntS1 == (LONG)&shared, "%s: s1 %I64x", names[kind], ctx.IntS1 );
        OK( ctx.IntS0 == (i == 1 ? 0 : mark - 1), "%s, round %d: s0 %I64x", names[kind], i, ctx.IntS0 );
        OK( *(double *)&ctx.FltF2 == i - 1, "%s, round %d: f2 %I64x", names[kind], i, ctx.FltF2 );
        OK( ctx.IntZero == 0 && ctx.FltF31 == 0 && ctx.Psr == 3, "%s: zero %I64x %I64x psr %lx", names[kind], ctx.IntZero, ctx.FltF31, ctx.Psr );
        if (!waits)
        {
            OK( ctx.Fir >= (LONG)compute && ctx.Fir < (LONG)compute_end, "%s: pc %I64x", names[kind], ctx.Fir );
            count = shared.count;
            OK( ctx.IntT0 - count <= 1, "%s: t0 %I64d, count %I64d", names[kind], ctx.IntT0, count );
            if (i % 100 == 0) { Sleep( 1 ); stopped_late += shared.count != count; }
        }
        else OK( (ctx.Fir >= ntdll && ctx.Fir < ntdll_end) || (ctx.Fir >= (LONG)wait_loop && ctx.Fir < (LONG)wait_loop + 0x100),
                 "%s: pc %I64x", names[kind], ctx.Fir );

        /* it was written in the round before; bit 0 stays 0 */
        OK( ctx.SoftFpcr == (i - 1) * 2 % 0x40, "%s, round %d: SoftFpcr %I64x", names[kind], i, ctx.SoftFpcr );
        ctx.SoftFpcr = i * 2 % 0x40;
        ctx.IntS0 = mark;
        *(double *)&ctx.FltF2 = value;
        ctx.ContextFlags = i & 1 ? CONTEXT_FULL : CONTEXT_INTEGER | CONTEXT_FLOATING_POINT;
        ret = SetThreadContext( thread, &ctx );
        OK( ret, "%s: SetThreadContext error %ld", names[kind], GetLastError() );
        ret = ResumeThread( thread );
        OK( ret == 1, "%s: ResumeThread %ld", names[kind], ret );
        if (waits) SetEvent( shared.event );
        while (shared.s0 != mark || *(volatile double *)&shared.f2 != value)
        {
            if (now() - start > 2000) { late++; break; }
            YieldProcessor();
        }
        start = now() - start;
        if (start > longest) longest = start;
        if (late) break;
    }
    total = now() - total;
    OK( !late, "%s, round %d: the change did not arrive, s0 %I64x f2 %I64x", names[kind], i, shared.s0, shared.f2 );
    OK( !stopped_late, "%s: the thread ran %d times while it was stopped", names[kind], stopped_late );
    OK( longest < 100, "%s: the longest round took %d us", names[kind], (int)(longest * 1000) );
    shared.stop = 1;
    SetEvent( shared.event );
    OK( WaitForSingleObject( thread, 5000 ) == WAIT_OBJECT_0, "%s: the thread doesn't end", names[kind] );
    GetExitCodeThread( thread, &code );
    OK( code == 0, "%s: exit code %lx", names[kind], code );
    if (!waits) OK( shared.sum == shared.count, "%s: %I64d locked additions in %I64d turns", names[kind], shared.sum, shared.count );
    CloseHandle( thread );
    CloseHandle( shared.event );
    printf( "%-32s %d rounds, %d us each, the longest %d us\n", names[kind], i - 1, (int)(total * 1000 / rounds), (int)(longest * 1000) );
}

/* a thread that has not started yet, and one that is stopped twice */
static DWORD WINAPI returns_arg( void *arg ) { return (INT_PTR)arg; }
static void test_not_started( void )
{
    HANDLE thread;
    DWORD id, code;
    CONTEXT ctx;

    thread = CreateThread( NULL, 0, returns_arg, (void *)0x55, CREATE_SUSPENDED, &id );
    memset( &ctx, 0xcc, sizeof(ctx) );
    ctx.ContextFlags = CONTEXT_FULL;
    OK( GetThreadContext( thread, &ctx ), "error %ld", GetLastError() );
    OK( ctx.IntA0 == (LONG)returns_arg && ctx.IntA1 == 0x55, "a0 %I64x a1 %I64x", ctx.IntA0, ctx.IntA1 );
    ctx.IntA1 = 0x66;
    OK( SetThreadContext( thread, &ctx ), "error %ld", GetLastError() );
    OK( SuspendThread( thread ) == 1, "count" );
    OK( ResumeThread( thread ) == 2, "count" );
    OK( ResumeThread( thread ) == 1, "count" );
    OK( WaitForSingleObject( thread, 5000 ) == WAIT_OBJECT_0, "no end" );
    GetExitCodeThread( thread, &code );
    OK( code == 0x66, "exit code %lx", code );
    CloseHandle( thread );
}

/* The software control word for floating point is in the TEB. It is a part of the context. */
static void test_soft_fpcr( void )
{
    TEB *teb = NtCurrentTeb();
    const DWORD old = teb->FpSoftwareStatusRegister;
    CONTEXT ctx;

    teb->FpSoftwareStatusRegister = 0x02;
    ctx.ContextFlags = CONTEXT_FLOATING_POINT;
    OK( GetThreadContext( GetCurrentThread(), &ctx ), "error %ld", GetLastError() );
    OK( ctx.SoftFpcr == 0x02, "SoftFpcr %I64x", ctx.SoftFpcr );
    ctx.SoftFpcr = 0x04;
    OK( SetThreadContext( GetCurrentThread(), &ctx ), "error %ld", GetLastError() );
    OK( teb->FpSoftwareStatusRegister == 0x04, "after SetThreadContext: %lx", teb->FpSoftwareStatusRegister );
    ctx.ContextFlags = CONTEXT_INTEGER;
    OK( GetThreadContext( GetCurrentThread(), &ctx ), "error %ld", GetLastError() );
    ctx.SoftFpcr = 0x08;
    OK( SetThreadContext( GetCurrentThread(), &ctx ), "error %ld", GetLastError() );
    OK( teb->FpSoftwareStatusRegister == 0x04, "changed without the flag: %lx", teb->FpSoftwareStatusRegister );
    teb->FpSoftwareStatusRegister = old;
}

int main( int argc, char *argv[] )
{
    int rounds = argc > 1 ? atoi( argv[1] ) : 10000;
    WNDCLASSA wc = { 0 };
    enum kind kind;

    wc.lpfnWndProc = window_proc; wc.hInstance = GetModuleHandleA( NULL ); wc.lpszClassName = "axp98suspend";
    RegisterClassA( &wc );
    test_not_started();
    test_soft_fpcr();
    for (kind = 0; kind < KINDS; kind++) test_kind( kind, rounds );
    printf( "suspend: %d of %d passed\n", ran - bad, ran );
    return bad != 0;
}
