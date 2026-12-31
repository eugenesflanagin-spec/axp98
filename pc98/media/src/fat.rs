// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Reading the file system of DOS, FAT12 and FAT16, on floppies and hard disks.
//!
//! A damaged or hostile disk can have folders that contain each other, files that share their clusters, or sizes
//! that are not true. Every cluster is therefore used once at most, and the number of names is limited.

use std::ops::Range;

use crate::{
    bytes::Bytes,
    error::{Kind, MediaError, Result},
    floppy::Flat,
    hard_disk::{self, Shape},
    names, sjis,
};

/// Files and folders on one disk.
pub const MAX_ENTRIES: usize = 20_000;
/// Folders inside each other. DOS itself ends at 32, because a path has 66 characters at most.
pub const MAX_DEPTH: usize = 40;

/// Marks of a directory entry.
pub(crate) const FOLDER: u8 = 0x10;
const LABEL: u8 = 0x08;
/// The first cluster number of a file has this value at least.
const FIRST: usize = 2;
/// More clusters than this need FAT16.
pub(crate) const MAX_FAT12: usize = 4084;
pub(crate) const MAX_FAT16: usize = 65524;

/// An open file system.
#[derive(Debug, Clone)]
pub struct Volume<'a> {
    fat: &'a [u8],
    root: &'a [u8],
    clusters: &'a [u8],
    cluster: usize,
    count: usize,
    wide: bool,
}

/// A file or folder.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Entry {
    /// Its path in Shift-JIS with `/` between the names. No name can contain that character: it is neither allowed in
    /// a name nor the second byte of a character.
    pub path: Vec<u8>,
    /// True for a folder.
    pub folder: bool,
    /// Bytes of a file.
    pub size: usize,
    /// Its first cluster; 0 for an empty file.
    first: usize,
}

impl Entry {
    /// The path as text.
    pub fn text(&self) -> String {
        sjis::decode(&self.path)
    }
}

/// Sizes of a file system, in its own ("logical") sectors.
struct Layout {
    sector: usize,
    cluster: usize,
    reserved: usize,
    fats: usize,
    root_entries: usize,
    sectors: usize,
    fat: usize,
}

impl Layout {
    /// Reads the table in the boot record.
    fn read(boot: &[u8]) -> Option<Self> {
        let sectors = boot.word(19)?;
        let layout = Self {
            sector: boot.word(11)?,
            cluster: usize::from(*boot.get(13)?),
            reserved: boot.word(14)?,
            fats: usize::from(*boot.get(16)?),
            root_entries: boot.word(17)?,
            sectors: if sectors == 0 { boot.double(32)? } else { sectors },
            fat: boot.word(22)?,
        };
        let good = matches!(layout.sector, 128 | 256 | 512 | 1024 | 2048 | 4096)
            && layout.cluster.is_power_of_two()
            && (1..=256).contains(&layout.reserved)
            && (1..=2).contains(&layout.fats)
            && layout.root_entries > 0
            && layout.fat > 0;
        good.then_some(layout)
    }

    /// The layout of a floppy without such a table, by the first byte of its FAT and the size of the disk.
    fn of_floppy(disk: &[u8]) -> Option<Self> {
        // Bytes in a sector, sectors in a cluster, sectors of a FAT, files in the first folder, sectors, first byte.
        const KNOWN: [(usize, usize, usize, usize, usize, u8); 7] = [
            (1024, 1, 2, 192, 1232, 0xFE),
            (512, 1, 7, 224, 2400, 0xF9),
            (512, 1, 9, 224, 2880, 0xF0),
            (512, 2, 3, 112, 1440, 0xF9),
            (512, 2, 2, 112, 1280, 0xFB),
            (512, 2, 1, 112, 1280, 0xFE),
            (256, 4, 6, 192, 4004, 0xFE),
        ];
        KNOWN.into_iter().find_map(|(sector, cluster, fat, root_entries, sectors, mark)| {
            let size = sector * sectors;
            let near = (size - size / 5..=size + size / 5).contains(&disk.len());
            let good = near && disk.part(sector, 3)? == [mark, 0xFF, 0xFF];
            good.then_some(Self { sector, cluster, reserved: 1, fats: 2, root_entries, sectors, fat })
        })
    }
}

