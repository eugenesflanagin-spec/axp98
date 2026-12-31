; SPDX-License-Identifier: LGPL-2.1-or-later
; axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
;
; The start of every test disk, and small helpers. Written for axp98 from the
; public description of the PC-98: it uses only BIOS calls and ports that
; NEC's data books describe, and no DOS.
;
; The BIOS loads the first sector to 1FC0:0000 or 1FE0:0000 and jumps to it.
; The code works at both places. It loads the rest, 7 KiB, from the same
; track: on a floppy from the second sector on, on a hard disk from the third,
; because the second one holds the partition table there.
;
; A program defines `main` and ends with `%include "end.inc"`.

    bits 16
    cpu 186                         ; also the 286 models must run it
    org 0

BODY    equ 0x0400
SIZE    equ 0x2000                  ; one track of a floppy
MAGIC   equ 0x3839

BLUE    equ 0x21
RED     equ 0x41
PURPLE  equ 0x61
GREEN   equ 0x81
CYAN    equ 0xA1
YELLOW  equ 0xC1
WHITE   equ 0xE1
REVERSE equ 0x04
UNDER   equ 0x08

    jmp short boot
    times 4 - ($ - $$) db 0
    db "IPL1"                       ; a hard disk needs this name here
boot_device db 0

boot:
    cli
    cld
    mov ax, cs
    mov ds, ax
    mov es, ax
    mov ss, ax
    mov sp, 0xFFFE
    sti
    push ds
    xor ax, ax
    mov ds, ax
    mov al, [0x0584]                ; the device that was started
    pop ds
    mov [boot_device], al
    mov si, 5
.again:
    mov al, [boot_device]
    test al, 0x70
    jnz .floppy
    or al, 0x80                     ; hard disk by cylinder, head and sector
    mov ah, 0x06
    xor cx, cx
    mov dx, 0x0002
    jmp short .read
.floppy:
    mov ah, 0x56                    ; MFM, seek first
    mov cx, 0x0300                  ; 1,024 bytes a sector, cylinder 0
    mov dx, 0x0002                  ; head 0, sector 2
.read:
    mov bx, SIZE - BODY
    mov bp, BODY
    int 0x1B
    jnc .loaded
    mov ah, 0x07                    ; back to cylinder 0, then again
    mov al, [boot_device]
    int 0x1B
    dec si
    jnz .again
.failed:
    mov ax, 0xA000
    mov es, ax
    mov word [es:0], 'E'            ; a single red E: the rest was not read
    mov byte [es:0x2000], RED
    jmp short stop
.loaded:
    cmp word [BODY], MAGIC
    jne .failed
    jmp main
stop:
    hlt
    jmp short stop

%if ($ - $$) > 256
%error "the start code does not fit into a sector of 256 bytes"
%endif
    times BODY - ($ - $$) db 0
    dw MAGIC

; An empty text screen with 80 x 25 characters, no cursor, no graphics.
screen:
    mov ax, 0x0A00
    int 0x18
    mov ah, 0x16
    mov dx, 0xE120
    int 0x18
    mov ah, 0x0C
    int 0x18
    mov ah, 0x12
    int 0x18
    mov ah, 0x41
    int 0x18
    ret

; SI = text with a 0 at the end, DI = place in the text memory, BL = attribute.
print:
    push es
    mov ax, 0xA000
    mov es, ax
.next:
    lodsb
    or al, al
    jz .end
    xor ah, ah
    mov [es:di], ax
    mov [es:di + 0x2000], bl
    inc di
    inc di
    jmp short .next
.end:
    pop es
    ret

; SI = JIS codes as words with a 0 at the end: full-width characters.
print_jis:
    push es
    mov ax, 0xA000
    mov es, ax
.next:
    lodsw
    or ax, ax
    jz .end
    call put_jis
    jmp short .next
.end:
    pop es
    ret

; AX = one JIS code, ES = text memory.
put_jis:
    xchg al, ah
    sub al, 0x20
    mov [es:di], ax
    or ah, 0x80
    mov [es:di + 2], ax
    mov [es:di + 0x2000], bl
    mov [es:di + 0x2002], bl
    add di, 4
    ret

; AX or AL as hexadecimal digits at DI.
hex16:
    push ax
    mov al, ah
    call hex8
    pop ax
hex8:
    push ax
    shr al, 4
    call .digit
    pop ax
.digit:
    push ax
    push es
    and al, 0x0F
    add al, '0'
    cmp al, '9'
    jbe .put
    add al, 7
.put:
    xor ah, ah
    push ax
    mov ax, 0xA000
    mov es, ax
    pop ax
    mov [es:di], ax
    mov [es:di + 0x2000], bl
    inc di
    inc di
    pop es
    pop ax
    ret

; AX as five decimal digits at DI.
decimal:
    pusha
    mov cx, 5
    add di, 8
.next:
    xor dx, dx
    mov si, 10
    div si
    push ax
    push es
    mov ax, 0xA000
    mov es, ax
    add dl, '0'
    xor dh, dh
    mov [es:di], dx
    mov [es:di + 0x2000], bl
    sub di, 2
    pop es
    pop ax
    loop .next
    popa
    add di, 10
    ret

; Wait for the start of the next picture.
picture:
    push ax
.in:
    in al, 0x60
    test al, 0x20
    jnz .in
.out:
    in al, 0x60
    test al, 0x20
    jz .out
    pop ax
    ret

; Wait for a key. AH = its number, AL = the character.
wait_key:
    mov ah, 0x00
    int 0x18
    ret

%define at(row, column) ((row) * 160 + (column) * 2)

%macro say 4                        ; row, column, attribute, text
    mov si, %%text
    mov di, at(%1, %2)
    mov bl, %3
    call print
    jmp short %%on
%%text db %4, 0
%%on:
%endmacro

%macro say_jis 4+                   ; row, column, attribute, JIS codes
    mov si, %%text
    mov di, at(%1, %2)
    mov bl, %3
    call print_jis
    jmp short %%on
%%text dw %4, 0
%%on:
%endmacro
