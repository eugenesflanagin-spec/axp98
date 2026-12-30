// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! I1: the machine, as the window, the saves and the tests see it.
//!
//! The shape follows the trait `Machine` of Neetan (Nils Hasenbanck, BSD-3-Clause), so that the adapter to it stays
//! thin. No code was taken.

use std::{
    borrow::Cow,
    fmt,
    path::{Path, PathBuf},
};

use crate::{
    form::words,
    job::{Bios, BootDevice, DateTime, DosVersion, Model, SoundBoard},
    roms::RomSet,
    text::TextLayer,
};

/// Makes a machine and switches it on. An adapter exports one function of this type.
///
/// The machine belongs to the thread that made it: [`Engine`] is not `Send`.
pub type Build = fn(&MachineJob, &RomSet) -> Result<Box<dyn Engine>>;

/// The result of a call to the engine.
pub type Result<T> = std::result::Result<T, EngineError>;

/// What the engine needs to build a machine. [`Job::machine_job`](crate::job::Job::machine_job) makes it.
#[derive(Debug, Clone, PartialEq)]
pub struct MachineJob {
    /// The computer.
    pub model: Model,
    /// The wanted clock. The engine takes the nearest that it has; [`Engine::cpu_hz`] tells which.
    pub mhz: Option<f64>,
    /// Version of the built-in DOS.
    pub dos: DosVersion,
    /// Which BIOS.
    pub bios: Bios,
    /// Where to start from. Always one device, never "try them all".
    pub boot: BootDevice,
    /// Date and time at the start. `None`: the clock of this computer. With a date, two runs are equal.
    pub date: Option<DateTime>,
    /// The sound board.
    pub board: SoundBoard,
    /// Memory for ADPCM on the 86 board.
    pub adpcm_ram: bool,
    /// Samples in a second for [`Engine::sound`].
    pub sample_rate: u32,
    /// The disks that are in the drives when the machine is switched on.
    pub disks: Vec<Disk>,
    /// A CD image, by its description file (`.cue`, `.ccd`, ...). It is opened for reading only.
    pub cd: Option<PathBuf>,
}

/// A disk and its drive.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Disk {
    /// The drive. Not [`Drive::Cd`].
    pub drive: Drive,
    /// The whole image. The engine writes only to this copy in memory.
    pub image: Vec<u8>,
    /// The format of the image.
    pub kind: ImageKind,
    /// True when the write-protect tab is set.
    pub protect: bool,
}

words! {
    /// A drive of the machine.
    Drive {
        /// First floppy drive.
        Fdd1 = "fdd1",
        /// Second floppy drive.
        Fdd2 = "fdd2",
        /// First hard disk.
        Hdd1 = "hdd1",
        /// Second hard disk.
        Hdd2 = "hdd2",
        /// CD drive.
        Cd = "cd",
    }
}

impl Drive {
    /// Every drive, in the order of [`DriveActivity::drives`].
    pub const ALL: [Self; 5] = [Self::Fdd1, Self::Fdd2, Self::Hdd1, Self::Hdd2, Self::Cd];

    /// True for the two floppy drives.
    pub fn is_floppy(self) -> bool {
        matches!(self, Self::Fdd1 | Self::Fdd2)
    }

    /// True for the two hard disks.
    pub fn is_hard_disk(self) -> bool {
        matches!(self, Self::Hdd1 | Self::Hdd2)
    }
}

words! {
    /// The image formats that an engine reads itself. All others are converted before (`pc98/media`).
    ImageKind {
        /// D88, also `.d98`, `.88d`, `.98d`.
        D88 = "d88",
        /// The sectors of a 1.2 MB floppy and nothing else.
        Hdm = "hdm",
        /// Anex86 floppy image.
        Fdi = "fdi",
        /// T98-Next floppy image.
        Nfd = "nfd",
        /// Anex86 hard-disk image.
        Hdi = "hdi",
        /// T98-Next hard-disk image.
        Nhd = "nhd",
    }
}

impl ImageKind {
    /// True for the formats of hard disks.
    pub fn is_hard_disk(self) -> bool {
        matches!(self, Self::Hdi | Self::Nhd)
    }
}

