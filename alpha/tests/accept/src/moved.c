/* moved.c - a DLL that is loaded twice under two names, both made for the same address: one of them has to move
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later. */
#include <windows.h>

static int attached;
static int add( int a, int b ) { return a + b + NUMBER; }
static int sub( int a, int b ) { return a - b - NUMBER; }
/* addresses in data and in code, in all the forms that a relocation table describes */
static int (*const table[])( int, int ) = { add, sub };
static const char *const names[] = { "zero", "one", "two", "three" };
static int big[70000] = { 1 };
static int *const far_end = &big[69999];

BOOL WINAPI DllMain( HINSTANCE inst, DWORD reason, void *reserved ) { if (reason == DLL_PROCESS_ATTACH) attached++; return TRUE; }

/* returns 0 when everything in the moved image points to the right place */
int WINAPI moved_test( char *text )
{
    if (attached != 1) return 1;
    if (table[0]( 20, 3 ) != 23 + NUMBER || table[1]( 20, 3 ) != 17 - NUMBER) return 2;
    *far_end = 77;
    if (big[69999] != 77 || big[0] != 1) return 3;
    lstrcpyA( text, names[2] );
    lstrcatA( text, names[3] );
    return 0;
}
