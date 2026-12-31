/*
 * Shows what a program sees of the system: processor type and number, and which library was loaded.
 * Arguments: "module NAME" prints the path of a library, "crash" ends with an access violation,
 * "code N" ends with exit code N.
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
#include <stdlib.h>
#include <string.h>
#include "windef.h"
#include "winbase.h"

int main( int argc, char *argv[] )
{
    char path[MAX_PATH], arch[64];
    SYSTEM_INFO info;
    DWORD_PTR process, system;

    if (argc > 1 && !strcmp( argv[1], "crash" ))
    {
        printf( "crash\n" ); fflush( stdout );
        *(volatile int *)(ULONG_PTR)16 = 1;
    }
    if (argc > 2 && !strcmp( argv[1], "code" )) return atoi( argv[2] );
    if (argc > 2 && !strcmp( argv[1], "module" ))
    {
        HMODULE module = LoadLibraryA( argv[2] );
        if (!module) { printf( "error %lu\n", GetLastError() ); return 1; }
        GetModuleFileNameA( module, path, sizeof(path) );
        printf( "%s\n", path );
        return 0;
    }
    GetSystemInfo( &info );
    GetProcessAffinityMask( GetCurrentProcess(), &process, &system );
    if (!GetEnvironmentVariableA( "PROCESSOR_ARCHITECTURE", arch, sizeof(arch) )) arch[0] = 0;
    printf( "architecture %u (%s) type %lu level %u revision %x processors %lu mask %lx %lx page %lx granularity %lx range %p-%p\n",
            info.wProcessorArchitecture, arch, info.dwProcessorType, info.wProcessorLevel, info.wProcessorRevision,
            info.dwNumberOfProcessors, process, system, info.dwPageSize, info.dwAllocationGranularity,
            info.lpMinimumApplicationAddress, info.lpMaximumApplicationAddress );
    return 0;
}
