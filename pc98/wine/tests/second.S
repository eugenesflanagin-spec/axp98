# second.S: is started by starter.S, works for three seconds, asks for the screen, then writes "alive" into C:\SECOND.BIN
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
#include "ne.inc"
        BEGIN
        START
        win     GetTickCount
        add     ax, 3000
        adc     dx, 0
        mov     [D(end)], ax
        mov     [D(end) + 2], dx
again:  win     Yield      # lets other programs run
        win     GetTickCount
        sub     ax, [D(end)]
        sbb     dx, [D(end) + 2]
        js      again
        push    0
        win     GetDC           # needs a lock that the first program must not have kept
        push    0
        push    ax
        win     ReleaseDC
        SAVE_AND_END file, alive, 5
        DATA
        START_DATA
GetTickCount: .long 0
Yield:  .long   0
GetDC:  .long   0
ReleaseDC: .long 0
end:    .long   0
alive:  .ascii  "alive"
file:   .asciz  "C:\\SECOND.BIN"
        IMPORTS
        START_IMPORTS
        import  GetTickCount, "USER", 13
        import  GetDC, "USER", 66
        import  ReleaseDC, "USER", 68
        import  Yield, "KERNEL", 29
        FINISH
