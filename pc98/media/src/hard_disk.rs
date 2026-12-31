// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Hard disks: their shape, and the three forms of an image.

use std::ops::Range;

use pc98_contract::sha256;

use crate::{
    bytes::{Bytes, put_double},
    error::{Kind, MediaError, Result},
    forms::Anex86,
    sjis,
};

/// The largest hard disk that is held in memory.
pub const MAX_HARD_DISK: usize = 512 << 20;

/// The shape of a hard disk.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Shape {
    /// Bytes in a sector: 256 or 512, in rare images more.
    pub sector: usize,
    /// Sectors on a track.
    pub sectors: usize,
    /// Heads.
    pub heads: usize,
    /// Cylinders.
    pub cylinders: usize,
}

impl Shape {
    /// The seven hard disks that every PC-98 of the time knows: 5, 10, 15, 20, 20, 30 and 40 MB. All have sectors of
    /// 256 bytes.
    pub const STANDARD: [Self; 7] = {
        const fn shape(cylinders: usize, heads: usize) -> Shape {
            Shape { sector: 256, sectors: 33, heads, cylinders }
        }
        [shape(153, 4), shape(310, 4), shape(310, 6), shape(310, 8), shape(615, 4), shape(615, 6), shape(615, 8)]
    };

    /// Bytes of the whole disk.
    pub fn size(&self) -> usize {
        self.sector * self.sectors * self.heads * self.cylinders
    }

    /// Bytes of one cylinder.
    pub fn cylinder(&self) -> usize {
        self.sector * self.sectors * self.heads
    }

    /// True for one of the seven standard disks.
    pub fn is_standard(&self) -> bool {
        Self::STANDARD.contains(self)
    }

    /// True when only the PC-9821 models can use the disk, because its sectors have 512 bytes or more.
    pub fn needs_pc9821(&self) -> bool {
        self.sector != 256
    }

    fn check(self) -> Result<Self> {
        let good = matches!(self.sector, 256 | 512 | 1024 | 2048)
            && (1..=255).contains(&self.sectors)
            && (1..=255).contains(&self.heads)
            && (1..=65535).contains(&self.cylinders);
        if !good {
            return Err(MediaError::damaged("the header of this hard-disk image names an impossible disk"));
        }
        if self.size() > MAX_HARD_DISK {
            return Err(MediaError::new(Kind::TooLarge, "this hard disk is larger than 512 MB"));
        }
        Ok(self)
    }
}

/// The form of a hard-disk image.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum HardForm {
    /// Anex86.
    Hdi,
    /// T98-Next.
    Nhd,
    /// T98.
    Thd,
}

fn cut() -> MediaError {
    MediaError::damaged("this hard-disk image is cut short")
}

/// Where the sectors of a hard-disk image lie, and the shape of the disk.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct HardDisk {
    /// The shape.
    pub shape: Shape,
    /// The place of the sectors in the file.
    pub place: Range<usize>,
}

impl HardDisk {
    /// Reads the header. `file` is the whole file.
    pub(crate) fn read(form: HardForm, file: &[u8]) -> Result<Self> {
        let disk = Self::claimed(form, file)?;
        match disk.place.end > file.len() {
            true => Err(cut()),
            false => Ok(disk),
        }
    }

    /// What the header says, before anybody looks whether so much is there. `head` is the beginning of the file. A disk
    /// that is too large is refused here, so nobody has to read it first.
    pub(crate) fn claimed(form: HardForm, head: &[u8]) -> Result<Self> {
        let word = |at| head.word(at).ok_or_else(cut);
        let (header, shape) = match form {
            HardForm::Hdi => {
                let Anex86 { header, sector, sectors, heads, cylinders, .. } = Anex86::read(head)
                    .ok_or_else(|| MediaError::damaged("the header of this HDI image contradicts itself"))?;
                (header, Shape { sector, sectors, heads, cylinders })
            }
            HardForm::Nhd => {
                let double = |at| head.double(at).ok_or_else(cut);
                let shape = Shape {
                    sector: word(0x11C)?,
                    sectors: word(0x11A)?,
                    heads: word(0x118)?,
                    cylinders: double(0x114)?,
                };
                (double(0x110)?, shape)
            }
            HardForm::Thd => (256, Shape { sector: 256, sectors: 33, heads: 8, cylinders: word(0)? }),
        };
        let shape = shape.check()?;
        Ok(Self { shape, place: header..header + shape.size() })
    }

