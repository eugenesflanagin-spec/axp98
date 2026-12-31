// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! An engine without a computer in it: a moving test picture and a tone of 440 Hz.
//!
//! It answers every call of [`Engine`], so the window, the panel, the saves and the tests can be built and checked
//! before the real machine runs. The picture is made for looking at it: a white line of one point at every edge shows
//! whether something is cut off, single points show whether the scaling is sharp, and a circle shows the shape.
//!
//! These keys make it do what programs do:
//!
//! | Key | What happens |
//! |---|---|
//! | `f1`, `f2` | reads from drive `fdd1`, writes to it |
//! | `f3`, `f4` | the same for `fdd2` |
//! | `f5` | writes to `hdd1` |
//! | `f6` | next picture size: 640 x 400, 640 x 200, 640 x 480. It begins with the next picture |
//! | `f7` | tone off or on |
//! | `f8` | an unknown BIOS call, an unknown port and a missing character are reported |
//! | `f9` | the program has ended |
//! | `f10` | reset |
//! | `help` | the processor stops |
//! | `stop` | the computer is switched off |
//!
//! A write adds 1 to the last four bytes of the image, a number with the lowest byte first. So a test can tell which
//! version of a disk was saved.

use std::{borrow::Cow, collections::VecDeque, fs::File, path::Path};

use crate::{
    engine::{
        Disk, Drive, DriveActivity, Engine, EngineError, EngineEvent, ErrorKind, ImageKind, MAX_EVENTS, MOUSE_LEFT,
        MOUSE_RIGHT, MachineJob, PadState, Picture, Result,
    },
    form::Word,
    job::Model,
    keys,
    roms::RomSet,
    text::{Cell, Font, TextLayer, jis_from_shift_jis},
};

const WIDTH: usize = 640;
const COLUMNS: usize = 80;
/// How many half-width places the typed text can have.
const LONGEST_INPUT: usize = 76;
/// No number in a state is as large as this. So no sum of them is too large either.
const LONG: u64 = 1 << 60;
/// Frequency of the tone.
pub const TONE_HZ: u64 = 440;
const LOUDNESS: f32 = 0.25;
/// The keyboard buffer of a PC-98 has 16 places.
const KEY_BUFFER: usize = 16;
/// A disk that was just put in is not ready for this part of a second.
const NOT_READY: u64 = 2;

/// A picture size with the numbers of the video circuit: points on a line and lines in a picture, both with blanking.
struct Mode {
    height: usize,
    dot_clock: u64,
    line: u64,
    lines: u64,
}

const MODES: [Mode; 3] = [
    Mode { height: 400, dot_clock: 21_052_600, line: 848, lines: 440 },
    Mode { height: 200, dot_clock: 21_052_600, line: 848, lines: 440 },
    Mode { height: 480, dot_clock: 25_175_000, line: 800, lines: 525 },
];

/// Rows of text in a mode.
fn rows(mode: usize) -> usize {
    if MODES[mode].height == 480 { 30 } else { 25 }
}

/// Black, blue, red, magenta, green, cyan, yellow, white: the order of the attribute bits.
fn colour(bits: u8) -> [u8; 4] {
    let level = |bit: u8| if bits & bit != 0 { 255 } else { 0 };
    [level(2), level(4), level(1), 255]
}

/// Everything that a state holds.
#[derive(Debug, Clone, PartialEq)]
struct State {
    cycles: u64,
    /// The mode of the picture on the screen, and the one that the next picture has.
    mode: usize,
    next_mode: usize,
    /// When the mode began, and the number of the picture then.
    mode_since: (u64, u64),
    /// How many pictures the machine has shown.
    number: u64,
    shown: Shown,
    tone: bool,
    samples_taken: u64,
    key_ons: u64,
    booted: bool,
    ended: bool,
    last_key: Option<u8>,
    pointer: (i32, i32),
    buttons: u8,
    pads: [PadState; 2],
    waiting: VecDeque<Vec<u16>>,
    typed: Vec<u16>,
    disks: [Option<Slot>; 4],
    cd: bool,
}

