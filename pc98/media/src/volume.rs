// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! A hard disk made from a folder, and the way back for the files that a program changes.
//!
//! [`build`] makes an HDI image in memory. Nothing is written to the folder. While the machine runs, or at its end,
//! [`State::changes`] compares the image with what went in and says what is different. [`Folder::take`] carries that
//! out: each file is written under another name first and then renamed, and nothing is ever deleted. What a program
//! deletes is moved to a second folder, the history.
//!
//! The disk has the layout that NEC's FORMAT writes, so that every DOS for the PC-98 can read it. The numbers were
//! compared with real disks and with the measurements in Neetan (`disk/format.rs`, Nils Hasenbanck, BSD-3-Clause); no
//! code was taken. Its first sector is empty: the disk cannot be started, the built-in DOS runs instead.

use std::{
    collections::{BTreeMap, HashSet},
    ffi::OsString,
    fs::{self, File},
    io::{self, Read, Write},
    os::unix::{ffi::OsStrExt, fs::PermissionsExt},
    path::{Path, PathBuf},
    time::{SystemTime, UNIX_EPOCH},
};

use pc98_contract::sha256;

use crate::{
    bytes::{put_double, put_word},
    error::{Kind, MediaError, Result, in_words},
    fat::{self, FOLDER, MAX_DEPTH, MAX_ENTRIES, MAX_FAT12, MAX_FAT16, Volume},
    hard_disk::{HardDisk, HardForm, MAX_HARD_DISK, Shape, hdi_header},
    names::{self, DosName, Table},
    open::open_regular,
    sjis,
};

/// The beginning of the names that this project gives to files that are not finished.
const UNFINISHED: &str = ".axp98-";
/// Marks a file that has not been saved since the last backup, as DOS does for every new file.
const ARCHIVE: u8 = 0x20;
/// Two copies of the table of clusters, as always.
const FATS: usize = 2;
const NO_ROOM: &str = "the folder is larger than the 512 MB that fit on one disk";

/// How a disk is made.
#[derive(Debug, Clone)]
pub struct Options<'a> {
    /// Bytes that the program can use for new files, at least.
    pub free: usize,
    /// Seconds that local time is ahead of UTC. DOS knows only local time.
    pub utc_offset: i32,
    /// Files that are put on the disk but belong to us, for example `AUTOEXEC.BAT`. They are never written back.
    pub extras: &'a [Extra],
}

impl Default for Options<'_> {
    fn default() -> Self {
        Self { free: 4 << 20, utc_offset: 0, extras: &[] }
    }
}

/// A file that is only on the disk.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Extra {
    /// Its path in Shift-JIS with `/` between the names, for example `AUTOEXEC.BAT` or `AXP98/OFF.COM`.
    pub path: Vec<u8>,
    /// What is in it.
    pub data: Vec<u8>,
}

/// A disk made from a folder.
#[derive(Debug, Clone)]
pub struct Built {
    /// The HDI image.
    pub image: Vec<u8>,
    /// Its shape. Only the PC-9821 models can use a disk with sectors of 512 bytes.
    pub shape: Shape,
    /// What is on the disk, for finding changes.
    pub state: State,
    /// What is in the folder but not on the disk, and why.
    pub left_out: Vec<LeftOut>,
}

/// Something that could not go on the disk.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct LeftOut {
    /// Its path in the folder.
    pub path: PathBuf,
    /// One sentence.
    pub reason: String,
}

// ------------------------------------------------------------------------------------------------------- the folder

/// What a file on the new disk is made from.
enum Source {
    Folder(Vec<Node>),
    File(PathBuf, usize),
    Extra(Vec<u8>),
}

struct Node {
    name: DosName,
    /// Its path in the folder. Extras have none.
    host: Option<PathBuf>,
    /// Date and time as DOS writes them.
    time: (u16, u16),
    source: Source,
}

impl Node {
    fn is_folder(&self) -> bool {
        matches!(self.source, Source::Folder(_))
    }
}

struct Scan<'a> {
    folder: &'a Path,
    table: &'a Table,
    options: &'a Options<'a>,
    left_out: Vec<LeftOut>,
    entries: usize,
    bytes: usize,
}

