// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Stands in for the crate `pc98-panel`: one page with a list, in English, drawn with the font of the machine.

use std::{collections::VecDeque, path::PathBuf};

use pc98_contract::{
    control::{Command, DiskSize, DriveState, KeyAction, Medium, Question, Setting},
    engine::{Drive, EngineError},
    form::Word,
    job::{DiskSpeed, Job, KeyMode, Language, Model, PadMode, Shape, SoundBoard},
    text::{Font, Glyph, TextLayer},
};

use super::media::sjis;

/// The language of the texts.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Lang {
    /// English.
    En,
    /// Japanese. The texts here are English all the same.
    Ja,
}

impl Lang {
    /// The language of the setting, or of the desktop.
    pub fn choose(setting: Language, locale: &str) -> Self {
        match setting {
            Language::Japanese => Self::Ja,
            Language::Auto if locale.starts_with("ja") => Self::Ja,
            _ => Self::En,
        }
    }
}

/// Something that went wrong, in words for the user.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Trouble {
    /// The code of the message.
    pub code: String,
    /// Values for the places in the text.
    pub values: Vec<(String, String)>,
    /// What the system says about it.
    pub detail: String,
}

/// The texts of `messages.json` that this program uses, and what to do.
const MESSAGES: [(&str, &str, &str); 22] = [
    ("start-hint", "Tap {key} to change disks and settings.", ""),
    ("mouse-caught", "{title} - {key} frees the mouse", ""),
    ("no-sound", "No sound device was found. The title goes on without sound.", ""),
    ("sound-lost", "The sound device is gone. The title goes on.", ""),
    ("drawn-by-processor", "The graphics driver cannot be used, so the processor draws the picture.", ""),
    ("close-unsaved", "The title cannot be closed safely, because {disk} could not be saved.", ""),
    (
        "save-failed",
        "{disk} could not be saved. The changes are still in memory.",
        "Put the cause right, then try again.",
    ),
    ("not-bootable", "The disk in {drive} has nothing that can be started.", "Put in the start disk."),
    ("halted", "The program has stopped and cannot go on.", "Close the window and start the title again."),
    ("window-failed", "No window can be opened: {reason}", ""),
    ("job-wrong", "The start file of this title cannot be used: {reason}", ""),
    ("no-text", "The text on the screen cannot be read now.", ""),
    ("no-clipboard-text", "There is no text in the clipboard.", ""),
    ("no-such-drive", "This computer does not have that drive.", ""),
    ("drive-not-empty", "There is still a disk in the drive.", ""),
    ("bad-image", "This disk image is damaged or has another form than its name says.", ""),
    ("wrong-model", "The disk image is good, but the chosen computer cannot use it.", ""),
    ("bad-roms", "A font, a drum file or a part of the BIOS cannot be used.", ""),
    ("not-supported", "This is not possible with this computer yet.", ""),
    ("bad-state", "This quick save cannot be used.", ""),
    ("file", "A file could not be read.", ""),
    ("private-copy-only", "This kind of image can only be used with a private copy.", ""),
];

fn message(code: &str, values: &[(String, String)]) -> Option<(String, String)> {
    let (_, text, advice) = MESSAGES.iter().find(|(known, ..)| *known == code)?;
    let text =
        values.iter().fold((*text).to_owned(), |text, (name, value)| text.replace(&format!("{{{name}}}"), value));
    Some((text, (*advice).to_owned()))
}

impl Trouble {
    /// Trouble with a code and nothing else.
    pub fn new(code: &str) -> Self {
        Self { code: code.to_owned(), values: Vec::new(), detail: String::new() }
    }

    /// Trouble for which there is no message, only the words of the system.
    pub fn plain(detail: impl Into<String>) -> Self {
        Self { detail: detail.into(), ..Self::new("") }
    }

    /// Adds a value.
    pub fn with(mut self, name: &str, value: impl Into<String>) -> Self {
        self.values.push((name.to_owned(), value.into()));
        self
    }

    /// Adds the words of the system.
    pub fn because(mut self, detail: impl Into<String>) -> Self {
        self.detail = detail.into();
        self
    }

    /// What is the matter, what to do, and the words of the system.
    pub fn say(&self, _lang: Lang) -> [String; 3] {
        let (text, advice) =
            message(&self.code, &self.values).unwrap_or_else(|| ("That did not work.".into(), String::new()));
        [text, advice, self.detail.clone()]
    }
}

impl From<EngineError> for Trouble {
    fn from(error: EngineError) -> Self {
        Self::new(Word::word(error.kind)).because(error.reason)
    }
}

