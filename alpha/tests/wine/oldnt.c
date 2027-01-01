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

static BYTE *put( BYTE *pos, DWORD value, int bytes )
{
    while (bytes--) { *pos++ = value; value >>= 8; }
    return pos;
}

/* a bitmap font with the two characters A and B of 8 by 8 points, in the format of Windows 2.x */
static DWORD make_font( BYTE *font )
{
    static const char name[] = "Axp98 Test";
    DWORD bits = 118 + 3 * 4, face = bits + 2 * 8, size = face + sizeof(name);
    BYTE *pos;
    int i;

    memset( font, 0, size );
    put( font, 0x200, 2 );              /* version of the format */
    put( font + 2, size, 4 );
    pos = put( font + 68, 8, 2 );       /* size in points */
    pos = put( pos, 96, 2 );            /* resolution, vertical and horizontal */
    pos = put( pos, 96, 2 );
    put( pos, 7, 2 );                   /* ascent */
    put( font + 83, FW_NORMAL, 2 );
    put( font + 86, 8, 2 );             /* width and height of the characters */
    put( font + 88, 8, 2 );
    put( font + 91, 8, 2 );             /* average and largest width */
    put( font + 93, 8, 2 );
    font[95] = 'A';                     /* first and last character */
    font[96] = 'B';
    put( font + 99, 2, 2 );             /* bytes in one row of all pictures */
    put( font + 105, face, 4 );
    put( font + 113, bits, 4 );
    for (i = 0, pos = font + 118; i < 3; i++)  /* width and place of A, of B, and of the end */
        pos = put( put( pos, 8, 2 ), bits + 8 * i, 2 );
    memset( font + bits, 0x7e, 16 );
    memcpy( font + face, name, sizeof(name) );
    return size;
}

static int CALLBACK font_found( const LOGFONTA *font, const TEXTMETRICA *metric, DWORD type, LPARAM found )
{
    *(int *)found = 1;
    return 0;
}

/* Programs keep pictures for their buttons in a font in their own file and add it with AddFontResource. */
static void test_font( const char *arg )
{
    char self[MAX_PATH], temp[MAX_PATH], path[MAX_PATH];
    static const WORD machines[] = { 0, IMAGE_FILE_MACHINE_I386 };
    BYTE font[256];
    DWORD size = make_font( font ), offset, count;
    HANDLE update, file, old;
    HDC hdc = CreateCompatibleDC( 0 );
    HBITMAP bitmap = CreateBitmap( 16, 16, 1, 1, NULL );
    int i, n, x, y, found, points;

    SelectObject( hdc, bitmap );
    GetModuleFileNameA( NULL, self, sizeof(self) );
    GetTempPathA( sizeof(temp), temp );
    for (i = 0; i < 2; i++)
    {
        sprintf( path, "%soldnt%d.fon", temp, i );
        CopyFileA( self, path, FALSE );
        update = BeginUpdateResourceA( path, FALSE );
        UpdateResourceA( update, (char *)RT_FONT, MAKEINTRESOURCEA(1), 0, font, size );
        if (!EndUpdateResourceA( update, FALSE )) { check( 0, "cannot make the test file, error %lu", GetLastError() ); return; }
        if (machines[i])  /* the same file, but it says that it is for another processor */
        {
            file = CreateFileA( path, GENERIC_READ | GENERIC_WRITE, 0, NULL, OPEN_EXISTING, 0, 0 );
            SetFilePointer( file, 0x3c, NULL, FILE_BEGIN );
            ReadFile( file, &offset, sizeof(offset), &count, NULL );
            SetFilePointer( file, offset + 4, NULL, FILE_BEGIN );
            WriteFile( file, &machines[i], sizeof(machines[i]), &count, NULL );
            CloseHandle( file );
        }
        n = AddFontResourceA( path );
        found = 0;
        EnumFontFamiliesA( hdc, "Axp98 Test", font_found, (LPARAM)&found );
        check( n == 1 && found, "font in a program %s: %d added, %s", machines[i] ? "for i386" : "of this processor", n,
               found ? "found by its name" : "not found by its name" );
        old = SelectObject( hdc, CreateFontA( 8, 0, 0, 0, FW_NORMAL, 0, 0, 0, ANSI_CHARSET, 0, 0, 0, 0, "Axp98 Test" ) );
        PatBlt( hdc, 0, 0, 16, 16, WHITENESS );
        TextOutA( hdc, 0, 0, "A", 1 );
        for (y = points = 0; y < 16; y++) for (x = 0; x < 16; x++) if (!GetPixel( hdc, x, y )) points++;
        check( points == 48, "its letter A has %d points, expected 48", points );
        DeleteObject( SelectObject( hdc, old ) );
        RemoveFontResourceA( path );
        DeleteFileA( path );
    }
    DeleteDC( hdc );
    DeleteObject( bitmap );
}