impl Scan<'_> {
    fn leave_out(&mut self, path: PathBuf, reason: impl Into<String>) {
        self.left_out.push(LeftOut { path, reason: reason.into() });
    }

    fn folder(&mut self, inside: &Path, depth: usize) -> Result<Vec<Node>> {
        let unreadable = |error: &io::Error| MediaError::file("a folder cannot be read", error);
        let mut found = Vec::new();
        for entry in fs::read_dir(self.folder.join(inside)).map_err(|error| unreadable(&error))? {
            let entry = entry.map_err(|error| unreadable(&error))?;
            if entry.file_name().as_bytes().starts_with(UNFINISHED.as_bytes()) {
                continue;
            }
            self.entries += 1;
            if self.entries > MAX_ENTRIES {
                return Err(MediaError::new(Kind::TooLarge, "the folder has more than 20,000 files"));
            }
            let path = inside.join(entry.file_name());
            match entry.metadata() {
                Ok(about) if about.is_dir() && depth == MAX_DEPTH => {
                    self.leave_out(path, "too many folders inside each other");
                }
                Ok(about) if about.is_dir() || about.is_file() => found.push((entry.file_name(), about)),
                Ok(about) if about.is_symlink() => self.leave_out(path, "a link; only real files go on the disk"),
                Ok(_) => self.leave_out(path, "no ordinary file"),
                Err(error) => self.leave_out(path, format!("it cannot be read: {}", in_words(&error))),
            }
        }
        found.sort_by(|one, two| one.0.cmp(&two.0));
        let host: Vec<OsString> = found.iter().map(|(name, _)| name.clone()).collect();
        let remembered = |name: &std::ffi::OsStr| self.table.dos_name(&inside.join(name)).map(<[u8]>::to_vec);
        let dos = names::assign(&host, remembered, &HashSet::new());
        let mut nodes = Vec::with_capacity(found.len());
        for ((name, about), dos) in found.into_iter().zip(dos) {
            let path = inside.join(name);
            let time = dos_time(about.modified().unwrap_or(UNIX_EPOCH), self.options.utc_offset);
            let source = if about.is_dir() {
                match self.folder(&path, depth + 1) {
                    Ok(nodes) => Source::Folder(nodes),
                    Err(error) if error.kind == Kind::File => {
                        self.leave_out(path, error.reason);
                        continue;
                    }
                    Err(error) => return Err(error),
                }
            } else {
                let full = self.folder.join(&path);
                if let Err(error) = open_regular(&full, "this file") {
                    self.leave_out(path, error.reason);
                    continue;
                }
                let size = usize::try_from(about.len()).unwrap_or(usize::MAX);
                self.bytes = self.bytes.saturating_add(size);
                if self.bytes > MAX_HARD_DISK {
                    return Err(MediaError::new(Kind::TooLarge, NO_ROOM));
                }
                Source::File(full, size)
            };
            nodes.push(Node { name: dos, host: Some(path), time, source });
        }
        Ok(nodes)
    }

    /// Puts an extra file into the tree. It is stronger than a file of the folder with the same name.
    fn add(&mut self, mut nodes: &mut Vec<Node>, extra: &Extra) -> Result<()> {
        let time = dos_time(SystemTime::now(), self.options.utc_offset);
        let mut parts = extra.path.split(|byte| *byte == b'/').peekable();
        while let Some(part) = parts.next() {
            if !names::is_dos_name(part) {
                return Err(MediaError::new(Kind::Unsupported, "a file of our own has a name that DOS does not allow"));
            }
            let last = parts.peek().is_none();
            let mut at = nodes.iter().position(|node| node.name == part);
            if let Some(index) = at
                && (last || !nodes[index].is_folder())
            {
                if let Some(path) = nodes.remove(index).host {
                    self.leave_out(path, "a file that the start needs has the same name");
                }
                at = None;
            }
            let index = at.unwrap_or(nodes.len());
            if at.is_none() {
                let source = if last { Source::Extra(extra.data.clone()) } else { Source::Folder(Vec::new()) };
                nodes.push(Node { name: part.to_vec(), host: None, time, source });
            }
            match &mut nodes[index].source {
                Source::Folder(inside) => nodes = inside,
                _ => break,
            }
        }
        Ok(())
    }
}

/// Date and time for a directory: two seconds are the smallest step, and the years go from 1980 to 2107.
fn dos_time(time: SystemTime, utc_offset: i32) -> (u16, u16) {
    let seconds = match time.duration_since(UNIX_EPOCH) {
        Ok(after) => i64::try_from(after.as_secs()).unwrap_or(i64::MAX / 2),
        Err(before) => -i64::try_from(before.duration().as_secs()).unwrap_or(i64::MAX / 2),
    };
    let seconds = seconds + i64::from(utc_offset);
    let (days, rest) = (seconds.div_euclid(86_400), seconds.rem_euclid(86_400));
    // The year begins in March here, so that the day that is sometimes missing is the last one. 400 years have
    // 146,097 days. (Howard Hinnant describes this way of counting in "chrono-Compatible Low-Level Date Algorithms".)
    let shifted = days + 719_468;
    let (era, day) = (shifted.div_euclid(146_097), shifted.rem_euclid(146_097));
    let year = (day - day / 1460 + day / 36_524 - day / 146_096) / 365;
    let day = day - (365 * year + year / 4 - year / 100);
    let month = (5 * day + 2) / 153;
    let day = day - (153 * month + 2) / 5 + 1;
    let month = if month < 10 { month + 3 } else { month - 9 };
    let year = era * 400 + year + i64::from(month <= 2);
    match year {
        ..1980 => (1 << 5 | 1, 0),
        2108.. => (127 << 9 | 12 << 5 | 31, 23 << 11 | 59 << 5 | 29),
        _ => (
            ((year - 1980) << 9 | month << 5 | day) as u16,
            ((rest / 3600) << 11 | (rest / 60 % 60) << 5 | (rest % 60 / 2)) as u16,
        ),
    }
}

