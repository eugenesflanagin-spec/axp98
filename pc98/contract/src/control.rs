// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! I3: commands, events and questions. `control.schema.json` describes the same forms.
//!
//! The panel gives the same [`Command`]s inside the program that a test sends over the socket, so a test goes the way
//! that a user goes.

use std::{fmt::Display, path::PathBuf};

use crate::{
    engine::{Drive, PadState},
    form::{Form, FormError, Item, Out, Word, proven, words},
    job::{self, BootDevice, DiskSpeed, KeyMode, Language, PadMode, Shape},
    json::{self, Value},
    keys::{MouseButton, PadPart},
    text::TextLayer,
};

/// The version of the control protocol and of the question file.
pub const CONTROL_FORMAT: u32 = 1;

/// The longest line on the socket, line end included.
pub const LONGEST_LINE: usize = 1 << 20;

/// The digits of a physical address in an event: all 32 bits, because the 386 and 486 models can use them.
const ADDRESS: usize = 8;

/// The longest text that [`reason`] makes, in characters.
const LONGEST_REASON: usize = 1000;

/// Makes the `reason` of an event out of any text, for example from an error of the system: one line, not empty and not
/// too long. An answer must never be missing because its reason could not be sent.
pub fn reason(why: impl Display) -> String {
    let text: String = why.to_string().chars().map(|c| if c.is_control() { ' ' } else { c }).collect();
    match text.trim().char_indices().nth(LONGEST_REASON) {
        Some((end, _)) => format!("{}...", &text.trim()[..end]),
        None if text.trim().is_empty() => "no reason is known".into(),
        None => text.trim().to_owned(),
    }
}

/// Reads a line of the socket, given without its line end.
fn parse_line(line: &[u8]) -> Form<Value> {
    if line.len() >= LONGEST_LINE {
        return Err(FormError::new("", format!("is longer than the {LONGEST_LINE} bytes that a line may have")));
    }
    Ok(json::parse(line)?)
}

/// Exit codes of `pc98play`. They are those of `pc98run`.
pub mod exit {
    /// The program ran and ended.
    pub const GOOD: u8 = 0;
    /// Something failed. A message was shown.
    pub const FAILED: u8 = 1;
    /// The command line or the job file is wrong.
    pub const USAGE: u8 = 2;
    /// `--ask`: the user closed the window without an answer.
    pub const NO_ANSWER: u8 = 3;
    /// This title or this computer cannot do it, for example an image format that no engine knows.
    pub const CANNOT: u8 = 4;
}

/// A command with the number that its answer carries.
#[derive(Debug, Clone, PartialEq)]
pub struct Order {
    /// Chosen by the sender. Without it there is no answer.
    pub id: Option<u32>,
    /// What to do.
    pub command: Command,
}