static void test_strupr( const char *arg )
{
    char * (__cdecl *upper)(char *) = function( "ntdll.dll", "_strupr" );
    char * (__cdecl *lower)(char *) = function( "ntdll.dll", "_strlwr" );
    char text[] = "kill @`az{[ Notepad_9";

    upper( text );
    check( !strcmp( text, "KILL @`AZ{[ NOTEPAD_9" ), "_strupr makes capital letters" );
    lower( text );
    check( !strcmp( text, "kill @`az{[ notepad_9" ), "_strlwr makes small letters" );
}

/* Up to NT 4 the table of the threads began 136 bytes after the start of a process record, since Windows 2000 it is 184. */
static void test_processes( const char *arg )
{
    static BYTE buffer[0x80000];
    DWORD expect = arg && !strcmp( arg, "old" ) ? 136 : 184, found = 0;
    THREADENTRY32 entry = { sizeof(entry) };
    int threads = 0, own = 0, empty = 0;
    HANDLE snapshot;
    ULONG size;
    BYTE *pos;

    check( !NtQuerySystemInformation( SystemProcessInformation, buffer, sizeof(buffer), &size ), "the process list can be read" );
    for (pos = buffer; ; pos += *(DWORD *)pos)
    {
        DWORD count = *(DWORD *)(pos + 4), i;

        if (*(DWORD *)(pos + 68) == GetCurrentProcessId())
            for (i = 0; i < count; i++)  /* a thread record has 64 bytes, the numbers of process and thread are at 32 and 36 */
            {
                if (*(DWORD *)(pos + 136 + i * 64 + 36) == GetCurrentThreadId()) found = 136;
                else if (*(DWORD *)(pos + 184 + i * 64 + 36) == GetCurrentThreadId()) found = 184;
            }
        if (!*(DWORD *)pos) break;
    }
    check( found == expect, "the threads are at %lu, a program of this version looks at %lu", found, expect );

    snapshot = CreateToolhelp32Snapshot( TH32CS_SNAPTHREAD, 0 );
    if (Thread32First( snapshot, &entry )) do
    {
        threads++;
        if (!entry.th32ThreadID) empty++;
        if (entry.th32ThreadID == GetCurrentThreadId() && entry.th32OwnerProcessID == GetCurrentProcessId()) own++;
    } while (Thread32Next( snapshot, &entry ));
    CloseHandle( snapshot );
    check( own == 1 && !empty, "Toolhelp: %d threads, own thread %d times, %d without a number", threads, own, empty );
}

/* The part of a process record that is the same in all versions. */
struct process
{
    DWORD     next, threads;
    DWORD     unknown[6];
    LONGLONG  create_time, user_time, kernel_time;
    WORD      name_length, name_size;
    DWORD     name, priority, id;
};

static LONGLONG time_of_all( struct process *info )
{
    LONGLONG sum = 0;

    for (;;)
    {
        sum += info->kernel_time + info->user_time;
        if (!info->next) return sum;
        info = (struct process *)((char *)info + info->next);
    }
}

/* On NT the idle process is the first one. It has the number 0 and gets the time that no other process uses, so the times
 * of all processes together grow as fast as the clock. Old programs divide by the difference of two lists. */
