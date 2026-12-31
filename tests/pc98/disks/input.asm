; SPDX-License-Identifier: LGPL-2.1-or-later
; axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
;
; Shows everything that a person can do: characters through the BIOS, also
; Japanese ones in Shift-JIS, the keys that are held, both joysticks and the
; mouse. The mouse and joystick 1 move a mark over the lower half.

%include "common.inc"

main:
    call screen
    say 0, 0, WHITE, "axp98 test disk: input"
    say 2, 0, WHITE, "Characters:"
    say 5, 0, WHITE, "Last key:"
    say 6, 0, WHITE, "Keys held:"
    say 7, 0, WHITE, "Shift state:"
    say 8, 0, WHITE, "Joystick 1:           Joystick 2:"
    say 9, 0, WHITE, "Mouse x:              y:              buttons:"
    call start_mouse
    call start_pads
.loop:
    call picture
    call keys
    call held
    call pads
    call mouse
    call mark
    jmp short .loop

; ------------------------------------------------------------- characters
keys:
    mov ah, 0x01
    int 0x18
    or bh, bh
    jnz .some
    ret
.some:
    call wait_key
    push ax
    mov di, at(5, 14)
    mov bl, WHITE
    call hex16
    pop ax
    or al, al
    jz keys
    call character
    jmp short keys

character:
    mov ah, [lead]
    or ah, ah
    jnz .second
    mov ah, al                      ; 81h-9Fh and E0h-FCh begin a kanji
    xor ah, 0x20
    sub ah, 0xA1
    cmp ah, 0x3C
    jae .single
    mov [lead], al
    ret
.single:
    cmp al, 0x20
    jb .end
    mov di, [place]
    mov dx, 0xA000
    mov es, dx
    xor ah, ah
    mov [es:di], ax
    mov byte [es:di + 0x2000], CYAN
    add word [place], 2
    jmp short .turn
.second:
    mov byte [lead], 0
    call jis
    mov di, [place]
    mov dx, 0xA000
    mov es, dx
    mov bl, CYAN
    call put_jis
    add word [place], 4
.turn:
    cmp word [place], at(4, 76)
    jb .end
    mov word [place], at(3, 0)
.end:
    push cs
    pop es
    ret

; Shift-JIS in AX, first byte in AH, becomes the JIS code.
jis:
    cmp ah, 0xE0
    jb .low
    sub ah, 0x40
.low:
    sub ah, 0x81
    shl ah, 1
    add ah, 0x21
    cmp al, 0x80
    jb .before
    dec al
.before:
    sub al, 0x40
    cmp al, 94
    jb .odd
    sub al, 94
    inc ah
.odd:
    add al, 0x21
    ret

lead    db 0
place   dw at(3, 0)

; ----------------------------------------------------- keys that are held
held:
    push ds
    xor ax, ax
    mov ds, ax
    mov si, 0x052A
    mov di, at(6, 14)
    mov cx, 16
    mov bl, WHITE
.next:
    lodsb
    call hex8
    inc di
    inc di
    loop .next
    mov al, [0x053A]
    mov di, at(7, 14)
    call hex8
    pop ds
    ret

; -------------------------------------------------------------- joysticks
; They hang on the sound chip YM2203: register 0Fh chooses one of them and
; register 0Eh reads it. A line is 0 while the button is pressed.
opn_wait:
    push cx
    mov cx, 40
.next:
    in al, 0x5F
    loop .next
    pop cx
    ret

; AH = register, AL = value
opn_write:
    mov dx, 0x0188
    xchg al, ah
    out dx, al
    call opn_wait
    mov al, ah
    mov dx, 0x018A
    out dx, al
    jmp short opn_wait

start_pads:
    mov ax, 0x07BF                  ; port B is written, port A read, no tone
    jmp short opn_write

pads:
    mov al, 0x8F
    call .read
    mov [pad], al
    mov di, at(8, 12)
    call .show
    mov al, 0xCF
    call .read
    mov di, at(8, 34)