/// What a test or the panel can ask for.
#[derive(Debug, Clone, PartialEq)]
pub enum Command {
    /// A PC-98 key, by its scan code without bit 7.
    Key {
        /// Which key.
        key: u8,
        /// Down, up, or both.
        action: KeyAction,
    },
    /// The mouse moves, and exactly these buttons are down.
    Mouse {
        /// Points to the right.
        dx: i16,
        /// Points down.
        dy: i16,
        /// Buttons that are down.
        buttons: Vec<MouseButton>,
    },
    /// Exactly these parts of a joystick are pressed.
    Pad {
        /// 1 or 2.
        port: u8,
        /// Parts that are pressed.
        pressed: Vec<PadPart>,
    },
    /// Text for the keyboard buffer. pc98play turns it into Shift-JIS.
    Paste {
        /// The text; `\n` is the return key.
        text: String,
    },
    /// Copies the text on the screen to the clipboard.
    Copy,
    /// Puts a disk into a drive. A disk that is in it is saved and taken out first. When it cannot be saved, the
    /// command is refused.
    Insert {
        /// A floppy drive, or the CD drive.
        drive: Drive,
        /// Which disk.
        disk: Medium,
    },
    /// Saves a disk and takes it out.
    Eject {
        /// A floppy drive, or the CD drive.
        drive: Drive,
    },
    /// Makes an empty, formatted disk in the title's folder.
    NewDisk {
        /// Its size.
        size: DiskSize,
        /// The name in the panel.
        label: String,
        /// The drive that it goes into, if any.
        drive: Option<Drive>,
    },
    /// Lets the user choose a disk image with the desktop's file dialog and puts it into the drive.
    AddDisk {
        /// A floppy drive, or the CD drive.
        drive: Drive,
    },
    /// Writes everything that is not saved yet, now.
    Save,
    /// Goes back to an earlier session. The present state is kept as a session first.
    GoBack {
        /// The name of the folder in `history`.
        session: String,
    },
    /// Keeps the state of the machine in memory.
    QuickSave,
    /// Goes back to that state.
    QuickLoad,
    /// Opens or closes the panel. The machine pauses while it is open.
    Panel {
        /// True opens it.
        open: bool,
    },
    /// Lets the mouse go.
    ReleaseMouse,
    /// Changes a setting while the title runs.
    Set(Setting),
    /// Writes a picture as PNG file. The answer is [`Event::Picture`].
    Screenshot {
        /// The file to make.
        file: PathBuf,
        /// What is on it.
        of: PictureOf,
    },
    /// The answer is [`Event::Text`].
    Text,
    /// Writes the report of design 7.5, without paths and names.
    Report {
        /// The file to make.
        file: PathBuf,
    },
    /// Answers when this time inside the machine is reached. With [`Pace::Steps`](job::Pace::Steps) the machine runs
    /// only for this command.
    RunUntil {
        /// Seconds since the machine was switched on.
        seconds: f64,
    },
    /// Saves and ends. When something cannot be saved, the command is refused, unless `lose_changes` is set.
    Quit {
        /// Ends in any case.
        lose_changes: bool,
    },
}

words! {
    /// What happens with a key.
    KeyAction {
        /// It goes down.
        Down = "down",
        /// It goes up.
        Up = "up",
        /// It goes down, and up after a twentieth of a second.
        Tap = "tap",
    }
}

/// A disk for [`Command::Insert`].
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Medium {
    /// The number of a floppy in the job.
    Number(u32),
    /// An image file.
    File(PathBuf),
}

words! {
    /// Sizes of a new floppy.
    DiskSize {
        /// 1,232 KB, 77 tracks with 8 sectors of 1,024 bytes.
        Large = "1.2M",
        /// 640 KB, 80 tracks with 8 sectors of 512 bytes.
        Small = "640K",
    }
}

words! {
    /// What a picture shows.
    PictureOf {
        /// The picture of the machine, before scaling.
        Machine = "machine",
        /// The same without the text screen.
        Graphics = "graphics",
        /// The window with everything that is drawn in it.
        Window = "window",
    }
}

/// A setting that can change while the title runs. The names and values are those of the job file.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Setting {
    /// `window.scale`
    Scale(Option<u8>),
    /// `window.shape`
    Shape(Shape),
    /// `window.fullscreen`
    Fullscreen(bool),
    /// `window.smooth`
    Smooth(bool),
    /// `window.language`
    Language(Language),
    /// `sound.volume`
    Volume(u8),
    /// `machine.disk`
    Disk(DiskSpeed),
    /// `input.keys`
    Keys(KeyMode),
    /// `input.panel_key`
    PanelKey(String),
    /// `input.pad`
    Pad(PadMode),
}

impl Setting {
    fn read(name: &Item, value: &Item) -> Form<Self> {
        Ok(match name.text()? {
            "window.scale" => Self::Scale(job::auto_or(value, 1..=16)?),
            "window.shape" => Self::Shape(value.word()?),
            "window.fullscreen" => Self::Fullscreen(value.flag()?),
            "window.smooth" => Self::Smooth(value.flag()?),
            "window.language" => Self::Language(value.word()?),
            "sound.volume" => Self::Volume(value.whole(0..=100)?),
            "machine.disk" => Self::Disk(value.word()?),
            "input.keys" => Self::Keys(value.word()?),
            "input.panel_key" => Self::PanelKey(value.line()?),
            "input.pad" => Self::Pad(value.word()?),
            _ => return name.fail("is not a setting that can change while the title runs"),
        })
    }

