/* milestone 1: only ntdll. NtWriteFile has nine arguments, so three of them are on the stack.
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later. */
#include <stdarg.h>
#include "ntstatus.h"
#define WIN32_NO_STATUS
#include "windef.h"
#include "winnt.h"
#include "winternl.h"

void __cdecl start(void)
{
    static const char text[] = "Alpha program: ntdll works\n";
    IO_STATUS_BLOCK io;

    NtWriteFile( NtCurrentTeb()->Peb->ProcessParameters->hStdOutput, 0, NULL, NULL, &io, text, sizeof(text) - 1, NULL, NULL );
    NtTerminateProcess( NtCurrentProcess(), 42 );
}