/// Everything that the panel shows.
#[derive(Debug, Clone, PartialEq)]
#[allow(missing_docs)]
pub struct Facts {
    pub title: String,
    pub model: Model,
    pub mhz: f64,
    pub engine: String,
    pub picture_hz: f64,
    pub board: SoundBoard,
    pub disks: Vec<DiskFact>,
    pub floppy_drives: [Option<Inside>; 2],
    pub cd: Option<Inside>,
    pub last_read: Option<Drive>,
    pub unsaved: Vec<String>,
    pub failed: Option<(String, String)>,
    pub sessions: Vec<Session>,
    pub quick_save: bool,
    pub settings: Settings,
    pub key_places: Vec<(u8, String)>,
    pub held: Vec<u8>,
    pub controllers: Vec<String>,
    pub screen: Option<TextLayer>,
    pub clipboard: Option<String>,
    pub report_file: Option<PathBuf>,
    pub locale: String,
}

/// A floppy of the title.
#[derive(Debug, Clone, PartialEq, Eq)]
#[allow(missing_docs)]
pub struct DiskFact {
    pub number: u32,
    pub label: String,
    pub protect: bool,
    pub size: Option<DiskSize>,
}

/// A disk in a drive.
#[derive(Debug, Clone, PartialEq, Eq)]
#[allow(missing_docs)]
pub struct Inside {
    pub number: Option<u32>,
    pub label: String,
    pub protect: bool,
}

/// An earlier session.
#[derive(Debug, Clone, PartialEq, Eq)]
#[allow(missing_docs)]
pub struct Session {
    pub name: String,
    pub label: String,
}

/// The settings that can change while the title runs.
#[derive(Debug, Clone, PartialEq, Eq)]
#[allow(missing_docs)]
pub struct Settings {
    pub scale: Option<u8>,
    pub shape: Shape,
    pub fullscreen: bool,
    pub smooth: bool,
    pub language: Language,
    pub volume: u8,
    pub disk: DiskSpeed,
    pub keys: KeyMode,
    pub panel_key: String,
    pub pad: PadMode,
}

impl Settings {
    /// Takes over a changed setting.
    pub fn set(&mut self, setting: &Setting) {
        match setting.clone() {
            Setting::Scale(scale) => self.scale = scale,
            Setting::Shape(shape) => self.shape = shape,
            Setting::Fullscreen(flag) => self.fullscreen = flag,
            Setting::Smooth(flag) => self.smooth = flag,
            Setting::Language(language) => self.language = language,
            Setting::Volume(volume) => self.volume = volume,
            Setting::Disk(speed) => self.disk = speed,
            Setting::Keys(mode) => self.keys = mode,
            Setting::PanelKey(key) => self.panel_key = key,
            Setting::Pad(mode) => self.pad = mode,
        }
    }
}

impl Facts {
    /// The facts at the start of a job.
    pub fn from_job(job: &Job) -> Self {
        let inside = |drive| {
            let floppy = job.floppies.iter().find(|floppy| floppy.drive == Some(drive))?;
            Some(Inside { number: Some(floppy.number), label: floppy.label.clone(), protect: floppy.protect })
        };
        let disks = job.floppies.iter().map(|floppy| DiskFact {
            number: floppy.number,
            label: floppy.label.clone(),
            protect: floppy.protect,
            size: None,
        });
        Self {
            title: job.title.name.clone(),
            model: job.machine.model,
            mhz: job.machine.mhz.unwrap_or_default(),
            engine: String::new(),
            picture_hz: 56.42,
            board: job.sound.board,
            disks: disks.collect(),
            floppy_drives: [inside(Drive::Fdd1), inside(Drive::Fdd2)],
            cd: job.cd.as_ref().map(|cd| Inside { number: None, label: cd.label.clone(), protect: true }),
            last_read: None,
            unsaved: Vec::new(),
            failed: None,
            sessions: Vec::new(),
            quick_save: false,
            settings: Settings {
                scale: job.window.scale,
                shape: job.window.shape,
                fullscreen: job.window.fullscreen,
                smooth: job.window.smooth,
                language: job.window.language,
                volume: job.sound.volume,
                disk: job.machine.disk,
                keys: job.input.keys,
                panel_key: job.input.panel_key.clone(),
                pad: job.input.pad,
            },
            key_places: Vec::new(),
            held: Vec::new(),
            controllers: Vec::new(),
            screen: None,
            clipboard: None,
            report_file: None,
            locale: String::new(),
        }
    }

    /// Takes over what a command has done, as far as the command itself tells it.
    pub fn did(&mut self, command: &Command) {
        match command {
            Command::Set(setting) => self.settings.set(setting),
            Command::QuickSave => self.quick_save = true,
            Command::Key { key, action: KeyAction::Down } if !self.held.contains(key) => self.held.push(*key),
            Command::Key { key, action: KeyAction::Up } => self.held.retain(|held| held != key),
            _ => {}
        }
    }
}

/// Something that a person does.
#[derive(Debug, Clone, PartialEq)]
#[allow(missing_docs)]
pub enum Input {
    Key(Key, bool),
    PanelKey { down: bool },
    Toggle,
    Point { x: i32, y: i32 },
    Press { x: i32, y: i32, other: bool },
    Wheel(i32),
    Pad(Pad),
}