static void test_idle( const char *arg )
{
    static BYTE buffer[2][0x80000];
    struct process *first = (struct process *)buffer[0];
    LONGLONG used, smallest = 0x7fffffffffffffff;
    int i, old = arg && !strcmp( arg, "old" );
    ULONG size = 0, exact = 0;
    NTSTATUS status;

    for (i = 0; i < 20; i++)
    {
        NtQuerySystemInformation( SystemProcessInformation, buffer[0], sizeof(buffer[0]), NULL );
        Sleep( 10 );
        NtQuerySystemInformation( SystemProcessInformation, buffer[1], sizeof(buffer[1]), NULL );
        used = time_of_all( (struct process *)buffer[1] ) - time_of_all( first );
        if (used < smallest) smallest = used;
    }
    if (!old)
    {
        check( first->id != 0, "a program for newer versions sees no idle process" );
        return;
    }
    check( !first->id && first->next, "the first process has number %lu", first->id );
    check( !first->name_length && !first->name, "it has no name" );
    check( first->threads == 1, "it has %lu threads", first->threads );
    check( smallest >= 90000, "in 10 ms all processes together use at least %ld units of 100 ns", (long)smallest );

    status = NtQuerySystemInformation( SystemProcessInformation, buffer[1], sizeof(buffer[1]), &exact );
    check( !status && exact > 200, "the list has %lu bytes", exact );
    memset( buffer[1], 0x55, sizeof(buffer[1]) );
    status = NtQuerySystemInformation( SystemProcessInformation, buffer[1], 200, &size );
    check( status == STATUS_INFO_LENGTH_MISMATCH && size >= exact, "only room for the first one: status %lx, size %lu", status, size );
    for (i = 200; i < sizeof(buffer[1]) && buffer[1][i] == 0x55; i++) ;
    check( i == sizeof(buffer[1]), "nothing is written behind the buffer" );
}

/* NT 3.1 knows only the first three fields: size now, largest size, number of page faults. */
static void test_cache( const char *arg )
{
    ULONG info[4] = { 0, 0, 0, 0x12345678 }, size = 0;
    NTSTATUS status = NtQuerySystemInformation( SystemFileCacheInformation, info, 12, &size );

    check( !status, "file cache, record of 12 bytes: status %lx", status );
    check( info[3] == 0x12345678, "nothing is written behind the record" );
    status = NtQuerySystemInformation( SystemFileCacheInformation, info, 8, &size );
    check( status == STATUS_INFO_LENGTH_MISMATCH, "a record of 8 bytes is refused: %lx", status );
}

/* The call goes to the service "Schedule". When it does not run, NT returns an error, and the program goes on. */
static void test_jobs( const char *arg )
{
    DWORD (WINAPI *list)(const WCHAR *,BYTE **,DWORD,DWORD *,DWORD *,DWORD *) = function( "netapi32.dll", "NetScheduleJobEnum" );
    DWORD (WINAPI *info)(const WCHAR *,DWORD,BYTE **) = function( "netapi32.dll", "NetScheduleJobGetInfo" );
    DWORD (WINAPI *del)(const WCHAR *,DWORD,DWORD) = function( "netapi32.dll", "NetScheduleJobDel" );
    BYTE *buffer = NULL;
    DWORD count = 0, total = 0, resume = 0, ret[3], code = 0;

    __TRY
    {
        ret[0] = list( NULL, &buffer, 0xffffffff, &count, &total, &resume );
        ret[1] = info( NULL, 1, &buffer );
        ret[2] = del( NULL, 1, 1 );
    }
    __EXCEPT_ALL
    {
        code = GetExceptionCode();
    }
    __ENDTRY
    if (code) check( 0, "list of jobs without the scheduler: exception %lx", code );
    else check( ret[0] && ret[1] && ret[2], "list of jobs without the scheduler: errors %lu, %lu, %lu", ret[0], ret[1], ret[2] );
}

static void test_beep( const char *arg )
{
    DWORD start = GetTickCount(), time;

    Beep( 360, 300 );
    time = GetTickCount() - start;
    check( time >= 280, "Beep returns when its tone of 300 ms is over: %lu ms", time );
}

