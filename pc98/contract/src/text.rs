// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! The text screen of the PC-98 and the font file.

/// Size of a font file, in V98 order.
pub const FONT_SIZE: usize = 0x46800;

/// The text that stands on the screen, one [`Cell`] for each half-width place, row by row.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct TextLayer {
    /// Cells in a row: 80, or 40 with wide characters.
    pub columns: usize,
    /// `columns` times the number of rows.
    pub cells: Vec<Cell>,
    /// Row and column of the cursor, from 0. `None` when it is off.
    pub cursor: Option<(usize, usize)>,
}

impl TextLayer {
    /// An empty screen.
    pub fn new(columns: usize, rows: usize) -> Self {
        Self { columns, cells: vec![Cell::default(); columns * rows], cursor: None }
    }

    /// The rows from top to bottom.
    pub fn rows(&self) -> impl Iterator<Item = &[Cell]> {
        self.cells.chunks(self.columns.max(1))
    }

    /// Writes half-width characters. What does not fit into the row is left out.
    pub fn write(&mut self, row: usize, column: usize, text: &[u8], attribute: u8) {
        let end = (row + 1) * self.columns;
        let start = row * self.columns + column;
        if let Some(cells) = self.cells.get_mut(start..end) {
            for (cell, letter) in cells.iter_mut().zip(text) {
                *cell = Cell { word: u16::from(*letter), attribute };
            }
        }
    }
}

/// One place of the text screen, as the hardware stores it.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Cell {
    /// The word from A0000h: a half-width character with a high byte of 0; otherwise the first JIS byte less 20h in
    /// the low byte and the second JIS byte in the high byte, whose bit 7 is set in the right half.
    pub word: u16,
    /// The byte from A2000h: bits 7 to 5 green, red, blue; 4 vertical line; 3 underline; 2 reverse; 1 blink;
    /// 0 shown.
    pub attribute: u8,
}

/// A space in white.
impl Default for Cell {
    fn default() -> Self {
        Self { word: 0x20, attribute: 0xE1 }
    }
}

/// What a [`Cell`] shows.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Glyph {
    /// A half-width character.
    Half(u8),
    /// The left half of a full-width character, or a half-width one of the JIS rows 9 to 11.
    Left(u16),
    /// The right half of a full-width character.
    Right(u16),
}

impl Cell {
    /// Tells what the cell shows. Codes are JIS codes such as 3441h.
    pub fn glyph(self) -> Glyph {
        let [low, high] = self.word.to_le_bytes();
        if high == 0 {
            return Glyph::Half(low);
        }
        let jis = u16::from_be_bytes([(low & 0x7F) + 0x20, high & 0x7F]);
        if high & 0x80 == 0 { Glyph::Left(jis) } else { Glyph::Right(jis) }
    }

    /// The word for one half of a full-width character with the given JIS code.
    pub fn full(jis: u16, right: bool) -> u16 {
        let [first, second] = jis.to_be_bytes();
        u16::from_le_bytes([first.wrapping_sub(0x20), second | u8::from(right) << 7])
    }
}

/// The JIS code for the two bytes of a Shift-JIS character.
pub fn jis_from_shift_jis(lead: u8, trail: u8) -> Option<u16> {
    let row = match lead {
        0x81..=0x9F => lead - 0x81,
        0xE0..=0xEF => lead - 0xC1,
        _ => return None,
    };
    let (odd, column) = match trail {
        0x40..=0x7E => (0, trail - 0x1F),
        0x80..=0x9E => (0, trail - 0x20),
        0x9F..=0xFC => (1, trail - 0x7E),
        _ => return None,
    };
    Some(u16::from_be_bytes([row * 2 + odd + 0x21, column]))
}

/// The two Shift-JIS bytes for a JIS code from 2121h to 7E7Eh.
pub fn shift_jis_from_jis(jis: u16) -> Option<[u8; 2]> {
    let [first, second] = jis.to_be_bytes();
    if !(0x21..=0x7E).contains(&first) || !(0x21..=0x7E).contains(&second) {
        return None;
    }
    let row = (first - 0x21) / 2;
    let lead = if row < 0x1F { row + 0x81 } else { row + 0xC1 };
    let trail = match (first % 2, second) {
        (1, 0x21..=0x5F) => second + 0x1F,
        (1, _) => second + 0x20,
        _ => second + 0x7E,
    };
    Some([lead, trail])
}

/// The glyphs of a font file in V98 order. Bit 7 of a byte is the leftmost point.
#[derive(Clone, Copy)]
pub struct Font<'a>(&'a [u8; FONT_SIZE]);

