// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! I2: the job file. `pc98run` writes it, `pc98play --job FILE` reads it. `job.schema.json` describes the same form.

use std::{
    collections::BTreeMap,
    fmt,
    path::{Path, PathBuf},
};

use crate::{
    engine::{Disk, Drive, MachineJob},
    form::{Form, FormError, Item, Out, Word, proven, words},
    json::{self, Value},
    keys,
};

/// The version of the job format that this crate reads and writes.
pub const JOB_FORMAT: u32 = 1;

/// One title and how it is to be started.
#[derive(Debug, Clone, PartialEq)]
pub struct Job {
    /// The title.
    pub title: Title,
    /// Folder of the title (I4), with `media`, `drive_c` and `history`.
    pub title_folder: PathBuf,
    /// The computer.
    pub machine: Machine,
    /// Sound board and volume.
    pub sound: Sound,
    /// All floppies of the title, also those that are not in a drive at the start.
    pub floppies: Vec<Floppy>,
    /// Hard-disk images.
    pub hard_disks: Vec<HardDisk>,
    /// A CD image.
    pub cd: Option<CdImage>,
    /// A folder that the machine sees as a hard disk, in the first free hard-disk drive.
    pub folder: Option<PathBuf>,
    /// What the built-in DOS starts.
    pub program: Option<Program>,
    /// Where saves go.
    pub saves: Saves,
    /// Where pc98play notes the settings that the user changes while the title runs, so that the launcher can remember
    /// them ([`changed_settings`](crate::control::changed_settings)). `None`: they hold until the window is closed.
    pub settings_file: Option<PathBuf>,
    /// The window.
    pub window: Window,
    /// Keyboard, mouse and controllers.
    pub input: Input,
    /// Threads that pc98play may use. `None`: as many as are useful. 1: everything on one core.
    pub cores: Option<u32>,
    /// Other files in place of the built-in font, drums and ROM pieces.
    pub roms: RomFiles,
    /// Sentences for the user, shown when the window opens, for example "This disk image needs the PC-9821 class."
    pub notes: Vec<String>,
    /// The control socket. Without it there is none.
    pub control: Option<Control>,
}

/// Which title.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Title {
    /// The id of the title, which is also the name of its folder.
    pub id: String,
    /// The name in the title bar.
    pub name: String,
    /// The application id for the desktop: `pc98run`, or `pc98run-<id>` for a title with its own menu entry.
    pub app_id: String,
}

/// Which computer, and how it starts.
#[derive(Debug, Clone, PartialEq)]
pub struct Machine {
    /// The model.
    pub model: Model,
    /// A wanted clock in MHz. The engine takes the nearest that it has.
    pub mhz: Option<f64>,
    /// Version of the built-in DOS.
    pub dos: DosVersion,
    /// Which BIOS.
    pub bios: Bios,
    /// Where to start from.
    pub boot: BootDevice,
    /// Waiting for floppies.
    pub disk: DiskSpeed,
    /// Date and time at the start, for runs that must be equal. `None`: the clock of this computer.
    pub date: Option<DateTime>,
}

words! {
    /// A model of the engine. The launcher chooses it from the image and the speed word (design, 3.6).
    Model {
        /// V30.
        Pc9801Vm = "pc9801vm",
        /// 286: `slow`.
        Pc9801Vx = "pc9801vx",
        /// 386SX.
        Pc9801Rs = "pc9801rs",
        /// 386: `normal`.
        Pc9801Ra = "pc9801ra",
        /// 486: 256 colours, CD drive, hard disks with 512-byte sectors.
        Pc9821As = "pc9821as",
        /// Faster 486: `fast`.
        Pc9821Ap = "pc9821ap",
    }
}

impl Model {
    /// Only the PC-9821 models have a CD drive.
    pub fn has_cd_drive(self) -> bool {
        matches!(self, Self::Pc9821As | Self::Pc9821Ap)
    }
}

words! {
    /// A device to start from.
    BootDevice {
        /// First floppy drive.
        Fdd1 = "fdd1",
        /// Second floppy drive.
        Fdd2 = "fdd2",
        /// First hard disk.
        Hdd1 = "hdd1",
        /// Second hard disk.
        Hdd2 = "hdd2",
        /// The built-in DOS.
        Dos = "dos",
    }
}

impl BootDevice {
    /// The drive, or `None` for the built-in DOS.
    pub fn drive(self) -> Option<Drive> {
        Drive::from_word(self.word())
    }
}

words! {
    /// Which version the built-in DOS claims to be.
    DosVersion {
        /// 3.10
        Dos310 = "3.10",
        /// 6.20
        Dos620 = "6.20",
    }
}

words! {
    /// Which BIOS the machine has.
    Bios {
        /// The engine's own, partly outside the machine.
        Hle = "hle",
        /// Our complete ROM ([`RomSet::base`](crate::roms::RomSet::base)).
        Rom = "rom",
    }
}

words! {
    /// Waiting for floppies.
    DiskSpeed {
        /// Shorter waiting while no key is pressed and no music plays.
        Fast = "fast",
        /// As long as on the real computer.
        Real = "real",
    }
}

words! {
    /// A sound board. The names are those of `pc98run`.
    SoundBoard {
        /// PC-9801-26K (YM2203).
        Board26k = "26k",
        /// PC-9801-86 (YM2608 and PCM).
        Board86 = "86",
        /// Both.
        Both = "86+26k",
        /// No sound board.
        None = "none",
    }
}

words! {
    /// Where saves go.
    Saves {
        /// Into the private copies in the title's folder.
        Copy = "copy",
        /// Into the user's own files. Only because the user said so.
        Original = "original",
    }
}

/// A date and a time without a time zone.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub struct DateTime {
    /// 1980 to 2079, the years that PC-98 programs can tell apart.
    pub year: u16,
    /// 1 to 12.
    pub month: u8,
    /// 1 to 31.
    pub day: u8,
    /// 0 to 23.
    pub hour: u8,
    /// 0 to 59.
    pub minute: u8,
    /// 0 to 59.
    pub second: u8,
}

impl DateTime {
    /// Reads `1993-04-01T12:00:00`.
    pub fn parse(text: &str) -> Option<Self> {
        let bytes = text.as_bytes();
        let shape = bytes.iter().zip(b"0000-00-00T00:00:00").all(|(have, want)| match want {
            b'0' => have.is_ascii_digit(),
            sign => have == sign,
        });
        if bytes.len() != 19 || !shape {
            return None;
        }
        let part = |at: usize| (bytes[at] - b'0') * 10 + (bytes[at + 1] - b'0');
        let date = Self {
            year: u16::from(part(0)) * 100 + u16::from(part(2)),
            month: part(5),
            day: part(8),
            hour: part(11),
            minute: part(14),
            second: part(17),
        };
        let good = (1980..=2079).contains(&date.year)
            && (1..=12).contains(&date.month)
            && (1..=date.days_in_month()).contains(&date.day)
            && date.hour < 24
            && date.minute < 60
            && date.second < 60;
        good.then_some(date)
    }

    fn days_in_month(self) -> u8 {
        match self.month {
            2 if self.year.is_multiple_of(4) => 29, // right for 1980 to 2079
            2 => 28,
            4 | 6 | 9 | 11 => 30,
            _ => 31,
        }
    }

    /// Day of the week, Sunday is 0.
    pub fn weekday(self) -> u8 {
        let before = |month| Self { month, ..self }.days_in_month();
        let year = u32::from(self.year) - 1980;
        let days = year * 365 + year.div_ceil(4) + (1..self.month).map(|m| u32::from(before(m))).sum::<u32>();
        ((days + u32::from(self.day) + 1) % 7) as u8 // 1 January 1980 was a Tuesday
    }
}

impl fmt::Display for DateTime {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        let Self { year, month, day, hour, minute, second } = self;
        write!(out, "{year:04}-{month:02}-{day:02}T{hour:02}:{minute:02}:{second:02}")
    }
}

/// Sound.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Sound {
    /// The board.
    pub board: SoundBoard,
    /// Memory for ADPCM on the 86 board. The real board has none.
    pub adpcm_ram: bool,
    /// 0 to 100.
    pub volume: u8,
}

/// A floppy of the title.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Floppy {
    /// Its number in the manifest, from 1. The panel and `insert` use it.
    pub number: u32,
    /// The image file.
    pub file: PathBuf,
    /// The name in the panel.
    pub label: String,
    /// Write-protected.
    pub protect: bool,
    /// The drive at the start, if it is in one.
    pub drive: Option<Drive>,
}

/// A hard-disk image.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct HardDisk {
    /// The image file.
    pub file: PathBuf,
    /// The name in the panel.
    pub label: String,
    /// Its drive.
    pub drive: Drive,
}