/// What the picture on the screen was drawn from. An input changes the state at once, but the picture only at the next
/// vertical blank.
#[derive(Debug, Clone, PartialEq)]
struct Shown {
    pointer: (i32, i32),
    text: TextLayer,
}

#[derive(Debug, Clone, PartialEq)]
struct Slot {
    disk: Disk,
    ready_at: u64,
    reads: u32,
    writes: u32,
}

/// The test-pattern engine.
pub struct Pattern {
    model: Model,
    hz: u64,
    rate: u64,
    job: MachineJob,
    font: Vec<u8>,
    state: State,
    activity: DriveActivity,
    events: Vec<EngineEvent>,
    screen: Vec<u8>,
    /// The number for the caller. It is not a part of the state, so that it never goes back.
    picture: u64,
}

/// Makes a test-pattern engine. See [`Build`](crate::engine::Build).
pub fn build(job: &MachineJob, roms: &RomSet) -> Result<Box<dyn Engine>> {
    Pattern::new(job, roms).map(|engine| Box::new(engine) as Box<dyn Engine>)
}

impl Pattern {
    /// The same as [`build`], for a test that wants the type itself.
    pub fn new(job: &MachineJob, roms: &RomSet) -> Result<Self> {
        roms.check().map_err(|error| EngineError::new(ErrorKind::BadRoms, error.to_string()))?;
        if job.sample_rate == 0 {
            return Err(EngineError::new(ErrorKind::NotSupported, "the sample rate must not be 0"));
        }
        let state = State {
            cycles: 0,
            mode: 0,
            next_mode: 0,
            mode_since: (0, 0),
            number: 0,
            shown: Shown { pointer: (320, 200), text: TextLayer::new(80, 25) },
            tone: true,
            samples_taken: 0,
            key_ons: 0,
            booted: false,
            ended: false,
            last_key: None,
            pointer: (320, 200),
            buttons: 0,
            pads: [PadState::default(); 2],
            waiting: VecDeque::new(),
            typed: Vec::new(),
            disks: [const { None }; 4],
            cd: false,
        };
        let mut engine = Self {
            model: job.model,
            hz: nearest_clock(job),
            rate: job.sample_rate.into(),
            job: MachineJob { disks: Vec::new(), ..job.clone() },
            font: roms.font.clone(),
            state,
            activity: DriveActivity::default(),
            events: Vec::new(),
            screen: Vec::new(),
            picture: 0,
        };
        for disk in &job.disks {
            engine.put(disk.clone(), 0)?;
        }
        if let Some(cd) = &job.cd {
            engine.insert_cd(cd)?;
        }
        engine.blank(0);
        Ok(engine)
    }

    fn put(&mut self, disk: Disk, ready_at: u64) -> Result<()> {
        let fail = |kind, reason: String| Err(EngineError::new(kind, reason));
        let drive = disk.drive;
        let Some(slot) = self.state.disks.get_mut(drive as usize) else {
            return fail(ErrorKind::NoSuchDrive, format!("drive {drive} is not for disks"));
        };
        if slot.is_some() {
            return fail(ErrorKind::DriveNotEmpty, format!("there is already a disk in drive {drive}"));
        }
        if disk.kind.is_hard_disk() != drive.is_hard_disk() {
            return fail(ErrorKind::BadImage, format!("a {} image does not fit into drive {drive}", disk.kind));
        }
        if disk.image.len() < 4 {
            return fail(ErrorKind::BadImage, "the image is empty".into());
        }
        *slot = Some(Slot { disk, ready_at, reads: 0, writes: 0 });
        Ok(())
    }

    fn tell(&mut self, event: EngineEvent) {
        if self.events.len() < MAX_EVENTS {
            self.events.push(event);
        }
    }

    /// The vertical blank: at this cycle the picture takes over what is there.
    fn blank(&mut self, cycle: u64) {
        self.state.shown = Shown { pointer: self.state.pointer, text: self.layer(cycle) };
        self.draw();
    }