/// A key inside the panel.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[allow(missing_docs)]
pub enum Key {
    Up,
    Down,
    Left,
    Right,
    Home,
    End,
    PageUp,
    PageDown,
    Enter,
    Escape,
    Tab,
    Digit(u8),
    Letter(char),
}

/// A button of a controller, by what it does here.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[allow(missing_docs)]
pub enum Pad {
    Up,
    Down,
    Left,
    Right,
    Go,
    Back,
    Other,
    Drive,
}

/// How a command ended.
#[derive(Debug, Clone, PartialEq)]
pub enum Outcome {
    /// It was carried out.
    Done,
    /// It was not, and nothing has changed.
    Refused(Trouble),
    /// The user has changed his mind.
    Cancelled,
}

/// A picture with opacity.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Image {
    /// Points in a row.
    pub width: usize,
    /// Rows.
    pub height: usize,
    /// Red, green, blue, opacity.
    pub rgba: Vec<u8>,
}

const GROUND: [u8; 4] = [16, 24, 44, 255];
const SHADE: [u8; 4] = [0, 0, 0, 150];
const BAR: [u8; 4] = [38, 58, 106, 255];
const INK: [u8; 4] = [240, 244, 250, 255];
const FOCUS: [u8; 4] = [255, 214, 92, 255];
const ROW: usize = 18;

impl Image {
    fn new(width: usize, height: usize, colour: [u8; 4]) -> Self {
        Self { width, height, rgba: colour.repeat(width * height) }
    }

    fn fill(&mut self, x: usize, y: usize, width: usize, height: usize, colour: [u8; 4]) {
        for row in y..(y + height).min(self.height) {
            let start = (row * self.width + x.min(self.width)) * 4;
            let end = (row * self.width + (x + width).min(self.width)) * 4;
            self.rgba[start..end].as_chunks_mut::<4>().0.fill(colour);
        }
    }

    fn text(&mut self, mut x: usize, y: usize, text: &str, colour: [u8; 4], font: Font) {
        let (bytes, _) = sjis::encode_text(text, b'?');
        let mut bytes = bytes.into_iter();
        while let Some(byte) = bytes.next() {
            let glyphs = match byte {
                0x81..=0x9F | 0xE0..=0xFC => {
                    let jis = bytes.next().and_then(|trail| pc98_contract::text::jis_from_shift_jis(byte, trail));
                    vec![jis.map(Glyph::Left), jis.map(Glyph::Right)]
                }
                _ => vec![Some(Glyph::Half(byte))],
            };
            for glyph in glyphs {
                if let Some(lines) = glyph.and_then(|glyph| font.glyph(glyph)) {
                    for (row, line) in lines.iter().enumerate() {
                        for column in (0..8).filter(|column| line & (0x80 >> column) != 0) {
                            self.fill(x + column, y + row, 1, 1, colour);
                        }
                    }
                }
                x += 8;
            }
        }
    }
}

/// Cuts a text into lines of so many letters, at spaces.
fn wrap(text: &str, room: usize) -> Vec<String> {
    let mut lines = Vec::new();
    for part in text.lines() {
        let mut line = String::new();
        for word in part.split(' ') {
            if !line.is_empty() && line.chars().count() + word.chars().count() >= room {
                lines.push(std::mem::take(&mut line));
            }
            if !line.is_empty() {
                line.push(' ');
            }
            line.push_str(word);
        }
        lines.push(line);
    }
    lines
}

/// How the picture of the panel fits into the window.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Fit {
    /// Points of the panel in a row.
    pub width: i32,
    /// Rows.
    pub height: i32,
    window: (i32, i32),
    scale: i32,
}

impl Fit {
    /// For a window of this size.
    pub fn new(window_width: i32, window_height: i32, least_height: i32) -> Self {
        let window = (window_width.max(1), window_height.max(1));
        let scale = (window.0 / 640).min(window.1 / least_height.max(1));
        if scale == 0 {
            return Self { width: 640, height: least_height, window, scale: 0 };
        }
        let points = |points: i32| (points + scale - 1) / scale;
        Self { width: points(window.0), height: points(window.1), window, scale }
    }

    /// Where to draw the picture: width and height in points of the screen, from the upper left corner.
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

/// The first line of the text.
const TEXT: usize = 30;
/// So many answers can be seen in any case. A long text gets the rest of the page.
const LEAST: usize = 5;

/// A list of answers with a title and a text.
#[derive(Debug, Clone)]
struct Page<A> {
    title: String,
    text: String,
    rows: Vec<(String, A)>,
    focus: usize,
    /// The first answer that can be seen, when there is no room for all.
    first: usize,
}

/// Where the parts of a page are.
struct Places {
    text: Vec<String>,
    /// The first answer.
    top: usize,
    /// So many answers can be seen.
    shown: usize,
}

impl<A: Clone> Page<A> {
    fn places(&self, (width, height): (i32, i32)) -> Places {
        let mut text = wrap(&self.text, width as usize / 8 - 4);
        let room = (height as usize).saturating_sub(TEXT + ROW / 2) / ROW;
        let most = room.saturating_sub(self.rows.len().min(LEAST)).max(1);
        if text.len() > most {
            text.truncate(most);
            text[most - 1] = "...".into();
        }
        let shown = room.saturating_sub(text.len()).clamp(1, self.rows.len().max(1));
        Places { top: TEXT + text.len() * ROW + ROW / 2, text, shown }
    }