/// A CD image.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CdImage {
    /// The description file, for example `.cue`.
    pub file: PathBuf,
    /// The name in the panel.
    pub label: String,
}

/// A program for the built-in DOS.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Program {
    /// Where it lies: `None` for the folder of the job, otherwise a drive.
    pub on: Option<Drive>,
    /// Its path there, with `/` between the names as they are in the folder or on the disk.
    pub path: String,
    /// The rest of the command line.
    pub arguments: String,
    /// What happens when it has ended.
    pub at_end: AtEnd,
}

words! {
    /// What happens when the program that the built-in DOS started has ended.
    AtEnd {
        /// The window closes.
        Close = "close",
        /// When the program has left something on the screen, the window stays until the user has pressed a key.
        /// Otherwise it closes.
        Wait = "wait",
    }
}

/// How the window looks at the start.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Window {
    /// Points of the screen for one PC-98 point. `None`: the largest whole number that fits.
    pub scale: Option<u8>,
    /// The shape of the picture.
    pub shape: Shape,
    /// Begin with a full screen.
    pub fullscreen: bool,
    /// Run a little too fast, so that every picture is shown once at 60 Hz.
    pub smooth: bool,
    /// Wayland or X11.
    pub display: Display,
    /// How the picture is drawn.
    pub drawing: Drawing,
    /// Language of the panel and of messages.
    pub language: Language,
}

words! {
    /// The shape of the picture.
    Shape {
        /// Square points.
        Square = "square",
        /// 4:3, as on the monitors of the time.
        FourThree = "4:3",
    }
}

words! {
    /// Which window system.
    Display {
        /// What the session offers.
        Auto = "auto",
        /// X11, also inside a Wayland session.
        X11 = "x11",
        /// Wayland.
        Wayland = "wayland",
    }
}

words! {
    /// How the picture is drawn.
    Drawing {
        /// The first of the others that works, in this order.
        Auto = "auto",
        /// SDL's GPU interface.
        Gpu = "gpu",
        /// SDL's renderer with OpenGL.
        OpenGl = "opengl",
        /// The processor.
        Software = "software",
    }
}

words! {
    /// Language of the panel and of messages.
    Language {
        /// The language of the desktop.
        Auto = "auto",
        /// English.
        English = "en",
        /// Japanese.
        Japanese = "ja",
    }
}

/// Keyboard, mouse and controllers.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Input {
    /// What a key of the desktop's keyboard means.
    pub keys: KeyMode,
    /// The key for the panel, by the name that SDL gives it.
    pub panel_key: String,
    /// What a controller does.
    pub pad: PadMode,
    /// For [`PadMode::Keys`]: controller button (SDL's name) to scan code.
    pub pad_keys: BTreeMap<String, u8>,
}

words! {
    /// What a key of the desktop's keyboard means.
    KeyMode {
        /// The PC-98 key at the same place, for games.
        Position = "position",
        /// The character on it, for text programs. The desktop's input method works.
        Character = "character",
    }
}

words! {
    /// What a controller does.
    PadMode {
        /// It is the joystick at port 1, a second one at port 2.
        Joystick = "joystick",
        /// It presses keys.
        Keys = "keys",
        /// Nothing.
        Off = "off",
    }
}

/// The names of controller buttons, as SDL 3 writes them in its mapping files.
pub const PAD_BUTTONS: [&str; 15] = [
    "a",
    "b",
    "x",
    "y",
    "back",
    "guide",
    "start",
    "leftstick",
    "rightstick",
    "leftshoulder",
    "rightshoulder",
    "dpup",
    "dpdown",
    "dpleft",
    "dpright",
];

/// Files in place of the built-in ones (I5).
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct RomFiles {
    /// A font in V98 order.
    pub font: Option<PathBuf>,
    /// The drum file.
    pub drums: Option<PathBuf>,
    /// The JSON files of ROM pieces. `None`: the built-in pieces. An empty list: no pieces at all.
    pub pieces: Option<Vec<PathBuf>>,
}

/// The control socket (I3).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Control {
    /// Where pc98play makes the socket. It lies in a folder that only the user can open.
    pub socket: PathBuf,
    /// Whether the machine runs by itself.
    pub pace: Pace,
}

