; axp98 - guest code for host_tests.c
; axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
; HOST is the start of the stop range: a jump there is a call to the host. Constants come from make_code.py.
        .text
; a0 = address, a1 = count: add 1 to the quadword 'count' times
add_quad:
        ldq_l t0, 0(a0)
        addq t0, #1, t0
        stq_c t0, 0(a0)
        beq t0, retry_quad
        subq a1, #1, a1
        bne a1, add_quad
        ret
retry_quad:
        br add_quad

add_long:
        ldl_l t0, 0(a0)
        addl t0, #1, t0
        stl_c t0, 0(a0)
        beq t0, retry_long
        subq a1, #1, a1
        bne a1, add_long
        ret
retry_long:
        br add_long

; add 1 to byte a0 'a1' times without BWX, as compilers do for shared bytes
add_byte:
        bic a0, #7, t3
        ldq_l t0, 0(t3)
        extbl t0, a0, t1
        addq t1, #1, t1
        insbl t1, a0, t1
        mskbl t0, a0, t0
        bis t0, t1, t0
        stq_c t0, 0(t3)
        beq t0, retry_byte
        subq a1, #1, a1
        bne a1, add_byte
        ret
retry_byte:
        br add_byte

; spin lock at a0, plain counter at a1, count a2
with_lock:
        ldl_l t0, 0(a0)
        bne t0, with_lock_wait
        mov 1, t0
        stl_c t0, 0(a0)
        beq t0, with_lock_wait
        mb
        ldq t1, 0(a1)
        addq t1, #1, t1
        stq t1, 0(a1)
        mb
        stl zero, 0(a0)
        subq a2, #1, a2
        bne a2, with_lock
        ret
with_lock_wait:
        br with_lock

; Store then load with MB between: a0 = own flag, a1 = other flag, a2 = value to store; returns what it saw
store_load:
        stq a2, 0(a0)
        mb
        ldq v0, 0(a1)
        ret

; f(n) = n < 2 ? n : f(n-1) + f(n-2), with every inner call made through the host
fib:    lda sp, -32(sp)
        stq ra, 0(sp)
        stq s0, 8(sp)
        stq s1, 16(sp)
        mov a0, s0
        cmplt a0, #2, t0
        mov a0, v0
        bne t0, fib_done
        subq s0, #1, a0
        li t12, HOST
        jsr ra, (t12)
        mov v0, s1
        subq s0, #2, a0
        li t12, HOST
        jsr ra, (t12)
        addq v0, s1, v0
fib_done:
        ldq ra, 0(sp)
        ldq s0, 8(sp)
        ldq s1, 16(sp)
        lda sp, 32(sp)
        ret

; a host call between LDQ_L and STQ_C must break the reservation. Returns the STQ_C result.
lock_over_call:
        mov ra, s0
        ldq_l t0, 0(a0)
        li t12, HOST + 8
        jsr ra, (t12)
        mov 1, v0
        stq_c v0, 0(a0)
        mov s0, ra
        ret

; sum of a1 quadwords at a0
sum:    clr v0
sum_loop:
        ldq t0, 0(a0)
        addq v0, t0, v0
        lda a0, 8(a0)
        subq a1, #1, a1
sum_branch:
        bne a1, sum_loop
        ret

teb:    mov 7, v0
        rdteb
        ret
pal:    nop
        call_pal 0xAA
        mov 5, v0
        ret
illegal:
        nop
        .insn 0x04000000
        nop
trap:   nop
        addq/v a0, a0, v0
        nop
patched:
        mov 1, v0
        imb
        ret
endless:
        addq v0, #1, v0
        br endless

; one LDx_L at a0 and one STx_C at a1 (value t1), run in two pieces by the host
pair_qq:
        ldq_l t0, 0(a0)
        stq_c t1, 0(a1)
        ret
pair_ll:
        ldl_l t0, 0(a0)
        stl_c t1, 0(a1)
        ret
pair_ql:
        ldq_l t0, 0(a0)
        stl_c t1, 0(a1)
        ret
misaligned:
        ldwu t0, 0(a0)
        ldl t0, 0(a0)
        ldq t0, 0(a0)
        stw t0, 0(a0)
        stl t0, 0(a0)
        stq t0, 0(a0)
        lds f1, 0(a0)
        ldt f1, 0(a0)
        sts f1, 0(a0)
        stt f1, 0(a0)
        ldl_l t0, 0(a0)
        ldq_l t0, 0(a0)
        stl_c t0, 0(a0)
        stq_c t0, 0(a0)
misaligned_end:
        ldbu t0, 0(a0)
        ldq_u t0, 0(a0)
        stb t0, 0(a0)
        stq_u t0, 0(a0)
        ldl zero, 0(a0)
        ret
fp_trap:
        adds/su f1, f2, f3
        addq/v a0, a0, v0
        ret