/// A finished picture.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Picture<'a> {
    /// Points in a row.
    pub width: usize,
    /// Rows. 200 rows are shown with twice the height.
    pub height: usize,
    /// Red, green, blue and 255 for each point, row by row without gaps.
    pub rgba: Cow<'a, [u8]>,
    /// Counts the pictures since the start and never goes back. The same number means the same picture.
    pub number: u64,
}

/// A joystick at one of the two ports. True means pressed.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct PadState {
    /// Up.
    pub up: bool,
    /// Down.
    pub down: bool,
    /// Left.
    pub left: bool,
    /// Right.
    pub right: bool,
    /// First trigger.
    pub trigger1: bool,
    /// Second trigger.
    pub trigger2: bool,
}

/// The left mouse button in [`Engine::mouse`].
pub const MOUSE_LEFT: u8 = 1;
/// The right mouse button in [`Engine::mouse`].
pub const MOUSE_RIGHT: u8 = 2;

/// What the program did with each drive since the last call.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct DriveActivity {
    /// One entry for each drive of [`Drive::ALL`].
    pub drives: [Activity; 5],
}

/// What the program did with one drive.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct Activity {
    /// Something was read, or looked for.
    pub read: bool,
    /// Something was written, so [`Engine::image_bytes`] has changed.
    pub written: bool,
}

impl DriveActivity {
    /// The entry of one drive.
    pub fn of(&self, drive: Drive) -> Activity {
        self.drives[drive as usize]
    }

    /// The entry of one drive, for changing it.
    pub fn of_mut(&mut self, drive: Drive) -> &mut Activity {
        &mut self.drives[drive as usize]
    }
}

/// The largest number of events that wait for [`Engine::events`].
pub const MAX_EVENTS: usize = 1000;

/// Something that happened inside the machine. `address` is the physical address of the instruction.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum EngineEvent {
    /// The first sector of a device, or the built-in DOS, was started.
    Booted {
        /// The device.
        device: BootDevice,
    },
    /// The device named in the job has nothing that can be started.
    NotBootable {
        /// Why, for a person.
        reason: String,
    },
    /// A BIOS call that does not exist or is not written yet.
    UnknownBios {
        /// Interrupt number.
        interrupt: u8,
        /// The function, from AH.
        function: u8,
        /// Place of the call.
        address: u32,
    },
    /// A port that no device answers.
    UnknownPort {
        /// The port.
        port: u16,
        /// The value of a write, `None` for a read.
        value: Option<u16>,
        /// Place of the instruction.
        address: u32,
    },
    /// A sound chip was told to start a note.
    KeyOn,
    /// A character for which the font has only the "missing" box.
    MissingGlyph {
        /// JIS code.
        code: u16,
    },
    /// The program that the built-in DOS was asked to start has ended.
    ProgramEnded,
    /// The machine was reset.
    Reset,
    /// The processor stopped and no interrupt can wake it.
    Halted {
        /// Where.
        address: u32,
    },
}

/// Why the engine refused a call.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct EngineError {
    /// For the program.
    pub kind: ErrorKind,
    /// For a person: one sentence in English without a path.
    pub reason: String,
}

words! {
    /// The kinds of [`EngineError`].
    ErrorKind {
        /// This engine or this model does not have the drive.
        NoSuchDrive = "no-such-drive",
        /// There is already a disk in the drive.
        DriveNotEmpty = "drive-not-empty",
        /// The image is damaged or of another format.
        BadImage = "bad-image",
        /// The image is good, but this model cannot use it.
        WrongModel = "wrong-model",
        /// A font, drum file or ROM piece cannot be used.
        BadRoms = "bad-roms",
        /// The engine cannot do this.
        NotSupported = "not-supported",
        /// A state of another engine, of another version, or a damaged one.
        BadState = "bad-state",
        /// A file could not be read.
        File = "file",
    }
}

impl EngineError {
    /// Makes an error.
    pub fn new(kind: ErrorKind, reason: impl Into<String>) -> Self {
        Self { kind, reason: reason.into() }
    }
}

impl fmt::Display for EngineError {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        out.write_str(&self.reason)
    }
}

impl std::error::Error for EngineError {}

