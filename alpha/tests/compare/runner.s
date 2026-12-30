; axp98 - runs a table of test cases under qemu-alpha
; axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
;
; Each case starts with every register loaded from its input block and ends in a signal: CALL_PAL bpt at the
; normal end, or a fault. The signal handler sees all registers in the signal frame, so no register is lost.
; Constants N_CASES, STATE_IN, STATE_OUT, IN_SIZE, OUT_SIZE, MEM, MEM_SIZE come from engines.py.
; Linux/Alpha ABI: signal frame = struct sigcontext of asm/sigcontext.h; its address is in a2.
SYS_exit = 1
SYS_write = 4
SYS_sigaltstack = 235
SYS_rt_sigaction = 352
SYS_setitimer = 362
SC_PC = 16
SC_REGS = 32
SC_FPREGS = 296
SC_FPCR = 552
        .text
start:  la a0, altstack
        clr a1
        li v0, SYS_sigaltstack
        callsys
        la s0, signals
nextsig:
        ldl a0, 0(s0)
        beq a0, setup
        la a1, action
        clr a2
        li a3, 8
        clr a4
        li v0, SYS_rt_sigaction
        callsys
        lda s0, 4(s0)
        br nextsig
setup:  clr s0                          ; case number
        br run

; a0 = signal number, a2 = sigcontext
handler:
        la s1, current
        ldq s0, 0(s1)
        li t0, OUT_SIZE
        mulq s0, t0, t0
        li t1, STATE_OUT
        addq t0, t1, t1                 ; output block
        lda t2, SC_REGS(a2)
        li t3, 31
        mov t1, t4
regs:   ldq t5, 0(t2)
        stq t5, 0(t4)
        ldq t5, SC_FPREGS - SC_REGS(t2)
        stq t5, 256(t4)
        lda t2, 8(t2)
        lda t4, 8(t4)
        subq t3, #1, t3
        bne t3, regs
        ldq t5, SC_FPCR(a2)
        stq t5, 248(t1)
        stq a0, 512(t1)
        ldq t5, SC_PC(a2)
        stq t5, 520(t1)
        lda s0, 1(s0)

run:    li t0, N_CASES
        cmpult s0, t0, t0
        beq t0, finish
        la s1, current
        stq s0, 0(s1)
        mov 1, a0                       ; ITIMER_VIRTUAL, 40 ms of processor time for each case
        la a1, limit
        clr a2
        li v0, SYS_setitimer
        callsys
        li t0, IN_SIZE
        mulq s0, t0, t0
        li t1, STATE_IN
        addq t0, t1, sp
FREG_LOADS
        ldt f0, 0x100(sp)
        ldq r0, 0(sp)
IREG_LOADS
        ldq sp, 504(sp)                 ; the case's stub, which loads sp itself
        jmp zero, (sp)

finish: li s0, STATE_OUT
        li s1, N_CASES * OUT_SIZE
        bsr writeall
        li s0, MEM
        li s1, N_CASES * MEM_SIZE
        bsr writeall
        clr a0
        li v0, SYS_exit
        callsys
writeall:
        li a0, 1
        mov s0, a1
        mov s1, a2
        li v0, SYS_write
        callsys
        bne a3, failed
        addq s0, v0, s0
        subq s1, v0, s1
        bgt s1, writeall
        ret
failed: li a0, 3
        li v0, SYS_exit
        callsys

        .data
current:
        .quad 0
signals:
        .long 4, 5, 8, 10, 11, 26, 0    ; ILL TRAP FPE BUS SEGV VTALRM
        .align 3
action: .quad handler
        .quad 1 + 8                     ; SA_ONSTACK, SA_NODEFER
        .quad 0
limit:  .quad 0, 0, 0, 40000
altstack:
        .quad stack
        .quad 0
        .quad 0x8000
        .align 4
stack:  .space 0x8000
