// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Names of files: from the computer to DOS and back.
//!
//! DOS has eight characters and an ending of three, in Shift-JIS and in capital letters. A name of the computer that
//! does not fit is shortened. Which name became which is remembered in a table, so a file keeps its DOS name although
//! other files come and go, and so a changed file finds back to its own name.
//!
//! A program can also give a file a name that DOS does not allow, for example with a space in it, or one with
//! characters that only this PC-98 has. Such a name cannot be told from the name on the computer, so the table
//! remembers it too.

use std::{
    collections::{BTreeMap, HashMap, HashSet},
    ffi::{OsStr, OsString},
    os::unix::ffi::{OsStrExt, OsStringExt},
    path::{Component, Path, PathBuf},
};

use pc98_contract::json::{self, Value};

use crate::{
    error::{Kind, MediaError, Result},
    sjis::{self, Code, Piece},
};

/// Stands for a character that DOS does not allow or Shift-JIS does not have.
const INSTEAD: u8 = b'_';
/// The version of the table.
const FORMAT: f64 = 1.0;
/// Names that DOS takes for a device, whatever their ending is.
const DEVICES: [&str; 13] =
    ["CON", "PRN", "AUX", "NUL", "CLOCK$", "COM1", "COM2", "COM3", "COM4", "LPT1", "LPT2", "LPT3", "EMMXXXX0"];

/// A name of DOS: `NAME.EXT` in Shift-JIS, or `NAME` without an ending.
pub type DosName = Vec<u8>;

fn is_allowed(byte: u8) -> bool {
    matches!(byte, b'A'..=b'Z' | b'0'..=b'9' | 0xA1..=0xDF) || b"!#$%&'()-@^_`{}~".contains(&byte)
}

/// True for a name that DOS can have.
pub fn is_dos_name(name: &[u8]) -> bool {
    let (base, ending) = split(name);
    let good = |part: &[u8]| {
        sjis::pieces(part).all(|piece| match piece {
            Piece::Letter(letter) if u32::from(letter) < 0x80 => is_allowed(letter as u8),
            Piece::Letter(_) => true,
            Piece::Unknown(bytes) => bytes.len() == 2,
        })
    };
    (1..=8).contains(&base.len())
        && ending.is_none_or(|ending| (1..=3).contains(&ending.len()) && good(ending))
        && good(base)
        && !is_device(base)
}

/// True for a name that a directory can hold and that is read from it as the same name. These are more than DOS allows:
/// a program can write what it likes.
pub(crate) fn is_entry_name(name: &[u8]) -> bool {
    let (base, ending) = split(name);
    if !(1..=8).contains(&base.len()) || ending.is_some_and(|ending| !(1..=3).contains(&ending.len())) {
        return false;
    }
    let mut entry = [0; 32];
    entry[..11].copy_from_slice(&to_entry(name));
    is_file_entry(&entry) && from_entry(&entry) == name
}

/// True for an entry with a name, and not the mark of a deleted file, of the end, or of the folder itself. Nor is it a
/// name when it has control codes in it. A folder that was never cleared has such entries.
pub(crate) fn is_file_entry(entry: &[u8; 32]) -> bool {
    !matches!(entry[0], 0 | 0xE5 | b'.') && entry[1..11].iter().all(|byte| *byte >= b' ')
}

fn is_device(base: &[u8]) -> bool {
    DEVICES.iter().any(|device| device.as_bytes() == base)
}

/// The part before the last point and the part behind it. A point is never the second byte of a character.
fn split(name: &[u8]) -> (&[u8], Option<&[u8]>) {
    match name.iter().rposition(|byte| *byte == b'.') {
        Some(point) => (&name[..point], Some(&name[point + 1..])),
        None => (name, None),
    }
}

/// The eleven bytes in a directory.
pub(crate) fn to_entry(name: &[u8]) -> [u8; 11] {
    let (base, ending) = split(name);
    let mut out = [b' '; 11];
    for (to, from) in out[..8].iter_mut().zip(base) {
        *to = *from;
    }
    for (to, from) in out[8..].iter_mut().zip(ending.unwrap_or_default()) {
        *to = *from;
    }
    // E5h would mark a deleted file.
    if out[0] == 0xE5 {
        out[0] = 0x05;
    }
    out
}

