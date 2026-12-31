// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Stands in for the crate `pc98-media`: only the forms that an engine reads itself, told by the ending of the name.

use std::{borrow::Cow, fmt, ops::Range, path::Path};

use pc98_contract::{engine::ImageKind, form::Word};

/// Larger files are not read. A hard-disk image may have 512 MB.
const LARGEST: u64 = 600 << 20;
/// So many floppies of a file are used.
const MOST_DISKS: usize = 64;

/// Why an image cannot be used.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct MediaError {
    /// One sentence for a person, without a path.
    pub reason: String,
}

impl fmt::Display for MediaError {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        out.write_str(&self.reason)
    }
}

/// An image file with its bytes.
pub struct Image {
    kind: ImageKind,
    file: Vec<u8>,
    /// Where each disk lies in the file.
    disks: Vec<Range<usize>>,
}

/// A D88 file can hold several floppies, one after the other. Each begins with a header that tells its size.
fn d88_disks(file: &[u8]) -> Vec<Range<usize>> {
    let mut disks = Vec::new();
    let mut at = 0;
    while disks.len() < MOST_DISKS
        && let Some(&size) = file.get(at + 0x1C..).and_then(|rest| rest.first_chunk())
        && let size = u32::from_le_bytes(size) as usize
        && (0x2A0..=file.len() - at).contains(&size)
    {
        disks.push(at..at + size);
        at += size;
    }
    disks
}

impl Image {
    /// Reads a file.
    pub fn open(path: &Path) -> Result<Self, MediaError> {
        let fail = |reason: String| MediaError { reason };
        let size = std::fs::metadata(path).map_err(|error| fail(error.to_string()))?;
        if !size.is_file() {
            return Err(fail("this is not a file".into()));
        }
        if size.len() > LARGEST {
            return Err(fail("the file is too large for a disk image".into()));
        }
        let file = std::fs::read(path).map_err(|error| fail(error.to_string()))?;
        Self::from_bytes(file, &path.extension().unwrap_or_default().to_string_lossy())
    }

    /// Takes the bytes of a file with this ending.
    pub fn from_bytes(file: Vec<u8>, ending: &str) -> Result<Self, MediaError> {
        let ending = ending.to_ascii_lowercase();
        let kind = match &*ending {
            "d98" | "88d" | "98d" => Some(ImageKind::D88),
            word => ImageKind::from_word(word),
        };
        match kind {
            Some(_) if file.is_empty() => Err(MediaError { reason: "the file is empty".into() }),
            Some(kind) => {
                let mut disks = if kind == ImageKind::D88 { d88_disks(&file) } else { Vec::new() };
                if disks.is_empty() {
                    disks.push(0..file.len());
                }
                Ok(Self { kind, file, disks })
            }
            None => Err(MediaError { reason: "this form of disk image is not known yet".into() }),
        }
    }

    /// How many floppies are in the file. 0 for a hard disk.
    pub fn disks(&self) -> usize {
        if self.kind.is_hard_disk() { 0 } else { self.disks.len() }
    }

    /// The form and the bytes of a disk for the engine.
    pub fn for_engine(&self, number: usize) -> Result<(ImageKind, Cow<'_, [u8]>), MediaError> {
        match self.disks.get(number) {
            Some(place) => Ok((self.kind, Cow::Borrowed(&self.file[place.clone()]))),
            None => Err(MediaError { reason: "there is no such disk in the file".into() }),
        }
    }
}

/// An empty, formatted floppy.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum NewFloppy {
    /// 1,232 KB.
    Large,
    /// 640 KB.
    Small,
}

/// The first 32 bytes of a boot sector, and where files and folders begin.
struct Layout {
    sector: usize,
    sectors: usize,
    per_cluster: u8,
    per_fat: usize,
    entries: usize,
    kind: u8,
}

