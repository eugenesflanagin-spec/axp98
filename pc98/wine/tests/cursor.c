/* cursor.c: what DestroyCursor answers. The patch W5 must not change it, so the lines are the same with and without the switch.
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under the GNU LGPL, version 2.1 or later.
 *
 * As long as a program has not set a mouse pointer, Wine takes the ordinary wait pointer for the current one. DestroyCursor
 * answers 0 for the current pointer and 1 for all others, also for the wait pointer in another size. */
#include <windows.h>
#include <stdio.h>

static void answers(const char *when)
{
    HCURSOR wait = LoadCursorA(NULL, (LPCSTR)IDC_WAIT), arrow = LoadCursorA(NULL, (LPCSTR)IDC_ARROW);
    HCURSOR large = LoadImageA(NULL, (LPCSTR)IDC_WAIT, IMAGE_CURSOR, 64, 64, LR_SHARED);

    printf("%s: arrow %d, ", when, DestroyCursor(arrow));
    printf("wait %d, ", DestroyCursor(wait));
    printf("large wait %d (%s), ", DestroyCursor(large), large && large != wait ? "another one" : "the same");
    printf("icon %d, ", DestroyIcon(LoadIconA(NULL, (LPCSTR)IDI_APPLICATION)));
    printf("nothing %d\n", DestroyCursor((HCURSOR)(ULONG_PTR)0x7777));
}

int main(void)
{
    answers("no pointer set");
    SetCursor(LoadCursorA(NULL, (LPCSTR)IDC_ARROW));
    answers("arrow set");
    return 0;
}
