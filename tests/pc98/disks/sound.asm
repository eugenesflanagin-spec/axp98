; SPDX-License-Identifier: LGPL-2.1-or-later
; axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
;
; Tones of 440 Hz, and a count of the pictures for measuring their rate.
;   1  FM channel 1 of the YM2203 or YM2608 at 188h
;   2  square wave (SSG) channel 1 of the same chip
;   3  the beeper of the computer
;   0  silence
; It starts with the FM tone after 100 pictures, so a test needs no key.

%include "common.inc"

main:
    call screen
    say 0, 0, WHITE, "axp98 test disk: sound"
    say 2, 0, WHITE, "Pictures:"
    say 3, 0, WHITE, "Tone:"
    say 24, 0, WHITE, "1: FM   2: square wave   3: beeper   0: silence"
    call silence
.loop:
    call picture
    inc word [count]
    mov ax, [count]
    mov di, at(2, 12)
    mov bl, WHITE
    call decimal
    cmp word [count], 100
    jne .key
    call fm
.key:
    mov ah, 0x01
    int 0x18
    or bh, bh
    jz .loop
    call wait_key
    cmp al, '0'
    jb .loop
    cmp al, '3'
    ja .loop
    push ax
    call silence
    pop ax
    cmp al, '1'
    jne .not_fm
    call fm
.not_fm:
    cmp al, '2'
    jne .not_square
    call square
.not_square:
    cmp al, '3'
    jne .loop
    call beeper
    jmp short .loop

count   dw 0

opn_wait:
    push ax
    push cx
    mov cx, 40
.next:
    in al, 0x5F
    loop .next
    pop cx
    pop ax
    ret

; SI = pairs of register and value, FFh at the end
opn_list:
    mov dx, 0x0188
.next:
    lodsb
    cmp al, 0xFF
    je .end
    out dx, al
    call opn_wait
    lodsb
    add dx, 2
    out dx, al
    call opn_wait
    sub dx, 2
    jmp short .next
.end:
    ret

silence:
    mov si, .registers
    call opn_list
    mov ah, 0x18                    ; buzzer off
    int 0x18
    say 3, 12, WHITE, "none       "
    ret
.registers:
    db 0x28, 0x00, 0x28, 0x01, 0x28, 0x02
    db 0x07, 0xBF, 0x08, 0x00, 0xFF

; One sine: algorithm 7, only the fourth operator is heard.
; Number = 440 * 2^20 * 72 / 3,993,600 / 2^3 = 1040 in block 4.
fm:
    push ax
    mov si, .registers
    call opn_list
    say 3, 12, GREEN, "FM         "
    pop ax
    ret
.registers:
    db 0x27, 0x00
    db 0x30, 0x01, 0x34, 0x01, 0x38, 0x01, 0x3C, 0x01
    db 0x40, 0x7F, 0x44, 0x7F, 0x48, 0x7F, 0x4C, 0x08
    db 0x50, 0x1F, 0x54, 0x1F, 0x58, 0x1F, 0x5C, 0x1F
    db 0x60, 0x00, 0x64, 0x00, 0x68, 0x00, 0x6C, 0x00
    db 0x70, 0x00, 0x74, 0x00, 0x78, 0x00, 0x7C, 0x00
    db 0x80, 0x0F, 0x84, 0x0F, 0x88, 0x0F, 0x8C, 0x0F
    db 0xB0, 0x07, 0xB4, 0xC0       ; B4h only counts on a YM2608: both sides
    db 0xA4, 0x20 | (1040 >> 8), 0xA0, 1040 & 0xFF
    db 0x28, 0xF0, 0xFF

; Period = 1,996,800 / (16 * 440) = 284, which gives 439.4 Hz.
square:
    push ax
    mov si, .registers
    call opn_list
    say 3, 12, GREEN, "square wave"
    pop ax
    ret
.registers:
    db 0x00, 284 & 0xFF, 0x01, 284 >> 8
    db 0x08, 0x0C, 0x07, 0xBE, 0xFF

; The divisor depends on the clock family, bit 7 of 0501h.
beeper:
    push ds
    xor ax, ax
    mov ds, ax
    mov bx, 5585                    ; 2,457,600 / 440
    test byte [0x0501], 0x80
    jz .set
    mov bx, 4538                    ; 1,996,800 / 440
.set:
    pop ds
    mov al, 0x76
    out 0x77, al
    mov al, bl
    out 0x73, al
    mov al, bh
    out 0x73, al
    mov ah, 0x17
    int 0x18
    say 3, 12, GREEN, "beeper     "
    ret

%include "end.inc"
