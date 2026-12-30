; axp98 test program: finds its text only through addresses that must be relocated
; axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
        .import "KERNEL32.dll", GetStdHandle
        .import "KERNEL32.dll", WriteFile
        .import "KERNEL32.dll", ExitProcess
        .text
; a0 = text, a1 = length
        .proc print
        lda sp, -48(sp)
        stq ra, 0(sp)
        stq s0, 8(sp)
        stq s1, 16(sp)
        .prologue
        mov a0, s0
        mov a1, s1
        li a0, -11
        ldah at, hi(__imp_GetStdHandle)(zero)
        ldl at, lo(__imp_GetStdHandle)(at)
        jsr ra, (at)
        mov v0, a0
        mov s0, a1
        mov s1, a2
        lda a3, 24(sp)
        clr a4
        ldah at, hi(__imp_WriteFile)(zero)
        ldl at, lo(__imp_WriteFile)(at)
        jsr ra, (at)
        ldq ra, 0(sp)
        ldq s0, 8(sp)
        ldq s1, 16(sp)
        lda sp, 48(sp)
        ret
        .endp

        .proc start
        lda sp, -32(sp)
        stq ra, 0(sp)
        stq s2, 8(sp)
        .prologue
        la s2, table                    ; HIGHADJ and LOW
loop:   ldl t12, 0(s2)                  ; HIGHLOW: a function pointer
        beq t12, done
        ldl a0, 4(s2)                   ; HIGHLOW: a pointer to text
        ldl a1, 8(s2)
        jsr ra, (t12)
        lda s2, 12(s2)
        br loop
done:   clr a0
        ldah at, hi(__imp_ExitProcess)(zero)
        ldl at, lo(__imp_ExitProcess)(at)
        jsr ra, (at)
        call_pal bpt
        .endp
        .data
        .space 0x9000                   ; the low half of the table address is negative, so hi() is adjusted
table:  .long print, first, first_end - first
        .long print, second, second_end - second
        .long 0
        .rdata
first:  .ascii "Relocated line 1\r\n"
first_end:
second: .ascii "Relocated line 2\r\n"
second_end:
