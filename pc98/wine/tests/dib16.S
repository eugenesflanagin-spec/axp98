# dib16.S: DrawDibChangePalette of a program for Windows 3.1
# axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
#
# The image has 4 x 4 pixels with the numbers 0 to 3. C:\DIB16.BIN gets five words: the colour of pixel 1 (two words), the
# answer of DrawDibChangePalette, and the colour of pixel 1 afterwards. Unchanged Wine ends the program instead.
#include "ne.inc"
        BEGIN
        START
        push    0
        win     GetDC
        mov     [D(screen)], ax
        push    ax
        win     CreateCompatibleDC
        mov     [D(dc)], ax
        push    word ptr [D(screen)]
        push    4
        push    4
        win     CreateCompatibleBitmap
        push    word ptr [D(dc)]
        push    ax
        win     SelectObject

        win     DrawDibOpen
        mov     [D(dib)], ax
        push    ax
        push    word ptr [D(dc)]
        push    4
        push    4
        push    ss
        push    D(head)
        push    4
        push    4
        push    0x20            # DDF_ANIMATE
        win     DrawDibBegin
        push    word ptr [D(dib)]
        push    word ptr [D(dc)]
        push    0
        win     DrawDibRealize
        call    draw
        mov     [D(result)], ax
        mov     [D(result) + 2], dx

        push    word ptr [D(dib)]
        push    1               # the first colour to change
        push    1               # one colour
        push    ss
        push    D(orange)
        win     DrawDibChangePalette
        mov     [D(result) + 4], ax
        call    draw
        mov     [D(result) + 6], ax
        mov     [D(result) + 8], dx

        push    word ptr [D(dib)]
        win     DrawDibClose
        push    0
        push    word ptr [D(screen)]
        win     ReleaseDC
        SAVE_AND_END file, result, 10

# draws the image and returns the colour of pixel 1 in DX:AX
draw:   push    word ptr [D(dib)]
        push    word ptr [D(dc)]
        push    0
        push    0
        push    4
        push    4
        push    ss
        push    D(head)
        push    ss
        push    D(bits)
        push    0
        push    0
        push    4
        push    4
        push    0x0c            # DDF_SAME_DRAW and DDF_SAME_HDC
        win     DrawDibDraw
        push    word ptr [D(dc)]
        push    1
        push    0
        win     GetPixel
        ret
        DATA
        START_DATA
GetDC:  .long   0
ReleaseDC: .long 0
CreateCompatibleDC: .long 0
CreateCompatibleBitmap: .long 0
SelectObject: .long 0
GetPixel: .long 0
DrawDibOpen: .long 0
DrawDibClose: .long 0
DrawDibBegin: .long 0
DrawDibDraw: .long 0
DrawDibChangePalette: .long 0
DrawDibRealize: .long 0
screen: .word   0
dc:     .word   0
dib:    .word   0
head:   .long   40, 4, 4        # BITMAPINFOHEADER: 4 x 4 pixels, 8 bits for each, 4 colours
        .word   1, 8
        .long   0, 0, 0, 0, 4, 0
        .long   0x000000, 0x101010, 0x202020, 0x303030
bits:   .byte   0, 1, 2, 3, 0, 1, 2, 3, 0, 1, 2, 3, 0, 1, 2, 3
orange: .byte   0xff, 0x80, 0, 0
result: .fill   5, 2, 0xffff
file:   .asciz  "C:\\DIB16.BIN"
        IMPORTS
        START_IMPORTS
        import  GetDC, "USER", 66
        import  ReleaseDC, "USER", 68
        import  CreateCompatibleDC, "GDI", 52
        import  CreateCompatibleBitmap, "GDI", 51
        import  SelectObject, "GDI", 45
        import  GetPixel, "GDI", 83
        import  DrawDibOpen, "MSVIDEO", 102
        import  DrawDibClose, "MSVIDEO", 103
        import  DrawDibBegin, "MSVIDEO", 104
        import  DrawDibDraw, "MSVIDEO", 106
        import  DrawDibChangePalette, "MSVIDEO", 111
        import  DrawDibRealize, "MSVIDEO", 112
        FINISH