impl Layout {
    /// The sectors of an empty DOS disk with one reserved sector and two file tables.
    fn empty(&self) -> Vec<u8> {
        let mut disk = vec![0; self.sector * self.sectors];
        // The machine must not start from it: "jump to yourself".
        disk[..3].copy_from_slice(&[0xEB, 0xFE, 0x90]);
        disk[3..11].copy_from_slice(b"AXP98   ");
        let mut word = |at: usize, value: usize| disk[at..at + 2].copy_from_slice(&(value as u16).to_le_bytes());
        word(0x0B, self.sector);
        word(0x0E, 1);
        word(0x11, self.entries);
        word(0x13, self.sectors);
        word(0x16, self.per_fat);
        word(0x18, 8);
        word(0x1A, 2);
        disk[0x0D] = self.per_cluster;
        disk[0x10] = 2;
        disk[0x15] = self.kind;
        for table in 0..2 {
            let at = self.sector * (1 + table * self.per_fat);
            disk[at..at + 3].copy_from_slice(&[self.kind, 0xFF, 0xFF]);
        }
        disk
    }
}

impl NewFloppy {
    /// The form and the bytes.
    pub fn image(self) -> (ImageKind, Vec<u8>) {
        match self {
            Self::Large => {
                let layout =
                    Layout { sector: 1024, sectors: 1232, per_cluster: 1, per_fat: 2, entries: 192, kind: 0xFE };
                (ImageKind::Hdm, layout.empty())
            }
            Self::Small => {
                let layout =
                    Layout { sector: 512, sectors: 1280, per_cluster: 2, per_fat: 2, entries: 112, kind: 0xFB };
                (ImageKind::D88, d88_640k(&layout.empty()))
            }
        }
    }
}

/// 80 tracks with two sides and 8 sectors of 512 bytes as D88.
fn d88_640k(sectors: &[u8]) -> Vec<u8> {
    const HEADER: usize = 0x2B0;
    const TRACKS: usize = 160;
    const TRACK: usize = 8 * (16 + 512);
    let mut file = vec![0; HEADER];
    file[0x1B] = 0x10; // 2DD
    file[0x1C..0x20].copy_from_slice(&((HEADER + TRACKS * TRACK) as u32).to_le_bytes());
    for track in 0..TRACKS {
        let at = 0x20 + track * 4;
        file[at..at + 4].copy_from_slice(&((HEADER + track * TRACK) as u32).to_le_bytes());
    }
    for (number, sector) in sectors.chunks(512).enumerate() {
        let (track, place) = (number / 8, number % 8);
        file.extend([(track / 2) as u8, (track % 2) as u8, place as u8 + 1, 2, 8, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 2]);
        file.extend(sector);
    }
    file
}

/// Unicode and Shift-JIS, with the table of the C library.
pub mod sjis {
    use std::{collections::HashMap, sync::OnceLock};

    use pc98_contract::text::shift_jis_from_jis;
    use pc98_present::sdl3::text::recode;

    struct Table {
        letters: HashMap<u16, char>,
        codes: HashMap<char, [u8; 2]>,
    }