impl<'a> Volume<'a> {
    /// `whole` demands that the disk is as large as its file system says. Some floppies are smaller: they were copied
    /// to another kind of disk with everything on it.
    fn open(disk: &'a [u8], layout: &Layout, whole: bool) -> Result<Self> {
        let fault = || MediaError::damaged("the DOS file system on this disk is damaged");
        let sector = layout.sector;
        let table = layout.reserved * sector;
        let root = table + layout.fats * layout.fat * sector;
        let data = root + (layout.root_entries * 32).next_multiple_of(sector);
        let end = layout.sectors * sector;
        if data >= end || data > disk.len() || (whole && end > disk.len()) {
            return Err(fault());
        }
        let cluster = layout.cluster * sector;
        let count = (end - data) / cluster;
        let wide = count > MAX_FAT12;
        let fat = &disk[table..table + layout.fat * sector];
        let needed = if wide { (count + FIRST) * 2 } else { ((count + FIRST) * 3).div_ceil(2) };
        if count > MAX_FAT16 || fat.len() < needed || fat[0] < 0xF0 {
            return Err(fault());
        }
        Ok(Self {
            fat,
            root: &disk[root..root + layout.root_entries * 32],
            clusters: &disk[data..disk.len().min(data + count * cluster)],
            cluster,
            count,
            wide,
        })
    }

    /// The file system of a floppy.
    pub fn on_floppy(flat: &'a Flat) -> Result<Self> {
        let none = || MediaError::new(Kind::Unknown, "this disk has no DOS file system");
        let jump = matches!(flat.data.first(), Some(0xEB | 0xE9 | 0x60));
        if let Some(layout) = Layout::read(&flat.data).filter(|_| jump)
            && let Ok(volume) = Self::open(&flat.data, &layout, false)
        {
            return Ok(volume);
        }
        Self::open(&flat.data, &Layout::of_floppy(&flat.data).ok_or_else(none)?, false)
    }

    /// The first DOS part of a hard disk that is switched on, and its place on the disk.
    pub fn on_hard_disk(shape: Shape, disk: &'a [u8]) -> Result<(Self, Range<usize>)> {
        let part = hard_disk::partitions(shape, disk)
            .into_iter()
            .find(|part| part.active && part.dos)
            .ok_or_else(|| MediaError::new(Kind::Unknown, "this hard disk has no part for DOS that is switched on"))?;
        let volume = &disk[part.place.clone()];
        let layout =
            Layout::read(volume).ok_or_else(|| MediaError::new(Kind::Unknown, "this hard disk is not formatted"))?;
        Ok((Self::open(volume, &layout, true)?, part.place))
    }

    /// Bytes in a cluster.
    pub fn cluster_size(&self) -> usize {
        self.cluster
    }

    /// Bytes for files, used or not.
    pub fn capacity(&self) -> usize {
        self.clusters.len()
    }

    /// Bytes that are free.
    pub fn free(&self) -> usize {
        (FIRST..self.count + FIRST).filter(|cluster| self.next(*cluster) == 0).count() * self.cluster
    }

    /// The entry of the table for a cluster. The caller has checked the number.
    fn next(&self, cluster: usize) -> usize {
        if self.wide {
            return self.fat.word(cluster * 2).unwrap_or(0);
        }
        let pair = self.fat.word(cluster * 3 / 2).unwrap_or(0);
        if cluster % 2 == 1 { pair >> 4 } else { pair & 0xFFF }
    }

    /// The clusters of a file or folder in their order. Each is marked in `used`; one that is already marked, a number
    /// that does not exist and a chain without an end are errors.
    fn chain(&self, first: usize, used: &mut [bool], what: &dyn Fn() -> String) -> Result<Vec<usize>> {
        let end = if self.wide { 0xFFF8 } else { 0xFF8 };
        let (mut chain, mut cluster) = (Vec::new(), first);
        loop {
            let mark = cluster.checked_sub(FIRST).and_then(|index| used.get_mut(index));
            match mark {
                Some(mark) if !*mark => *mark = true,
                _ => {
                    return Err(MediaError::damaged(format!(
                        "the DOS file system on this disk is damaged at \"{}\"",
                        what()
                    )));
                }
            }
            chain.push(cluster);
            cluster = self.next(cluster);
            if cluster >= end {
                return Ok(chain);
            }
        }
    }

