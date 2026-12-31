; SPDX-License-Identifier: LGPL-2.1-or-later
; axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
;
; Reads a label from both floppy drives, again and again, and lists every
; change: which disk is in, "not ready", the next disk. The keys 1 and 2 add
; one to the number on the disk in that drive, write it, and read it back.
;
; build.py puts on cylinder 1, head 0, sector 1:
;   0   "axp98 disk "      12 bytes with a 0
;   12  the name, 1 letter, 0
;   16  the number, a word

%include "common.inc"

main:
    call screen
    say 0, 0, WHITE, "axp98 test disk: drives"
    say 2, 0, WHITE, "Drive 1"
    say 3, 0, WHITE, "Drive 2"
    say 2, 40, WHITE, "number"
    say 3, 40, WHITE, "number"
    say 5, 0, WHITE, "What happened, by picture:"
    say 24, 0, WHITE, "1 or 2: add one to the number on that disk"
.loop:
    xor bx, bx
    call look
    mov bx, 1
    call look
    mov cx, 8
.wait:
    call picture
    inc word [time]
    mov ah, 0x01                    ; is there a key?
    push bx
    int 0x18
    or bh, bh
    pop bx
    jz .none
    call wait_key
    sub al, '1'
    cmp al, 1
    ja .none
    xor bh, bh
    mov bl, al
    call add_one
.none:
    loop .wait
    jmp short .loop

; Read the label of drive BX and tell when it is not what it was.
look:
    push bx
    mov ah, 0x56
    call transfer
    pop bx
    jnc .read
    mov al, '-'                     ; no disk
    jmp short .compare
.read:
    mov al, '?'                     ; a disk that is not one of ours
    cmp word [buffer], 'ax'
    jne .compare
    cmp word [buffer + 2], 'p9'
    jne .compare
    mov al, [buffer + 12]
.compare:
    cmp al, [now + bx]
    je .number
    mov [now + bx], al
    call state
    call event
.number:
    cmp byte [now + bx], '-'
    je .end
    mov ax, [buffer + 16]
    call number
.end:
    ret

; The number AX of drive BX, on the screen.
number:
    push bx
    mov di, at(2, 47)
    or bx, bx
    jz .show
    mov di, at(3, 47)
.show:
    mov bl, WHITE
    call decimal
    pop bx
    ret

; The state of drive BX in its line.
state:
    push bx
    mov di, at(2, 8)
    or bx, bx
    jz .show
    mov di, at(3, 8)
.show:
    call name_of
    pop bx
    ret

; What is in the drive, by AL, at DI.
name_of:
    push ax
    mov si, .no
    mov bl, RED
    cmp al, '-'
    je .put
    mov si, .foreign
    mov bl, YELLOW
    cmp al, '?'
    je .put
    mov [.ours + 11], al
    mov si, .ours
    mov bl, GREEN
.put:
    call print
    pop ax
    ret
.no      db "not ready   ", 0
.foreign db "another disk", 0
.ours    db "axp98 disk x", 0

; One more line in the list: time, drive, state AL. The list has 18 lines.
event:
    push bx
    push ax
    mov di, [line]
    cmp di, at(24, 0)
    jae .full
    add word [line], 160
    push di
    push bx
    mov bl, WHITE
    mov ax, [time]
    call decimal
    pop bx
    mov al, bl
    add al, '1'
    mov [.drive + 6], al
    mov si, .drive
    pop di
    add di, 14
    mov bl, WHITE
    call print
    pop ax
    add di, 4
    call name_of
    pop bx
    ret
.full:
    pop ax
    pop bx
    ret
.drive  db "drive 1", 0

; Add one to the number on the disk in drive BX and read it back.
add_one:
    pusha
    push bx
    mov ah, 0x56
    call transfer
    pop bx
    jc .failed
    inc word [buffer + 16]
    push word [buffer + 16]
    push bx
    mov ah, 0x55
    call transfer
    pop bx
    pop dx
    jc .failed
    mov word [buffer + 16], 0
    push dx
    push bx
    mov ah, 0x56
    call transfer
    pop bx
    pop dx
    jc .failed
    cmp dx, [buffer + 16]
    jne .failed
    mov ax, dx
    call number
    say 23, 0, GREEN, "written and read back   "
    popa
    ret
.failed:
    mov [.code], ah
    say 23, 0, RED, "writing failed, answer "
    mov al, [.code]
    call hex8
    popa
    ret
.code   db 0

; AH = 56h read or 55h write: cylinder 1, head 0, sector 1 of drive BX.
transfer:
    mov al, 0x90
    or al, bl
    push es
    push cs
    pop es
    mov bx, 1024
    mov cx, 0x0301
    mov dx, 0x0001
    mov bp, buffer
    int 0x1B
    pop es
    ret

time    dw 0
line    dw at(6, 0)
now     db 0, 0

%include "end.inc"

buffer  equ SIZE                    ; behind the program