    fn parts(&self) -> (&'static str, Value) {
        match self {
            Self::Scale(scale) => ("window.scale", scale.map_or("auto".into(), |n| u32::from(n).into())),
            Self::Shape(shape) => ("window.shape", (*shape).into()),
            Self::Fullscreen(flag) => ("window.fullscreen", (*flag).into()),
            Self::Smooth(flag) => ("window.smooth", (*flag).into()),
            Self::Language(language) => ("window.language", (*language).into()),
            Self::Volume(volume) => ("sound.volume", u32::from(*volume).into()),
            Self::Disk(speed) => ("machine.disk", (*speed).into()),
            Self::Keys(mode) => ("input.keys", (*mode).into()),
            Self::PanelKey(key) => ("input.panel_key", key.into()),
            Self::Pad(mode) => ("input.pad", (*mode).into()),
        }
    }
}

/// The file `settings_file` of a job: what the user has changed while the title ran, each setting once.
///
/// # Errors
///
/// For a setting that [`read_settings`] would refuse.
pub fn changed_settings(settings: &[Setting]) -> Form<Value> {
    let mut all: Vec<(String, Value)> = Vec::new();
    for (name, value) in settings.iter().map(Setting::parts) {
        all.retain(|(known, _)| known != name);
        all.push((name.into(), value));
    }
    let value = Out::default().put("format", CONTROL_FORMAT).put("settings", Value::Object(all)).done();
    read_settings(value.line().as_bytes()).map(|_| value)
}

/// Reads such a file.
///
/// # Errors
///
/// With the place of the mistake.
pub fn read_settings(text: &[u8]) -> Form<Vec<Setting>> {
    let value = json::parse(text)?;
    let mut all = Item::root(&value).fields()?;
    all.format(CONTROL_FORMAT)?;
    let settings = all.need("settings")?;
    all.end()?;
    let Value::Object(list) = settings.value else { return settings.fail("must be an object") };
    let read = |(name, value): &(String, Value)| {
        let place = format!("settings.{name}");
        let name = Value::from(name);
        Setting::read(&Item { place: place.clone(), value: &name }, &Item { place, value })
    };
    list.iter().map(read).collect()
}

fn changeable(drive: Drive) -> bool {
    drive.is_floppy() || drive == Drive::Cd
}

/// Reads `[-32768, 32767]`, the range of one movement.
fn movement(item: &Item) -> Form<i16> {
    item.whole(i64::from(i16::MIN)..=i64::from(i16::MAX))
}

fn all_words<T: Word>(item: &Item) -> Form<Vec<T>> {
    let mut words = Vec::new();
    for item in item.list()? {
        let word = item.word()?;
        if words.contains(&word) {
            return item.fail("occurs twice");
        }
        words.push(word);
    }
    Ok(words)
}

fn put_words<T: Word>(words: &[T]) -> Value {
    Value::List(words.iter().map(|word| (*word).into()).collect())
}

