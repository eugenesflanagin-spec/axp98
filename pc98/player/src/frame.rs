// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Pictures from the machine to the window. Neither side ever waits for the other.
//!
//! There are three pictures: one that the machine fills, one that the window shows, and the newest finished one
//! between them. Giving one away or taking one only exchanges two pointers.

use std::sync::{
    Mutex, PoisonError,
    atomic::{AtomicBool, AtomicU64, Ordering},
};

/// A finished picture of the machine.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct Frame {
    /// Points in a row.
    pub width: usize,
    /// Rows.
    pub height: usize,
    /// Red, green, blue and 255 for each point.
    pub rgba: Vec<u8>,
    /// Another number for every other picture, also after the computer was switched off and on.
    pub number: u64,
    /// Row, column and number of columns of the text cursor, for the window of an input method.
    pub cursor: Option<(usize, usize, usize)>,
}

/// The place between the two threads.
#[derive(Debug, Default)]
pub struct Exchange {
    /// The newest picture, and whether the window has not taken it yet. Both change together: with a flag beside the
    /// lock, the window could get its own old picture back.
    newest: Mutex<(Frame, bool)>,
    numbers: AtomicU64,
    wants_cursor: AtomicBool,
}

impl Exchange {
    /// A number that no picture had before.
    pub fn next_number(&self) -> u64 {
        self.numbers.fetch_add(1, Ordering::Relaxed) + 1
    }

    /// Tells whether pictures need the place of the text cursor.
    pub fn want_cursor(&self, on: bool) {
        self.wants_cursor.store(on, Ordering::Relaxed);
    }

    /// See [`want_cursor`](Self::want_cursor).
    pub fn wants_cursor(&self) -> bool {
        self.wants_cursor.load(Ordering::Relaxed)
    }

    /// Gives a finished picture away and gets an old one to fill. A picture that nobody took is lost.
    pub fn give(&self, frame: &mut Frame) {
        let mut newest = self.newest.lock().unwrap_or_else(PoisonError::into_inner);
        std::mem::swap(&mut newest.0, frame);
        newest.1 = true;
    }

    /// Takes the newest picture, if there is one that was not taken yet.
    pub fn take(&self, frame: &mut Frame) -> bool {
        let mut newest = self.newest.lock().unwrap_or_else(PoisonError::into_inner);
        let is_new = std::mem::take(&mut newest.1);
        if is_new {
            std::mem::swap(&mut newest.0, frame);
        }
        is_new
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_window_gets_the_newest_picture_once() {
        let exchange = Exchange::default();
        let (mut made, mut shown) = (Frame::default(), Frame::default());
        assert!(!exchange.take(&mut shown));
        for number in 1..=3 {
            made.number = number;
            exchange.give(&mut made);
        }
        assert!(exchange.take(&mut shown));
        assert_eq!(shown.number, 3);
        assert!(!exchange.take(&mut shown));
    }

    #[test]
    fn two_threads_never_see_half_a_picture() {
        let exchange = Exchange::default();
        std::thread::scope(|scope| {
            scope.spawn(|| {
                let mut frame = Frame::default();
                for number in 1..=20_000_u64 {
                    frame.number = number;
                    frame.rgba.clear();
                    frame.rgba.resize(64, number as u8);
                    exchange.give(&mut frame);
                }
            });
            let (mut frame, mut last) = (Frame::default(), 0);
            while last < 20_000 {
                if exchange.take(&mut frame) {
                    assert!(frame.number > last);
                    assert!(frame.rgba.iter().all(|byte| *byte == frame.number as u8));
                    last = frame.number;
                }
            }
        });
    }
}