/* A program says how large its records are: 16 bytes in NT 3.1, which had no texts, and 20 later. */
static void test_toolbar( const char *arg )
{
    static const DWORD sizes[] = { 16, 20, 24 };
    HWND parent, toolbar;
    BYTE records[3 * 24], *record;
    TBBUTTON button;
    int i, k, right;

    InitCommonControls();
    parent = CreateWindowA( "STATIC", "x", WS_OVERLAPPEDWINDOW, 0, 0, 400, 100, 0, 0, 0, 0 );
    for (k = 0; k < 3; k++)
    {
        toolbar = CreateWindowA( TOOLBARCLASSNAMEA, "", WS_CHILD, 0, 0, 300, 30, parent, 0, 0, 0 );
        memset( records, 0xee, sizeof(records) );
        for (i = 0; i < 3; i++)
        {
            record = records + i * sizes[k];
            ((DWORD *)record)[0] = i;           /* picture, command, state and style, data, text */
            ((DWORD *)record)[1] = 101 + i;
            ((DWORD *)record)[2] = TBSTATE_ENABLED;
            ((DWORD *)record)[3] = 7 * i;
            if (sizes[k] > 16) ((DWORD *)record)[4] = -1;
        }
        SendMessageA( toolbar, TB_BUTTONSTRUCTSIZE, sizes[k], 0 );
        SendMessageA( toolbar, TB_ADDBUTTONSA, 3, (LPARAM)records );
        for (i = right = 0; i < 3; i++)
        {
            memset( &button, 0, sizeof(button) );
            SendMessageA( toolbar, TB_GETBUTTON, i, (LPARAM)&button );
            if (button.iBitmap == i && button.idCommand == 101 + i && button.fsState == TBSTATE_ENABLED && button.dwData == 7 * i) right++;
        }
        check( right == 3, "toolbar with records of %lu bytes: %d of 3 buttons are right", sizes[k], right );
        DestroyWindow( toolbar );
    }
    DestroyWindow( parent );
}

/* Debugging tools of NT 4 look at the version of this library before they use it. */
static void test_version( const char *arg )
{
    DWORD handle, size = GetFileVersionInfoSizeA( "imagehlp.dll", &handle );
    VS_FIXEDFILEINFO *info = NULL;
    BYTE *data = malloc( size + 1 );
    UINT len = 0;

    if (size && GetFileVersionInfoA( "imagehlp.dll", 0, size, data )) VerQueryValueA( data, "\\", (void **)&info, &len );
    check( info != NULL, "imagehlp.dll has a version" );
    if (info) check( info->dwFileVersionMS >= MAKELONG( 0, 4 ), "it is 4.0 or newer: %lx.%lx", info->dwFileVersionMS, info->dwFileVersionLS );
    free( data );
}

static void test_samss( const char *arg )
{
    SC_HANDLE manager = OpenSCManagerA( NULL, NULL, SC_MANAGER_CONNECT );
    SC_HANDLE service = OpenServiceA( manager, "SamSs", SERVICE_QUERY_CONFIG | SERVICE_QUERY_STATUS );
    QUERY_SERVICE_CONFIGA *config = malloc( 4096 );
    SERVICE_STATUS status = { 0 };
    DWORD size;
    BOOL ret;
    int i;

    ret = QueryServiceConfigA( service, config, 4096, &size );
    check( ret && config->dwStartType == SERVICE_AUTO_START, "the service SamSs starts by itself: start type %lu",
           ret ? config->dwStartType : ~0u );
    for (i = 0; i < 100 && QueryServiceStatus( service, &status ) && status.dwCurrentState != SERVICE_RUNNING; i++) Sleep( 100 );
    check( status.dwCurrentState == SERVICE_RUNNING, "it runs: state %lu", status.dwCurrentState );
}

