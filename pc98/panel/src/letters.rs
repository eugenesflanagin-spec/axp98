// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Letters: from Unicode to the places of a PC-98 font and back, and the art of breaking lines.
//!
//! A letter is one or two columns wide, 8 or 16 points. The width does not depend on the font, so another font never
//! changes the layout.

use std::sync::OnceLock;

/// 94 lines with 94 characters; `tools/make_jis_table.py` writes it.
const JIS: &str = include_str!("jis.txt");

/// Where a character stands in the font.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Place {
    /// A half-width character with its number in the font.
    Half(u8),
    /// A full-width character with its JIS code.
    Full(u16),
    /// The font has no place for it. It is drawn as a box.
    Nowhere,
}

/// Accented letters are shown without the accent, because the font has only the plain ones.
const PLAIN: &str = "ÀAÁAÂAÃAÄAÅAĀAĂAĄAÇCĆCČCĎDĐDÈEÉEÊEËEĒEĖEĘEĚEĞGĢGÌIÍIÎIÏIĪIĮIİIŁLĹLĽLÑNŃNŇNÒOÓOÔOÕOÖOØOŌOŐOŔRŘRŚSŞSŠSȘSŢTŤT\
ȚTÙUÚUÛUÜUŪUŮUŰUŲUÝYŸYŹZŻZŽZàaáaâaãaäaåaāaăaąaçcćcčcďdđdèeéeêeëeēeėeęeěeğgģgìiíiîiïiīiįiıiłlĺlľlñnńnňnòoóoôo\
õoöoøoōoőoŕrřrśsşsšsșsßsţtťtțtùuúuûuüuūuůuűuųuýyÿyźzżzžz";

/// The place of a character.
pub fn place(letter: char) -> Place {
    match letter {
        ' '..='~' => return Place::Half(letter as u8),
        '｡'..='ﾟ' => return Place::Half((letter as u32 - '｡' as u32) as u8 + 0xA1),
        '\u{A0}' => return Place::Half(b' '),
        '¥' => return Place::Half(b'\\'),
        '‘' | '’' => return Place::Half(b'\''),
        '“' | '”' => return Place::Half(b'"'),
        '\u{2010}'..='\u{2013}' => return Place::Half(b'-'),
        _ => {}
    }
    // Two standards write these characters in two ways.
    let letter = match letter {
        '\u{301C}' => '～',
        '\u{2212}' => '－',
        '\u{2016}' => '∥',
        '\u{2014}' => '―',
        '¢' => '￠',
        '£' => '￡',
        '¬' => '￢',
        other => other,
    };
    if let Ok(at) = by_letter().binary_search_by_key(&letter, |(known, _)| *known) {
        return Place::Full(by_letter()[at].1);
    }
    let mut pairs = PLAIN.chars();
    while let (Some(accented), Some(plain)) = (pairs.next(), pairs.next()) {
        if accented == letter {
            return Place::Half(plain as u8);
        }
    }
    Place::Nowhere
}

/// Every character of the table with its JIS code, sorted. A character that occurs twice has the lower code.
fn by_letter() -> &'static [(char, u16)] {
    static TABLE: OnceLock<Vec<(char, u16)>> = OnceLock::new();
    TABLE.get_or_init(|| {
        let mut all: Vec<(char, u16)> = JIS
            .lines()
            .zip(0x21u16..)
            .flat_map(|(line, first)| line.chars().zip(0x21u16..).map(move |(c, second)| (c, first << 8 | second)))
            .filter(|(letter, _)| *letter != '.')
            .collect();
        all.sort_unstable();
        all.dedup_by_key(|(letter, _)| *letter);
        all
    })
}