impl Order {
    /// Reads one line from the socket.
    pub fn from_json(line: &[u8]) -> Form<Self> {
        let value = parse_line(line)?;
        let mut all = Item::root(&value).fields()?;
        let id = all.optional("id", |item| item.whole(0..=i64::from(u32::MAX)))?;
        let name = all.need("command")?;
        let command = match name.text()? {
            "key" => Command::Key {
                key: job::key_code(&all.need("key")?)?,
                action: all.or("action", KeyAction::Tap, Item::word)?,
            },
            "mouse" => Command::Mouse {
                dx: all.or("dx", 0, movement)?,
                dy: all.or("dy", 0, movement)?,
                buttons: all.or("buttons", Vec::new(), all_words)?,
            },
            "pad" => Command::Pad {
                port: all.or("port", 1, |item| item.whole(1..=2))?,
                pressed: all_words(&all.need("pressed")?)?,
            },
            "paste" => Command::Paste { text: all.need("text")?.text()?.to_owned() },
            "copy" => Command::Copy,
            "insert" => {
                let drive = job::drive(&all.need("drive")?, changeable)?;
                let number = all.optional("disk", |item| item.whole(1..=999))?;
                let file = all.optional("file", Item::path)?;
                let disk = match (number, file) {
                    (Some(_), None) if drive == Drive::Cd => {
                        return Err(FormError::new("disk", "is for floppies; a CD is named by \"file\""));
                    }
                    (Some(number), None) => Medium::Number(number),
                    (None, Some(file)) => Medium::File(file),
                    _ => return Err(FormError::new("", "\"insert\" needs either \"disk\" or \"file\"")),
                };
                Command::Insert { drive, disk }
            }
            "eject" => Command::Eject { drive: job::drive(&all.need("drive")?, changeable)? },
            "new-disk" => Command::NewDisk {
                size: all.need("size")?.word()?,
                label: all.need("label")?.line()?,
                drive: all.optional("drive", |item| job::drive(item, Drive::is_floppy))?,
            },
            "add-disk" => Command::AddDisk { drive: job::drive(&all.need("drive")?, changeable)? },
            "save" => Command::Save,
            "go-back" => {
                let session = all.need("session")?;
                let name = session.line()?;
                if name.contains('/') || name.starts_with('.') {
                    return session.fail("must be the name of a folder in history");
                }
                Command::GoBack { session: name }
            }
            "quick-save" => Command::QuickSave,
            "quick-load" => Command::QuickLoad,
            "panel" => Command::Panel { open: all.need("open")?.flag()? },
            "release-mouse" => Command::ReleaseMouse,
            "set" => Command::Set(Setting::read(&all.need("setting")?, &all.need("value")?)?),
            "screenshot" => Command::Screenshot {
                file: all.need("file")?.path()?,
                of: all.or("of", PictureOf::Machine, Item::word)?,
            },
            "text" => Command::Text,
            "report" => Command::Report { file: all.need("file")?.path()? },
            "run-until" => Command::RunUntil { seconds: all.need("seconds")?.number(0.0..=1e6)? },
            "quit" => Command::Quit { lose_changes: all.or("lose_changes", false, Item::flag)? },
            _ => return name.fail("is not a known command"),
        };
        all.end()?;
        Ok(Self { id, command })
    }

    /// The order as one line for the socket, without the line end. An order that the other side would refuse is an
    /// error here.
    pub fn to_line(&self) -> Form<String> {
        let line = self.write();
        let read = Self::from_json(line.as_bytes());
        proven(self, line, read)
    }

    fn write(&self) -> String {
        let order = |name: &str| Out::default().some("id", self.id).put("command", name);
        match &self.command {
            Command::Key { key, action } => order("key").put("key", job::key_name(*key)).put("action", *action),
            Command::Mouse { dx, dy, buttons } => {
                order("mouse").put("dx", f64::from(*dx)).put("dy", f64::from(*dy)).put("buttons", put_words(buttons))
            }
            Command::Pad { port, pressed } => {
                order("pad").put("port", u32::from(*port)).put("pressed", put_words(pressed))
            }
            Command::Paste { text } => order("paste").put("text", text),
            Command::Copy => order("copy"),
            Command::Insert { drive, disk: Medium::Number(number) } => {
                order("insert").put("drive", *drive).put("disk", *number)
            }
            Command::Insert { drive, disk: Medium::File(file) } => {
                order("insert").put("drive", *drive).put("file", file)
            }
            Command::Eject { drive } => order("eject").put("drive", *drive),
            Command::NewDisk { size, label, drive } => {
                order("new-disk").put("size", *size).put("label", label).some("drive", *drive)
            }
            Command::AddDisk { drive } => order("add-disk").put("drive", *drive),
            Command::Save => order("save"),
            Command::GoBack { session } => order("go-back").put("session", session),
            Command::QuickSave => order("quick-save"),
            Command::QuickLoad => order("quick-load"),
            Command::Panel { open } => order("panel").put("open", *open),
            Command::ReleaseMouse => order("release-mouse"),
            Command::Set(setting) => {
                let (name, value) = setting.parts();
                order("set").put("setting", name).put("value", value)
            }
            Command::Screenshot { file, of } => order("screenshot").put("file", file).put("of", *of),
            Command::Text => order("text"),
            Command::Report { file } => order("report").put("file", file),
            Command::RunUntil { seconds } => order("run-until").put("seconds", *seconds),
            Command::Quit { lose_changes } => order("quit").put("lose_changes", *lose_changes),
        }
        .done()
        .line()
    }
}

