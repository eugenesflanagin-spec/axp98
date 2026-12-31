// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! The panel of the PC-98 window: disks, settings, questions and all messages, in English and Japanese.
//!
//! It opens no window and knows no window system. It takes keys, mouse and controller as [`Input`], gives back the
//! commands of the contract (I3), and draws into memory with the font of the machine. `README.md` in this folder
//! shows how a window program uses it.
//!
//! | For | Use |
//! |---|---|
//! | a running title | [`Panel`] with its [`Facts`] |
//! | `pc98play --ask` and `--message` | [`Dialog`] |
//! | a text or a message by its code | [`Table`], [`Trouble`] |
//! | the size of the picture and the place of the pointer | [`Fit`] |
//! | the text screen as Unicode text | [`screen::lines`] |
#![doc = ""]
#![doc = include_str!("../README.md")]

mod dialog;
pub mod draw;
mod facts;
pub mod letters;
pub mod messages;
mod overlay;
mod page;
mod pages;
mod panel;
pub mod screen;
#[cfg(test)]
mod tests;

/// The files in `tests/common` name this crate, and the tests in `src` use them too.
#[cfg(test)]
extern crate self as pc98_panel;

pub use dialog::{Answer, Dialog};
pub use draw::Image;
pub use facts::{DiskFact, Facts, Inside, Session, Settings, model_name};
pub use messages::{Lang, Table, Trouble};
pub use panel::{Input, Key, Outcome, Pad, Panel};

/// How the picture of the panel fits into the window.
///
/// The panel is at least 640 x 400 points large and is drawn with the largest whole number of screen points for each of
/// its own. In a smaller window it is made smaller as a whole.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Fit {
    /// Points of the panel in a row, for [`Panel::resize`].
    pub width: i32,
    /// Rows.
    pub height: i32,
    window: (i32, i32),
    scale: i32,
}

impl Fit {
    /// For a window of this size in points of the screen. The smallest height is 400 for the panel; a [`Dialog`] can
    /// do with [`Dialog::wanted_height`].
    pub fn new(window_width: i32, window_height: i32, least_height: i32) -> Self {
        let window = (window_width.max(1), window_height.max(1));
        let scale = (window.0 / 640).min(window.1 / least_height.max(1));
        if scale == 0 {
            return Self { width: 640, height: least_height, window, scale: 0 };
        }
        // Rounded up, so that no line at the edge of the window stays free.
        let points = |points: i32| (points + scale - 1) / scale;
        Self { width: points(window.0), height: points(window.1), window, scale }
    }

    /// Where to draw the picture in the window: width and height in points of the screen, from the upper left corner.
    /// Usually this is a whole multiple of the picture, and the nearest point is the right way to scale.
    pub fn drawn(self) -> (i32, i32) {
        if self.scale == 0 { self.window } else { (self.width * self.scale, self.height * self.scale) }
    }

    /// The point of the panel under a point of the window.
    pub fn point(self, x: f32, y: f32) -> (i32, i32) {
        let (width, height) = self.drawn();
        let part = |at: f32, points: i32, drawn: i32| (at * points as f32 / drawn as f32).floor() as i32;
        (part(x, self.width, width), part(y, self.height, height))
    }
}
