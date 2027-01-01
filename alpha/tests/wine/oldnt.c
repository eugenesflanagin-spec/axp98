/*
 * What programs of Windows NT 3.1 to 4.0 expect of the system, and what Wine did differently.
 * Usage: oldnt CHECK [ARGUMENT]. Every check prints lines with "ok" or "FAIL"; the exit code is the number of faults.
 * oldnt.sh runs all of them. Some need a copy of this program that says that it was made for an old version of Windows.
 *
 * Copyright 2026 Eugene Flanagin
 *
 * This library is free software; you can redistribute it and/or
 * modify it under the terms of the GNU Lesser General Public
 * License as published by the Free Software Foundation; either
 * version 2.1 of the License, or (at your option) any later version.
 *
 * This library is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
 * Lesser General Public License for more details.
 *
 * You should have received a copy of the GNU Lesser General Public
 * License along with this library; if not, write to the Free Software
 * Foundation, Inc., 51 Franklin St, Fifth Floor, Boston, MA 02110-1301, USA
 */
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "ntstatus.h"
#define WIN32_NO_STATUS
#include "windef.h"
#include "winbase.h"
#include "winternl.h"
#include "wingdi.h"
#include "winuser.h"
#include "winreg.h"
#include "winsvc.h"
#include "winver.h"
#include "commctrl.h"
#include "ntsecapi.h"
#include "tlhelp32.h"
#include "lmcons.h"
#include "lmerr.h"
#include "wine/exception.h"
// libraries: comctl32 version

#define ARRAY_SIZE(x) (sizeof(x) / sizeof((x)[0]))

static int failures;

static void check( int ok, const char *format, ... )
{
    va_list args;

    printf( "%s ", ok ? "ok  " : "FAIL" );
    va_start( args, format );
    vprintf( format, args );
    va_end( args );
    printf( "\n" );
    fflush( stdout );
    if (!ok) failures++;
}

static void *function( const char *dll, const char *name )
{
    HMODULE module = LoadLibraryA( dll );
    return module ? (void *)GetProcAddress( module, name ) : NULL;
}

/* Windows NT 3.x for Alpha had these as real functions. Later compilers put the instructions into the program. */
static void test_exports( const char *arg )
{
    void * (WINAPI *teb)(void) = function( "ntdll.dll", "NtCurrentTeb" );
    LONG (WINAPI *increment)(LONG *) = function( "kernel32.dll", "InterlockedIncrement" );
    LONG (WINAPI *decrement)(LONG *) = function( "kernel32.dll", "InterlockedDecrement" );
    LONG (WINAPI *exchange)(LONG *,LONG) = function( "kernel32.dll", "InterlockedExchange" );
    LONG (WINAPI *add)(LONG *,LONG) = function( "kernel32.dll", "InterlockedExchangeAdd" );
    LONG (WINAPI *compare)(LONG *,LONG,LONG) = function( "kernel32.dll", "InterlockedCompareExchange" );
    LONG value = 5, ret;

    check( teb && teb() == NtCurrentTeb(), "NtCurrentTeb is exported and right" );
    check( increment && decrement && exchange && add && compare, "the Interlocked functions are exported" );
    if (!increment || !decrement || !exchange || !add || !compare) return;
    ret = increment( &value );
    check( ret == 6 && value == 6, "InterlockedIncrement: %ld, %ld", ret, value );
    ret = decrement( &value );
    check( ret == 5 && value == 5, "InterlockedDecrement: %ld, %ld", ret, value );
    ret = exchange( &value, -7 );
    check( ret == 5 && value == -7, "InterlockedExchange: %ld, %ld", ret, value );
    ret = add( &value, 10 );
    check( ret == -7 && value == 3, "InterlockedExchangeAdd: %ld, %ld", ret, value );
    ret = compare( &value, 0x80000001, 3 );
    check( ret == 3 && value == 0x80000001, "InterlockedCompareExchange, equal: %ld, %lx", ret, value );
    ret = compare( &value, 9, 4 );
    check( ret == 0x80000001 && value == 0x80000001, "InterlockedCompareExchange, not equal: %lx, %lx", ret, value );
    value = 0x7fffffff;
    ret = increment( &value );
    check( ret == 0x80000000 && value == 0x80000000, "InterlockedIncrement goes from the largest to the smallest number: %lx, %lx", ret, value );
}

static LONG (WINAPI *shared_increment)(LONG *);
static LONG (WINAPI *shared_decrement)(LONG *);
static LONG shared_count;

static DWORD WINAPI count_thread( void *up )
{
    int i;
    for (i = 0; i < 200000; i++) if (up) shared_increment( &shared_count ); else shared_decrement( &shared_count );
    return 0;
}

static void test_threads( const char *arg )
{
    HANDLE threads[4];
    int i;

    shared_increment = function( "kernel32.dll", "InterlockedIncrement" );
    shared_decrement = function( "kernel32.dll", "InterlockedDecrement" );
    if (!shared_increment || !shared_decrement) { check( 0, "the Interlocked functions are exported" ); return; }
    for (i = 0; i < 4; i++) threads[i] = CreateThread( NULL, 0, count_thread, (void *)(ULONG_PTR)(i & 1), 0, NULL );
    WaitForMultipleObjects( 4, threads, TRUE, INFINITE );
    check( !shared_count, "four threads count up and down at the same time: %ld is left", shared_count );
}

static const struct
{
    const char *name;
    void (*func)( const char *arg );
} tests[] =
{
    { "exports", test_exports },
    { "threads", test_threads },
};

int main( int argc, char *argv[] )
{
    int i;

    for (i = 0; argc > 1 && i < ARRAY_SIZE(tests); i++)
    {
        if (strcmp( argv[1], tests[i].name )) continue;
        tests[i].func( argc > 2 ? argv[2] : NULL );
        return failures;
    }
    printf( "FAIL there is no check with this name\n" );
    return 255;
}