// --------------------------------------------------------------------------------------------------------- the disk

/// The file system on the new disk. A cylinder at the front holds the table of parts, and the last one stays empty,
/// as NEC's FORMAT leaves them.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct Plan {
    shape: Shape,
    /// Bytes in a logical sector, which may be several real ones.
    sector: usize,
    /// Bytes in a cluster.
    cluster: usize,
    reserved: usize,
    root_entries: usize,
    /// Logical sectors of one table of clusters.
    fat: usize,
    /// Logical sectors of the file system.
    sectors: usize,
    clusters: usize,
    wide: bool,
}

/// Entries of the first folder by the size of the disk, in steps of about 5 MB.
const ROOT_ENTRIES: [usize; 7] = [512, 768, 1024, 1280, 1536, 1792, 2560];

impl Plan {
    fn new(shape: Shape, root_entries: usize) -> Option<Self> {
        let bytes = (shape.cylinders - 2) * shape.cylinder();
        let unit = if shape.sector == 256 { 1_013_760 } else { 1 << 20 };
        let units = bytes / unit;
        let step = ROOT_ENTRIES.get(units.saturating_sub(1) / 5).copied().unwrap_or(3072);
        let wide = shape.sector != 256;
        let (sector, clusters) = match (wide, units) {
            (false, _) => (1024, &[2048, 4096, 8192, 16384, 32768][..]),
            (true, ..=64) => (1024, &[2048][..]),
            (true, ..=128) => (2048, &[4096][..]),
            (true, ..=255) => (512, &[4096][..]),
            (true, _) => (512, &[8192][..]),
        };
        // A large folder needs more entries. The number fills whole sectors and stays below 65,536.
        let root_entries = root_entries.max(step).next_multiple_of(sector / 32);
        let limit = if wide { MAX_FAT16 } else { MAX_FAT12 };
        clusters
            .iter()
            .filter_map(|cluster| Self::with_cluster(shape, sector, *cluster, root_entries, bytes / sector, wide))
            .find(|plan| plan.clusters <= limit)
    }

    fn with_cluster(
        shape: Shape,
        sector: usize,
        cluster: usize,
        root_entries: usize,
        sectors: usize,
        wide: bool,
    ) -> Option<Self> {
        let reserved = 1024usize.div_ceil(sector);
        let mut fat = 1;
        // The table must be large enough for the clusters that it leaves room for.
        loop {
            let system = reserved + FATS * fat + root_entries * 32 / sector;
            let clusters = sectors.checked_sub(system)? * sector / cluster;
            let entries = clusters + 2;
            let needed = (if wide { entries * 2 } else { (entries * 3).div_ceil(2) }).div_ceil(sector);
            if needed <= fat {
                return Some(Self { shape, sector, cluster, reserved, root_entries, fat, sectors, clusters, wide });
            }
            fat = needed;
        }
    }

    fn start(&self) -> usize {
        self.shape.cylinder()
    }

    fn root(&self) -> usize {
        self.start() + (self.reserved + FATS * self.fat) * self.sector
    }

    fn data(&self) -> usize {
        self.root() + self.root_entries * 32
    }

    /// Clusters that the tree needs. Every folder except the first is a file of its own.
    fn needed(&self, nodes: &[Node]) -> usize {
        nodes
            .iter()
            .map(|node| match &node.source {
                Source::Folder(inside) => self.folder_clusters(inside) + self.needed(inside),
                Source::File(_, size) => size.div_ceil(self.cluster),
                Source::Extra(data) => data.len().div_ceil(self.cluster),
            })
            .sum()
    }

    fn folder_clusters(&self, inside: &[Node]) -> usize {
        ((inside.len() + 2) * 32).div_ceil(self.cluster)
    }

    /// The smallest disk for the tree. Up to 40 MB it is one of the seven that every model knows.
    fn choose(nodes: &[Node], free: usize) -> Result<Self> {
        // Room for new files in the first folder too.
        let root = nodes.len() + 64;
        let fits = |plan: &Self| {
            let used = plan.needed(nodes) * plan.cluster;
            used + free <= plan.clusters * plan.cluster
        };
        let large = |cylinders| Shape { sector: 512, sectors: 17, heads: 8, cylinders };
        let most = MAX_HARD_DISK / large(1).size();
        let mut cylinders = 640;
        let growing = std::iter::from_fn(|| {
            let now = cylinders.min(most);
            cylinders += cylinders / 16;
            Some(large(now))
        });
        // From 640 to the largest in steps of one sixteenth.
        Shape::STANDARD
            .into_iter()
            .chain(growing.take(48))
            .filter_map(|shape| Self::new(shape, root))
            .find(fits)
            .ok_or_else(|| MediaError::new(Kind::TooLarge, NO_ROOM))
    }

