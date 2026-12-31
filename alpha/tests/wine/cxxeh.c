/*
 * Test of the C++ exception handler for the tables of the Microsoft compiler for Alpha.
 * The compiler of this project doesn't build such tables, so they are written by hand.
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
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include "windef.h"
#include "winbase.h"
#include "wine/exception.h"
#include "wine/asm.h"

extern void WINAPI _CxxThrowException( void *object, void *info );
extern void __cdecl __CxxEHGoto( void *target, int state, void *frame );
typedef void (__cdecl *se_translator)( unsigned int code, EXCEPTION_POINTERS *ptrs );

/* only functions that every msvcrt has, so that the test also runs with an original one beside it */
static void print( const char *format, ... )
{
    char buffer[1024];
    DWORD written;
    va_list args;

    va_start( args, format );
    vsprintf( buffer, format, args );
    va_end( args );
    WriteFile( GetStdHandle( STD_OUTPUT_HANDLE ), buffer, strlen(buffer), &written, NULL );
}

static char log[512];
#define LOG(...) sprintf( log + strlen(log), __VA_ARGS__ )

/* type descriptors and throw information of int and double */
struct type_desc { const void *vtable; void *name; char mangled[4]; };
struct catchable { UINT flags; struct type_desc *type; int this_off, vbase, vbase_off, size; void *copy; };
struct type_array { UINT count; struct catchable *types[1]; };
struct throw_info { UINT flags; void *dtor; void *forward; struct type_array *array; };
struct type_desc type_int = { NULL, NULL, ".H" }, type_double = { NULL, NULL, ".N" };
static void destroy_object( int *obj ) { LOG( " D%d", *obj ); }
static struct catchable catch_int_type = { 0, &type_int, 0, -1, 0, sizeof(int), NULL };
static struct type_array int_array = { 1, { &catch_int_type } };
static struct throw_info throw_int = { 0, destroy_object, NULL, &int_array };
static struct catchable catch_double_type = { 1, &type_double, 0, -1, 0, sizeof(double), NULL };
static struct type_array double_array = { 1, { &catch_double_type } };
static struct throw_info throw_double = { 0, NULL, NULL, &double_array };

/* int try_func( void (*func)(int), int arg ): calls func in a try block with an object that needs a destructor
 * frame of 112 bytes: 0 ra, 8 s0, 16 fp, 56 result, 64 caught object, 72 arg, 96 exception block, virtual frame - 16 */
extern int try_func( void (*func)(int), int arg );
extern char try_func_continue[];
__ASM_GLOBAL_FUNC( try_func,
                   "lda $30,-112($30)\n\t"
                   "stq $26,0($30)\n\t"
                   "stq $9,8($30)\n\t"
                   "stq $31,96($30)\n"
                   __ASM_ALPHA_PROLOGUE_END("try_func")
                   "stl $30,100($30)\n\t"     /* frame pointer for the funclets */
                   "stl $17,72($30)\n\t"
                   "lda $9,0x5a5a($31)\n\t"
                   "lda $1,1($31)\n\t"
                   "stl $1,96($30)\n\t"       /* state 1: in the try block */
                   "lda $1,2($31)\n\t"
                   "stl $1,96($30)\n\t"       /* state 2: an object exists */
                   "bis $31,$16,$27\n\t"
                   "bis $31,$17,$16\n\t"
                   "jsr $26,($27),0\n\t"
                   "stl $31,96($30)\n\t"
                   "stl $31,56($30)\n\t"
                   "br $31,try_func_continue\n\t"
                   ".globl try_func_continue\n"
                   "try_func_continue:\n\t"
                   "ldl $16,56($30)\n\t"
                   "bis $31,$9,$17\n\t"       /* must have survived */
                   "ldl $18,96($30)\n\t"
                   "bsr $26,try_end\n\t"
                   "ldq $26,0($30)\n\t"
                   "ldq $9,8($30)\n\t"
                   "lda $30,112($30)\n\t"
                   "ret $31,($26),1\n"
                   __ASM_ALPHA_PDATA("try_func", "_CxxFrameHandler", "try_func_info") )