/// A running machine.
///
/// Time inside the machine moves only in [`run`](Self::run). The same job and the same calls at the same number of
/// cycles give the same pictures, samples and disks, when the job names a date.
///
/// A call for something that a machine does not have (a mouse on a machine without one) is not an error: nothing
/// happens. Calls that a person waits for (disks, states) say why they failed.
pub trait Engine {
    /// Name and version, for messages and results.
    fn name(&self) -> String;

    /// The real clock of the processor.
    fn cpu_hz(&self) -> f64;

    /// Runs for about this many cycles and returns the cycles that were used. That can be a few more, because an
    /// instruction is never cut in two. The caller subtracts them from the next turn.
    fn run(&mut self, cycles: u64) -> u64;

    /// The picture of the last vertical blank. Nothing is drawn by this call. Only [`run`](Self::run) and
    /// [`restore`](Self::restore) bring another picture, and it has a higher number.
    fn picture(&self) -> Picture<'_>;

    /// Pictures in a second, from the clock of the video circuit. It changes when a program changes the mode.
    fn picture_hz(&self) -> f64;

    /// The text screen as it stands in memory now. It can be newer than [`picture`](Self::picture), which shows a new
    /// character only after the next vertical blank. `None` when the engine cannot tell or the program has switched
    /// text off.
    fn text(&self) -> Option<TextLayer>;

    /// The last [`picture`](Self::picture) without the text: the same moment, size and number. `None` when the engine
    /// cannot tell. It may be drawn by this call, so it is for tests and not for every picture.
    fn graphics(&self) -> Option<Picture<'_>>;

    /// A key goes down, or up with bit 7 ([`keys`](crate::keys)).
    fn key(&mut self, scancode: u8);

    /// Characters for the keyboard buffer: Shift-JIS and control codes such as 0Dh. Returns how many bytes it took;
    /// the caller offers the rest again after some time. A character of two bytes is taken whole or not at all.
    fn paste(&mut self, shift_jis: &[u8]) -> usize;

    /// The mouse moved by this many points, and these buttons are down ([`MOUSE_LEFT`], [`MOUSE_RIGHT`]).
    fn mouse(&mut self, dx: i16, dy: i16, buttons: u8);

    /// The state of the joystick at port 1 or 2.
    fn pad(&mut self, port: u8, state: PadState);

    /// Takes the sound that was made since the last call: left, right, left, right, from -1 to 1. Returns how many
    /// values were written, always an even number. What did not fit comes with the next call; an engine may forget
    /// what is older than a second.
    fn sound(&mut self, out: &mut [f32]) -> usize;

    /// Puts a disk into an empty floppy drive. The program sees "not ready" for a moment, as with a real disk.
    /// Hard disks are there from the start and cannot be inserted.
    fn insert(&mut self, disk: Disk) -> Result<()>;

    /// Takes a floppy out. **What was written to it is lost**, so the caller reads [`image_bytes`](Self::image_bytes)
    /// before. An empty drive is not an error.
    fn eject(&mut self, drive: Drive) -> Result<()>;

    /// Puts a CD into the drive, by its description file. It is opened for reading only.
    fn insert_cd(&mut self, path: &Path) -> Result<()>;

    /// Takes the CD out.
    fn eject_cd(&mut self);

    /// The whole image of a floppy or hard disk with everything that was written, in the format in which it came.
    /// `None` for an empty drive and for the CD. An image to which nothing was written is the same, byte for byte.
    fn image_bytes(&self, drive: Drive) -> Option<Vec<u8>>;

    /// What was read and written since the last call.
    fn drive_activity(&mut self) -> DriveActivity;

    /// What happened since the last call, oldest first. An engine may leave out repetitions of the same event, and it
    /// drops everything after [`MAX_EVENTS`].
    fn events(&mut self) -> Vec<EngineEvent>;

    /// True after the program has switched the computer off.
    fn wants_to_end(&self) -> bool;

    /// The state of the whole machine, disks included. It is valid only for a machine of the same job in this process.
    fn snapshot(&mut self) -> Result<Vec<u8>>;

    /// Goes back to a state. After an error the machine is as it was. After a success every disk counts as written,
    /// because it may differ from what was saved last. If the picture changes at once, it gets a new number.
    fn restore(&mut self, state: &[u8]) -> Result<()>;
}