    /// Moves the list so that the answer in focus can be seen.
    fn settle(&mut self, size: (i32, i32)) {
        let shown = self.places(size).shown;
        let last = self.rows.len().saturating_sub(shown);
        self.first = self.first.min(self.focus).max((self.focus + 1).saturating_sub(shown)).min(last);
    }

    fn step(&mut self, by: isize) {
        self.focus = (self.focus as isize + by).rem_euclid(self.rows.len().max(1) as isize) as usize;
    }

    /// The keys that go through a list. False for all others.
    fn walk(&mut self, input: &Input, size: (i32, i32)) -> bool {
        let (page, end) = (self.places(size).shown, self.rows.len().saturating_sub(1));
        match input {
            Input::Key(Key::Up, _) | Input::Pad(Pad::Up) | Input::Wheel(i32::MIN..=-1) => self.step(-1),
            Input::Key(Key::Down | Key::Tab, _) | Input::Pad(Pad::Down) | Input::Wheel(1..) => self.step(1),
            Input::Key(Key::Home, _) => self.focus = 0,
            Input::Key(Key::End, _) => self.focus = end,
            Input::Key(Key::PageUp, _) => self.focus = self.focus.saturating_sub(page),
            Input::Key(Key::PageDown, _) => self.focus = (self.focus + page).min(end),
            Input::Point { y, .. } => self.focus = self.under(*y, size).unwrap_or(self.focus),
            _ => return false,
        }
        self.settle(size);
        true
    }

    fn under(&self, y: i32, size: (i32, i32)) -> Option<usize> {
        let places = self.places(size);
        let row = usize::try_from(y).ok()?.checked_sub(places.top)? / ROW;
        (row < places.shown && self.first + row < self.rows.len()).then_some(self.first + row)
    }

    fn draw(&self, size: (i32, i32), ground: [u8; 4], font: Font) -> Image {
        let mut image = Image::new(size.0 as usize, size.1 as usize, ground);
        let (width, places) = (image.width, self.places(size));
        image.fill(0, 0, width, 24, BAR);
        image.text(16, 4, &self.title, INK, font);
        // The picture of the title would shine through the letters.
        image.fill(0, 24, width, places.top - 24, GROUND);
        for (row, line) in places.text.iter().enumerate() {
            image.text(16, TEXT + row * ROW, line, INK, font);
        }
        for (row, (at, (label, _))) in self.rows.iter().enumerate().skip(self.first).take(places.shown).enumerate() {
            let y = places.top + row * ROW;
            let (paper, ink) = if at == self.focus { (FOCUS, GROUND) } else { (BAR, INK) };
            image.fill(12, y, width - 24, ROW - 2, paper);
            image.text(16, y, label, ink, font);
            let more = match row {
                0 if self.first > 0 => format!(" {} more above ", self.first),
                _ if row + 1 == places.shown && at + 1 < self.rows.len() => {
                    format!(" {} more below ", self.rows.len() - at - 1)
                }
                _ => continue,
            };
            let left = width - 16 - more.len() * 8;
            image.fill(left, y, more.len() * 8, ROW - 2, paper);
            image.text(left, y, &more, ink, font);
        }
        image
    }
}

/// A command that waits for its turn, and what the user hears afterwards.
type Step = (Command, String);

/// The panel of a running title.
#[derive(Debug, Clone)]
pub struct Panel {
    /// What the panel knows. The window program keeps it up to date.
    pub facts: Facts,
    size: (i32, i32),
    open: bool,
    /// A message or a question in place of the list.
    asked: Option<Page<Option<Command>>>,
    focus: usize,
    first: usize,
    held: Option<bool>,
    queue: VecDeque<Step>,
    waiting: Option<Step>,
    notes: Vec<(String, Option<f64>)>,
    lights: [Option<DriveState>; 5],
    now: f64,
}

impl Panel {
    /// A closed panel.
    pub fn new(facts: Facts) -> Self {
        Self {
            facts,
            size: (640, 400),
            open: false,
            asked: None,
            focus: 0,
            first: 0,
            held: None,
            queue: VecDeque::new(),
            waiting: None,
            notes: Vec::new(),
            lights: [None; 5],
            now: 0.0,
        }
    }

    /// The size of the picture in points of the panel.
    pub fn resize(&mut self, width: i32, height: i32) {
        self.size = (width.clamp(640, 1 << 14), height.clamp(400, 1 << 14));
    }