/// The name in an entry of a directory.
pub(crate) fn from_entry(entry: &[u8; 32]) -> DosName {
    let mut raw = [0; 11];
    raw.copy_from_slice(&entry[..11]);
    if raw[0] == 0x05 {
        raw[0] = 0xE5;
    }
    let end = |part: &[u8]| part.iter().rposition(|byte| *byte != b' ').map_or(0, |last| last + 1);
    // A slash would look like the border between two names. No real name has it.
    raw.iter_mut().filter(|byte| **byte == b'/').for_each(|byte| *byte = INSTEAD);
    let mut name = raw[..end(&raw[..8])].to_vec();
    if raw[8..] != *b"   " {
        name.push(b'.');
        name.extend_from_slice(&raw[8..8 + end(&raw[8..])]);
    }
    name
}

/// The characters of a name that fit into `limit` bytes. None is cut in half.
fn cut(codes: &[Code], limit: usize) -> Vec<u8> {
    let mut out = Vec::with_capacity(limit);
    for code in codes {
        if out.len() + code.bytes().len() > limit {
            break;
        }
        out.extend_from_slice(code.bytes());
    }
    out
}

/// A name of the computer in the characters of DOS, with its full length.
struct Wish {
    base: Vec<Code>,
    ending: Vec<Code>,
    /// Nothing is lost except the difference between small and capital letters.
    fits: bool,
}

impl Wish {
    fn new(name: &OsStr) -> Self {
        let mut fits = true;
        let mut codes: Vec<Option<Code>> = Vec::new(); // None is a point
        let mut take = |letter: Option<Code>| match letter {
            Some(Code::Half(b'.')) => codes.push(None),
            Some(Code::Half(byte)) => {
                let byte = byte.to_ascii_uppercase();
                fits &= is_allowed(byte);
                codes.push(Some(Code::Half(if is_allowed(byte) { byte } else { INSTEAD })));
            }
            Some(full) => codes.push(Some(full)),
            None => {
                fits = false;
                codes.push(Some(Code::Half(INSTEAD)));
            }
        };
        match name.to_str() {
            Some(text) => sjis::compose(text).chars().for_each(|letter| take(sjis::encode(letter))),
            // Not UTF-8, so it is the name from an old archive in Shift-JIS.
            None => sjis::pieces(name.as_bytes()).for_each(|piece| match piece {
                Piece::Letter(letter) => take(sjis::encode(letter)),
                Piece::Unknown(&[one, two]) => take(Some(Code::Full([one, two]))),
                Piece::Unknown(_) => take(None),
            }),
        }
        let point = codes.iter().rposition(Option::is_none).filter(|point| (1..codes.len() - 1).contains(point));
        let ending: Vec<Code> = codes.split_off(point.unwrap_or(codes.len())).into_iter().flatten().collect();
        fits &= codes.iter().all(Option::is_some);
        let mut base: Vec<Code> = codes.into_iter().map(|code| code.unwrap_or(Code::Half(INSTEAD))).collect();
        if is_device(&cut(&base, 9)) {
            base.push(Code::Half(INSTEAD));
            fits = false;
        }
        let length = |codes: &[Code]| codes.iter().map(|code| code.bytes().len()).sum::<usize>();
        fits &= (1..=8).contains(&length(&base)) && length(&ending) <= 3;
        Self { base, ending, fits }
    }

    /// The name with `number` behind it, or shortened only.
    fn name(&self, number: Option<usize>) -> DosName {
        let tail = number.map(|number| format!("~{number}")).unwrap_or_default();
        let mut name = cut(&self.base, 8 - tail.len());
        name.extend_from_slice(tail.as_bytes());
        // A shortened name may have become a device.
        if is_device(&name) {
            name.push(INSTEAD);
        }
        let ending = cut(&self.ending, 3);
        if !ending.is_empty() {
            name.push(b'.');
            name.extend(ending);
        }
        name
    }
}

/// The DOS name that a name would get if it were alone.
pub fn dos_name(name: &OsStr) -> DosName {
    Wish::new(name).name(None)
}

