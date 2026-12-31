; SPDX-License-Identifier: LGPL-2.1-or-later
; axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
;
; Disks that fail on purpose. They test the judge: none of them may reach a
; good level. FAULT chooses one:
;   1  halt     the processor stops for ever
;   2  reset    the machine starts again and again
;   3  black    runs, and shows nothing
;   4  message  a failure text of DOS and the prompt
;   5  still    a text in one colour, far below what counts as a picture
;   6  back     returns to the BIOS: "this disk cannot be started"

%if FAULT = 6
    bits 16
    cpu 186
    retf
    times 1024 - ($ - $$) db 0
%else
%include "common.inc"

main:
    call screen
%if FAULT = 1
    say 0, 0, WHITE, "axp98 test disk: this one stops"
    cli
.stop:
    hlt
    jmp short .stop
%elif FAULT = 2
    mov cx, 28
.wait:
    call picture
    loop .wait
    mov al, 0x0B                    ; SHUT0 and SHUT1 = 1: a full start
    out 0x37, al
    mov al, 0x0F
    out 0x37, al
    xor al, al
    out 0xF0, al
    jmp short $
%elif FAULT = 3
.loop:
    call picture
    jmp short .loop
%elif FAULT = 4
    say 0, 0, WHITE, "A>GAME"
    say 1, 0, WHITE, "Bad command or file name"
    say 3, 0, WHITE, "A>"
.loop:
    call picture
    jmp short .loop
%elif FAULT = 5
    say 0, 0, WHITE, "Example Translation Ver 1.00"
.loop:
    call picture
    jmp short .loop
%endif
%include "end.inc"
%endif
