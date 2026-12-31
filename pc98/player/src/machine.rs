// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! The thread of the machine: runs the engine at the right speed and does what the window and the control socket ask.

use std::{
    collections::VecDeque,
    sync::{
        Arc,
        atomic::{AtomicBool, Ordering},
        mpsc::{Receiver, RecvTimeoutError, TryRecvError},
    },
    time::{Duration, Instant},
};

use pc98_contract::{
    control::{Command, DiskSize, DriveState, Event, KeyAction, Medium, PictureOf, Setting},
    engine::{Build, Disk, Drive, Engine, EngineEvent, MOUSE_LEFT, MOUSE_RIGHT, PadState},
    job::{DiskSpeed, Job},
    keys::{MouseButton, PadPart},
    roms::RomSet,
};
use pc98_present::sdl3::stream::Stream;

use crate::{
    control::Teller,
    disks::{Contents, Disks, Entry, cannot, file_trouble, read},
    frame::{Exchange, Frame},
    hands::{Hands, Who},
    mail::{Answer, Ask, Clock, Message, News, Outbox, Token},
    media::NewFloppy,
    pace::Pace,
    panel::Trouble,
    sound::{Output, RATE},
};

/// A tap holds a key down for this part of a second.
const TAP: f64 = 0.05;
/// A drive rests when nothing was read or written for so many seconds.
const REST: f64 = 0.5;
/// More text than this is not taken by the keyboard buffer in a useful time.
const LONGEST_PASTE: usize = 64 << 10;
/// Unknown BIOS calls and ports for the report.
const LOG: usize = 200;
/// No drive waits shorter than on the real computer while a note was started so many seconds ago.
const MUSIC: f64 = 1.0;

/// Everything that the thread needs.
pub struct Setup {
    /// The job.
    pub job: Arc<Job>,
    /// Font, drums and ROM pieces.
    pub roms: Arc<RomSet>,
    /// Makes the engine.
    pub build: Build,
    /// What it shall do.
    pub asks: Receiver<Ask>,
    /// The way to the main thread.
    pub outbox: Outbox,
    /// The way to the control socket.
    pub teller: Teller,
    /// Pictures.
    pub exchange: Arc<Exchange>,
    /// The time inside the machine.
    pub clock: Arc<Clock>,
    /// The machine runs only inside `run-until`.
    pub steps: bool,
    /// Set when the machine has ended with everything saved, or when the user did not want that.
    pub is_safe: Arc<AtomicBool>,
}

/// What the light of a drive shows.
#[derive(Debug, Clone, Copy, Default)]
struct Light {
    state: Option<DriveState>,
    until: f64,
}

/// A quick save.
struct Quick {
    state: Vec<u8>,
    cycles: u64,
    ahead: u64,
    contents: Contents,
    hands: Hands,
}

struct Machine {
    setup: Setup,
    engine: Box<dyn Engine>,
    disks: Disks,
    /// Cycles in a second, and those since the start.
    hz: f64,
    cycles: u64,
    /// The engine has run so much further than it was asked.
    ahead: u64,
    frame: Frame,
    /// The number of the engine's picture that was given away last.
    number: Option<u64>,
    pace: Pace,
    sound: Output,
    samples: Vec<f32>,
    smooth: Option<f64>,
    speed: DiskSpeed,
    hands: Hands,
    typed: VecDeque<u8>,
    type_at: u64,
    lights: [Light; 5],
    notes: u32,
    notes_told: f64,
    last_note: f64,
    log: VecDeque<String>,
    paused: bool,
    /// Until where `run-until` goes, and who waits for it.
    target: Option<(u64, Command, Token)>,
    quick: Option<Quick>,
    is_off: bool,
    unsaved: Vec<String>,
    failing: bool,
    ended: bool,
}

/// Runs the machine until the program ends. This is the whole life of the thread.
pub fn run(setup: Setup) {
    let outbox = setup.outbox.clone();
    match Machine::build(setup) {
        Ok(mut machine) => machine.live(),
        Err((trouble, cannot)) => outbox.send(Message::News(News::Failed(trouble, cannot))),
    }
}

