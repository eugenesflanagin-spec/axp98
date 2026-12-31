// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Reads the text screen of the program: as Unicode text, and for the name of a disk that it asks for.

use pc98_contract::text::{Glyph, TextLayer};

use crate::letters::{from_half, from_jis};

/// The rows of the text screen as Unicode text without spaces at the end.
///
/// Programs mark the right half of a kanji in different ways, so the place after a left half is taken as its right
/// half, whatever stands there. Line pieces and unknown signs become spaces.
pub fn lines(layer: &TextLayer) -> Vec<String> {
    let line = |row: &[pc98_contract::text::Cell]| {
        let mut line = String::new();
        let mut cells = row.iter();
        while let Some(cell) = cells.next() {
            let (letter, wide) = match cell.glyph() {
                Glyph::Half(code) => (from_half(code), false),
                // The rows 9 to 11 of the font hold half-width characters.
                Glyph::Left(jis) | Glyph::Right(jis) => match jis.to_be_bytes() {
                    [0x29, code] => (from_half(code), false),
                    [0x2A, code] => (from_half(code | 0x80), false),
                    [0x2B, _] => (None, false),
                    _ => (from_jis(jis), true),
                },
            };
            line.push(letter.unwrap_or(' '));
            if wide {
                cells.next();
            }
        }
        line.truncate(line.trim_end().len());
        line
    };
    layer.rows().map(line).collect()
}

/// Words for a disk. The Japanese ones can also stand behind the number.
const WORDS: [(&str, bool); 6] = [
    ("disk", false),
    ("disc", false),
    ("diskette", false),
    ("ディスク", true),
    ("ディスケット", true),
    ("フロッピー", true),
];

/// Full-width letters and digits as ASCII, one space for a full-width one, and the katakana of the word "disk" in
/// their usual form.
fn plain(text: &str) -> Vec<char> {
    let text = text.replace("ﾃﾞｨｽｸ", "ディスク").replace("ﾃﾞｲｽｸ", "ディスク").replace("デイスク", "ディスク");
    let ascii = |letter: char| match letter {
        '！'..='～' => char::from_u32(letter as u32 - '！' as u32 + 0x21).unwrap_or(letter),
        '　' => ' ',
        other => other,
    };
    text.chars().map(ascii).collect()
}

/// A disk in the words of a program or of a label: "disk 3" or "disk B".
#[derive(Debug, Clone, PartialEq, Eq)]
enum Mark {
    Number(u32),
    Letter(char),
}

/// Every disk that a text names, with the words in which it does so.
fn marks(text: &str) -> Vec<(Mark, String)> {
    let text = plain(text);
    let starts = |at: usize, word: &str| {
        let mut letters = text[at..].iter().map(char::to_ascii_lowercase);
        word.chars().all(|letter| letters.next() == Some(letter))
    };
    let mut found = Vec::new();
    for at in 0..text.len() {
        // The longest word that begins here, and not in the middle of an English word.
        let word = WORDS.iter().filter(|(word, _)| starts(at, word)).max_by_key(|(word, _)| word.len());
        let Some((word, japanese)) = word else { continue };
        if !japanese && at > 0 && text[at - 1].is_ascii_alphabetic() {
            continue;
        }
        let end = at + word.chars().count();
        if let Some((mark, end)) = mark_after(&text, end) {
            found.push((mark, text[at..end].iter().collect()));
        } else if *japanese && let Some((mark, start)) = mark_before(&text, at) {
            found.push((mark, text[start..end].iter().collect()));
        }
    }
    found
}

/// The mark that follows the word, and where it ends: "disk 3", "disk No. 3", "disk #3", "ディスクＢ".
fn mark_after(text: &[char], end: usize) -> Option<(Mark, usize)> {
    let skip = |at: usize, signs: &str| at + text[at..].iter().take_while(|c| signs.contains(**c)).count();
    let mut at = skip(end, " -:#");
    if text[at..].starts_with(&['N', 'o']) || text[at..].starts_with(&['N', 'O']) {
        at = skip(at + 2, " .");
    }
    let digits = text[at..].iter().take_while(|c| c.is_ascii_digit()).count();
    let stop = at + digits.max(1);
    let next = text.get(stop).copied().unwrap_or(' ');
    if digits > 0 {
        // Not a number of disks and not a size: "disk 2HD", "disk 1.2 MB", "ディスク2枚". But "ディスク2枚目" is one.
        let size = next == '.' && text.get(stop + 1).is_some_and(char::is_ascii_digit);
        let counted = next == '枚' && text.get(stop + 1) != Some(&'目');
        if next.is_ascii_alphanumeric() || size || counted {
            return None;
        }
        let number: u32 = text[at..stop].iter().collect::<String>().parse().ok()?;
        return (1..=999).contains(&number).then_some((Mark::Number(number), stop));
    }
    let letter = *text.get(at)?;
    // Only a capital letter that stands alone: not "disk a", "disk ERROR", "disk I/O".
    let alone = !next.is_ascii_alphanumeric() && !matches!(next, '/' | '\'' | ':');
    (letter.is_ascii_uppercase() && alone).then_some((Mark::Letter(letter), stop))
}

/// The mark before a Japanese word, and where it begins: "Ｂディスク", "3枚目のディスク".
fn mark_before(text: &[char], at: usize) -> Option<(Mark, usize)> {
    let mut end = at;
    for words in [&['枚', '目', 'の'][..], &['番', 'の'], &['番']] {
        if text[..at].ends_with(words) {
            end = at - words.len();
            break;
        }
    }
    let start = end - text[..end].iter().rev().take_while(|c| c.is_ascii_alphanumeric()).count();
    let word: String = text[start..end].iter().collect();
    match word.parse::<u32>() {
        Ok(number) if (1..=999).contains(&number) => Some((Mark::Number(number), start)),
        _ => match *word.as_bytes() {
            [letter @ b'A'..=b'Z'] => Some((Mark::Letter(char::from(letter)), start)),
            _ => None,
        },
    }
}

