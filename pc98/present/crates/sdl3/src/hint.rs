// Copyright (C) 2026 by Eugene Flanagin. Licensed under BSD-3-Clause, like the rest of this folder.

//! Hints: the settings of SDL. Most of them must be set before the part of SDL that they are for is started.

use std::ffi::{CStr, CString};

use sdl3_sys::hints::{SDL_HINT_DEFAULT, SDL_HINT_OVERRIDE, SDL_SetHintWithPriority};

use crate::Error;

/// The application id: the name that the desktop connects with a menu entry and an icon.
pub const APP_ID: &CStr = c"SDL_APP_ID";
/// The window systems to try, for example `wayland,x11`.
pub const VIDEO_DRIVER: &CStr = c"SDL_VIDEO_DRIVER";
/// How many samples the sound device takes at once.
pub const AUDIO_DEVICE_SAMPLE_FRAMES: &CStr = c"SDL_AUDIO_DEVICE_SAMPLE_FRAMES";
/// How the desktop's volume control names the sound.
pub const AUDIO_DEVICE_STREAM_NAME: &CStr = c"SDL_AUDIO_DEVICE_STREAM_NAME";
/// `1`: SDL installs no signal handlers.
pub const NO_SIGNAL_HANDLERS: &CStr = c"SDL_NO_SIGNAL_HANDLERS";
/// `0`: the software way brings its picture to the window without the graphics card.
pub const FRAMEBUFFER_ACCELERATION: &CStr = c"SDL_FRAMEBUFFER_ACCELERATION";
/// `0`: closing the last window does not send [`Event::Quit`](crate::event::Event::Quit).
pub const QUIT_ON_LAST_WINDOW_CLOSE: &CStr = c"SDL_QUIT_ON_LAST_WINDOW_CLOSE";
/// Controllers work while another window has the focus.
pub const JOYSTICK_ALLOW_BACKGROUND_EVENTS: &CStr = c"SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS";
/// `0`: the desktop's effects stay on while the window is open.
pub const X11_BYPASS_COMPOSITOR: &CStr = c"SDL_VIDEO_X11_NET_WM_BYPASS_COMPOSITOR";
/// `0`: the title keeps running when the window is minimised, and full screen is not left.
pub const MINIMIZE_ON_FOCUS_LOSS: &CStr = c"SDL_VIDEO_MINIMIZE_ON_FOCUS_LOSS";

/// Sets a hint. An environment variable of the same name wins, unless `anyway` is set.
pub fn set(name: &CStr, value: &str, anyway: bool) -> Result<(), Error> {
    let value = CString::new(value).map_err(|_| Error("a hint cannot hold a NUL".into()))?;
    let priority = if anyway { SDL_HINT_OVERRIDE } else { SDL_HINT_DEFAULT };
    // Safety: both are valid C strings, and SDL copies the value.
    let ok = unsafe { SDL_SetHintWithPriority(name.as_ptr(), value.as_ptr(), priority) };
    if ok { Ok(()) } else { Err(crate::get_error()) }
}

#[cfg(test)]
mod tests {
    use std::ffi::CStr;

    use sdl3_sys::hints as ffi;

    /// The names above are those that SDL itself has.
    #[test]
    fn names() {
        for (ours, theirs) in [
            (super::APP_ID, ffi::SDL_HINT_APP_ID),
            (super::VIDEO_DRIVER, ffi::SDL_HINT_VIDEO_DRIVER),
            (super::AUDIO_DEVICE_SAMPLE_FRAMES, ffi::SDL_HINT_AUDIO_DEVICE_SAMPLE_FRAMES),
            (super::AUDIO_DEVICE_STREAM_NAME, ffi::SDL_HINT_AUDIO_DEVICE_STREAM_NAME),
            (super::NO_SIGNAL_HANDLERS, ffi::SDL_HINT_NO_SIGNAL_HANDLERS),
            (super::FRAMEBUFFER_ACCELERATION, ffi::SDL_HINT_FRAMEBUFFER_ACCELERATION),
            (super::QUIT_ON_LAST_WINDOW_CLOSE, ffi::SDL_HINT_QUIT_ON_LAST_WINDOW_CLOSE),
            (super::JOYSTICK_ALLOW_BACKGROUND_EVENTS, ffi::SDL_HINT_JOYSTICK_ALLOW_BACKGROUND_EVENTS),
            (super::X11_BYPASS_COMPOSITOR, ffi::SDL_HINT_VIDEO_X11_NET_WM_BYPASS_COMPOSITOR),
            (super::MINIMIZE_ON_FOCUS_LOSS, ffi::SDL_HINT_VIDEO_MINIMIZE_ON_FOCUS_LOSS),
        ] {
            // Safety: SDL's names are C strings that live as long as the program.
            assert_eq!(ours, unsafe { CStr::from_ptr(theirs) });
        }
    }
}
