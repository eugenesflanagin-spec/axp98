; axp98 - stand-ins for the few Windows functions the test programs use, for running them under qemu-alpha.
; axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
; Linux system calls: number in v0, arguments in a0-a5; a3 is not zero after an error.
SYS_exit = 1
SYS_write = 4
        .text
start:  la t12, program_entry           ; address filled in by build.py
        ldl t12, 0(t12)
        lda sp, -64(sp)
        jsr ra, (t12)
        call_pal bpt

GetStdHandle:
        subl zero, a0, v0               ; -11 gives 11
        subl v0, #10, v0                ; 1
        ret

WriteFile:
        mov a3, t9
        li v0, SYS_write
        callsys
        cmpeq a3, #0, t0
        stl v0, 0(t9)
        mov t0, v0
        ret

ExitProcess:
        li v0, SYS_exit
        callsys
        call_pal bpt

; void qsort(int *base, size_t count, size_t size, compare): insertion sort, 4-byte elements only
qsort:  lda sp, -48(sp)
        stq ra, 0(sp)
        stq s0, 8(sp)
        stq s1, 16(sp)
        stq s2, 24(sp)
        stq s3, 32(sp)
        stq s4, 40(sp)
        mov a0, s0                      ; base
        s4addq a1, a0, s1               ; end
        mov a3, s2
        lda s3, 4(s0)                   ; next element to insert
outer:  cmpult s3, s1, t0
        beq t0, sorted
        mov s3, s4
inner:  cmpule s4, s0, t0
        bne t0, placed
        lda a0, -4(s4)
        mov s4, a1
        mov s2, t12
        jsr ra, (t12)
        ble v0, placed
        ldl t0, -4(s4)
        ldl t1, 0(s4)
        stl t1, -4(s4)
        stl t0, 0(s4)
        lda s4, -4(s4)
        br inner
placed: lda s3, 4(s3)
        br outer
sorted: ldq ra, 0(sp)
        ldq s0, 8(sp)
        ldq s1, 16(sp)
        ldq s2, 24(sp)
        ldq s3, 32(sp)
        ldq s4, 40(sp)
        lda sp, 48(sp)
        ret
        .data
program_entry:
        .long 0
