/* fixed.c - test T9: programs without relocations have to be at the address that their file asks for
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
 * fixed.exe LIST: LIST has one path on each line. Every program is made suspended, looked at, and ended; none of its
 * code runs. Prints one line for each that is wrong and a last line with the numbers. */
#include <windows.h>
#include <winternl.h>
#include <stdio.h>
#include <string.h>

int main( int argc, char **argv )
{
    int right = 0, wrong = 0, not_started = 0;
    char path[1000];
    FILE *list = argc > 1 ? fopen( argv[1], "r" ) : NULL;

    if (!list) return 9;
    while (fgets( path, sizeof(path), list ))
    {
        STARTUPINFOA si = { sizeof(si) };
        PROCESS_INFORMATION pi;
        PROCESS_BASIC_INFORMATION info = { 0 };
        DWORD want = 0, lfanew = 0;
        void *is = NULL;
        SIZE_T got;
        FILE *f;

        path[strcspn( path, "\r\n" )] = 0;
        if (!(f = fopen( path, "rb" ))) { printf( "cannot open %s\n", path ); not_started++; continue; }
        fseek( f, 60, SEEK_SET ); fread( &lfanew, 4, 1, f );
        fseek( f, lfanew + 52, SEEK_SET ); fread( &want, 4, 1, f );
        fclose( f );
        if (!CreateProcessA( path, NULL, NULL, NULL, FALSE, CREATE_SUSPENDED | DETACHED_PROCESS, NULL, NULL, &si, &pi ))
        {
            printf( "error %lu for %s\n", GetLastError(), path );
            not_started++;
            continue;
        }
        if (!NtQueryInformationProcess( pi.hProcess, ProcessBasicInformation, &info, sizeof(info), NULL ))
            ReadProcessMemory( pi.hProcess, (char *)info.PebBaseAddress + 8, &is, sizeof(is), &got );      /* ImageBaseAddress */
        if (is == (void *)(DWORD_PTR)want) right++;
        else { printf( "%p instead of %08lx: %s\n", is, want, path ); wrong++; }
        TerminateProcess( pi.hProcess, 0 );
        CloseHandle( pi.hThread );
        CloseHandle( pi.hProcess );
    }
    printf( "right %d, wrong %d, not started %d\n", right, wrong, not_started );
    return wrong != 0;
}