words! {
    /// Whether the machine runs by itself.
    Pace {
        /// At its own speed, as for a user.
        Real = "real",
        /// Only inside `run-until`, as fast as it can. For runs that must be equal.
        Steps = "steps",
    }
}

impl Job {
    /// A job with the title, the folder and the machine, and the default for everything else.
    pub fn new(title: Title, title_folder: PathBuf, model: Model, boot: BootDevice) -> Self {
        Self {
            title,
            title_folder,
            machine: Machine {
                model,
                mhz: None,
                dos: DosVersion::Dos620,
                bios: Bios::Hle,
                boot,
                disk: DiskSpeed::Fast,
                date: None,
            },
            sound: Sound { board: SoundBoard::Board86, adpcm_ram: false, volume: 100 },
            floppies: Vec::new(),
            hard_disks: Vec::new(),
            cd: None,
            folder: None,
            program: None,
            saves: Saves::Copy,
            settings_file: None,
            window: Window {
                scale: None,
                shape: Shape::Square,
                fullscreen: false,
                smooth: false,
                display: Display::Auto,
                drawing: Drawing::Auto,
                language: Language::Auto,
            },
            input: Input {
                keys: KeyMode::Position,
                panel_key: "Right Ctrl".into(),
                pad: PadMode::Joystick,
                pad_keys: BTreeMap::new(),
            },
            cores: None,
            roms: RomFiles::default(),
            notes: Vec::new(),
            control: None,
        }
    }

    /// Reads a job file and checks it.
    pub fn from_json(text: &[u8]) -> Form<Self> {
        let value = json::parse(text)?;
        let mut all = Item::root(&value).fields()?;
        all.format(JOB_FORMAT)?;
        let title = read_title(&all.need("title")?)?;
        let folder = all.need("title_folder")?.path()?;
        let machine = read_machine(&all.need("machine")?)?;
        let mut job = Self::new(title, folder, machine.model, machine.boot);
        job.machine = machine;
        if let Some(item) = all.maybe("sound") {
            job.sound = read_sound(&item, job.sound)?;
        }
        if let Some(item) = all.maybe("floppies") {
            job.floppies = item.list()?.iter().map(read_floppy).collect::<Form<_>>()?;
        }
        if let Some(item) = all.maybe("hard_disks") {
            job.hard_disks = item.list()?.iter().map(read_hard_disk).collect::<Form<_>>()?;
        }
        job.cd = all.optional("cd", read_cd)?;
        job.folder = all.optional("folder", Item::path)?;
        job.program = all.optional("program", read_program)?;
        job.saves = all.or("saves", job.saves, Item::word)?;
        job.settings_file = all.optional("settings_file", Item::path)?;
        if let Some(item) = all.maybe("window") {
            job.window = read_window(&item, job.window)?;
        }
        if let Some(item) = all.maybe("input") {
            job.input = read_input(&item, job.input)?;
        }
        job.cores = all.or("cores", None, |item| auto_or(item, 1..=1024))?;
        job.roms = all.or("roms", RomFiles::default(), read_roms)?;
        if let Some(item) = all.maybe("notes") {
            job.notes = item.list()?.iter().map(Item::line).collect::<Form<_>>()?;
        }
        job.control = all.optional("control", read_control)?;
        all.end()?;
        job.fits_together()?;
        Ok(job)
    }

    /// Checks everything that [`from_json`](Self::from_json) checks, for a job that was made in Rust.
    pub fn check(&self) -> Form<()> {
        self.to_json().map(|_| ())
    }