    /// True while the panel is open, and the machine has to stand still.
    pub fn is_open(&self) -> bool {
        self.open
    }

    /// True when keys belong to the panel and not to the program.
    pub fn takes_keys(&self) -> bool {
        self.open || self.held.is_some()
    }

    /// The language of the texts.
    pub fn lang(&self) -> Lang {
        Lang::choose(self.facts.settings.language, &self.facts.locale)
    }

    /// The name of a drive.
    pub fn drive_name(&self, drive: Drive) -> &'static str {
        match drive {
            Drive::Fdd1 => "drive 1",
            Drive::Fdd2 => "drive 2",
            Drive::Cd => "the CD drive",
            Drive::Hdd1 | Drive::Hdd2 => "the hard disk",
        }
    }

    /// A note over the picture. It goes away by itself.
    pub fn note(&mut self, text: &str) {
        if self.notes.iter().all(|(note, _)| note != text) {
            self.notes.push((text.to_owned(), None));
        }
    }

    /// The note with this code.
    pub fn note_code(&mut self, code: &str, values: &[(&str, &str)]) {
        let values: Vec<_> = values.iter().map(|(name, value)| ((*name).to_owned(), (*value).to_owned())).collect();
        if let Some((text, _)) = message(code, &values) {
            self.note(&text);
        }
    }

    /// A drive works or stops working. True when the picture changes.
    pub fn drive(&mut self, drive: Drive, state: DriveState) -> bool {
        let busy = matches!(state, DriveState::Reading | DriveState::Writing);
        if busy && drive.is_floppy() {
            self.facts.last_read = Some(drive);
        }
        let light = busy.then_some(state);
        let changed = self.lights[drive as usize] != light;
        self.lights[drive as usize] = light;
        changed && !self.open
    }

    /// The time in seconds. True when the picture changes.
    pub fn tick(&mut self, now: f64) -> bool {
        self.now = now;
        let before = self.notes.len();
        let mut fresh = false;
        for (_, until) in &mut self.notes {
            fresh |= until.is_none();
            until.get_or_insert(now + 5.0);
        }
        self.notes.retain(|(_, until)| until.is_none_or(|until| until > now));
        (fresh || before != self.notes.len()) && !self.open
    }

    /// Shows a stop. The panel opens for it.
    pub fn tell(&mut self, trouble: &Trouble) {
        self.ask(trouble, vec![("OK".into(), None)]);
    }

    /// The window cannot be closed because a disk could not be saved. Asks what to do.
    pub fn cannot_close(&mut self, trouble: &Trouble) {
        let disk = trouble.values.iter().find(|(name, _)| name == "disk").map_or("a disk", |(_, disk)| disk);
        let question = Trouble::new("close-unsaved").with("disk", disk).because(&*trouble.detail);
        let quit = |lose_changes| Some(Command::Quit { lose_changes });
        let choices = [("Try again", quit(false)), ("Go on with the title", None), ("Close and lose it", quit(true))];
        self.ask(&question, choices.map(|(label, act)| (label.to_owned(), act)).into());
    }

    fn ask(&mut self, trouble: &Trouble, rows: Vec<(String, Option<Command>)>) {
        self.open = true;
        let text = trouble.say(self.lang()).join("\n");
        self.asked =
            Some(Page { title: self.facts.title.clone(), text: text.trim_end().into(), rows, focus: 0, first: 0 });
    }

    /// Takes over what a command has done that did not come from the panel.
    pub fn did(&mut self, command: &Command) {
        self.facts.did(command);
        if let Command::Panel { open } = command {
            self.open = *open;
            self.asked = None;
            (self.focus, self.first) = (0, 0);
        }
    }

    /// The answer to the command that came out last. Returns the next one, if there is one.
    pub fn answer(&mut self, outcome: Outcome) -> Option<Command> {
        let (command, after) = self.waiting.take()?;
        match outcome {
            Outcome::Done => {
                self.did(&command);
                if !after.is_empty() {
                    self.note(&after);
                }
            }
            Outcome::Refused(trouble) => {
                self.queue.clear();
                match command {
                    Command::Quit { .. } if trouble.code == "save-failed" => self.cannot_close(&trouble),
                    _ => self.tell(&trouble),
                }
            }
            Outcome::Cancelled => self.queue.clear(),
        }
        self.next()
    }

    /// Forgets that the panel key is held.
    pub fn let_go(&mut self) {
        self.held = None;
    }

    fn next(&mut self) -> Option<Command> {
        if self.waiting.is_none() {
            self.waiting = self.queue.pop_front();
            return self.waiting.as_ref().map(|(command, _)| command.clone());
        }
        None
    }

    fn give(&mut self, command: Command, after: &str) {
        self.queue.push_back((command, after.to_owned()));
    }

