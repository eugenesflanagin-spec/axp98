/* milestone 4: our own window program
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later. */
#include <windows.h>
#include <stdio.h>

int WINAPI WinMain( HINSTANCE inst, HINSTANCE prev, LPSTR cmd, int show )
{
    char text[200];
    SYSTEM_INFO si;
    int ret;

    GetSystemInfo( &si );
    wsprintfA( text, "This program is Alpha code (machine %d, level %d).\nIt runs on %d processors.\n\nDoes the window look right?",
               si.wProcessorArchitecture, si.wProcessorLevel, si.dwNumberOfProcessors );
    ret = MessageBoxA( 0, text, "axp98: first Alpha window", MB_YESNO | MB_ICONINFORMATION );
    return ret;
}
