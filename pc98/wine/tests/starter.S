# starter.S: a small program that only starts another one and ends, as the start programs of some games do
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
#
# It registers two kinds of windows with a picture, the second time one of its own, but opens no window. When it ends, Windows
# deletes the pictures. The other program, SECOND.EXE in the current folder, must still be able to run then.
#include "ne.inc"
        BEGIN
        START
        push    0
        push    0
        push    32512           # IDI_APPLICATION
        win     LoadIcon
        mov     [D(class_icon)], ax
        mov     ax, [D(instance)]
        mov     [D(class_instance)], ax
        mov     ax, cs
        mov     [D(class_proc) + 2], ax
        mov     [D(class_name) + 2], ss
        push    ss
        push    D(class)
        win     RegisterClass
        mov     [D(result)], ax
        push    word ptr [D(instance)]
        push    0
        push    1               # the icon that makene.py puts into every program
        win     LoadIcon
        mov     [D(result) + 4], ax
        mov     [D(class_icon)], ax
        mov     word ptr [D(class_name)], D(name) + 1   # another name
        push    ss
        push    D(class)
        win     RegisterClass
        push    ss
        push    D(second)
        push    1               # SW_SHOWNORMAL
        win     WinExec
        mov     [D(result) + 2], ax
        SAVE_AND_END file, result, 6

window: retf    10              # never called, there is no window
        DATA
        START_DATA
LoadIcon: .long 0
RegisterClass: .long 0
WinExec: .long  0
class:  .word   0
class_proc: .word window - code_start, 0
        .word   0, 0
class_instance: .word 0
class_icon: .word 0
        .word   0, 6            # no mouse pointer, COLOR_WINDOW + 1
        .long   0
class_name: .word D(name), 0
name:   .asciz  "AXP98Starter"
second: .asciz  "SECOND.EXE"
file:   .asciz  "C:\\STARTER.BIN"
        .balign 2, 0
result: .word   0xffff, 0xffff, 0
        IMPORTS
        START_IMPORTS
        import  LoadIcon, "USER", 174
        import  RegisterClass, "USER", 57
        import  WinExec, "KERNEL", 166
        FINISH