    /// A disk goes into the drive that was read last, or into the other one.
    fn insert(&mut self, number: u32, other: bool) {
        let last = self.facts.last_read.unwrap_or(Drive::Fdd1);
        let swapped = if last == Drive::Fdd1 { Drive::Fdd2 } else { Drive::Fdd1 };
        let (drive, from) = if other { (swapped, last) } else { (last, swapped) };
        if self.facts.disks.iter().any(|disk| disk.number == number) {
            if self.facts.floppy_drives[from as usize].as_ref().is_some_and(|inside| inside.number == Some(number)) {
                self.give(Command::Eject { drive: from }, "");
            }
            let after = format!("Disk {number} is in {}.", self.drive_name(drive));
            self.give(Command::Insert { drive, disk: Medium::Number(number) }, &after);
            if self.open {
                self.give(Command::Panel { open: false }, "");
            }
        }
    }

    /// The page for the size of the moment.
    fn page(&self) -> Page<Option<Command>> {
        let mut page = self.asked.clone().unwrap_or_else(|| self.list());
        page.settle(self.size);
        page
    }

    fn list(&self) -> Page<Option<Command>> {
        let facts = &self.facts;
        let settings = &facts.settings;
        let inside = |drive: usize| {
            facts.floppy_drives[drive].as_ref().map_or("empty".to_owned(), |inside| match inside.number {
                Some(number) => format!("disk {number}, {}", inside.label),
                None => inside.label.clone(),
            })
        };
        let text = format!("Drive 1: {}\nDrive 2: {}\nThe program is waiting.", inside(0), inside(1));
        let mut rows = vec![("Go on".to_owned(), Some(Command::Panel { open: false }))];
        for disk in facts.disks.iter().take(9) {
            rows.push((format!("{}  {}", disk.number, disk.label), None));
        }
        let set = |label: String, setting| (label, Some(Command::Set(setting)));
        for drive in [Drive::Fdd1, Drive::Fdd2] {
            if facts.floppy_drives[drive as usize].is_some() {
                rows.push((format!("Take the disk out of {}", self.drive_name(drive)), Some(Command::Eject { drive })));
            }
            rows.push((format!("Add a disk image to {}", self.drive_name(drive)), Some(Command::AddDisk { drive })));
        }
        let now = if settings.fullscreen { "on" } else { "off" };
        rows.push(set(format!("Full screen: {now}"), Setting::Fullscreen(!settings.fullscreen)));
        let shape = if settings.shape == Shape::Square { Shape::FourThree } else { Shape::Square };
        rows.push(set(format!("Shape: {}", settings.shape.word()), Setting::Shape(shape)));
        rows.push(("Copy the text on the screen".into(), Some(Command::Copy)));
        if let Some(text) = facts.clipboard.as_ref().filter(|text| !text.is_empty()) {
            rows.push(("Type the text of the clipboard".into(), Some(Command::Paste { text: text.clone() })));
        }
        rows.push(("Quick save, until the window closes".into(), Some(Command::QuickSave)));
        if facts.quick_save {
            rows.push(("Back to the quick save".into(), Some(Command::QuickLoad)));
        }
        Page { title: facts.title.clone(), text, rows, focus: self.focus, first: self.first }
    }

    fn choose(&mut self, row: usize, other: bool) {
        let Some((label, act)) = self.page().rows.get(row).cloned() else { return };
        let asked = self.asked.take().is_some();
        match act {
            Some(command) => {
                let after = if matches!(command, Command::Panel { .. }) { "" } else { "Done." };
                self.give(command, after);
            }
            None if asked => self.give(Command::Panel { open: false }, ""),
            None => {
                let number = label.split(' ').next().and_then(|number| number.parse().ok());
                self.insert(number.unwrap_or_default(), other);
            }
        }
    }

    /// Takes an input. Returns a command when one has to be carried out.
    pub fn input(&mut self, input: Input) -> Option<Command> {
        if let Input::PanelKey { down } = input {
            if down {
                self.held.get_or_insert(false);
            } else if self.held.take() == Some(false) && self.waiting.is_none() {
                self.give(Command::Panel { open: !self.open }, "");
            }
            return self.next();
        }
        if let Some(used) = &mut self.held
            && !matches!(input, Input::Point { .. })
        {
            *used = true;
        }
        if self.waiting.is_some() {
            return None;
        }
        let mut page = self.page();
        match input {
            Input::Toggle => self.give(Command::Panel { open: !self.open }, ""),
            Input::Key(Key::Digit(digit), other) if self.asked.is_none() && self.takes_keys() => {
                self.insert(digit.into(), other);
            }
            _ if !self.open => {}
            Input::Key(Key::Digit(digit), _) => self.choose(usize::from(digit).wrapping_sub(1), false),
            Input::Key(Key::Enter, other) => self.choose(page.focus, other),
            Input::Pad(Pad::Go) => self.choose(page.focus, false),
            Input::Pad(Pad::Other) => self.choose(page.focus, true),
            Input::Key(Key::Escape, _) | Input::Pad(Pad::Back) => self.give(Command::Panel { open: false }, ""),
            Input::Press { y, other, .. } => {
                if let Some(row) = page.under(y, self.size) {
                    self.choose(row, other);
                }
            }
            input => _ = page.walk(&input, self.size),
        }
        if let Some(asked) = &mut self.asked {
            (asked.focus, asked.first) = (page.focus, page.first);
        } else {
            (self.focus, self.first) = (page.focus, page.first);
        }
        self.next()
    }

