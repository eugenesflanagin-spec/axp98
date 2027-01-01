/* drawdib.c: an image with a palette, drawn with the DrawDib functions, and then its colours are changed
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 *
 * Prints one line for each check: NAME VALUE. drawdib-on.txt and drawdib-off.txt have the right values with and
 * without AXP98_PC98=1, and check.sh compares them.
 * The image has 4 x 4 pixels, and pixel (x, y) has the number x. Colours are printed as RRGGBB. */
#include <windows.h>
#include <vfw.h>
#include <stdio.h>

static struct { BITMAPINFOHEADER head; RGBQUAD colour[256]; } image;
static BYTE bits[16];

struct target { HDC dc; HBITMAP bitmap, old; };

static struct target make_target(void)
{
    struct target t;
    HDC screen = GetDC(0);

    t.dc = CreateCompatibleDC(screen);
    t.bitmap = CreateCompatibleBitmap(screen, 4, 4);
    t.old = SelectObject(t.dc, t.bitmap);
    ReleaseDC(0, screen);
    return t;
}

static void free_target(struct target t)
{
    SelectObject(t.dc, t.old);
    DeleteObject(t.bitmap);
    DeleteDC(t.dc);
}

/* draws the image on the target and prints the colours of its pixels 0 to 3 */
static void draw(const char *name, HDRAWDIB dib, struct target t, UINT flags)
{
    BOOL ret;
    int i;

    PatBlt(t.dc, 0, 0, 4, 4, BLACKNESS);
    ret = DrawDibDraw(dib, t.dc, 0, 0, 4, 4, &image.head, bits, 0, 0, 4, 4, flags);
    printf("%s %d", name, ret);
    for (i = 0; i < 4; i++)
    {
        COLORREF c = GetPixel(t.dc, i, 0);
        printf(" %02x%02x%02x", GetRValue(c), GetGValue(c), GetBValue(c));
    }
    printf("\n");
}

static BOOL begin(HDRAWDIB dib, HDC dc, UINT flags)
{
    return DrawDibBegin(dib, dc, 4, 4, &image.head, 4, 4, flags);
}

int main(void)
{
    static PALETTEENTRY one[1] = {{ 0xff, 0x80, 0x00, 0 }}, two[2] = {{ 0x12, 0x34, 0x56, 0 }, { 0x78, 0x9a, 0xbc, 0 }};
    const UINT same = DDF_SAME_DRAW | DDF_SAME_HDC;
    struct target a = make_target(), b = make_target();
    HDRAWDIB dib = DrawDibOpen();
    PALETTEENTRY entry;
    HPALETTE palette;
    UINT i;

    image.head.biSize = sizeof(image.head);
    image.head.biWidth = image.head.biHeight = 4;
    image.head.biPlanes = 1;
    image.head.biBitCount = 8;
    for (i = 0; i < 16; i++) bits[i] = i % 4;
    for (i = 0; i < 256; i++) image.colour[i].rgbRed = image.colour[i].rgbGreen = image.colour[i].rgbBlue = i * 16;

    /* as in Microsoft's example "Animating a Palette" */
    SetLastError(0x1234);
    i = begin(dib, a.dc, DDF_ANIMATE);
    printf("begin %d last-error %lx\n", i, GetLastError());     /* the first call looks for the switch, unseen by the program */
    DrawDibRealize(dib, a.dc, FALSE);
    draw("first", dib, a, same);
    printf("change %d\n", DrawDibChangePalette(dib, 1, 1, one));
    draw("changed", dib, a, same);
    printf("again %d\n", DrawDibChangePalette(dib, 2, 2, two));
    draw("changed-again", dib, a, same);

    /* the palette of the DrawDib handle follows */
    palette = DrawDibGetPalette(dib);
    memset(&entry, 0, sizeof(entry));
    i = GetPaletteEntries(palette, 1, 1, &entry);
    printf("palette %u %02x%02x%02x\n", i, entry.peRed, entry.peGreen, entry.peBlue);

    /* another DC than before, and the first one is gone; the program says that nothing has changed */
    free_target(a);
    draw("other-dc-said-same", dib, b, same);
    draw("other-dc", dib, b, DDF_SAME_DRAW);

    /* without DDF_SAME_DRAW the colours that the program passes count again */
    draw("own-colours", dib, b, 0);

    /* a DC that is gone at the beginning; the drawing goes to another one */
    a = make_target();
    free_target(a);
    printf("begin-gone %d\n", begin(dib, a.dc, DDF_ANIMATE));
    draw("begin-gone-draw", dib, b, same);

    /* wrong use */
    printf("too-far %d\n", DrawDibChangePalette(dib, 256, 1, one));
    printf("no-entries %d\n", DrawDibChangePalette(dib, 0, 1, NULL));
    printf("wrong-handle %d\n", DrawDibChangePalette((HDRAWDIB)(ULONG_PTR)0x7777, 0, 1, one));

    /* a table that ends behind the last colour is cut off */
    begin(dib, b.dc, DDF_ANIMATE);
    printf("cut-off %d\n", DrawDibChangePalette(dib, 255, 2, two));

    /* without DDF_ANIMATE nothing changes */
    begin(dib, b.dc, 0);
    DrawDibRealize(dib, b.dc, FALSE);
    printf("not-animated %d\n", DrawDibChangePalette(dib, 1, 1, one));
    draw("not-animated-draw", dib, b, same);

    printf("close %d\n", DrawDibClose(dib));
    free_target(b);
    return 0;
}