    /// Writes the table of parts, the boot record and the two marks at the beginning of each table of clusters.
    fn format(&self, disk: &mut [u8]) {
        let Shape { sector, sectors, heads, cylinders } = self.shape;
        let entry = &mut disk[sector..sector + 32];
        // A part for DOS that is not started from, switched on; then the kind of its file system.
        entry[0] = 0x21;
        entry[1] = match (self.wide, self.sectors > 0xFFFF) {
            (false, _) => 0x81,
            (true, false) => 0x91,
            (true, true) => 0xA1,
        };
        put_word(entry, 6, 1);
        put_word(entry, 10, 1);
        put_word(entry, 14, (cylinders - 2) as u16);
        entry[16..32].copy_from_slice(b"axp98           ");

        let volume = &mut disk[self.start()..];
        // Nobody starts this disk. If somebody does it nevertheless, the code goes back to the BIOS at once.
        volume[..11].copy_from_slice(b"\xEB\x3C\x90axp98   ");
        put_word(volume, 11, self.sector as u16);
        volume[13] = (self.cluster / self.sector) as u8;
        put_word(volume, 14, self.reserved as u16);
        volume[16] = FATS as u8;
        put_word(volume, 17, self.root_entries as u16);
        match u16::try_from(self.sectors) {
            Ok(sectors) => put_word(volume, 19, sectors),
            Err(_) => put_double(volume, 32, self.sectors as u32),
        }
        volume[21] = 0xF8;
        put_word(volume, 22, self.fat as u16);
        put_word(volume, 24, sectors as u16);
        put_word(volume, 26, heads as u16);
        put_double(volume, 28, (sectors * heads) as u32);
        volume[36] = 0x80;
        volume[38] = 0x29;
        volume[43..54].copy_from_slice(b"NO NAME    ");
        volume[54..62].copy_from_slice(if self.wide { b"FAT16   " } else { b"FAT12   " });
        volume[62] = 0xCB;
        volume[510..512].copy_from_slice(&[0x55, 0xAA]);
        for copy in 0..FATS {
            let table = (self.reserved + copy * self.fat) * self.sector;
            volume[table..table + 4].copy_from_slice(&[0xFE, 0xFF, 0xFF, if self.wide { 0xFF } else { 0 }]);
        }
    }
}

/// Fills a formatted disk.
struct Fill<'a> {
    plan: Plan,
    disk: &'a mut [u8],
    /// The next free cluster.
    next: usize,
    state: State,
}

impl Fill<'_> {
    /// Takes clusters one after the other and links them. Returns the first one and its place on the disk.
    fn take(&mut self, count: usize) -> Result<(usize, usize)> {
        let first = self.next;
        if count == 0 {
            return Ok((0, 0));
        }
        if first + count > self.plan.clusters + 2 {
            return Err(MediaError::new(Kind::TooLarge, NO_ROOM));
        }
        self.next += count;
        for cluster in first..self.next {
            let end = cluster + 1 == self.next;
            self.link(cluster, if end { 0xFFFF } else { cluster + 1 });
        }
        Ok((first, self.plan.data() + (first - 2) * self.plan.cluster))
    }

    fn link(&mut self, cluster: usize, to: usize) {
        for copy in 0..FATS {
            let table = self.plan.start() + (self.plan.reserved + copy * self.plan.fat) * self.plan.sector;
            if self.plan.wide {
                put_word(self.disk, table + cluster * 2, to as u16);
                continue;
            }
            let at = table + cluster * 3 / 2;
            let (low, high) = ((to & 0xFF) as u8, (to >> 8 & 0xF) as u8);
            if cluster.is_multiple_of(2) {
                self.disk[at] = low;
                self.disk[at + 1] = self.disk[at + 1] & 0xF0 | high;
            } else {
                self.disk[at] = self.disk[at] & 0x0F | low << 4;
                self.disk[at + 1] = high << 4 | low >> 4;
            }
        }
    }

    fn entry(&mut self, at: usize, name: &[u8; 11], mark: u8, time: (u16, u16), first: usize, size: usize) {
        let entry = &mut self.disk[at..at + 32];
        entry[..11].copy_from_slice(name);
        entry[11] = mark;
        put_word(entry, 22, time.1);
        put_word(entry, 24, time.0);
        put_word(entry, 26, first as u16);
        put_double(entry, 28, size as u32);
    }

    /// Writes a folder whose table begins at `table`. `path` is its path in DOS.
    fn folder(&mut self, mut table: usize, path: &[u8], own: usize, nodes: Vec<Node>) -> Result<()> {
        for node in nodes {
            let mut full = path.to_vec();
            if !path.is_empty() {
                full.push(b'/');
            }
            full.extend_from_slice(&node.name);
            let name = names::to_entry(&node.name);
            match node.source {
                Source::Folder(inside) => {
                    let (first, place) = self.take(self.plan.folder_clusters(&inside))?;
                    self.entry(table, &name, FOLDER, node.time, first, 0);
                    self.entry(place, b".          ", FOLDER, node.time, first, 0);
                    self.entry(place + 32, b"..         ", FOLDER, node.time, own, 0);
                    match node.host {
                        Some(host) => _ = self.state.folders.insert(full.clone(), host),
                        None => _ = self.state.ours.insert(full.clone()),
                    }
                    self.folder(place + 64, &full, first, inside)?;
                }
                Source::File(from, size) => {
                    let (first, place) = self.take(size.div_ceil(self.plan.cluster))?;
                    self.entry(table, &name, ARCHIVE, node.time, first, size);
                    let changed = || MediaError::new(Kind::File, "a file changed while the disk was made; try again");
                    let mut file = open_regular(&from, "a file of the folder")?;
                    let target = &mut self.disk[place..place + size];
                    file.read_exact(target).map_err(|error| match error.kind() {
                        io::ErrorKind::UnexpectedEof => changed(),
                        _ => MediaError::file("a file of the folder cannot be read", &error),
                    })?;
                    if file.read(&mut [0]).is_ok_and(|more| more > 0) {
                        return Err(changed());
                    }
                    let known = Known { host: node.host.unwrap_or_default(), size, sum: sha256::hex(target) };
                    self.state.files.insert(full, known);
                }
                Source::Extra(data) => {
                    let (first, place) = self.take(data.len().div_ceil(self.plan.cluster))?;
                    self.entry(table, &name, ARCHIVE, node.time, first, data.len());
                    self.disk[place..place + data.len()].copy_from_slice(&data);
                    self.state.ours.insert(full);
                }
            }
            table += 32;
        }
        Ok(())
    }
}