    /// The sectors.
    pub(crate) fn sectors<'a>(&self, file: &'a [u8]) -> &'a [u8] {
        &file[self.place.clone()]
    }

    /// SHA-256 over all sectors, the `sectors_sha256` of a manifest.
    pub(crate) fn sector_sum(&self, file: &[u8]) -> String {
        sha256::hex(self.sectors(file))
    }
}

/// The header of an HDI image, as Anex86 writes it. The sectors follow.
pub fn hdi_header(shape: Shape) -> Vec<u8> {
    let mut out = vec![0; 4096];
    let fields = [out.len(), shape.size(), shape.sector, shape.sectors, shape.heads, shape.cylinders];
    for (number, value) in fields.into_iter().enumerate() {
        put_double(&mut out, 8 + 4 * number, value as u32);
    }
    out
}

/// One part of a hard disk.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Partition {
    /// Its name in the menu of the computer.
    pub name: String,
    /// It has a loader and may be started.
    pub bootable: bool,
    /// It is switched on.
    pub active: bool,
    /// It belongs to DOS.
    pub dos: bool,
    /// Its place in the sectors of the disk, to the end of its last cylinder.
    pub place: Range<usize>,
}

/// Reads the table in the second sector of `disk`, the sectors of a hard disk. Entries that lead out of the disk are left out.
pub fn partitions(shape: Shape, disk: &[u8]) -> Vec<Partition> {
    let table = disk.part(shape.sector, shape.sector.max(512)).unwrap_or_default();
    let mut found = Vec::new();
    for entry in table[..table.len().min(512)].as_chunks::<32>().0 {
        if entry[0] & 0x7F == 0 && entry[1] & 0x7F == 0 {
            continue;
        }
        let cylinder = |at| entry.word(at).unwrap_or(0);
        let track = cylinder(10) * shape.heads + usize::from(entry[9]);
        let start = (track * shape.sectors + usize::from(entry[8])) * shape.sector;
        let end = ((cylinder(14) + 1) * shape.cylinder()).min(disk.len());
        if start < end {
            found.push(Partition {
                name: sjis::decode(&entry[16..32]).trim_end_matches([' ', '\0']).to_owned(),
                bootable: entry[0] & 0x80 != 0,
                active: entry[1] & 0x80 != 0,
                dos: entry[0] & 0x70 == 0x20,
                place: start..end,
            });
        }
    }
    found
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn standard_disks() {
        let sizes = Shape::STANDARD.map(|shape| shape.size() / 1_000_000);
        assert_eq!(sizes, [5, 10, 15, 20, 20, 31, 41]);
        assert!(!Shape { sector: 256, sectors: 33, heads: 4, cylinders: 320 }.is_standard());
        assert!(Shape { sector: 512, sectors: 17, heads: 4, cylinders: 320 }.needs_pc9821());
    }

    #[test]
    fn the_table_may_lie() {
        let shape = Shape { sector: 256, sectors: 33, heads: 4, cylinders: 10 };
        let mut disk = vec![0; shape.size()];
        let mut entry = |number: usize, start: u16, end: u16| {
            let at = 256 + number * 32;
            disk[at..at + 2].copy_from_slice(&[0xA1, 0x81]);
            disk[at + 10..at + 12].copy_from_slice(&start.to_le_bytes());
            disk[at + 14..at + 16].copy_from_slice(&end.to_le_bytes());
            disk[at + 16..at + 32].copy_from_slice(b"MS-DOS 6.20     ");
        };
        entry(0, 1, 8);
        entry(1, 0xFFFF, 0xFFFF);
        entry(3, 5, 2);
        entry(4, 9, 0xFFFF);
        let found = partitions(shape, &disk);
        assert_eq!(found.len(), 2);
        assert_eq!(found[0].name, "MS-DOS 6.20");
        assert_eq!(found[0].place, shape.cylinder()..9 * shape.cylinder());
        assert!(found[0].active && found[0].dos && found[0].bootable);
        assert_eq!(found[1].place.end, disk.len());
        assert!(partitions(shape, &disk[..300]).is_empty());
    }
}
