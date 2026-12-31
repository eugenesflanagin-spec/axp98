// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! I5: the files that the engine gets at its start: font, drums, and pieces of ROM. `assets.md` describes them.

use std::{fs, path::Path};

use crate::{
    form::{Form, FormError, Item, Out, proven},
    json::{self, Value},
    sha256,
    text::FONT_SIZE,
};

/// Size of the file with the six drum sounds of the YM2608.
pub const DRUMS_SIZE: usize = 0x2000;
/// Where each drum sound begins and ends (last byte) in the file: bass drum, snare drum, top cymbal, hi-hat, tom,
/// rim shot. The chip has these addresses built in.
pub const DRUMS: [(usize, usize); 6] =
    [(0, 0x1BF), (0x1C0, 0x43F), (0x440, 0x1B7F), (0x1B80, 0x1CFF), (0x1D00, 0x1F7F), (0x1F80, 0x1FFF)];
/// Address and size of a complete BIOS, the base image.
pub const BASE: (u32, usize) = (0xE8000, 0x18000);
/// The part of the memory in which a piece may lie: expansion ROMs and BIOS.
const ROM_AREA: std::ops::Range<usize> = 0xC0000..0x100000;

/// The version of the piece format that this crate reads.
pub const PIECE_FORMAT: u32 = 1;

/// Everything that a machine would have in its ROM chips.
#[derive(Debug, Clone, PartialEq)]
pub struct RomSet {
    /// The font in V98 order, [`FONT_SIZE`] bytes.
    pub font: Vec<u8>,
    /// Six drum sounds in ADPCM-A, [`DRUMS_SIZE`] bytes.
    pub drums: Vec<u8>,
    /// A complete BIOS in place of the engine's own. `None` for step A of the design.
    pub base: Option<RomPiece>,
    /// Pieces that are laid over the BIOS, in this order, now and after every reset.
    pub pieces: Vec<RomPiece>,
}

/// Bytes at a fixed address, and the interrupts that they serve.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RomPiece {
    /// Short name, for example `lio`.
    pub name: String,
    /// Version of the piece.
    pub version: String,
    /// Licence, as an SPDX expression.
    pub licence: String,
    /// Address of the first byte in memory.
    pub address: u32,
    /// True for a complete BIOS.
    pub base: bool,
    /// The bytes.
    pub bytes: Vec<u8>,
    /// Interrupt vectors that lead into this piece.
    pub vectors: Vec<Vector>,
}

/// One interrupt vector.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Vector {
    /// Interrupt number.
    pub number: u8,
    /// Segment of the handler.
    pub segment: u16,
    /// Offset of the handler.
    pub offset: u16,
}

impl RomSet {
    /// An empty font and silent drums. For tests, and for the test-pattern engine.
    pub fn blank() -> Self {
        // 80h is one small step up and one down again, so it is as near to silence as ADPCM-A comes.
        Self { font: vec![0; FONT_SIZE], drums: vec![0x80; DRUMS_SIZE], base: None, pieces: Vec::new() }
    }

    /// Reads font and drums, and the pieces from their JSON files. A piece marked as base becomes the base image.
    pub fn load<P: AsRef<Path>>(font: &Path, drums: &Path, pieces: &[P]) -> Form<Self> {
        let mut set = Self { font: read(font)?, drums: read(drums)?, base: None, pieces: Vec::new() };
        for path in pieces {
            let path = path.as_ref();
            let piece = RomPiece::load(path)?;
            if !piece.base {
                set.pieces.push(piece);
            } else if set.base.replace(piece).is_some() {
                return Err(FormError::new(path.to_string_lossy(), "there is already a base image"));
            }
        }
        set.check()?;
        Ok(set)
    }

    /// Checks the sizes, and that no two pieces want the same address or interrupt. `build` functions call it first.
    pub fn check(&self) -> Form<()> {
        for (name, bytes, wanted) in [("font", &self.font, FONT_SIZE), ("drums", &self.drums, DRUMS_SIZE)] {
            if bytes.len() != wanted {
                return Err(FormError::new(name, format!("has {} bytes and not {wanted}", bytes.len())));
            }
        }
        if let Some(base) = &self.base {
            base.check()?;
            if !base.base {
                return Err(FormError::new(&base.name, "is not marked as a base image"));
            }
        }
        for (number, piece) in self.pieces.iter().enumerate() {
            piece.check()?;
            if piece.base {
                return Err(FormError::new(&piece.name, "is a base image and not a piece"));
            }
            for other in &self.pieces[..number] {
                if piece.range().start < other.range().end && other.range().start < piece.range().end {
                    return Err(FormError::new(&piece.name, format!("lies over the piece {}", other.name)));
                }
                if let Some(vector) = piece.vectors.iter().find(|v| other.vectors.iter().any(|o| o.number == v.number))
                {
                    let reason = format!("wants interrupt {:02X}h, which {} has", vector.number, other.name);
                    return Err(FormError::new(&piece.name, reason));
                }
            }
        }
        Ok(())
    }
}