static void test_netstatus( const char *arg )
{
    static const DWORD pairs[][2] =
    {
        { STATUS_SUCCESS, NERR_Success },
        { STATUS_ACCESS_DENIED, ERROR_ACCESS_DENIED },
        { STATUS_NO_SUCH_USER, NERR_UserNotFound },
        { STATUS_NO_SUCH_GROUP, NERR_GroupNotFound },
        { STATUS_USER_EXISTS, NERR_UserExists },
        { STATUS_WRONG_PASSWORD, ERROR_INVALID_PASSWORD },
        { STATUS_BAD_NETWORK_PATH, ERROR_BAD_NETPATH },
        { STATUS_MEMBER_NOT_IN_GROUP, NERR_UserNotInGroup },
    };
    DWORD (WINAPI *convert)(NTSTATUS) = function( "netapi32.dll", "NetpNtStatusToApiStatus" );
    DWORD i, ret;

    check( convert != NULL, "NetpNtStatusToApiStatus is there" );
    for (i = 0; convert && i < ARRAY_SIZE(pairs); i++)
    {
        ret = convert( pairs[i][0] );
        check( ret == pairs[i][1], "status %lx: error %lu, expected %lu", pairs[i][0], ret, pairs[i][1] );
    }
}

/* NT 3.x did not look at the length. Programs made for it may leave it out. */
static void test_placement( const char *arg )
{
    static const UINT lengths[] = { 0, 36, 60, sizeof(WINDOWPLACEMENT) };
    BOOL old = arg && !strcmp( arg, "old" );
    WINDOWPLACEMENT placement;
    HWND window;
    RECT rect;
    BOOL ret;
    int i;

    window = CreateWindowA( "STATIC", "x", WS_OVERLAPPEDWINDOW, 0, 0, 100, 100, 0, 0, 0, 0 );
    for (i = 0; i < ARRAY_SIZE(lengths); i++)
    {
        BOOL expect = old || lengths[i] == sizeof(placement);

        memset( &placement, 0, sizeof(placement) );
        placement.length = lengths[i];
        placement.showCmd = SW_HIDE;
        SetRect( &placement.rcNormalPosition, 10, 10, 210 + i, 200 );
        ret = SetWindowPlacement( window, &placement );
        GetWindowRect( window, &rect );
        check( ret == expect && (rect.right - rect.left == 200 + i) == expect, "SetWindowPlacement, length %u: %s, width %ld",
               lengths[i], ret ? "accepted" : "refused", rect.right - rect.left );
    }
    DestroyWindow( window );
}

/* A program that asks with a small buffer gets the list in parts and goes on where the last part ended. */
static void test_services( const char *arg )
{
    static char names[256][64];
    static BYTE large[0x10000], small[0x224];
    ENUM_SERVICE_STATUSA *status = (ENUM_SERVICE_STATUSA *)small;
    SC_HANDLE manager = OpenSCManagerA( NULL, NULL, GENERIC_READ );
    DWORD size, count, resume = 0, total = 0, got = 0, calls = 0, twice = 0, empty = 0, i, j;
    BOOL ret;

    ret = EnumServicesStatusA( manager, SERVICE_WIN32, SERVICE_STATE_ALL, (ENUM_SERVICE_STATUSA *)large, sizeof(large), &size, &total, &resume );
    check( ret && total && !resume, "list of services with a large buffer: %lu services, goes on at %lu", total, resume );
    do
    {
        memset( small, 0, sizeof(small) );
        ret = EnumServicesStatusA( manager, SERVICE_WIN32, SERVICE_STATE_ALL, status, sizeof(small), &size, &count, &resume );
        if (!ret && GetLastError() != ERROR_MORE_DATA) break;
        for (i = 0; i < count; i++)
        {
            if (!status[i].lpServiceName) { empty++; continue; }
            for (j = 0; j < got; j++) if (!strcmp( names[j], status[i].lpServiceName )) { twice++; break; }
            if (j == got && got < ARRAY_SIZE(names)) lstrcpynA( names[got++], status[i].lpServiceName, sizeof(names[0]) );
        }
    } while (!ret && ++calls < 200);
    check( ret && got == total && !twice && !empty, "with a small buffer: %lu of %lu services, %lu came again, %lu without a name", got, total, twice, empty );
    CloseServiceHandle( manager );
}

typedef struct { WCHAR *name, *comment; DWORD flags; WCHAR *full_name; DWORD id, next; } DISPLAY_USER;

