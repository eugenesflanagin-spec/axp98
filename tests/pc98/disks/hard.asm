; SPDX-License-Identifier: LGPL-2.1-or-later
; axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
;
; Starts from a hard disk. Shows the size of the disk as the BIOS tells it and
; reads a sector that lies elsewhere when the BIOS counts heads or sectors in
; another way than the image. The key 1 adds one to a number on the disk.
;
; build.py puts in cylinder 0, the last head, the last sector:
;   0   "axp98 hard disk", 0
;   16  the number, a word

%include "common.inc"

main:
    call screen
    say 0, 0, WHITE, "axp98 test disk: hard disk"
    say 2, 0, WHITE, "Bytes in a sector:"
    say 3, 0, WHITE, "Cylinder value:"       ; NP2kai: how many, Neetan: the last
    say 4, 0, WHITE, "Heads:"
    say 5, 0, WHITE, "Sectors in a track:"
    say 7, 0, WHITE, "Sector with the mark:"
    say 8, 0, WHITE, "Number:"
    say 24, 0, WHITE, "1: add one to the number on the disk"
    mov al, [boot_device]
    or al, 0x80
    mov [unit], al
    mov ah, 0x84
    int 0x1B
    jnc .known
    say 2, 22, RED, "no answer"
    jmp .loop
.known:
    mov [bytes], bx
    mov [cylinders], cx
    mov [heads], dh
    mov [sectors], dl
    mov ax, bx
    mov di, at(2, 22)
    mov bl, WHITE
    call decimal
    mov ax, [cylinders]
    mov di, at(3, 22)
    call decimal
    mov al, [heads]
    xor ah, ah
    mov di, at(4, 22)
    call decimal
    mov al, [sectors]
    xor ah, ah
    mov di, at(5, 22)
    call decimal
    call show
.loop:
    call wait_key
    cmp al, '1'
    jne .loop
    mov ah, 0x06
    call transfer
    jc .failed
    inc word [buffer + 16]
    mov ah, 0x05
    call transfer
    jc .failed
    mov word [buffer + 16], 0
    call show
    jmp short .loop
.failed:
    push ax
    say 9, 0, RED, "The disk refused, answer"
    pop ax
    mov al, ah
    add di, 2
    call hex8
    jmp short .loop

; Read the sector and show what is in it.
show:
    mov ah, 0x06
    call transfer
    jc .wrong
    mov si, buffer
    mov di, mark
    push ds
    pop es
    mov cx, 16
    repe cmpsb
    jne .wrong
    say 7, 22, GREEN, "right"
    mov ax, [buffer + 16]
    mov di, at(8, 22)
    mov bl, WHITE
    jmp decimal
.wrong:
    say 7, 22, RED, "wrong"
    ret

; AH = 06h read or 05h write: cylinder 0, last head, last sector.
transfer:
    mov al, [unit]
    mov bx, [bytes]
    xor cx, cx
    mov dh, [heads]
    dec dh
    mov dl, [sectors]
    dec dl
    push cs
    pop es
    mov bp, buffer
    int 0x1B
    ret

mark        db "axp98 hard disk", 0
unit        db 0
bytes       dw 0
cylinders   dw 0
heads       db 0
sectors     db 0

%include "end.inc"

buffer  equ SIZE
