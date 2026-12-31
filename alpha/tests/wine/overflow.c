/*
 * Test of the end of the stack: recursion with small and large frames until the stack is full.
 * Each time the program gets a stack overflow, goes on, and the limit of the stack is a multiple of 8 KB.
 *
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 */
#include <stdarg.h>
#include <stdio.h>
#include "ntstatus.h"
#define WIN32_NO_STATUS
#include "windef.h"
#include "winbase.h"
#include "winternl.h"
#include "wine/exception.h"
#include "wine/asm.h"

#define ARRAY_SIZE(x) (sizeof(x) / sizeof((x)[0]))
static int ran, bad;
#define OK(cond, ...) do { ran++; if (!(cond)) { bad++; printf( "line %d: ", __LINE__ ); printf( __VA_ARGS__ ); printf( "\n" ); } } while (0)

/* A function with a frame of that size which calls itself until the stack is full. Programs touch the stack below sp, at
 * 4 KB and then every 8 KB, before they move sp (Windows NT for Alpha Calling Standard, 6.1.3). With probe = 0 only the
 * new top is touched. */
extern void recurse( DWORD size, DWORD probe );
__ASM_GLOBAL_FUNC( recurse,
                   "lda $30,-32($30)\n\t"
                   "stq $26,0($30)\n\t"
                   "stq $15,8($30)\n\t"
                   "bis $30,$30,$15\n"
                   __ASM_ALPHA_PROLOGUE_END("recurse")
                   "subq $30,$16,$1\n\t"        /* new sp */
                   "beq $17,2f\n\t"
                   "lda $2,-4096($30)\n"
                   "1:\tcmpult $2,$1,$3\n\t"
                   "bne $3,2f\n\t"
                   "stq $31,0($2)\n\t"
                   "lda $2,-8192($2)\n\t"
                   "br $31,1b\n"
                   "2:\tstq $31,0($1)\n\t"
                   "bis $1,$1,$30\n\t"
                   "bsr $26,recurse\n\t"
                   "bis $15,$15,$30\n\t"
                   "ldq $26,0($30)\n\t"
                   "ldq $15,8($30)\n\t"
                   "lda $30,32($30)\n\t"
                   "ret $31,($26),1\n"
                   __ASM_ALPHA_PDATA("recurse", "0", "0") )

static const struct { DWORD size, probe; } sizes[] = { { 112, 0 }, { 5120, 1 }, { 8192, 1 }, { 102400, 1 } };

struct result { DWORD code, address, sp, limit_before, limit_in_filter, limit_after, base, bottom; int sum; };

static LONG CALLBACK filter( EXCEPTION_POINTERS *ptrs, void *arg )
{
    struct result *result = arg;

    result->code = ptrs->ExceptionRecord->ExceptionCode;
    result->address = (DWORD)ptrs->ExceptionRecord->ExceptionAddress;
    result->sp = ptrs->ContextRecord->IntSp;
    result->limit_in_filter = (DWORD)NtCurrentTeb()->Tib.StackLimit;
    return EXCEPTION_EXECUTE_HANDLER;
}

static int __attribute__((noinline)) use_stack( int depth )
{
    volatile char buffer[500];
    buffer[depth] = depth;
    return depth ? use_stack( depth - 1 ) + buffer[depth] : 0;
}

static DWORD WINAPI thread( void *arg )
{
    static struct result results[ARRAY_SIZE(sizes)];
    const int i = (INT_PTR)arg;
    struct result *result = &results[i];

    result->base = (DWORD)NtCurrentTeb()->Tib.StackBase;
    result->bottom = (DWORD)NtCurrentTeb()->DeallocationStack;
    result->limit_before = (DWORD)NtCurrentTeb()->Tib.StackLimit;
    __TRY { recurse( sizes[i].size, sizes[i].probe ); }
    __EXCEPT_CTX( filter, result ) { result->sum = use_stack( 100 ); }
    __ENDTRY
    result->limit_after = (DWORD)NtCurrentTeb()->Tib.StackLimit;

    OK( result->code == STATUS_STACK_OVERFLOW, "%ld: code %lx", sizes[i].size, result->code );
    OK( result->address >= (DWORD)recurse && result->address < (DWORD)recurse + 100, "%ld: address %lx", sizes[i].size, result->address );
    OK( result->sum == 5050, "%ld: sum %d", sizes[i].size, result->sum );
    OK( !(result->limit_before & 0x1fff), "%ld: limit before %lx", sizes[i].size, result->limit_before );
    OK( !(result->limit_in_filter & 0x1fff), "%ld: limit in the filter %lx", sizes[i].size, result->limit_in_filter );
    OK( !(result->limit_after & 0x1fff), "%ld: limit after %lx", sizes[i].size, result->limit_after );
    OK( result->limit_after == result->bottom + 0x2000, "%ld: limit after %lx, bottom %lx", sizes[i].size, result->limit_after, result->bottom );
    OK( result->sp - result->limit_after >= 0x2000, "%ld: only %lx bytes were left", sizes[i].size, result->sp - result->limit_after );
    printf( "frame %6ld: stack %08lx-%08lx, limit %08lx, then %08lx, sp %08lx\n", sizes[i].size, result->bottom, result->base,
            result->limit_before, result->limit_after, result->sp );
    return 1234;
}

int main( int argc, char *argv[] )
{
    DWORD id, code;
    HANDLE handle;
    int i;

    for (i = 0; i < ARRAY_SIZE(sizes); i++)
    {
        handle = CreateThread( NULL, 0, thread, (void *)(INT_PTR)i, 0, &id );
        OK( WaitForSingleObject( handle, 20000 ) == WAIT_OBJECT_0, "%d: no end", i );
        GetExitCodeThread( handle, &code );
        OK( code == 1234, "%d: exit code %lx", i, code );
        CloseHandle( handle );
    }
    /* the first thread has the size of the stack that the program file names */
    thread( (void *)1 );
    printf( "overflow: %d of %d passed\n", ran - bad, ran );
    return bad != 0;
}
