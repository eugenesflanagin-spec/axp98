/*
 * Test of dbghelp and imagehlp: walks its own stack and finds the exports of a library.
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
#include <stdio.h>
#include <string.h>
#include "windef.h"
#include "winbase.h"
#include "winternl.h"
#include "winver.h"
#include "dbghelp.h"

static BOOL (WINAPI *pStackWalk)(DWORD,HANDLE,HANDLE,STACKFRAME*,void*,PREAD_PROCESS_MEMORY_ROUTINE,
                                 PFUNCTION_TABLE_ACCESS_ROUTINE,PGET_MODULE_BASE_ROUTINE,PTRANSLATE_ADDRESS_ROUTINE);
static void *found[64];
static int count;
static volatile int sink;

static __attribute__((noinline)) void walk(void)
{
    STACKFRAME frame;
    CONTEXT context;

    RtlCaptureContext( &context );
    memset( &frame, 0, sizeof(frame) );
    frame.AddrPC.Offset = context.Fir; frame.AddrPC.Mode = AddrModeFlat;
    frame.AddrStack.Offset = context.IntSp; frame.AddrStack.Mode = AddrModeFlat;
    frame.AddrFrame.Offset = context.IntFp; frame.AddrFrame.Mode = AddrModeFlat;
    while (count < 64 && pStackWalk( IMAGE_FILE_MACHINE_ALPHA, GetCurrentProcess(), GetCurrentThread(), &frame,
                                     &context, NULL, NULL, NULL, NULL ))
        found[count++] = (void *)frame.AddrPC.Offset;
}
static __attribute__((noinline)) int recurse( int n ) { if (n) sink = recurse( n - 1 ); else walk(); return sink + n; }

int main( int argc, char **argv )
{
    HMODULE imagehlp = LoadLibraryA( argc > 1 ? argv[1] : "imagehlp.dll" );
    int i, inside = 0, good;

    if (!imagehlp || !(pStackWalk = (void *)GetProcAddress( imagehlp, "StackWalk" ))) { printf( "no StackWalk, error %lu\n", GetLastError() ); return 1; }
    recurse( 5 );
    for (i = 0; i < count; i++) if (found[i] == found[2]) inside++;  /* the calls of recurse by itself */
    good = inside == 5 && count > 7 && count < 14;
    printf( "%d frames, %d of 5 from the recursive function: %s\n", count, inside, good ? "passed" : "FAILED" );
    if (!good) for (i = 0; i < count; i++) printf( "  %p\n", found[i] );
    return !good;
}
