// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! The main thread of a running title: window, keyboard, mouse, controllers and panel. It never waits for the machine.

use std::{
    collections::HashMap,
    fs::{self, OpenOptions},
    io::Write,
    path::{Path, PathBuf},
    sync::{
        Arc, Mutex, PoisonError,
        atomic::{AtomicBool, Ordering},
        mpsc::{RecvTimeoutError, Sender, channel},
    },
    thread::JoinHandle,
    time::{Duration, Instant},
};

use pc98_contract::{
    control::{Command, Event as Told, KeyAction, Medium, PictureOf, Session, Setting, StopReason, exit, reason},
    engine::{Drive, MOUSE_LEFT, MOUSE_RIGHT},
    job::{Drawing, Job, KeyMode, Pace, PadMode, Shape},
    sha256,
};
use pc98_present::{
    Layer, Place, Shot, lost,
    sdl3::{
        self, clipboard, dialog,
        event::{Event, EventPump, WindowEvent},
        gamepad::GamepadSubsystem,
        keyboard::{self, Mod},
        mouse::MouseButton,
        surface::Surface,
    },
};

use crate::{
    control::{Control, Teller},
    disks, engines,
    frame::{Exchange, Frame},
    goodbye,
    hands::Who,
    keymap::{self, place},
    layout,
    machine::{self, Setup},
    mail::{Answer, Ask, Clock, Inbox, Message, News, Outbox, Token, mailbox},
    media::sjis,
    pads::{Act, Pads},
    panel::{self, Facts, Fit, Image, Input, Outcome, Panel, Trouble, screen},
    pointer::Pointer,
    roms, system,
    view::{self, View},
};

/// The key for the panel when the job names one that does not exist.
const PANEL_KEY: &str = "Right Ctrl";
/// The pointer rests at the upper edge for so long before the panel opens. On its way to the title bar it is faster.
const EDGE: Duration = Duration::from_millis(400);
/// So many rows of the screen are the upper edge.
const EDGE_ROWS: f32 = 6.0;
/// The panel is told the time this often.
const TICK: Duration = Duration::from_millis(100);
/// The machine gets so long to end when everything is saved.
const PATIENCE: Duration = Duration::from_secs(10);
/// It gets so long to save everything. A large hard disk on a slow drive takes its time.
const LONGEST_SAVE: Duration = Duration::from_secs(60);
/// Endings of floppy images for the file dialog.
const FLOPPIES: &str = "d88;d98;88d;98d;hdm;tfd;xdf;dup;2hd;fdi;nfd;dcp;dcu;fdd;fim;dip;D88;HDM;FDI;NFD";
/// The same for CD images.
const CDS: &str = "cue;ccd;chd;iso;CUE;CCD;ISO";

/// The picture that lies over the picture of the machine.
struct Over {
    image: Option<Image>,
    stamp: u64,
    is_old: bool,
    fit: Fit,
}

struct App {
    job: Arc<Job>,
    font: Vec<u8>,
    /// Before the window, because it must end first.
    watch: Option<lost::Watch>,
    view: View,
    panel: Panel,
    over: Over,
    exchange: Arc<Exchange>,
    frame: Frame,
    must_draw: bool,
    asks: Option<Sender<Ask>>,
    machine: Option<JoinHandle<()>>,
    /// See [`Setup::is_safe`].
    is_safe: Arc<AtomicBool>,
    outbox: Outbox,
    teller: Teller,
    /// The machine was told to stand still.
    paused: bool,
    /// The panel was open when we looked at it last.
    was_open: bool,
    steps: bool,
    began: Instant,

    /// The place of the key for the panel.
    panel_place: u32,
    /// The PC-98 key that each key of the keyboard holds down.
    pressed: HashMap<u32, u8>,
    typing: bool,
    caught: bool,
    buttons: u8,
    /// Parts of a point that the mouse has moved.
    rest: (f32, f32),
    /// The pointer over the open panel.
    pointer: Pointer,
    /// Since when the pointer is at the upper edge. `None` also after the panel was opened from there.
    edge: Option<Instant>,
    edge_is_used: bool,
    pads: Pads,
    gamepads: Option<GamepadSubsystem>,
    /// The window has the size that we gave it for a picture of this size.
    fitted: Option<(u32, u32)>,
    /// Where an input method was told to be.
    writing_at: Option<Place>,

    /// The machine could not be started: the exit code.
    failure: Option<u8>,
    /// The answer to the last wish to end is still missing, since this moment.
    ending: Option<Instant>,
    /// The machine did not answer for so long that nobody waits for it any more.
    is_given_up: bool,
    finished: Option<(StopReason, u8)>,
}

/// The last words to the program at the control socket. They can come from any thread, and only the first ones count.
#[derive(Clone)]
struct Farewell {
    teller: Teller,
    control: Arc<Mutex<Option<Control>>>,
}

impl Farewell {
    fn say(&self, reason: StopReason) {
        self.teller.tell(Told::Stopped { reason });
        let control = self.control.lock().unwrap_or_else(PoisonError::into_inner).take();
        if let Some(control) = control {
            control.close();
        }
    }
}

/// Lets the machine save everything and end. This also works when the main thread does not run any more.
fn leave(asks: &Sender<Ask>, is_safe: &AtomicBool) -> Result<(), String> {
    let (reply, answer) = channel();
    _ = asks.send(Ask::Leave(reply));
    match answer.recv_timeout(LONGEST_SAVE) {
        Ok(saved) => saved.map_err(|trouble| words(&trouble)),
        // It had ended before.
        Err(RecvTimeoutError::Disconnected) if is_safe.load(Ordering::Acquire) => Ok(()),
        Err(RecvTimeoutError::Disconnected) => Err("The machine did not run, so nothing was saved.".into()),
        Err(RecvTimeoutError::Timeout) => Err("The machine does not answer. The last changes may be lost.".into()),
    }
}

/// Runs a title until its window closes. Returns the exit code.
pub fn play(job: Job) -> u8 {
    if let Err(error) = disks::one_file_each(&job) {
        eprintln!("pc98play: {error}");
        return exit::USAGE;
    }
    if let Some(cores) = job.cores {
        system::limit_processors(cores);
    }
    system::catch_signals();
    let steps = job.control.as_ref().is_some_and(|control| control.pace == Pace::Steps);
    let clock = Arc::new(Clock::default());
    let teller = Teller::new(clock.clone(), steps);
    let (outbox, inbox) = mailbox();
    // Before the window opens, and before other threads run.
    let control = match job.control.as_ref().map(|control| Control::open(&control.socket, &teller, &outbox)) {
        Some(Err(error)) => {
            eprintln!("pc98play: The control socket cannot be made: {}", system::words(error));
            return exit::FAILED;
        }
        control => control.and_then(Result::ok),
    };
    let farewell = Farewell { teller: teller.clone(), control: Arc::new(Mutex::new(control)) };
    let result = open_and_run(job, steps, &teller, outbox, &inbox, clock, &farewell);
    let (why, code) = result.unwrap_or_else(|error| {
        eprintln!("pc98play: {error}");
        teller.ready("none");
        (StopReason::Failed, exit::FAILED)
    });
    // Orders that nobody can carry out any more get their answer when they are dropped.
    inbox.look();
    while inbox.next().is_some() {}
    farewell.say(why);
    code
}

fn open_and_run(
    job: Job,
    steps: bool,
    teller: &Teller,
    outbox: Outbox,
    inbox: &Inbox,
    clock: Arc<Clock>,
    farewell: &Farewell,
) -> Result<(StopReason, u8), String> {
    let end_with = |why, code| {
        let farewell = farewell.clone();
        goodbye::when_lost(move || {
            farewell.say(why);
            code
        });
    };
    end_with(StopReason::Failed, exit::FAILED);
    view::prepare(&job.title.app_id, &job.title.name, job.window.display);
    let no_window = |error: String| format!("No window can be opened: {error}");
    let (sdl, video) = view::start().map_err(no_window)?;
    let roms = Arc::new(roms::load(&job.roms)?);
    let first_size = |room: (u32, u32)| {
        let (picture, shape) = ((640, 400), job.window.shape);
        // The bar of the window and those of the desktop need some room too.
        let room = (room.0, room.1.saturating_sub(room.1 / 25));
        let scale = job.window.scale.unwrap_or_else(|| layout::whole_multiple(room, picture, shape));
        layout::window_size(picture, shape, scale)
    };
    let mut view = View::open(&video, &job.title.name, &job.window, first_size, (320, 200)).map_err(no_window)?;
    // Without it the title runs all the same.
    let watch = lost::when_lost(view.window(), goodbye::lost).ok();
    if job.window.fullscreen {
        _ = view.window().set_fullscreen(true);
    }
    view.show();
    // The parts of SDL for sound and controllers stay open as long as the title runs.
    let _audio = if steps { None } else { sdl.audio().ok() };
    let gamepads = sdl.gamepad().ok();
    let mut events = sdl.event_pump().map_err(|error| error.to_string())?;

    let job = Arc::new(job);
    let exchange = Arc::new(Exchange::default());
    let (asks, for_machine) = channel();
    let is_safe = Arc::new(AtomicBool::new(false));
    let setup = Setup {
        job: job.clone(),
        roms: roms.clone(),
        build: engines::BUILD,
        asks: for_machine,
        outbox: outbox.clone(),
        teller: teller.clone(),
        exchange: exchange.clone(),
        clock,
        steps,
        is_safe: is_safe.clone(),
    };
    teller.tell(view.event());
    let mut app = App {
        watch,
        font: roms.font.clone(),
        panel: Panel::new(Facts::from_job(&job)),
        over: Over { image: None, stamp: 0, is_old: true, fit: Fit::new(640, 400, 400) },
        exchange,
        frame: Frame::default(),
        must_draw: true,
        asks: Some(asks.clone()),
        machine: None,
        is_safe: is_safe.clone(),
        outbox,
        teller: teller.clone(),
        paused: false,
        was_open: false,
        steps,
        began: Instant::now(),
        panel_place: 0,
        pressed: HashMap::new(),
        typing: false,
        caught: false,
        buttons: 0,
        rest: (0.0, 0.0),
        pointer: Pointer::default(),
        edge: None,
        edge_is_used: false,
        pads: Pads::new(&job.input.pad_keys),
        gamepads,
        fitted: Some(view.size()),
        writing_at: None,
        failure: None,
        ending: None,
        is_given_up: false,
        finished: None,
        view,
        job,
    };
    app.begin();
    // The window is there, with a picture in it, before the machine is built.
    app.draw()?;
    app.machine = Some(
        std::thread::Builder::new()
            .name("machine".into())
            .spawn(move || machine::run(setup))
            .map_err(|error| error.to_string())?,
    );
    let for_goodbye = farewell.clone();
    goodbye::when_lost(move || {
        let saved = leave(&asks, &is_safe);
        if let Err(error) = &saved {
            eprintln!("pc98play: {error}");
        }
        // The same as for a signal: most often the user logs out.
        for_goodbye.say(if saved.is_ok() { StopReason::Signal } else { StopReason::Failed });
        if saved.is_ok() { exit::GOOD } else { exit::FAILED }
    });
    let result = app.live(&mut events, inbox);
    let saved = app.save_the_rest();
    let (why, code) = app.finished.filter(|_| result.is_ok()).unwrap_or((StopReason::Failed, exit::FAILED));
    // Nothing can be lost any more. If the desktop goes away while the window closes, that changes nothing.
    end_with(why, code);
    app.close();
    if let (Err(_), Err(error)) = (&result, saved) {
        eprintln!("pc98play: {error}");
    }
    result.map(|()| (why, code))
}

impl App {
    /// The life of the window. An error: no way of drawing works any more.
    fn live(&mut self, events: &mut EventPump, inbox: &Inbox) -> Result<(), String> {
        let mut signals = 0;
        while self.finished.is_none() {
            if let Some(event) = events.wait_event_timeout(TICK) {
                self.event(event);
                while let Some(event) = events.poll_iter().next() {
                    self.event(event);
                }
            }
            // Asked before the mail is read: the last thing that the machine does is to send its answer.
            let is_over = self.machine.as_ref().is_some_and(JoinHandle::is_finished);
            inbox.look();
            while let Some(message) = inbox.next() {
                self.message(message);
            }
            if is_over {
                self.machine_is_over();
            }
            let now = system::signals();
            if now != signals {
                signals = now;
                self.signal();
            }
            self.look_around();
            self.draw()?;
        }
        Ok(())
    }

    fn begin(&mut self) {
        let facts = &mut self.panel.facts;
        facts.locale = view::locale();
        self.choose_panel_key(&self.job.input.panel_key.clone()).unwrap_or_else(|_| {
            _ = self.choose_panel_key(PANEL_KEY);
            self.panel.facts.settings.panel_key = PANEL_KEY.into();
        });
        for note in &self.job.notes {
            self.panel.note(note);
        }
        let key = self.panel.facts.settings.panel_key.clone();
        self.panel.note_code("start-hint", &[("key", &key)]);
        self.tell_software();
        self.panel.facts.report_file = (1..1000)
            .map(|number| self.job.title_folder.join(format!("report-{number}.txt")))
            .find(|path| fs::symlink_metadata(path).is_err());
        if self.job.window.smooth {
            self.ask(Ask::InStepWith(Some(self.monitor())));
        }
    }

    /// Says so when nobody asked for the slow way of drawing.
    fn tell_software(&mut self) {
        if self.view.is_software() && self.job.window.drawing != Drawing::Software {
            self.panel.note_code("drawn-by-processor", &[]);
        }
    }

    /// How many pictures the monitor shows in a second.
    fn monitor(&self) -> f64 {
        self.view.window().refresh_rate().map_or(60.0, f64::from)
    }

    /// Sends something to the machine. False when it does not run.
    fn ask(&self, ask: Ask) -> bool {
        self.asks.as_ref().is_some_and(|asks| asks.send(ask).is_ok())
    }

    // ---- the end

    fn end(&mut self, why: StopReason) {
        if self.failure.is_some() {
            self.fail();
        } else if self.ending.is_none() && self.finished.is_none() {
            let command = Command::Quit { lose_changes: false };
            self.ending = Some(Instant::now());
            if !self.ask(Ask::Do { command, who: Who::User, token: Token::End(why) }) {
                self.finished = Some((why, exit::GOOD));
            }
        }
    }

    /// The system or a person wants the program to end. Logging out often sends two different signals at once, so
    /// another one is no answer to the question what to do with a disk that cannot be saved: it is only tried again.
    fn signal(&mut self) {
        if self.ending.is_some_and(|since| since.elapsed() >= LONGEST_SAVE) {
            self.is_given_up = true;
            self.finished.get_or_insert((StopReason::Signal, exit::FAILED));
        }
        self.end(StopReason::Signal);
    }

    fn fail(&mut self) {
        let code = self.failure.unwrap_or(exit::FAILED);
        self.finished.get_or_insert((StopReason::Failed, code));
    }

    /// Saves what is not saved yet. That is only so when the window ends because of a failure.
    fn save_the_rest(&mut self) -> Result<(), String> {
        self.release_mouse();
        match &self.asks {
            Some(asks) if self.machine.is_some() && !self.is_given_up => leave(asks, &self.is_safe),
            _ => Ok(()),
        }
    }

    /// Waits for the machine, but not for ever.
    fn close(&mut self) {
        self.watch = None;
        self.asks = None;
        let Some(machine) = self.machine.take() else { return };
        let until = Instant::now() + PATIENCE;
        while !machine.is_finished() && Instant::now() < until {
            std::thread::sleep(Duration::from_millis(2));
        }
        if machine.is_finished() {
            _ = machine.join();
        }
    }

    // ---- commands

    /// Carries out a command, or hands it on to the machine.
    fn carry_out(&mut self, command: Command, who: Who, token: Token) {
        let refuse = |reason: &str| Err(Trouble::plain(reason));
        let result = match &command {
            Command::Set(setting) if !matches!(setting, Setting::Volume(_) | Setting::Disk(_)) => self.set(setting),
            Command::ReleaseMouse => {
                self.release_mouse();
                Ok(Told::Done)
            }
            Command::Screenshot { file, of: PictureOf::Window } => {
                let file = file.clone();
                match self.shot() {
                    Ok(shot) => {
                        self.write_picture(command, token, file, shot.width, shot.height, shot.rgba);
                        return;
                    }
                    Err(error) => refuse(&error),
                }
            }
            Command::AddDisk { .. } if self.steps || self.view.session() == Session::Offscreen => {
                refuse("There is nobody who could choose a file.")
            }
            Command::AddDisk { drive } => match self.choose_file(*drive, &command, &token) {
                Ok(()) => return,
                Err(error) => refuse(&error),
            },
            _ => {
                let ask = Ask::Do { command: command.clone(), who, token: token.clone() };
                if self.ask(ask) {
                    return;
                }
                match command {
                    Command::Quit { .. } => {
                        self.answered(command, token, Answer::Ended);
                        return;
                    }
                    // A message about the start can be read and closed without a machine.
                    Command::Panel { .. } => Ok(Told::Done),
                    _ => refuse("The machine does not run."),
                }
            }
        };
        self.settle(command, token, result);
    }

    /// Gives the answer to the one who waits for it.
    fn settle(&mut self, command: Command, token: Token, result: Result<Told, Trouble>) {
        self.over.is_old = true;
        match token {
            Token::Panel => {
                let outcome = result.map_or_else(Outcome::Refused, |_| Outcome::Done);
                let next = self.panel.answer(outcome);
                self.give(next);
            }
            Token::Order(reply) => {
                let event = match result {
                    Ok(event) => {
                        self.panel.did(&command);
                        event
                    }
                    Err(trouble) => Told::Refused { reason: words(&trouble) },
                };
                reply.give(event);
            }
            Token::None | Token::End(_) => match result {
                Ok(_) => self.panel.did(&command),
                Err(trouble) => self.show(&trouble),
            },
        }
        self.sync();
    }

    /// Shows a stop, when somebody sits in front of the window.
    fn show(&mut self, trouble: &Trouble) {
        if self.steps {
            eprintln!("pc98play: {}", words(trouble));
        } else {
            self.panel.tell(trouble);
            self.over.is_old = true;
        }
    }

    /// Carries out what came out of the panel.
    fn give(&mut self, command: Option<Command>) {
        if let Some(command) = command {
            self.carry_out(command, Who::User, Token::Panel);
        }
    }

    fn tell_panel(&mut self, input: Input) {
        let next = self.panel.input(input);
        self.over.is_old = true;
        self.give(next);
        self.sync();
    }

    fn set(&mut self, setting: &Setting) -> Result<Told, Trouble> {
        match setting {
            Setting::Fullscreen(on) => {
                let done = self.view.window().set_fullscreen(*on);
                done.map_err(|error| Trouble::plain(error.to_string()))?;
            }
            Setting::PanelKey(name) => self.choose_panel_key(name)?,
            Setting::Smooth(on) => _ = self.ask(Ask::InStepWith(on.then(|| self.monitor()))),
            Setting::Scale(scale) => {
                self.panel.facts.settings.scale = *scale;
                self.fit_window();
            }
            Setting::Shape(shape) => {
                self.panel.facts.settings.shape = *shape;
                if self.panel.facts.settings.scale.is_some() {
                    self.fit_window();
                } else if self.has_our_size() {
                    let height = self.view.size().1;
                    self.resize(layout::width_for(height, self.picture_size(), *shape), height);
                }
            }
            Setting::Keys(_) | Setting::Pad(_) => self.let_go(),
            Setting::Language(_) | Setting::Volume(_) | Setting::Disk(_) => {}
        }
        self.must_draw = true;
        Ok(Told::Done)
    }

    fn choose_panel_key(&mut self, name: &str) -> Result<(), Trouble> {
        let place = keyboard::place_from_name(name).ok_or_else(|| Trouble::plain("There is no key with this name."))?;
        self.panel.let_go();
        self.panel_place = place;
        let places = keymap::special_places(is_japanese(), Some(place));
        let names = places.into_iter().map(|(code, place)| (code, keyboard::place_name(place)));
        self.panel.facts.key_places = names.collect();
        Ok(())
    }

    fn choose_file(&self, drive: Drive, command: &Command, token: &Token) -> Result<(), String> {
        let (name, endings) = if drive == Drive::Cd { ("CD images", CDS) } else { ("Floppy images", FLOPPIES) };
        let (outbox, command, token) = (self.outbox.clone(), command.clone(), token.clone());
        let done = move |choice: dialog::Choice| {
            outbox.send(Message::Chosen(command, token, choice.ok().flatten()));
        };
        dialog::open_file(self.view.window(), &[(name, endings), ("All files", "*")], None, done)
            .map_err(|error| error.to_string())
    }

    /// Writes a picture with a helper, because packing it takes some time.
    fn write_picture(&self, command: Command, token: Token, file: PathBuf, width: u32, height: u32, rgba: Vec<u8>) {
        self.help(command, token, move || {
            let sum = sha256::hex(&rgba);
            let png = Surface::from_rgba8(width, height, &rgba)
                .and_then(|surface| surface.save_png())
                .map_err(|error| Trouble::plain(error.to_string()))?;
            write_new(&file, &png)?;
            Ok(Told::Picture { file, width, height, sha256: sum })
        });
    }

    fn help(&self, command: Command, token: Token, work: impl FnOnce() -> Result<Told, Trouble> + Send + 'static) {
        let outbox = self.outbox.clone();
        let (for_helper, spare) = (token.clone(), command.clone());
        let helper = std::thread::Builder::new()
            .name("helper".into())
            .spawn(move || outbox.send(Message::Finished(command, for_helper, work())));
        if helper.is_err() {
            let trouble = Trouble::plain("The system starts no more threads.");
            self.outbox.send(Message::Finished(spare, token, Err(trouble)));
        }
    }

    // ---- what the other threads tell

    fn message(&mut self, message: Message) {
        match message {
            Message::News(news) => self.news(news),
            Message::Order(command, reply) => self.carry_out(command, Who::Control, Token::Order(reply)),
            Message::ControlGone => {
                self.ask(Ask::Forget);
                self.ask(Ask::LetGo(Who::Control, Vec::new()));
            }
            Message::Finished(command, token, result) => self.settle(command, token, result),
            Message::Chosen(Command::AddDisk { drive }, token, Some(file)) => {
                self.carry_out(Command::Insert { drive, disk: Medium::File(file) }, Who::User, token);
            }
            Message::Chosen(command, token, _) => match token {
                Token::Panel => {
                    let next = self.panel.answer(Outcome::Cancelled);
                    self.give(next);
                    self.sync();
                }
                token => self.settle(command, token, Err(Trouble::plain("No file was chosen."))),
            },
        }
    }