fn read(path: &Path) -> Form<Vec<u8>> {
    fs::read(path).map_err(|error| FormError::new(path.to_string_lossy(), error.to_string()))
}

impl RomPiece {
    /// Reads a piece: the JSON file, and the raw file beside it.
    pub fn load(path: &Path) -> Form<Self> {
        let at = |error: FormError| FormError::new(path.to_string_lossy(), error.to_string());
        let text = read(path)?;
        Self::from_json(&text, |file| read(&path.with_file_name(file))).map_err(at)
    }

    /// Reads a piece whose raw file comes from `raw`, for example from inside the program.
    pub fn from_json(text: &[u8], raw: impl FnOnce(&str) -> Form<Vec<u8>>) -> Form<Self> {
        let value = json::parse(text)?;
        let mut all = Item::root(&value).fields()?;
        all.format(PIECE_FORMAT)?;
        let file = all.need("file")?;
        let name = file.line()?;
        if name.contains('/') || name.starts_with('.') {
            return file.fail("must be the name of a file in the same folder");
        }
        let sum = all.need("sha256")?;
        let wanted = sum.text()?;
        let mut piece = Self {
            name: all.need("name")?.line()?,
            version: all.need("version")?.line()?,
            licence: all.need("licence")?.line()?,
            address: all.need("address")?.hex(5)?,
            base: all.or("base", false, Item::flag)?,
            bytes: Vec::new(),
            vectors: all.need("vectors")?.list()?.iter().map(Vector::read).collect::<Form<_>>()?,
        };
        all.end()?;
        piece.bytes = raw(&name)?;
        if sha256::hex(&piece.bytes) != wanted {
            return sum.fail(format!("does not belong to {name}, which has {}", sha256::hex(&piece.bytes)));
        }
        piece.check()?;
        Ok(piece)
    }

    /// The JSON file for this piece, when its bytes lie in `file`. A piece that the engine would refuse is an error
    /// here.
    pub fn to_json(&self, file: &str) -> Form<Value> {
        let value = self.write(file);
        let read = Self::from_json(value.line().as_bytes(), |_| Ok(self.bytes.clone()));
        proven(self, value, read)
    }

    fn write(&self, file: &str) -> Value {
        let vectors = self.vectors.iter().map(|vector| {
            Out::default()
                .put("number", &format!("0x{:02X}", vector.number))
                .put("segment", &format!("0x{:04X}", vector.segment))
                .put("offset", &format!("0x{:04X}", vector.offset))
                .done()
        });
        Out::default()
            .put("format", PIECE_FORMAT)
            .put("name", &self.name)
            .put("version", &self.version)
            .put("licence", &self.licence)
            .put("file", file)
            .put("sha256", &sha256::hex(&self.bytes))
            .put("address", &format!("0x{:05X}", self.address))
            .some("base", self.base.then_some(true))
            .put("vectors", vectors.collect::<Vec<_>>())
            .done()
    }

    /// The addresses that the piece takes.
    pub fn range(&self) -> std::ops::Range<usize> {
        self.address as usize..self.address as usize + self.bytes.len()
    }

    fn check(&self) -> Form<()> {
        let fail = |reason: String| Err(FormError::new(&self.name, reason));
        let range = self.range();
        if self.bytes.is_empty() || range.start < ROM_AREA.start || range.end > ROM_AREA.end {
            return fail(format!("must lie between {:05X}h and {:05X}h", ROM_AREA.start, ROM_AREA.end - 1));
        }
        if self.base && (self.address, self.bytes.len()) != BASE {
            return fail(format!("a base image has {} bytes at {:05X}h", BASE.1, BASE.0));
        }
        for (at, vector) in self.vectors.iter().enumerate() {
            let place = usize::from(vector.segment) * 16 + usize::from(vector.offset);
            if !range.contains(&place) {
                return fail(format!("the vector of interrupt {:02X}h leads out of the piece", vector.number));
            }
            if self.vectors[..at].iter().any(|other| other.number == vector.number) {
                return fail(format!("interrupt {:02X}h occurs twice", vector.number));
            }
        }
        Ok(())
    }
}