/// Gives every name of one folder its own DOS name. The order of the answer is that of `names`.
///
/// `remembered` gives the DOS name of last time. A name that fits as it is gets itself, because programs look for it,
/// unless it had another one: then a program knows the file by that. Next come the remembered names. The others are
/// shortened; when several would become the same, they get `~1`, `~2` and so on. `taken` names are not given to
/// anybody.
pub(crate) fn assign(
    names: &[OsString],
    remembered: impl Fn(&OsStr) -> Option<DosName>,
    taken: &HashSet<DosName>,
) -> Vec<DosName> {
    let wishes: Vec<Wish> = names.iter().map(|name| Wish::new(name)).collect();
    let mut taken = taken.clone();
    let mut given: Vec<Option<DosName>> = vec![None; names.len()];
    let mut order: Vec<usize> = (0..names.len()).collect();
    order.sort_by(|one, two| names[*one].cmp(&names[*two]));
    let last_time: Vec<Option<DosName>> =
        names.iter().map(|name| remembered(name).filter(|name| is_entry_name(name))).collect();
    let give = |given: &mut Vec<Option<DosName>>, taken: &mut HashSet<DosName>, index: usize, name: DosName| {
        if given[index].is_none() && taken.insert(name.clone()) {
            given[index] = Some(name);
        }
    };
    let fitting = || order.iter().copied().filter(|index| wishes[*index].fits);
    let exact = |index: usize| sjis_of(&names[index]).as_deref() == Some(&*wishes[index].name(None));
    let had_another = |index: usize| last_time[index].as_ref().is_some_and(|last| *last != wishes[index].name(None));
    let had_the_same = |index: usize| last_time[index].is_some() && !had_another(index);
    for index in fitting().filter(|index| exact(*index) && !had_another(*index)) {
        give(&mut given, &mut taken, index, wishes[index].name(None));
    }
    for index in fitting().filter(|index| had_the_same(*index)) {
        give(&mut given, &mut taken, index, wishes[index].name(None));
    }
    for index in fitting().filter(|index| !had_another(*index)) {
        give(&mut given, &mut taken, index, wishes[index].name(None));
    }
    for index in order.iter().copied() {
        if let Some(name) = &last_time[index] {
            give(&mut given, &mut taken, index, name.clone());
        }
    }
    for index in fitting() {
        give(&mut given, &mut taken, index, wishes[index].name(None));
    }
    // How many of the rest want the same name?
    let mut wanted: HashMap<DosName, usize> = HashMap::new();
    for index in order.iter().copied().filter(|index| given[*index].is_none()) {
        *wanted.entry(wishes[index].name(None)).or_default() += 1;
    }
    let mut next: HashMap<DosName, usize> = HashMap::new();
    for index in order.iter().copied() {
        if given[index].is_some() {
            continue;
        }
        let alone = wishes[index].name(None);
        if wanted[&alone] == 1 {
            give(&mut given, &mut taken, index, alone.clone());
        }
        let number = next.entry(alone).or_insert(1);
        while given[index].is_none() {
            give(&mut given, &mut taken, index, wishes[index].name(Some(*number)));
            *number += 1;
        }
    }
    given.into_iter().flatten().collect()
}

/// The name in Shift-JIS exactly as it is, if that is possible.
fn sjis_of(name: &OsStr) -> Option<Vec<u8>> {
    match name.to_str() {
        Some(text) => {
            let (bytes, missing) = sjis::encode_text(text, INSTEAD);
            (missing == 0).then_some(bytes)
        }
        None => Some(name.as_bytes().to_vec()),
    }
}

/// The name that a file from DOS gets on the computer. It is a name for one file in every case, never a path and
/// never hidden, whatever a program or a damaged disk wrote.
pub fn host_name(name: &[u8]) -> OsString {
    let (base, ending) = split(name);
    let clean = |part: &[u8]| -> String {
        sjis::decode(part)
            .chars()
            .map(|letter| match letter {
                '/' | '.' | char::REPLACEMENT_CHARACTER => '_',
                letter if letter.is_control() => '_',
                letter => letter,
            })
            .collect()
    };
    let mut out = clean(base);
    if out.is_empty() {
        out.push('_');
    }
    if let Some(ending) = ending.map(clean).filter(|ending| !ending.is_empty()) {
        out.push('.');
        out.push_str(&ending);
    }
    out.into()
}

