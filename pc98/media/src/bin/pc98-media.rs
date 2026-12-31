// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! The library as a program, for tests and for people who want to look into an image.

use std::{
    ffi::{OsStr, OsString},
    fs::{self, File},
    io::{self, Read, Write},
    path::Path,
    process::ExitCode,
};

use pc98_contract::sha256;
use pc98_media::{
    Form, Image, Kind, MediaError, Result,
    fat::Volume,
    hard_disk::partitions,
    names::Table,
    patch, sjis,
    volume::{Folder, Options, State, build},
};

const HELP: &str = "\
pc98-media looks into disk images of the NEC PC-98 and makes new ones. It never changes a file that it reads, and
never replaces one that is already there.

  pc98-media info FILE...                      what each file is, with the sums of its sectors
  pc98-media list [--sums] FILE [DISK]         the files on a disk with a DOS file system
  pc98-media convert FILE NEW [DISK]           an image that every emulator reads: HDM or D88, HDI for hard disks
  pc98-media patch FILE PATCH NEW              applies an IPS or BPS patch
  pc98-media pack [--free MB] [--names TABLE] FOLDER NEW
                                               a hard disk (HDI) made from a folder
  pc98-media take-back [--names TABLE] OLD CHANGED FOLDER HISTORY
                                               brings what changed between two such disks back into the folder;
                                               deleted files are moved to HISTORY

DISK is the number of a disk in a file that holds several, from 1. TABLE is a file with the changed names; it is read
if it is there, and written.
";

/// The largest patch that is read.
const MAX_PATCH: u64 = 64 << 20;

/// Why the program ends early.
enum End {
    /// Wrong arguments.
    Usage(String),
    /// Something could not be done.
    Fault(MediaError),
    /// Nobody reads our output any more.
    Closed,
}

impl From<MediaError> for End {
    fn from(error: MediaError) -> Self {
        Self::Fault(error)
    }
}

impl From<io::Error> for End {
    fn from(_: io::Error) -> Self {
        Self::Closed
    }
}

fn file_fault(what: &str) -> impl Fn(io::Error) -> MediaError + '_ {
    move |error| MediaError::new(Kind::File, format!("{what}: {error}"))
}

/// Options with a value, and flags, from the front of the arguments.
struct Arguments {
    rest: Vec<OsString>,
}

impl Arguments {
    fn flag(&mut self, name: &str) -> bool {
        let at = self.rest.iter().position(|word| word == name);
        at.map(|at| self.rest.remove(at)).is_some()
    }

    fn option(&mut self, name: &str) -> std::result::Result<Option<OsString>, End> {
        let Some(at) = self.rest.iter().position(|word| word == name) else { return Ok(None) };
        self.rest.remove(at);
        if at == self.rest.len() {
            return Err(End::Usage(format!("{name} needs a value")));
        }
        Ok(Some(self.rest.remove(at)))
    }

    /// The remaining words, at least `least` and at most `most`.
    fn words(self, least: usize, most: usize) -> std::result::Result<Vec<OsString>, End> {
        if let Some(word) = self.rest.iter().find(|word| word.as_encoded_bytes().starts_with(b"--")) {
            return Err(End::Usage(format!("{} is not known here", word.display())));
        }
        if !(least..=most).contains(&self.rest.len()) {
            return Err(End::Usage("wrong number of arguments".into()));
        }
        Ok(self.rest)
    }
}

fn number(word: Option<&OsString>) -> std::result::Result<usize, End> {
    let Some(word) = word else { return Ok(0) };
    let number = word.to_str().and_then(|text| text.parse::<usize>().ok()).and_then(|number| number.checked_sub(1));
    number.ok_or_else(|| End::Usage("the number of a disk must be 1 or more".into()))
}

/// Writes a new file. An old one stays.
fn create(path: &OsStr, data: &[u8]) -> Result<()> {
    let fault = file_fault("the new file cannot be written");
    let mut file = File::options().write(true).create_new(true).open(path).map_err(&fault)?;
    let done = file.write_all(data).and_then(|()| file.sync_all());
    if done.is_err() {
        _ = fs::remove_file(path);
    }
    done.map_err(&fault)
}