    /// Checks what one field alone cannot tell.
    fn fits_together(&self) -> Form<()> {
        let fail = |place: String, reason: &str| Err(FormError::new(place, reason));
        for (at, floppy) in self.floppies.iter().enumerate() {
            let before = &self.floppies[..at];
            if before.iter().any(|other| other.number == floppy.number) {
                return fail(format!("floppies[{at}].number"), "is the number of another floppy");
            }
            if floppy.drive.is_some() && before.iter().any(|other| other.drive == floppy.drive) {
                return fail(format!("floppies[{at}].drive"), "already has a floppy");
            }
        }
        for (at, disk) in self.hard_disks.iter().enumerate() {
            if self.hard_disks[..at].iter().any(|other| other.drive == disk.drive) {
                return fail(format!("hard_disks[{at}].drive"), "already has a hard disk");
            }
        }
        if self.cd.is_some() && !self.machine.model.has_cd_drive() {
            let models = Model::WORDS.iter().filter(|(_, model)| model.has_cd_drive()).map(|(word, _)| *word);
            return fail("cd".into(), &format!("needs a CD drive: machine.model {}", crate::form::one_of(models)));
        }
        if self.folder.is_some() && self.folder_drive().is_none() {
            return fail("folder".into(), "needs a hard-disk drive, and both are taken");
        }
        if let Some(drive) = self.machine.boot.drive()
            && !self.in_drive(drive)
        {
            return fail("machine.boot".into(), "names a drive that is empty at the start");
        }
        if let Some(program) = &self.program {
            if self.machine.boot != BootDevice::Dos {
                return fail("program".into(), "can only be started by the built-in DOS: machine.boot must be \"dos\"");
            }
            let there = match program.on {
                None => self.folder.is_some(),
                Some(Drive::Cd) => self.cd.is_some(),
                Some(drive) => self.in_drive(drive),
            };
            if !there {
                return fail("program.on".into(), "names a place where nothing is at the start");
            }
        }
        if self.input.pad != PadMode::Keys && !self.input.pad_keys.is_empty() {
            return fail("input.pad_keys".into(), "is only for \"pad\": \"keys\"");
        }
        Ok(())
    }

    fn in_drive(&self, drive: Drive) -> bool {
        self.floppies.iter().any(|floppy| floppy.drive == Some(drive))
            || self.hard_disks.iter().any(|disk| disk.drive == drive)
        // A folder is a data disk without a boot sector, so nothing starts from it by itself.
    }

    /// The hard-disk drive in which the machine sees the folder.
    pub fn folder_drive(&self) -> Option<Drive> {
        self.folder.as_ref()?;
        [Drive::Hdd1, Drive::Hdd2].into_iter().find(|drive| self.hard_disks.iter().all(|disk| disk.drive != *drive))
    }

    /// The part for the engine. `disks` are the images that the caller has read: every floppy and hard disk with a
    /// drive, and the volume made from the folder.
    pub fn machine_job(&self, sample_rate: u32, disks: Vec<Disk>) -> MachineJob {
        MachineJob {
            model: self.machine.model,
            mhz: self.machine.mhz,
            dos: self.machine.dos,
            bios: self.machine.bios,
            boot: self.machine.boot,
            date: self.machine.date,
            board: self.sound.board,
            adpcm_ram: self.sound.adpcm_ram,
            sample_rate,
            disks,
            cd: self.cd.as_ref().map(|cd| cd.file.clone()),
        }
    }

    /// The job as a file. Everything is written, defaults too. A job that pc98play would refuse is an error here.
    pub fn to_json(&self) -> Form<Value> {
        let value = self.write();
        let read = Self::from_json(value.line().as_bytes());
        proven(self, value, read)
    }

    fn write(&self) -> Value {
        let list = |items: &[PathBuf]| items.iter().map(Value::from).collect::<Vec<_>>();
        Out::default()
            .put("format", JOB_FORMAT)
            .put(
                "title",
                Out::default()
                    .put("id", &self.title.id)
                    .put("name", &self.title.name)
                    .put("app_id", &self.title.app_id)
                    .done(),
            )
            .put("title_folder", &self.title_folder)
            .put(
                "machine",
                Out::default()
                    .put("model", self.machine.model)
                    .some("mhz", self.machine.mhz)
                    .put("dos", self.machine.dos)
                    .put("bios", self.machine.bios)
                    .put("boot", self.machine.boot)
                    .put("disk", self.machine.disk)
                    .some("date", self.machine.date.map(|date| Value::Text(date.to_string())))
                    .done(),
            )
            .put(
                "sound",
                Out::default()
                    .put("board", self.sound.board)
                    .put("adpcm_ram", self.sound.adpcm_ram)
                    .put("volume", u32::from(self.sound.volume))
                    .done(),
            )
            .put("floppies", self.floppies.iter().map(Floppy::to_json).collect::<Vec<_>>())
            .put("hard_disks", self.hard_disks.iter().map(HardDisk::to_json).collect::<Vec<_>>())
            .some("cd", self.cd.as_ref().map(|cd| Out::default().put("file", &cd.file).put("label", &cd.label).done()))
            .some("folder", self.folder.as_ref())
            .some("program", self.program.as_ref().map(Program::to_json))
            .put("saves", self.saves)
            .some("settings_file", self.settings_file.as_ref())
            .put("window", self.window.to_json())
            .put("input", self.input.to_json())
            .put("cores", self.cores.map_or("auto".into(), Value::from))
            .put(
                "roms",
                Out::default()
                    .some("font", self.roms.font.as_ref())
                    .some("drums", self.roms.drums.as_ref())
                    .some("pieces", self.roms.pieces.as_deref().map(list))
                    .done(),
            )
            .put("notes", self.notes.iter().map(Value::from).collect::<Vec<_>>())
            .some(
                "control",
                self.control
                    .as_ref()
                    .map(|control| Out::default().put("socket", &control.socket).put("pace", control.pace).done()),
            )
            .done()
    }
}