    fn samples_until_now(&self) -> u64 {
        (u128::from(self.state.cycles) * u128::from(self.rate) / u128::from(self.hz)) as u64
    }

    fn boot(&mut self) {
        self.state.booted = true;
        let device = self.job.boot;
        match device.drive() {
            Some(drive) if self.state.disks[drive as usize].is_none() => {
                self.tell(EngineEvent::NotBootable { reason: format!("there is no disk in drive {drive}") });
            }
            _ => self.tell(EngineEvent::Booted { device }),
        }
    }

    fn function_key(&mut self, name: &str) {
        let address = 0xFD80E;
        match name {
            "f1" => self.touch(Drive::Fdd1, false),
            "f2" => self.touch(Drive::Fdd1, true),
            "f3" => self.touch(Drive::Fdd2, false),
            "f4" => self.touch(Drive::Fdd2, true),
            "f5" => self.touch(Drive::Hdd1, true),
            "f6" => {
                self.state.next_mode = (self.state.next_mode + 1) % MODES.len();
            }
            "f7" => self.state.tone = !self.state.tone,
            "f8" => {
                self.tell(EngineEvent::UnknownBios { interrupt: 0x18, function: 0x1E, address });
                self.tell(EngineEvent::UnknownPort { port: 0x7FFF, value: Some(0x5A), address });
                self.tell(EngineEvent::MissingGlyph { code: 0x7921 });
            }
            "f9" => self.tell(EngineEvent::ProgramEnded),
            "f10" => {
                self.state.typed.clear();
                self.state.waiting.clear();
                self.state.booted = false;
                self.tell(EngineEvent::Reset);
            }
            "help" => self.tell(EngineEvent::Halted { address }),
            "stop" => self.state.ended = true,
            _ => {}
        }
    }

    /// Reads from a disk or writes to it, as a program would. Nothing happens while the drive is not ready.
    fn touch(&mut self, drive: Drive, write: bool) {
        let Some(slot) = &mut self.state.disks[drive as usize] else { return };
        if self.state.cycles < slot.ready_at {
            return;
        }
        let activity = self.activity.of_mut(drive);
        if !write {
            slot.reads = slot.reads.saturating_add(1);
            activity.read = true;
        } else if !slot.disk.protect
            && let Some(count) = slot.disk.image.last_chunk_mut::<4>()
        {
            *count = u32::from_le_bytes(*count).wrapping_add(1).to_le_bytes();
            slot.writes = slot.writes.saturating_add(1);
            activity.written = true;
        }
    }

    /// The text at this cycle.
    fn layer(&self, now: u64) -> TextLayer {
        let state = &self.state;
        let mut text = TextLayer::new(COLUMNS, rows(state.mode));
        let mut line = |row: usize, words: String| text.write(row, 2, words.as_bytes(), 0xE1);
        let mhz = self.cpu_hz() / 1e6;
        line(1, format!("axp98 test pattern              {}, {mhz:.4} MHz", self.model));
        let (height, hz) = (MODES[state.mode].height, self.picture_hz());
        line(2, format!("Picture {:08}   {WIDTH} x {height}   {hz:.3} Hz", state.number));
        let key = state.last_key.map_or("-".into(), |code| {
            let way = if code & keys::RELEASED == 0 { "down" } else { "up" };
            format!("{:02X} {} {way}", code & !keys::RELEASED, keys::name(code).unwrap_or("?"))
        });
        line(3, format!("Key     {key}"));
        let buttons = [(MOUSE_LEFT, " left"), (MOUSE_RIGHT, " right")];
        let down: String = buttons.iter().filter(|(bit, _)| state.buttons & bit != 0).map(|(_, name)| *name).collect();
        line(4, format!("Mouse   {}, {}{down}", state.pointer.0, state.pointer.1));
        line(5, format!("Pads    1:{}   2:{}", pad_text(state.pads[0]), pad_text(state.pads[1])));
        for (row, (drive, slot)) in Drive::ALL.into_iter().zip(&state.disks).enumerate() {
            let what = match slot {
                None => "empty".into(),
                Some(slot) if now < slot.ready_at => "not ready".into(),
                Some(Slot { disk, reads, writes, .. }) => {
                    let count = disk.image.last_chunk().map_or(0, |count| u32::from_le_bytes(*count));
                    let tab = if disk.protect { ", protected" } else { "" };
                    format!(
                        "{}, {} bytes{tab}, read {reads}, written {writes}, number {count}",
                        disk.kind,
                        disk.image.len()
                    )
                }
            };
            line(14 + row, format!("{drive}    {what}"));
        }
        line(18, format!("cd      {}", if state.cd { "a disc" } else { "empty" }));
        line(22, "f1 read fdd1   f2 write fdd1   f3 read fdd2   f4 write fdd2   f5 write hdd1".into());
        line(23, "f6 size   f7 tone   f8 unknown calls   f9 program ends   f10 reset   stop".into());
        for (at, jis) in [0x2546, 0x2539, 0x2548, 0x3268, 0x4C4C].into_iter().enumerate() {
            for (half, right) in [false, true].into_iter().enumerate() {
                text.cells[COLUMNS + 22 + at * 2 + half].word = Cell::full(jis, right);
            }
        }
        for (cell, word) in text.cells[20 * COLUMNS + 2..].iter_mut().zip(&state.typed) {
            *cell = Cell { word: *word, attribute: 0xC1 };
        }
        text.cursor = Some((20, 2 + state.typed.len()));
        text
    }