/// Makes a hard disk from a folder. `table` holds the changed names of the last time.
///
/// The folder is only read. Links, devices and files that cannot be read are left out and named in the answer.
pub fn build(folder: &Path, table: &Table, options: &Options<'_>) -> Result<Built> {
    let mut scan = Scan { folder, table, options, left_out: Vec::new(), entries: 0, bytes: 0 };
    let mut nodes = scan.folder(Path::new(""), 0)?;
    for extra in options.extras {
        scan.add(&mut nodes, extra)?;
    }
    let left_out = scan.left_out;
    let plan = Plan::choose(&nodes, options.free)?;
    let mut image = hdi_header(plan.shape);
    let header = image.len();
    image.resize(header + plan.shape.size(), 0);
    let disk = &mut image[header..];
    plan.format(disk);
    let mut fill = Fill { plan, disk, next: 2, state: State::default() };
    fill.folder(plan.root(), b"", 0, nodes)?;
    let state = fill.state;
    Ok(Built { image, shape: plan.shape, state, left_out })
}

// -------------------------------------------------------------------------------------------------------- the changes

/// A file as it was when we last saw it on both sides.
#[derive(Debug, Clone, PartialEq, Eq)]
struct Known {
    host: PathBuf,
    size: usize,
    sum: String,
}

/// What the folder and the disk have in common. Paths in DOS are the keys.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct State {
    files: BTreeMap<Vec<u8>, Known>,
    folders: BTreeMap<Vec<u8>, PathBuf>,
    /// Files and folders that belong to us.
    ours: HashSet<Vec<u8>>,
    /// The names of files that the program deleted. If it makes such a file again, it gets the same name.
    former: BTreeMap<Vec<u8>, PathBuf>,
}

/// One difference. Paths are inside the folder.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Change {
    /// The file or folder on the computer.
    pub path: PathBuf,
    /// What happened to it.
    pub what: What,
    dos: Vec<u8>,
}

/// What a program did.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum What {
    /// It deleted a file.
    FileGone,
    /// It deleted a folder.
    FolderGone,
    /// It made a folder.
    NewFolder,
    /// It made or changed a file.
    Written {
        /// The whole contents.
        data: Vec<u8>,
        /// SHA-256 of what was in it before. `None` for a new file.
        before: Option<String>,
        /// SHA-256 of `data`.
        sum: String,
    },
}

/// The part of a path before the last name, and that name.
fn above(path: &[u8]) -> (&[u8], &[u8]) {
    match path.iter().rposition(|byte| *byte == b'/') {
        Some(slash) => (&path[..slash], &path[slash + 1..]),
        None => (b"", path),
    }
}

impl State {
    /// Reads what is on a disk that [`build`] made earlier, for a program that kept only the image.
    ///
    /// `table` must be the [`table`](Self::table) of the state from that time. Nothing here can tell that it is another
    /// one: then `readme.txt` in the folder is not found for README.TXT on the disk, [`Folder::take`] writes a second
    /// file beside it, and a file that the program deleted stays.
    pub fn of_image(image: &[u8], table: &Table) -> Result<Self> {
        let by_name: BTreeMap<(&Path, &[u8]), &Path> =
            table.iter().map(|(path, name)| ((path.parent().unwrap_or(Path::new("")), name), path)).collect();
        let mut state = Self::default();
        read_image(image, |entry, data| {
            let (parent, name) = above(&entry.path);
            let parent = state.host_folder(parent)?;
            let host = match by_name.get(&(parent.as_path(), name)) {
                Some(host) => host.to_path_buf(),
                None => parent.join(names::host_name(name)),
            };
            if entry.folder {
                state.folders.insert(entry.path, host);
            } else {
                state.files.insert(entry.path, Known { host, size: data.len(), sum: sha256::hex(&data) });
            }
            Ok(())
        })?;
        Ok(state)
    }

