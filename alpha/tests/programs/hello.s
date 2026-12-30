; axp98 test program: one line through WriteFile
; axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
        .import "KERNEL32.dll", GetStdHandle
        .import "KERNEL32.dll", WriteFile
        .import "KERNEL32.dll", ExitProcess
        .text
        .proc start
        lda sp, -32(sp)
        stq ra, 0(sp)
        .prologue
        li a0, -11                      ; STD_OUTPUT_HANDLE
        ldah at, hi(__imp_GetStdHandle)(zero)
        ldl at, lo(__imp_GetStdHandle)(at)
        jsr ra, (at)
        mov v0, a0
        la a1, message
        li a2, message_end - message
        lda a3, 16(sp)                  ; bytes written
        clr a4
        ldah at, hi(__imp_WriteFile)(zero)
        ldl at, lo(__imp_WriteFile)(at)
        jsr ra, (at)
        ldl t0, 16(sp)                  ; exit code 0 when the call worked and wrote every byte
        subq t0, #message_end - message, t0
        cmpeq v0, #0, t1
        bis t0, t1, a0
        ldah at, hi(__imp_ExitProcess)(zero)
        ldl at, lo(__imp_ExitProcess)(at)
        jsr ra, (at)
        call_pal bpt
        .endp
        .rdata
message:
        .ascii "Hello from Alpha\r\n"
message_end:
