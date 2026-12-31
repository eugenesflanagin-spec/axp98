/* milestone 3: guest threads are host threads and run at the same time
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later. */
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "wine/exception.h"

#define THREADS 32
static volatile LONG counter, order_errors, tls_errors, exc_count, apc_count, callback_errors, locked;
static CRITICAL_SECTION cs;
static DWORD tls;
static int plain;                 /* only changed inside the critical section */
static int bad, tests;

static void check( int ok, const char *name ) { tests++; if (!ok) bad++; printf( "%s %s\n", ok ? "PASS" : "FAIL", name ); }

static unsigned int work( unsigned int n )
{
    unsigned int x = 1, i;
    for (i = 0; i < n; i++) x = x * 1103515245 + 12345;
    return x;
}

static DWORD WINAPI worker( void *arg )
{
    LONG i, old;
    TlsSetValue( tls, arg );
    for (i = 0; i < 2000; i++)
    {
        InterlockedIncrement( &counter );
        do old = locked; while (InterlockedCompareExchange( &locked, old + 3, old ) != old);
        EnterCriticalSection( &cs );
        plain++;
        LeaveCriticalSection( &cs );
        if (i % 500 == 0)
        {
            __TRY { *(volatile int *)(ULONG_PTR)(16 + 4 * (INT_PTR)arg) = 1; }
            __EXCEPT_ALL { InterlockedIncrement( &exc_count ); }
            __ENDTRY
            Sleep( 0 );
        }
    }
    if (TlsGetValue( tls ) != arg) InterlockedIncrement( &tls_errors );
    return (DWORD)(INT_PTR)arg + 100;
}

static volatile unsigned int sink;
static DWORD WINAPI burn( void *arg ) { sink = work( 30000000 ); return 0; }

static DWORD run_burn( int count )
{
    HANDLE h[16];
    DWORD start = GetTickCount(), id;
    int i;
    for (i = 0; i < count; i++) h[i] = CreateThread( NULL, 0, burn, NULL, 0, &id );
    WaitForMultipleObjects( count, h, TRUE, INFINITE );
    for (i = 0; i < count; i++) CloseHandle( h[i] );
    return GetTickCount() - start;
}

static void CALLBACK apc( ULONG_PTR arg ) { apc_count += arg; }
static DWORD WINAPI apc_thread( void *arg ) { SetEvent( arg ); while (apc_count < 60) if (SleepEx( 5000, TRUE ) != WAIT_IO_COMPLETION) return 1; return 0; }

/* SendMessage goes through a system call and comes back through a callback */
static int max_depth;
static LRESULT CALLBACK proc( HWND hwnd, UINT msg, WPARAM wp, LPARAM lp )
{
    if (msg == WM_USER)
    {
        char keep[64];
        memset( keep, (int)wp, sizeof(keep) );
        if ((int)wp > max_depth) max_depth = wp;
        if (wp < lp && SendMessageA( hwnd, WM_USER, wp + 1, lp ) != (LRESULT)(wp + 1) * 3) callback_errors++;
        if (keep[0] != (char)wp || keep[63] != (char)wp) callback_errors++;
        return wp * 3;
    }
    return DefWindowProcA( hwnd, msg, wp, lp );
}
static DWORD WINAPI window_thread( void *arg )
{
    HWND hwnd = CreateWindowA( "axp98test", "t", 0, 0, 0, 0, 0, HWND_MESSAGE, 0, GetModuleHandleA( NULL ), NULL );
    int i;
    if (!hwnd) { callback_errors++; return 1; }
    for (i = 0; i < 200; i++) if (SendMessageA( hwnd, WM_USER, 1, 12 ) != 3) callback_errors++;
    DestroyWindow( hwnd );
    return 0;
}
/* a message to a window of another thread */
static HWND other;
static DWORD WINAPI pump( void *arg )
{
    MSG msg;
    other = CreateWindowA( "axp98test", "o", 0, 0, 0, 0, 0, HWND_MESSAGE, 0, GetModuleHandleA( NULL ), NULL );
    SetEvent( arg );
    while (GetMessageA( &msg, 0, 0, 0 )) DispatchMessageA( &msg );
    return 5;
}

int main( int argc, char **argv )
{
    HANDLE h[THREADS], ev;
    SYSTEM_INFO si;
    WNDCLASSA wc = { 0 };
    DWORD id, code, one, many, sum = 0, n;
    DWORD_PTR pmask, smask;
    volatile LONG spin = 0;
    int i;

    GetSystemInfo( &si );
    GetProcessAffinityMask( GetCurrentProcess(), &pmask, &smask );
    printf( "processors %lu, mask %08lx\n", si.dwNumberOfProcessors, (unsigned long)pmask );
    InitializeCriticalSection( &cs );
    tls = TlsAlloc();
    for (i = 0; i < THREADS; i++) h[i] = CreateThread( NULL, 0, worker, (void *)(INT_PTR)i, 0, &id );
    WaitForMultipleObjects( THREADS, h, TRUE, INFINITE );
    for (i = 0; i < THREADS; i++) { GetExitCodeThread( h[i], &code ); sum += code; CloseHandle( h[i] ); }
    check( counter == THREADS * 2000, "InterlockedIncrement by 32 threads" );
    check( locked == THREADS * 2000 * 3, "InterlockedCompareExchange by 32 threads" );
    check( plain == THREADS * 2000, "critical section" );
    check( sum == THREADS * 100 + THREADS * (THREADS - 1) / 2, "exit codes" );
    check( !tls_errors, "thread local storage" );
    check( exc_count == THREADS * 4, "exceptions in 32 threads" );

    one = run_burn( 1 );
    n = si.dwNumberOfProcessors < 8 ? si.dwNumberOfProcessors : 8;
    many = run_burn( n );
    printf( "one thread %lu ms, %lu threads with the same work each %lu ms\n", one, n, many );
    check( many < one * n / 2, "threads run at the same time" );

    ev = CreateEventA( NULL, FALSE, FALSE, NULL );
    h[0] = CreateThread( NULL, 0, apc_thread, ev, 0, &id );
    WaitForSingleObject( ev, INFINITE );
    QueueUserAPC( apc, h[0], 10 ); QueueUserAPC( apc, h[0], 20 ); QueueUserAPC( apc, h[0], 30 );
    WaitForSingleObject( h[0], 10000 );
    GetExitCodeThread( h[0], &code );
    check( apc_count == 60 && !code, "asynchronous procedure calls" );

    h[0] = CreateThread( NULL, 0, burn, NULL, CREATE_SUSPENDED, &id );
    check( WaitForSingleObject( h[0], 50 ) == WAIT_TIMEOUT, "suspended start" );
    ResumeThread( h[0] ); Sleep( 5 );
    SuspendThread( h[0] );
    check( WaitForSingleObject( h[0], one * 2 + 200 ) == WAIT_TIMEOUT, "suspend inside guest code" );
    ResumeThread( h[0] );
    check( WaitForSingleObject( h[0], 10000 ) == WAIT_OBJECT_0, "resume" );

    wc.lpfnWndProc = proc; wc.hInstance = GetModuleHandleA( NULL ); wc.lpszClassName = "axp98test";
    check( RegisterClassA( &wc ) != 0, "RegisterClass" );
    for (i = 0; i < 8; i++) h[i] = CreateThread( NULL, 0, window_thread, NULL, 0, &id );
    WaitForMultipleObjects( 8, h, TRUE, INFINITE );
    printf( "callback errors %ld, depth %d\n", callback_errors, max_depth );
    check( !callback_errors && max_depth == 12, "nested callbacks in 8 threads" );

    h[0] = CreateThread( NULL, 0, pump, ev, 0, &id );
    WaitForSingleObject( ev, INFINITE );
    for (i = 0, n = 0; i < 1000; i++) n += SendMessageA( other, WM_USER, 2, 0 ) == 6;
    check( n == 1000, "messages between threads" );
    PostThreadMessageA( id, WM_QUIT, 5, 0 );
    check( WaitForSingleObject( h[0], 10000 ) == WAIT_OBJECT_0, "message loop ends" );
    printf( "%d of %d passed\n", tests - bad, tests );
    fflush( stdout );
    return bad;
}