/// An event with its time.
#[derive(Debug, Clone, PartialEq)]
pub struct Notice {
    /// Seconds inside the machine since it was switched on.
    pub time: f64,
    /// The number of the order that this answers.
    pub id: Option<u32>,
    /// What happened.
    pub event: Event,
}

/// What pc98play tells.
#[derive(Debug, Clone, PartialEq)]
pub enum Event {
    /// The first line on every connection.
    Hello {
        /// Name and version of the engine.
        engine: String,
    },
    /// The window is open, or is now drawn in another way.
    Window {
        /// The window system that is really used.
        session: Session,
        /// The way of drawing that is really used.
        path: DrawingPath,
        /// Name of the graphics driver, as SDL gives it.
        driver: String,
    },
    /// The machine starts from this device.
    Booted {
        /// The device.
        device: BootDevice,
    },
    /// The device of the job has nothing to start.
    NotBootable {
        /// Why, in the form that [`reason`] makes.
        reason: String,
    },
    /// The machine was reset.
    Reset,
    /// The processor stopped for good. The window stays open.
    Halted {
        /// Physical address.
        address: u32,
    },
    /// The text screen, an answer to [`Command::Text`].
    Text {
        /// The rows as Unicode text, made by pc98play, without spaces at the end.
        lines: Vec<String>,
        /// The words and attributes. `None` when the engine cannot tell.
        layer: Option<TextLayer>,
    },
    /// Something happened with a drive.
    Drive {
        /// Which.
        drive: Drive,
        /// What.
        state: DriveState,
    },
    /// Notes were started. Sent at most once for each second inside the machine.
    KeyOn {
        /// How many since the last such event.
        count: u32,
    },
    /// A disk or file was written completely.
    Saved {
        /// The file.
        file: PathBuf,
    },
    /// A disk or file could not be written. The changes are still in memory.
    SaveFailed {
        /// The file.
        file: PathBuf,
        /// Why, in the form that [`reason`] makes.
        reason: String,
    },
    /// See [`EngineEvent::UnknownBios`](crate::engine::EngineEvent::UnknownBios).
    UnknownBios {
        /// Interrupt number.
        interrupt: u8,
        /// Function, from AH.
        function: u8,
        /// Physical address.
        address: u32,
    },
    /// See [`EngineEvent::UnknownPort`](crate::engine::EngineEvent::UnknownPort).
    UnknownPort {
        /// The port.
        port: u16,
        /// The value of a write, `None` for a read.
        value: Option<u16>,
        /// Physical address.
        address: u32,
    },
    /// A character that the font does not have.
    MissingGlyph {
        /// JIS code.
        code: u16,
    },
    /// The program that the built-in DOS started has ended.
    ProgramEnded,
    /// A picture was written, an answer to [`Command::Screenshot`].
    Picture {
        /// The file.
        file: PathBuf,
        /// Points in a row.
        width: u32,
        /// Rows.
        height: u32,
        /// SHA-256 of the points as red, green, blue and 255, row by row.
        sha256: String,
    },
    /// The order was carried out.
    Done,
    /// The order was not carried out, and nothing has changed.
    Refused {
        /// Why, in the form that [`reason`] makes.
        reason: String,
    },
    /// The last line: pc98play ends.
    Stopped {
        /// Why.
        reason: StopReason,
    },
}

words! {
    /// The window system that is used.
    Session {
        /// Wayland.
        Wayland = "wayland",
        /// X11.
        X11 = "x11",
        /// No window, for tests.
        Offscreen = "offscreen",
    }
}

words! {
    /// The way of drawing that is used.
    DrawingPath {
        /// SDL's GPU interface.
        Gpu = "gpu",
        /// SDL's renderer with OpenGL.
        OpenGl = "opengl",
        /// The processor.
        Software = "software",
    }
}