/// `"auto"` or a whole number.
pub(crate) fn auto_or<T: TryFrom<i64>>(item: &Item, range: std::ops::RangeInclusive<i64>) -> Form<Option<T>> {
    if *item.value == Value::from("auto") {
        return Ok(None);
    }
    let (from, to) = (*range.start(), *range.end());
    match item.whole(range) {
        Ok(number) => Ok(Some(number)),
        Err(_) => item.fail(format!("must be \"auto\" or a whole number from {from} to {to}")),
    }
}

/// Letters, digits and a few signs: safe as a file name and as a D-Bus or desktop-file name.
fn plain(item: &Item, signs: &str, longest: usize) -> Form<String> {
    let text = item.text()?;
    let good = |letter: char| letter.is_ascii_alphanumeric() || signs.contains(letter);
    if text.is_empty() || text.len() > longest || !text.chars().all(good) {
        return item.fail(format!("must have 1 to {longest} letters A-Z, a-z, digits or {signs}"));
    }
    Ok(text.to_owned())
}

fn read_title(item: &Item) -> Form<Title> {
    let mut all = item.fields()?;
    let title = Title {
        id: plain(&all.need("id")?, "-", 80)?,
        name: all.need("name")?.line()?,
        app_id: all.or("app_id", "pc98run".into(), |item| plain(item, "-", 100))?,
    };
    all.end()?;
    Ok(title)
}

fn read_machine(item: &Item) -> Form<Machine> {
    let mut all = item.fields()?;
    let machine = Machine {
        model: all.need("model")?.word()?,
        mhz: all.optional("mhz", |item| item.number(1.0..=1000.0))?,
        dos: all.or("dos", DosVersion::Dos620, Item::word)?,
        bios: all.or("bios", Bios::Hle, Item::word)?,
        boot: all.need("boot")?.word()?,
        disk: all.or("disk", DiskSpeed::Fast, Item::word)?,
        date: all.optional("date", |item| match DateTime::parse(item.text()?) {
            Some(date) => Ok(date),
            None => item.fail("must be a date and time from 1980 to 2079 like 1993-04-01T12:00:00"),
        })?,
    };
    all.end()?;
    Ok(machine)
}

fn read_sound(item: &Item, default: Sound) -> Form<Sound> {
    let mut all = item.fields()?;
    let sound = Sound {
        board: all.or("board", default.board, Item::word)?,
        adpcm_ram: all.or("adpcm_ram", default.adpcm_ram, Item::flag)?,
        volume: all.or("volume", default.volume, |item| item.whole(0..=100))?,
    };
    all.end()?;
    Ok(sound)
}

/// A drive of a certain kind.
pub(crate) fn drive(item: &Item, kind: fn(Drive) -> bool) -> Form<Drive> {
    match item.word() {
        Ok(drive) if kind(drive) => Ok(drive),
        _ => item.fail(crate::form::one_of(Drive::ALL.into_iter().filter(|drive| kind(*drive)).map(Word::word))),
    }
}

fn read_floppy(item: &Item) -> Form<Floppy> {
    let mut all = item.fields()?;
    let floppy = Floppy {
        number: all.need("number")?.whole(1..=999)?,
        file: all.need("file")?.path()?,
        label: all.need("label")?.line()?,
        protect: all.or("protect", false, Item::flag)?,
        drive: all.optional("drive", |item| drive(item, Drive::is_floppy))?,
    };
    all.end()?;
    Ok(floppy)
}

impl Floppy {
    fn to_json(&self) -> Value {
        Out::default()
            .put("number", self.number)
            .put("file", &self.file)
            .put("label", &self.label)
            .put("protect", self.protect)
            .some("drive", self.drive)
            .done()
    }
}

