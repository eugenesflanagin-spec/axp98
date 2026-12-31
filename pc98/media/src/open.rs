// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Opening an image: finding out what it is, and handing it to an engine.

use std::{
    borrow::Cow,
    fs::{self, File},
    io::Read,
    ops::Range,
    path::Path,
};

use pc98_contract::engine::ImageKind;

use crate::{
    bytes::Bytes,
    error::{Kind, MediaError, Result},
    floppy::{Floppy, HDM_SIZE, Media},
    forms::{self, Anex86, MAX_DISKS},
    hard_disk::{HardDisk, HardForm, MAX_HARD_DISK, hdi_header},
};

/// No file with floppy disks is larger. The largest real one seen holds a dozen disks.
const MAX_FLOPPY_FILE: usize = 64 << 20;
/// Room for a header and for a few bytes too many at the end.
const MAX_HARD_FILE: usize = MAX_HARD_DISK + (1 << 20);

/// The form of an image file.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum Form {
    /// One or more floppies with every detail, with the endings `.d88`, `.88d`, `.d98`, `.98d`, `.d77` and `.d68`.
    D88,
    /// The sectors of a floppy and nothing else, with many endings: `.hdm`, `.xdf`, `.tfd`, `.dup`, `.2hd`, `.img`, ...
    Plain,
    /// Anex86 floppy.
    Fdi,
    /// T98-Next floppy.
    Nfd,
    /// Virtual98 floppy, `.fdd`.
    Vfdd,
    /// Floppy of the copying programs DCP and DCU.
    Dcp,
    /// Floppy with 256 bytes in front, `.fim` and `.dip`.
    Fim,
    /// The sectors of a 1.2 MB BASIC floppy, `.hdb`.
    Hdb,
    /// An index `.2hd` whose sectors lie in a file `.dat`.
    TwoHd,
    /// Anex86 hard disk.
    Hdi,
    /// T98-Next hard disk.
    Nhd,
    /// T98 hard disk.
    Thd,
}

impl Form {
    /// Its usual name.
    pub fn name(self) -> &'static str {
        match self {
            Self::D88 => "D88",
            Self::Plain => "HDM",
            Self::Fdi => "FDI",
            Self::Nfd => "NFD",
            Self::Vfdd => "FDD",
            Self::Dcp => "DCP",
            Self::Fim => "FIM",
            Self::Hdb => "HDB",
            Self::TwoHd => "2HD",
            Self::Hdi => "HDI",
            Self::Nhd => "NHD",
            Self::Thd => "THD",
        }
    }
}

/// Endings of files that hold plain sectors. Without one of these names, such a file is only taken when it has a DOS
/// file system.
const PLAIN_ENDINGS: [&str; 12] = ["hdm", "xdf", "tfd", "dup", "2hd", "bin", "img", "ima", "flp", "fdi", "fdd", "dsk"];

/// The word in the names of [`OTHER`] for a file that has to be unpacked by the user.
const ARCHIVE: &str = "an archive";

/// Things that somebody may drop on the program, and what they are.
const OTHER: [(&str, &str); 20] = [
    ("iso", "a CD image"),
    ("cue", "a CD image"),
    ("ccd", "a CD image"),
    ("mds", "a CD image"),
    ("mdf", "a CD image"),
    ("nrg", "a CD image"),
    ("chd", "a CHD image"),
    ("fcd", "a packed CD image"),
    ("fix", "a packed FIX floppy"),
    ("vfl", "a packed VFL floppy"),
    ("slf", "a packed SLF floppy"),
    ("hdd", "a Virtual98 SCSI hard disk"),
    ("hdn", "a SCSI hard disk"),
    ("hds", "a SCSI hard disk"),
    ("zip", ARCHIVE),
    ("lzh", ARCHIVE),
    ("lha", ARCHIVE),
    ("rar", ARCHIVE),
    ("7z", ARCHIVE),
    ("gz", ARCHIVE),
];

/// An opened image. It holds the whole file in memory and never writes to it.
#[derive(Debug, Clone)]
pub struct Image {
    form: Form,
    file: Vec<u8>,
    /// The `.dat` of a 2HD image.
    companion: Vec<u8>,
    /// Where each floppy lies in the file.
    disks: Vec<Range<usize>>,
    hard_disk: Option<HardDisk>,
}

impl Image {
    /// Opens a file for reading.
    pub fn open(path: &Path) -> Result<Self> {
        let ending = ending_of(path);
        let mut file = open_regular(path, "the image")?;
        let size = file.metadata().map_err(|error| MediaError::file("the image cannot be read", &error))?.len();
        let size = usize::try_from(size).unwrap_or(usize::MAX);
        // The beginning tells whether so much may be read.
        let mut head = Vec::new();
        let read = |file: &mut File, limit: usize, into: &mut Vec<u8>| {
            let limit = (limit + 1 - into.len()) as u64;
            file.take(limit).read_to_end(into).map_err(|error| MediaError::file("the image cannot be read", &error))
        };
        read(&mut file, 4095, &mut head)?;
        let form = hard_form(&head, &ending, size);
        let limit = if form.is_some() { MAX_HARD_FILE } else { MAX_FLOPPY_FILE };
        if size > limit {
            return Err(other(&ending).unwrap_or_else(|| match limit {
                MAX_HARD_FILE => MediaError::new(Kind::TooLarge, "this hard disk is larger than 512 MB"),
                _ => MediaError::new(Kind::Unknown, "this is no disk image of a PC-98"),
            }));
        }
        if let Some(form) = form {
            HardDisk::claimed(form, &head)?;
        }
        head.reserve_exact(size.saturating_sub(head.len()));
        read(&mut file, limit, &mut head)?;
        if head.len() > limit {
            return Err(MediaError::new(Kind::TooLarge, "the image grew while it was read"));
        }
        let companion = if forms::is_2hd_index(&head) { companion(path)? } else { None };
        Self::from_bytes(head, &ending, companion)
    }

    /// Takes a file that is already in memory. `ending` is the end of its name without the point; three forms have no
    /// other mark. `companion` is the `.dat` that belongs to a 2HD index.
    pub fn from_bytes(file: Vec<u8>, ending: &str, companion: Option<Vec<u8>>) -> Result<Self> {
        let ending = ending.to_ascii_lowercase();
        let mut image = Self { form: Form::Plain, file, companion: Vec::new(), disks: Vec::new(), hard_disk: None };
        if let Some(form) = hard_form(&image.file, &ending, image.file.len()) {
            image.form = match form {
                HardForm::Hdi => Form::Hdi,
                HardForm::Nhd => Form::Nhd,
                HardForm::Thd => Form::Thd,
            };
            image.hard_disk = Some(HardDisk::read(form, &image.file)?);
            return Ok(image);
        }
        if image.file.len() > MAX_FLOPPY_FILE {
            return Err(other(&ending)
                .unwrap_or_else(|| MediaError::new(Kind::TooLarge, "this file is too large for a floppy image")));
        }
        image.disks.push(0..image.file.len());
        image.form = floppy_form(&image.file, &ending)?;
        match image.form {
            Form::D88 => {
                image.disks = forms::d88_disks(&image.file);
                if image.disks.len() > MAX_DISKS {
                    return Err(MediaError::new(
                        Kind::TooLarge,
                        format!("this file holds more than {MAX_DISKS} disks"),
                    ));
                }
            }
            Form::TwoHd => {
                image.companion = companion.ok_or_else(|| {
                    MediaError::new(Kind::File, "this 2HD image needs a second file with the same name and .dat")
                })?;
            }
            _ => {}
        }
        // Reading every disk now means that no later step can fail because of the image.
        for number in 0..image.disks.len() {
            image.floppy(number)?;
        }
        Ok(image)
    }

    /// The form of the file.
    pub fn form(&self) -> Form {
        self.form
    }

    /// How many floppies are in the file. 0 for a hard disk.
    pub fn disks(&self) -> usize {
        self.disks.len()
    }

    /// The hard disk, if it is one.
    pub fn hard_disk(&self) -> Option<&HardDisk> {
        self.hard_disk.as_ref()
    }

    /// The sectors of the hard disk; empty for floppies.
    pub fn hard_disk_sectors(&self) -> &[u8] {
        self.hard_disk.as_ref().map_or(&[], |disk| disk.sectors(&self.file))
    }

    fn part(&self, number: usize) -> Result<&[u8]> {
        let place = self.disks.get(number).cloned();
        let missing = || MediaError::new(Kind::Unknown, format!("the image has no disk {}", number + 1));
        place.map(|place| &self.file[place]).ok_or_else(missing)
    }