    fn news(&mut self, news: News) {
        self.over.is_old = true;
        match news {
            News::Ready { engine, mhz, picture_hz, sessions } => {
                self.teller.ready(&engine);
                let facts = &mut self.panel.facts;
                (facts.engine, facts.mhz, facts.picture_hz) = (engine, mhz, picture_hz);
                facts.sessions =
                    sessions.into_iter().rev().map(|name| panel::Session { label: name.clone(), name }).collect();
            }
            News::Failed(trouble, cannot) => {
                self.teller.ready("none");
                self.failure = Some(if cannot { exit::CANNOT } else { exit::FAILED });
                eprintln!("pc98play: {}", words(&trouble));
                if self.steps || self.ending.is_some() {
                    self.fail();
                } else {
                    self.panel.tell(&trouble);
                }
            }
            News::Answered(command, token, answer) => self.answered(command, token, answer),
            News::Drive(drive, state) => _ = self.panel.drive(drive, state),
            News::Disks(disks, floppies, cd) => {
                let facts = &mut self.panel.facts;
                (facts.disks, facts.floppy_drives, facts.cd) = (disks, floppies, cd);
            }
            News::Unsaved(names) => self.panel.facts.unsaved = names,
            News::Note(text) => self.panel.note(&text),
            News::SaveFailed(None) => self.panel.facts.failed = None,
            News::SaveFailed(Some(trouble)) => {
                let disk = trouble.values.iter().find(|(name, _)| name == "disk");
                let disk = disk.map(|(_, disk)| disk.clone()).unwrap_or_default();
                let before = self.panel.facts.failed.replace((disk, trouble.detail.clone()));
                if before.is_none() && self.ending.is_none() {
                    self.show(&trouble);
                }
            }
            News::NotBootable(why) => {
                let boot = self.job.machine.boot.drive();
                let drive = boot.map_or("the drive", |drive| self.panel.drive_name(drive)).to_owned();
                self.show_stop(&Trouble::new("not-bootable").with("drive", drive).because(why));
            }
            News::Halted => self.show_stop(&Trouble::new("halted")),
            News::ProgramEnded => {
                if self.job.program.is_some() {
                    self.end(StopReason::ProgramEnded);
                }
            }
            News::PowerOff => self.end(StopReason::PowerOff),
            News::NoSound(lost) => self.panel.note_code(if lost { "sound-lost" } else { "no-sound" }, &[]),
        }
        self.sync();
    }

    /// Something that a test hears as an event and a person sees as a message.
    fn show_stop(&mut self, trouble: &Trouble) {
        if !self.steps {
            self.panel.tell(trouble);
        }
    }

    fn answered(&mut self, command: Command, token: Token, answer: Answer) {
        let result = match answer {
            Answer::Ended => {
                let why = match &token {
                    Token::End(why) => *why,
                    Token::Order(reply) => {
                        reply.give(Told::Done);
                        StopReason::Quit
                    }
                    Token::Panel | Token::None => StopReason::Closed,
                };
                self.finished.get_or_insert((why, exit::GOOD));
                return;
            }
            Answer::Done => Ok(Told::Done),
            Answer::Paused(text) => {
                self.paused = true;
                self.panel.facts.screen = text;
                self.panel.facts.clipboard = if self.steps { None } else { clipboard::text().ok().flatten() };
                Ok(Told::Done)
            }
            Answer::Text(text) if command == Command::Copy => {
                let lines = text.as_ref().map(screen::lines).unwrap_or_default().join("\n");
                match lines.trim_end() {
                    "" => Err(Trouble::new("no-text")),
                    text => clipboard::set_text(text)
                        .map(|()| Told::Done)
                        .map_err(|error| Trouble::plain(error.to_string())),
                }
            }
            Answer::Text(layer) => {
                Ok(Told::Text { lines: layer.as_ref().map(screen::lines).unwrap_or_default(), layer })
            }
            Answer::Picture(width, height, rgba) => {
                if let Command::Screenshot { file, .. } = &command {
                    let file = file.clone();
                    self.write_picture(command, token, file, width, height, rgba);
                }
                return;
            }
            Answer::Report(lines) => {
                if let Command::Report { file } = &command {
                    let (file, text) = (file.clone(), self.report(lines));
                    self.help(command, token, move || write_new(&file, text.as_bytes()).map(|()| Told::Done));
                }
                return;
            }
            Answer::Refused(trouble) => {
                if let Token::End(_) = token {
                    self.ending = None;
                    if self.steps {
                        eprintln!("pc98play: {}", words(&trouble));
                        self.fail();
                    } else {
                        self.panel.cannot_close(&trouble);
                        self.over.is_old = true;
                        self.sync();
                    }
                    return;
                }
                Err(trouble)
            }
        };
        self.settle(command, token, result);
    }

    /// The report of design 7.5: nothing about the user, no name of a title and no path.
    fn report(&self, of_machine: Vec<String>) -> String {
        let settings = &self.panel.facts.settings;
        let window = match self.view.event() {
            Told::Window { session, path, driver } => format!("{session}, {path}, {driver}"),
            _ => String::new(),
        };
        let size = self.view.size();
        let mut lines = vec![
            format!("pc98play {}", env!("CARGO_PKG_VERSION")),
            format!("Window: {window}"),
            format!("Size of the window: {} x {} points", size.0, size.1),
            format!("Sound: {}", sdl3::stream::driver().unwrap_or_else(|| "none".into())),
            format!(
                "Settings: shape {}, smooth {}, volume {}, disk {}, keys {}, controller {}",
                settings.shape, settings.smooth, settings.volume, settings.disk, settings.keys, settings.pad
            ),
        ];
        lines.extend(of_machine);
        lines.push(String::new());
        lines.join("\n")
    }

    /// Brings machine, keyboard and mouse into line with what the panel does now.
    fn sync(&mut self) {
        let open = self.panel.is_open();
        if open && !self.paused {
            self.ask(Ask::Pause(true));
        } else if !open && self.paused {
            self.ask(Ask::Pause(false));
        }
        self.paused = open;
        if open && !self.was_open {
            self.pointer.rest();
            self.release_mouse();
            self.let_go();
        }
        self.was_open = open;
        let typing = self.panel.facts.settings.keys == KeyMode::Character && !open;
        if typing != self.typing {
            let window = self.view.window();
            _ = if typing { window.start_text_input() } else { window.stop_text_input() };
            self.typing = typing;
            self.exchange.want_cursor(typing);
        }
        if self.failure.is_some() && !open {
            self.fail();
        }
    }

    // ---- what the user does

    fn event(&mut self, event: Event) {
        let is_input = !matches!(event, Event::Quit | Event::Window { .. });
        if self.steps && (is_input || matches!(event, Event::Window { win_event: WindowEvent::FocusLost })) {
            // A run that must be equal every time gets its input over the control socket only.
            return;
        }
        match event {
            Event::Quit => self.end(StopReason::Signal),
            Event::Window { win_event } => self.window_event(win_event),
            Event::KeyDown { place, key, keymod, repeat, .. } => self.key_down(place, key, &keymod, repeat),
            Event::KeyUp { place, .. } => self.key_up(place),
            Event::TextInput { text } if self.typing && !self.panel.takes_keys() => {
                self.ask(Ask::Type(sjis::encode_text(&text, b'?').0));
            }
            Event::MouseMotion { x, y, xrel, yrel } => self.pointer(x, y, xrel, yrel),
            Event::MouseButtonDown { mouse_btn, x, y, .. } => self.button_down(mouse_btn, x, y),
            Event::MouseButtonUp { mouse_btn, .. } => self.move_button(mouse_btn, false),
            Event::MouseWheel { y, .. } if self.panel.is_open() && y != 0.0 => {
                // SDL counts upwards.
                self.tell_panel(Input::Wheel(-(y.abs().ceil() * y.signum()) as i32));
            }
            Event::DropFile { file } => {
                let drive = self.panel.facts.last_read.unwrap_or(Drive::Fdd1);
                let command = Command::Insert { drive, disk: Medium::File(file) };
                self.carry_out(command, Who::User, Token::None);
            }
            Event::SoundDevices => _ = self.ask(Ask::SoundDevices),
            Event::GamepadAdded { which } => {
                if let Some(Ok(pad)) = self.gamepads.as_ref().map(|gamepads| gamepads.open(which)) {
                    self.pads.add(pad);
                    self.panel.facts.controllers = self.pads.names();
                }
            }
            Event::GamepadRemoved { which } => {
                let acts = self.pads.remove(which, self.pad_mode());
                self.panel.facts.controllers = self.pads.names();
                self.act(acts);
            }
            Event::GamepadButtonDown { which, button } => {
                let acts = self.pads.button(which, button, true, self.pad_mode(), self.panel.is_open());
                self.act(acts);
            }
            Event::GamepadButtonUp { which, button } => {
                let acts = self.pads.button(which, button, false, self.pad_mode(), self.panel.is_open());
                self.act(acts);
            }
            Event::GamepadAxisMotion { which, axis, value } => {
                let acts = self.pads.axis(which, axis, value, self.pad_mode(), self.panel.is_open());
                self.act(acts);
            }
            _ => {}
        }
    }

    fn window_event(&mut self, event: WindowEvent) {
        // The window may have moved, or it lies under the pointer again.
        self.pointer.rest();
        match event {
            WindowEvent::CloseRequested => self.end(StopReason::Closed),
            WindowEvent::FocusLost => {
                self.release_mouse();
                self.let_go();
                self.panel.let_go();
                self.edge = None;
                self.ask(Ask::SaveSoon);
            }
            WindowEvent::PointerLeft => {
                self.edge = None;
                self.edge_is_used = false;
            }
            WindowEvent::EnteredFullscreen | WindowEvent::LeftFullscreen => {
                self.panel.facts.settings.fullscreen = self.view.window().is_fullscreen();
                self.over.is_old = true;
                self.must_draw = true;
            }
            WindowEvent::Other | WindowEvent::FocusGained => {}
            _ => {
                self.must_draw = true;
                if self.panel.facts.settings.smooth {
                    self.ask(Ask::InStepWith(Some(self.monitor())));
                }
            }
        }
    }

    fn pad_mode(&self) -> PadMode {
        self.panel.facts.settings.pad
    }

    fn act(&mut self, acts: Vec<Act>) {
        for act in acts {
            match act {
                Act::Joystick(port, state) => _ = self.ask(Ask::Pad(port, state)),
                Act::Key(key, down) => _ = self.ask(Ask::Key(key, down)),
                Act::Guide => self.tell_panel(Input::Toggle),
                Act::Panel(pad) => self.tell_panel(Input::Pad(pad)),
            }
        }
    }

    fn key_down(&mut self, place: u32, key: u32, held: &Mod, repeat: bool) {
        if place == self.panel_place {
            if !repeat {
                self.release_mouse();
                self.tell_panel(Input::PanelKey { down: true });
            }
            return;
        }
        let ctrl = held.lctrl() || held.rctrl();
        if matches!(place, place::RETURN | place::KP_ENTER) && held.alt() {
            if repeat {
            } else if ctrl {
                self.release_mouse();
                self.tell_panel(Input::Toggle);
            } else {
                let on = !self.panel.facts.settings.fullscreen;
                self.carry_out(Command::Set(Setting::Fullscreen(on)), Who::User, Token::None);
            }
            return;
        }
        if self.panel.takes_keys() {
            let Some(input) = panel_key(place, key) else { return };
            if self.panel.is_open() {
                self.tell_panel(Input::Key(input, held.shift()));
            } else if !repeat {
                self.tell_panel(Input::Key(input, held.shift()));
                self.shortcut(input);
            }
            return;
        }
        if repeat {
            // The keyboard of the PC-98 repeats by itself.
            return;
        }
        // Text comes as an event of its own. With Ctrl or Alt it is a command for the program.
        if self.typing && !ctrl && !held.alt() && keymap::gives_text(place, key, held.num()) {
            return;
        }
        let Some(code) = keymap::key_at(place, is_japanese()) else { return };
        if keymap::locks(code) {
            let down = !self.panel.facts.held.contains(&code);
            let action = if down { KeyAction::Down } else { KeyAction::Up };
            self.carry_out(Command::Key { key: code, action }, Who::User, Token::None);
        } else if self.ask(Ask::Key(code, true)) {
            self.pressed.insert(place, code);
        }
    }

    fn key_up(&mut self, place: u32) {
        if place == self.panel_place {
            self.tell_panel(Input::PanelKey { down: false });
        } else if let Some(code) = self.pressed.remove(&place) {
            // Two keys of the keyboard can be the same one, such as both Shift keys.
            if !self.pressed.values().any(|other| *other == code) {
                self.ask(Ask::Key(code, false));
            }
        }
    }

    /// The key for the panel is held, and a letter is pressed.
    fn shortcut(&mut self, key: panel::Key) {
        match key {
            panel::Key::Letter('s') => {
                let square = self.panel.facts.settings.shape == Shape::Square;
                let shape = if square { Shape::FourThree } else { Shape::Square };
                self.carry_out(Command::Set(Setting::Shape(shape)), Who::User, Token::None);
            }
            panel::Key::Letter('c') => self.carry_out(Command::Copy, Who::User, Token::None),
            panel::Key::Letter('v') => match clipboard::text().ok().flatten().filter(|text| !text.is_empty()) {
                Some(text) => {
                    let text = clean(&text);
                    self.carry_out(Command::Paste { text }, Who::User, Token::None);
                }
                None => self.show(&Trouble::new("no-clipboard-text")),
            },
            _ => {}
        }
        self.sync();
    }

    /// Everything that the user holds down is let go, except keys that are locked.
    fn let_go(&mut self) {
        self.pressed.clear();
        self.buttons = 0;
        self.ask(Ask::LetGo(Who::User, self.panel.facts.held.clone()));
        let acts = self.pads.let_all_go(self.pad_mode());
        self.act(acts);
    }

    fn pointer(&mut self, x: f32, y: f32, dx: f32, dy: f32) {
        if self.caught {
            self.rest.0 += dx;
            self.rest.1 += dy;
            let whole = (self.rest.0.trunc(), self.rest.1.trunc());
            self.rest = (self.rest.0 - whole.0, self.rest.1 - whole.1);
            if whole != (0.0, 0.0) {
                self.ask(Ask::Mouse(whole.0 as i16, whole.1 as i16, self.buttons));
            }
        } else if self.panel.is_open() {
            if self.pointer.is_moved_to(x, y) {
                let (x, y) = self.panel_point(x, y);
                self.tell_panel(Input::Point { x, y });
            }
        } else if y * self.view.density() >= EDGE_ROWS {
            self.edge = None;
            self.edge_is_used = false;
        } else if !self.edge_is_used {
            self.edge.get_or_insert_with(Instant::now);
        }
    }

    fn panel_point(&self, x: f32, y: f32) -> (i32, i32) {
        let density = self.view.density();
        self.over.fit.point(x * density, y * density)
    }

    fn button_down(&mut self, button: MouseButton, x: f32, y: f32) {
        if self.caught {
            if button == MouseButton::Middle {
                self.release_mouse();
            } else {
                self.move_button(button, true);
            }
        } else if self.panel.is_open() {
            if matches!(button, MouseButton::Left | MouseButton::Right) {
                let (x, y) = self.panel_point(x, y);
                self.tell_panel(Input::Press { x, y, other: button == MouseButton::Right });
            }
        } else if button == MouseButton::Left
            && self.asks.is_some()
            && self.view.window().set_relative_mouse_mode(true).is_ok()
        {
            self.caught = true;
            self.rest = (0.0, 0.0);
            self.name_window();
        }
    }

    fn move_button(&mut self, button: MouseButton, down: bool) {
        let bit = match button {
            MouseButton::Left => MOUSE_LEFT,
            MouseButton::Right => MOUSE_RIGHT,
            _ => return,
        };
        let buttons = if down { self.buttons | bit } else { self.buttons & !bit };
        if self.caught && buttons != self.buttons {
            self.buttons = buttons;
            self.ask(Ask::Mouse(0, 0, buttons));
        }
    }

    fn release_mouse(&mut self) {
        if self.caught {
            self.caught = false;
            _ = self.view.window().set_relative_mouse_mode(false);
            if self.buttons != 0 {
                self.buttons = 0;
                self.ask(Ask::Mouse(0, 0, 0));
            }
            self.name_window();
        }
    }

    /// The title bar has the name of the title, and the key that frees the mouse while it is caught.
    fn name_window(&self) {
        let title = &self.job.title.name;
        let key = &self.panel.facts.settings.panel_key;
        let window = self.view.window();
        if self.caught {
            let caught = Trouble::new("mouse-caught").with("title", title).with("key", key);
            window.set_title(&caught.say(self.panel.lang())[0]);
        } else {
            window.set_title(title);
        }
    }

    // ---- time and pictures

    /// The machine ends when it was asked to, or when it could not start. Otherwise it is a fault in the engine.
    fn machine_is_over(&mut self) {
        if self.failure.is_none() && self.finished.is_none() {
            let trouble = Trouble::plain("The engine has broken down. Disks are saved as they were at the last save.");
            self.news(News::Failed(trouble, false));
        }
    }

    /// Everything that happens by itself.
    fn look_around(&mut self) {
        if self.edge.is_some_and(|since| since.elapsed() >= EDGE) {
            self.edge = None;
            self.edge_is_used = true;
            if !self.panel.is_open() {
                self.tell_panel(Input::Toggle);
            }
        }
        self.over.is_old |= self.panel.tick(self.began.elapsed().as_secs_f64());
        // The window keeps its size when a program changes the size of its picture. A window that grows by itself can
        // leave the screen, and with Wayland a program cannot move its window back.
        self.must_draw |= self.exchange.take(&mut self.frame);
    }

    fn picture_size(&self) -> (usize, usize) {
        if self.frame.width == 0 { (640, 400) } else { (self.frame.width, self.frame.height) }
    }

    /// True while the user has not given the window another size.
    fn has_our_size(&self) -> bool {
        let (size, near) = (self.view.size(), |one: u32, two: u32| one.abs_diff(two) <= 4);
        self.fitted.is_some_and(|fitted| near(fitted.0, size.0) && near(fitted.1, size.1))
            && !self.view.window().is_fullscreen()
    }

    /// Gives the window the size for the picture: so many times as large as the user wants, or as the screen has room.
    fn fit_window(&mut self) {
        let window = self.view.window();
        if window.is_fullscreen() {
            return;
        }
        let (density, settings) = (self.view.density(), &self.panel.facts.settings);
        let real = |points: u32| (points as f32 * density) as u32;
        let room = window.display_usable_size().unwrap_or((1280, 800));
        let room = (real(room.0), real(room.1 - room.1 / 25));
        let picture = self.picture_size();
        let scale = settings.scale.unwrap_or_else(|| layout::whole_multiple(room, picture, settings.shape));
        let (width, height) = layout::window_size(picture, settings.shape, scale);
        self.resize(width, height);
    }

    /// Gives the window this size in points of the screen.
    fn resize(&mut self, width: u32, height: u32) {
        let density = self.view.density();
        let points = |real| layout::for_desktop(real, density);
        _ = self.view.window().set_size(points(width), points(height));
        self.fitted = Some((width, height));
        self.must_draw = true;
    }

    fn update_over(&mut self, size: (u32, u32)) {
        let fit = Fit::new(size.0 as i32, size.1 as i32, 400);
        if fit != self.over.fit {
            self.over.fit = fit;
            self.over.is_old = true;
        }
        if self.over.is_old {
            self.panel.resize(fit.width, fit.height);
            let image = self.panel.draw(&self.font);
            if image != self.over.image {
                self.over.image = image;
                self.over.stamp += 1;
                self.must_draw = true;
            }
            self.over.is_old = false;
        }
    }

    /// Where the picture of the machine lies.
    fn picture_place(&self, size: (u32, u32)) -> Place {
        let settings = &self.panel.facts.settings;
        layout::place(size, self.picture_size(), settings.shape, settings.scale)
    }

    fn draw(&mut self) -> Result<(), String> {
        let size = self.view.size();
        if size.0 == 0 || size.1 == 0 {
            return Ok(());
        }
        self.update_over(size);
        if !self.must_draw {
            return Ok(());
        }
        let (layers, place) = (layers(&self.frame, &self.over, self.picture_place(size)), self.picture_place(size));
        let (changed, shown) = self.view.draw(&layers)?;
        self.must_draw = !shown;
        if changed {
            self.teller.tell(self.view.event());
            self.tell_software();
        }
        self.tell_input_method(place);
        Ok(())
    }

    /// A picture of the window as it is now.
    fn shot(&mut self) -> Result<Shot, String> {
        let size = self.view.size();
        self.update_over(size);
        let place = self.picture_place(size);
        self.view.shot(&layers(&self.frame, &self.over, place))
    }

    /// The window of an input method opens beside the text cursor.
    fn tell_input_method(&mut self, place: Place) {
        let Some((row, column, columns)) = self.frame.cursor.filter(|_| self.typing) else { return };
        let rows = if self.frame.height == 480 { 30 } else { 25 };
        let (width, height) = (place.width as usize / columns.max(1), place.height as usize / rows);
        let at = Place {
            x: place.x + (column * width) as i32,
            y: place.y + (row * height) as i32,
            width: width as u32,
            height: height as u32,
        };
        if self.writing_at != Some(at) {
            self.writing_at = Some(at);
            let points = |real: i32| (real as f32 / self.view.density()) as i32;
            let (width, height) = (points(at.width as i32).max(1), points(at.height as i32).max(1));
            _ = self.view.window().set_text_input_area(points(at.x), points(at.y), width, height, 0);
        }
    }
}

/// The picture of the machine, and what lies over it.
fn layers<'a>(frame: &'a Frame, over: &'a Over, place: Place) -> Vec<Layer<'a>> {
    let mut layers = Vec::new();
    if frame.width > 0 {
        layers.push(Layer {
            width: frame.width as u32,
            height: frame.height as u32,
            rgba: &frame.rgba,
            stamp: frame.number,
            place,
            smooth: false,
        });
    }
    if let Some(image) = &over.image {
        let (width, height) = over.fit.drawn();
        layers.push(Layer {
            width: image.width as u32,
            height: image.height as u32,
            rgba: &image.rgba,
            stamp: over.stamp,
            place: Place { x: 0, y: 0, width: width as u32, height: height as u32 },
            // Only in a window that is smaller than the panel.
            smooth: (width as usize) < image.width,
        });
    }
    layers
}

/// True when the keyboard has the layout of Japan, which is that of the PC-98: the key right of P is "@".
fn is_japanese() -> bool {
    keyboard::key_at(place::LEFT_BRACKET) == u32::from(b'@')
}

/// A key for the panel.
pub fn panel_key(place: u32, key: u32) -> Option<panel::Key> {
    use panel::Key;
    Some(match place {
        place::UP => Key::Up,
        place::DOWN => Key::Down,
        place::LEFT => Key::Left,
        place::RIGHT => Key::Right,
        place::HOME => Key::Home,
        place::END => Key::End,
        place::PAGE_UP => Key::PageUp,
        place::PAGE_DOWN => Key::PageDown,
        place::RETURN | place::KP_ENTER => Key::Enter,
        place::ESCAPE => Key::Escape,
        place::TAB => Key::Tab,
        30..=38 => Key::Digit((place - 29) as u8),
        39 | place::KP_0 => Key::Digit(0),
        place::KP_1..=place::KP_9 => Key::Digit((place - place::KP_1 + 1) as u8),
        _ => Key::Letter(char::from_u32(key).filter(char::is_ascii_lowercase)?),
    })
}

/// Text from another program: line ends as `\n`, and no other control characters.
fn clean(text: &str) -> String {
    let text = text.replace("\r\n", "\n").replace('\r', "\n").replace('\t', " ");
    text.chars().filter(|letter| *letter == '\n' || !letter.is_control()).collect()
}

/// A trouble as one line in English.
fn words(trouble: &Trouble) -> String {
    let [what, _, detail] = trouble.say(panel::Lang::En);
    reason(match (trouble.code.is_empty(), detail.is_empty()) {
        (true, false) => detail,
        (_, true) => what,
        (false, false) => format!("{what} {detail}"),
    })
}

/// Makes a new file. What is already there is not touched.
fn write_new(path: &Path, bytes: &[u8]) -> Result<(), Trouble> {
    let mut file = OpenOptions::new().write(true).create_new(true).open(path).map_err(|error| {
        let there = error.kind() == std::io::ErrorKind::AlreadyExists;
        Trouble::plain(if there { "There is already a file with this name.".into() } else { system::words(error) })
    })?;
    file.write_all(bytes).map_err(|error| {
        _ = fs::remove_file(path);
        Trouble::plain(system::words(error))
    })
}
