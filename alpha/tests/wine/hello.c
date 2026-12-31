/* milestone 2: kernel32 and msvcrt
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later. */
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "wine/exception.h"

int main( int argc, char **argv )
{
    SYSTEM_INFO si;
    char buf[MAX_PATH];
    FILE *f;
    int i;

    GetSystemInfo( &si );
    printf( "hello from an Alpha program, argc=%d\n", argc );
    for (i = 1; i < argc; i++) printf( "arg %d: %s\n", i, argv[i] );
    printf( "architecture %d level %d processors %lu page size %lu\n", si.wProcessorArchitecture, si.wProcessorLevel,
            si.dwNumberOfProcessors, si.dwPageSize );
    printf( "%.6f %s %I64d\n", sqrt( 2.0 ), "text", (__int64)1 << 40 );
    GetSystemDirectoryA( buf, sizeof(buf) );
    printf( "system directory %s\n", buf );
    GetTempPathA( sizeof(buf), buf );
    strcat( buf, "axp98.txt" );
    if (!(f = fopen( buf, "w" ))) return 1;
    fprintf( f, "line one\nline two\n" );
    fclose( f );
    f = fopen( buf, "r" );
    while (fgets( buf, sizeof(buf), f )) printf( "read: %s", buf );
    fclose( f );
    fflush( stdout );
    /* the compiler has no __try for Alpha, so this uses the macros of Wine */
    __TRY { *(volatile int *)16 = 1; }
    __EXCEPT_ALL { printf( "exception %08lx caught\n", (unsigned long)GetExceptionCode() ); }
    __ENDTRY
    return 7;
}