fn open_sound() -> Option<Stream> {
    Stream::open(RATE).ok()
}

impl Machine {
    fn build(setup: Setup) -> Result<Self, (Trouble, bool)> {
        let job = setup.job.clone();
        if job.folder.is_some() {
            let trouble = Trouble::new("not-supported").because("A folder cannot be used as a hard disk yet.");
            return Err((trouble, true));
        }
        let mut disks = Disks::new(&job).map_err(|error| (Trouble::plain(error.reason), false))?;
        if let Some(session) = disks.unfinished() {
            setup.outbox.send(Message::News(News::Note(format!(
                "Going back to the saves of {session} was interrupted. Some disks may have the earlier state. Go back \
                 again to be sure."
            ))));
        }
        let images = disks.read_all().map_err(|trouble| (trouble, false))?;
        let engine = Self::switch_on(&setup, images)?;
        let stream = if setup.steps { None } else { open_sound() };
        if stream.is_none() && !setup.steps {
            setup.outbox.send(Message::News(News::NoSound(false)));
        }
        let machine = Self {
            hz: engine.cpu_hz().max(1.0),
            engine,
            disks,
            cycles: 0,
            ahead: 0,
            frame: Frame::default(),
            number: None,
            pace: Pace::new(Instant::now()),
            sound: Output::new(stream, job.sound.volume),
            samples: vec![0.0; RATE as usize / 4 * 2],
            smooth: None,
            speed: job.machine.disk,
            hands: Hands::default(),
            typed: VecDeque::new(),
            type_at: 0,
            lights: [Light::default(); 5],
            notes: 0,
            notes_told: 0.0,
            last_note: f64::MIN,
            log: VecDeque::new(),
            paused: false,
            target: None,
            quick: None,
            is_off: false,
            unsaved: Vec::new(),
            failing: false,
            ended: false,
            setup,
        };
        machine.tell(News::Ready {
            engine: machine.engine.name(),
            mhz: machine.hz / 1e6,
            picture_hz: machine.engine.picture_hz(),
            sessions: machine.disks.sessions(),
        });
        Ok(machine)
    }

    fn switch_on(setup: &Setup, images: Vec<Disk>) -> Result<Box<dyn Engine>, (Trouble, bool)> {
        let job = setup.job.machine_job(RATE, images);
        (setup.build)(&job, &setup.roms).map_err(|error| {
            let cannot = cannot(error.kind);
            (error.into(), cannot)
        })
    }

    fn tell(&self, news: News) {
        self.setup.outbox.send(Message::News(news));
    }

    fn answer(&self, command: Command, token: Token, answer: Answer) {
        self.tell(News::Answered(command, token, answer));
    }

    fn now(&self) -> f64 {
        self.cycles as f64 / self.hz
    }

    fn cycles_for(&self, seconds: f64) -> u64 {
        (seconds * self.hz).ceil() as u64
    }

    fn may_run(&self) -> bool {
        !self.paused && !self.is_off && (!self.setup.steps || self.target.is_some())
    }

    // ---- the loop

    fn live(&mut self) {
        while !self.ended {
            if self.may_run() {
                match self.setup.asks.try_recv() {
                    Ok(ask) => self.ask(ask),
                    Err(TryRecvError::Empty) => self.turn(),
                    Err(TryRecvError::Disconnected) => return,
                }
            } else {
                match self.setup.asks.recv() {
                    Ok(ask) => self.ask(ask),
                    Err(_) => return,
                }
                if self.may_run() {
                    self.pace = Pace::new(Instant::now());
                }
            }
        }
    }

    /// The next part of the time of the machine: a quarter of a picture, or less when something is planned.
    fn turn(&mut self) {
        let mut until = self.cycles + (self.hz / self.engine.picture_hz().clamp(10.0, 200.0) / 4.0) as u64 + 1;
        for planned in [self.hands.next(), self.target.as_ref().map(|(until, ..)| *until)].into_iter().flatten() {
            until = until.min(planned.max(self.cycles));
        }
        let wanted = until - self.cycles;
        let run = wanted.saturating_sub(self.ahead);
        // An engine that does nothing must not stop the time.
        let used = if run > 0 { self.engine.run(run).max(1) } else { 0 };
        let passed = wanted.min(self.ahead + used);
        self.ahead = self.ahead + used - passed;
        self.cycles += passed;
        self.setup.clock.set(self.now());
        let seconds = passed as f64 / self.hz;

        self.hands.catch_up(&mut *self.engine, self.cycles);
        self.type_on();
        self.look_at_events();
        self.look_at_drives();
        self.look_at_disks();
        self.look_at_picture();
        self.make_sound_and_wait(seconds);

        if self.engine.wants_to_end() && !self.is_off {
            self.is_off = true;
            self.sound.stop();
            self.tell(News::PowerOff);
        }
        if self.is_off || self.target.as_ref().is_some_and(|(until, ..)| self.cycles >= *until) {
            self.reach_target();
        }
    }

    fn reach_target(&mut self) {
        if let Some((_, command, token)) = self.target.take() {
            self.tell_notes(true);
            self.answer(command, token, Answer::Done);
        }
    }

    /// Shorter waiting: a floppy works, nothing is held down, and no music plays.
    fn in_a_hurry(&self) -> bool {
        self.speed == DiskSpeed::Fast
            && self.lights[..2].iter().any(|light| light.state.is_some())
            && self.hands.is_free()
            && self.now() - self.last_note > MUSIC
    }

    fn make_sound_and_wait(&mut self, seconds: f64) {
        let mut count = 0;
        while count < self.samples.len() {
            match self.engine.sound(&mut self.samples[count..]) {
                0 => break,
                more => count += more,
            }
        }
        if self.setup.steps {
            return;
        }
        let hurry = self.in_a_hurry();
        let factor = if hurry {
            1.0
        } else {
            self.sound.put(&self.samples[..count], seconds).unwrap_or_else(|()| {
                self.sound.change(open_sound());
                self.tell(News::NoSound(true));
                1.0
            })
        };
        if hurry {
            self.pace = Pace::new(Instant::now());
            return;
        }
        let ratio = self.ratio();
        let due = self.pace.after(Instant::now(), seconds, factor * ratio);
        while !self.ended && self.may_run() {
            let left = due.saturating_duration_since(Instant::now());
            if left < Duration::from_micros(50) {
                break;
            }
            match self.setup.asks.recv_timeout(left) {
                Ok(ask) => self.ask(ask),
                Err(RecvTimeoutError::Timeout) => break,
                Err(RecvTimeoutError::Disconnected) => {
                    self.ended = true;
                }
            }
        }
    }

    /// How much faster than usual the title runs, so that every picture is shown for the same time.
    fn ratio(&self) -> f64 {
        self.smooth.map_or(1.0, |monitor| in_step(monitor, self.engine.picture_hz()))
    }

    fn set_ratio(&mut self) {
        let ratio = self.ratio();
        self.sound.set_ratio(ratio);
    }

    fn type_on(&mut self) {
        if self.typed.is_empty() || self.cycles < self.type_at {
            return;
        }
        let bytes = self.typed.make_contiguous();
        let taken = self.engine.paste(bytes).min(bytes.len());
        self.typed.drain(..taken);
        self.type_at = self.cycles + self.cycles_for(1.0 / 60.0);
    }

    fn look_at_events(&mut self) {
        for event in self.engine.events() {
            let event = match event {
                EngineEvent::Booted { device } => Event::Booted { device },
                EngineEvent::NotBootable { reason } => {
                    self.tell(News::NotBootable(reason.clone()));
                    Event::NotBootable { reason: pc98_contract::control::reason(reason) }
                }
                EngineEvent::UnknownBios { interrupt, function, address } => {
                    self.log(format!("BIOS {interrupt:02X}h function {function:02X}h at {address:05X}h"));
                    Event::UnknownBios { interrupt, function, address }
                }
                EngineEvent::UnknownPort { port, value, address } => {
                    let what = value.map_or("read".to_owned(), |value| format!("write of {value:X}h"));
                    self.log(format!("port {port:04X}h, {what} at {address:05X}h"));
                    Event::UnknownPort { port, value, address }
                }
                EngineEvent::KeyOn => {
                    self.notes += 1;
                    self.last_note = self.now();
                    continue;
                }
                EngineEvent::MissingGlyph { code } => Event::MissingGlyph { code },
                EngineEvent::ProgramEnded => {
                    self.tell(News::ProgramEnded);
                    Event::ProgramEnded
                }
                EngineEvent::Reset => Event::Reset,
                EngineEvent::Halted { address } => {
                    self.tell(News::Halted);
                    Event::Halted { address }
                }
            };
            self.setup.teller.tell(event);
        }
        self.tell_notes(false);
    }

    fn log(&mut self, line: String) {
        if self.log.back() != Some(&line) {
            if self.log.len() == LOG {
                self.log.pop_front();
            }
            self.log.push_back(line);
        }
    }

    fn tell_notes(&mut self, at_once: bool) {
        if self.notes > 0 && (at_once || self.now() - self.notes_told >= 1.0) {
            self.setup.teller.tell(Event::KeyOn { count: self.notes });
            self.notes = 0;
            self.notes_told = self.now();
        }
    }

    fn look_at_drives(&mut self) {
        let activity = self.engine.drive_activity();
        let now = self.now();
        for drive in Drive::ALL {
            let act = activity.of(drive);
            if act.written {
                self.disks.written(drive, now);
            }
            let light = &mut self.lights[drive as usize];
            let state = if act.written {
                DriveState::Writing
            } else if act.read {
                DriveState::Reading
            } else if light.state.is_some() && now >= light.until {
                light.state = None;
                self.tell_drive(drive, DriveState::Idle);
                continue;
            } else {
                continue;
            };
            light.until = now + REST;
            if light.state != Some(state) {
                light.state = Some(state);
                self.tell_drive(drive, state);
            }
        }
    }

    fn tell_drive(&self, drive: Drive, state: DriveState) {
        self.setup.teller.tell(Event::Drive { drive, state });
        self.tell(News::Drive(drive, state));
    }

    fn look_at_disks(&mut self) {
        let now = self.now();
        self.disks.save_when_quiet(&*self.engine, now);
        // A test must get its saves at the same moment every time.
        let results = if self.setup.steps { self.disks.wait(now) } else { self.disks.results(now) };
        _ = self.saved(results);
    }

    /// Tells how saves ended, and returns the first failure.
    fn saved(&mut self, results: Vec<crate::disks::Wrote>) -> Result<(), Trouble> {
        let mut failure = Ok(());
        for wrote in results {
            for note in wrote.notes() {
                self.tell(News::Note(note));
            }
            let file = wrote.entry.file.clone();
            let event = match (wrote.trouble(), &wrote.result) {
                (Some(trouble), Err(error)) => {
                    self.failing = true;
                    self.tell(News::SaveFailed(Some(trouble.clone())));
                    failure = failure.and(Err(trouble));
                    Event::SaveFailed { file, reason: pc98_contract::control::reason(error) }
                }
                _ => {
                    if std::mem::take(&mut self.failing) {
                        self.tell(News::SaveFailed(None));
                    }
                    Event::Saved { file }
                }
            };
            self.setup.teller.tell(event);
        }
        let unsaved = self.disks.unsaved();
        if unsaved != self.unsaved {
            self.unsaved.clone_from(&unsaved);
            self.tell(News::Unsaved(unsaved));
        }
        failure
    }

    fn save(&mut self, only: Option<Drive>) -> Result<(), Trouble> {
        let results = self.disks.save_now(&*self.engine, only, self.now());
        self.saved(results)
    }

    fn look_at_picture(&mut self) {
        let picture = self.engine.picture();
        if self.number == Some(picture.number) || picture.width == 0 || picture.height == 0 {
            return;
        }
        self.number = Some(picture.number);
        let frame = &mut self.frame;
        (frame.width, frame.height) = (picture.width, picture.height);
        frame.rgba.clear();
        frame.rgba.extend_from_slice(&picture.rgba);
        frame.number = self.setup.exchange.next_number();
        frame.cursor = None;
        if self.setup.exchange.wants_cursor() {
            frame.cursor =
                self.engine.text().and_then(|text| text.cursor.map(|(row, column)| (row, column, text.columns)));
        }
        self.setup.exchange.give(frame);
        self.setup.outbox.wake();
    }

    // ---- what others ask for

    fn ask(&mut self, ask: Ask) {
        let user = Who::User;
        match ask {
            Ask::Do { command, who, token } => self.command(command, who, token),
            Ask::Key(key, down) => self.hands.key(&mut *self.engine, user, key, down),
            Ask::Mouse(dx, dy, buttons) => self.hands.mouse(&mut *self.engine, user, dx, dy, buttons),
            Ask::Pad(port, state) => self.hands.pad(&mut *self.engine, user, port, state),
            Ask::Type(bytes) => _ = self.type_text(&bytes),
            Ask::LetGo(who, keep) => self.hands.let_go(&mut *self.engine, who, &keep),
            Ask::Pause(on) => self.pause(on),
            Ask::SaveSoon => _ = self.save(None),
            Ask::Leave(reply) => {
                let saved = self.save(None);
                self.sound.stop();
                self.setup.is_safe.store(saved.is_ok(), Ordering::Release);
                self.ended = true;
                _ = reply.send(saved);
            }
            Ask::InStepWith(monitor) => {
                self.smooth = monitor;
                self.set_ratio();
            }
            Ask::SoundDevices => {
                if !self.setup.steps && !self.sound.has_device() {
                    self.sound.change(open_sound());
                }
            }
            Ask::Forget => self.target = None,
        }
    }

    fn pause(&mut self, on: bool) {
        if on && !self.paused {
            self.sound.stop();
            _ = self.save(None);
        }
        self.paused = on;
    }

    fn command(&mut self, command: Command, who: Who, token: Token) {
        if let Command::RunUntil { seconds } = command {
            if self.paused {
                let trouble = Trouble::plain("The machine stands still while the panel is open.");
                self.answer(command, token, Answer::Refused(trouble));
            } else if self.is_off || self.now() >= seconds {
                self.answer(command, token, Answer::Done);
            } else {
                self.target = Some((self.cycles_for(seconds), command, token));
            }
            return;
        }
        let answer = self.carry_out(&command, who).unwrap_or_else(Answer::Refused);
        self.ended = matches!(answer, Answer::Ended);
        if self.ended {
            self.setup.is_safe.store(true, Ordering::Release);
            // The machine comes no further. The time in the answer says how far it came.
            self.reach_target();
        }
        self.answer(command, token, answer);
    }

    fn carry_out(&mut self, command: &Command, who: Who) -> Result<Answer, Trouble> {
        let engine = &mut *self.engine;
        match command {
            Command::Key { key, action } => match action {
                KeyAction::Down => self.hands.key(engine, who, *key, true),
                KeyAction::Up => self.hands.key(engine, who, *key, false),
                KeyAction::Tap => {
                    let length = self.cycles_for(TAP);
                    self.hands.tap(&mut *self.engine, who, *key, self.cycles, length);
                }
            },
            Command::Mouse { dx, dy, buttons } => {
                let bit = |button: &MouseButton| match button {
                    MouseButton::Left => MOUSE_LEFT,
                    MouseButton::Right => MOUSE_RIGHT,
                };
                self.hands.mouse(engine, who, *dx, *dy, buttons.iter().map(bit).fold(0, |all, bit| all | bit));
            }
            Command::Pad { port, pressed } => {
                let is = |part| pressed.contains(&part);
                let state = PadState {
                    up: is(PadPart::Up),
                    down: is(PadPart::Down),
                    left: is(PadPart::Left),
                    right: is(PadPart::Right),
                    trigger1: is(PadPart::Trigger1),
                    trigger2: is(PadPart::Trigger2),
                };
                self.hands.pad(engine, who, *port, state);
            }
            Command::Paste { text } => {
                let (bytes, _) = crate::media::sjis::encode_text(text, b'?');
                self.type_text(&bytes)?;
            }
            Command::Text | Command::Copy => return Ok(Answer::Text(engine.text())),
            Command::Insert { drive, disk } => self.insert(*drive, disk)?,
            Command::Eject { drive } => self.eject(*drive)?,
            Command::NewDisk { size, label, drive } => self.new_disk(*size, label, *drive)?,
            Command::Save => self.save(None)?,
            Command::GoBack { session } => self.go_back(session)?,
            Command::QuickSave => {
                let state = engine.snapshot().map_err(Trouble::from)?;
                let (contents, hands) = (self.disks.contents(), self.hands.clone());
                self.quick = Some(Quick { state, cycles: self.cycles, ahead: self.ahead, contents, hands });
            }
            Command::QuickLoad => self.quick_load()?,
            Command::Panel { open } => {
                self.pause(*open);
                if *open {
                    return Ok(Answer::Paused(self.engine.text()));
                }
            }
            Command::Set(Setting::Volume(volume)) => self.sound.set_volume(*volume),
            Command::Set(Setting::Disk(speed)) => self.speed = *speed,
            Command::Screenshot { of, .. } => {
                let picture = match of {
                    PictureOf::Graphics => engine.graphics(),
                    _ => Some(engine.picture()),
                };
                let picture = picture.ok_or_else(|| Trouble::plain("The engine cannot show the graphics alone."))?;
                return Ok(Answer::Picture(picture.width as u32, picture.height as u32, picture.rgba.into_owned()));
            }
            Command::Report { .. } => return Ok(Answer::Report(self.report())),
            Command::Quit { lose_changes } => {
                let saved = self.save(None);
                if !lose_changes {
                    saved?;
                }
                self.sound.stop();
                self.tell_notes(true);
                return Ok(Answer::Ended);
            }
            // These are for the window, and `run-until` was handled before.
            Command::Set(_) | Command::AddDisk { .. } | Command::ReleaseMouse | Command::RunUntil { .. } => {}
        }
        Ok(Answer::Done)
    }

    fn type_text(&mut self, bytes: &[u8]) -> Result<(), Trouble> {
        if self.typed.len() + bytes.len() > LONGEST_PASTE {
            return Err(Trouble::plain("This text is too long for the keyboard of a PC-98."));
        }
        self.typed.extend(bytes);
        Ok(())
    }

    // ---- disks

    fn tell_disks(&self) {
        let (disks, floppies, cd) = self.disks.facts();
        self.tell(News::Disks(disks, floppies, cd));
    }

    fn insert(&mut self, drive: Drive, medium: &Medium) -> Result<(), Trouble> {
        if drive == Drive::Cd {
            return match medium {
                Medium::File(file) => self.insert_cd(file),
                Medium::Number(_) => Err(Trouble::new("no-such-drive")),
            };
        }
        if !drive.is_floppy() {
            return Err(Trouble::new("no-such-drive"));
        }
        let entry = match medium {
            Medium::Number(number) => self
                .disks
                .by_number(*number)
                .ok_or_else(|| Trouble::plain(format!("The title has no disk {number}.")))?,
            Medium::File(file) => self.disks.by_file(file)?,
        };
        let other = if drive == Drive::Fdd1 { Drive::Fdd2 } else { Drive::Fdd1 };
        if self.disks.inside(other).is_some_and(|inside| inside.file == entry.file) {
            return Err(Trouble::plain("This disk is in the other drive."));
        }
        // The same disk again: what was written to it must be in the file before it is read.
        self.save(Some(drive))?;
        let disk = read(drive, &entry)?;
        self.exchange_disk(drive, entry, disk)
    }

    /// Takes out what is in the drive, which is saved, and puts the new disk in. If that fails, the old one goes back.
    fn exchange_disk(&mut self, drive: Drive, entry: Entry, disk: Disk) -> Result<(), Trouble> {
        let old = self.disks.inside(drive).cloned();
        let old = match &old {
            Some(entry) => {
                let image = self.engine.image_bytes(drive).zip(self.disks.kind(drive));
                self.engine.eject(drive).map_err(Trouble::from)?;
                image.map(|(image, kind)| Disk { drive, image, kind, protect: entry.protect })
            }
            None => None,
        };
        let form = (disk.kind, disk.image.len());
        if let Err(error) = self.engine.insert(disk) {
            if let Some(old) = old
                && self.engine.insert(old).is_err()
            {
                self.disks.take(drive);
                self.tell_drive(drive, DriveState::Ejected);
                self.tell_disks();
            }
            return Err(error.into());
        }
        if self.disks.inside(drive).is_some() {
            self.disks.take(drive);
            self.tell_drive(drive, DriveState::Ejected);
        }
        self.disks.put(drive, entry, form);
        self.tell_drive(drive, DriveState::Inserted);
        self.tell_disks();
        Ok(())
    }

    fn insert_cd(&mut self, file: &std::path::Path) -> Result<(), Trouble> {
        let label = file.file_stem().unwrap_or_default().to_string_lossy().into_owned();
        let file = file.canonicalize().map_err(|error| file_trouble(&label, error))?;
        if !self.setup.job.machine.model.has_cd_drive() {
            return Err(Trouble::new("no-such-drive"));
        }
        let old = self.disks.cd.take();
        if old.is_some() {
            self.engine.eject_cd();
        }
        if let Err(error) = self.engine.insert_cd(&file) {
            self.disks.cd = old.filter(|(old, _)| self.engine.insert_cd(old).is_ok());
            return Err(error.into());
        }
        if old.is_some() {
            self.tell_drive(Drive::Cd, DriveState::Ejected);
        }
        self.disks.cd = Some((file, label));
        self.tell_drive(Drive::Cd, DriveState::Inserted);
        self.tell_disks();
        Ok(())
    }

    fn eject(&mut self, drive: Drive) -> Result<(), Trouble> {
        if drive == Drive::Cd {
            if self.disks.cd.take().is_none() {
                return Ok(());
            }
            self.engine.eject_cd();
        } else {
            if self.disks.inside(drive).is_none() {
                return Ok(());
            }
            self.save(Some(drive))?;
            self.engine.eject(drive).map_err(Trouble::from)?;
            self.disks.take(drive);
        }
        self.tell_drive(drive, DriveState::Ejected);
        self.tell_disks();
        Ok(())
    }

    fn new_disk(&mut self, size: DiskSize, label: &str, drive: Option<Drive>) -> Result<(), Trouble> {
        if let Some(drive) = drive {
            // Before a file is made: the disk in the drive must be safe.
            self.save(Some(drive))?;
        }
        let floppy = if size == DiskSize::Large { NewFloppy::Large } else { NewFloppy::Small };
        let (kind, image) = floppy.image();
        let ending = pc98_contract::form::Word::word(kind);
        let entry = self.disks.add_new(label, ending, &image)?;
        self.tell_disks();
        match drive {
            Some(drive) => self.exchange_disk(drive, entry, Disk { drive, image, kind, protect: false }),
            None => Ok(()),
        }
    }

