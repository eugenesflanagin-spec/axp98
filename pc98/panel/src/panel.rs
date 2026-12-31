// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! The panel: which page is open, what an input does, and which commands come out.

use std::collections::VecDeque;

use pc98_contract::{
    control::{Command, DiskSize, DriveState, KeyAction, Medium},
    engine::Drive,
    text::{FONT_SIZE, Font},
};

use crate::{
    draw::Image,
    facts::Facts,
    letters::tidy,
    messages::{Lang, Table, Text, Trouble, fill},
    overlay::Overlay,
    page::{Id, Page, Way},
    screen,
};

/// Something that a person does.
#[derive(Debug, Clone, PartialEq)]
pub enum Input {
    /// A key goes down. The second value tells whether Shift is held.
    Key(Key, bool),
    /// The key for the panel (setting `input.panel_key`) goes down or up. A tap opens and closes the panel. While it
    /// is held, a digit puts in a disk.
    PanelKey {
        /// True when it goes down.
        down: bool,
    },
    /// Another way to open or close the panel: Ctrl+Alt+Enter, the upper edge, the Guide button.
    Toggle,
    /// The pointer is at this point of the picture.
    Point {
        /// Points from the left.
        x: i32,
        /// Points from the top.
        y: i32,
    },
    /// A mouse button goes down.
    Press {
        /// Points from the left.
        x: i32,
        /// Points from the top.
        y: i32,
        /// True for the right button. It chooses the other drive, like Shift.
        other: bool,
    },
    /// The mouse wheel turns by so many steps, downwards when positive.
    Wheel(i32),
    /// A button of a controller goes down. The left stick should send the four directions too.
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
    /// 0 to 9, from the keys above the letters or from the number block, whatever Shift makes of them.
    Digit(u8),
    /// A letter in the layout of the keyboard, `a` to `z`.
    Letter(char),
}

/// A button of a controller, by what it does here. The names in brackets are those of SDL.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Pad {
    /// Up (`dpup`).
    Up,
    /// Down (`dpdown`).
    Down,
    /// Left (`dpleft`).
    Left,
    /// Right (`dpright`).
    Right,
    /// Choose (`a`).
    Go,
    /// Back (`b`).
    Back,
    /// Choose, with the other drive (`x`).
    Other,
    /// The other drive from now on (`leftshoulder`, `rightshoulder`).
    Drive,
}

/// How a command ended.
#[derive(Debug, Clone, PartialEq)]
pub enum Outcome {
    /// It was carried out.
    Done,
    /// It was not, and nothing has changed.
    Refused(Trouble),
    /// The user has changed his mind, for example in the file dialog.
    Cancelled,
}

/// What a place on a page does.
#[derive(Debug, Clone, PartialEq)]
pub(crate) enum Act {
    /// Brings this line of the list onto the page.
    Show(usize),
    /// Opens a page.
    Open(Name),
    /// One page back.
    Back,
    /// Closes the panel.
    GoOn,
    /// Puts in the disk with this place in the list.
    Insert(usize),
    /// Chooses the drive for disks.
    Target(Drive),
    /// Takes a disk out.
    Eject(Drive),
    /// Adds an image to this drive.
    Add(Drive),
    /// Chooses the size of a new disk.
    NewSize(DiskSize),
    /// Chooses the drive for a new disk.
    NewDrive(Option<Drive>),
    /// Makes the new disk.
    Make,
    /// Gives a command and says a text when it is done.
    Give(Command, Option<String>),
    /// The same, and closes the panel then.
    GiveAndGoOn(Command, Option<String>),
    /// Goes back to this session.
    GoBack(usize),
    /// Types the text of the clipboard.
    Paste,
    /// Saves the report.
    Report,
    /// Presses a PC-98 key, or lets it go when it is held.
    Press(u8, bool),
}

/// The pages.
#[derive(Debug, Clone, PartialEq)]
pub(crate) enum Name {
    Disks,
    NewDisk,
    Speed,
    Sound,
    Picture,
    Keys,
    Special,
    Saves,
    More,
    About,
    Ask(Asking),
}

/// A message or a question inside the panel.
#[derive(Debug, Clone, PartialEq)]
pub(crate) struct Asking {
    /// What is the matter, what to do, the words of the system.
    pub parts: [String; 3],
    pub choices: Vec<(String, Act)>,
}