    fn draw(&mut self) {
        let mut screen = self.draw_graphics();
        self.draw_text(&mut screen);
        self.screen = screen;
    }

    fn draw_graphics(&self) -> Vec<u8> {
        let height = MODES[self.state.mode].height;
        // All places are those of the picture with 400 rows, where the text has its 25 lines. A higher picture stays
        // empty below them.
        let row = |y: usize| y * height.min(400) / 400;
        let mut screen = [0, 0, 51, 255].repeat(WIDTH * height);
        let mut dot = |x: usize, y: usize, colour: [u8; 4]| {
            if x < WIDTH && y < height {
                screen[(y * WIDTH + x) * 4..][..4].copy_from_slice(&colour);
            }
        };
        let white = colour(7);
        for y in row(112)..row(208) {
            (0..WIDTH).for_each(|x| dot(x, y, colour((x / 80) as u8)));
        }
        // Single points: every second one, in every second row shifted by one.
        for y in row(212)..row(220) {
            (y % 2..WIDTH).step_by(2).for_each(|x| dot(x, y, white));
        }
        // The circle is round when a point is square, and in the picture with 200 rows when it is twice as high.
        let tall = if height == 200 { 2 } else { 1 };
        for y in 0..height {
            for x in 480..WIDTH {
                let (dx, dy) = (x as i32 - 568, (y as i32 - row(264) as i32) * tall);
                if (36 * 36..38 * 38).contains(&(dx * dx + dy * dy)) {
                    dot(x, y, colour(6));
                }
            }
        }
        // The moving square goes two points with each picture.
        let left = (self.state.number as usize * 2) % (WIDTH - 16);
        for y in row(306)..row(318) {
            (left..left + 16).for_each(|x| dot(x, y, white));
        }
        for x in 0..WIDTH {
            dot(x, 0, white);
            dot(x, height - 1, white);
        }
        for y in 0..height {
            dot(0, y, white);
            dot(WIDTH - 1, y, white);
        }
        let (x, y) = (self.state.shown.pointer.0 as usize, self.state.shown.pointer.1 as usize * height / 400);
        for step in 0..8 {
            [(x + step, y), (x, y + step), (x + step, y + step)].iter().for_each(|&(x, y)| dot(x, y, colour(2)));
        }
        screen
    }

