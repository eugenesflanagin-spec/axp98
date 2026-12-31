/*
 * Test of the rules for unwinding, C exception blocks, setjmp and register use on Alpha.
 * The compiler of this project doesn't build most of these forms, so the functions are written by hand.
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

static char log[256];
#define LOG(...) sprintf( log + strlen(log), __VA_ARGS__ )

/***********************************************************************
 * RtlVirtualUnwind with all kinds of table entries
 *
 * This code never runs, only its instructions are read. The entries are in the order of the addresses.
 */
extern DWORD unw_code[], unw_pdata[];
asm( ".text\n\t.globl unw_code\n\t.balign 16\n"
     "unw_code:\n"
     /* 0: normal function, prologue of 3 instructions, two forms of epilogues */
     "u0:\tlda $30,-64($30)\n\t"        /* 0 */
     "stq $26,0($30)\n\t"               /* 1 */
     "stq $9,8($30)\n"                  /* 2 */
     "u0p:\tbis $31,$31,$31\n\t"        /* 3 */
     "ldq $26,0($30)\n\t"               /* 4 */
     "lda $30,64($30)\n\t"              /* 5 */
     "ret $31,($26),1\n\t"              /* 6 */
     "addq $30,64,$30\n\t"              /* 7: literal, not a known epilogue */
     "ret $31,($26),1\n\t"              /* 8 */
     "addq $30,$1,$30\n\t"              /* 9 */
     "ret $31,($26),1\n"                /* 10 */
     "u0e:\n"
     /* 11: secondary, type 0: a part of the body */
     "u1:\tbis $31,$31,$31\n\tbis $31,$31,$31\n"                     /* 11, 12 */
     "u1e:\n"
     /* 13: the same; what looks like a prologue doesn't count */
     "u2:\tstq $10,16($30)\n\tbis $31,$31,$31\n"                     /* 13, 14 */
     "bis $31,$31,$31\n"                                             /* 15 */
     "u2e:\n"
     /* 16: secondary, type 1: a prologue without any instruction for the frame */
     "u3:\tbis $31,$31,$31\n\tbis $31,$31,$31\n"                     /* 16, 17 */
     "u3e:\n"
     /* 18: secondary, type 1: a prologue */
     "u4:\tlda $30,-32($30)\n\tstq $26,16($30)\n"                    /* 18, 19 */
     "bis $31,$31,$31\n"                                             /* 20 */
     "u4e:\n"
     /* 21: secondary, type 2: no frame */
     "u5:\tbis $31,$31,$31\n"                                        /* 21 */
     "u5e:\n"
     /* 22: secondary, type 3: not defined, treated like type 0 */
     "u6:\tstq $10,16($30)\n\tbis $31,$31,$31\n"                     /* 22, 23 */
     "u6e:\n"
     /* 24: secondary, points to the entry of 11 */
     "u7:\tbis $31,$31,$31\n"                                        /* 24 */
     "u7e:\n"
     /* 25: secondary, points to itself */
     "u8:\tbis $31,$31,$31\n"                                        /* 25 */
     "u8e:\n"
     /* 26: the low bits of the end address are reserved and ignored */
     "u9:\tlda $30,-64($30)\n\tstq $26,0($30)\n"                     /* 26, 27 */
     "u9p:\tbis $31,$31,$31\n\tbis $31,$31,$31\n\tbis $31,$31,$31\n" /* 28, 29, 30 */
     "u9e:\n"
     /* 31: the prologue is the whole function */
     "ua:\tlda $30,-64($30)\n\tstq $26,0($30)\n\tbis $31,$31,$31\n"  /* 31, 32, 33 */
     "uae:\n"
     /* 34: large frame */
     "ub:\tldah $28,1($31)\n\tlda $28,-256($28)\n\tsubq $30,$28,$30\n\tstq $26,0($30)\n"  /* 34 - 37 */
     "ubp:\tbis $31,$31,$31\n"                                       /* 38 */
     "ube:\n"
     /* 39: return address and saved values in registers */
     "uc:\tbis $31,$26,$10\n\tcpys $f10,$f10,$f2\n\tsubq $30,8,$30\n"  /* 39 - 41; the subq is ignored */
     "ucp:\tbis $31,$31,$31\n"                                       /* 42 */
     "uce:\n"
     /* 43: exact address of an interrupted function */
     "ud:\tstq $30,24($30)\n\tstq $26,0($30)\n\tstq $26,32($30)\n"   /* 43 - 45 */
     "udp:\tbis $31,$31,$31\n"                                       /* 46 */
     "ude:\n\t"
     "bis $31,$31,$31\n"                                             /* 47: no entry */
     ".section .pdata,\"dr\"\n\t.balign 4\n\t.globl unw_pdata\n"
     "unw_pdata:\n"
     "e0:\t.long u0, u0e, test_handler, 0x1234, u0p\n"
     "e1:\t.long u1, u1e, 0, 0, e0\n"
     "e2:\t.long u2, u2e, 0, 0, e0\n"
     "e3:\t.long u3, u3e, 0, 1, e0\n"
     "e4:\t.long u4, u4e, 0, 1, e0\n"
     "e5:\t.long u5, u5e, 0, 2, e0\n"
     "e6:\t.long u6, u6e, 0, 3, e0\n"
     "e7:\t.long u7, u7e, 0, 0, e1\n"
     "e8:\t.long u8, u8e, 0, 0, e8\n"
     "e9:\t.long u9, u9e + 2, 0, 0, u9p\n"
     "ea:\t.long ua, uae, 0, 0, uae\n"
     "eb:\t.long ub, ube, 0, 0, ubp\n"
     "ec:\t.long uc, uce, 0, 0, ucp + 3\n"  /* 3 = mode, ignored */
     "ed:\t.long ud, ude, 0, 0, udp\n"
     "\t.text\n" );

