/* speed.c - a loop with a known number of instructions, for M4
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
 * speed.exe ROUNDS: 8 Alpha instructions in each round; prints the instructions and the milliseconds,
 * and what the builder's test program does not print of GetSystemInfo. */
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>

int main( int argc, char **argv )
{
    unsigned int rounds = argc > 1 ? atoi( argv[1] ) : 1000000;
    __int64 n = rounds, x = 1, y = 0;
    DWORD start = GetTickCount(), time;
    SYSTEM_INFO si;

    __asm__ volatile( "1: addq %1, 7, %1\n\txor %1, %2, %2\n\tsrl %2, 3, %2\n\taddq %2, %1, %1\n\tand %1, 255, %2\n\ts4addq %2, %1, %1\n\tsubq %0, 1, %0\n\tbne %0, 1b\n"
                      : "+r"(n), "+r"(x), "+r"(y) );
    time = GetTickCount() - start;
    printf( "%I64d instructions %lu ms value %I64d\n", (__int64)rounds * 8, time, x + y );
    GetSystemInfo( &si );
    printf( "processor type %lu, revision %04x\n", si.dwProcessorType, si.wProcessorRevision );
    return n != 0;
}
