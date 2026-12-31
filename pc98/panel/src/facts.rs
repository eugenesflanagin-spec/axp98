// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! What the panel knows about the title. The window program keeps this up to date; the panel only shows it.

use std::path::PathBuf;

use pc98_contract::{
    control::{Command, DiskSize, KeyAction, Medium, Setting},
    engine::Drive,
    job::{DiskSpeed, Job, KeyMode, Language, Model, PadMode, Shape, SoundBoard},
    text::TextLayer,
};

use crate::letters::tidy;

/// Everything that the panel shows.
#[derive(Debug, Clone, PartialEq)]
pub struct Facts {
    /// Name of the title.
    pub title: String,
    /// The computer.
    pub model: Model,
    /// Its real clock in MHz, from the engine.
    pub mhz: f64,
    /// Name and version of the engine.
    pub engine: String,
    /// Pictures in a second, from the engine.
    pub picture_hz: f64,
    /// The sound board.
    pub board: SoundBoard,
    /// The floppies of the title.
    pub disks: Vec<DiskFact>,
    /// What is in the two floppy drives.
    pub floppy_drives: [Option<Inside>; 2],
    /// What is in the CD drive.
    pub cd: Option<Inside>,
    /// The floppy drive that the program read or wrote last.
    pub last_read: Option<Drive>,
    /// Names of disks with changes that are not in a file yet.
    pub unsaved: Vec<String>,
    /// A disk that could not be saved, and what the system says about it.
    pub failed: Option<(String, String)>,
    /// Earlier sessions, the newest first.
    pub sessions: Vec<Session>,
    /// True when there is a quick save to go back to.
    pub quick_save: bool,
    /// The settings that can change while the title runs.
    pub settings: Settings,
    /// True when changed settings are remembered for the next start.
    pub settings_kept: bool,
    /// Which key of the keyboard does the work of a special PC-98 key: scan code and the name of the key.
    pub key_places: Vec<(u8, String)>,
    /// PC-98 keys that are down because the panel pressed them, for example KANA.
    pub held: Vec<u8>,
    /// Names of the connected controllers.
    pub controllers: Vec<String>,
    /// The text screen, read when the panel opens.
    pub screen: Option<TextLayer>,
    /// The text in the clipboard, read when the panel opens.
    pub clipboard: Option<String>,
    /// The file for a report. `None` hides the button.
    pub report_file: Option<PathBuf>,
    /// The locale of the desktop, see [`Lang::choose`](crate::Lang::choose).
    pub locale: String,
}

/// A floppy of the title.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DiskFact {
    /// Its number in the manifest.
    pub number: u32,
    /// Its label.
    pub label: String,
    /// Write-protected.
    pub protect: bool,
    /// Its size, if it is one of the two that a new disk can have.
    pub size: Option<DiskSize>,
}

/// A disk in a drive.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Inside {
    /// Its number, if it belongs to the title.
    pub number: Option<u32>,
    /// Its label.
    pub label: String,
    /// Write-protected.
    pub protect: bool,
}

/// An earlier session in `history`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Session {
    /// The name of its folder, for `go-back`.
    pub name: String,
    /// What the list shows, for example date, time and the disks that changed.
    pub label: String,
}

/// The settings that can change while the title runs, with the names of the job file.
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
    /// The facts at the start of a job. The clock, the rate and the name of the engine come from the engine; until
    /// then they are the ones of the job.
    pub fn from_job(job: &Job) -> Self {
        let disks: Vec<_> = job
            .floppies
            .iter()
            .map(|floppy| DiskFact {
                number: floppy.number,
                label: tidy(&floppy.label),
                protect: floppy.protect,
                size: None,
            })
            .collect();
        let inside = |drive| {
            let floppy = job.floppies.iter().find(|floppy| floppy.drive == Some(drive))?;
            Some(Inside { number: Some(floppy.number), label: tidy(&floppy.label), protect: floppy.protect })
        };
        Self {
            title: tidy(&job.title.name),
            model: job.machine.model,
            mhz: job.machine.mhz.unwrap_or_default(),
            engine: String::new(),
            picture_hz: 56.42,
            board: job.sound.board,
            floppy_drives: [inside(Drive::Fdd1), inside(Drive::Fdd2)],
            cd: job.cd.as_ref().map(|cd| Inside { number: None, label: tidy(&cd.label), protect: true }),
            disks,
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
            settings_kept: false,
            key_places: Vec::new(),
            held: Vec::new(),
            controllers: Vec::new(),
            screen: None,
            clipboard: None,
            report_file: None,
            locale: String::new(),
        }
    }

    /// What is in a drive. The hard disks are not a matter of the panel.
    pub fn inside(&self, drive: Drive) -> Option<&Inside> {
        match drive {
            Drive::Fdd1 => self.floppy_drives[0].as_ref(),
            Drive::Fdd2 => self.floppy_drives[1].as_ref(),
            Drive::Cd => self.cd.as_ref(),
            Drive::Hdd1 | Drive::Hdd2 => None,
        }
    }

    fn put(&mut self, drive: Drive, disk: Option<Inside>) {
        match drive {
            Drive::Fdd1 => self.floppy_drives[0] = disk,
            Drive::Fdd2 => self.floppy_drives[1] = disk,
            Drive::Cd => self.cd = disk,
            Drive::Hdd1 | Drive::Hdd2 => {}
        }
    }

    /// Takes over what a command has done, as far as the command itself tells it. The panel calls this for its own
    /// commands; the window program calls it for those that came another way, for example from a test.
    ///
    /// A new disk, a disk from the file dialog, saves and sessions are not in the command. The window program enters
    /// them itself, before it gives the answer to the panel.
    pub fn did(&mut self, command: &Command) {
        match command {
            Command::Insert { drive, disk } => {
                let inside =
                    match disk {
                        Medium::Number(number) => self.disks.iter().find(|disk| disk.number == *number).map(|disk| {
                            Inside { number: Some(*number), label: disk.label.clone(), protect: disk.protect }
                        }),
                        Medium::File(file) => {
                            let label = tidy(&file.file_stem().unwrap_or_default().to_string_lossy());
                            Some(Inside { number: None, label, protect: *drive == Drive::Cd })
                        }
                    };
                self.put(*drive, inside);
            }
            Command::Eject { drive } => self.put(*drive, None),
            Command::Set(setting) => self.settings.set(setting),
            Command::QuickSave => self.quick_save = true,
            Command::Key { key, action: KeyAction::Down } if !self.held.contains(key) => self.held.push(*key),
            Command::Key { key, action: KeyAction::Up } => self.held.retain(|held| held != key),
            _ => {}
        }
    }
}

/// The name of a model as people write it: `PC-9801RA`.
pub fn model_name(model: Model) -> &'static str {
    match model {
        Model::Pc9801Vm => "PC-9801VM",
        Model::Pc9801Vx => "PC-9801VX",
        Model::Pc9801Rs => "PC-9801RS",
        Model::Pc9801Ra => "PC-9801RA",
        Model::Pc9821As => "PC-9821As",
        Model::Pc9821Ap => "PC-9821Ap",
    }
}