fn read(path: &OsStr, limit: u64, what: &str) -> Result<Vec<u8>> {
    let fault = file_fault(what);
    if !fs::metadata(path).map_err(&fault)?.is_file() {
        return Err(MediaError::new(Kind::File, format!("{what}: it is no ordinary file")));
    }
    let mut data = Vec::new();
    File::open(path).map_err(&fault)?.take(limit + 1).read_to_end(&mut data).map_err(&fault)?;
    if data.len() as u64 > limit {
        return Err(MediaError::new(Kind::TooLarge, format!("{what}: it is too large")));
    }
    Ok(data)
}

fn info(files: &[OsString], out: &mut impl Write) -> std::result::Result<bool, End> {
    let mut good = true;
    for file in files {
        let image = match Image::open(Path::new(file)) {
            Ok(image) => image,
            Err(error) => {
                good = false;
                writeln!(out, "{}: {error}", file.display())?;
                continue;
            }
        };
        write!(out, "{}: {}", file.display(), image.form().name())?;
        if let Some(disk) = image.hard_disk() {
            let shape = disk.shape;
            writeln!(
                out,
                ", hard disk, {} cylinders, {} heads, {} sectors of {} bytes, {}",
                shape.cylinders,
                shape.heads,
                shape.sectors,
                shape.sector,
                image.sector_sum(0)?
            )?;
            for part in partitions(shape, image.hard_disk_sectors()) {
                let mark = |on, text| if on { text } else { "" };
                writeln!(
                    out,
                    "  part \"{}\" with {} KB{}{}",
                    part.name,
                    part.place.len() / 1024,
                    mark(part.active, ", on"),
                    mark(part.bootable, ", can be started"),
                )?;
            }
            continue;
        }
        writeln!(out, ", {} disk{}", image.disks(), if image.disks() == 1 { "" } else { "s" })?;
        for number in 0..image.disks() {
            let floppy = image.floppy(number)?;
            let flat = floppy.flat();
            writeln!(
                out,
                "  disk {} \"{}\"{}, {} tracks, {} sectors of {} bytes, {}",
                number + 1,
                sjis::decode(&floppy.label),
                if floppy.protect { ", write-protected" } else { "" },
                floppy.tracks.iter().filter(|track| !track.is_empty()).count(),
                flat.sectors,
                flat.sector,
                floppy.sector_sum()
            )?;
        }
    }
    Ok(good)
}

fn list(image: &Image, disk: usize, sums: bool, out: &mut impl Write) -> std::result::Result<(), End> {
    let flat;
    let volume = match image.hard_disk() {
        Some(hard) => Volume::on_hard_disk(hard.shape, image.hard_disk_sectors())?.0,
        None => {
            flat = image.floppy(disk)?.flat();
            Volume::on_floppy(&flat)?
        }
    };
    for entry in volume.entries()? {
        if entry.folder {
            writeln!(out, "{:>10}  {}/", "", entry.text())?;
        } else if sums {
            let sum = volume.read(&entry).map_or_else(|error| error.to_string(), |data| sha256::hex(&data));
            writeln!(out, "{:>10}  {sum}  {}", entry.size, entry.text())?;
        } else {
            writeln!(out, "{:>10}  {}", entry.size, entry.text())?;
        }
    }
    Ok(())
}

fn table(path: Option<&OsString>) -> Result<Table> {
    match path {
        Some(path) if Path::new(path).exists() => {
            Table::read(&read(path, MAX_PATCH, "the table of names cannot be read")?)
        }
        _ => Ok(Table::default()),
    }
}

fn write_table(path: Option<&OsString>, table: &Table) -> Result<()> {
    let Some(path) = path else { return Ok(()) };
    let mut unfinished = path.clone();
    unfinished.push(".part");
    create(&unfinished, table.write().as_bytes())?;
    fs::rename(&unfinished, path).map_err(file_fault("the table of names cannot be written"))
}