/// The character with a JIS code, `None` when there is none.
pub fn from_jis(jis: u16) -> Option<char> {
    static TABLE: OnceLock<Vec<char>> = OnceLock::new();
    let table = TABLE.get_or_init(|| JIS.chars().filter(|c| *c != '\n').collect());
    let [first, second] = jis.to_be_bytes().map(|byte| usize::from(byte).checked_sub(0x21));
    let at = first? * 94 + second.filter(|column| *column < 94)?;
    table.get(at).copied().filter(|letter| *letter != '.')
}

/// The character for a half-width place of the font: ASCII or katakana. Line pieces and other signs are `None`.
pub fn from_half(code: u8) -> Option<char> {
    match code {
        b' '..=b'~' => Some(char::from(code)),
        0xA1..=0xDF => char::from_u32('｡' as u32 + u32::from(code) - 0xA1),
        _ => None,
    }
}

/// Columns that a character takes: 1 or 2.
pub fn columns(letter: char) -> usize {
    match place(letter) {
        Place::Half(_) => 1,
        Place::Full(_) => 2,
        Place::Nowhere if letter < '\u{1100}' => 1,
        Place::Nowhere => 2,
    }
}

/// Columns that a text takes.
pub fn width(text: &str) -> usize {
    text.chars().map(columns).sum()
}

/// Makes one good line out of a name: no control characters, no spaces at the ends, and a kana with a separate voice
/// mark, as some systems write file names, becomes one character.
pub fn tidy(text: &str) -> String {
    let mut out = String::new();
    for letter in text.chars() {
        let shift = match letter {
            '\u{3099}' => 1,
            '\u{309A}' => 2,
            _ => 0,
        };
        let voiced = |kana: char| match (kana, shift) {
            ('う', 1) => Some('ゔ'),
            ('ウ', 1) => Some('ヴ'),
            ('か'..='と' | 'カ'..='ト', 1) | ('は'..='ほ' | 'ハ'..='ホ', _) => char::from_u32(
                kana as u32 + shift,
            )
            .filter(|c| {
                "がぎぐげござじずぜぞだぢづでどばびぶべぼぱぴぷぺぽガギグゲゴザジズゼゾダヂヅデドバビブベボパピプペポ"
                    .contains(*c)
            }),
            _ => None,
        };
        if shift != 0 {
            if let Some(letter) = out.chars().next_back().and_then(voiced) {
                out.pop();
                out.push(letter);
            }
        } else if letter.is_control()
            || matches!(letter, '\u{200B}'..='\u{200F}' | '\u{202A}'..='\u{202E}' | '\u{FEFF}')
        {
            out.push(' ');
        } else {
            out.push(letter);
        }
    }
    out.trim().to_owned()
}

/// Cuts a text that is too long and puts "…" at its end.
pub fn cut(text: &str, room: usize) -> String {
    if width(text) <= room {
        return text.to_owned();
    }
    let mut out = String::new();
    let mut used = 2;
    for letter in text.chars() {
        used += columns(letter);
        if used > room {
            break;
        }
        out.push(letter);
    }
    if room >= 2 {
        out.push('…');
    }
    out
}

/// These never begin a line.
const NOT_FIRST: &str =
    "、。，．・：；？！゛゜ヽヾゝゞ々ー）〕］｝〉》」』】…‥ぁぃぅぇぉっゃゅょァィゥェォッャュョヵヶ,.:;?!)]}%";
/// These never end a line.
const NOT_LAST: &str = "（〔［｛〈《「『【([{";