/// The table of changed names: for each file or folder on the computer, by its path in the folder, its name in DOS.
/// A name is in it when one of the two cannot be told from the other.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct Table(pub(crate) BTreeMap<PathBuf, DosName>);

impl Table {
    /// The DOS name of a file or folder, when it is not simply its own name.
    pub fn dos_name(&self, path: &Path) -> Option<&[u8]> {
        self.0.get(path).map(Vec::as_slice)
    }

    /// How many names are different.
    pub fn len(&self) -> usize {
        self.0.len()
    }

    /// True when every name is the same.
    pub fn is_empty(&self) -> bool {
        self.0.is_empty()
    }

    /// Each changed name.
    pub fn iter(&self) -> impl Iterator<Item = (&Path, &[u8])> {
        self.0.iter().map(|(path, name)| (path.as_path(), name.as_slice()))
    }

    /// Reads the table from its file.
    pub fn read(text: &[u8]) -> Result<Self> {
        let fault = |what: &str| MediaError::damaged(format!("the table of file names cannot be used: {what}"));
        let value = json::parse(text).map_err(|error| fault(&error.to_string()))?;
        let [format, names] = fields(&value, ["format", "names"]).map_err(|what| fault(&what))?;
        if *format != Value::Number(FORMAT) {
            return Err(MediaError::new(Kind::Unsupported, "the table of file names is from another version"));
        }
        let Value::List(items) = names else { return Err(fault("the names are no list")) };
        let mut table = BTreeMap::new();
        for item in items {
            let [file, dos] = fields(item, ["file", "dos"]).map_err(|what| fault(&what))?;
            let path = match file {
                Value::Text(text) => OsString::from(text),
                Value::Bytes(bytes) => OsString::from_vec(bytes.clone()),
                _ => return Err(fault("an entry has no file")),
            };
            let name = match dos {
                Value::Text(text) => from_text(text).filter(|name| is_entry_name(name)),
                _ => None,
            };
            let name = name.ok_or_else(|| fault("an entry has no DOS name"))?;
            let path = PathBuf::from(path);
            if path.as_os_str().is_empty() || !path.components().all(|part| matches!(part, Component::Normal(_))) {
                return Err(fault("an entry leads out of the folder"));
            }
            table.insert(path, name);
        }
        Ok(Self(table))
    }

    /// The table for its file. People may read it.
    pub fn write(&self) -> String {
        let names = self
            .0
            .iter()
            .map(|(path, name)| {
                Value::Object(vec![("file".into(), path.into()), ("dos".into(), Value::Text(to_text(name)))])
            })
            .collect();
        Value::Object(vec![("format".into(), Value::Number(FORMAT)), ("names".into(), Value::List(names))]).pretty()
    }
}

/// The values with these names, when the object has exactly these.
fn fields<'a, const N: usize>(value: &'a Value, names: [&str; N]) -> std::result::Result<[&'a Value; N], String> {
    let Value::Object(fields) = value else { return Err("an object is missing".into()) };
    if let Some((name, _)) = fields.iter().find(|(name, _)| !names.contains(&name.as_str())) {
        return Err(format!("\"{name}\" is not known here"));
    }
    let mut found = [&Value::Null; N];
    for (place, name) in found.iter_mut().zip(names) {
        let field = fields.iter().find(|(known, _)| known.as_str() == name);
        *place = field.map(|(_, value)| value).ok_or_else(|| format!("\"{name}\" is missing"))?;
    }
    Ok(found)
}

