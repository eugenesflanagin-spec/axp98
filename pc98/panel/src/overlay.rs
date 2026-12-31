// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! What lies over the picture while the program runs: the lights of the drives, and short notes that go away by
//! themselves.

use std::collections::VecDeque;

use pc98_contract::{control::DriveState, engine::Drive, text::Font};

use crate::{
    draw::{Area, Image, Shape, colour},
    letters::{width, wrap},
};

/// A light stays for this many seconds after the last access.
const LIGHT: f64 = 1.5;
/// A note stays for this many seconds, and longer for each column of its text.
const NOTE: f64 = 2.5;
const NOTE_COLUMN: f64 = 0.06;
/// So many notes are shown at once. More of them wait.
const NOTES: usize = 3;
/// What stands beside the lamp of each drive of [`Drive::ALL`].
const NAMES: [&str; 5] = ["1", "2", "H", "H", "CD"];
/// Space between the notes or lights and the edge of the picture.
const EDGE: i32 = 8;

/// The lights and notes.
#[derive(Debug, Clone, Default)]
pub(crate) struct Overlay {
    now: f64,
    /// For each drive of [`Drive::ALL`]: what it does, and since when it is idle.
    drives: [Option<(DriveState, f64)>; 5],
    notes: VecDeque<Note>,
}

#[derive(Debug, Clone)]
struct Note {
    text: String,
    /// When it goes away. `None` while it waits.
    until: Option<f64>,
}

impl Overlay {
    /// Shows a note. The same note is not shown twice.
    pub fn say(&mut self, text: String) {
        if !text.is_empty() && self.notes.iter().all(|note| note.text != text) {
            self.notes.push_back(Note { text, until: None });
            self.start_notes();
        }
    }

    fn start_notes(&mut self) {
        for note in self.notes.iter_mut().take(NOTES) {
            note.until.get_or_insert(self.now + NOTE + NOTE_COLUMN * width(&note.text) as f64);
        }
    }

    /// A drive begins or ends its work.
    pub fn drive(&mut self, drive: Drive, state: DriveState) -> bool {
        let light = &mut self.drives[drive as usize];
        let before = light.map(|(state, _)| state);
        // A drive that rests keeps the time since when it does, and one without a light stays without.
        if before != Some(state) && (before.is_some() || busy(state)) {
            *light = Some((state, self.now));
            return true;
        }
        false
    }

    /// The time in seconds of any steady clock. True when the picture changes.
    pub fn tick(&mut self, now: f64) -> bool {
        self.now = now;
        let before = (self.notes.len(), self.lit());
        self.notes.retain(|note| note.until.is_none_or(|until| until > now));
        self.start_notes();
        for drive in &mut self.drives {
            drive.take_if(|(state, since)| !busy(*state) && now - *since >= LIGHT);
        }
        before != (self.notes.len(), self.lit())
    }

    /// How many lamps are shown.
    fn lit(&self) -> usize {
        self.drives.iter().flatten().count()
    }

    /// What to draw. Empty when nothing is to be seen.
    pub fn shapes(&self, size: (i32, i32)) -> Vec<Shape> {
        let mut shapes = Vec::new();
        if self.lit() > 0 {
            self.lights(size, &mut shapes);
        }
        // The lower right corner always belongs to the lights, so that no note covers them and none jumps aside when a
        // drive begins to work.
        let room = size.0 - EDGE - lights_width(NAMES) - 8 - EDGE;
        let mut bottom = size.1 - EDGE;
        for note in self.notes.iter().take(NOTES).rev() {
            let lines = wrap(&note.text, ((room - 16) / 8).min(90) as usize);
            let columns = lines.iter().map(|line| width(line)).max().unwrap_or(0) as i32;
            let area =
                Area::new(EDGE, bottom - lines.len() as i32 * 18 - 8, columns * 8 + 16, lines.len() as i32 * 18 + 8);
            shapes.extend([Shape::Fill(area, colour::GROUND), Shape::Frame(area, colour::EDGE)]);
            for (line, y) in lines.into_iter().zip((area.y + 5..).step_by(18)) {
                shapes.push(Shape::Text { x: area.x + 8, y, text: line, colour: colour::INK, bold: false });
            }
            bottom = area.y - 4;
        }
        shapes
    }

    /// One lamp for each drive that worked lately, in the lower right corner: a name, and a lamp that shines while the
    /// drive works. Reading fills half of the lamp and writing all of it, so the colour is not needed.
    fn lights(&self, size: (i32, i32), shapes: &mut Vec<Shape>) {
        let seen: Vec<_> =
            self.drives.iter().zip(NAMES).filter_map(|(drive, name)| Some((drive.as_ref()?.0, name))).collect();
        let wide = lights_width(seen.iter().map(|(_, name)| *name));
        let area = Area::new(size.0 - EDGE - wide, size.1 - EDGE - 24, wide, 24);
        shapes.extend([Shape::Fill(area, colour::GROUND), Shape::Frame(area, colour::EDGE)]);
        let mut x = area.x + 8;
        for (state, name) in seen {
            let ink = if busy(state) { colour::INK } else { colour::SOFT };
            shapes.push(Shape::Text { x, y: area.y + 4, text: name.into(), colour: ink, bold: false });
            x += name.len() as i32 * 8 + 2;
            let lamp = Area::new(x, area.y + 7, 12, 10);
            shapes.push(Shape::Fill(lamp, colour::IDLE));
            match state {
                DriveState::Reading => shapes.push(Shape::Fill(Area::new(x, lamp.y + 5, 12, 5), colour::READS)),
                DriveState::Writing => shapes.push(Shape::Fill(lamp, colour::WRITES)),
                _ => {}
            }
            x += 22;
        }
    }

    /// The picture, or `None` when there is nothing to show.
    pub fn draw(&self, size: (i32, i32), font: Font) -> Option<Image> {
        let shapes = self.shapes(size);
        if shapes.is_empty() {
            return None;
        }
        let mut image = Image::clear(size.0 as usize, size.1 as usize);
        for shape in &shapes {
            image.draw(shape, font);
        }
        Some(image)
    }
}

/// The width of the box with the lights of these drives.
fn lights_width(names: impl IntoIterator<Item = &'static str>) -> i32 {
    names.into_iter().map(|name| name.len() as i32 * 8 + 24).sum::<i32>() + 6
}

fn busy(state: DriveState) -> bool {
    matches!(state, DriveState::Reading | DriveState::Writing)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::messages::{Kind, Lang, Table};

    fn texts(overlay: &Overlay) -> Vec<String> {
        let texts = overlay.shapes((640, 400)).into_iter().filter_map(|shape| match shape {
            Shape::Text { text, .. } => Some(text),
            _ => None,
        });
        texts.collect()
    }

    #[test]
    fn a_light_goes_out_some_time_after_the_last_access() {
        let mut overlay = Overlay::default();
        assert!(!overlay.tick(1.0));
        assert!(overlay.drive(Drive::Fdd1, DriveState::Reading));
        assert!(!overlay.drive(Drive::Fdd1, DriveState::Reading));
        assert!(!overlay.tick(60.0), "it reads for a long time");
        assert_eq!(texts(&overlay), ["1"]);
        assert!(overlay.drive(Drive::Fdd1, DriveState::Idle));
        overlay.drive(Drive::Cd, DriveState::Reading);
        assert!(!overlay.tick(61.0));
        assert_eq!(texts(&overlay), ["1", "CD"]);
        overlay.drive(Drive::Cd, DriveState::Idle);
        assert!(overlay.tick(61.6));
        assert_eq!(texts(&overlay), ["CD"]);
        assert!(overlay.tick(63.0));
        assert!(texts(&overlay).is_empty());
    }

    #[test]
    fn a_drive_that_reports_again_and_again_that_it_rests() {
        let mut overlay = Overlay::default();
        for tenth in 0..20 {
            overlay.tick(f64::from(tenth) / 10.0);
            assert!(!overlay.drive(Drive::Fdd1, DriveState::Idle), "it has never worked, so it has no light");
            assert!(overlay.shapes((640, 400)).is_empty());
        }
        assert!(overlay.drive(Drive::Fdd1, DriveState::Reading));
        for tenth in 20..60 {
            overlay.drive(Drive::Fdd1, DriveState::Idle);
            overlay.tick(f64::from(tenth) / 10.0);
        }
        assert!(overlay.shapes((640, 400)).is_empty(), "the light goes out");
    }

    #[test]
    fn notes_come_and_go() {
        let mut overlay = Overlay::default();
        for text in ["one", "two", "two", "three", "four"] {
            overlay.say(text.into());
        }
        assert_eq!(texts(&overlay), ["three", "two", "one"]);
        assert!(overlay.tick(NOTE + 0.2));
        assert_eq!(texts(&overlay), ["four", "three"]);
        assert!(overlay.tick(NOTE + 0.5));
        assert_eq!(texts(&overlay), ["four"]);
        assert!(overlay.tick(20.0));
        assert!(texts(&overlay).is_empty());
    }

    /// The lights tell "loading" from "waiting for you", so no note may lie over them, and none may jump when a drive
    /// begins to work.
    #[test]
    fn notes_and_lights_have_places_of_their_own() {
        let frames = |overlay: &Overlay, size| -> Vec<Area> {
            let frame = |shape| if let Shape::Frame(area, _) = shape { Some(area) } else { None };
            overlay.shapes(size).into_iter().filter_map(frame).collect()
        };
        for lang in Lang::ALL {
            let mut notes: Vec<_> = Table::built_in()
                .messages()
                .iter()
                .filter(|message| message.kind == Kind::Note)
                .map(|message| message.text.get(lang).to_owned())
                .collect();
            notes.sort_by_key(|text| std::cmp::Reverse(width(text)));
            for size in [(640, 400), (700, 433), (800, 600), (1279, 799), (2000, 1100)] {
                for first in 0..=notes.len() - NOTES {
                    let mut overlay = Overlay::default();
                    notes[first..first + NOTES].iter().for_each(|text| overlay.say(text.clone()));
                    let alone = frames(&overlay, size);
                    for drive in Drive::ALL {
                        overlay.drive(drive, DriveState::Reading);
                    }
                    let all = frames(&overlay, size);
                    assert_eq!(all.len(), NOTES + 1);
                    assert!(alone.iter().all(|note| all.contains(note)), "{lang:?}, {size:?}: a note jumps");
                    for (at, area) in all.iter().enumerate() {
                        assert!(Area::new(0, 0, size.0, size.1).contains(*area), "{lang:?}, {size:?}: {area:?}");
                        for other in &all[at + 1..] {
                            assert!(!area.meets(*other), "{lang:?}, {size:?}: {area:?} covers {other:?}");
                        }
                    }
                }
            }
        }
    }

    #[test]
    fn a_long_note_stays_inside_the_picture() {
        let mut overlay = Overlay::default();
        overlay.say("ディスク ".repeat(60));
        for shape in overlay.shapes((640, 400)) {
            if let Shape::Fill(area, _) = shape {
                assert!(Area::new(0, 0, 640, 400).contains(area), "{area:?}");
            }
        }
    }
}