/* catch funclet with own frame; the frame pointer of try_func is in a1 */
extern char catch_int_funclet[], catch_all_funclet[], cleanup_funclet[];
#define FUNCLET(name,helper) \
__ASM_GLOBAL_FUNC( name, \
                   "lda $30,-16($30)\n\t" \
                   "stq $26,0($30)\n" \
                   __ASM_ALPHA_PROLOGUE_END(#name) \
                   "bis $31,$1,$16\n\t"       /* the frame is in t0, too */ \
                   "bsr $26," helper "\n\t" \
                   "ldq $26,0($30)\n\t" \
                   "lda $30,16($30)\n\t" \
                   "ret $31,($26),1\n" \
                   __ASM_ALPHA_PDATA(#name, "0", "0") )
FUNCLET( catch_int_funclet, "catch_int" )
FUNCLET( catch_all_funclet, "catch_all" )
FUNCLET( cleanup_funclet, "cleanup" )

struct frame { char pad[56]; int result; int pad2; int object; int pad3; int arg; };

struct catch_block { UINT flags; void *type; int offset; void *func; };
struct unwind_entry { int next; void *func; };
struct try_block { int low, high; UINT count; struct catch_block *blocks; };
struct catch_block catches[2] = { { 0, &type_int, -48, catch_int_funclet }, { 0, NULL, 0, catch_all_funclet } };
struct unwind_entry unwind_map[3] = { { -1, NULL }, { 0, NULL }, { 1, cleanup_funclet } };
struct try_block try_map[1] = { { 1, 2, 2, catches } };
struct { UINT magic, states; void *unwind; UINT tries; void *try; int offset; } try_func_info =
    { 0x19930520, 3, unwind_map, 1, try_map, -16 };

int __attribute__((used)) try_end( int result, int s0, int state )
{
    if (s0 != 0x5a5a) LOG( " s0=%x", s0 );
    LOG( " E%d", result );
    return result;
}
void __attribute__((used)) cleanup( struct frame *frame ) { LOG( " U%d", frame->arg ); }

/* Nearly all compiled catch blocks leave through __CxxEHGoto. The msvcrt of NT 4 loses the address when one returns it,
 * so the test needs the argument "goto" for that library. */
static BOOL only_goto;

/* arg 1: leave by return, 2: by goto, 3: rethrow, 4: throw another exception */
void *__attribute__((used)) catch_int( struct frame *frame )
{
    static double value = 1.5;

    LOG( " I%d", frame->object );
    frame->result = frame->object + 100;
    switch (frame->arg)
    {
    case 2: __CxxEHGoto( try_func_continue, 0, frame ); break;
    case 3: _CxxThrowException( NULL, NULL ); break;
    case 4: _CxxThrowException( &value, &throw_double ); break;
    }
    if (only_goto) __CxxEHGoto( try_func_continue, 0, frame );
    return try_func_continue;
}
void *__attribute__((used)) catch_all( struct frame *frame )
{
    LOG( " A" );
    frame->result = 1;
    if (frame->arg == 2 || (only_goto && frame->arg != 3)) __CxxEHGoto( try_func_continue, 0, frame );
    if (frame->arg == 3) _CxxThrowException( NULL, NULL );
    return try_func_continue;
}

static void no_throw( int arg ) { LOG( " N" ); }
static void do_throw_int( int arg ) { int value = 7; LOG( " T" ); _CxxThrowException( &value, &throw_int ); }
static void do_throw_double( int arg ) { double value = 2.5; LOG( " T" ); _CxxThrowException( &value, &throw_double ); }
static void do_fault( int arg ) { LOG( " F" ); *(volatile int *)16 = 1; }
static void throw_through_wine( int arg )
{
    __TRY { do_throw_int( arg ); }
    __EXCEPT_PAGE_FAULT { LOG( " wrong" ); }
    __ENDTRY
}
static int inner_arg;
static void nested( int arg ) { try_func( do_throw_int, inner_arg ); }
static void nested_all( int arg ) { try_func( do_throw_double, inner_arg ); }
static void recurse( int arg ) { if (arg > 100) try_func( recurse, arg - 1 ); else do_throw_int( arg ); }
static void __cdecl translator( unsigned int code, EXCEPTION_POINTERS *ptrs )
{
    int value = 9;
    LOG( " X%x", code );
    _CxxThrowException( &value, &throw_int );
}
static int nested_run;
static void fault_in_try( int arg )
{
    __TRY { do_fault( arg ); }
    __EXCEPT_PAGE_FAULT { LOG( " P" ); }
    __ENDTRY
}

static int ran, bad;
static const char *only;  /* name of the one case to run */
static void check( const char *name, void (*func)(int), int arg, int inner, int result, const char *expect )
{
    int ret, i;

    if (only && strcmp( only, name )) return;
    for (i = 0; i < 3; i++)  /* the state must be the same again */
    {
        log[0] = 0; inner_arg = inner;
        ret = try_func( func, arg );
        ran++;
        if (ret != result || strcmp( log + 1, expect ))
        {
            bad++;
            print( "FAIL %s: returned %d, expected %d; log '%s', expected '%s'\n", name, ret, result, log + 1, expect );
            return;
        }
    }
    print( "ok   %-28s %s\n", name, log + 1 );
}

int main( int argc, char **argv )
{
    se_translator (__cdecl *set_translator)( se_translator ) = (void *)GetProcAddress( GetModuleHandleA( "msvcrt.dll" ),
        "?_set_se_translator@@YAP6AXIPAU_EXCEPTION_POINTERS@@@ZP6AXI0@Z@Z" );

    only_goto = argc > 1;
    if (argc > 2) only = argv[2];
    check( "no exception", no_throw, 1, 0, 0, "N E0" );
    check( "catch, return", do_throw_int, 1, 0, 107, "T U1 I7 D7 E107" );
    check( "catch, goto", do_throw_int, 2, 0, 107, "T U2 I7 D7 E107" );
    check( "catch all, return", do_throw_double, 1, 0, 1, "T U1 A E1" );
    check( "catch all, goto", do_throw_double, 2, 0, 1, "T U2 A E1" );
    check( "rethrow", nested, 1, 3, 107, "T U3 I7 U1 I7 D7 E107" );
    check( "rethrow, goto", nested, 2, 3, 107, "T U3 I7 U2 I7 D7 E107" );
    check( "throw in catch block", nested, 1, 4, 1, "T U4 I7 D7 U1 A E1" );
    check( "rethrow from catch all", nested_all, 1, 3, 1, "T U3 A U1 A E1" );
    check( "caught inside", nested, 1, 1, 0, "T U1 I7 D7 E107 E0" );
    check( "page fault", do_fault, 1, 0, 1, "F U1 A E1" );
    check( "page fault, goto", do_fault, 2, 0, 1, "F U2 A E1" );
    check( "page fault in Wine's __TRY", fault_in_try, 1, 0, 0, "F P E0" );
    check( "through Wine's __TRY", throw_through_wine, 1, 0, 107, "T U1 I7 D7 E107" );
    set_translator( translator );
    check( "translated page fault", do_fault, 1, 0, 109, "F Xc0000005 U1 I9 D9 E109" );
    set_translator( NULL );
    log[0] = 0;
    try_func( recurse, 120 );  /* 21 nested try blocks, the innermost one catches */
    ran++;
    if (strncmp( log, " T U100 I7 D7 E107 E0", 21 ) || strlen( log ) != 18 + 20 * 3)
    {
        bad++;
        print( "FAIL recursion: %s\n", log );
    }
    print( "%d of %d passed\n", ran - bad, ran );
    return bad != 0;
}