    fn cluster_bytes(&self, cluster: usize) -> Result<&'a [u8]> {
        let missing = || MediaError::damaged("a file lies behind the end of this disk");
        self.clusters.part((cluster - FIRST) * self.cluster, self.cluster).ok_or_else(missing)
    }

    /// Every file and folder; a folder comes before what is in it.
    pub fn entries(&self) -> Result<Vec<Entry>> {
        self.walk(&mut vec![false; self.count])
    }

    fn walk(&self, used: &mut [bool]) -> Result<Vec<Entry>> {
        let mut found = Vec::new();
        self.folder(self.root, b"", 0, used, &mut found)?;
        Ok(found)
    }

    fn folder(&self, table: &[u8], path: &[u8], depth: usize, used: &mut [bool], found: &mut Vec<Entry>) -> Result<()> {
        for raw in table.as_chunks::<32>().0 {
            match raw[0] {
                0 => break,
                0xE5 | b'.' => continue,
                _ => {}
            }
            // Nor is it a file when it has control codes in its name. A folder that was never cleared has such entries.
            if raw[11] & LABEL != 0 || raw[1..11].iter().any(|byte| *byte < b' ') {
                continue;
            }
            if found.len() == MAX_ENTRIES {
                return Err(MediaError::new(Kind::TooLarge, "this disk has more than 20,000 files"));
            }
            let mut full = path.to_vec();
            if !path.is_empty() {
                full.push(b'/');
            }
            full.extend(names::from_entry(raw));
            let entry = Entry {
                path: full,
                folder: raw[11] & FOLDER != 0,
                size: raw.double(28).unwrap_or(0),
                first: raw.word(26).unwrap_or(0),
            };
            let inside = entry.folder.then(|| (entry.path.clone(), entry.first));
            found.push(entry);
            let Some((path, first)) = inside else { continue };
            if depth == MAX_DEPTH {
                return Err(MediaError::damaged("this disk has too many folders inside each other"));
            }
            let mut table = Vec::new();
            for cluster in self.chain(first, used, &|| sjis::decode(&path))? {
                table.extend_from_slice(self.cluster_bytes(cluster)?);
            }
            self.folder(&table, &path, depth + 1, used, found)?;
        }
        Ok(())
    }

    fn contents(&self, entry: &Entry, used: &mut [bool]) -> Result<Vec<u8>> {
        // DOS gives a file its first cluster before it writes the size. Such a file is empty for now.
        if entry.folder || (entry.size == 0 && entry.first == 0) {
            return Ok(Vec::new());
        }
        let chain = self.chain(entry.first, used, &|| entry.text())?;
        if entry.size > chain.len() * self.cluster {
            return Err(MediaError::damaged(format!("\"{}\" is longer than its place on this disk", entry.text())));
        }
        let mut data = Vec::with_capacity(chain.len() * self.cluster);
        for cluster in chain {
            data.extend_from_slice(self.cluster_bytes(cluster)?);
        }
        data.truncate(entry.size);
        Ok(data)
    }

    /// The contents of a file.
    pub fn read(&self, entry: &Entry) -> Result<Vec<u8>> {
        self.contents(entry, &mut vec![false; self.count])
    }

    /// Gives every file and folder to `each`, with its contents. It is an error when anything on the disk contradicts
    /// itself; then `each` may already have seen some files.
    pub fn read_all(&self, mut each: impl FnMut(Entry, Vec<u8>) -> Result<()>) -> Result<()> {
        let mut used = vec![false; self.count];
        for entry in self.walk(&mut used)? {
            let data = self.contents(&entry, &mut used)?;
            each(entry, data)?;
        }
        Ok(())
    }
}
