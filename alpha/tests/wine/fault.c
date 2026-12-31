/* Memory faults: code, address of the instruction and both parameters, and going on after a handler has repaired the page.
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later. */
#include <windows.h>
#include <stdio.h>
#include <string.h>
#include "wine/asm.h"

static int bad, tests, mode, seen;    /* mode 0: skip the instruction, 1: make the named page available and repeat it */
static EXCEPTION_RECORD last;
static DWORD last_pc, resume;

/* one instruction each, then return; a0 = address, v0 = the value */
#define ONE( name, insn ) DWORD name( void *ptr ); \
    __ASM_GLOBAL_FUNC( name, "lda $0,-1($31)\n\t" "lda $17,0x5a($31)\n" #name "_i:\n\t" insn "\n\t" "ret $31,($26),1" )
ONE( ldl, "ldl $0,0($16)" )        ONE( stl, "stl $17,0($16)" )       ONE( ldq, "ldq $0,0($16)" )
ONE( stq, "stq $17,0($16)" )       ONE( ldq_u, "ldq_u $0,0($16)" )    ONE( ldt, "ldt $f0,0($16)" )
ONE( ldl_l, "ldl_l $0,0($16)" )    ONE( stl_c, "stl_c $17,0($16)" )   ONE( ldbu, "ldbu $0,0($16)" )
/* the same address plus 4 GB, and the address with the upper half clear although bit 31 is set */
#define TWO( name, prepare, insn ) DWORD name( void *ptr ); \
    __ASM_GLOBAL_FUNC( name, prepare "\n\t" "lda $17,0x5a($31)\n" #name "_i:\n\t" insn "\n\t" "ret $31,($26),1" )
TWO( ldl_4g, "lda $0,1($31)\n\tsll $0,32,$0\n\tbis $16,$0,$16", "ldl $0,0($16)" )
TWO( stl_4g, "lda $0,1($31)\n\tsll $0,32,$0\n\tbis $16,$0,$16", "stl $17,0($16)" )
TWO( ldl_zext, "zapnot $16,15,$16", "ldl $0,0($16)" )

static LONG WINAPI handler( EXCEPTION_POINTERS *ptrs )
{
    CONTEXT *ctx = ptrs->ContextRecord;
    DWORD old;

    last = *ptrs->ExceptionRecord;
    last_pc = (DWORD)ctx->Fir;
    if (++seen > 5) { printf( "FAIL endless loop\n" ); ExitProcess( 1 ); }
    if (resume) { ctx->Fir = resume; return EXCEPTION_CONTINUE_EXECUTION; }
    if (mode == 1) VirtualProtect( (void *)last.ExceptionInformation[1], 1, PAGE_READWRITE, &old );
    else ctx->Fir += 4;
    return EXCEPTION_CONTINUE_EXECUTION;
}

static void check( const char *name, DWORD pc, DWORD write, DWORD addr )
{
    int ok = seen == 1 && last.ExceptionCode == STATUS_ACCESS_VIOLATION && (DWORD)last.ExceptionAddress == pc && last_pc == pc &&
             last.NumberParameters == 2 && last.ExceptionInformation[0] == write && last.ExceptionInformation[1] == addr;
    tests++;
    if (!ok) bad++;
    printf( "%s %s\n", ok ? "PASS" : "FAIL", name );
    if (!ok) printf( "     %d times, code %lx pc %p/%lx (expected %lx) %ld %lx (expected %ld %lx)\n", seen, last.ExceptionCode, last.ExceptionAddress,
                     last_pc, pc, (DWORD)last.ExceptionInformation[0], (DWORD)last.ExceptionInformation[1], write, addr );
    seen = 0;
}

static void value( const char *name, DWORD got, DWORD expect )
{
    tests++;
    if (got != expect) bad++;
    printf( "%s %s", got == expect ? "PASS" : "FAIL", name );
    if (got != expect) printf( " %lx, expected %lx", got, expect );
    printf( "\n" );
}

/* the function's single load or store is its third instruction, or later after the preparation */
#define PC( func ) insn_of( (DWORD *)func )
static DWORD insn_of( DWORD *p ) { while (p[1] != 0x6bfa8001) p++; return (DWORD)p; }

int main(void)
{
    char *page = VirtualAlloc( NULL, 0x20000, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE ), *gone = page + 0x10000;
    DWORD old, size, i;
    SYSTEM_INFO si;
    void *top = (void *)0x7fff0000;
    void (* volatile call)(void);   /* the compiler drops the call of a constant null pointer */

    GetSystemInfo( &si );
    size = si.dwPageSize;
    memset( page, 0x11, 0x20000 );
    memset( gone, 0x22, 0x10000 );
    AddVectoredExceptionHandler( TRUE, handler );

    ldl( (void *)16 );              check( "read at a low address", PC(ldl), 0, 16 );
    stl( (void *)16 );              check( "write at a low address", PC(stl), 1, 16 );
    ldl_l( (void *)16 );            check( "LDL_L", PC(ldl_l), 0, 16 );
    ldbu( (void *)17 );             check( "LDBU", PC(ldbu), 0, 17 );
    ldl( top );                     check( "read at 0x7fff0000", PC(ldl), 0, (DWORD)top );
    ldl( (void *)0x80000000 );      check( "read at 0x80000000", PC(ldl), 0, 0x80000000 );
    stl( (void *)0xfffffff0 );      check( "write at the last address", PC(stl), 1, 0xfffffff0 );
    ldl_zext( (void *)0x80000000 ); check( "read at 0x80000000 without sign extension", PC(ldl_zext), 0, 0x80000000 );
    ldl_4g( page );                 check( "read 4 GB above a good address", PC(ldl_4g), 0, (DWORD)page );
    stl_4g( page );                 check( "write 4 GB above a good address", PC(stl_4g), 1, (DWORD)page );
    value( "nothing was written", *(DWORD *)page, 0x11111111 );

    resume = PC( ldl ) + 4;   /* a jump to nowhere: go on at the ret of a function, ra is still right */
    call = NULL; call();                    check( "call of a null pointer", 0, 0, 0 );
    call = top; call();                     check( "call of 0x7fff0000", 0x7fff0000, 0, 0x7fff0000 );
    VirtualProtect( gone, 0x10000, PAGE_NOACCESS, &old );
    call = (void *)(gone + 0x100); call();    check( "call of a page without access", (DWORD)gone + 0x100, 0, (DWORD)gone + 0x100 );
    resume = 0;

    mode = 1;
    for (i = 0; i < 2; i++)   /* across a border, first of 64 KB and then of the next page */
    {
        char *border = gone + (i ? size : 0);
        value( "misaligned read across the border", ldl( border - 2 ), i ? 0x22222222 : 0x22221111 );
        check( "   names the missing page", PC(ldl), 0, (DWORD)border );
        VirtualProtect( border, size, PAGE_NOACCESS, &old );
        ldq( border - 1 );                  check( "misaligned LDQ", PC(ldq), 0, (DWORD)border );
        VirtualProtect( border, size, PAGE_NOACCESS, &old );
        ldt( border - 7 );                  check( "misaligned LDT", PC(ldt), 0, (DWORD)border );
        VirtualProtect( border, size, PAGE_NOACCESS, &old );
        stq( border - 4 );                  check( "misaligned STQ", PC(stq), 1, (DWORD)border );
        value( "   lower half", *(DWORD *)(border - 4), 0x5a );
        value( "   upper half", *(DWORD *)border, 0 );
        memset( border - 4, i ? 0x22 : 0x11, 4 ); memset( border, 0x22, 4 );
        VirtualProtect( border, size, PAGE_NOACCESS, &old );
        ldq_u( border - 1 );                value( "LDQ_U at the end of a page does not fault", seen, 0 );
        ldq_u( border + 3 );                check( "LDQ_U names the address without its low bits", PC(ldq_u), 0, (DWORD)border );
        VirtualProtect( border, size, PAGE_READONLY, &old );
        value( "read only page: read", ldl( border ), 0x22222222 );
        stl( border + 4 );                  check( "read only page: write", PC(stl), 1, (DWORD)border + 4 );
        value( "   the write was done afterwards", *(DWORD *)(border + 4), 0x5a );
        *(DWORD *)(border + 4) = 0x22222222;
    }
    printf( "%d of %d passed\n", tests - bad, tests );
    return bad != 0;
}