.show:
    mov si, .names
    mov cx, 6
    mov bl, WHITE
    push es
    mov dx, 0xA000
    mov es, dx
.next:
    mov dl, [si]
    inc si
    shr al, 1
    jnc .pressed
    mov dl, '.'
.pressed:
    xor dh, dh
    mov [es:di], dx
    mov [es:di + 0x2000], bl
    add di, 2
    loop .next
    pop es
    ret
.read:
    mov ah, 0x0F
    call opn_write
    mov al, 0x0E
    mov dx, 0x0188
    out dx, al
    call opn_wait
    mov dx, 0x018A
    in al, dx
    ret
.names  db "UDLRAB"

pad     db 0xFF

; ------------------------------------------------------------------ mouse
start_mouse:
    mov dx, 0x7FDF
    mov al, 0x93
    out dx, al
    mov dx, 0x7FDD
    mov al, 0x10                    ; no interrupt
    out dx, al
    ret

mouse:
    mov dx, 0x7FDD
    mov al, 0x90                    ; hold both counters, start again at 0
    call .nibble
    mov cl, al
    mov al, 0xB0
    call .nibble
    shl al, 4
    or al, cl
    cbw
    add [mouse_x], ax
    mov al, 0xD0
    call .nibble
    mov cl, al
    mov al, 0xF0
    call .nibble
    shl al, 4
    or al, cl
    cbw
    add [mouse_y], ax
    mov al, 0x10
    out dx, al
    mov bl, WHITE
    mov ax, [mouse_x]
    mov di, at(9, 9)
    call hex16
    mov ax, [mouse_y]
    mov di, at(9, 25)
    call hex16
    mov dx, 0x7FD9
    in al, dx
    mov di, at(9, 48)
    mov si, .no
    test al, 0x80
    jnz .right
    mov byte [mouse_down], 1
    mov si, .left
.right:
    push ax
    call print
    pop ax
    mov si, .no
    test al, 0x20
    jnz .show
    mov si, .right_name
.show:
    inc di
    inc di
    jmp print
.nibble:
    out dx, al
    push dx
    mov dx, 0x7FD9
    in al, dx
    pop dx
    and al, 0x0F
    ret
.no         db ".....", 0
.left       db "left ", 0
.right_name db "right", 0

mouse_x     dw 0
mouse_y     dw 0
mouse_down  db 0

; ------------------------------------------------------------------- mark
; Place = the way of the mouse in steps of 8 x 16 points, and of joystick 1.
mark:
    mov al, [pad]
    test al, 0x01
    jnz .down
    dec word [pad_y]
.down:
    test al, 0x02
    jnz .left
    inc word [pad_y]
.left:
    test al, 0x04
    jnz .right
    dec word [pad_x]
.right:
    test al, 0x08
    jnz .place
    inc word [pad_x]
.place:
    mov ax, [mouse_x]
    sar ax, 3
    add ax, [pad_x]
    mov cx, 80
    call .inside
    push dx
    mov ax, [mouse_y]
    sar ax, 4
    add ax, [pad_y]
    mov cx, 12
    call .inside
    mov ax, dx
    add ax, 12
    mov cx, 160
    mul cx
    pop dx
    add ax, dx
    add ax, dx
    mov di, ax
    cmp di, [old]
    je .end
    mov ax, 0xA000
    mov es, ax
    xchg di, [old]
    mov byte [es:di + 0x2000], WHITE
    mov di, [old]
    mov byte [es:di + 0x2000], GREEN | REVERSE
    push cs
    pop es
.end:
    ret
; DX = AX modulo CX, never below 0
.inside:
    cwd
    idiv cx
    or dx, dx
    jns .good
    add dx, cx
.good:
    ret

pad_x   dw 40
pad_y   dw 6
old     dw at(12, 0)

%include "end.inc"