/// A label with at least this many characters is looked for on the screen as it is.
const LONG_LABEL: usize = 5;

/// The disks that the text on the screen names, each with the words. `disks` are number and label of every disk.
///
/// A label that names itself, such as "Game (Disk B)", decides. Otherwise the number counts, and A is disk 1.
pub fn named(lines: &[String], disks: &[(u32, &str)]) -> Vec<(u32, String)> {
    let of_labels: Vec<_> = disks.iter().map(|(_, label)| marks(label).pop().map(|(mark, _)| mark)).collect();
    let speaking = of_labels.iter().any(Option::is_some);
    let mut found: Vec<(u32, String)> = Vec::new();
    let mut add = |number: u32, words: String| {
        if found.iter().all(|(known, _)| *known != number) {
            found.push((number, words));
        }
    };
    for line in lines {
        for (mark, words) in marks(line) {
            for ((number, _), label) in disks.iter().zip(&of_labels) {
                let same = match (label, &mark) {
                    (Some(label), mark) => label == mark,
                    (None, _) if speaking => false,
                    (None, Mark::Number(wanted)) => wanted == number,
                    (None, Mark::Letter(letter)) => *letter as u32 - 'A' as u32 + 1 == *number,
                };
                if same {
                    add(*number, words.clone());
                }
            }
        }
        let line: String = plain(line).iter().collect();
        for (number, label) in disks {
            let label: String = plain(label).iter().collect();
            if label.chars().count() >= LONG_LABEL && line.contains(&label) {
                add(*number, label);
            }
        }
    }
    found
}

#[cfg(test)]
mod tests {
    use super::*;
    use pc98_contract::text::Cell;

    fn numbers(line: &str, labels: &[&str]) -> Vec<u32> {
        let disks: Vec<_> = (1..).zip(labels.iter().copied()).collect();
        named(&[line.to_owned()], &disks).into_iter().map(|(number, _)| number).collect()
    }

    #[test]
    fn text_with_both_ways_of_marking_the_right_half() {
        let mut layer = TextLayer::new(80, 2);
        layer.write(0, 0, b"A>\xB1", 0xE1);
        for (column, right) in [(4, true), (6, false)] {
            layer.cells[column].word = Cell::full(0x3021, false);
            layer.cells[column + 1].word = Cell::full(0x3021, right);
        }
        layer.cells[80].word = Cell::full(0x2941, false);
        layer.cells[81].word = Cell::full(0x2A31, false);
        layer.cells[82].word = Cell::full(0x2B21, false);
        layer.cells[83].word = 0x95;
        layer.cells[84].word = u16::from(b'!');
        assert_eq!(lines(&layer), ["A>ｱ 亜亜", "Aｱ  !"]);
    }

    #[test]
    fn a_kanji_at_the_end_of_a_row() {
        let mut layer = TextLayer::new(40, 1);
        layer.cells[39].word = Cell::full(0x3021, false);
        assert_eq!(lines(&layer)[0].chars().last(), Some('亜'));
    }

    #[test]
    fn numbers_and_letters_name_disks() {
        let plain = ["One", "Two", "Three"];
        for line in [
            "Insert disk 3 into drive 1.",
            "DISK3",
            "Please insert Disk No.3",
            "disk #3 of 5",
            "ディスク３を入れてください",
            "ディスク3枚目",
            "３枚目のディスクを入れて",
            "ﾃﾞｨｽｸ3 ｦ ｲﾚﾃｸﾀﾞｻｲ",
            "Ｃディスクをドライブ２に入れてください",
            "INSERT DISK C",
            "３番ディスク",
            "フロッピー　３",
        ] {
            assert_eq!(numbers(line, &plain), [3], "{line}");
        }
        for line in [
            "disk error",
            "DISK ERROR",
            "Disk I/O error",
            "insert the disk a second time",
            "INSERT A DISK",
            "1.2MB disk 2HD",
            "disk 1.2MB",
            "ディスク３枚組",
            "drive 3",
            "asterdisk 3",
            "disk 0",
            "disk 99999999999",
            "",
        ] {
            assert_eq!(numbers(line, &plain), [0; 0], "{line}");
        }
        assert_eq!(numbers("Put disk 1 into drive 1 and disk 2 into drive 2", &plain), [1, 2]);
    }

    #[test]
    fn labels_decide() {
        let letters = ["Game (Disk A)", "Game (Disk B)", "User"];
        assert_eq!(numbers("Insert disk B", &letters), [2]);
        assert_eq!(numbers("Insert disk 3", &letters), [0; 0]);
        // A label can stand on the screen itself.
        let names = ["システムディスク", "シナリオディスク", "User Disk"];
        assert_eq!(numbers("シナリオディスクを入れてください", &names), [2]);
        assert_eq!(numbers("Insert the User Disk", &names), [3]);
        // The numbers of the labels, not the order of the list.
        assert_eq!(numbers("ディスク１", &["Disk 2", "Disk 1"]), [2]);
    }

    #[test]
    fn the_words_are_kept() {
        let disks = [(1, "a"), (2, "b")];
        assert_eq!(named(&["  Insert Disk ２ now".into()], &disks), [(2, "Disk 2".to_owned())]);
        assert_eq!(named(&["Ｂディスク".into()], &disks), [(2, "Bディスク".to_owned())]);
    }
}
