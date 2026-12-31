// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! The window on the desktop and the way in which pictures get into it. Titles and questions both use it.

use pc98_contract::{
    control::{DrawingPath, Event, Session},
    job::{Display, Drawing, Window as Wishes},
};
use pc98_present::{
    Layer, Presenter, Shot, Way,
    sdl3::{
        self, Error, Sdl, hint,
        surface::Surface,
        video::{VideoSubsystem, Window},
    },
};

use crate::layout;

/// SDL must be told these things before it opens its first window.
pub fn prepare(app_id: &str, name: &str, wishes: Display) {
    let wayland = std::env::var_os("WAYLAND_DISPLAY").is_some_and(|name| !name.is_empty());
    let settings = [
        (hint::APP_ID, app_id, true),
        (hint::AUDIO_DEVICE_STREAM_NAME, name, true),
        (hint::AUDIO_DEVICE_SAMPLE_FRAMES, "512", false),
        // `system::catch_signals` does this.
        (hint::NO_SIGNAL_HANDLERS, "1", true),
        // The software way is for computers whose graphics driver makes trouble.
        (hint::FRAMEBUFFER_ACCELERATION, "0", false),
        (hint::QUIT_ON_LAST_WINDOW_CLOSE, "0", true),
        (hint::X11_BYPASS_COMPOSITOR, "0", false),
        (hint::MINIMIZE_ON_FOCUS_LOSS, "0", false),
    ];
    for (name, value, anyway) in settings {
        _ = hint::set(name, value, anyway);
    }
    match wishes {
        Display::Auto if wayland => _ = hint::set(hint::VIDEO_DRIVER, "wayland,x11", false),
        Display::Auto => {}
        Display::Wayland => _ = hint::set(hint::VIDEO_DRIVER, "wayland", true),
        Display::X11 => _ = hint::set(hint::VIDEO_DRIVER, "x11", true),
    }
    _ = sdl3::set_app_metadata(name, env!("CARGO_PKG_VERSION"), app_id);
}

/// The icon of `pc98run`: a monitor with coloured lines and a keyboard. The same picture as `pc98run.svg`, in 64 x 64
/// points.
fn icon() -> Result<Surface, Error> {
    const PARTS: [(usize, usize, usize, usize, [u8; 3]); 7] = [
        (4, 6, 56, 42, [0xD8, 0xD2, 0xC4]),
        (9, 11, 46, 32, [0x10, 0x20, 0x4A]),
        (14, 17, 18, 4, [0x4F, 0xD0, 0xE8]),
        (14, 25, 28, 4, [0xE8, 0x6A, 0xA8]),
        (14, 33, 8, 4, [0xF2, 0xE0, 0x5A]),
        (8, 51, 48, 8, [0xB9, 0xB2, 0xA2]),
        (32, 54, 18, 2, [0x4A, 0x46, 0x3C]),
    ];
    let mut points = vec![0; 64 * 64 * 4];
    for (left, top, width, height, [red, green, blue]) in PARTS {
        for y in top..top + height {
            for x in left..left + width {
                let at = (y * 64 + x) * 4;
                points[at..at + 4].copy_from_slice(&[red, green, blue, 255]);
            }
        }
    }
    Surface::from_rgba8(64, 64, &points)
}

/// The ways of drawing in the order in which they are tried, and whether only a real graphics card counts.
fn ways(wish: Drawing) -> &'static [(Way, bool)] {
    const AUTO: [(Way, bool); 3] = [(Way::Gpu, true), (Way::OpenGl, true), (Way::Software, false)];
    // What the user has asked for may also be a driver that calculates on the processor.
    const GPU: [(Way, bool); 3] = [(Way::Gpu, false), (Way::OpenGl, true), (Way::Software, false)];
    const OPEN_GL: [(Way, bool); 2] = [(Way::OpenGl, false), (Way::Software, false)];
    match wish {
        Drawing::Auto => &AUTO,
        Drawing::Gpu => &GPU,
        Drawing::OpenGl => &OPEN_GL,
        Drawing::Software => &AUTO[2..],
    }
}

/// An open window.
pub struct View {
    /// Always there, except for the moment in which the way of drawing changes.
    presenter: Option<Presenter>,
    /// The ways that were not tried yet.
    left: &'static [(Way, bool)],
    session: Session,
}

impl View {
    /// Opens a hidden window. `size` is in points of the picture; `room` tells the size for a screen with this room.
    pub fn open(
        video: &VideoSubsystem,
        title: &str,
        wishes: &Wishes,
        size: impl Fn((u32, u32)) -> (u32, u32),
        smallest: (u32, u32),
    ) -> Result<Self, String> {
        let first = video.primary_display_usable_size().unwrap_or((1280, 800));
        let (width, height) = size(first);
        let window = video.window(title, width.max(1), height.max(1));
        let window = window.high_pixel_density().resizable().hidden().build().map_err(|error| error.to_string())?;
        // With small points on the screen, the window is as many points smaller as they are.
        let density = layout::scaling(window.pixel_density());
        let room = window.display_usable_size().unwrap_or(first);
        let real = |points: u32| (points as f32 * density) as u32;
        let (width, height) = size((real(room.0), real(room.1)));
        let points = |real| layout::for_desktop(real, density);
        _ = window.set_minimum_size(points(smallest.0), points(smallest.1));
        _ = window.set_size(points(width), points(height));
        if let Ok(icon) = icon() {
            // Not every Wayland desktop takes one; it then uses the icon of the application id.
            _ = window.set_icon(&icon);
        }
        let session = match &*video.driver() {
            "wayland" => Session::Wayland,
            "x11" => Session::X11,
            _ => Session::Offscreen,
        };
        let mut view = Self { presenter: None, left: ways(wishes.drawing), session };
        view.try_ways(window)?;
        Ok(view)
    }

    fn try_ways(&mut self, mut window: Window) -> Result<(), String> {
        let mut why = String::from("no way of drawing is left");
        while let Some(((way, only_hardware), rest)) = self.left.split_first() {
            self.left = rest;
            match Presenter::new(window, *way, *only_hardware) {
                Ok(presenter) => {
                    self.presenter = Some(presenter);
                    return Ok(());
                }
                Err((back, error)) => {
                    window = back;
                    why = error.to_string();
                }
            }
        }
        Err(why)
    }

    fn presenter(&self) -> &Presenter {
        self.presenter.as_ref().expect("a failed change of the way ends the program")
    }

    /// The window.
    pub fn window(&self) -> &Window {
        self.presenter().window()
    }

    /// Shows the window.
    pub fn show(&mut self) {
        if let Some(presenter) = &mut self.presenter {
            presenter.window_mut().show();
        }
    }

    /// Real points for one point of the window.
    pub fn density(&self) -> f32 {
        layout::scaling(self.window().pixel_density())
    }

    /// The size in real points.
    pub fn size(&self) -> (u32, u32) {
        self.window().size_in_pixels()
    }

    /// True when the processor draws, because the computer has nothing better or because it was asked to.
    pub fn is_software(&self) -> bool {
        self.presenter().way() == Way::Software
    }

    /// The event `window`.
    pub fn event(&self) -> Event {
        let path = match self.presenter().way() {
            Way::Gpu => DrawingPath::Gpu,
            Way::OpenGl => DrawingPath::OpenGl,
            Way::Software => DrawingPath::Software,
        };
        Event::Window { session: self.session, path, driver: self.presenter().driver().to_owned() }
    }

    /// The window system.
    pub fn session(&self) -> Session {
        self.session
    }

    /// Draws. When the way of drawing breaks down, for example because the graphics card was reset, the next one is
    /// taken; then the first value is true. The second one is false when the window takes no picture now.
    pub fn draw(&mut self, layers: &[Layer]) -> Result<(bool, bool), String> {
        let mut changed = false;
        loop {
            match self.presenter.as_mut().expect("see above").draw(layers) {
                Ok(shown) => return Ok((changed, shown)),
                Err(error) => {
                    let window = self.presenter.take().expect("see above").into_window();
                    self.try_ways(window).map_err(|_| error.to_string())?;
                    changed = true;
                }
            }
        }
    }

    /// The picture of the whole window.
    pub fn shot(&mut self, layers: &[Layer]) -> Result<Shot, String> {
        self.presenter.as_mut().expect("see above").shot(layers).map_err(|error| error.to_string())
    }
}

/// Starts SDL with its window part.
pub fn start() -> Result<(Sdl, VideoSubsystem), String> {
    let sdl = sdl3::init().map_err(|error| error.to_string())?;
    let video = sdl.video().map_err(|error| error.to_string())?;
    Ok((sdl, video))
}

/// The language of the desktop, for example `ja_JP`.
pub fn locale() -> String {
    let locales = sdl3::locale::preferred_locales();
    locales.first().map(|locale| locale.language.clone()).unwrap_or_default()
}