    /// The picture that lies over the picture of the program. `None` when there is nothing to lay over.
    pub fn draw(&self, font: &[u8]) -> Option<Image> {
        let font = Font::new(font)?;
        let (width, height) = self.size;
        if self.open {
            return Some(self.page().draw((width, height), SHADE, font));
        }
        if self.notes.is_empty() && self.lights.iter().all(Option::is_none) {
            return None;
        }
        let mut image = Image::new(width as usize, height as usize, [0; 4]);
        let (width, height) = (image.width, image.height);
        for (row, (note, _)) in self.notes.iter().take(3).enumerate() {
            image.fill(8, 8 + row * 20, (note.chars().count() + 2) * 8, 18, GROUND);
            image.text(16, 9 + row * 20, note, INK, font);
        }
        for (place, light) in self.lights.iter().enumerate() {
            let colour = match light {
                Some(DriveState::Writing) => [255, 150, 70, 255],
                Some(_) => [96, 230, 130, 255],
                None => continue,
            };
            image.fill(width - 16 * (5 - place) - 4, height - 12, 12, 6, colour);
        }
        Some(image)
    }
}

/// How a question ended.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Answer {
    /// The number of the answer, from 1. A message ends with 1.
    Number(u32),
    /// Closed without an answer.
    Closed,
}

/// A question or a message in a window of its own.
#[derive(Debug, Clone)]
pub struct Dialog {
    page: Page<u32>,
    size: (i32, i32),
}

impl Dialog {
    /// Makes the dialog. The default answer is in focus.
    pub fn new(question: Question, _lang: Lang) -> Self {
        let rows: Vec<_> = if question.choices.is_empty() {
            vec![("OK".to_owned(), 1)]
        } else {
            question.choices.into_iter().zip(1..).collect()
        };
        let focus = (question.default as usize).saturating_sub(1).min(rows.len() - 1);
        Self { page: Page { title: question.title, text: question.text, rows, focus, first: 0 }, size: (640, 400) }
    }

    /// The height that shows everything for a width of 640.
    pub fn wanted_height(&self) -> i32 {
        let places = self.page.places((640, 1 << 14));
        ((places.top + self.page.rows.len() * ROW + 12) as i32).clamp(200, 640)
    }

    /// The size of the picture in points.
    pub fn resize(&mut self, width: i32, height: i32) {
        self.size = (width.clamp(640, 1 << 14), height.clamp(200, 1 << 14));
        self.page.settle(self.size);
    }

    /// Takes an input. Returns the answer when there is one.
    pub fn input(&mut self, input: Input) -> Option<Answer> {
        let chosen = match input {
            Input::Key(Key::Digit(digit), _) => usize::from(digit).checked_sub(1),
            Input::Key(Key::Enter, _) | Input::Pad(Pad::Go) => Some(self.page.focus),
            Input::Press { y, other: false, .. } => self.page.under(y, self.size),
            Input::Key(Key::Escape, _) | Input::Pad(Pad::Back) => return Some(Answer::Closed),
            input => {
                self.page.walk(&input, self.size);
                None
            }
        };
        chosen.and_then(|row| self.page.rows.get(row)).map(|(_, number)| Answer::Number(*number))
    }

    /// The picture. It covers the whole window.
    pub fn draw(&self, font: &[u8]) -> Image {
        match Font::new(font) {
            Some(font) => self.page.draw(self.size, GROUND, font),
            None => Image::new(self.size.0 as usize, self.size.1 as usize, GROUND),
        }
    }
}

/// The text screen of the program.
pub mod screen {
    use pc98_contract::text::{Cell, Glyph, TextLayer};

    use super::sjis;

    /// The rows as Unicode text without spaces at the end. The place after a left half is its right half, whatever
    /// stands there.
    pub fn lines(layer: &TextLayer) -> Vec<String> {
        let line = |row: &[Cell]| {
            let mut line = String::new();
            let mut cells = row.iter();
            while let Some(cell) = cells.next() {
                let letter = match cell.glyph() {
                    Glyph::Half(code) => sjis::half(code),
                    Glyph::Left(jis) | Glyph::Right(jis) => {
                        cells.next();
                        sjis::from_jis(jis)
                    }
                };
                line.push(letter.unwrap_or(' '));
            }
            line.truncate(line.trim_end().len());
            line
        };
        layer.rows().map(line).collect()
    }
}

