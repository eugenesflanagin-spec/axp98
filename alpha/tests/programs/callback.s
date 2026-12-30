; axp98 test program: sorts numbers with qsort from msvcrt, which calls back into Alpha code
; axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
        .import "MSVCRT.dll", qsort
        .import "KERNEL32.dll", GetStdHandle
        .import "KERNEL32.dll", WriteFile
        .import "KERNEL32.dll", ExitProcess
        .text
; int compare(const int *a, const int *b)
        .proc compare
        lda sp, -16(sp)
        stq ra, 0(sp)
        .prologue
        ldah t2, hi(calls)(zero)        ; count the calls
        ldl t3, lo(calls)(t2)
        addl t3, #1, t3
        stl t3, lo(calls)(t2)
        ldl t0, 0(a0)
        ldl t1, 0(a1)
        cmplt t1, t0, v0
        cmplt t0, t1, t0
        subl v0, t0, v0
        li a0, 0x1111                   ; destroy what a callback may destroy
        li a1, 0x2222
        li t12, 0x3333
        ldq ra, 0(sp)
        lda sp, 16(sp)
        ret
        .endp

        .proc start
        lda sp, -32(sp)
        stq ra, 0(sp)
        .prologue
        la a0, numbers
        li a1, 9
        li a2, 4
        la a3, compare
        ldah at, hi(__imp_qsort)(zero)
        ldl at, lo(__imp_qsort)(at)
        jsr ra, (at)
        la t0, numbers                  ; one digit for each number
        la t1, digits
        li t2, 9
digit:  ldl t3, 0(t0)
        lda t3, '5'(t3)                 ; the numbers are -4 to 4
        ldq_u t4, 0(t1)                 ; store a byte without BWX
        insbl t3, t1, t3
        mskbl t4, t1, t4
        bis t3, t4, t4
        stq_u t4, 0(t1)
        lda t0, 4(t0)
        lda t1, 1(t1)
        subl t2, #1, t2
        bgt t2, digit
        li a0, -11
        ldah at, hi(__imp_GetStdHandle)(zero)
        ldl at, lo(__imp_GetStdHandle)(at)
        jsr ra, (at)
        mov v0, a0
        la a1, message
        li a2, message_end - message
        lda a3, 16(sp)
        clr a4
        ldah at, hi(__imp_WriteFile)(zero)
        ldl at, lo(__imp_WriteFile)(at)
        jsr ra, (at)
        ldah t0, hi(calls)(zero)        ; sorting nine numbers takes at least eight comparisons
        ldl t0, lo(calls)(t0)
        cmplt t0, #8, a0
        ldah at, hi(__imp_ExitProcess)(zero)
        ldl at, lo(__imp_ExitProcess)(at)
        jsr ra, (at)
        call_pal bpt
        .endp
        .data
numbers:
        .long 3, -1, 4, -4, 0, 2, -3, 1, -2
calls:  .long 0
message:
        .ascii "Sorted: "
digits: .ascii "?????????\r\n"
message_end:
