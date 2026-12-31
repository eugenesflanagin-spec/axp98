// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! A pointer that only rests where a window or the panel opens has chosen nothing.
//!
//! The desktop tells a new window where the pointer is, and that looks like a movement. Without this module, the row
//! under the pointer would take the focus from the usual answer, and Enter would give it.

/// So many points a pointer moves before it counts. A hand that only touches the mouse moves it less.
const FAR: f32 = 4.0;

/// Tells whether somebody moves the pointer.
#[derive(Debug, Clone, Copy, Default)]
pub struct Pointer {
    rests_at: Option<(f32, f32)>,
    is_used: bool,
}

impl Pointer {
    /// Something else lies under the pointer now: a window or the panel has opened, or the window has moved.
    pub fn rest(&mut self) {
        *self = Self::default();
    }

    /// The pointer is at this place of the window. True when somebody has moved it there.
    pub fn is_moved_to(&mut self, x: f32, y: f32) -> bool {
        let (left, top) = *self.rests_at.get_or_insert((x, y));
        self.is_used |= (x - left).hypot(y - top) >= FAR;
        self.is_used
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_a_real_movement_counts() {
        let mut pointer = Pointer::default();
        assert!(!pointer.is_moved_to(100.0, 100.0));
        assert!(!pointer.is_moved_to(100.0, 100.0));
        assert!(!pointer.is_moved_to(102.0, 99.0));
        assert!(pointer.is_moved_to(104.0, 100.0));
        // From then on every movement does.
        assert!(pointer.is_moved_to(104.5, 100.0));
        assert!(pointer.is_moved_to(100.0, 100.0));
        // The window has moved under it.
        pointer.rest();
        assert!(!pointer.is_moved_to(300.0, 20.0));
        assert!(pointer.is_moved_to(300.0, 30.0));
    }
}