EXCEPTION_DISPOSITION WINAPI __attribute__((used)) test_handler( EXCEPTION_RECORD *rec, void *frame, CONTEXT *context, void *dispatch )
{
    return ExceptionContinueSearch;
}

#define RA_REG   0x111100
#define RA_STACK 0x222200
#define S0_STACK 0x33
#define S1_STACK 0x44
#define NONE     -1

static const struct
{
    int pc, entry, stack, in_function, real;  /* stack = adjustment of sp; real = 1 for sp, 0 for zero */
    ULONG next;
    ULONG s0, s1;
}
unwinds[] =
{
    {  0,  0,     0, 0, 1, RA_REG - 4 },
    {  1,  0,    64, 0, 1, RA_REG - 4 },
    {  2,  0,    64, 0, 1, RA_STACK - 4 },
    {  3,  0,    64, 1, 1, RA_STACK - 4, S0_STACK },
    {  4,  0,    64, 1, 1, RA_STACK - 4, S0_STACK },
    {  5,  0,    64, 0, 0, RA_REG - 4 },
    {  6,  0,     0, 0, 0, RA_REG - 4 },
    {  7,  0,    64, 1, 1, RA_STACK - 4, S0_STACK },
    {  8,  0,     0, 0, 0, RA_REG - 4 },
    {  9,  0,   128, 0, 0, RA_REG - 4 },
    { 11,  1,    64, 1, 1, RA_STACK - 4, S0_STACK },
    { 12,  1,    64, 1, 1, RA_STACK - 4, S0_STACK },
    { 13,  2,    64, 1, 1, RA_STACK - 4, S0_STACK },
    { 14,  2,    64, 1, 1, RA_STACK - 4, S0_STACK },
    { 15,  2,    64, 1, 1, RA_STACK - 4, S0_STACK },
    { 16,  3,     0, 0, 1, RA_REG - 4 },
    { 17,  3,     0, 0, 1, RA_REG - 4 },
    { 18,  4,     0, 0, 1, RA_REG - 4 },
    { 19,  4,    32, 0, 1, RA_REG - 4 },
    { 20,  4,    32, 0, 1, S1_STACK - 4 },
    { 21,  5,     0, 0, 0, RA_REG - 4 },
    { 22,  6,    64, 1, 1, RA_STACK - 4, S0_STACK },
    { 23,  6,    64, 1, 1, RA_STACK - 4, S0_STACK },
    { 24,  7,    64, 1, 1, RA_STACK - 4, S0_STACK },
    { 28,  9,    64, 1, 1, RA_STACK - 4 },
    { 29,  9,    64, 1, 1, RA_STACK - 4 },
    { 30,  9,    64, 1, 1, RA_STACK - 4 },
    { 31, 10,     0, 0, 1, RA_REG - 4 },
    { 33, 10,    64, 0, 1, RA_STACK - 4 },
    { 34, 11,     0, 0, 1, RA_REG - 4 },
    { 36, 11,     0, 0, 1, RA_REG - 4 },
    { 37, 11, 65280, 0, 1, RA_REG - 4 },
    { 38, 11, 65280, 1, 1, RA_STACK - 4 },
    { 42, 12,     0, 1, 1, 0x555500 - 4 },
    { 47, NONE,   0, 0, 0, RA_REG - 4 },
};