    fn draw_text(&self, screen: &mut [u8]) {
        let Some(font) = Font::new(&self.font) else { return };
        let layer = &self.state.shown.text;
        let small = MODES[self.state.mode].height == 200;
        for (place, cell) in layer.cells.iter().enumerate() {
            let (row, column) = (place / layer.columns, place % layer.columns);
            let Some(lines) = font.glyph(cell.glyph()) else { continue };
            // The picture with 200 rows has room for every second line only.
            let lines = lines.iter().step_by(if small { 2 } else { 1 });
            let height = if small { 8 } else { 16 };
            for (line, bits) in lines.enumerate() {
                for x in (0..8).filter(|x| bits & (0x80 >> x) != 0) {
                    let at = ((row * height + line) * WIDTH + column * 8 + x) * 4;
                    screen[at..at + 4].copy_from_slice(&colour(cell.attribute >> 5));
                }
            }
        }
    }
}

/// The clock of the model that is nearest to the wanted one.
fn nearest_clock(job: &MachineJob) -> u64 {
    let clocks: &[u64] = match job.model {
        Model::Pc9801Vm | Model::Pc9801Vx => &[9_830_400, 7_987_200],
        Model::Pc9801Rs => &[16_000_000],
        Model::Pc9801Ra => &[20_000_000],
        Model::Pc9821As => &[33_000_000],
        Model::Pc9821Ap => &[66_000_000],
    };
    let far = |clock: u64| job.mhz.map_or(0.0, |mhz| (mhz * 1e6 - clock as f64).abs());
    clocks.iter().copied().min_by(|a, b| far(*a).total_cmp(&far(*b))).unwrap_or(clocks[0])
}

fn pad_text(pad: PadState) -> String {
    let PadState { up, down, left, right, trigger1, trigger2 } = pad;
    let parts = [(up, " up"), (down, " down"), (left, " left"), (right, " right"), (trigger1, " 1"), (trigger2, " 2")];
    let pressed: String = parts.iter().filter(|(on, _)| *on).map(|(_, name)| *name).collect();
    if pressed.is_empty() { " -".into() } else { pressed }
}

/// One wave from -1 to 1, made of two parabolas: only sums and products, so it is the same on every computer.
fn wave(part: f32) -> f32 {
    let half = |x: f32| 16.0 * x * (0.5 - x);
    if part < 0.5 { half(part) } else { -half(part - 0.5) }
}

impl Engine for Pattern {
    fn name(&self) -> String {
        concat!("test pattern ", env!("CARGO_PKG_VERSION")).into()
    }

    fn cpu_hz(&self) -> f64 {
        self.hz as f64
    }

    fn run(&mut self, cycles: u64) -> u64 {
        if !self.state.booted {
            self.boot();
        }
        self.state.cycles += cycles;
        let seconds = self.state.cycles / self.hz;
        while self.state.tone && self.state.key_ons <= seconds {
            self.state.key_ons += 1;
            self.tell(EngineEvent::KeyOn);
        }
        self.state.key_ons = self.state.key_ons.max(seconds);
        let before = self.state.number;
        let mut number = self.state.number_at(self.state.cycles, self.hz);
        if number != before {
            if self.state.next_mode != self.state.mode {
                self.state.mode_since = (self.state.start_of(before + 1, self.hz), before + 1);
                self.state.mode = self.state.next_mode;
                number = self.state.number_at(self.state.cycles, self.hz);
            }
            // The program reads one character with each picture.
            for _ in before..number {
                let Some(words) = self.state.waiting.pop_front() else { break };
                match words[..] {
                    [0x0D] => self.state.typed.clear(),
                    _ if self.state.typed.len() + words.len() > LONGEST_INPUT => self.state.typed = words,
                    _ => self.state.typed.extend(words),
                }
            }
            self.state.number = number;
            self.picture += number - before;
            self.blank(self.state.start_of(number, self.hz));
        }
        cycles
    }