    /// The table of changed names, to be kept for the next time. It has every name that cannot be told from the other
    /// one, in either direction.
    pub fn table(&self) -> Table {
        let files = self.files.iter().map(|(dos, known)| (dos, &known.host));
        let changed = self.folders.iter().chain(files).filter_map(|(dos, host)| {
            let ((_, name), own) = (above(dos), host.file_name()?);
            let clear = names::host_name(name) == own && names::dos_name(own) == name;
            (!clear && names::is_entry_name(name)).then(|| (host.clone(), name.to_vec()))
        });
        Table(changed.collect())
    }

    /// The path on the computer of a file or folder in DOS.
    pub fn host(&self, dos: &[u8]) -> Option<&Path> {
        let file = self.files.get(dos).map(|known| known.host.as_path());
        file.or_else(|| self.folders.get(dos).map(PathBuf::as_path))
    }

    /// The path in DOS, in Shift-JIS with `/` between the names, of a file or folder on the computer.
    pub fn dos(&self, host: &Path) -> Option<&[u8]> {
        let file = self.files.iter().find(|(_, known)| known.host == host).map(|(dos, _)| dos);
        file.or_else(|| self.folders.iter().find(|(_, path)| *path == host).map(|(dos, _)| dos)).map(Vec::as_slice)
    }

    fn host_folder(&self, dos: &[u8]) -> Result<PathBuf> {
        match dos {
            b"" => Ok(PathBuf::new()),
            _ => self.folders.get(dos).cloned().ok_or_else(|| MediaError::damaged("a folder on this disk is damaged")),
        }
    }

    /// Compares the disk with what is known. `image` is the HDI image as the machine left it.
    ///
    /// The answer has every file that is new or different with its contents. It is in an order that can be carried
    /// out: what is gone, then new folders, then files.
    ///
    /// # Errors
    ///
    /// When the file system contradicts itself. That is so for a moment while a program writes. Nothing has happened
    /// then, and the caller asks again later.
    pub fn changes(&self, image: &[u8]) -> Result<Vec<Change>> {
        // What is on the disk now. The folders are kept with their paths on the computer.
        let mut now = Self::default();
        let mut seen: HashSet<Vec<u8>> = HashSet::new();
        let mut taken: HashSet<PathBuf> =
            self.files.values().map(|known| &known.host).chain(self.folders.values()).cloned().collect();
        let (mut folders, mut files) = (Vec::new(), Vec::new());
        read_image(image, |entry, data| {
            let dos = entry.path;
            let (parent, name) = above(&dos);
            let parent = now.host_folder(parent)?;
            if !seen.insert(dos.clone()) {
                return Err(MediaError::damaged(format!("this disk has \"{}\" twice", sjis::decode(&dos))));
            }
            if self.ours.contains(&dos) {
                // A program can put a file of its own into a folder of ours.
                if entry.folder {
                    let path = parent.join(names::host_name(name));
                    now.folders.insert(dos, path);
                }
                return Ok(());
            }
            let known = if entry.folder { self.folders.get(&dos) } else { self.files.get(&dos).map(|file| &file.host) };
            let path = match known {
                Some(path) => path.clone(),
                None => {
                    let former = self.former.get(&dos).filter(|path| path.parent() == Some(&parent));
                    let gone = |path: &Path| self.host(&dos) == Some(path);
                    let wanted = former.cloned().unwrap_or_else(|| parent.join(names::host_name(name)));
                    free_name(wanted, |path| !taken.contains(path) || gone(path))
                }
            };
            taken.insert(path.clone());
            if entry.folder {
                if known.is_none() {
                    folders.push(Change { path: path.clone(), what: What::NewFolder, dos: dos.clone() });
                }
                now.folders.insert(dos, path);
                return Ok(());
            }
            let before = self.files.get(&dos);
            let sum = sha256::hex(&data);
            if before.is_none_or(|before| before.size != data.len() || before.sum != sum) {
                let before = before.map(|before| before.sum.clone());
                files.push(Change { path, what: What::Written { data, before, sum }, dos: dos.clone() });
            }
            now.files.insert(dos, Known { host: PathBuf::new(), size: 0, sum: String::new() });
            Ok(())
        })?;
        let gone = |path: &Path, what, dos: &Vec<u8>| Change { path: path.to_owned(), what, dos: dos.clone() };
        let mut changes: Vec<Change> = self
            .files
            .iter()
            .filter(|(dos, _)| !now.files.contains_key(*dos))
            .map(|(dos, known)| gone(&known.host, What::FileGone, dos))
            .collect();
        // What is inside goes first.
        changes.extend(
            self.folders
                .iter()
                .rev()
                .filter(|(dos, _)| !now.folders.contains_key(*dos))
                .map(|(dos, host)| gone(host, What::FolderGone, dos)),
        );
        changes.extend(folders);
        changes.extend(files);
        Ok(changes)
    }

