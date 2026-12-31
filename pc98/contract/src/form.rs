// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! From JSON values to our own types, with messages that name the place: `floppies[1].drive: ...`.
//!
//! The rules are the same for every form of the contract:
//!
//! - a name that the form does not know is an error, so a spelling mistake is never overlooked;
//! - a value that is left out has the default that the schema names; `null` is not used;
//! - every path is a full path.

use std::{
    ffi::OsString,
    fmt,
    ops::RangeInclusive,
    os::unix::ffi::{OsStrExt, OsStringExt},
    path::{Path, PathBuf},
};

use crate::json::{self, Value};

/// A form that cannot be used, with the place and the reason.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FormError {
    /// The place, for example `machine.boot`. Empty for the whole form.
    pub place: String,
    /// What is wrong.
    pub reason: String,
}

impl FormError {
    pub(crate) fn new(place: impl Into<String>, reason: impl Into<String>) -> Self {
        Self { place: place.into(), reason: reason.into() }
    }
}

impl fmt::Display for FormError {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        if !self.place.is_empty() {
            write!(out, "{}: ", self.place)?;
        }
        out.write_str(&self.reason)
    }
}

impl std::error::Error for FormError {}

impl From<json::SyntaxError> for FormError {
    fn from(error: json::SyntaxError) -> Self {
        Self::new("", format!("this is not JSON: {error}"))
    }
}

pub(crate) type Form<T> = Result<T, FormError>;

/// The end of every writer: `written` is given back only when reading it gives the same value again. So a value that
/// the other side would refuse, or would understand in another way, is found where it was made.
pub(crate) fn proven<T: PartialEq, W>(meant: &T, written: W, read: Form<T>) -> Form<W> {
    if read? == *meant { Ok(written) } else { Err(FormError::new("", "has a value that this form cannot hold")) }
}

/// A type with a fixed list of words.
pub trait Word: Sized + Copy + PartialEq + 'static {
    /// Every word with its value.
    const WORDS: &'static [(&'static str, Self)];

    /// The word for this value.
    fn word(self) -> &'static str {
        Self::WORDS.iter().find(|(_, value)| *value == self).map_or("", |(word, _)| word)
    }

    /// The value for a word.
    fn from_word(word: &str) -> Option<Self> {
        Self::WORDS.iter().find(|(known, _)| *known == word).map(|(_, value)| *value)
    }
}