impl<'a> Font<'a> {
    /// Takes a font file. It must have the right size.
    pub fn new(file: &'a [u8]) -> Option<Self> {
        file.try_into().ok().map(Self)
    }

    fn part<const N: usize>(self, at: usize) -> &'a [u8; N] {
        self.0[at..].first_chunk().expect("every caller stays inside the file")
    }

    /// A half-width character of 8 x 8 points.
    pub fn half_8(self, code: u8) -> &'a [u8; 8] {
        self.part(usize::from(code) * 8)
    }

    /// A half-width character of 8 x 16 points.
    pub fn half_16(self, code: u8) -> &'a [u8; 16] {
        self.part(0x800 + usize::from(code) * 16)
    }

    /// One half of a full-width character of 16 x 16 points. `None` when the file has no place for the code.
    pub fn full_16(self, jis: u16, right: bool) -> Option<&'a [u8; 16]> {
        let [first, second] = jis.to_be_bytes();
        let row = usize::from(first).checked_sub(0x21).filter(|row| *row < 0x5C)?;
        let column = usize::from(second).checked_sub(0x20).filter(|column| *column < 0x60)?;
        Some(self.part(0x1800 + row * 0xC00 + column * 32 + usize::from(right) * 16))
    }

    /// The 16 lines of what a cell shows.
    pub fn glyph(self, glyph: Glyph) -> Option<&'a [u8; 16]> {
        match glyph {
            Glyph::Half(code) => Some(self.half_16(code)),
            Glyph::Left(jis) => self.full_16(jis, false),
            Glyph::Right(jis) => self.full_16(jis, true),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn cells() {
        // The character 4E 9C (JIS 3021h) lies in memory as 10 21 10 A1.
        assert_eq!(Cell::full(0x3021, false), 0x2110);
        assert_eq!(Cell::full(0x3021, true), 0xA110);
        let glyph = |word| Cell { word, attribute: 0xE1 }.glyph();
        assert_eq!(glyph(0x2110), Glyph::Left(0x3021));
        assert_eq!(glyph(0xA110), Glyph::Right(0x3021));
        assert_eq!(glyph(0x0041), Glyph::Half(b'A'));
    }

    #[test]
    fn shift_jis() {
        for (sjis, jis) in
            [([0x81, 0x40], 0x2121), ([0x88, 0x9F], 0x3021), ([0x82, 0xA0], 0x2422), ([0xEA, 0xA4], 0x7426)]
        {
            assert_eq!(jis_from_shift_jis(sjis[0], sjis[1]), Some(jis));
            assert_eq!(shift_jis_from_jis(jis), Some(sjis));
        }
        for row in 0x21..=0x7Eu16 {
            for column in 0x21..=0x7E {
                let jis = row << 8 | column;
                let [lead, trail] = shift_jis_from_jis(jis).unwrap();
                assert_eq!(jis_from_shift_jis(lead, trail), Some(jis));
            }
        }
        assert_eq!(jis_from_shift_jis(0xF0, 0x40), None);
        assert_eq!(jis_from_shift_jis(0x81, 0x7F), None);
        assert_eq!(shift_jis_from_jis(0x2120), None);
    }

    /// Every place in the font, taken together, covers the file exactly once.
    #[test]
    fn the_font_file_has_no_gap() {
        let file: Vec<u8> = vec![0; FONT_SIZE];
        let font = Font::new(&file).unwrap();
        let start = file.as_ptr().addr();
        let mut used = vec![0u8; FONT_SIZE];
        let mut mark = |glyph: &[u8]| {
            let at = glyph.as_ptr().addr() - start;
            used[at..at + glyph.len()].iter_mut().for_each(|count| *count += 1);
        };
        for code in 0..=255 {
            mark(font.half_8(code));
            mark(font.half_16(code));
        }
        for jis in 0..=0xFFFF {
            for right in [false, true] {
                if let Some(glyph) = font.full_16(jis, right) {
                    mark(glyph);
                }
            }
        }
        assert!(used.iter().all(|count| *count == 1));
        assert!(Font::new(&file[1..]).is_none());
    }

    #[test]
    fn writing_stops_at_the_end_of_a_row() {
        let mut text = TextLayer::new(80, 25);
        text.write(1, 78, b"abc", 0xE1);
        text.write(25, 0, b"x", 0xE1);
        assert_eq!(text.cells[159].word, u16::from(b'b'));
        assert_eq!(text.cells[160], Cell::default());
        assert_eq!(text.rows().count(), 25);
    }
}