static void test_virtual_unwind(void)
{
    ULONGLONG stack[8] = { RA_STACK, S0_STACK, S1_STACK, 0x7788, 0x99990 };
    ULONG_PTR sp = (ULONG_PTR)stack, next, frame[2];
    RUNTIME_FUNCTION *func, *table = (RUNTIME_FUNCTION *)unw_pdata;
    BOOLEAN in_function;
    CONTEXT ctx;
    int i;

    for (i = 0; i < ARRAY_SIZE(unwinds); i++)
    {
        ULONG_PTR pc = (ULONG_PTR)(unw_code + unwinds[i].pc);

        memset( &ctx, 0, sizeof(ctx) );
        ctx.IntRa = RA_REG; ctx.IntSp = sp; ctx.IntT0 = 128; ctx.IntS1 = 0x555500; ctx.FltF2 = 0x4242;
        func = RtlLookupFunctionEntry( pc );
        OK( func == (unwinds[i].entry == NONE ? NULL : table + unwinds[i].entry), "%d: wrong entry %p, table %p", unwinds[i].pc, func, table );
        in_function = 0x55;
        next = RtlVirtualUnwind( pc, func, &ctx, &in_function, frame, NULL );
        OK( next == unwinds[i].next, "%d: next %lx", unwinds[i].pc, next );
        OK( ctx.IntSp == sp + unwinds[i].stack, "%d: sp %+d", unwinds[i].pc, (int)(ctx.IntSp - sp) );
        OK( in_function == unwinds[i].in_function, "%d: in_function %d", unwinds[i].pc, in_function );
        OK( frame[0] == sp + unwinds[i].stack, "%d: virtual frame %+d", unwinds[i].pc, (int)(frame[0] - sp) );
        OK( frame[1] == (unwinds[i].real ? sp : 0), "%d: real frame %lx, sp %lx", unwinds[i].pc, frame[1], sp );
        OK( ctx.IntS0 == unwinds[i].s0, "%d: s0 %I64x", unwinds[i].pc, ctx.IntS0 );
        if (unwinds[i].pc < 39) OK( ctx.IntS1 == (unwinds[i].s1 ? unwinds[i].s1 : 0x555500), "%d: s1 %I64x", unwinds[i].pc, ctx.IntS1 );
        if (unwinds[i].pc == 42) OK( ctx.FltF10 == 0x4242, "f10 not restored" );
    }

    /* an entry that points to itself: only the end is of interest */
    memset( &ctx, 0, sizeof(ctx) );
    ctx.IntRa = RA_REG; ctx.IntSp = sp;
    RtlVirtualUnwind( (ULONG_PTR)(unw_code + 25), table + 8, &ctx, &in_function, frame, NULL );
    OK( 1, "" );

    /* a second store of ra marks the later one as the exact address */
    memset( &ctx, 0, sizeof(ctx) );
    ctx.IntRa = RA_REG; ctx.IntSp = sp;
    next = RtlVirtualUnwind( (ULONG_PTR)(unw_code + 46), table + 13, &ctx, &in_function, frame, NULL );
    OK( next == 0x99990, "exact address %lx", next );
    OK( ctx.IntRa == RA_STACK, "ra %I64x", ctx.IntRa );
    OK( ctx.IntSp == 0x7788, "sp %I64x", ctx.IntSp );
}

