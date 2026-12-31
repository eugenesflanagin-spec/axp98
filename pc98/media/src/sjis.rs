// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! The one table between Unicode and Shift-JIS for the whole PC-98 half: names of files, labels of disks, text that
//! is copied from the screen or pasted into a program.
//!
//! `rows.txt` holds the characters. `tools/make_rows.py` makes it and compares it with two other converters. The
//! table follows code page 932 with these differences:
//!
//! - The extension kanji of NEC and IBM are written with the codes ED40h to EEFCh. Windows prefers FA40h to FC4Bh for
//!   them, but the PC-98 has no characters there.
//! - Rows 9 to 11, the half-width characters with two bytes, can be read. When text is written, they are only used for
//!   the lines that have no other code.
//! - Some characters have two forms in Unicode, for example the wave dash. Both are understood when text is written.

use std::{collections::HashMap, sync::OnceLock};

use pc98_contract::text::{jis_from_shift_jis, shift_jis_from_jis};

const ROWS: &str = include_str!("rows.txt");
const COLUMNS: usize = 94;
/// Rows 1 to 92, as many as the font file has.
const ROW_COUNT: usize = 92;
const NONE: char = char::REPLACEMENT_CHARACTER;

/// Characters that mean the same as one in the table: the forms that other systems use, then ours.
const SAME: [(char, char); 13] = [
    ('\u{301C}', '\u{FF5E}'), // wave dash
    ('\u{2212}', '\u{FF0D}'), // minus
    ('\u{2016}', '\u{2225}'), // double vertical line
    ('\u{2014}', '\u{2015}'), // long dash
    ('\u{00A2}', '\u{FFE0}'), // cent
    ('\u{00A3}', '\u{FFE1}'), // pound
    ('\u{00AC}', '\u{FFE2}'), // not
    ('\u{00A6}', '\u{FFE4}'), // broken bar
    ('\u{00C5}', '\u{212B}'), // A with ring
    ('\u{00B7}', '\u{30FB}'), // middle dot
    ('\u{00A5}', '\\'),       // yen, which is what a PC-98 shows for this code
    ('\u{203E}', '~'),        // overline, the same
    ('\u{00A0}', ' '),        // space without a line break
];

/// A letter and the same letter with the mark for a voiced sound. macOS stores such names in two pieces.
const VOICED: &str = "かがきぎくぐけげこごさざしじすずせぜそぞただちぢつづてでとどはばひびふぶへべほぼゝゞ\
                      カガキギクグケゲコゴサザシジスズセゼソゾタダチヂツヅテデトドハバヒビフブヘベホボウヴヽヾ";
/// The same for the mark of a half-voiced sound.
const HALF_VOICED: &str = "はぱひぴふぷへぺほぽハパヒピフプヘペホポ";

struct Table {
    /// Row by row, 94 characters each; [`NONE`] where there is no character.
    characters: Vec<char>,
    codes: HashMap<char, [u8; 2]>,
}

fn table() -> &'static Table {
    static TABLE: OnceLock<Table> = OnceLock::new();
    TABLE.get_or_init(|| {
        let mut characters = vec![NONE; ROW_COUNT * COLUMNS];
        let mut codes = HashMap::new();
        for line in ROWS.lines() {
            let (row, letters) = line.split_once(' ').expect("rows.txt has a number and a space on each line");
            let row: usize = row.parse().expect("rows.txt begins each line with a number");
            for (column, letter) in letters.chars().enumerate().filter(|(_, letter)| *letter != NONE) {
                characters[(row - 1) * COLUMNS + column] = letter;
                let jis = ((row + 0x20) << 8 | (column + 0x21)) as u16;
                let code = shift_jis_from_jis(jis).expect("rows.txt has no rows outside the character set");
                codes.entry(letter).or_insert(code); // the first place counts: row 2 before row 13 before row 92
            }
        }
        Table { characters, codes }
    })
}

/// The character with this JIS code, for example 3021h for the first kanji.
///
/// Rows 9 to 11 hold half-width characters: 9 the letters 21h to 7Eh, 10 the katakana, 11 lines. (Their order was
/// read in the font script of PC98_Open_BIOS by Elrinth, 0BSD.)
pub fn from_jis(jis: u16) -> Option<char> {
    let [first, second] = jis.to_be_bytes();
    let row = usize::from(first).checked_sub(0x20).filter(|row| (1..=ROW_COUNT).contains(row))?;
    let column = usize::from(second).checked_sub(0x21).filter(|column| *column < COLUMNS)?;
    match (row, second) {
        (9, _) => half(second),
        (10, 0x21..=0x5F) => half(second + 0x80),
        // Unicode has these lines in the same order as NEC.
        (11, 0x24..=0x6F) => char::from_u32(0x2500 + u32::from(second - 0x24)),
        (11, 0x21) => Some(' '),
        _ => Some(table().characters[(row - 1) * COLUMNS + column]).filter(|letter| *letter != NONE),
    }
}