    fn quick_load(&mut self) -> Result<(), Trouble> {
        // The disks that are in the drives now stay safe in their files.
        self.save(None)?;
        // Taken out while it is used, and always put back.
        let Some(quick) = self.quick.take() else { return Err(Trouble::plain("There is no quick save.")) };
        let result = self.set_back(&quick);
        self.quick = Some(quick);
        result
    }

    fn set_back(&mut self, quick: &Quick) -> Result<(), Trouble> {
        self.engine.restore(&quick.state).map_err(Trouble::from)?;
        self.hands.tell_again(&mut *self.engine, &quick.hands);
        self.hands.forget_plans(&mut *self.engine);
        self.cycles = quick.cycles;
        self.ahead = quick.ahead;
        self.disks.go_back_to(quick.contents.clone(), quick.cycles as f64 / self.hz);
        self.look_again();
        Ok(())
    }

    /// The machine is another one now, or at another time.
    fn look_again(&mut self) {
        self.typed.clear();
        self.type_at = 0;
        self.last_note = f64::MIN;
        self.notes_told = self.now();
        self.is_off = false;
        self.number = None;
        let now = self.now();
        self.lights.iter_mut().for_each(|light| light.until = now);
        self.sound.stop();
        self.setup.clock.set(self.now());
        self.look_at_picture();
        self.tell_disks();
    }

    /// Puts the files of an earlier session back and switches the computer off and on, because no program expects its
    /// disks to change like this.
    fn go_back(&mut self, session: &str) -> Result<(), Trouble> {
        self.save(None)?;
        self.disks.go_back(session).map_err(|error| Trouble::plain(error.reason))?;
        let images = self.disks.read_all()?;
        self.engine = Self::switch_on(&self.setup, images).map_err(|(trouble, _)| trouble)?;
        self.hands.tell_again(&mut *self.engine, &Hands::default());
        self.quick = None;
        self.ahead = 0;
        self.look_again();
        Ok(())
    }

    fn report(&self) -> Vec<String> {
        let machine = &self.setup.job.machine;
        let mut lines = vec![
            format!("Engine: {}", self.engine.name()),
            format!(
                "Computer: {}, {:.2} MHz, {} BIOS, DOS {}",
                machine.model,
                self.hz / 1e6,
                machine.bios,
                machine.dos
            ),
            format!("Start device: {}", machine.boot),
            format!("Sound board: {}", self.setup.job.sound.board),
            format!("Pictures in a second: {:.3}", self.engine.picture_hz()),
            format!("Time inside the machine: {:.1} seconds", self.now()),
            format!("Times that the sound ran out: {}", self.sound.gaps),
            format!("Disks that are not saved: {}", self.unsaved.len()),
            String::new(),
            format!("The last {LOG} unknown BIOS calls and ports:"),
        ];
        lines.extend(self.log.iter().cloned());
        lines
    }
}

/// How much faster a title with so many pictures in a second must run to be in step with a monitor. If no whole number
/// of its pictures comes near, it runs as for 60 Hz.
fn in_step(monitor: f64, picture_hz: f64) -> f64 {
    let picture_hz = picture_hz.max(1.0);
    let ratio =
        (1..=8).map(|times| monitor / f64::from(times) / picture_hz).find(|ratio| (0.92..=1.08).contains(ratio));
    ratio.unwrap_or(60.0 / picture_hz).clamp(0.9, 1.1)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn in_step_with_the_monitor() {
        let near = |ratio: f64, wanted: f64| (ratio - wanted).abs() < 0.001;
        assert!(near(in_step(60.0, 56.42), 1.0634));
        assert!(near(in_step(59.94, 59.94), 1.0));
        // 120 Hz: every picture twice. 165 Hz: three times 55.
        assert!(near(in_step(120.0, 56.42), 1.0634));
        assert!(near(in_step(165.0, 56.42), 0.9748));
        // 144 Hz fits nowhere.
        assert!(near(in_step(144.0, 56.42), 1.0634));
        assert!(in_step(0.0, 0.0) <= 1.1);
    }
}