words! {
    /// What happened with a drive.
    DriveState {
        /// The program begins to read.
        Reading = "reading",
        /// The program begins to write.
        Writing = "writing",
        /// Nothing was read or written for half a second.
        Idle = "idle",
        /// A disk was put in.
        Inserted = "inserted",
        /// The disk was taken out.
        Ejected = "ejected",
    }
}

words! {
    /// Why pc98play ends.
    StopReason {
        /// The program switched the computer off.
        PowerOff = "power-off",
        /// The program that DOS started has ended.
        ProgramEnded = "program-ended",
        /// The user closed the window.
        Closed = "closed",
        /// The order `quit`.
        Quit = "quit",
        /// The session ends, or somebody sent a signal.
        Signal = "signal",
        /// Something failed. A message was shown.
        Failed = "failed",
    }
}

fn hex(number: u32, digits: usize) -> Value {
    Value::Text(format!("0x{number:0digits$X}"))
}

impl Notice {
    /// Reads one line from the socket.
    pub fn from_json(line: &[u8]) -> Form<Self> {
        let value = parse_line(line)?;
        let mut all = Item::root(&value).fields()?;
        let time = all.need("time")?.number(0.0..=1e9)?;
        let id = all.optional("id", |item| item.whole(0..=i64::from(u32::MAX)))?;
        let name = all.need("event")?;
        let count = |item: &Item| item.whole(1..=i64::from(u32::MAX));
        let event = match name.text()? {
            "hello" => {
                all.format(CONTROL_FORMAT)?;
                Event::Hello { engine: all.need("engine")?.line()? }
            }
            "window" => Event::Window {
                session: all.need("session")?.word()?,
                path: all.need("path")?.word()?,
                driver: all.need("driver")?.text()?.to_owned(),
            },
            "booted" => Event::Booted { device: all.need("device")?.word()? },
            "not-bootable" => Event::NotBootable { reason: all.need("reason")?.line()? },
            "reset" => Event::Reset,
            "halted" => Event::Halted { address: all.need("address")?.hex(ADDRESS)? },
            "text" => {
                let lines =
                    all.need("lines")?.list()?.iter().map(|l| l.text().map(str::to_owned)).collect::<Form<_>>()?;
                let codes = all.optional("codes", Item::list)?;
                let attributes = all.optional("attributes", Item::list)?;
                let cursor = all.optional("cursor", |item| match &item.list()?[..] {
                    [row, column] => Ok((row.whole(0..=99)?, column.whole(0..=79)?)),
                    _ => item.fail("must be row and column"),
                })?;
                let layer = match (codes, attributes) {
                    (None, None) if cursor.is_none() => None,
                    (Some(codes), Some(attributes)) => Some(read_layer(&codes, &attributes, cursor)?),
                    _ => return Err(FormError::new("", "\"codes\" and \"attributes\" belong together")),
                };
                Event::Text { lines, layer }
            }
            "drive" => Event::Drive { drive: all.need("drive")?.word()?, state: all.need("state")?.word()? },
            "key-on" => Event::KeyOn { count: count(&all.need("count")?)? },
            "saved" => Event::Saved { file: all.need("file")?.path()? },
            "save-failed" => Event::SaveFailed { file: all.need("file")?.path()?, reason: all.need("reason")?.line()? },
            "unknown-bios" => Event::UnknownBios {
                interrupt: all.need("interrupt")?.hex(2)? as u8,
                function: all.need("function")?.hex(2)? as u8,
                address: all.need("address")?.hex(ADDRESS)?,
            },
            "unknown-port" => Event::UnknownPort {
                port: all.need("port")?.hex(4)? as u16,
                value: all.optional("value", |item| item.hex(4))?.map(|value| value as u16),
                address: all.need("address")?.hex(ADDRESS)?,
            },
            "missing-glyph" => Event::MissingGlyph { code: all.need("code")?.hex(4)? as u16 },
            "program-ended" => Event::ProgramEnded,
            "picture" => Event::Picture {
                file: all.need("file")?.path()?,
                width: count(&all.need("width")?)?,
                height: count(&all.need("height")?)?,
                sha256: {
                    let sum = all.need("sha256")?;
                    let text = sum.text()?;
                    if text.len() != 64 || !text.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f')) {
                        return sum.fail("must be 64 small hexadecimal digits");
                    }
                    text.to_owned()
                },
            },
            "done" => Event::Done,
            "refused" => Event::Refused { reason: all.need("reason")?.line()? },
            "stopped" => Event::Stopped { reason: all.need("reason")?.word()? },
            _ => return name.fail("is not a known event"),
        };
        all.end()?;
        Ok(Self { time, id, event })
    }

    /// The notice as one line for the socket, without the line end. A notice that the other side would refuse is an
    /// error here.
    pub fn to_line(&self) -> Form<String> {
        let line = self.write();
        let read = Self::from_json(line.as_bytes());
        proven(self, line, read)
    }

    fn write(&self) -> String {
        let notice = |name: &str| Out::default().put("time", self.time).some("id", self.id).put("event", name);
        match &self.event {
            Event::Hello { engine } => notice("hello").put("format", CONTROL_FORMAT).put("engine", engine),
            Event::Window { session, path, driver } => {
                notice("window").put("session", *session).put("path", *path).put("driver", driver)
            }
            Event::Booted { device } => notice("booted").put("device", *device),
            Event::NotBootable { reason } => notice("not-bootable").put("reason", reason),
            Event::Reset => notice("reset"),
            Event::Halted { address } => notice("halted").put("address", hex(*address, ADDRESS)),
            Event::Text { lines, layer } => {
                let out = notice("text").put("lines", lines.iter().map(Value::from).collect::<Vec<_>>());
                match layer {
                    None => out,
                    Some(layer) => write_layer(out, layer),
                }
            }
            Event::Drive { drive, state } => notice("drive").put("drive", *drive).put("state", *state),
            Event::KeyOn { count } => notice("key-on").put("count", *count),
            Event::Saved { file } => notice("saved").put("file", file),
            Event::SaveFailed { file, reason } => notice("save-failed").put("file", file).put("reason", reason),
            Event::UnknownBios { interrupt, function, address } => notice("unknown-bios")
                .put("interrupt", hex((*interrupt).into(), 2))
                .put("function", hex((*function).into(), 2))
                .put("address", hex(*address, ADDRESS)),
            Event::UnknownPort { port, value, address } => notice("unknown-port")
                .put("port", hex((*port).into(), 4))
                .some("value", value.map(|value| hex(value.into(), 4)))
                .put("address", hex(*address, ADDRESS)),
            Event::MissingGlyph { code } => notice("missing-glyph").put("code", hex((*code).into(), 4)),
            Event::ProgramEnded => notice("program-ended"),
            Event::Picture { file, width, height, sha256 } => {
                notice("picture").put("file", file).put("width", *width).put("height", *height).put("sha256", sha256)
            }
            Event::Done => notice("done"),
            Event::Refused { reason } => notice("refused").put("reason", reason),
            Event::Stopped { reason } => notice("stopped").put("reason", *reason),
        }
        .done()
        .line()
    }
}

