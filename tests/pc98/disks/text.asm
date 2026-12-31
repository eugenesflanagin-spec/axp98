; SPDX-License-Identifier: LGPL-2.1-or-later
; axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
;
; Text in all colours. Every key changes the picture: a green field grows by
; one line, and the last line shows the key.

%include "common.inc"

main:
    call screen
    say 0, 0, WHITE, "axp98 test disk: text"
    say 2, 0, WHITE, "ABCDEFGHIJKLMNOPQRSTUVWXYZ abcdefghijklmnopqrstuvwxyz"
    say 3, 0, WHITE, "0123456789 !#$%&'()*+,-./:;<=>?@[]^_{|}~"
    say 4, 0, CYAN, {0xB1, 0xB2, 0xB3, 0xB4, 0xB5, 0xB6, 0xB7, 0xB8, 0xB9, 0xBA}
    ; "Japanese characters" in Japanese
    say_jis 5, 0, YELLOW, 0x467C, 0x4B5C, 0x386C, 0x244E, 0x4A38, 0x3B7A
    say 7, 0, BLUE | REVERSE, "  blue  "
    say 7, 10, RED | REVERSE, "  red   "
    say 7, 20, PURPLE | REVERSE, " purple "
    say 7, 30, GREEN | REVERSE, " green  "
    say 7, 40, CYAN | REVERSE, "  cyan  "
    say 7, 50, YELLOW | REVERSE, " yellow "
    say 7, 60, WHITE | REVERSE, " white  "
    say 8, 0, BLUE, "  blue"
    say 8, 10, RED, "  red"
    say 8, 20, PURPLE, " purple"
    say 8, 30, GREEN, " green"
    say 8, 40, CYAN, "  cyan"
    say 8, 50, YELLOW, " yellow"
    say 8, 60, WHITE, " white"
    say 10, 0, WHITE | UNDER, "underline"
    say 24, 0, WHITE, "Press a key"
    mov bp, at(12, 0)
.next:
    call wait_key
    push ax
    say 24, 0, WHITE, "Key         "
    pop ax
    mov di, at(24, 4)
    call hex16
    cmp bp, at(22, 0)
    jae .next
    mov ax, 0xA000
    mov es, ax
    mov di, bp
    mov cx, 40
    mov ax, 0x0020
    rep stosw
    mov di, bp
    add di, 0x2000
    mov cx, 40
    mov ax, GREEN | REVERSE
    rep stosw
    add bp, 160
    jmp short .next

%include "end.inc"