    fn picture(&self) -> Picture<'_> {
        let height = MODES[self.state.mode].height;
        Picture { width: WIDTH, height, rgba: Cow::Borrowed(&self.screen), number: self.picture }
    }

    fn picture_hz(&self) -> f64 {
        let mode = &MODES[self.state.mode];
        mode.dot_clock as f64 / (mode.line * mode.lines) as f64
    }

    fn text(&self) -> Option<TextLayer> {
        Some(self.layer(self.state.cycles))
    }

    fn graphics(&self) -> Option<Picture<'_>> {
        let rgba = Cow::Owned(self.draw_graphics());
        Some(Picture { width: WIDTH, height: MODES[self.state.mode].height, rgba, number: self.picture })
    }

    fn key(&mut self, scancode: u8) {
        self.state.last_key = Some(scancode);
        if scancode & keys::RELEASED == 0
            && let Some(name) = keys::name(scancode)
        {
            self.function_key(name);
        }
    }

    fn paste(&mut self, shift_jis: &[u8]) -> usize {
        let mut taken = 0;
        while self.state.waiting.len() < KEY_BUFFER {
            let words = match shift_jis[taken..] {
                [] => break,
                [lead, trail, ..] if let Some(jis) = jis_from_shift_jis(lead, trail) => {
                    vec![Cell::full(jis, false), Cell::full(jis, true)]
                }
                // The first half of a character: the caller has cut the text there and sends the rest later.
                [0x81..=0x9F | 0xE0..=0xFC] => break,
                [byte, ..] => vec![byte.into()],
            };
            taken += words.len();
            self.state.waiting.push_back(words);
        }
        taken
    }

    fn mouse(&mut self, dx: i16, dy: i16, buttons: u8) {
        let (x, y) = self.state.pointer;
        self.state.pointer = ((x + i32::from(dx)).clamp(0, 639), (y + i32::from(dy)).clamp(0, 399));
        self.state.buttons = buttons;
    }

    fn pad(&mut self, port: u8, state: PadState) {
        if let Some(pad) = self.state.pads.get_mut(usize::from(port).wrapping_sub(1)) {
            *pad = state;
        }
    }

    fn sound(&mut self, out: &mut [f32]) -> usize {
        let now = self.samples_until_now();
        let first = self.state.samples_taken.max(now.saturating_sub(self.rate));
        let mut written = 0;
        for (both, sample) in out.as_chunks_mut::<2>().0.iter_mut().zip(first..now) {
            let part = (sample * TONE_HZ % self.rate) as f32 / self.rate as f32;
            *both = [if self.state.tone { wave(part) * LOUDNESS } else { 0.0 }; 2];
            written += 1;
        }
        self.state.samples_taken = first + written;
        written as usize * 2
    }

    fn insert(&mut self, disk: Disk) -> Result<()> {
        if !disk.drive.is_floppy() {
            return Err(EngineError::new(ErrorKind::NoSuchDrive, "only floppies can be put in while the machine runs"));
        }
        self.put(disk, self.state.cycles + self.hz / NOT_READY)
    }

    fn eject(&mut self, drive: Drive) -> Result<()> {
        if !drive.is_floppy() {
            return Err(EngineError::new(ErrorKind::NoSuchDrive, format!("drive {drive} has no floppy")));
        }
        self.state.disks[drive as usize] = None;
        Ok(())
    }

    fn insert_cd(&mut self, path: &Path) -> Result<()> {
        if !self.model.has_cd_drive() {
            return Err(EngineError::new(ErrorKind::WrongModel, "only the PC-9821 models have a CD drive"));
        }
        if self.state.cd {
            return Err(EngineError::new(ErrorKind::DriveNotEmpty, "there is already a disc in the CD drive"));
        }
        File::open(path).map_err(|error| EngineError::new(ErrorKind::File, format!("the CD image: {error}")))?;
        self.state.cd = true;
        Ok(())
    }

    fn eject_cd(&mut self) {
        self.state.cd = false;
    }

    fn image_bytes(&self, drive: Drive) -> Option<Vec<u8>> {
        self.state.disks.get(drive as usize)?.as_ref().map(|slot| slot.disk.image.clone())
    }

    fn drive_activity(&mut self) -> DriveActivity {
        std::mem::take(&mut self.activity)
    }

    fn events(&mut self) -> Vec<EngineEvent> {
        std::mem::take(&mut self.events)
    }

    fn wants_to_end(&self) -> bool {
        self.state.ended
    }

    fn snapshot(&mut self) -> Result<Vec<u8>> {
        Ok(self.state.write(&self.job))
    }

    fn restore(&mut self, state: &[u8]) -> Result<()> {
        let bad = || EngineError::new(ErrorKind::BadState, "this state belongs to another machine or is damaged");
        self.state = State::read(state, &self.job, self.hz).ok_or_else(bad)?;
        for (drive, slot) in Drive::ALL.into_iter().zip(&self.state.disks) {
            self.activity.of_mut(drive).written |= slot.is_some();
        }
        self.picture += 1;
        self.draw();
        Ok(())
    }
}