/// Makes an enum whose values have fixed words, used in the files and in messages.
macro_rules! words {
    ($(#[$about:meta])* $name:ident { $($(#[$note:meta])* $value:ident = $word:literal,)+ }) => {
        $(#[$about])*
        #[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
        pub enum $name { $($(#[$note])* $value,)+ }

        impl $crate::form::Word for $name {
            const WORDS: &'static [(&'static str, Self)] = &[$(($word, Self::$value),)+];
        }

        impl std::fmt::Display for $name {
            fn fmt(&self, out: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
                out.write_str($crate::form::Word::word(*self))
            }
        }
    };
}
pub(crate) use words;

/// One value and its place.
#[derive(Clone)]
pub(crate) struct Item<'a> {
    pub place: String,
    pub value: &'a Value,
}

impl<'a> Item<'a> {
    pub fn root(value: &'a Value) -> Self {
        Self { place: String::new(), value }
    }

    pub fn fail<T>(&self, reason: impl Into<String>) -> Form<T> {
        Err(FormError::new(&self.place, reason))
    }

    pub fn text(&self) -> Form<&'a str> {
        match self.value {
            Value::Text(text) => Ok(text),
            Value::Bytes(_) => self.fail("must be text; bytes that are not UTF-8 are only for paths"),
            _ => self.fail("must be a text"),
        }
    }

    /// Text on one line that is not empty.
    pub fn line(&self) -> Form<String> {
        let text = self.text()?;
        if text.trim().is_empty() || text.contains(char::is_control) {
            return self.fail("must be one line of text, not empty");
        }
        Ok(text.to_owned())
    }

    pub fn path(&self) -> Form<PathBuf> {
        let bytes = match self.value {
            Value::Text(text) => text.as_bytes(),
            Value::Bytes(bytes) => bytes,
            _ => return self.fail("must be a path"),
        };
        if bytes.first() != Some(&b'/') || bytes.contains(&0) {
            return self.fail("must be a full path");
        }
        Ok(PathBuf::from(OsString::from_vec(bytes.to_vec())))
    }

    pub fn flag(&self) -> Form<bool> {
        match self.value {
            Value::Bool(flag) => Ok(*flag),
            _ => self.fail("must be true or false"),
        }
    }

    pub fn number(&self, range: RangeInclusive<f64>) -> Form<f64> {
        match self.value {
            Value::Number(number) if range.contains(number) => Ok(*number),
            _ => self.fail(format!("must be a number from {} to {}", range.start(), range.end())),
        }
    }

    pub fn whole<T: TryFrom<i64>>(&self, range: RangeInclusive<i64>) -> Form<T> {
        if let Value::Number(number) = self.value
            && number.fract() == 0.0
            && range.contains(&(*number as i64))
            && let Ok(whole) = T::try_from(*number as i64)
        {
            return Ok(whole);
        }
        self.fail(format!("must be a whole number from {} to {}", range.start(), range.end()))
    }

    pub fn word<T: Word>(&self) -> Form<T> {
        if let Value::Text(text) = self.value
            && let Some(value) = T::from_word(text)
        {
            return Ok(value);
        }
        self.fail(one_of(T::WORDS.iter().map(|(word, _)| *word)))
    }

    /// Hexadecimal digits in capital letters after `0x`, exactly as many as asked for.
    pub fn hex(&self, digits: usize) -> Form<u32> {
        if let Value::Text(text) = self.value
            && let Some(rest) = text.strip_prefix("0x")
            && rest.len() == digits
            && rest.bytes().all(|b| b.is_ascii_digit() || (b'A'..=b'F').contains(&b))
            && let Ok(number) = u32::from_str_radix(rest, 16)
        {
            return Ok(number);
        }
        self.fail(format!("must be \"0x\" and {digits} hexadecimal digits in capital letters"))
    }

    pub fn list(&self) -> Form<Vec<Item<'a>>> {
        match self.value {
            Value::List(items) => Ok(items
                .iter()
                .enumerate()
                .map(|(number, value)| Item { place: format!("{}[{number}]", self.place), value })
                .collect()),
            _ => self.fail("must be a list"),
        }
    }

    pub fn fields(&self) -> Form<Fields<'a>> {
        match self.value {
            Value::Object(fields) => Ok(Fields {
                place: self.place.clone(),
                rest: fields.iter().map(|(name, value)| (&**name, value)).collect(),
            }),
            _ => self.fail("must be an object with names and values"),
        }
    }
}

/// `must be "a", "b" or "c"`
pub(crate) fn one_of<'a>(words: impl IntoIterator<Item = &'a str>) -> String {
    let words: Vec<_> = words.into_iter().map(|word| format!("\"{word}\"")).collect();
    match words.split_last() {
        Some((last, rest)) if !rest.is_empty() => format!("must be {} or {last}", rest.join(", ")),
        _ => format!("must be {}", words.concat()),
    }
}

/// The fields of an object. What nobody has taken at the end is an error.
pub(crate) struct Fields<'a> {
    pub place: String,
    rest: Vec<(&'a str, &'a Value)>,
}

impl<'a> Fields<'a> {
    fn place_of(&self, name: &str) -> String {
        if self.place.is_empty() { name.to_owned() } else { format!("{}.{name}", self.place) }
    }

