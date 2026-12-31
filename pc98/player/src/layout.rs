// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Where the picture lies in the window.

use pc98_contract::job::Shape;
use pc98_present::Place;

/// The size of a picture as people saw it, in points of the same kind. 200 rows have twice the height.
fn seen(width: usize, height: usize, shape: Shape) -> (f64, f64) {
    let (width, height) = (width.max(1) as f64, height.max(1) as f64);
    let height = if height <= 240.0 && width >= 512.0 { height * 2.0 } else { height };
    match shape {
        Shape::Square => (width, height),
        Shape::FourThree => (width, width * 0.75),
    }
}

/// The place of a picture in a window of this size, in the middle and with its right proportions.
///
/// With a `scale`, a point of the PC-98 is that many points of the screen large, as long as the window has room for it.
/// Without one, the picture is as large as the window.
pub fn place(window: (u32, u32), picture: (usize, usize), shape: Shape, scale: Option<u8>) -> Place {
    let (width, height) = seen(picture.0, picture.1, shape);
    let mut fits = (f64::from(window.0) / width).min(f64::from(window.1) / height);
    // With a desktop scaling such as 150 %, a window can have a point more than we wanted. A line of black there is
    // better than a picture whose points are not equal any more.
    if fits > 1.0 && (fits - fits.floor()) * width.max(height) < 3.0 {
        fits = fits.floor();
    }
    let scale = scale.map_or(fits, |scale| f64::from(scale).min(fits));
    let size = |points: f64, room: u32| ((points * scale).round() as u32).clamp(1, room.max(1));
    let (width, height) = (size(width, window.0), size(height, window.1));
    let middle = |room: u32, size: u32| (i64::from(room) - i64::from(size)).max(0) as i32 / 2;
    Place { x: middle(window.0, width), y: middle(window.1, height), width, height }
}

/// The largest whole multiple of the picture that fits into this room, at least 1.
pub fn whole_multiple(room: (u32, u32), picture: (usize, usize), shape: Shape) -> u8 {
    let (width, height) = seen(picture.0, picture.1, shape);
    (f64::from(room.0) / width).min(f64::from(room.1) / height).floor().clamp(1.0, 16.0) as u8
}

/// The size of a window that shows the picture this many times as large.
pub fn window_size(picture: (usize, usize), shape: Shape, scale: u8) -> (u32, u32) {
    let (width, height) = seen(picture.0, picture.1, shape);
    ((width * f64::from(scale)).round() as u32, (height * f64::from(scale)).round() as u32)
}

/// The scaling of a desktop. SDL works it out from sizes that are rounded, so it can be a little wrong. Wayland counts
/// it in parts of 120.
pub fn scaling(density: f32) -> f32 {
    if density.is_finite() { ((density * 120.0).round() / 120.0).clamp(0.25, 16.0) } else { 1.0 }
}

/// The size that a desktop with this scaling has to be told, so that the window has at least so many points.
pub fn for_desktop(real: u32, density: f32) -> u32 {
    // A small part, because the scaling is not exact either.
    ((f64::from(real) / f64::from(density) - 0.001).ceil() as u32).max(1)
}

/// The width of a window with this height, so that the picture fills it.
pub fn width_for(height: u32, picture: (usize, usize), shape: Shape) -> u32 {
    let seen = seen(picture.0, picture.1, shape);
    (f64::from(height) * seen.0 / seen.1).round() as u32
}

#[cfg(test)]
mod tests {
    use super::*;

    const USUAL: (usize, usize) = (640, 400);

    fn at(x: i32, y: i32, width: u32, height: u32) -> Place {
        Place { x, y, width, height }
    }

    #[test]
    fn square_points() {
        assert_eq!(place((1280, 800), USUAL, Shape::Square, None), at(0, 0, 1280, 800));
        // A full screen of another shape: black at the sides.
        assert_eq!(place((1920, 1080), USUAL, Shape::Square, None), at(96, 0, 1728, 1080));
        assert_eq!(place((1920, 1080), USUAL, Shape::Square, Some(2)), at(320, 140, 1280, 800));
        // There is no room for five.
        assert_eq!(place((1920, 1080), USUAL, Shape::Square, Some(5)), at(96, 0, 1728, 1080));
    }

    #[test]
    fn two_hundred_rows_have_twice_the_height() {
        for shape in [Shape::Square, Shape::FourThree] {
            let place = |height| place((1920, 1200), (640, height), shape, Some(2));
            assert_eq!(place(200), place(400));
        }
        assert_eq!(place((640, 480), (640, 480), Shape::Square, None), at(0, 0, 640, 480));
    }

    #[test]
    fn a_desktop_scaling_keeps_the_points_equal() {
        for density in [1.0, 1.1, 1.25, 4.0 / 3.0, 1.5, 1.7, 1.75, 2.0, 2.5, 3.0_f32] {
            for scale in 1..=4 {
                let real = window_size(USUAL, Shape::Square, scale);
                let window = [real.0, real.1].map(|real| (for_desktop(real, density) as f32 * density).round() as u32);
                let place = place((window[0], window[1]), USUAL, Shape::Square, None);
                assert_eq!((place.width, place.height), real, "{density} {scale} {window:?}");
            }
        }
        assert_eq!((scaling(961.0 / 640.0), scaling(1.0), scaling(2.0), scaling(f32::NAN)), (1.5, 1.0, 2.0, 1.0));
        assert_eq!(for_desktop(1280, 1.0), 1280);
        assert_eq!(for_desktop(0, 1.0), 1);
    }

    #[test]
    fn the_width_follows_the_shape() {
        assert_eq!(width_for(800, USUAL, Shape::Square), 1280);
        assert_eq!(width_for(800, USUAL, Shape::FourThree), 1067);
        assert_eq!(width_for(800, (640, 200), Shape::Square), 1280);
        assert_eq!(place((1067, 800), USUAL, Shape::FourThree, None), at(0, 0, 1067, 800));
    }

    #[test]
    fn four_to_three() {
        for height in [200, 400, 480] {
            assert_eq!(place((1920, 1080), (640, height), Shape::FourThree, None), at(240, 0, 1440, 1080));
        }
    }

    #[test]
    fn small_and_empty_windows() {
        assert_eq!(place((320, 200), USUAL, Shape::Square, None), at(0, 0, 320, 200));
        for window in [(0, 0), (1, 1), (0, 500), (500, 1)] {
            let place = place(window, USUAL, Shape::Square, None);
            assert!(place.width >= 1 && place.height >= 1);
            assert!(place.width <= window.0.max(1) && place.height <= window.1.max(1), "{window:?}");
        }
        assert!(place((800, 600), (0, 0), Shape::FourThree, None).width >= 1);
    }

    #[test]
    fn the_first_size() {
        let size = |room| {
            let scale = whole_multiple(room, USUAL, Shape::Square);
            (scale, window_size(USUAL, Shape::Square, scale))
        };
        assert_eq!(size((1920, 1040)), (2, (1280, 800)));
        assert_eq!(size((3840, 2100)), (5, (3200, 2000)));
        assert_eq!(size((600, 300)), (1, (640, 400)));
        assert_eq!(window_size(USUAL, Shape::FourThree, 2), (1280, 960));
        assert_eq!(whole_multiple((1920, 1040), USUAL, Shape::FourThree), 2);
    }
}