#[cfg(test)]
mod tests {
    use pc98_contract::{
        job::{BootDevice, Title},
        text::Cell,
    };

    use super::*;

    fn panel() -> Panel {
        let title = Title { id: "a".into(), name: "A title".into(), app_id: "pc98run".into() };
        let mut facts = Facts::from_job(&Job::new(title, "/t".into(), Model::Pc9801Ra, BootDevice::Fdd1));
        for number in 1..=3 {
            facts.disks.push(DiskFact { number, label: format!("Disk {number}"), protect: false, size: None });
        }
        Panel::new(facts)
    }

    #[test]
    fn a_tap_opens_and_closes() {
        let mut panel = panel();
        for open in [true, false] {
            assert_eq!(panel.input(Input::PanelKey { down: true }), None);
            assert_eq!(panel.input(Input::PanelKey { down: false }), Some(Command::Panel { open }));
            assert_eq!(panel.answer(Outcome::Done), None);
            assert_eq!(panel.is_open(), open);
        }
    }

    #[test]
    fn a_digit_changes_the_disk_without_the_panel() {
        let mut panel = panel();
        panel.facts.last_read = Some(Drive::Fdd2);
        assert_eq!(panel.input(Input::Key(Key::Digit(3), false)), None);
        panel.input(Input::PanelKey { down: true });
        let insert = |drive| Some(Command::Insert { drive, disk: Medium::Number(3) });
        assert_eq!(panel.input(Input::Key(Key::Digit(3), false)), insert(Drive::Fdd2));
        assert_eq!(panel.answer(Outcome::Done), None);
        assert_eq!(panel.input(Input::Key(Key::Digit(3), true)), insert(Drive::Fdd1));
        panel.answer(Outcome::Done);
        assert_eq!(panel.input(Input::PanelKey { down: false }), None);
        assert!(!panel.is_open());
    }

    #[test]
    fn a_disk_that_cannot_be_saved_leads_to_a_question() {
        let mut panel = panel();
        panel.cannot_close(&Trouble::new("save-failed").with("disk", "Disk 1"));
        assert!(panel.is_open());
        assert_eq!(panel.input(Input::Key(Key::Digit(3), false)), Some(Command::Quit { lose_changes: true }));
    }

    #[test]
    fn a_long_question_can_be_used() {
        let ask = |text: &str, answers: u32| {
            let mut dialog = Dialog::new(
                Question {
                    title: "A title".into(),
                    text: text.into(),
                    choices: (1..=answers).map(|number| number.to_string()).collect(),
                    default: 1,
                },
                Lang::En,
            );
            dialog.resize(640, dialog.wanted_height());
            dialog
        };
        let is_seen = |dialog: &Dialog| {
            let shown = dialog.page.places(dialog.size).shown;
            (dialog.page.first..dialog.page.first + shown).contains(&dialog.page.focus)
        };
        let key = |key| Input::Key(key, false);
        let mut dialog = ask("Which?", 60);
        assert_eq!(dialog.size.1, 640);
        for number in 1..60 {
            assert_eq!(dialog.input(key(Key::Down)), None);
            assert!(dialog.page.focus == number && is_seen(&dialog), "{number}");
        }
        // The answer under the pointer is the one that is drawn there.
        let places = dialog.page.places(dialog.size);
        let last_row = (places.top + (places.shown - 1) * ROW) as i32;
        assert_eq!(dialog.input(Input::Press { x: 50, y: last_row, other: false }), Some(Answer::Number(60)));
        let page = places.shown;
        for (step, number) in
            [(Key::PageUp, 59 - page), (Key::Home, 0), (Key::PageDown, page), (Key::End, 59), (Key::Down, 0)]
        {
            assert_eq!(dialog.input(key(step)), None);
            assert!(dialog.page.focus == number && is_seen(&dialog), "{step:?}: {}", dialog.page.focus);
        }
        // A long text leaves room for some answers.
        let dialog = ask(&"A very long line without an end ".repeat(200), 2);
        let places = dialog.page.places(dialog.size);
        assert_eq!((places.shown, places.text.last().unwrap().as_str()), (2, "..."));
        assert!(places.top + 2 * ROW <= dialog.size.1 as usize);
        // What fits is not cut.
        let dialog = ask("One.\nTwo.", 3);
        assert_eq!(dialog.page.places(dialog.size).text, ["One.", "Two."]);
    }

    #[test]
    fn kanji_take_two_places() {
        let mut layer = TextLayer::new(80, 25);
        layer.write(0, 0, b"AB", 0xE1);
        layer.cells[2] = Cell { word: Cell::full(0x3021, false), attribute: 0xE1 };
        layer.cells[3] = Cell { word: Cell::full(0x3021, true), attribute: 0xE1 };
        layer.write(0, 4, b"C", 0xE1);
        assert_eq!(screen::lines(&layer)[0], "AB亜C");
    }
}
