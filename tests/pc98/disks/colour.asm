; SPDX-License-Identifier: LGPL-2.1-or-later
; axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
;
; Four pictures of the graphics hardware. A key leads to the next one.
;   1  16 colours: bars, written to the four planes
;   2  GRCG: tiles written with TDW, a wedge changed with RMW
;   3  8 colours, 640 x 200
;   4  EGC: colours and a copy of a block
; On a machine without EGC the fourth picture says so.

%include "common.inc"

main:
.again:
    call sixteen
    call bars
    say 0, 0, WHITE, "axp98 test disk: colour 1, 16 colours"
    call wait_key

    call sixteen
    call grcg
    say 0, 0, WHITE, "axp98 test disk: colour 2, GRCG"
    call wait_key

    call eight
    say 0, 0, WHITE, "axp98 test disk: colour 3, 8 colours, 640 x 200"
    call wait_key

    call sixteen
    call egc
    say 0, 0, WHITE, "axp98 test disk: colour 4, EGC"
    call wait_key
    jmp .again

; 640 x 400 with 16 colours, empty.
sixteen:
    call screen
    mov al, 0x01
    out 0x6A, al
    xor al, al
    out 0xA4, al                    ; show and use the first page
    out 0xA6, al
    mov ah, 0x42
    mov ch, 0xC0
    int 0x18
    mov si, palette
    xor cl, cl
.colour:
    mov al, cl
    out 0xA8, al
    lodsw                           ; 0GRB, four bits each
    push ax
    mov al, ah
    out 0xAA, al
    pop ax
    push ax
    shr al, 4
    out 0xAC, al
    pop ax
    and al, 0x0F
    out 0xAE, al
    inc cl
    cmp cl, 16
    jb .colour
    call clear
    mov ah, 0x40
    int 0x18
    ret

palette dw 0x000, 0x00F, 0x0F0, 0x0FF, 0xF00, 0xF0F, 0xFF0, 0xFFF
        dw 0x777, 0x007, 0x070, 0x077, 0x700, 0x707, 0x770, 0xAAA

planes  dw 0xA800, 0xB000, 0xB800, 0xE000

clear:
    mov si, planes
    mov bx, 4
.plane:
    lodsw
    mov es, ax
    xor di, di
    xor ax, ax
    mov cx, 0x4000
    rep stosw
    dec bx
    jnz .plane
    ret

; Sixteen bars, 40 points wide, from line 32 on.
bars:
    mov si, planes
    mov bl, 1                       ; the bit of this plane in a colour
.plane:
    lodsw
    mov es, ax
    mov di, 32 * 80
    mov dx, 368
.line:
    xor bh, bh                      ; the colour
.bar:
    mov al, bh
    and al, bl
    jz .store
    mov al, 0xFF
.store:
    mov cx, 5
    rep stosb
    inc bh
    cmp bh, 16
    jb .bar
    dec dx
    jnz .line
    shl bl, 1
    cmp bl, 16
    jb .plane
    ret

; AH = value for 7Ch. The BIOS keeps a copy at 0495h.
grcg_mode:
    push ds
    push ax
    xor ax, ax
    mov ds, ax
    pop ax
    mov [0x0495], ah
    mov al, ah
    cli
    out 0x7C, al
    sti
    pop ds
    ret

; SI = four tiles
tiles:
    mov cx, 4
.next:
    lodsb
    out 0x7E, al
    loop .next
    ret

grcg:
    mov ah, 0x80                    ; TDW on all planes
    call grcg_mode
    mov ax, 0xA800
    mov es, ax
    mov si, .tiles
    mov di, 32 * 80
    mov bx, 6
.field:
    call tiles
    push si
    mov cx, 40 * 50
    rep stosw                       ; the number written makes no difference
    pop si
    dec bx
    jnz .field

    mov ah, 0xC0                    ; RMW: only points that are 1 change
    call grcg_mode
    mov si, .white
    call tiles
    mov di, 32 * 80 + 20
    mov dx, 300
    mov bx, 1
.wedge:
    push di
    mov cx, bx
    shr cx, 3
    mov al, 0xFF
    rep stosb
    mov cl, bl
    and cl, 7
    mov ax, 0xFF00
    shr ax, cl
    stosb
    pop di
    add di, 80
    inc bx
    dec dx
    jnz .wedge

    mov ah, 0xCD                    ; RMW on the second plane alone
    call grcg_mode
    mov si, .white
    call tiles
    mov di, 100 * 80 + 60
    mov dx, 160
