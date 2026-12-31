# many.S: INT 21h function 4Eh looks for the name of the disk in A: 500 times.
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
#
# Wine's server interrupts the program now and then while it waits for a drive. In one of many calls that ended a 16-bit
# program, depending on how busy the PC was. C:\MANY.BIN gets one word: how often the name was found.
#include "ne.inc"
        BEGIN
        mov     ah, 0x1a
        mov     dx, D(found)
        int     0x21            # place for the answers
        mov     cx, 500
next:   push    cx
        push    ss
        pop     ds
        mov     dx, D(disk)
        mov     cx, 8           # only the name of the disk
        mov     ah, 0x4e
        int     0x21
        push    ss
        pop     ds
        jc      1f
        inc     word ptr [D(count)]
1:      pop     cx
        loop    next
        SAVE_AND_END file, count, 2
        DATA
file:   .asciz  "C:\\MANY.BIN"
disk:   .asciz  "A:\\*.*"
        .balign 2, 0
count:  .word   0
found:  .fill   64, 1, 0
        IMPORTS
        FINISH
