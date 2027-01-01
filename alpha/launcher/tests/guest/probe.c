/* axp98 - a small program that tells what a program started by the launcher can see
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
 *
 *   probe look [FILE]        write folder, arguments, drives, variables, processors and version to FILE or the console
 *   probe exit NUMBER        end with this code (decimal, or hexadecimal with 0x)
 *   probe crash              read from address 16
 *   probe sleep MS           wait
 *   probe start MS           start "probe sleep MS" from the same file and end at once
 *   probe burn THREADS       compute in several threads for 2 s and tell how many processors that took
 *
 * With -DWINDOW it is a window program, and shows a window while it sleeps.
 */
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void look( FILE *out, int argc, char **argv )
{
    static char text[32768];
    OSVERSIONINFOA version;
    SYSTEM_INFO system;
    DWORD_PTR own, all;
    HANDLE file;
    char root[] = "A:\\", *p;
    int i;

    GetCurrentDirectoryA( sizeof(text), text );
    fprintf( out, "folder %s\n", text );
    GetModuleFileNameA( NULL, text, sizeof(text) );
    fprintf( out, "program %s\n", text );
    for (i = 1; i < argc; i++) fprintf( out, "argument %d [%s]\n", i, argv[i] );
    fprintf( out, "drives %lx\n", GetLogicalDrives() );
    for (; root[0] <= 'Z'; root[0]++)
        if (GetDriveTypeA( root ) != DRIVE_NO_ROOT_DIR) fprintf( out, "drive %c type %u\n", root[0], GetDriveTypeA( root ) );
    for (p = GetEnvironmentStringsA(); *p; p += strlen( p ) + 1)
        if (!strncmp( p, "WINE", 4 ) || !strncmp( p, "AXP", 3 )) fprintf( out, "variable %s\n", p );
    GetSystemInfo( &system );
    GetProcessAffinityMask( GetCurrentProcess(), &own, &all );
    fprintf( out, "architecture %u processors %lu mask %lx\n", system.wProcessorArchitecture,
             system.dwNumberOfProcessors, (unsigned long)own );
    version.dwOSVersionInfoSize = sizeof(version);
    GetVersionExA( &version );
    fprintf( out, "version %lu.%lu build %lu [%s]\n", version.dwMajorVersion, version.dwMinorVersion,
             version.dwBuildNumber & 0xffff, version.szCSDVersion );
#ifdef WINDOW
    fprintf( out, "screen %d x %d\n", GetSystemMetrics( SM_CXSCREEN ), GetSystemMetrics( SM_CYSCREEN ));
#endif
    file = CreateFileA( "Z:\\etc\\passwd", GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, 0 );
    fprintf( out, "disk %s\n", file == INVALID_HANDLE_VALUE ? "hidden" : "VISIBLE" );
}

static DWORD WINAPI burn( void *arg )
{
    volatile int *stop = arg;
    while (!*stop) ;
    return 0;
}

static void run_burn( FILE *out, int count )
{
    static volatile int stop;
    FILETIME created, ended, kernel, user;
    ULARGE_INTEGER time;
    HANDLE thread[64];
    DWORD id, start;
    int i;

    if (count > 64) count = 64;
    for (i = 0; i < count; i++) thread[i] = CreateThread( NULL, 0, burn, (void *)&stop, 0, &id );
    start = GetTickCount();
    Sleep( 2000 );
    stop = 1;
    WaitForMultipleObjects( count, thread, TRUE, INFINITE );
    start = GetTickCount() - start;
    GetProcessTimes( GetCurrentProcess(), &created, &ended, &kernel, &user );
    time.LowPart = user.dwLowDateTime;
    time.HighPart = user.dwHighDateTime;
    fprintf( out, "used %.1f processors\n", (double)(LONGLONG)time.QuadPart / 10000 / start );
}

int main( int argc, char **argv )
{
    const char *what = argc > 1 ? argv[1] : "look";
    FILE *out = stdout;

    if (!strcmp( what, "exit" )) ExitProcess( strtoul( argv[2], NULL, 0 ));
    if (!strcmp( what, "crash" )) return *(volatile int *)16;
    if (!strcmp( what, "sleep" ))
    {
#ifdef WINDOW
        HWND window = CreateWindowA( "STATIC", "probe", WS_OVERLAPPEDWINDOW | WS_VISIBLE, 100, 100, 300, 100, 0, 0, 0, 0 );
        UpdateWindow( window );
#endif
        Sleep( atoi( argv[2] ));
        return 0;
    }
    if (!strcmp( what, "start" ))
    {
        STARTUPINFOA startup = { sizeof(startup) };
        PROCESS_INFORMATION info;
        char program[MAX_PATH], line[MAX_PATH + 40];

        GetModuleFileNameA( NULL, program, sizeof(program) );
        sprintf( line, "\"%s\" sleep %s", program, argv[2] );
        return !CreateProcessA( program, line, NULL, NULL, FALSE, 0, NULL, NULL, &startup, &info );
    }
    if (!strcmp( what, "burn" )) run_burn( out, atoi( argv[2] ));
    else
    {
        if (argc > 2 && !(out = fopen( argv[2], "w" ))) return 3;
        look( out, argc, argv );
        if (out != stdout) fclose( out );
    }
    return 0;
}