    pub fn maybe(&mut self, name: &str) -> Option<Item<'a>> {
        let at = self.rest.iter().position(|(known, _)| *known == name)?;
        let (_, value) = self.rest.remove(at);
        Some(Item { place: self.place_of(name), value })
    }

    pub fn need(&mut self, name: &str) -> Form<Item<'a>> {
        self.maybe(name).ok_or_else(|| FormError::new(self.place_of(name), "is missing"))
    }

    /// Reads a field if it is there, otherwise takes the default.
    pub fn or<T>(&mut self, name: &str, default: T, read: impl FnOnce(&Item<'a>) -> Form<T>) -> Form<T> {
        self.maybe(name).map_or(Ok(default), |item| read(&item))
    }

    /// Reads a field that may be left out.
    pub fn optional<T>(&mut self, name: &str, read: impl FnOnce(&Item<'a>) -> Form<T>) -> Form<Option<T>> {
        self.maybe(name).map(|item| read(&item)).transpose()
    }

    /// Checks the field `format`.
    pub fn format(&mut self, wanted: u32) -> Form<()> {
        let item = self.need("format")?;
        if *item.value != Value::Number(f64::from(wanted)) {
            return item.fail(format!("this program understands only format {wanted}"));
        }
        Ok(())
    }

    pub fn end(self) -> Form<()> {
        match self.rest.first() {
            Some((name, _)) => Err(FormError::new(self.place_of(name), "is not known here")),
            None => Ok(()),
        }
    }
}

/// Collects the fields of an object for writing.
#[derive(Default)]
pub(crate) struct Out(Vec<(String, Value)>);

impl Out {
    pub fn put(mut self, name: &str, value: impl Into<Value>) -> Self {
        self.0.push((name.to_owned(), value.into()));
        self
    }

    /// Writes a field only when there is a value.
    pub fn some(self, name: &str, value: Option<impl Into<Value>>) -> Self {
        match value {
            Some(value) => self.put(name, value),
            None => self,
        }
    }

    pub fn done(self) -> Value {
        Value::Object(self.0)
    }
}

impl From<bool> for Value {
    fn from(flag: bool) -> Self {
        Value::Bool(flag)
    }
}

impl From<f64> for Value {
    fn from(number: f64) -> Self {
        Value::Number(number)
    }
}

impl From<u32> for Value {
    fn from(number: u32) -> Self {
        Value::Number(f64::from(number))
    }
}

impl From<&str> for Value {
    fn from(text: &str) -> Self {
        Value::Text(text.to_owned())
    }
}

impl From<&String> for Value {
    fn from(text: &String) -> Self {
        Value::Text(text.clone())
    }
}

impl From<&Path> for Value {
    fn from(path: &Path) -> Self {
        let bytes = path.as_os_str().as_bytes();
        match str::from_utf8(bytes) {
            Ok(text) => Value::Text(text.to_owned()),
            Err(_) => Value::Bytes(bytes.to_vec()),
        }
    }
}

impl From<&PathBuf> for Value {
    fn from(path: &PathBuf) -> Self {
        path.as_path().into()
    }
}

impl From<Vec<Value>> for Value {
    fn from(items: Vec<Value>) -> Self {
        Value::List(items)
    }
}

impl<T: Word> From<T> for Value {
    fn from(value: T) -> Self {
        Value::Text(value.word().to_owned())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn places_are_named() {
        let value = json::parse(br#"{"a": [{"b": 1.5, "c": 2}]}"#).unwrap();
        let mut top = Item::root(&value).fields().unwrap();
        let list = top.need("a").unwrap().list().unwrap();
        top.end().unwrap();
        let mut inner = list[0].fields().unwrap();
        let error = inner.need("b").unwrap().whole::<u8>(1..=9).unwrap_err();
        assert_eq!(error.to_string(), "a[0].b: must be a whole number from 1 to 9");
        assert_eq!(inner.need("d").err().unwrap().to_string(), "a[0].d: is missing");
        assert_eq!(inner.end().unwrap_err().to_string(), "a[0].c: is not known here");
    }

    #[test]
    fn numbers_at_the_edges() {
        for (text, good) in [("0", false), ("1", true), ("9", true), ("10", false), ("1e300", false), ("\"1\"", false)]
        {
            let value = json::parse(text.as_bytes()).unwrap();
            assert_eq!(Item::root(&value).whole::<u8>(1..=9).is_ok(), good, "{text}");
        }
    }

    #[test]
    fn hexadecimal_numbers() {
        for (text, wanted) in
            [("0xF9900", Some(0xF9900)), ("0xf9900", None), ("F9900", None), ("0x9900", None), ("0x+9900", None)]
        {
            let value = Value::Text(text.into());
            assert_eq!(Item::root(&value).hex(5).ok(), wanted, "{text}");
        }
    }

    #[test]
    fn lists_of_words_read_well() {
        assert_eq!(one_of(["a"]), "must be \"a\"");
        assert_eq!(one_of(["a", "b", "c"]), "must be \"a\", \"b\" or \"c\"");
    }
}