    /// Asks for all characters at once, each in a line of its own, because the C library leaves out what it does not
    /// know without a word.
    fn table() -> &'static Table {
        static TABLE: OnceLock<Table> = OnceLock::new();
        TABLE.get_or_init(|| {
            let known: Vec<_> = (0x2121..=0x7E7E_u16)
                .filter(|jis| (0x21..=0x7E).contains(&(jis & 0xFF)))
                .filter_map(|jis| Some((jis, shift_jis_from_jis(jis)?)))
                .collect();
            let bytes: Vec<u8> = known.iter().flat_map(|(_, [lead, trail])| [*lead, *trail, b'\n']).collect();
            let text = recode(&bytes, c"CP932", c"UTF-8").unwrap_or_default();
            let text = String::from_utf8_lossy(&text);
            let (mut letters, mut codes) = (HashMap::new(), HashMap::new());
            for ((jis, code), line) in known.iter().zip(text.lines()) {
                if let Some(letter) = line.chars().next() {
                    letters.insert(*jis, letter);
                    codes.entry(letter).or_insert(*code);
                }
            }
            Table { letters, codes }
        })
    }

    /// A full-width character.
    pub fn from_jis(jis: u16) -> Option<char> {
        table().letters.get(&jis).copied()
    }

    /// A half-width character: ASCII or katakana.
    pub fn half(byte: u8) -> Option<char> {
        match byte {
            0x20..=0x7E => Some(char::from(byte)),
            0xA1..=0xDF => char::from_u32(0xFF61 + u32::from(byte) - 0xA1),
            _ => None,
        }
    }

    /// Text for the machine. A character that it does not have becomes `instead`; the second value counts them.
    pub fn encode_text(text: &str, instead: u8) -> (Vec<u8>, usize) {
        let (mut bytes, mut unknown) = (Vec::new(), 0);
        for letter in text.chars() {
            match letter {
                '\n' => bytes.push(b'\r'),
                ' '..='~' | '\u{8}' | '\t' => bytes.push(letter as u8),
                '¥' => bytes.push(b'\\'),
                '\u{FF61}'..='\u{FF9F}' => bytes.push((letter as u32 - 0xFF61 + 0xA1) as u8),
                _ => match table().codes.get(&letter) {
                    Some(code) => bytes.extend(code),
                    None => {
                        bytes.push(instead);
                        unknown += 1;
                    }
                },
            }
        }
        (bytes, unknown)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn new_floppies_have_the_right_size() {
        let (kind, bytes) = NewFloppy::Large.image();
        assert_eq!((kind, bytes.len()), (ImageKind::Hdm, 1_261_568));
        let (kind, bytes) = NewFloppy::Small.image();
        assert_eq!((kind, bytes.len()), (ImageKind::D88, 0x2B0 + 1280 * 528));
        assert_eq!(bytes[0x1C..0x20], (bytes.len() as u32).to_le_bytes());
    }

    #[test]
    fn endings() {
        let kind = |ending| Image::from_bytes(vec![1], ending).map(|image| image.kind);
        assert_eq!(kind("D88"), Ok(ImageKind::D88));
        assert_eq!(kind("98d"), Ok(ImageKind::D88));
        assert_eq!(kind("hdi"), Ok(ImageKind::Hdi));
        assert!(kind("zip").is_err() && kind("").is_err());
        assert!(Image::from_bytes(Vec::new(), "hdm").is_err());
    }

    #[test]
    fn several_floppies_in_a_file() {
        let one = NewFloppy::Small.image().1;
        let image = Image::from_bytes(one.repeat(3), "d88").unwrap();
        assert_eq!(image.disks(), 3);
        assert_eq!(*image.for_engine(2).unwrap().1, one);
        assert!(image.for_engine(3).is_err());
        // Whatever stands there, nothing is read behind the end.
        for size in [0, 1, 0x29F, 0x2A0, 0x1000, u32::MAX] {
            let mut file = vec![0; 0x2A0];
            file[0x1C..0x20].copy_from_slice(&size.to_le_bytes());
            assert_eq!(Image::from_bytes(file, "d88").unwrap().disks(), 1, "{size:#x}");
        }
        assert_eq!(Image::from_bytes(vec![0; 3], "d88").unwrap().disks(), 1);
        let mut small = vec![0; 0x2A0];
        small[0x1C..0x1E].copy_from_slice(&[0xA0, 0x02]);
        assert_eq!(Image::from_bytes(small.repeat(1000), "d88").unwrap().disks(), MOST_DISKS);
    }

    #[test]
    fn japanese_text() {
        assert_eq!(sjis::from_jis(0x3021), Some('亜'));
        assert_eq!(sjis::encode_text("A亜ｱ¥\n", b'?'), (vec![b'A', 0x88, 0x9F, 0xB1, b'\\', b'\r'], 0));
        assert_eq!(sjis::encode_text("\u{1F600}", b'?'), (b"?".to_vec(), 1));
        assert_eq!(sjis::half(0xB1), Some('ｱ'));
    }
}