    /// A floppy of the file, from 0.
    pub fn floppy(&self, number: usize) -> Result<Floppy<'_>> {
        let part = self.part(number)?;
        match self.form {
            Form::D88 => forms::d88(part),
            Form::Plain | Form::Hdb => forms::plain(part),
            Form::Fdi => Anex86::read(part).map_or_else(
                || Err(MediaError::damaged("the header of this FDI image contradicts itself")),
                |head| head.floppy(part),
            ),
            Form::Nfd => forms::nfd(part),
            Form::Vfdd => forms::vfdd(part),
            Form::Dcp => forms::dcp(part),
            Form::Fim => forms::fim(part),
            Form::TwoHd => forms::two_hd(part, &self.companion),
            Form::Hdi | Form::Nhd | Form::Thd => Err(MediaError::new(Kind::Unknown, "a hard disk has no floppies")),
        }
    }

    /// The sum over the sectors, the `sectors_sha256` of a manifest. `number` counts floppies; a hard disk has only 0.
    pub fn sector_sum(&self, number: usize) -> Result<String> {
        match &self.hard_disk {
            Some(disk) if number == 0 => Ok(disk.sector_sum(&self.file)),
            _ => Ok(self.floppy(number)?.sector_sum()),
        }
    }

    /// The image for an engine, which knows only the forms of [`ImageKind`]. A form that it knows is handed over as it
    /// is. Everything else becomes an HDM when it is a plain 1.2 MB disk, otherwise a D88; a hard disk becomes an HDI.
    pub fn for_engine(&self, number: usize) -> Result<(ImageKind, Cow<'_, [u8]>)> {
        if let Some(disk) = &self.hard_disk {
            if number != 0 {
                self.part(number)?;
            }
            let end = disk.place.end;
            return Ok(match self.form {
                Form::Nhd => (ImageKind::Nhd, Cow::Borrowed(&self.file[..end])),
                Form::Hdi => (ImageKind::Hdi, Cow::Borrowed(&self.file[..end])),
                _ => {
                    let mut whole = hdi_header(disk.shape);
                    whole.extend_from_slice(disk.sectors(&self.file));
                    (ImageKind::Hdi, Cow::Owned(whole))
                }
            });
        }
        let part = self.part(number)?;
        Ok(match self.form {
            Form::D88 => (ImageKind::D88, Cow::Borrowed(part)),
            Form::Nfd => (ImageKind::Nfd, Cow::Borrowed(part)),
            Form::Plain if part.len() == HDM_SIZE => (ImageKind::Hdm, Cow::Borrowed(part)),
            Form::Fdi => {
                // Some files have a few bytes too many, which an engine may refuse.
                let end = Anex86::read(part).map_or(part.len(), |head| head.header + head.size);
                (ImageKind::Fdi, Cow::Borrowed(&part[..end]))
            }
            _ => {
                let floppy = self.floppy(number)?;
                match floppy.to_hdm() {
                    Some(plain) => (ImageKind::Hdm, Cow::Owned(plain)),
                    None => (ImageKind::D88, Cow::Owned(floppy.to_d88()?)),
                }
            }
        })
    }
}

/// A new, empty floppy for a program that wants to format one itself.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum NewFloppy {
    /// 1.2 MB: 77 cylinders with 8 sectors of 1,024 bytes.
    Large,
    /// 640 KB: 80 cylinders with 8 sectors of 512 bytes.
    Small,
}

impl NewFloppy {
    /// The image, with sectors that hold nothing. No file system is on it.
    pub fn image(self) -> (ImageKind, Vec<u8>) {
        const SMALL: usize = 512 * 8 * 160;
        match self {
            Self::Large => (ImageKind::Hdm, vec![0xE5; HDM_SIZE]),
            Self::Small => {
                let empty = vec![0xE5; SMALL];
                let floppy = Floppy::from_plain(&empty, 512, 8, Media::Dd);
                (ImageKind::D88, floppy.and_then(|floppy| floppy.to_d88()).unwrap_or_default())
            }
        }
    }
}

fn ending_of(path: &Path) -> String {
    path.extension().map(|ending| ending.to_string_lossy().to_ascii_lowercase()).unwrap_or_default()
}

