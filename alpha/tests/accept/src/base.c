/* base.c - loads moved1.dll and moved2.dll, which want the same address, for M3
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
 * Exit code 0: both work, and one of them lies at another address than its file asks for. */
#include <windows.h>
#include <stdio.h>
#include <string.h>

int main( void )
{
    int i, moved = 0, bad = 0;
    for (i = 1; i <= 2; i++)
    {
        char name[20], path[MAX_PATH], text[40] = "";
        int (WINAPI *test)( char * );
        DWORD base = 0, got, lfanew = 0;
        HMODULE mod;
        HANDLE file;
        int rc;

        sprintf( name, "moved%d.dll", i );
        if (!(mod = LoadLibraryA( name ))) { printf( "%s: error %lu\n", name, GetLastError() ); return 9; }
        GetModuleFileNameA( mod, path, sizeof(path) );
        file = CreateFileA( path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL );
        SetFilePointer( file, 60, NULL, FILE_BEGIN );
        ReadFile( file, &lfanew, 4, &got, NULL );
        SetFilePointer( file, lfanew + 52, NULL, FILE_BEGIN );     /* ImageBase in the file */
        ReadFile( file, &base, 4, &got, NULL );
        CloseHandle( file );
        test = (void *)GetProcAddress( mod, "moved_test" );
        rc = test ? test( text ) : -1;
        printf( "%s: wants %08lx, is at %p, test %d, text %s\n", name, base, mod, rc, text );
        if (base != (DWORD)(DWORD_PTR)mod) moved++;
        if (rc || strcmp( text, "twothree" )) bad++;
    }
    printf( "moved %d, bad %d\n", moved, bad );
    return bad ? 2 : moved ? 0 : 3;
}