/// Each row is one string: four hexadecimal digits for each word, two for each attribute.
fn write_layer(out: Out, layer: &TextLayer) -> Out {
    let rows = |digits: fn(&crate::text::Cell) -> String| -> Vec<Value> {
        layer.rows().map(|row| Value::Text(row.iter().map(digits).collect())).collect()
    };
    out.put("codes", rows(|cell| format!("{:04X}", cell.word)))
        .put("attributes", rows(|cell| format!("{:02X}", cell.attribute)))
        .some("cursor", layer.cursor.map(|(row, column)| vec![(row as f64).into(), (column as f64).into()]))
}

fn read_layer(codes: &[Item], attributes: &[Item], cursor: Option<(usize, usize)>) -> Form<TextLayer> {
    /// Cuts a row into numbers of `digits` hexadecimal digits.
    fn numbers(item: &Item, digits: usize) -> Form<Vec<u32>> {
        let text = item.text()?;
        let good = |b: u8| matches!(b, b'0'..=b'9' | b'A'..=b'F');
        if !text.len().is_multiple_of(digits) || !text.bytes().all(good) {
            return item.fail(format!("must be groups of {digits} hexadecimal digits in capital letters"));
        }
        let groups = text.as_bytes().chunks(digits);
        Ok(groups.map(|group| group.iter().fold(0, |n, b| n * 16 + char::from(*b).to_digit(16).unwrap_or(0))).collect())
    }
    let mut layer = TextLayer { columns: 0, cells: Vec::new(), cursor };
    if codes.len() != attributes.len() {
        return Err(FormError::new("attributes", "must have as many rows as \"codes\""));
    }
    for (code, attribute) in codes.iter().zip(attributes) {
        let (words, bytes) = (numbers(code, 4)?, numbers(attribute, 2)?);
        if layer.columns == 0 {
            layer.columns = words.len();
        }
        if !matches!(words.len(), 40 | 80) || words.len() != layer.columns {
            return code.fail("every row must have 80 words, or every row 40");
        }
        if bytes.len() != words.len() {
            return attribute.fail("must have as many places as the row of \"codes\"");
        }
        let cells = words.iter().zip(&bytes);
        layer.cells.extend(cells.map(|(w, a)| crate::text::Cell { word: *w as u16, attribute: *a as u8 }));
    }
    if layer.cells.is_empty() {
        return Err(FormError::new("codes", "must have at least one row"));
    }
    Ok(layer)
}