/// Numbers and bytes one after the other; every number has eight bytes.
struct Tape<'a>(&'a [u8]);

impl Tape<'_> {
    fn number(&mut self) -> Option<u64> {
        let (number, rest) = self.0.split_first_chunk()?;
        self.0 = rest;
        Some(u64::from_le_bytes(*number))
    }

    fn below(&mut self, limit: u64) -> Option<u64> {
        self.number().filter(|number| *number < limit)
    }

    fn flag(&mut self) -> Option<bool> {
        self.below(2).map(|number| number == 1)
    }

    fn bytes(&mut self) -> Option<Vec<u8>> {
        let length = usize::try_from(self.number()?).ok()?;
        let (bytes, rest) = self.0.split_at_checked(length)?;
        self.0 = rest;
        Some(bytes.to_vec())
    }

    fn words(&mut self) -> Option<Vec<u16>> {
        let bytes = self.bytes()?;
        Some(bytes.as_chunks().0.iter().map(|pair| u16::from_le_bytes(*pair)).collect())
    }
}

fn put_number(out: &mut Vec<u8>, number: u64) {
    out.extend_from_slice(&number.to_le_bytes());
}

fn put_bytes(out: &mut Vec<u8>, bytes: &[u8]) {
    put_number(out, bytes.len() as u64);
    out.extend_from_slice(bytes);
}

fn put_words(out: &mut Vec<u8>, words: &[u16]) {
    put_bytes(out, &words.iter().flat_map(|word| word.to_le_bytes()).collect::<Vec<_>>());
}

impl State {
    /// The number of the picture that is on the screen after this many cycles, as long as the mode stays.
    fn number_at(&self, cycles: u64, hz: u64) -> u64 {
        let mode = &MODES[self.mode];
        let (since, number) = self.mode_since;
        let pictures = u128::from(cycles - since) * u128::from(mode.dot_clock);
        number + (pictures / (u128::from(hz) * u128::from(mode.line * mode.lines))) as u64
    }

    /// The first cycle at which [`number_at`](Self::number_at) gives this number.
    fn start_of(&self, number: u64, hz: u64) -> u64 {
        let mode = &MODES[self.mode];
        let (since, first) = self.mode_since;
        let dots = u128::from(number - first) * u128::from(hz) * u128::from(mode.line * mode.lines);
        since + dots.div_ceil(u128::from(mode.dot_clock)) as u64
    }