/// A DOS name as text. A character that would not come back the same is written as its bytes, `<EB9F>`, and so are
/// these two signs and control codes.
fn to_text(name: &[u8]) -> String {
    let mut out = String::new();
    let raw = |out: &mut String, bytes: &[u8]| {
        out.push('<');
        bytes.iter().for_each(|byte| out.push_str(&format!("{byte:02X}")));
        out.push('>');
    };
    let mut rest = name;
    for piece in sjis::pieces(name) {
        let length = match piece {
            Piece::Letter(letter) => {
                let plain = !letter.is_control() && !matches!(letter, '<' | '>');
                let same = sjis::encode(letter).filter(|code| rest.starts_with(code.bytes()));
                let length = same.map_or(2, |code| code.bytes().len()).min(rest.len());
                if plain && same.is_some() {
                    out.push(letter);
                } else {
                    raw(&mut out, &rest[..length]);
                }
                length
            }
            Piece::Unknown(bytes) => {
                raw(&mut out, bytes);
                bytes.len()
            }
        };
        rest = rest.get(length..).unwrap_or_default();
    }
    out
}

fn from_text(text: &str) -> Option<DosName> {
    let mut out = Vec::new();
    let mut rest = text;
    while let Some(letter) = rest.chars().next() {
        rest = &rest[letter.len_utf8()..];
        if letter != '<' {
            out.extend_from_slice(sjis::encode(letter)?.bytes());
            continue;
        }
        let (digits, behind) = rest.split_once('>')?;
        if !matches!(digits.len(), 2 | 4) || !digits.bytes().all(|digit| digit.is_ascii_hexdigit()) {
            return None;
        }
        for pair in digits.as_bytes().chunks(2) {
            out.push(u8::from_str_radix(str::from_utf8(pair).ok()?, 16).ok()?);
        }
        rest = behind;
    }
    Some(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn read_entry(name: &[u8; 11]) -> DosName {
        let mut entry = [0; 32];
        entry[..11].copy_from_slice(name);
        from_entry(&entry)
    }

    fn given(names: &[&str]) -> Vec<String> {
        given_with(names, &[])
    }

    fn given_with(names: &[&str], remembered: &[(&str, &str)]) -> Vec<String> {
        let remembered: Vec<_> = remembered.iter().map(|(known, dos)| (*known, dos.as_bytes())).collect();
        let all = given_bytes(names, &remembered);
        assert!(all.iter().all(|name| is_dos_name(name)), "{all:?}");
        all.iter().map(|name| sjis::decode(name)).collect()
    }

    fn given_bytes(names: &[&str], remembered: &[(&str, &[u8])]) -> Vec<DosName> {
        let names: Vec<OsString> = names.iter().map(OsString::from).collect();
        let last =
            |name: &OsStr| remembered.iter().find(|(known, _)| OsStr::new(known) == name).map(|(_, dos)| dos.to_vec());
        let all = assign(&names, last, &HashSet::new());
        assert_eq!(all.len(), names.len());
        assert_eq!(all.iter().collect::<HashSet<_>>().len(), names.len(), "{all:?}");
        for name in &all {
            assert!(is_entry_name(name), "{name:?}");
            assert_eq!(read_entry(&to_entry(name)), *name);
        }
        all
    }

    #[test]
    fn single_names() {
        for (name, wanted) in [
            ("GAME.EXE", "GAME.EXE"),
            ("readme.txt", "README.TXT"),
            ("A", "A"),
            ("long file name.text", "LONG_FIL.TEX"),
            ("a.b.c", "A_B.C"),
            (".config", "_CONFIG"),
            ("name.", "NAME_"),
            ("..", "__"),
            ("con", "CON_"),
            ("con.txt", "CON_.TXT"),
            ("clock$.sys", "CLOCK$_.SYS"),
            ("a+b=c.[1]", "A_B_C._1_"),
            ("café.txt", "CAF_.TXT"),
            ("\u{1F600}", "_"),
            ("ゲーム.exe", "ゲーム.EXE"),
            ("日本語のファイル.txt", "日本語の.TXT"),
            ("a日本語のファイル.日本", "A日本語.日"),
            ("カ\u{3099}.dat", "ガ.DAT"),
            ("ｱｲｳｴｵ.dat", "ｱｲｳｴｵ.DAT"),
            ("ソ.dat", "ソ.DAT"),
        ] {
            assert_eq!(given(&[name]), [wanted], "{name}");
        }
    }

    #[test]
    fn names_that_would_become_the_same() {
        assert_eq!(
            given(&["long name two.txt", "long name one.txt", "LONG_NAM.TXT"]),
            ["LONG_N~2.TXT", "LONG_N~1.TXT", "LONG_NAM.TXT"]
        );
        assert_eq!(given(&["save.dat", "SAVE.DAT", "Save.dat"]), ["SAVE~2.DAT", "SAVE.DAT", "SAVE~1.DAT"]);
        assert_eq!(given(&["é.txt", "è.txt"]), ["_~2.TXT", "_~1.TXT"]);
        assert_eq!(given(&["日本語のゲーム.txt", "日本語のファイル.txt"]), ["日本語~1.TXT", "日本語~2.TXT"]);
        // A number that somebody has already used is left out.
        assert_eq!(given(&["LONG_N~1.TXT", "long name a", "long name b"]), ["LONG_N~1.TXT", "LONG_N~1", "LONG_N~2"]);
        assert_eq!(
            given(&["LONG_N~1.TXT", "long name a.txt", "long name b.txt"]),
            ["LONG_N~1.TXT", "LONG_N~2.TXT", "LONG_N~3.TXT"]
        );
    }

    #[test]
    fn many_equal_names() {
        let names: Vec<String> = (0..5000).map(|number| format!("a long name {number}.txt")).collect();
        let names: Vec<&str> = names.iter().map(String::as_str).collect();
        let all = given(&names);
        assert!(all.contains(&"A_LON~10.TXT".to_owned()) && all.contains(&"A_L~5000.TXT".to_owned()));
    }

    #[test]
    fn remembered_names() {
        let last = [("long name b", "LONG_N~1"), ("long name c", "LONG_NAM")];
        assert_eq!(
            given_with(&["long name a", "long name b", "long name c"], &last),
            ["LONG_N~2", "LONG_N~1", "LONG_NAM"]
        );
        // The file that has this very name is stronger.
        assert_eq!(given_with(&["LONG_NAM", "long name c"], &last), ["LONG_NAM", "LONG_N~1"]);
        assert_eq!(given_with(&["save.dat", "Save.dat"], &[("save.dat", "SAVE.DAT")]), ["SAVE.DAT", "SAVE~1.DAT"]);
        // What is remembered may be nonsense.
        assert_eq!(given_with(&["long name b"], &[("long name b", "..\\..\\x")]), ["LONG_NAM"]);
        // Of two equal names one has a number. It keeps it when the other is gone, and a new file gets the free name.
        let last = [("save.dat", "SAVE~1.DAT")];
        assert_eq!(given_with(&["save.dat"], &last), ["SAVE~1.DAT"]);
        assert_eq!(given_with(&["save.dat", "SAVE.DAT"], &last), ["SAVE~1.DAT", "SAVE.DAT"]);
        assert_eq!(given_with(&["save.dat", "Save.dat"], &last), ["SAVE~1.DAT", "SAVE.DAT"]);
    }

    /// Names that a program made and that DOS does not allow. The file on the computer has the nearest name, which
    /// would fit as it is.
    #[test]
    fn remembered_names_of_a_program() {
        let last: [(&str, &[u8]); 3] =
            [("MY SAVE.DAT", b"MY SAVE.DAT"), ("D_1.DAT", b"D\xF0\x401.DAT"), ("NUL", b"NUL")];
        assert_eq!(given_bytes(&["D_1.DAT", "MY SAVE.DAT", "NUL"], &last), [last[1].1, last[0].1, last[2].1]);
        // Another file may have the nearest name.
        assert_eq!(given_bytes(&["MY_SAVE.DAT", "MY SAVE.DAT"], &last), [&b"MY_SAVE.DAT"[..], b"MY SAVE.DAT"]);
        assert_eq!(given_bytes(&["MY SAVE.DAT"], &[]), [b"MY_SAVE.DAT"]);
    }

    #[test]
    fn names_that_a_directory_can_hold() {
        for name in
            [&b"A"[..], b"A.B", b"MY SAVE.DAT", b" A", b"a+=.<>", b"\xE5\x40.X", b"\x01", b"NUL", b"12345678.123"]
        {
            assert!(is_entry_name(name), "{name:?}");
        }
        for name in
            [&b""[..], b".", b"..", b".A", b"A.", b"A/B", b"A ", b"A.B ", b"A\x01", b"\0A", b"123456789", b"A.1234"]
        {
            assert!(!is_entry_name(name), "{name:?}");
        }
    }

    #[test]
    fn names_in_shift_jis() {
        let name = OsString::from_vec(vec![0x83, 0x51, 0x81, 0x5B, 0x83, 0x80, b'.', b'e', b'x', b'e']);
        assert_eq!(sjis::decode(&dos_name(&name)), "ゲーム.EXE");
        let own_letter = OsString::from_vec(vec![0xEB, 0x9F, b'.', b'x', 0xFF]);
        assert_eq!(dos_name(&own_letter), b"\xEB\x9F.X_");
    }

    #[test]
    fn names_from_dos() {
        for (name, wanted) in [
            (&b"SAVE.DAT"[..], "SAVE.DAT"),
            (b"\x83Q\x81[\x83\x80", "ゲーム"),
            (b"", "_"),
            (b".", "_"),
            (b"..", "_"),
            (b"../X", "_._X"),
            (b"A/B.C\0D", "A_B.C_D"),
            (b".axp98-1", "_.axp98-1"),
            (b"\xEB\x9F.X", "_.X"),
        ] {
            let host = host_name(name);
            assert_eq!(host, OsStr::new(wanted), "{name:?}");
            assert_eq!(Path::new(&host).file_name(), Some(&*host));
        }
    }

    #[test]
    fn directory_entries() {
        assert_eq!(to_entry(b"A.B"), *b"A       B  ");
        assert_eq!(to_entry(b"\xE5\x40.B")[0], 0x05);
        assert_eq!(read_entry(b"\x05\x40      B  "), b"\xE5\x40.B");
        assert_eq!(read_entry(b"A B/    C  "), b"A B_.C");
    }

    #[test]
    fn the_table_as_a_file() {
        let mut table = Table::default();
        table.0.insert("a/long name.txt".into(), b"LONG_NAM.TXT".to_vec());
        table.0.insert("ゲーム の 名前".into(), sjis::encode_text("ゲームの", b'_').0);
        table.0.insert(OsString::from_vec(vec![0x83, 0x5C, 0xFF]).into(), b"\xEB\x9F\xEE\xF9.\xFC\x4B".to_vec());
        for (number, name) in [&b"MY SAVE.DAT"[..], b"<A>\x7F;\\", b"small", b"\x01", b"\xFF\x81"].iter().enumerate() {
            table.0.insert(number.to_string().into(), name.to_vec());
        }
        let text = table.write();
        assert!(text.contains("\"<EB9F><EEF9>.<FC4B>\""), "{text}");
        assert!(text.contains("\"MY SAVE.DAT\"") && text.contains("\"<3C>A<3E><7F>;"), "{text}");
        assert_eq!(Table::read(text.as_bytes()).unwrap(), table);
        assert_eq!(Table::read(Table::default().write().as_bytes()).unwrap(), Table::default());
    }

    #[test]
    fn a_damaged_table() {
        for text in [
            "",
            "[]",
            "{}",
            r#"{"format": 2, "names": []}"#,
            r#"{"format": 1}"#,
            r#"{"format": 1, "names": [1]}"#,
            r#"{"format": 1, "names": [{"file": "a"}]}"#,
            r#"{"format": 1, "names": [], "more": 1}"#,
            r#"{"format": 1, "names": [{"file": "a", "dos": "A", "more": 1}]}"#,
            r#"{"format": 1, "names": [{"file": "a", "dos": "A LONG NAME"}]}"#,
            r#"{"format": 1, "names": [{"file": "a", "dos": ".."}]}"#,
            r#"{"format": 1, "names": [{"file": "a", "dos": "<9>"}]}"#,
            r#"{"format": 1, "names": [{"file": "a", "dos": "<2F>"}]}"#,
            r#"{"format": 1, "names": [{"file": "../a", "dos": "A"}]}"#,
            r#"{"format": 1, "names": [{"file": "/a", "dos": "A"}]}"#,
            r#"{"format": 1, "names": [{"file": "", "dos": "A"}]}"#,
        ] {
            assert!(Table::read(text.as_bytes()).is_err(), "{text}");
        }
    }
}