impl From<&[PadPart]> for PadState {
    fn from(pressed: &[PadPart]) -> Self {
        let has = |part| pressed.contains(&part);
        Self {
            up: has(PadPart::Up),
            down: has(PadPart::Down),
            left: has(PadPart::Left),
            right: has(PadPart::Right),
            trigger1: has(PadPart::Trigger1),
            trigger2: has(PadPart::Trigger2),
        }
    }
}

/// The file for `pc98play --ask FILE` and `pc98play --message FILE`.
///
/// `--ask` prints the number of the chosen answer on standard output, from 1, and ends with [`exit::GOOD`]. Closed
/// without an answer it prints nothing and ends with [`exit::NO_ANSWER`]. `--message` ends with [`exit::GOOD`].
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Question {
    /// The name in the title bar.
    pub title: String,
    /// The question or message; it may have several lines.
    pub text: String,
    /// The answers. Empty for a message.
    pub choices: Vec<String>,
    /// The answer that is marked at the start, from 1.
    pub default: u32,
}

impl Question {
    /// Reads the file.
    pub fn from_json(text: &[u8]) -> Form<Self> {
        let value = json::parse(text)?;
        let mut all = Item::root(&value).fields()?;
        all.format(CONTROL_FORMAT)?;
        let title = all.need("title")?.line()?;
        let item = all.need("text")?;
        let text = item.text()?.to_owned();
        if text.trim().is_empty() || text.contains(|c: char| c.is_control() && c != '\n') {
            return item.fail("must be text, not empty");
        }
        let choices = match all.maybe("choices") {
            None => Vec::new(),
            Some(item) => match item.list()? {
                list if list.len() < 2 => return item.fail("must be at least two answers"),
                list => list.iter().map(Item::line).collect::<Form<_>>()?,
            },
        };
        let default = all.optional("default", |item| item.whole(1..=choices.len().max(1) as i64))?;
        if default.is_some() && choices.is_empty() {
            return Err(FormError::new("default", "needs \"choices\""));
        }
        all.end()?;
        Ok(Self { title, text, choices, default: default.unwrap_or(1) })
    }

    /// The question as a file. A question that pc98play would refuse is an error here.
    pub fn to_json(&self) -> Form<Value> {
        let value = self.write();
        let read = Self::from_json(value.line().as_bytes());
        proven(self, value, read)
    }

    fn write(&self) -> Value {
        let asks = !self.choices.is_empty();
        Out::default()
            .put("format", CONTROL_FORMAT)
            .put("title", &self.title)
            .put("text", &self.text)
            .some("choices", asks.then(|| self.choices.iter().map(Value::from).collect::<Vec<_>>()))
            .some("default", (asks || self.default != 1).then_some(self.default))
            .done()
    }
}