    /// Notes that a change was carried out. Until then it is found again each time.
    pub fn done(&mut self, change: &Change) {
        let dos = change.dos.clone();
        match &change.what {
            What::FileGone => {
                self.files.remove(&dos);
                self.former.insert(dos, change.path.clone());
            }
            What::FolderGone => {
                self.folders.remove(&dos);
                self.former.insert(dos, change.path.clone());
            }
            What::NewFolder => _ = self.folders.insert(dos, change.path.clone()),
            What::Written { data, sum, .. } => {
                self.files.insert(dos, Known { host: change.path.clone(), size: data.len(), sum: sum.clone() });
            }
        }
    }
}

/// The path, or the same with a number: `NAME (2).EXT`.
fn free_name(wanted: PathBuf, is_free: impl Fn(&Path) -> bool) -> PathBuf {
    if is_free(&wanted) {
        return wanted;
    }
    let base = wanted.file_stem().unwrap_or_default().to_owned();
    let mut number = 2usize;
    loop {
        let mut name = base.clone();
        name.push(format!(" ({number})"));
        if let Some(ending) = wanted.extension() {
            name.push(".");
            name.push(ending);
        }
        let path = wanted.with_file_name(name);
        if is_free(&path) {
            return path;
        }
        number += 1;
    }
}

fn read_image(image: &[u8], each: impl FnMut(fat::Entry, Vec<u8>) -> Result<()>) -> Result<()> {
    let disk = HardDisk::read(HardForm::Hdi, image)?;
    let (volume, _) = Volume::on_hard_disk(disk.shape, disk.sectors(image))?;
    volume.read_all(each)
}

// ------------------------------------------------------------------------------------------------- carrying them out

/// Carries out changes in a folder.
#[derive(Debug, Clone, Copy)]
pub struct Folder<'a> {
    /// The folder that the disk was made from.
    pub folder: &'a Path,
    /// Where deleted files go, with their path. It must be on the same file system. A number is added to a name that
    /// is already there.
    pub history: &'a Path,
}

/// What was done.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct Outcome {
    /// Files that were written.
    pub written: Vec<PathBuf>,
    /// Files that were moved to the history: deleted ones, and those that somebody else had changed meanwhile.
    pub moved: Vec<PathBuf>,
    /// What did not work. It is tried again the next time.
    pub faults: Vec<(PathBuf, MediaError)>,
}