static void test_users( const char *arg )
{
    DWORD (WINAPI *query)(const WCHAR *,DWORD,DWORD,DWORD,DWORD,DWORD *,void **) = function( "netapi32.dll", "NetQueryDisplayInformation" );
    DWORD index = 0, count, total = 0, calls = 0;
    DISPLAY_USER *users;

    do
    {
        count = 0;
        users = NULL;
        query( NULL, 1, index, 1000, 0xffff, &count, (void **)&users );
        if (count && users) index = users[count - 1].next;
        total += count;
    } while (count && ++calls < 10);
    check( total && calls == 1, "list of users, asked again behind the last one: %lu users in %lu parts", total, calls );
}

static void test_uptime( const char *arg )
{
    LONG (WINAPI *open)(void *,DWORD_PTR,void **) = function( "pdh.dll", "PdhOpenQueryA" );
    LONG (WINAPI *add)(void *,const char *,DWORD_PTR,void **) = function( "pdh.dll", "PdhAddCounterA" );
    LONG (WINAPI *collect)(void *) = function( "pdh.dll", "PdhCollectQueryData" );
    LONG (WINAPI *format)(void *,DWORD,DWORD *,void *) = function( "pdh.dll", "PdhGetFormattedCounterValue" );
    struct { DWORD status, pad; union { double number; LONGLONG whole; LONG small; } u; } value, whole;
    void *query, *counter;
    LONG ret;

    memset( &value, 0, sizeof(value) );
    memset( &whole, 0, sizeof(whole) );
    open( NULL, 0, &query );
    ret = add( query, "\\System\\System Up Time", 0, &counter );
    if (!ret) ret = collect( query );
    if (!ret) ret = format( counter, 0x400 /* PDH_FMT_LARGE */, NULL, &whole );
    if (!ret) ret = format( counter, 0x200 /* PDH_FMT_DOUBLE */, NULL, &value );
    check( !ret && whole.u.whole > 0 && value.u.number >= whole.u.whole && value.u.number < whole.u.whole + 1.0,
           "time since the start of the system: error %lx, %ld as a whole number, %ld as a floating point number",
           ret, (LONG)whole.u.whole, value.u.number < 2e9 && value.u.number > -2e9 ? (LONG)value.u.number : -1 );
}

static void test_audit( const char *arg )
{
    LSA_OBJECT_ATTRIBUTES attributes = { sizeof(attributes) };
    POLICY_AUDIT_EVENTS_INFO *info = NULL;
    NTSTATUS status;
    LSA_HANDLE policy;
    ULONG i, used = 0;

    status = LsaOpenPolicy( NULL, &attributes, POLICY_VIEW_AUDIT_INFORMATION, &policy );
    if (!status) status = LsaQueryInformationPolicy( policy, PolicyAuditEventsInformation, (void **)&info );
    check( !status && info && info->EventAuditingOptions && info->MaximumAuditEventCount >= 7,
           "table of the audit policy: status %lx, table %s, %lu entries", status,
           info && info->EventAuditingOptions ? "there" : "missing", info ? info->MaximumAuditEventCount : 0 );
    if (!info || !info->EventAuditingOptions) return;
    for (i = 0; i < info->MaximumAuditEventCount; i++) if (info->EventAuditingOptions[i]) used++;
    check( !used && !info->AuditingMode, "nothing is watched: %lu entries, mode %u", used, info->AuditingMode );
    LsaFreeMemory( info );
}

static void test_keys( const char *arg )
{
    static const struct { HKEY root; const char *name; } keys[] =
    {
        { HKEY_USERS, ".DEFAULT\\Control Panel\\Desktop" },
        { HKEY_LOCAL_MACHINE, "Hardware\\ResourceMap" },
    };
    HKEY key;
    LONG ret;
    int i;

    for (i = 0; i < ARRAY_SIZE(keys); i++)
    {
        ret = RegOpenKeyExA( keys[i].root, keys[i].name, 0, KEY_READ, &key );
        check( !ret, "key %s: %s", keys[i].name, ret ? "missing" : "there" );
        if (!ret) RegCloseKey( key );
    }
}