    fn write(&self, job: &MachineJob) -> Vec<u8> {
        let mut out = Vec::new();
        put_bytes(&mut out, format!("{job:?}").as_bytes());
        let ((x, y), shown) = (self.pointer, &self.shown);
        for number in [
            self.cycles,
            self.mode as u64,
            self.next_mode as u64,
            self.mode_since.0,
            self.mode_since.1,
            self.number,
            self.tone.into(),
            self.samples_taken,
            self.key_ons,
            self.booted.into(),
            self.ended.into(),
            self.last_key.map_or(256, u64::from),
            x as u64,
            y as u64,
            self.buttons.into(),
            self.cd.into(),
            shown.pointer.0 as u64,
            shown.pointer.1 as u64,
            shown.text.cursor.map_or(0, |(row, column)| 1 + (row * COLUMNS + column) as u64),
        ] {
            put_number(&mut out, number);
        }
        put_words(&mut out, &shown.text.cells.iter().map(|cell| cell.word).collect::<Vec<_>>());
        put_bytes(&mut out, &shown.text.cells.iter().map(|cell| cell.attribute).collect::<Vec<_>>());
        for PadState { up, down, left, right, trigger1, trigger2 } in self.pads {
            [up, down, left, right, trigger1, trigger2].iter().for_each(|on| put_number(&mut out, (*on).into()));
        }
        put_words(&mut out, &self.typed);
        put_number(&mut out, self.waiting.len() as u64);
        self.waiting.iter().for_each(|words| put_words(&mut out, words));
        for slot in &self.disks {
            put_number(&mut out, slot.is_some().into());
            if let Some(Slot { disk, ready_at, reads, writes }) = slot {
                put_bytes(&mut out, disk.kind.word().as_bytes());
                put_bytes(&mut out, &disk.image);
                [u64::from(disk.protect), *ready_at, (*reads).into(), (*writes).into()]
                    .iter()
                    .for_each(|number| put_number(&mut out, *number));
            }
        }
        out
    }

    fn read(state: &[u8], job: &MachineJob, hz: u64) -> Option<Self> {
        let mut tape = Tape(state);
        if tape.bytes()? != format!("{job:?}").as_bytes() {
            return None;
        }
        let mut read = Self {
            cycles: tape.below(LONG)?,
            mode: tape.below(MODES.len() as u64)? as usize,
            next_mode: tape.below(MODES.len() as u64)? as usize,
            mode_since: (tape.below(LONG)?, tape.below(LONG)?),
            number: tape.below(LONG)?,
            tone: tape.flag()?,
            samples_taken: tape.below(LONG)?,
            key_ons: tape.below(LONG)?,
            booted: tape.flag()?,
            ended: tape.flag()?,
            last_key: u8::try_from(tape.below(257)?).ok(),
            pointer: (tape.below(640)? as i32, tape.below(400)? as i32),
            buttons: tape.below(256)? as u8,
            cd: tape.flag()?,
            shown: Shown {
                pointer: (tape.below(640)? as i32, tape.below(400)? as i32),
                text: TextLayer::new(COLUMNS, 0),
            },
            pads: [PadState::default(); 2],
            waiting: VecDeque::new(),
            typed: Vec::new(),
            disks: [const { None }; 4],
        };
        let text = &mut read.shown.text;
        let places = COLUMNS * rows(read.mode);
        text.cursor =
            tape.below(places as u64 + 1)?.checked_sub(1).map(|at| at as usize).map(|at| (at / COLUMNS, at % COLUMNS));
        let (words, attributes) = (tape.words()?, tape.bytes()?);
        if words.len() != places || attributes.len() != places {
            return None;
        }
        text.cells = words.into_iter().zip(attributes).map(|(word, attribute)| Cell { word, attribute }).collect();
        for pad in &mut read.pads {
            *pad = PadState {
                up: tape.flag()?,
                down: tape.flag()?,
                left: tape.flag()?,
                right: tape.flag()?,
                trigger1: tape.flag()?,
                trigger2: tape.flag()?,
            };
        }
        read.typed = tape.words()?;
        if read.typed.len() > LONGEST_INPUT {
            return None;
        }
        for _ in 0..tape.below(KEY_BUFFER as u64 + 1)? {
            read.waiting.push_back(tape.words().filter(|words| matches!(words.len(), 1 | 2))?);
        }
        for (drive, slot) in Drive::ALL.into_iter().zip(&mut read.disks) {
            if tape.flag()? {
                let kind = ImageKind::from_word(str::from_utf8(&tape.bytes()?).ok()?)?;
                let image = tape.bytes()?;
                let disk = Disk { drive, image, kind, protect: tape.flag()? };
                let ready_at = tape.number()?;
                *slot = Some(Slot { disk, ready_at, reads: tape.number()? as u32, writes: tape.number()? as u32 });
            }
        }
        let good =
            tape.0.is_empty() && read.mode_since.0 <= read.cycles && read.number_at(read.cycles, hz) == read.number;
        good.then_some(read)
    }
}