/// The character for one byte of Shift-JIS: a letter, a control code or a half-width katakana.
pub fn half(byte: u8) -> Option<char> {
    match byte {
        0..=0x7F => Some(char::from(byte)),
        0xA1..=0xDF => char::from_u32(0xFF61 + u32::from(byte - 0xA1)),
        _ => None,
    }
}

/// True for the first byte of a character with two bytes.
pub fn is_lead(byte: u8) -> bool {
    matches!(byte, 0x81..=0x9F | 0xE0..=0xFC)
}

/// True for a byte that can be the second one of a character with two bytes.
pub fn is_trail(byte: u8) -> bool {
    matches!(byte, 0x40..=0x7E | 0x80..=0xFC)
}

/// One piece of a text in Shift-JIS.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Piece<'a> {
    /// A character.
    Letter(char),
    /// One or two bytes without a character, for example one that the user drew.
    Unknown(&'a [u8]),
}

/// Takes a text in Shift-JIS apart. Together the pieces cover every byte.
pub fn pieces(mut bytes: &[u8]) -> impl Iterator<Item = Piece<'_>> {
    std::iter::from_fn(move || {
        let (&first, rest) = bytes.split_first()?;
        if is_lead(first)
            && let Some(&second) = rest.first()
            && is_trail(second)
        {
            let (pair, rest) = bytes.split_at(2);
            bytes = rest;
            let letter = jis_from_shift_jis(first, second).and_then(from_jis);
            return Some(letter.map_or(Piece::Unknown(pair), Piece::Letter));
        }
        let (one, rest) = bytes.split_at(1);
        bytes = rest;
        Some(half(first).map_or(Piece::Unknown(one), Piece::Letter))
    })
}

/// Text from Shift-JIS. Bytes without a character become U+FFFD.
pub fn decode(bytes: &[u8]) -> String {
    pieces(bytes)
        .map(|piece| match piece {
            Piece::Letter(letter) => letter,
            Piece::Unknown(_) => NONE,
        })
        .collect()
}

/// A character in Shift-JIS.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Code {
    /// One byte.
    Half(u8),
    /// Two bytes.
    Full([u8; 2]),
}

impl Code {
    /// Its bytes.
    pub fn bytes(&self) -> &[u8] {
        match self {
            Code::Half(byte) => std::slice::from_ref(byte),
            Code::Full(pair) => pair,
        }
    }
}

/// The code for a character. `None` when a PC-98 has no such character.
pub fn encode(letter: char) -> Option<Code> {
    let letter = SAME.iter().find(|(other, _)| *other == letter).map_or(letter, |(_, ours)| *ours);
    match letter {
        '\0'..='\x7F' => Some(Code::Half(letter as u8)),
        '\u{FF61}'..='\u{FF9F}' => Some(Code::Half((letter as u32 - 0xFF61 + 0xA1) as u8)),
        _ => {
            let line = || match letter {
                '\u{2500}'..='\u{254B}' => shift_jis_from_jis(0x2B24 + (letter as u32 - 0x2500) as u16),
                _ => None,
            };
            table().codes.get(&letter).copied().or_else(line).map(Code::Full)
        }
    }
}

/// Text in Shift-JIS, and how many characters had to be replaced by `instead`.
pub fn encode_text(text: &str, instead: u8) -> (Vec<u8>, usize) {
    let (mut out, mut missing) = (Vec::with_capacity(text.len()), 0);
    for letter in compose(text).chars() {
        match encode(letter) {
            Some(code) => out.extend_from_slice(code.bytes()),
            None => {
                out.push(instead);
                missing += 1;
            }
        }
    }
    (out, missing)
}