/// Breaks a text into lines of at most `room` columns. It breaks at spaces and between Japanese characters, and keeps
/// the line breaks of the text.
pub fn wrap(text: &str, room: usize) -> Vec<String> {
    let mut lines = Vec::new();
    for paragraph in text.split('\n') {
        let letters: Vec<char> = paragraph.chars().collect();
        let mut start = 0;
        loop {
            let mut used = 0;
            let fits = letters[start..].iter().take_while(|c| {
                used += columns(**c);
                used <= room
            });
            let end = start + fits.count().max(1);
            if end >= letters.len() {
                lines.push(letters[start..].iter().collect::<String>().trim_end().to_owned());
                break;
            }
            let good = |at: &usize| {
                let (before, after) = (letters[*at - 1], letters[*at]);
                before == ' '
                    || after == ' '
                    || (columns(before) == 2 || columns(after) == 2)
                        && !NOT_LAST.contains(before)
                        && !NOT_FIRST.contains(after)
            };
            let stop = (start + 1..=end).rev().find(good).unwrap_or(end);
            lines.push(letters[start..stop].iter().collect::<String>().trim_end().to_owned());
            start = stop;
            while letters.get(start) == Some(&' ') {
                start += 1;
            }
            if start >= letters.len() {
                break;
            }
        }
    }
    lines
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_table_goes_both_ways() {
        assert_eq!(JIS.lines().count(), 94);
        assert!(JIS.lines().all(|line| line.chars().count() == 94));
        for (letter, code) in [('亜', 0x3021), ('あ', 0x2422), ('　', 0x2121), ('熙', 0x7426), ('①', 0x2D21)] {
            assert_eq!(place(letter), Place::Full(code), "{letter}");
            assert_eq!(from_jis(code), Some(letter));
        }
        for (letter, code) in by_letter() {
            assert_eq!(from_jis(*code), Some(*letter));
        }
        for nothing in [0x2120, 0x217F, 0x2921, 0x7F21, 0, 0xFFFF] {
            assert_eq!(from_jis(nothing), None, "{nothing:x}");
        }
    }

    #[test]
    fn half_width_places() {
        assert_eq!(place('A'), Place::Half(0x41));
        assert_eq!(place('ｱ'), Place::Half(0xB1));
        assert_eq!(place('ﾟ'), Place::Half(0xDF));
        assert_eq!(place('é'), Place::Half(b'e'));
        assert_eq!(place('Ž'), Place::Half(b'Z'));
        assert_eq!(place('😀'), Place::Nowhere);
        assert_eq!(from_half(0xB1), Some('ｱ'));
        assert_eq!(from_half(0x95), None);
        for code in 0..=255 {
            if let Some(letter) = from_half(code) {
                assert_eq!(place(letter), Place::Half(code));
            }
        }
    }

    #[test]
    fn names_become_one_good_line() {
        assert_eq!(tidy(" デ\u{3099}ータ\n\u{202E}x "), "データ  x");
        assert_eq!(tidy("テ\u{3099}ィスク ハ\u{309A} ア\u{3099}"), "ディスク パ ア");
        assert_eq!(tidy("カ\u{309A}"), "カ");
    }

    #[test]
    fn long_texts_are_cut() {
        assert_eq!(cut("Disk", 4), "Disk");
        assert_eq!(cut("Disks", 4), "Di…");
        assert_eq!(cut("ディスク", 7), "ディ…");
        assert_eq!(cut("ディスク", 1), "");
        assert_eq!(width("ディスク 1"), 10);
    }

    #[test]
    fn lines_break_where_they_may() {
        assert_eq!(wrap("one two three", 7), ["one two", "three"]);
        assert_eq!(wrap("one  two", 4), ["one", "two"]);
        assert_eq!(wrap("a\n\nb", 9), ["a", "", "b"]);
        assert_eq!(wrap("Donaudampfschiff", 6), ["Donaud", "ampfsc", "hiff"]);
        // A full stop does not begin a line, and an opening bracket does not end one.
        assert_eq!(wrap("これはです。次", 10), ["これはで", "す。次"]);
        assert_eq!(wrap("これは「次」", 8), ["これは", "「次」"]);
        assert_eq!(wrap("", 8), [""]);
        for room in 1..20 {
            for line in wrap("Disk 3 をドライブ 1 に入れてください。(ディスク「3」)", room) {
                assert!(width(&line) <= room.max(2), "{room}: {line}");
            }
        }
    }
}