impl Vector {
    fn read(item: &Item) -> Form<Self> {
        let mut all = item.fields()?;
        let vector = Self {
            number: all.need("number")?.hex(2)? as u8,
            segment: all.need("segment")?.hex(4)? as u16,
            offset: all.need("offset")?.hex(4)? as u16,
        };
        all.end()?;
        Ok(vector)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn piece(name: &str, address: u32, size: usize, vectors: &[(u8, u16, u16)]) -> RomPiece {
        RomPiece {
            name: name.into(),
            version: "1".into(),
            licence: "0BSD".into(),
            address,
            base: false,
            bytes: vec![0xCF; size],
            vectors: vectors.iter().map(|&(number, segment, offset)| Vector { number, segment, offset }).collect(),
        }
    }

    #[test]
    fn a_piece_survives_its_file() {
        let lio = piece("lio", 0xF9900, 0x3F00, &[(0xA0, 0xF990, 0x50), (0xAF, 0xF990, 0xC8)]);
        let text = lio.to_json("lio.bin").unwrap().pretty();
        let read = RomPiece::from_json(text.as_bytes(), |file| {
            assert_eq!(file, "lio.bin");
            Ok(lio.bytes.clone())
        });
        assert_eq!(read.unwrap(), lio);
        let error = RomPiece::from_json(text.as_bytes(), |_| Ok(vec![0; 0x3F00])).unwrap_err();
        assert!(error.to_string().starts_with("sha256: does not belong to lio.bin"), "{error}");
        let elsewhere = text.replace("\"lio.bin\"", "\"../lio.bin\"");
        assert_eq!(RomPiece::from_json(elsewhere.as_bytes(), |_| Ok(vec![])).unwrap_err().place, "file");
    }

    #[test]
    fn pieces_that_do_not_fit_are_refused() {
        let with = |pieces: Vec<RomPiece>| RomSet { pieces, ..RomSet::blank() }.check().map_err(|e| e.to_string());
        let lio = piece("lio", 0xF9900, 0x3F00, &[(0xA0, 0xF990, 0x50)]);
        let sound = piece("sound", 0xCC000, 0x4000, &[(0xD2, 0xCEE0, 0)]);
        assert_eq!(with(vec![lio.clone(), sound.clone()]), Ok(()));
        for (bad, reason) in [
            (piece("a", 0xFD7FF, 1, &[]), "a: lies over the piece lio"),
            (piece("b", 0xF0000, 16, &[(0xA0, 0xF000, 0)]), "b: wants interrupt A0h, which lio has"),
            (piece("c", 0xF0000, 16, &[(0xA1, 0xF000, 16)]), "c: the vector of interrupt A1h leads out of the piece"),
            (piece("d", 0xF0000, 16, &[(1, 0xF000, 0), (1, 0xF000, 1)]), "d: interrupt 01h occurs twice"),
            (piece("e", 0xBFFFF, 1, &[]), "e: must lie between C0000h and FFFFFh"),
            (piece("f", 0xFFFFF, 2, &[]), "f: must lie between C0000h and FFFFFh"),
            (piece("g", 0xF0000, 0, &[]), "g: must lie between C0000h and FFFFFh"),
        ] {
            assert_eq!(with(vec![lio.clone(), bad]), Err(reason.into()));
        }
    }

    #[test]
    fn a_base_image_is_a_whole_bios() {
        let mut base = RomPiece { base: true, ..piece("bios", BASE.0, BASE.1, &[(0x18, 0xFD80, 0x10)]) };
        let mut set = RomSet { base: Some(base.clone()), ..RomSet::blank() };
        set.pieces.push(piece("lio", 0xF9900, 16, &[(0x18, 0xF990, 0)]));
        assert_eq!(set.check(), Ok(()), "a piece may replace a part and a vector of the base image");
        base.bytes.pop();
        set.base = Some(base);
        assert!(set.check().is_err());
    }

    #[test]
    fn sizes_of_font_and_drums() {
        let mut set = RomSet::blank();
        assert_eq!(set.check(), Ok(()));
        set.drums.pop();
        assert_eq!(set.check().unwrap_err().to_string(), "drums: has 8191 bytes and not 8192");
        assert!(DRUMS.windows(2).all(|two| two[0].1 + 1 == two[1].0));
        assert_eq!(DRUMS[5].1 + 1, DRUMS_SIZE);
    }
}