/// Joins a kana and a sound mark that follows it as a character of its own.
pub fn compose(text: &str) -> String {
    let mut out = String::with_capacity(text.len());
    for letter in text.chars() {
        let pairs = match letter {
            '\u{3099}' => VOICED,
            '\u{309A}' => HALF_VOICED,
            _ => {
                out.push(letter);
                continue;
            }
        };
        let joined = out.chars().next_back().and_then(|before| {
            let mut letters = pairs.chars();
            while let (Some(plain), Some(marked)) = (letters.next(), letters.next()) {
                if plain == before {
                    return Some(marked);
                }
            }
            None
        });
        match joined {
            Some(marked) => {
                out.pop();
                out.push(marked);
            }
            // The mark as a character of its own.
            None => out.push(if letter == '\u{3099}' { '゛' } else { '゜' }),
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_line_of_the_table_is_whole() {
        let mut before = 0;
        for line in ROWS.lines() {
            let (row, letters) = line.split_once(' ').unwrap();
            let row: usize = row.parse().unwrap();
            assert!(row > before && row <= ROW_COUNT && !(9..=12).contains(&row), "row {row}");
            assert_eq!(letters.chars().count(), COLUMNS, "row {row}");
            before = row;
        }
    }

    #[test]
    fn known_characters() {
        for (bytes, letter) in [
            (&[0x41][..], 'A'),
            (&[0x5C], '\\'),
            (&[0xB1], 'ｱ'),
            (&[0x81, 0x40], '\u{3000}'),
            (&[0x82, 0xA0], 'あ'),
            (&[0x83, 0x5C], 'ソ'), // the second byte is a backslash
            (&[0x88, 0x9F], '亜'),
            (&[0x87, 0x40], '①'),
            (&[0xEA, 0xA4], '熙'),
            (&[0xED, 0x40], '纊'),
            (&[0xEE, 0xFC], '＂'),
        ] {
            assert_eq!(decode(bytes), letter.to_string());
            assert_eq!(encode(letter).unwrap().bytes(), bytes, "{letter}");
        }
        assert_eq!(encode('é'), None);
        assert_eq!(encode('\u{1F600}'), None);
        assert_eq!(encode(NONE), None);
    }

    /// Every character that can be written is read back as the same one, and every code that is read has a character
    /// that is read again after writing it.
    #[test]
    fn there_and_back() {
        for code in 0..=0x10FFFF {
            if let Some(letter) = char::from_u32(code)
                && let Some(code) = encode(letter)
            {
                let ours = SAME.iter().find(|(other, _)| *other == letter).map_or(letter, |(_, ours)| *ours);
                assert_eq!(decode(code.bytes()), ours.to_string(), "{letter:?}");
            }
        }
        let mut read = 0;
        for jis in 0..=0xFFFF {
            if let Some(letter) = from_jis(jis) {
                read += 1;
                assert!(encode(letter).is_some(), "{jis:04X}");
            }
        }
        assert_eq!(read, table().characters.iter().filter(|letter| **letter != NONE).count() + 94 + 63 + 77);
    }

    #[test]
    fn half_width_characters_with_two_bytes() {
        assert_eq!(from_jis(0x2941), Some('A'));
        assert_eq!(from_jis(0x2A31), Some('ｱ'));
        assert_eq!(from_jis(0x2A60), None);
        assert_eq!(from_jis(0x2B24), Some('─'));
        assert_eq!(from_jis(0x2B27), Some('┃'));
        assert_eq!(from_jis(0x2B30), Some('┌'));
        assert_eq!(from_jis(0x2B6F), Some('╋'));
        assert_eq!(from_jis(0x2B70), None);
        assert_eq!(from_jis(0x2C24), None);
        assert_eq!(encode('─'), Some(Code::Full([0x84, 0x9F])));
        assert_eq!(encode('┄'), Some(Code::Full([0x86, 0x47])));
    }

    #[test]
    fn other_forms_of_a_character() {
        for (text, wanted) in [
            ("\u{301C}", &[0x81, 0x60][..]),
            ("～", &[0x81, 0x60]),
            ("か\u{3099}", &[0x82, 0xAA]),
            ("ハ\u{309A}", &[0x83, 0x70]),
            ("ア\u{3099}", &[0x83, 0x41, 0x81, 0x4A]),
            ("\u{3099}", &[0x81, 0x4A]),
            ("¥", b"\\"),
        ] {
            assert_eq!(encode_text(text, b'_'), (wanted.to_vec(), 0), "{text}");
        }
        assert_eq!(encode_text("aéb", b'_'), (b"a_b".to_vec(), 1));
    }

    #[test]
    fn broken_text() {
        assert_eq!(decode(&[0x82]), "\u{FFFD}");
        assert_eq!(decode(&[0x82, 0x20, 0x41]), "\u{FFFD} A");
        assert_eq!(decode(&[0xFA, 0x40, 0x41]), "\u{FFFD}A");
        let all: Vec<u8> = (0..=255).flat_map(|one| (0..=255).flat_map(move |two| [one, two])).collect();
        let length: usize = pieces(&all)
            .map(|piece| match piece {
                Piece::Letter(letter) => encode(letter).unwrap().bytes().len(),
                Piece::Unknown(bytes) => bytes.len(),
            })
            .sum();
        // Half-width characters with two bytes become shorter, everything else keeps its length.
        assert!(length <= all.len());
        assert_eq!(pieces(&[0xEB, 0x9F]).next(), Some(Piece::Unknown(&[0xEB, 0x9F])));
    }
}
