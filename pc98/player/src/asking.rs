// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! `pc98play --ask FILE` and `--message FILE`: a question or a message in a window of its own.

use std::time::Duration;

use pc98_contract::{
    control::{Question, exit},
    job::{Display, Drawing, Language, RomFiles, Shape, Window as Wishes},
};
use pc98_present::{
    Layer, Place, lost,
    sdl3::{
        event::{Event, WindowEvent},
        gamepad::GamepadButton,
        mouse::MouseButton,
    },
};

use crate::{
    app::panel_key,
    goodbye,
    pads::{Act, Pads},
    panel::{Answer, Dialog, Fit, Input, Lang},
    pointer::Pointer,
    roms, system, view,
};

/// Shows the question. `Ok(None)`: closed without an answer. When the desktop goes away, the program ends with the code
/// `closed`.
fn show(question: Question, closed: u8) -> Result<Option<u32>, String> {
    let wishes = Wishes {
        scale: None,
        shape: Shape::Square,
        fullscreen: false,
        smooth: false,
        display: Display::Auto,
        drawing: Drawing::Auto,
        language: Language::Auto,
    };
    system::catch_signals();
    view::prepare("pc98run", &question.title, wishes.display);
    let (sdl, video) = view::start()?;
    let font = roms::load(&RomFiles::default())?.font;
    let title = question.title.clone();
    let mut dialog = Dialog::new(question, Lang::choose(wishes.language, &view::locale()));
    let height = dialog.wanted_height().max(1) as u32;
    // The text is as large as in the window of a title, but the window needs only a part of the screen.
    let size = |room: (u32, u32)| {
        let scale = (room.0 * 4 / 5 / 640).min(room.1 * 4 / 5 / height.max(400)).max(1);
        (640 * scale, height * scale)
    };
    let mut view = view::View::open(&video, &title, &wishes, size, (640, height))?;
    goodbye::when_lost(move || closed);
    // Dropped before the window.
    let _watch = lost::when_lost(view.window(), goodbye::lost);
    view.show();
    let gamepads = sdl.gamepad().ok();
    let mut pads = Pads::default();
    let mut pointer = Pointer::default();
    let mut events = sdl.event_pump().map_err(|error| error.to_string())?;
    let (mut fit, mut stamp, mut must_draw) = (Fit::new(640, height as i32, height as i32), 0, true);
    loop {
        let real = view.size();
        let now = Fit::new(real.0 as i32, real.1 as i32, height as i32);
        if must_draw || now != fit {
            fit = now;
            stamp += 1;
            dialog.resize(fit.width, fit.height);
            let image = dialog.draw(&font);
            let (width, height) = fit.drawn();
            let layer = Layer {
                width: image.width as u32,
                height: image.height as u32,
                rgba: &image.rgba,
                stamp,
                place: Place { x: 0, y: 0, width: width as u32, height: height as u32 },
                smooth: (width as usize) < image.width,
            };
            must_draw = !view.draw(&[layer])?.1;
        }
        let first = events.wait_event_timeout(Duration::from_millis(100));
        if system::signals() > 0 {
            return Ok(None);
        }
        let mut waiting: Vec<_> = first.into_iter().collect();
        waiting.extend(events.poll_iter());
        let density = view.density();
        let point = |x: f32, y: f32| fit.point(x * density, y * density);
        for event in waiting {
            let mut inputs = Vec::new();
            match event {
                Event::Quit | Event::Window { win_event: WindowEvent::CloseRequested } => return Ok(None),
                Event::Window { .. } => {
                    must_draw = true;
                    // It may have moved.
                    pointer.rest();
                }
                Event::KeyDown { place, key, keymod, .. } => {
                    inputs.extend(panel_key(place, key).map(|key| Input::Key(key, keymod.shift())));
                }
                Event::MouseMotion { x, y, .. } if pointer.is_moved_to(x, y) => {
                    let (x, y) = point(x, y);
                    inputs.push(Input::Point { x, y });
                }
                Event::MouseButtonDown { mouse_btn: MouseButton::Left, x, y, .. } => {
                    let (x, y) = point(x, y);
                    inputs.push(Input::Press { x, y, other: false });
                }
                Event::MouseWheel { y, .. } if y != 0.0 => inputs.push(Input::Wheel(if y > 0.0 { -1 } else { 1 })),
                Event::GamepadAdded { which } => {
                    if let Some(Ok(pad)) = gamepads.as_ref().map(|gamepads| gamepads.open(which)) {
                        pads.add(pad);
                    }
                }
                Event::GamepadButtonDown { which, button } => inputs.extend(pad_input(&mut pads, which, button, true)),
                Event::GamepadButtonUp { which, button } => inputs.extend(pad_input(&mut pads, which, button, false)),
                _ => {}
            }
            for input in inputs {
                must_draw = true;
                match dialog.input(input) {
                    Some(Answer::Number(number)) => return Ok(Some(number)),
                    Some(Answer::Closed) => return Ok(None),
                    None => {}
                }
            }
        }
    }
}

fn pad_input(pads: &mut Pads, which: u32, button: GamepadButton, down: bool) -> Option<Input> {
    let acts = pads.button(which, button, down, pc98_contract::job::PadMode::Off, true);
    acts.into_iter().find_map(|act| if let Act::Panel(pad) = act { Some(Input::Pad(pad)) } else { None })
}

/// Shows a question and prints the number of the answer. Returns the exit code.
pub fn ask(question: Question) -> u8 {
    match show(question, exit::NO_ANSWER) {
        Ok(Some(number)) => {
            println!("{number}");
            exit::GOOD
        }
        Ok(None) => exit::NO_ANSWER,
        Err(error) => failed(&error),
    }
}

/// Shows a message until the user has read it. Returns the exit code.
pub fn message(question: Question) -> u8 {
    show(question, exit::GOOD).map_or_else(|error| failed(&error), |_| exit::GOOD)
}

fn failed(error: &str) -> u8 {
    eprintln!("pc98play: No window can be opened: {error}");
    exit::FAILED
}