fn run(out: &mut impl Write) -> std::result::Result<bool, End> {
    let mut words = std::env::args_os().skip(1);
    let command = words.next().unwrap_or_default();
    let mut all = Arguments { rest: words.collect() };
    match command.to_str() {
        Some("info") => return info(&all.words(1, usize::MAX)?, out),
        Some("list") => {
            let sums = all.flag("--sums");
            let words = all.words(1, 2)?;
            let disk = number(words.get(1))?;
            list(&Image::open(Path::new(&words[0]))?, disk, sums, out)?;
        }
        Some("convert") => {
            let words = all.words(2, 3)?;
            let disk = number(words.get(2))?;
            let image = Image::open(Path::new(&words[0]))?;
            let (kind, data) = match image.form() {
                // An engine may read these, but not every emulator does.
                Form::Nfd | Form::Fdi => {
                    let floppy = image.floppy(disk)?;
                    floppy.to_hdm().map_or_else(|| ("d88", floppy.to_d88()), |plain| ("hdm", plain))
                }
                _ => {
                    let (kind, data) = image.for_engine(disk)?;
                    (pc98_contract::form::Word::word(kind), data.into_owned())
                }
            };
            create(&words[1], &data)?;
            writeln!(out, "{kind}")?;
        }
        Some("patch") => {
            let words = all.words(3, 3)?;
            let original = read(&words[0], 1 << 30, "the original cannot be read")?;
            let done = patch::apply(&original, &read(&words[1], MAX_PATCH, "the patch cannot be read")?)?;
            create(&words[2], &done.data)?;
            let checked =
                if done.checked { "" } else { "; an IPS patch cannot say whether this was the right original" };
            writeln!(out, "{}{checked}", if done.changed { "patched" } else { "nothing was different" })?;
        }
        Some("pack") => {
            let names = all.option("--names")?;
            let free = match all.option("--free")? {
                Some(text) => text
                    .to_str()
                    .and_then(|text| text.parse::<usize>().ok())
                    .filter(|free| *free <= 512)
                    .ok_or_else(|| End::Usage("--free needs a number of megabytes up to 512".into()))?,
                None => 4,
            };
            let words = all.words(2, 2)?;
            let options = Options { free: free << 20, ..Options::default() };
            let built = build(Path::new(&words[0]), &table(names.as_ref())?, &options)?;
            create(&words[1], &built.image)?;
            write_table(names.as_ref(), &built.state.table())?;
            for left in &built.left_out {
                writeln!(out, "left out: {}: {}", left.path.display(), left.reason)?;
            }
        }
        Some("take-back") => {
            let names = all.option("--names")?;
            let words = all.words(4, 4)?;
            let limit = 513 << 20;
            let old = read(&words[0], limit, "the old disk cannot be read")?;
            let mut state = State::of_image(&old, &table(names.as_ref())?)?;
            let changed = read(&words[1], limit, "the changed disk cannot be read")?;
            let folder = Folder { folder: Path::new(&words[2]), history: Path::new(&words[3]) };
            let outcome = folder.take(&mut state, &changed)?;
            write_table(names.as_ref(), &state.table())?;
            for path in &outcome.written {
                writeln!(out, "written: {}", path.display())?;
            }
            for path in &outcome.moved {
                writeln!(out, "moved to the history: {}", path.display())?;
            }
            for (path, error) in &outcome.faults {
                writeln!(out, "not saved: {}: {error}", path.display())?;
            }
            return Ok(outcome.faults.is_empty());
        }
        Some("help" | "--help" | "-h") => write!(out, "{HELP}")?,
        _ => return Err(End::Usage("a command is missing or not known".into())),
    }
    Ok(true)
}

fn main() -> ExitCode {
    let mut out = io::BufWriter::new(io::stdout().lock());
    let end = run(&mut out);
    _ = out.flush();
    match end {
        Ok(true) | Err(End::Closed) => ExitCode::SUCCESS,
        Ok(false) => ExitCode::from(1),
        Err(End::Fault(error)) => {
            eprintln!("pc98-media: {error}");
            ExitCode::from(1)
        }
        Err(End::Usage(what)) => {
            eprintln!("pc98-media: {what}. Try: pc98-media help");
            ExitCode::from(2)
        }
    }
}