impl Asking {
    /// True when an answer throws something away. A digit only goes to an answer then, and Enter chooses it: a digit is
    /// also the way to change a disk, so it can be on its way when the question comes up.
    pub fn is_careful(&self) -> bool {
        self.choices.iter().any(|(_, act)| matches!(act, Act::Give(Command::Quit { lose_changes: true }, _)))
    }
}

/// An open page.
#[derive(Debug, Clone, PartialEq)]
pub(crate) struct View {
    pub name: Name,
    pub focus: Option<Id>,
    /// First line of the list.
    pub first: usize,
}

impl View {
    fn new(name: Name) -> Self {
        Self { name, focus: None, first: 0 }
    }
}

/// A command that waits for its turn or for its answer.
#[derive(Debug, Clone, PartialEq)]
struct Step {
    command: Command,
    after: After,
}

/// What the user hears when a command is done.
#[derive(Debug, Clone, PartialEq)]
enum After {
    Nothing,
    Say(String),
    /// "Disk 3 is in drive 1", with the disk that is in the drive then.
    Inserted(Drive),
    /// The same for a disk that was taken out of the drive `from` for it. If it cannot go in, it goes back there.
    Moved {
        drive: Drive,
        from: Drive,
    },
    /// A disk goes back into this drive. The user has a message before him already.
    PutBack(Drive),
}

/// The panel of a running title, with the lights and notes that lie over the picture while it is closed.
///
/// One command comes out at a time. The window program carries it out and gives the answer with
/// [`answer`](Self::answer); that may bring the next one. **The machine runs only while [`is_open`](Self::is_open) is
/// false.**
#[derive(Debug, Clone)]
pub struct Panel {
    /// What the panel knows. The window program keeps it up to date; the next [`tick`](Self::tick) puts the focus on
    /// something else when it stood on a disk that is gone.
    pub facts: Facts,
    pub(crate) size: (i32, i32),
    open: bool,
    pub(crate) views: Vec<View>,
    /// The drive that the user has chosen since the panel was opened.
    target: Option<Drive>,
    pub(crate) new_size: DiskSize,
    pub(crate) new_drive: Option<Drive>,
    /// First digits of a number with more digits, and whether Shift was held.
    pub(crate) typed: Option<(u32, bool)>,
    /// Disks that the screen of the program names, with its words.
    pub(crate) named: Vec<(u32, String)>,
    /// The panel key is down; true when something else was pressed meanwhile.
    held: Option<bool>,
    queue: VecDeque<Step>,
    waiting: Option<Step>,
    pub(crate) status: Option<String>,
    overlay: Overlay,
}

impl Panel {
    /// A closed panel for a picture of 640 x 400 points.
    pub fn new(facts: Facts) -> Self {
        Self {
            facts,
            size: (640, 400),
            open: false,
            views: vec![View::new(Name::Disks)],
            target: None,
            new_size: DiskSize::Large,
            new_drive: Some(Drive::Fdd2),
            typed: None,
            named: Vec::new(),
            held: None,
            queue: VecDeque::new(),
            waiting: None,
            status: None,
            overlay: Overlay::default(),
        }
    }

    /// The size of the picture in points of the panel, from [`Fit`](crate::Fit).
    pub fn resize(&mut self, width: i32, height: i32) {
        self.size = (width.clamp(640, 1 << 14), height.clamp(400, 1 << 14));
        self.settle();
    }

    /// True while the panel is open, and the machine has to stand still.
    pub fn is_open(&self) -> bool {
        self.open
    }

    /// True when keys belong to the panel and not to the program: it is open, or the key for the panel is held.
    pub fn takes_keys(&self) -> bool {
        self.open || self.held.is_some()
    }

    /// True while a command waits for its answer. Input is ignored then.
    pub fn is_waiting(&self) -> bool {
        self.waiting.is_some()
    }

    /// The language of the texts.
    pub fn lang(&self) -> Lang {
        Lang::choose(self.facts.settings.language, &self.facts.locale)
    }

    pub(crate) fn text(&self, text: Text) -> &'static str {
        Table::built_in().text(text, self.lang())
    }

    pub(crate) fn say(&self, text: Text, values: &[(&str, &str)]) -> String {
        fill(self.text(text), values)
    }

    /// The name of a drive.
    pub fn drive_name(&self, drive: Drive) -> &'static str {
        self.text(match drive {
            Drive::Fdd1 => Text::Drive1,
            Drive::Fdd2 => Text::Drive2,
            Drive::Cd => Text::DriveCd,
            Drive::Hdd1 | Drive::Hdd2 => Text::DriveHardDisk,
        })
    }

    /// The drive that a disk goes into: the one that the user chose, otherwise the one that the program read last.
    pub(crate) fn target_drive(&self) -> Drive {
        self.target.or(self.facts.last_read.filter(|drive| drive.is_floppy())).unwrap_or(Drive::Fdd1)
    }

    // ---- what the window program tells

    /// A note over the picture, for example those of the job. It goes away by itself.
    pub fn note(&mut self, text: &str) {
        self.overlay.say(tidy(text));
    }

    /// The note of the message table with this code.
    pub fn note_code(&mut self, code: &str, values: &[(&str, &str)]) {
        if let Some(message) = Table::built_in().message(code) {
            self.overlay.say(message.say(self.lang(), values).0);
        }
    }

    /// A drive works or stops working, as in the event `drive`. True when the picture changes.
    pub fn drive(&mut self, drive: Drive, state: DriveState) -> bool {
        match state {
            DriveState::Reading | DriveState::Writing if drive.is_floppy() => self.facts.last_read = Some(drive),
            _ => {}
        }
        self.overlay.drive(drive, state) && !self.open
    }

    /// The time in seconds, from any steady clock. True when the picture changes while the panel is closed. Ten times
    /// in a second is enough.
    pub fn tick(&mut self, now: f64) -> bool {
        self.settle(); // the facts can have changed
        self.overlay.tick(now) && !self.open
    }

    /// Shows a stop. The panel opens for it if it is closed, and closes again after "OK".
    pub fn tell(&mut self, trouble: &Trouble) {
        self.ask(trouble, vec![(self.text(Text::Ok).to_owned(), Act::Back)]);
    }

    /// The window cannot be closed because a disk could not be saved. Asks what to do.
    pub fn cannot_close(&mut self, trouble: &Trouble) {
        let lang = self.lang();
        let disk = trouble.values.iter().find(|(name, _)| name == "disk").map_or("", |(_, disk)| disk);
        let disk = if disk.is_empty() { self.facts.failed.as_ref().map_or("", |(disk, _)| disk) } else { disk };
        let question = Trouble::new("close-unsaved").with("disk", disk).because(&*trouble.detail);
        let message = Table::built_in().message("close-unsaved").expect("a test looks for every code used here");
        let quit = |lose_changes| Act::Give(Command::Quit { lose_changes }, None);
        let acts = [quit(false), Act::GoOn, quit(true)];
        let labels = message.choices.iter().map(|choice| choice.get(lang).to_owned());
        self.ask(&question, labels.zip(acts).collect());
    }

    fn ask(&mut self, trouble: &Trouble, choices: Vec<(String, Act)>) {
        let view = View::new(Name::Ask(Asking { parts: trouble.say(self.lang()), choices }));
        self.typed = None; // the digits were for the page below
        if !self.open {
            self.show(true);
            self.views.clear();
        } else if self.views.last().is_some_and(|view| matches!(view.name, Name::Ask(_))) {
            // The answer to a question can bring the next one. The first one is done then.
            self.views.pop();
        }
        self.views.push(view);
        self.settle();
    }

    /// Takes over what a command has done that did not come from the panel, for example from a test. Not needed after
    /// [`answer`](Self::answer).
    pub fn did(&mut self, command: &Command) {
        self.facts.did(command);
        if let Command::Panel { open } = command {
            self.show(*open);
        }
        self.settle();
    }

    fn show(&mut self, open: bool) {
        if open == self.open {
            return;
        }
        self.open = open;
        self.views = vec![View::new(Name::Disks)];
        self.target = None;
        self.typed = None;
        if open {
            let lines = self.facts.screen.as_ref().map(screen::lines).unwrap_or_default();
            let disks: Vec<_> = self.facts.disks.iter().map(|disk| (disk.number, &*disk.label)).collect();
            self.named = screen::named(&lines, &disks);
        } else if let Some(text) = self.status.take() {
            self.overlay.say(text);
        }
        self.status = None;
    }

    /// The answer to the command that came out last. Returns the next one, if there is one.
    pub fn answer(&mut self, outcome: Outcome) -> Option<Command> {
        let step = self.waiting.take()?;
        // One change for the user is two commands here. When the second one does not work, the first is undone, so
        // that nothing has changed.
        let undo = match (&step.command, &step.after) {
            (Command::Insert { disk, .. }, After::Moved { from, .. }) if outcome != Outcome::Done => {
                Some((Command::Insert { drive: *from, disk: disk.clone() }, After::PutBack(*from)))
            }
            _ => None,
        };
        match outcome {
            Outcome::Done => {
                self.did(&step.command);
                let text = match step.after {
                    After::Nothing | After::PutBack(_) => None,
                    After::Say(text) => Some(text),
                    After::Inserted(drive) | After::Moved { drive, .. } => self.facts.inside(drive).map(|inside| {
                        let disk = self.disk_name(inside.number, &inside.label);
                        self.say(Text::DidInsert, &[("disk", &disk), ("drive", self.drive_name(drive))])
                    }),
                };
                match text {
                    Some(text) if self.open => self.status = Some(text),
                    Some(text) => self.overlay.say(text),
                    None => {}
                }
            }
            Outcome::Refused(trouble) => {
                self.queue.clear();
                match (step.command, step.after) {
                    (Command::Quit { .. }, _) if trouble.code == "save-failed" => self.cannot_close(&trouble),
                    (_, After::PutBack(drive)) => {
                        let empty = self.say(Text::DidEject, &[("drive", self.drive_name(drive))]);
                        let detail = [&*trouble.detail, &*empty].join("\n").trim_start().to_owned();
                        self.tell(&trouble.because(detail));
                    }
                    _ => self.tell(&trouble),
                }
            }
            Outcome::Cancelled => self.queue.clear(),
        }
        if let Some((command, after)) = undo {
            self.give(command, after);
        }
        self.settle();
        self.next()
    }

    /// `Disk 3 (Scenario 2)`: number and label, or only one of them when that says everything.
    fn disk_name(&self, number: Option<u32>, label: &str) -> String {
        let Some(number) = number else { return label.to_owned() };
        let number = number.to_string();
        let plain = self.say(Text::Disk, &[("number", &number)]);
        if label.is_empty() || label == plain {
            return plain;
        }
        self.say(Text::DiskWithLabel, &[("number", &number), ("label", label)])
    }

    /// Forgets that the panel key is held. For the moment when the window loses the keyboard, because it does not hear
    /// then that the key goes up.
    pub fn let_go(&mut self) {
        self.held = None;
        self.typed = None;
    }

    // ---- what the user does

    /// Takes an input. Returns a command when one has to be carried out.
    pub fn input(&mut self, input: Input) -> Option<Command> {
        if let Input::PanelKey { down } = input {
            return self.panel_key(down);
        }
        if let Some(used) = &mut self.held
            && !matches!(input, Input::Point { .. })
        {
            *used = true;
        }
        if self.waiting.is_some() {
            return None;
        }
        if input == Input::Toggle {
            self.give(Command::Panel { open: !self.open }, After::Nothing);
        } else if self.open {
            self.inside(input);
        } else if let Input::Key(Key::Digit(digit), shift) = input
            && self.held.is_some()
        {
            self.digit(digit, shift);
        }
        self.settle();
        self.next()
    }

    fn panel_key(&mut self, down: bool) -> Option<Command> {
        if down {
            self.held.get_or_insert(false);
            return None;
        }
        let used = self.held.take()?;
        if self.waiting.is_some() {
            return None;
        }
        if !used {
            self.give(Command::Panel { open: !self.open }, After::Nothing);
        } else if let Some((number, other)) = self.typed.take()
            && let Some(at) = self.disk_at(number)
        {
            self.insert(at, other);
        }
        self.next()
    }

    fn inside(&mut self, input: Input) {
        let typed = if matches!(input, Input::Point { .. }) { None } else { self.typed.take() };
        if !matches!(input, Input::Point { .. }) {
            self.status = None;
        }
        let shift_before = typed.is_some_and(|(_, other)| other);
        match input {
            Input::Key(key, shift) => match key {
                Key::Up => self.step(Way::Up),
                Key::Down => self.step(Way::Down),
                Key::Left => self.step(Way::Left),
                Key::Right => self.step(Way::Right),
                Key::Tab => self.step(if shift { Way::Before } else { Way::Next }),
                Key::Home | Key::End | Key::PageUp | Key::PageDown => self.leap(key),
                Key::Enter => self.choose_focus(shift || shift_before),
                Key::Escape => self.act(Act::Back, false),
                Key::Digit(digit) => {
                    self.typed = typed;
                    self.digit(digit, shift);
                }
                Key::Letter(letter) => {
                    let page = self.page();
                    if let Some(spot) = page.spots.iter().find(|spot| spot.key == Some(letter.to_ascii_uppercase())) {
                        self.act(spot.act.clone(), shift);
                    }
                }
            },
            Input::Point { x, y } => {
                if let Some(spot) = self.page().under(x, y).filter(|spot| !spot.mouse_only) {
                    self.view().focus = Some(spot.id);
                }
            }
            Input::Press { x, y, other } => {
                let page = self.page();
                if let Some(spot) = page.under(x, y) {
                    if !spot.mouse_only {
                        self.view().focus = Some(spot.id);
                    }
                    self.act(spot.act.clone(), other);
                }
            }
            Input::Wheel(steps) => {
                let page = self.page();
                if let Some(list) = page.list {
                    let now = self.view().focus.filter(|id| id.0 == list.name).map_or(list.first, |id| id.1);
                    let line = now.saturating_add_signed(steps as isize).min(list.all.saturating_sub(1));
                    self.view().focus = Some((list.name, line));
                }
            }
            Input::Pad(pad) => match pad {
                Pad::Up => self.step(Way::Up),
                Pad::Down => self.step(Way::Down),
                Pad::Left => self.step(Way::Left),
                Pad::Right => self.step(Way::Right),
                Pad::Go => self.choose_focus(shift_before),
                Pad::Other => self.choose_focus(true),
                Pad::Back => self.act(Act::Back, false),
                Pad::Drive => self.target = Some(other_drive(self.target_drive())),
            },
            Input::PanelKey { .. } | Input::Toggle => {}
        }
    }

    pub(crate) fn view(&mut self) -> &mut View {
        self.views.last_mut().expect("there is always a page")
    }

    fn step(&mut self, way: Way) {
        let page = self.page();
        if let Some(from) = self.view().focus
            && let Some(to) = page.step(from, way)
        {
            self.view().focus = Some(to);
        }
    }

    /// To the ends of the list, or by one page. Without a list, to the first and the last place.
    fn leap(&mut self, key: Key) {
        let page = self.page();
        let focus = match page.list {
            Some(list) if list.all > 0 => {
                let now = self.view().focus.filter(|id| id.0 == list.name).map_or(list.first, |id| id.1);
                let line = match key {
                    Key::Home => 0,
                    Key::PageUp => now.saturating_sub(list.shown),
                    Key::PageDown => now + list.shown,
                    _ => list.all,
                };
                Some((list.name, line.min(list.all - 1)))
            }
            _ => {
                let mut spots = page.spots.iter();
                let spot = if matches!(key, Key::Home | Key::PageUp) { spots.next() } else { spots.next_back() };
                spot.map(|spot| spot.id)
            }
        };
        self.view().focus = focus;
    }

    fn choose_focus(&mut self, other: bool) {
        let page = self.page();
        if let Some(spot) = self.view().focus.and_then(|focus| page.find(focus)) {
            self.act(spot.act.clone(), other);
        }
    }

    fn disk_at(&self, number: u32) -> Option<usize> {
        self.facts.disks.iter().position(|disk| disk.number == number)
    }

    /// A digit: on a page with a question an answer, otherwise a disk. With the panel key it always means a disk.
    fn digit(&mut self, digit: u8, shift: bool) {
        if self.open {
            let means_disk = self.held.is_some();
            match &self.view().name {
                Name::Disks => {}
                Name::Ask(asking) if !means_disk => {
                    let at = usize::from(digit).wrapping_sub(1);
                    let careful = asking.is_careful();
                    match asking.choices.get(at).cloned() {
                        Some(_) if careful => self.view().focus = Some(("answer", at)),
                        Some((_, act)) => self.act(act, false),
                        None => {}
                    }
                    return;
                }
                _ => return,
            }
        }
        let (before, other) = self.typed.take().unwrap_or((0, shift));
        let number = before.checked_mul(10).and_then(|tens| tens.checked_add(digit.into()));
        let Some(number) = number.filter(|number| *number > 0) else { return };
        let begins = number.to_string();
        let longer = |disk: u32| disk != number && disk.to_string().starts_with(&begins);
        let more = self.facts.disks.iter().position(|disk| longer(disk.number));
        match (self.disk_at(number), more) {
            (Some(at), None) => self.insert(at, other),
            (exact, Some(more)) => {
                // The number can go on. Enter, or letting go of the panel key, ends it.
                self.typed = Some((number, other));
                self.view().focus = Some(("disk", exact.unwrap_or(more)));
                if exact.is_some() && self.open {
                    self.status = Some(self.say(Text::SecondDigit, &[("number", &begins)]));
                }
            }
            (None, None) => {}
        }
    }

    fn insert(&mut self, at: usize, other: bool) {
        let Some(disk) = self.facts.disks.get(at) else { return };
        let number = disk.number;
        let drive = self.target_drive();
        let drive = if other { other_drive(drive) } else { drive };
        // A disk is only once in the world: from the other drive it moves.
        let from = other_drive(drive);
        let mut after = After::Inserted(drive);
        if self.facts.inside(from).is_some_and(|inside| inside.number == Some(number)) {
            self.give(Command::Eject { drive: from }, After::Nothing);
            after = After::Moved { drive, from };
        }
        self.give(Command::Insert { drive, disk: Medium::Number(number) }, after);
        self.go_on();
    }

    /// Closes the panel, if it is open.
    fn go_on(&mut self) {
        if self.open {
            self.give(Command::Panel { open: false }, After::Nothing);
        }
    }

    fn give(&mut self, command: Command, after: After) {
        self.queue.push_back(Step { command, after });
    }

    fn next(&mut self) -> Option<Command> {
        if self.waiting.is_none() {
            self.waiting = self.queue.pop_front();
            return self.waiting.as_ref().map(|step| step.command.clone());
        }
        None
    }

    fn act(&mut self, act: Act, other: bool) {
        let after = |text: Option<String>| text.map_or(After::Nothing, After::Say);
        match act {
            Act::Show(line) => {
                if let Some(list) = self.page().list {
                    self.view().focus = Some((list.name, line));
                }
            }
            Act::Open(name) => {
                if name == Name::NewDisk {
                    self.new_size = self.facts.disks.iter().find_map(|disk| disk.size).unwrap_or(DiskSize::Large);
                    self.new_drive = Some(Drive::Fdd2);
                }
                self.views.push(View::new(name));
            }
            Act::Back if self.views.len() > 1 => _ = self.views.pop(),
            Act::Back | Act::GoOn => self.go_on(),
            Act::Insert(at) => self.insert(at, other),
            Act::Target(drive) => self.target = Some(drive),
            Act::Eject(drive) => {
                let text = self.say(Text::DidEject, &[("drive", self.drive_name(drive))]);
                self.give(Command::Eject { drive }, After::Say(text));
            }
            Act::Add(drive) => {
                let drive = if other && drive.is_floppy() { other_drive(drive) } else { drive };
                self.give(Command::AddDisk { drive }, After::Inserted(drive));
                self.go_on();
            }
            Act::NewSize(size) => self.new_size = size,
            Act::NewDrive(drive) => self.new_drive = drive,
            Act::Make => {
                let command = Command::NewDisk { size: self.new_size, label: self.new_label(), drive: self.new_drive };
                self.give(command, After::Say(self.text(Text::DidMake).to_owned()));
                self.views.truncate(1);
            }
            Act::Give(command, text) => self.give(command, after(text)),
            Act::GiveAndGoOn(command, text) => {
                self.give(command, after(text));
                self.go_on();
            }
            Act::GoBack(at) => self.ask_go_back(at),
            Act::Paste => match self.facts.clipboard.as_deref().map(clean_clipboard).filter(|text| !text.is_empty()) {
                Some(text) => {
                    self.give(Command::Paste { text }, After::Nothing);
                    self.go_on();
                }
                None => self.tell(&Trouble::new("no-clipboard-text")),
            },
            Act::Report => {
                if let Some(file) = self.facts.report_file.clone() {
                    let name = tidy(&file.file_name().unwrap_or_default().to_string_lossy());
                    let text = self.say(Text::DidReport, &[("file", &name)]);
                    self.give(Command::Report { file }, After::Say(text));
                }
            }
            Act::Press(key, hold) => {
                let action = match hold {
                    false => KeyAction::Tap,
                    true if self.facts.held.contains(&key) => KeyAction::Up,
                    true => KeyAction::Down,
                };
                self.go_on();
                self.give(Command::Key { key, action }, After::Nothing);
            }
        }
    }

    fn ask_go_back(&mut self, at: usize) {
        let Some(session) = self.facts.sessions.get(at).cloned() else { return };
        let lang = self.lang();
        let label = tidy(&session.label);
        let message = Table::built_in().message("go-back").expect("a test looks for every code used here");
        let done = self.say(Text::DidGoBack, &[("session", &label)]);
        let acts = [Act::GiveAndGoOn(Command::GoBack { session: session.name }, Some(done)), Act::Back];
        let labels = message.choices.iter().map(|choice| choice.get(lang).to_owned());
        self.ask(&Trouble::new("go-back").with("session", label), labels.zip(acts).collect());
    }

    /// "Save disk", or "Save disk 2" when there is one already.
    fn new_label(&self) -> String {
        let plain = self.text(Text::SaveDisk);
        let taken = |label: &str| self.facts.disks.iter().any(|disk| disk.label == label);
        let more = (2..).map(|number| format!("{plain} {number}"));
        std::iter::once(plain.to_owned()).chain(more).find(|label| !taken(label)).unwrap_or_default()
    }

    /// Puts the focus on a place that exists, and the list to where the focus is.
    fn settle(&mut self) {
        if !self.open {
            return;
        }
        let page = self.page();
        let view = self.views.last().expect("there is always a page");
        let in_list = |id: Id| page.list.is_some_and(|list| list.name == id.0 && id.1 < list.all);
        let good = view.focus.is_some_and(|id| in_list(id) || page.find(id).is_some());
        let page = if good {
            page
        } else {
            let focus = self.first_focus(&page);
            self.view().focus = focus;
            self.page()
        };
        self.view().first = page.list.map_or(0, |list| list.first);
    }

    /// Where the focus stands on a new page: on the first page at the disk that the screen names, otherwise at the
    /// first disk that is not in a drive.
    fn first_focus(&self, page: &Page<Act>) -> Option<Id> {
        if self.views.last().is_some_and(|view| view.name == Name::Disks) {
            let outside =
                |number: u32| self.facts.floppy_drives.iter().flatten().all(|inside| inside.number != Some(number));
            let disks = &self.facts.disks;
            let named = disks
                .iter()
                .position(|disk| outside(disk.number) && self.named.iter().any(|(number, _)| *number == disk.number));
            let at = named.or_else(|| disks.iter().position(|disk| outside(disk.number)));
            if let Some(at) = at.or((!disks.is_empty()).then_some(0)) {
                return Some(("disk", at));
            }
        }
        page.start.or_else(|| page.spots.iter().find(|spot| !spot.mouse_only).map(|spot| spot.id))
    }

    // ---- the picture

    /// The picture that lies over the picture of the program: the panel, or the lights and notes. `None` when there is
    /// nothing to lay over. `font` is a font file in V98 order; with another file every letter is a box.
    ///
    /// The picture changes only after an input, an answer, a change of the facts or the size, and when `tick`, `drive`
    /// or `note` say so. So it need not be drawn for every picture of the program.
    pub fn draw(&self, font: &[u8]) -> Option<Image> {
        static NO_FONT: [u8; FONT_SIZE] = [0; FONT_SIZE];
        let font = Font::new(font).or_else(|| Font::new(&NO_FONT))?;
        if self.open { Some(self.page().draw(font)) } else { self.overlay.draw(self.size, font) }
    }

    /// The open page as text, for tests. Empty when the panel is closed.
    pub fn dump(&self) -> String {
        if self.open { self.page().dump() } else { String::new() }
    }
}

/// The other floppy drive.
pub(crate) fn other_drive(drive: Drive) -> Drive {
    if drive == Drive::Fdd1 { Drive::Fdd2 } else { Drive::Fdd1 }
}

/// Text from another program for the keyboard buffer: line ends as `\n`, no other control characters.
fn clean_clipboard(text: &str) -> String {
    let text = text.replace("\r\n", "\n").replace('\r', "\n").replace('\t', " ");
    text.chars().filter(|c| *c == '\n' || !c.is_control()).collect()
}
