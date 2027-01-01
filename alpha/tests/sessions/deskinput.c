/*
 * deskinput: simulated mouse and keyboard for a private KWin test session on Wayland.
 *
 * axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.
 *
 * KWin accepts this protocol only from programs with a permission, or when KWIN_WAYLAND_NO_PERMISSION_CHECKS is set, as
 * session.sh does. The input goes through KWin like that of a real mouse, so it also tests the way from the desktop to Wine.
 *
 * usage: deskinput COMMAND...   with the commands
 *   move X Y       pointer to a place on the screen
 *   click BUTTON   1 left, 2 middle, 3 right
 *   down BUTTON, up BUTTON
 *   key CODE       press and release a key, by its number in linux/input-event-codes.h
 *   keydown CODE, keyup CODE
 *   sleep MS
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <linux/input-event-codes.h>
#include <wayland-client.h>
#include "fake-input-client.h"

static struct org_kde_kwin_fake_input *fake;

static void global_add( void *data, struct wl_registry *registry, uint32_t name, const char *interface, uint32_t version )
{
    if (!strcmp( interface, org_kde_kwin_fake_input_interface.name ) && version >= 4)
        fake = wl_registry_bind( registry, name, &org_kde_kwin_fake_input_interface, 4 );
}

static void global_remove( void *data, struct wl_registry *registry, uint32_t name )
{
}

static const struct wl_registry_listener registry_listener = { global_add, global_remove };

static uint32_t button_code( const char *arg )
{
    switch (atoi( arg ))
    {
    case 1: return BTN_LEFT;
    case 2: return BTN_MIDDLE;
    case 3: return BTN_RIGHT;
    }
    fprintf( stderr, "deskinput: no button %s\n", arg );
    exit( 2 );
}

int main( int argc, char **argv )
{
    struct wl_display *display = wl_display_connect( NULL );
    struct wl_registry *registry;
    int i;

    if (!display)
    {
        fprintf( stderr, "deskinput: no Wayland display\n" );
        return 1;
    }
    registry = wl_display_get_registry( display );
    wl_registry_add_listener( registry, &registry_listener, NULL );
    wl_display_roundtrip( display );
    if (!fake)
    {
        fprintf( stderr, "deskinput: this desktop does not offer simulated input\n" );
        return 1;
    }
    org_kde_kwin_fake_input_authenticate( fake, "deskinput", "test session of axp98" );
    wl_display_roundtrip( display );

    for (i = 1; i < argc; i++)
    {
        const char *cmd = argv[i];
        int args = !strcmp( cmd, "move" ) ? 2 : 1;

        if (i + args >= argc)
        {
            fprintf( stderr, "deskinput: %s needs %d values\n", cmd, args );
            return 2;
        }
        if (!strcmp( cmd, "move" ))
            org_kde_kwin_fake_input_pointer_motion_absolute( fake, wl_fixed_from_double( atof( argv[i + 1] )),
                                                             wl_fixed_from_double( atof( argv[i + 2] )));
        else if (!strcmp( cmd, "click" ))
        {
            org_kde_kwin_fake_input_button( fake, button_code( argv[i + 1] ), 1 );
            wl_display_roundtrip( display );
            usleep( 50000 );
            org_kde_kwin_fake_input_button( fake, button_code( argv[i + 1] ), 0 );
        }
        else if (!strcmp( cmd, "down" )) org_kde_kwin_fake_input_button( fake, button_code( argv[i + 1] ), 1 );
        else if (!strcmp( cmd, "up" )) org_kde_kwin_fake_input_button( fake, button_code( argv[i + 1] ), 0 );
        else if (!strcmp( cmd, "key" ))
        {
            org_kde_kwin_fake_input_keyboard_key( fake, atoi( argv[i + 1] ), 1 );
            wl_display_roundtrip( display );
            usleep( 30000 );
            org_kde_kwin_fake_input_keyboard_key( fake, atoi( argv[i + 1] ), 0 );
        }
        else if (!strcmp( cmd, "keydown" )) org_kde_kwin_fake_input_keyboard_key( fake, atoi( argv[i + 1] ), 1 );
        else if (!strcmp( cmd, "keyup" )) org_kde_kwin_fake_input_keyboard_key( fake, atoi( argv[i + 1] ), 0 );
        else if (!strcmp( cmd, "sleep" )) usleep( atoi( argv[i + 1] ) * 1000 );
        else
        {
            fprintf( stderr, "deskinput: unknown command %s\n", cmd );
            return 2;
        }
        wl_display_roundtrip( display );
        usleep( 30000 );
        i += args;
    }
    wl_display_roundtrip( display );
    wl_display_disconnect( display );
    return 0;
}