/* The names come one after the other, each with a zero at its end, and one more zero behind the last. */
static void test_dependencies( const char *arg )
{
    static const char want[] = "RpcSs\0Eventlog\0+Axp98Group\0";
    SC_HANDLE manager = OpenSCManagerA( NULL, NULL, SC_MANAGER_ALL_ACCESS ), service;
    QUERY_SERVICE_CONFIGA *config = malloc( 4096 );
    QUERY_SERVICE_CONFIGW *configW = malloc( 4096 );
    DWORD size, small, len;
    BOOL ret;

    if ((service = OpenServiceA( manager, "axp98dep", DELETE )))  /* left behind by a run that did not end */
    {
        DeleteService( service );
        CloseServiceHandle( service );
    }
    service = CreateServiceA( manager, "axp98dep", "axp98dep", SERVICE_ALL_ACCESS, SERVICE_WIN32_OWN_PROCESS, SERVICE_DEMAND_START,
                              SERVICE_ERROR_NORMAL, "C:\\windows\\system32\\none.exe", NULL, NULL, want, NULL, NULL );
    if (!service) { check( 0, "cannot make a service, error %lu", GetLastError() ); return; }
    memset( config, 0xee, 4096 );
    ret = QueryServiceConfigA( service, config, 4096, &size );
    check( ret && config->lpDependencies && !memcmp( config->lpDependencies, want, sizeof(want) ),
           "what the service depends on: \"%s\" is the first name", ret && config->lpDependencies ? config->lpDependencies : "" );
    QueryServiceConfigW( service, configW, 4096, &size );
    for (len = 0; configW->lpDependencies && configW->lpDependencies[len]; len += lstrlenW( configW->lpDependencies + len ) + 1) ;
    check( len == sizeof(want) - 1, "the same with wide characters: %lu characters, expected %lu", len, (DWORD)sizeof(want) - 1 );
    check( !QueryServiceConfigW( service, configW, size - 2, &small ) && GetLastError() == ERROR_INSUFFICIENT_BUFFER && small == size,
           "a buffer that is 2 bytes too small is refused" );
    ChangeServiceConfigA( service, SERVICE_NO_CHANGE, SERVICE_NO_CHANGE, SERVICE_NO_CHANGE, NULL, NULL, NULL, "", NULL, NULL, NULL );
    memset( config, 0xee, 4096 );
    ret = QueryServiceConfigA( service, config, 4096, &size );
    check( ret && (!config->lpDependencies || !*config->lpDependencies), "a service that depends on nothing" );
    DeleteService( service );
    CloseServiceHandle( service );
    CloseServiceHandle( manager );
}

/* A program that calls a function which is only a stub in Wine ends there. */
static void test_imm( const char *arg )
{
    static const char *names[] = { "ImmSendIMEMessageExA", "ImmSendIMEMessageExW", "ImmWINNLSEnableIME", "ImmWINNLSGetEnableStatus", "ImmWINNLSGetIMEHotkey" };
    HWND window = CreateWindowA( "STATIC", "x", WS_OVERLAPPEDWINDOW, 0, 0, 100, 100, 0, 0, 0, 0 );
    int i;

    for (i = 0; i < ARRAY_SIZE(names); i++)
    {
        DWORD code = 0;
        __TRY
        {
            void *func = function( "imm32.dll", names[i] );
            if (i == 3 || i == 4) ((DWORD (WINAPI *)(HWND))func)( window );
            else ((DWORD (WINAPI *)(HWND,LPARAM))func)( window, 0 );
        }
        __EXCEPT_ALL
        {
            code = GetExceptionCode();
        }
        __ENDTRY
        check( !code, "%s: exception %lx", names[i], code );
    }
    DestroyWindow( window );
}

static const struct
{
    const char *name;
    void (*func)( const char *arg );
} tests[] =
{
    { "exports", test_exports },
    { "threads", test_threads },
    { "font", test_font },
    { "strupr", test_strupr },
    { "processes", test_processes },
    { "idle", test_idle },
    { "cache", test_cache },
    { "jobs", test_jobs },
    { "beep", test_beep },
    { "toolbar", test_toolbar },
    { "version", test_version },
    { "samss", test_samss },
    { "netstatus", test_netstatus },
    { "placement", test_placement },
    { "services", test_services },
    { "users", test_users },
    { "uptime", test_uptime },
    { "audit", test_audit },
    { "keys", test_keys },
    { "dependencies", test_dependencies },
    { "imm", test_imm },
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