.stripes:
    mov cx, 16
    mov al, 0x3C
    rep stosb
    add di, 80 - 16
    dec dx
    jnz .stripes
    xor ah, ah
    jmp grcg_mode

.tiles  db 0xFF, 0x00, 0x00, 0x00
        db 0x00, 0xFF, 0x00, 0x00
        db 0xAA, 0xAA, 0x55, 0x00
        db 0x0F, 0xF0, 0x00, 0xFF
        db 0xCC, 0x33, 0xCC, 0x33
        db 0x00, 0x00, 0xFF, 0x00
.white  db 0xFF, 0xFF, 0xFF, 0xFF

; 640 x 200 with 8 colours: eight bars across, then eight bars down.
eight:
    call screen
    xor al, al
    out 0x6A, al
    mov ah, 0x42
    mov ch, 0x80                    ; the first 16,000 bytes of a plane
    int 0x18
    mov al, 0x37                    ; colours 3 and 7, 1 and 5, 2 and 6, 0 and 4
    out 0xA8, al
    mov al, 0x15
    out 0xAA, al
    mov al, 0x26
    out 0xAC, al
    mov al, 0x04
    out 0xAE, al
    call clear
    mov si, planes
    mov bl, 1
.plane:
    lodsw
    mov es, ax
    mov di, 16 * 80
    xor bh, bh
.across:
    mov al, bh
    and al, bl
    jz .fill
    mov al, 0xFF
.fill:
    mov cx, 80 * 12
    rep stosb
    inc bh
    cmp bh, 8
    jb .across
    mov dx, 80
.line:
    xor bh, bh
.down:
    mov al, bh
    and al, bl
    jz .store
    mov al, 0xFF
.store:
    mov cx, 10
    rep stosb
    inc bh
    cmp bh, 8
    jb .down
    dec dx
    jnz .line
    shl bl, 1
    cmp bl, 8
    jb .plane
    mov ah, 0x40
    int 0x18
    ret

%macro egc_set 2
    mov dx, %1
    mov ax, %2
    out dx, ax
%endmacro

egc:
    push ds
    xor ax, ax
    mov ds, ax
    mov al, [0x054D]
    pop ds
    test al, 0x40
    jnz .there
    say 12, 0, YELLOW, "This machine has no EGC."
    ret
.there:
    mov ah, 0x80
    call grcg_mode
    mov al, 0x07
    out 0x6A, al
    mov al, 0x05
    out 0x6A, al
    mov al, 0x06
    out 0x6A, al
    egc_set 0x04A0, 0xFFF0          ; all planes
    egc_set 0x04A8, 0xFFFF          ; all points
    egc_set 0x04AC, 0x0000          ; upwards, no shift
    egc_set 0x04AE, 0x000F          ; 16 points
    egc_set 0x04A4, 0x1000          ; write the pattern
    egc_set 0x04A2, 0x40FF          ; the pattern is the foreground colour
    mov ax, 0xA800
    mov es, ax
    xor bx, bx                      ; sixteen fields of 80 x 80 points
.field:
    mov dx, 0x04A6
    mov ax, bx
    out dx, ax
    mov al, bl
    shr al, 3                       ; the row
    mov ah, 80
    mul ah
    mov di, 80
    mul di
    mov di, ax
    mov ax, bx
    and ax, 7
    mov si, 10
    mul si
    add di, ax
    add di, 32 * 80
    mov dx, 80
.line:
    mov cx, 5
    mov ax, 0xFFFF
    rep stosw
    add di, 70
    dec dx
    jnz .line
    inc bx
    cmp bx, 16
    jb .field

    egc_set 0x04A4, 0x28F0          ; write the source as it was read
    egc_set 0x04A2, 0x00FF
    push ds                         ; copy the upper row to the lines below
    mov ax, 0xA800
    mov ds, ax
    mov si, 32 * 80
    mov di, 232 * 80
    mov cx, 40 * 80
    rep movsw
    pop ds
    egc_set 0x04A4, 0x280F          ; and again, inverted
    push ds
    mov ax, 0xA800
    mov ds, ax
    mov si, 32 * 80
    mov di, 312 * 80
    mov cx, 40 * 80
    rep movsw
    pop ds
    egc_set 0x04A0, 0xFFF0
    egc_set 0x04A4, 0x0CAC
    mov al, 0x07
    out 0x6A, al
    mov al, 0x04
    out 0x6A, al
    mov al, 0x06
    out 0x6A, al
    xor ah, ah
    jmp grcg_mode

%include "end.inc"