impl Folder<'_> {
    /// Carries out the changes of a disk and notes each of them in `state`.
    pub fn take(&self, state: &mut State, image: &[u8]) -> Result<Outcome> {
        let mut outcome = Outcome::default();
        for change in state.changes(image)? {
            match self.carry_out(&change, &mut outcome) {
                Ok(()) => state.done(&change),
                Err(error) => {
                    outcome.faults.push((change.path, MediaError::file("this could not be saved", &error)));
                }
            }
        }
        Ok(outcome)
    }

    fn carry_out(&self, change: &Change, outcome: &mut Outcome) -> io::Result<()> {
        let gone = matches!(change.what, What::FileGone | What::FolderGone);
        match self.check_folders(&change.path, !gone) {
            Err(error) if gone && error.kind() == io::ErrorKind::NotFound => return Ok(()),
            done => done?,
        }
        let path = self.folder.join(&change.path);
        match &change.what {
            What::FileGone => match fs::symlink_metadata(&path) {
                Ok(about) if about.is_file() => self.keep(&change.path, outcome),
                // The user was faster, or something else has this name now.
                _ => Ok(()),
            },
            What::FolderGone => match fs::remove_dir(&path) {
                // Something is in it that was never on the disk.
                Err(error) if error.kind() == io::ErrorKind::DirectoryNotEmpty => Ok(()),
                Err(error) if matches!(error.kind(), io::ErrorKind::NotFound | io::ErrorKind::NotADirectory) => Ok(()),
                done => done,
            },
            What::NewFolder => {
                match fs::symlink_metadata(&path) {
                    Ok(about) if about.is_dir() => return Ok(()),
                    Ok(_) => self.keep(&change.path, outcome)?,
                    Err(_) => {}
                }
                fs::create_dir(&path)
            }
            What::Written { data, before, .. } => self.write(&change.path, data, before.as_deref(), outcome),
        }
    }

    /// Every folder on the way must be a real one. A link could lead anywhere. `make` makes the ones that are missing.
    fn check_folders(&self, path: &Path, make: bool) -> io::Result<()> {
        let mut folder = self.folder.to_owned();
        for part in path.parent().into_iter().flatten() {
            folder.push(part);
            match fs::symlink_metadata(&folder) {
                Ok(about) if about.is_dir() => {}
                Ok(_) => return Err(io::Error::other("a folder on the way is a link or a file")),
                Err(error) if error.kind() == io::ErrorKind::NotFound && make => fs::create_dir(&folder)?,
                Err(error) => return Err(error),
            }
        }
        Ok(())
    }

    /// Moves something to the history.
    fn keep(&self, path: &Path, outcome: &mut Outcome) -> io::Result<()> {
        let wanted = self.history.join(path);
        fs::create_dir_all(wanted.parent().unwrap_or(self.history))?;
        let target = free_name(wanted, |path| fs::symlink_metadata(path).is_err());
        fs::rename(self.folder.join(path), target)?;
        outcome.moved.push(path.to_owned());
        Ok(())
    }

    fn write(&self, inside: &Path, data: &[u8], before: Option<&str>, outcome: &mut Outcome) -> io::Result<()> {
        let path = self.folder.join(inside);
        let there = fs::symlink_metadata(&path).ok();
        let mut replace = false;
        let mut rights = None;
        if let Some(there) = &there
            && there.is_file()
        {
            let now = fs::read(&path)?;
            if now == data {
                return Ok(());
            }
            // Replaced only when it is what we know, and when something comes in its place.
            replace = before == Some(&*sha256::hex(&now)) && !data.is_empty();
            rights = Some(fs::Permissions::from_mode(there.permissions().mode() & 0o777));
        }
        let folder = path.parent().unwrap_or(self.folder);
        let name = format!("{UNFINISHED}{}-{}.part", std::process::id(), outcome.written.len());
        let unfinished = folder.join(name);
        _ = fs::remove_file(&unfinished);
        let written = (|| {
            let mut file = File::options().write(true).create_new(true).open(&unfinished)?;
            file.write_all(data)?;
            if let Some(rights) = rights {
                file.set_permissions(rights)?;
            }
            file.sync_all()?;
            if there.is_some() && !replace {
                self.keep(inside, outcome)?;
            }
            fs::rename(&unfinished, &path)?;
            File::open(folder)?.sync_all()
        })();
        if written.is_err() {
            _ = fs::remove_file(&unfinished);
        }
        written?;
        outcome.written.push(inside.to_owned());
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use std::time::Duration;

    use super::*;

    #[test]
    fn times() {
        let at = |seconds| UNIX_EPOCH + Duration::from_secs(seconds);
        let date = |year: u16, month: u16, day: u16| (year - 1980) << 9 | month << 5 | day;
        assert_eq!(dos_time(at(0), 0), (date(1980, 1, 1), 0));
        assert_eq!(dos_time(at(951_827_696), 0), (date(2000, 2, 29), 12 << 11 | 34 << 5 | 28));
        assert_eq!(dos_time(at(951_827_696), 12 * 3600), (date(2000, 3, 1), 34 << 5 | 28));
        assert_eq!(dos_time(at(315_532_799), 0), (date(1980, 1, 1), 0));
        assert_eq!(dos_time(at(1_798_675_199), 0), (date(2026, 12, 30), 23 << 11 | 59 << 5 | 29));
        assert_eq!(dos_time(at(1 << 40), 0).0, date(2107, 12, 31));
        assert_eq!(dos_time(UNIX_EPOCH - Duration::from_secs(1 << 40), -9 * 3600), (date(1980, 1, 1), 0));
    }

    /// The numbers that NEC's FORMAT writes, as they were found on real disks of these sizes.
    #[test]
    fn the_layout_of_nec() {
        let plan = |shape| Plan::new(shape, 0).unwrap();
        let sizes = Shape::STANDARD.map(|shape| (plan(shape).cluster / 1024, plan(shape).root_entries));
        assert_eq!(sizes, [(2, 512), (4, 768), (4, 1024), (8, 1280), (8, 1280), (8, 1792), (16, 3072)]);
        for shape in Shape::STANDARD {
            let plan = plan(shape);
            assert!(!plan.wide && plan.clusters <= MAX_FAT12);
            assert!(plan.start() + plan.sectors * plan.sector <= shape.size());
        }
        let large = |cylinders| plan(Shape { sector: 512, sectors: 17, heads: 8, cylinders });
        for (cylinders, sector, cluster) in
            [(640, 1024, 2048), (963, 1024, 2048), (1500, 2048, 4096), (3000, 512, 4096), (7700, 512, 8192)]
        {
            let plan = large(cylinders);
            assert_eq!((plan.sector, plan.cluster), (sector, cluster), "{cylinders}");
            assert!(plan.wide && plan.clusters > MAX_FAT12 && plan.clusters <= MAX_FAT16);
            assert!(plan.fat * plan.sector >= (plan.clusters + 2) * 2);
        }
    }

    #[test]
    fn numbers_for_names_that_are_taken() {
        let taken = ["a/X.TXT", "a/X (2).TXT", "Y"].map(PathBuf::from);
        let free = |path: &str| free_name(path.into(), |path| !taken.contains(&path.to_owned()));
        assert_eq!(free("a/X.TXT"), Path::new("a/X (3).TXT"));
        assert_eq!(free("Y"), Path::new("Y (2)"));
        assert_eq!(free("X.TXT"), Path::new("X.TXT"));
    }
}