/***********************************************************************
 * normal C exception blocks and setjmp
 *
 * int seh_func( void (*func)(void *), void *arg, struct block *block, void *jmpbuf, struct block *jmpblock )
 * frame of 96 bytes: 0 ra, 8 s0, 16 s1, 24 log value, 80 exception block (virtual frame - 16)
 */
struct block { void *func, *target; struct block *parent; DWORD zero; };
struct jmpbuf { DWORD fp, pc; struct block *block; DWORD type; ULONGLONG regs[22]; };

extern int seh_func( void (*func)(void *), void *arg, struct block *block, struct jmpbuf *buf, struct block *jmpblock );
extern char seh_except[], seh_finally[], seh_filter[];
extern int __cdecl _Otssetjmp3( struct jmpbuf *buf, void *frame, struct block *block );
extern int __cdecl _Otssetjmpex3( struct jmpbuf *buf, void *frame, struct block *block );
extern void __cdecl longjmp( struct jmpbuf *buf, int value );
static int (__cdecl *set_jump)( struct jmpbuf *buf, void *frame, struct block *block ) __attribute__((used));

__ASM_GLOBAL_FUNC( seh_func,
                   "lda $30,-96($30)\n\t"
                   "stq $26,0($30)\n\t"
                   "stq $9,8($30)\n\t"
                   "stq $10,16($30)\n\t"
                   "stq $31,80($30)\n"
                   __ASM_ALPHA_PROLOGUE_END("seh_func")
                   "stl $30,88($30)\n\t"      /* frame pointer for the funclets */
                   "stl $16,32($30)\n\t"
                   "stl $17,36($30)\n\t"
                   "stl $18,40($30)\n\t"
                   "lda $9,0x5a5a($31)\n\t"
                   "beq $19,1f\n\t"
                   "stl $20,80($30)\n\t"      /* block at the place of setjmp */
                   "bis $31,$19,$16\n\t"
                   "bis $31,$30,$17\n\t"
                   "bis $31,$20,$18\n\t"
                   "ldah $27,%hi(set_jump)($31)\n\t"
                   "ldl $27,%lo(set_jump)($27)\n\t"
                   "jsr $26,($27),0\n\t"
                   "bne $0,2f\n"
                   "1:\tldl $18,40($30)\n\t"
                   "stl $18,80($30)\n\t"      /* enter the block */
                   "ldl $27,32($30)\n\t"
                   "ldl $16,36($30)\n\t"
                   "jsr $26,($27),0\n\t"
                   "lda $0,-1($31)\n\t"
                   "br $31,2f\n\t"
                   ".globl seh_except\n"
                   "seh_except:\n\t"
                   "ldl $0,84($30)\n"         /* exception code */
                   "2:\tstl $31,80($30)\n\t"
                   "lda $1,-0x5a5a($9)\n\t"   /* must have survived */
                   "bis $0,$1,$0\n\t"
                   "ldq $26,0($30)\n\t"
                   "ldq $9,8($30)\n\t"
                   "ldq $10,16($30)\n\t"
                   "lda $30,96($30)\n\t"
                   "ret $31,($26),1\n"
                   __ASM_ALPHA_PDATA("seh_func", "_OtsCSpecificHandler", "-16") )