fn read_hard_disk(item: &Item) -> Form<HardDisk> {
    let mut all = item.fields()?;
    let disk = HardDisk {
        file: all.need("file")?.path()?,
        label: all.need("label")?.line()?,
        drive: drive(&all.need("drive")?, Drive::is_hard_disk)?,
    };
    all.end()?;
    Ok(disk)
}

impl HardDisk {
    fn to_json(&self) -> Value {
        Out::default().put("file", &self.file).put("label", &self.label).put("drive", self.drive).done()
    }
}

fn read_cd(item: &Item) -> Form<CdImage> {
    let mut all = item.fields()?;
    let cd = CdImage { file: all.need("file")?.path()?, label: all.need("label")?.line()? };
    all.end()?;
    Ok(cd)
}

fn read_program(item: &Item) -> Form<Program> {
    let mut all = item.fields()?;
    let on = all.need("on")?;
    let on = if *on.value == Value::from("folder") {
        None
    } else if let Ok(drive) = on.word() {
        Some(drive)
    } else {
        let drives = Drive::ALL.into_iter().map(Word::word);
        return on.fail(crate::form::one_of(std::iter::once("folder").chain(drives)));
    };
    let path = all.need("path")?;
    let text = path.line()?;
    if text.split('/').any(|name| matches!(name, "" | "." | "..")) || text.contains('\\') {
        return path.fail("must be a path inside the folder or disk, with / between the names");
    }
    let arguments = all.or("arguments", String::new(), |item| match item.text()? {
        text if text.contains(char::is_control) => item.fail("must be one line"),
        // DOS keeps the length in one byte, and 126 is its own limit. In Shift-JIS no letter needs more bytes.
        text if text.chars().map(|c| if c.is_ascii() { 1 } else { 2 }).sum::<usize>() > 126 => {
            item.fail("is longer than the 126 bytes that DOS allows")
        }
        text => Ok(text.to_owned()),
    })?;
    let at_end = all.or("at_end", AtEnd::Close, Item::word)?;
    all.end()?;
    Ok(Program { on, path: text, arguments, at_end })
}

impl Program {
    fn to_json(&self) -> Value {
        Out::default()
            .put("on", self.on.map_or("folder", Word::word))
            .put("path", &self.path)
            .put("arguments", &self.arguments)
            .put("at_end", self.at_end)
            .done()
    }
}

fn read_window(item: &Item, default: Window) -> Form<Window> {
    let mut all = item.fields()?;
    let window = Window {
        scale: all.or("scale", default.scale, |item| auto_or(item, 1..=16))?,
        shape: all.or("shape", default.shape, Item::word)?,
        fullscreen: all.or("fullscreen", default.fullscreen, Item::flag)?,
        smooth: all.or("smooth", default.smooth, Item::flag)?,
        display: all.or("display", default.display, Item::word)?,
        drawing: all.or("drawing", default.drawing, Item::word)?,
        language: all.or("language", default.language, Item::word)?,
    };
    all.end()?;
    Ok(window)
}

impl Window {
    fn to_json(&self) -> Value {
        Out::default()
            .put("scale", self.scale.map_or("auto".into(), |scale| Value::from(u32::from(scale))))
            .put("shape", self.shape)
            .put("fullscreen", self.fullscreen)
            .put("smooth", self.smooth)
            .put("display", self.display)
            .put("drawing", self.drawing)
            .put("language", self.language)
            .done()
    }
}

fn read_input(item: &Item, default: Input) -> Form<Input> {
    let mut all = item.fields()?;
    let mut input = Input {
        keys: all.or("keys", default.keys, Item::word)?,
        panel_key: all.or("panel_key", default.panel_key, Item::line)?,
        pad: all.or("pad", default.pad, Item::word)?,
        pad_keys: BTreeMap::new(),
    };
    if let Some(item) = all.maybe("pad_keys") {
        let mut map = item.fields()?;
        for button in PAD_BUTTONS {
            if let Some(key) = map.maybe(button) {
                input.pad_keys.insert(button.into(), key_code(&key)?);
            }
        }
        map.end()?;
    }
    all.end()?;
    Ok(input)
}

impl Input {
    fn to_json(&self) -> Value {
        let map = self.pad_keys.iter().map(|(button, code)| (button.clone(), key_name(*code).into()));
        Out::default()
            .put("keys", self.keys)
            .put("panel_key", &self.panel_key)
            .put("pad", self.pad)
            .some("pad_keys", (!self.pad_keys.is_empty()).then(|| Value::Object(map.collect())))
            .done()
    }
}