/// Opens a file for reading, but no pipe or device, which could wait or never end.
pub(crate) fn open_regular(path: &Path, what: &str) -> Result<File> {
    let fault = |error| MediaError::file(format_args!("{what} cannot be read"), &error);
    if !fs::metadata(path).map_err(fault)?.is_file() {
        return Err(MediaError::new(Kind::File, format!("{what} is no ordinary file")));
    }
    File::open(path).map_err(fault)
}

/// Reads the `.dat` next to a 2HD index, however its ending is written.
fn companion(index: &Path) -> Result<Option<Vec<u8>>> {
    for ending in ["dat", "DAT", "Dat"] {
        let path = index.with_extension(ending);
        if !path.is_file() {
            continue;
        }
        let mut sectors = Vec::new();
        open_regular(&path, "the .dat file of the image")?
            .take(MAX_FLOPPY_FILE as u64)
            .read_to_end(&mut sectors)
            .map_err(|error| MediaError::file("the .dat file of the image cannot be read", &error))?;
        return Ok(Some(sectors));
    }
    Ok(None)
}

fn other(ending: &str) -> Option<MediaError> {
    let (_, what) = OTHER.iter().find(|(known, _)| *known == ending)?;
    let advice = if *what == ARCHIVE { "; unpack it first" } else { "" };
    Some(MediaError::new(Kind::Unsupported, format!("this is {what}, which cannot be used here{advice}")))
}

/// Finds out whether a file is a hard-disk image. `head` is its beginning, `size` the size of the whole file.
fn hard_form(head: &[u8], ending: &str, size: usize) -> Option<HardForm> {
    if head.starts_with(b"T98HDDIMAGE.") {
        return Some(HardForm::Nhd);
    }
    let cylinders = head.word(0).unwrap_or(0);
    if ending == "thd" && cylinders != 0 && size == 256 + cylinders * 8 * 33 * 256 {
        return Some(HardForm::Thd);
    }
    Anex86::read(head).filter(|head| !head.is_floppy()).map(|_| HardForm::Hdi)
}

/// Finds out which form a floppy image has. Marks inside the file count more than its name.
fn floppy_form(file: &[u8], ending: &str) -> Result<Form> {
    if Anex86::read(file).is_some() {
        return Ok(Form::Fdi);
    }
    if file.starts_with(b"T98FDDIMAGE.R") {
        return Ok(Form::Nfd);
    }
    if file.starts_with(b"VFD1.") {
        return Ok(Form::Vfdd);
    }
    if !forms::d88_disks(file).is_empty() {
        return Ok(Form::D88);
    }
    if forms::is_2hd_index(file) {
        return Ok(Form::TwoHd);
    }
    let plain = forms::plain_shape(file.len()).is_some();
    // Copies of plain images carry these names too.
    if matches!(ending, "dcp" | "dcu") && !plain {
        return Ok(Form::Dcp);
    }
    if matches!(ending, "fim" | "dip") && !plain {
        return Ok(Form::Fim);
    }
    if file.len() == forms::BASIC_SIZE {
        return Ok(Form::Hdb);
    }
    if plain && (PLAIN_ENDINGS.contains(&ending) || matches!(ending, "dcp" | "dcu" | "fim" | "dip") || has_fat(file)) {
        return Ok(Form::Plain);
    }
    if let Some(error) = other(ending) {
        return Err(error);
    }
    if file.starts_with(b"FDI2") {
        return Err(MediaError::new(Kind::Unsupported, "nobody here knows this kind of FDI image"));
    }
    Err(match ending {
        "d88" | "88d" | "d98" | "98d" | "d77" | "d68" => forms::d88_fault(file),
        "fdi" | "nfd" | "fdd" | "hdi" | "nhd" | "thd" | "hdb" => {
            MediaError::damaged(format!("this is no {} image, or it is cut short", ending.to_ascii_uppercase()))
        }
        _ if PLAIN_ENDINGS.contains(&ending) => MediaError::damaged("this disk image has an unusual length"),
        _ => MediaError::new(Kind::Unknown, "this is no disk image of a PC-98"),
    })
}

/// True when the plain sectors begin as DOS formats them: a jump, and a table that begins with the byte for the kind
/// of disk.
fn has_fat(file: &[u8]) -> bool {
    let jump = matches!(file.first(), Some(0xEB | 0xE9));
    let table = [512, 1024]
        .iter()
        .any(|at| file.part(*at, 3).is_some_and(|three| three[0] >= 0xF0 && three[1] == 0xFF && three[2] == 0xFF));
    jump && table
}