/* funclets that pass all of their registers on: check( a0, a1, a2, t0, v0, own address ) */
#define FUNCLET(name,helper) \
__ASM_GLOBAL_FUNC( name, \
                   "lda $30,-16($30)\n\t" \
                   "stq $26,0($30)\n" \
                   __ASM_ALPHA_PROLOGUE_END(#name) \
                   "bis $31,$1,$19\n\t" \
                   "bis $31,$0,$20\n\t" \
                   "ldah $21,%hi(" #name ")($31)\n\t" \
                   "lda $21,%lo(" #name ")($21)\n\t" \
                   "bsr $26," #helper "\n\t" \
                   "ldq $26,0($30)\n\t" \
                   "lda $30,16($30)\n\t" \
                   "ret $31,($26),1\n" \
                   __ASM_ALPHA_PDATA(#name, "0", "0") )
FUNCLET( seh_filter, check_filter )
FUNCLET( seh_finally, check_finally )

static DWORD last_frame;
static int filter_result;
int __attribute__((used)) check_filter( EXCEPTION_POINTERS *ptrs, void *own, DWORD a2, DWORD t0, DWORD v0, void *address )
{
    OK( own == address, "filter: a1 %p, address %p", own, address );
    OK( a2 == t0 && a2 == v0, "filter: frame in a2 %lx, t0 %lx, v0 %lx", a2, t0, v0 );
    last_frame = a2;
    LOG( " f%lx", ptrs->ExceptionRecord->ExceptionCode & 0xff );
    return filter_result;
}
int __attribute__((used)) check_finally( int abnormal, void *own, DWORD a2, DWORD t0, DWORD v0, void *address )
{
    OK( abnormal == 1, "finally: a0 %d", abnormal );
    OK( own == address, "finally: a1 %p, address %p", own, address );
    OK( a2 == t0 && a2 == v0, "finally: frame in a2 %lx, t0 %lx, v0 %lx", a2, t0, v0 );
    LOG( " F" );
    return 0;
}

static struct block outer = { seh_filter, seh_except, NULL, 0 };
static struct block inner = { seh_finally, NULL, &outer, 0 };
static struct block only_finally = { seh_finally, NULL, NULL, 0 };
static struct block nested_finally = { seh_finally, NULL, &only_finally, 0 };

static void fault( void *arg ) { LOG( " x" ); *(volatile int *)(ULONG_PTR)16 = 1; }
static void breakpoint( void *arg ) { DbgBreakPoint(); LOG( " b" ); }
static void nested( void *arg ) { seh_func( arg, NULL, &only_finally, NULL, NULL ); }
static void jump( void *arg ) { LOG( " j" ); longjmp( arg, 5 ); }
static void jump_zero( void *arg ) { longjmp( arg, 0 ); }
static void nested_jump( void *arg ) { seh_func( jump, arg, &only_finally, NULL, NULL ); }
static void jump_through_wine( void *arg )
{
    __TRY { nested_jump( arg ); }
    __EXCEPT_ALL { LOG( " wrong" ); }
    __ENDTRY
}

static void test_c_handler(void)
{
    struct jmpbuf buf;
    int i, ret;

    log[0] = 0; filter_result = 1;
    ret = seh_func( fault, NULL, &inner, NULL, NULL );
    OK( ret == (int)0xc0000005, "result %x", ret );
    OK( !strcmp( log, " x f5 F" ), "log '%s'", log );

    log[0] = 0;
    ret = seh_func( nested, fault, &inner, NULL, NULL );
    OK( ret == (int)0xc0000005, "result %x", ret );
    OK( !strcmp( log, " x f5 F F" ), "log '%s'", log );

    for (i = 0; i < 2; i++)
    {
        set_jump = i ? _Otssetjmpex3 : _Otssetjmp3;

        /* the block around setjmp stays, those inside are left */
        memset( &buf, 0xcc, sizeof(buf) ); log[0] = 0;
        ret = seh_func( jump, &buf, &nested_finally, &buf, &only_finally );
        OK( buf.type == 3, "%d: type %ld", i, buf.type );
        OK( buf.block == &only_finally, "%d: block %p", i, buf.block );
        OK( ret == 5, "%d: result %x", i, ret );
        OK( !strcmp( log, " j F" ), "%d: log '%s'", i, log );

        log[0] = 0;
        ret = seh_func( nested_jump, &buf, &only_finally, &buf, NULL );
        OK( ret == 5, "%d: result %x", i, ret );
        OK( !strcmp( log, " j F F" ), "%d: log '%s'", i, log );

        log[0] = 0;
        ret = seh_func( jump_through_wine, &buf, &only_finally, &buf, NULL );
        OK( ret == 5, "%d: result %x", i, ret );
        OK( !strcmp( log, " j F F" ), "%d: log '%s'", i, log );
        OK( NtCurrentTeb()->Tib.ExceptionList == (void *)~0u, "%d: exception list %p", i, NtCurrentTeb()->Tib.ExceptionList );

        ret = seh_func( jump_zero, &buf, NULL, &buf, NULL );
        OK( ret == 1, "%d: result %x", i, ret );
    }
}

/***********************************************************************
 * the rare handler with a table of ranges
 *
 * Filter and __finally functions get the virtual frame as second argument, like on other processors.
 */
extern int scope_func( void (*func)(void *), void *arg );
extern char scope_begin[], scope_inner[], scope_inner_end[], scope_end[], scope_except[];
extern EXCEPTION_DISPOSITION WINAPI __C_specific_handler( EXCEPTION_RECORD *rec, void *frame, CONTEXT *context, void *dispatch );
static LONG CALLBACK scope_filter( EXCEPTION_POINTERS *ptrs, DWORD frame );
static void CALLBACK scope_finally( BOOLEAN abnormal, DWORD frame );
struct { DWORD count; void *ranges[3][4]; } scope_table =
{
    3, { { scope_inner, scope_inner_end, scope_finally, NULL }, { scope_begin, scope_inner_end, scope_finally, NULL },
         { scope_begin, scope_end, scope_filter, scope_except } }
};
__ASM_GLOBAL_FUNC( scope_func,
                   "lda $30,-32($30)\n\t"
                   "stq $26,0($30)\n"
                   __ASM_ALPHA_PROLOGUE_END("scope_func")
                   "bis $31,$16,$27\n\t"
                   "bis $31,$17,$16\n"
                   "scope_begin:\n\t"
                   "bis $31,$31,$31\n"
                   "scope_inner:\n\t"
                   "jsr $26,($27),0\n\t"
                   "bis $31,$31,$31\n"
                   "scope_inner_end:\n\t"
                   "bis $31,$31,$31\n"
                   "scope_end:\n\t"
                   "lda $0,-1($31)\n"
                   "scope_except:\n\t"        /* the code is in v0 */
                   "ldq $26,0($30)\n\t"
                   "lda $30,32($30)\n\t"
                   "ret $31,($26),1\n"
                   __ASM_ALPHA_PDATA("scope_func", "__C_specific_handler", "scope_table") )

static int scope_result;
static DWORD scope_frame;
static void (*finally_action)( void *arg );

static LONG CALLBACK scope_filter( EXCEPTION_POINTERS *ptrs, DWORD frame )
{
    scope_frame = frame;
    if (ptrs->ExceptionRecord->ExceptionCode == STATUS_BREAKPOINT) ptrs->ContextRecord->Fir += 4;
    LOG( " g%lx", ptrs->ExceptionRecord->ExceptionCode & 0xff );
    return scope_result;
}

static void CALLBACK scope_finally( BOOLEAN abnormal, DWORD frame )
{
    void (*action)( void *arg ) = finally_action;

    OK( abnormal == TRUE, "finally: abnormal %d", abnormal );
    OK( frame == scope_frame, "finally: frame %lx, filter had %lx", frame, scope_frame );
    LOG( " F" );
    finally_action = NULL;
    if (action) action( NULL );
}

static void scope_fault( void *arg ) { scope_func( fault, NULL ); }

static void test_scope_handler(void)
{
    int ret;

    log[0] = 0; scope_result = 1; scope_frame = 0;
    ret = scope_func( fault, NULL );
    OK( ret == (int)0xc0000005, "result %x", ret );
    OK( !strcmp( log, " x g5 F F" ), "log '%s'", log );
    OK( scope_frame && !(scope_frame & 15), "frame %lx", scope_frame );

    /* an exception in the first __finally function: it isn't called again, the second one is */
    log[0] = 0; scope_result = 0; filter_result = 1; finally_action = fault;
    ret = seh_func( scope_fault, NULL, &outer, NULL, NULL );
    OK( ret == (int)0xc0000005, "result %x", ret );
    OK( !strcmp( log, " x g5 f5 F x g5 f5 F" ), "log '%s'", log );

    /* the filter lets the program continue behind the instruction */
    log[0] = 0; scope_result = -1;
    ret = scope_func( breakpoint, NULL );
    OK( ret == -1, "result %x", ret );
    OK( !strcmp( log, " g3 b" ), "log '%s'", log );
}

/***********************************************************************
 * registers that must survive a call
 */
extern int fp_args_kept( void *func, const void *arg0, const void *arg1, void **result );
__ASM_GLOBAL_FUNC( fp_args_kept,
                   "lda $30,-32($30)\n\t"
                   "stq $26,0($30)\n\t"
                   "stq $9,8($30)\n"
                   __ASM_ALPHA_PROLOGUE_END("fp_args_kept")
                   "bis $31,$19,$9\n\t"
                   "bis $31,$16,$27\n\t"
                   "bis $31,$17,$16\n\t"
                   "bis $31,$18,$17\n\t"
                   "lda $1,3($31)\n\t"
                   "stq $1,16($30)\n\t"
                   "ldt $f16,16($30)\n\tcvtqt $f16,$f16\n\t"
                   "addt $f16,$f16,$f17\n\taddt $f16,$f17,$f18\n\taddt $f16,$f18,$f19\n\taddt $f16,$f19,$f20\n\taddt $f16,$f20,$f21\n\t"
                   "jsr $26,($27),0\n\t"
                   "stl $0,0($9)\n\t"
                   "addt $f16,$f17,$f16\n\taddt $f16,$f18,$f16\n\taddt $f16,$f19,$f16\n\taddt $f16,$f20,$f16\n\taddt $f16,$f21,$f16\n\t"
                   "cvttq/c $f16,$f16\n\t"
                   "stt $f16,16($30)\n\t"
                   "ldq $0,16($30)\n\t"
                   "ldq $26,0($30)\n\t"
                   "ldq $9,8($30)\n\t"
                   "lda $30,32($30)\n\t"
                   "ret $31,($26),1\n"
                   __ASM_ALPHA_PDATA("fp_args_kept", "0", "0") )

/* returns the floating point control register */
extern ULONGLONG get_fpcr(void);
asm( ".text\n\t.globl get_fpcr\nget_fpcr:\n\tlda $30,-16($30)\n\t.long 0x5c0004a0\n\tstt $f0,0($30)\n\tldq $0,0($30)\n\tlda $30,16($30)\n\tret $31,($26),1\n" );

static void test_registers(void)
{
    ULONGLONG before, after;
    volatile int a = 7, b = 3, c;
    void *module, *func;
    int sum;

    sum = fp_args_kept( LoadLibraryA, "version.dll", NULL, &module );
    OK( module != NULL, "no module" );
    OK( sum == 63, "LoadLibraryA: sum %d", sum );
    sum = fp_args_kept( GetProcAddress, module, "VerQueryValueA", &func );
    OK( func != NULL && func == GetProcAddress( module, "VerQueryValueA" ), "function %p", func );
    OK( sum == 63, "GetProcAddress: sum %d", sum );

    before = get_fpcr();
    c = a / b; c += a % b;
    after = get_fpcr();
    OK( c == 3, "division: %d", c );
    OK( before == after, "an integer division changed the FPCR from %I64x to %I64x", before, after );
}

int main( int argc, char *argv[] )
{
    test_virtual_unwind();
    test_c_handler();
    test_scope_handler();
    test_registers();
    printf( "rules: %d of %d passed\n", ran - bad, ran );
    return bad != 0;
}