/// The scan code for the name of a PC-98 key.
pub(crate) fn key_code(item: &Item) -> Form<u8> {
    match keys::code(item.text()?) {
        Some(code) => Ok(code),
        None => item.fail("is not the name of a PC-98 key; the list is in src/keys.rs"),
    }
}

/// The name for a scan code, or an empty text, which [`key_code`] refuses.
pub(crate) fn key_name(code: u8) -> &'static str {
    if code & keys::RELEASED == 0 { keys::name(code).unwrap_or("") } else { "" }
}

fn read_roms(item: &Item) -> Form<RomFiles> {
    let mut all = item.fields()?;
    let roms = RomFiles {
        font: all.optional("font", Item::path)?,
        drums: all.optional("drums", Item::path)?,
        pieces: all.optional("pieces", |item| item.list()?.iter().map(Item::path).collect())?,
    };
    all.end()?;
    Ok(roms)
}

fn read_control(item: &Item) -> Form<Control> {
    let mut all = item.fields()?;
    let socket = all.need("socket")?;
    let control = Control { socket: socket.path()?, pace: all.or("pace", Pace::Real, Item::word)? };
    if control.socket.as_os_str().len() > LONGEST_SOCKET {
        return socket.fail(format!("must not be longer than {LONGEST_SOCKET} bytes, the limit of Linux"));
    }
    all.end()?;
    Ok(control)
}

/// `sun_path` in `sockaddr_un` has 108 bytes with a zero at the end.
const LONGEST_SOCKET: usize = 107;

/// Reads a job file from the disk.
pub fn load(path: &Path) -> Form<Job> {
    let text = std::fs::read(path).map_err(|error| FormError::new(path.to_string_lossy(), error.to_string()))?;
    Job::from_json(&text)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn dates() {
        for (text, weekday) in [
            ("1980-01-01T00:00:00", 2),
            ("1980-02-29T00:00:00", 5),
            ("1993-04-01T12:34:56", 4),
            ("2000-02-29T23:59:59", 2),
            ("2026-12-30T00:00:00", 3),
            ("2079-12-31T00:00:00", 0),
        ] {
            let date = DateTime::parse(text).expect(text);
            assert_eq!(date.to_string(), text);
            assert_eq!(date.weekday(), weekday, "{text}");
        }
        for text in [
            "1979-12-31T00:00:00",
            "2080-01-01T00:00:00",
            "1993-02-29T00:00:00",
            "1993-13-01T00:00:00",
            "1993-04-31T00:00:00",
            "1993-04-01T24:00:00",
            "1993-04-01 12:00:00",
            "1993-04-01T12:00",
            "1993-04-01T12:00:00Z",
            "",
        ] {
            assert_eq!(DateTime::parse(text), None, "{text}");
        }
    }

    #[test]
    fn a_new_job_says_the_same_as_a_file_with_only_the_needed_fields() {
        let text = br#"{"format": 1, "title": {"id": "a-1", "name": "A"}, "title_folder": "/t",
            "machine": {"model": "pc9801ra", "boot": "dos"}}"#;
        let title = Title { id: "a-1".into(), name: "A".into(), app_id: "pc98run".into() };
        let job = Job::new(title, "/t".into(), Model::Pc9801Ra, BootDevice::Dos);
        assert_eq!(Job::from_json(text), Ok(job));
    }

    #[test]
    fn a_folder_takes_the_first_free_drive() {
        let title = Title { id: "a-1".into(), name: "A".into(), app_id: "pc98run".into() };
        let mut job = Job::new(title, "/t".into(), Model::Pc9801Ra, BootDevice::Dos);
        assert_eq!(job.folder_drive(), None);
        job.folder = Some("/t/drive_c".into());
        assert_eq!(job.folder_drive(), Some(Drive::Hdd1));
        job.hard_disks.push(HardDisk { file: "/a.hdi".into(), label: "a".into(), drive: Drive::Hdd1 });
        assert_eq!(job.folder_drive(), Some(Drive::Hdd2));
        assert_eq!(job.check(), Ok(()));
        job.hard_disks.push(HardDisk { file: "/b.hdi".into(), label: "b".into(), drive: Drive::Hdd2 });
        assert_eq!(job.check().unwrap_err().place, "folder");
    }
}
