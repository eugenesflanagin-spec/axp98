// Copyright (C) 2026 by Eugene Flanagin. Licensed under BSD-3-Clause; see ../../../LICENSE.

//! The three ways of drawing give the same points at whole multiples.
//!
//! The software way is always tested, without any window system. The other two run only with `AXP98_TEST_DRAWING` set,
//! for example to `gpu,opengl`: otherwise a test could use the graphics card of whoever runs it.

use pc98_present::{Layer, Place, Presenter, Shot, Way, sdl3};

/// 32 colours in 8 x 4 points, all different.
fn picture() -> Vec<u8> {
    (0..32_u8).flat_map(|n| [n * 8, 255 - n * 8, (n % 5) * 50, 255]).collect()
}

fn layers<'a>(picture: &'a [u8], half: &'a [u8]) -> [Layer<'a>; 2] {
    [
        // Three times as large, away from the corner.
        Layer {
            width: 8,
            height: 4,
            rgba: picture,
            stamp: 1,
            place: Place { x: 5, y: 7, width: 24, height: 12 },
            smooth: false,
        },
        // White with half its strength, partly outside of the window.
        Layer {
            width: 1,
            height: 1,
            rgba: half,
            stamp: 1,
            place: Place { x: 26, y: -4, width: 60, height: 14 },
            smooth: false,
        },
    ]
}

/// The same on paper.
fn expected(picture: &[u8], width: u32, height: u32) -> Vec<u8> {
    let mut rgba = Vec::new();
    for y in 0..height as i32 {
        for x in 0..width as i32 {
            let (column, row) = ((x - 5).div_euclid(3), (y - 7).div_euclid(3));
            let mut point = [0, 0, 0, 255];
            if (0..8).contains(&column) && (0..4).contains(&row) {
                let at = (row * 8 + column) as usize * 4;
                point.copy_from_slice(&picture[at..at + 4]);
            }
            if x >= 26 && y < 10 {
                for part in &mut point[..3] {
                    *part = ((u32::from(*part) * 127 + 255 * 128) / 255) as u8;
                }
            }
            rgba.extend(point);
        }
    }
    rgba
}

/// Mixed points may differ by one or two steps, because every driver rounds in its own way.
fn compare(name: &str, shot: &Shot, picture: &[u8]) {
    let wanted = expected(picture, shot.width, shot.height);
    for (at, (have, want)) in shot.rgba.as_chunks::<4>().0.iter().zip(wanted.as_chunks::<4>().0).enumerate() {
        let (x, y) = (at as u32 % shot.width, at as u32 / shot.width);
        let slack = if x >= 26 && y < 10 { 2 } else { 0 };
        let near = have.iter().zip(want).all(|(have, want)| have.abs_diff(*want) <= slack);
        assert!(near, "{name}: point {x}, {y} is {have:?} and not {want:?}");
    }
}

#[test]
fn the_same_points_in_every_way() {
    let asked = std::env::var("AXP98_TEST_DRAWING").unwrap_or_default();
    if asked.is_empty() {
        sdl3::hint::set(sdl3::hint::VIDEO_DRIVER, "offscreen", true).unwrap();
    }
    let sdl = sdl3::init().unwrap();
    let video = sdl.video().unwrap();
    let mut window = video.window("test", 64, 48).build().unwrap();
    let (picture, half) = (picture(), [255, 255, 255, 128]);
    for (name, way) in [("software", Way::Software), ("opengl", Way::OpenGl), ("gpu", Way::Gpu)] {
        if way != Way::Software && !asked.split(',').any(|word| word == name) {
            eprintln!("{name}: not tested, because AXP98_TEST_DRAWING does not name it");
            continue;
        }
        let mut presenter = match Presenter::new(window, way, false) {
            Ok(presenter) => presenter,
            Err((_, error)) => panic!("{name}: {error}"),
        };
        println!("{name}: {} in {}", presenter.driver(), video.driver());
        assert_eq!(presenter.way(), way);
        let layers = layers(&picture, &half);
        let shot = presenter.shot(&layers).unwrap();
        assert_eq!((shot.width, shot.height), presenter.window().size_in_pixels());
        compare(name, &shot, &picture);
        // The window takes pictures, and the next shot is the same.
        for _ in 0..3 {
            presenter.draw(&layers).unwrap();
        }
        assert!(presenter.shot(&layers).unwrap() == shot, "{name}: the second shot differs");
        // Fewer layers, another size and another content of the same slot.
        let red = [255, 0, 0, 255];
        let all = Layer { place: Place { x: 0, y: 0, width: 64, height: 48 }, rgba: &red, stamp: 2, ..layers[1] };
        assert!(presenter.shot(&[all]).unwrap().rgba.as_chunks::<4>().0.iter().all(|point| *point == red), "{name}");
        window = presenter.into_window();
    }
}
