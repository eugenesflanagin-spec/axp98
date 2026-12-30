// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! A small, strict JSON reader and writer (RFC 8259).
//!
//! It is our own for one reason beside the missing dependency: **file names on Linux are bytes, not text.** Disk
//! images of old Japanese programs often have names in Shift-JIS. The launcher is written in Python, and Python
//! writes a byte that is not UTF-8 as a lone surrogate from `\udc80` to `\udcff` (PEP 383). This reader turns such a
//! string back into the same bytes, and the writer does the opposite. Common JSON libraries refuse these strings.
//!
//! Everything else is stricter than usual: a name that occurs twice in one object is an error, and so are lone
//! surrogates of any other kind.

use std::{
    collections::HashSet,
    fmt::{self, Write as _},
};

/// How deep lists and objects may lie in each other. Our own files need five.
const DEEPEST: usize = 32;

/// One JSON value.
#[derive(Debug, Clone, PartialEq)]
pub enum Value {
    /// `null`
    Null,
    /// `true` or `false`
    Bool(bool),
    /// Any number. Whole numbers are exact up to 2^53.
    Number(f64),
    /// A string that is text.
    Text(String),
    /// A string with bytes that are not UTF-8, which can only be a file name.
    Bytes(Vec<u8>),
    /// A list.
    List(Vec<Value>),
    /// An object, in the order of the file.
    Object(Vec<(String, Value)>),
}

/// Why a text is not JSON, and where.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SyntaxError {
    /// Line, from 1.
    pub line: usize,
    /// Byte in the line, from 1.
    pub column: usize,
    /// What is wrong.
    pub reason: &'static str,
}

impl fmt::Display for SyntaxError {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(out, "line {}, column {}: {}", self.line, self.column, self.reason)
    }
}

impl std::error::Error for SyntaxError {}

/// Reads one JSON value. Nothing but white space may follow it.
pub fn parse(text: &[u8]) -> Result<Value, SyntaxError> {
    let mut reader = Reader { text, at: 0 };
    let value = reader.document();
    value.map_err(|reason| {
        let before = &text[..reader.at.min(text.len())];
        let start = before.iter().rposition(|&b| b == b'\n').map_or(0, |n| n + 1);
        SyntaxError {
            line: before.iter().filter(|&&b| b == b'\n').count() + 1,
            column: before.len() - start + 1,
            reason,
        }
    })
}

struct Reader<'a> {
    text: &'a [u8],
    at: usize,
}

type Step<T> = Result<T, &'static str>;

impl Reader<'_> {
    fn document(&mut self) -> Step<Value> {
        let value = self.value(0)?;
        self.space();
        if self.at < self.text.len() {
            return Err("something follows the end of the value");
        }
        Ok(value)
    }

    fn peek(&self) -> Option<u8> {
        self.text.get(self.at).copied()
    }

    fn space(&mut self) {
        while matches!(self.peek(), Some(b' ' | b'\t' | b'\n' | b'\r')) {
            self.at += 1;
        }
    }

    fn take(&mut self, wanted: u8) -> bool {
        let found = self.peek() == Some(wanted);
        self.at += usize::from(found);
        found
    }

    fn value(&mut self, depth: usize) -> Step<Value> {
        if depth > DEEPEST {
            return Err("too many lists and objects inside each other");
        }
        self.space();
        match self.peek() {
            None => Err("the text ends too early"),
            Some(b'{') => self.object(depth),
            Some(b'[') => self.list(depth),
            Some(b'"') => self.string(),
            Some(b't') => self.word(b"true", Value::Bool(true)),
            Some(b'f') => self.word(b"false", Value::Bool(false)),
            Some(b'n') => self.word(b"null", Value::Null),
            Some(b'-' | b'0'..=b'9') => self.number(),
            Some(_) => Err("a value was expected here"),
        }
    }

    fn word(&mut self, word: &[u8], value: Value) -> Step<Value> {
        if !self.text[self.at..].starts_with(word) {
            return Err("a value was expected here");
        }
        self.at += word.len();
        Ok(value)
    }

    fn object(&mut self, depth: usize) -> Step<Value> {
        self.at += 1;
        let mut fields: Vec<(String, Value)> = Vec::new();
        let mut names = HashSet::new();
        self.space();
        if self.take(b'}') {
            return Ok(Value::Object(fields));
        }
        loop {
            self.space();
            if self.peek() != Some(b'"') {
                return Err("a name in quotation marks was expected here");
            }
            let start = self.at;
            let Value::Text(name) = self.string()? else {
                return Err("a name must be text");
            };
            if !names.insert(name.clone()) {
                self.at = start;
                return Err("this name occurs twice");
            }
            self.space();
            if !self.take(b':') {
                return Err("':' was expected here");
            }
            fields.push((name, self.value(depth + 1)?));
            self.space();
            if self.take(b'}') {
                return Ok(Value::Object(fields));
            }
            if !self.take(b',') {
                return Err("',' or '}' was expected here");
            }
        }
    }

    fn list(&mut self, depth: usize) -> Step<Value> {
        self.at += 1;
        let mut items = Vec::new();
        self.space();
        if self.take(b']') {
            return Ok(Value::List(items));
        }
        loop {
            items.push(self.value(depth + 1)?);
            self.space();
            if self.take(b']') {
                return Ok(Value::List(items));
            }
            if !self.take(b',') {
                return Err("',' or ']' was expected here");
            }
        }
    }

    fn digits(&mut self) -> Step<()> {
        let start = self.at;
        while matches!(self.peek(), Some(b'0'..=b'9')) {
            self.at += 1;
        }
        if self.at == start { Err("a digit was expected here") } else { Ok(()) }
    }

    fn number(&mut self) -> Step<Value> {
        let start = self.at;
        self.take(b'-');
        if !self.take(b'0') {
            self.digits()?;
        } else if matches!(self.peek(), Some(b'0'..=b'9')) {
            return Err("a number does not begin with 0");
        }
        if self.take(b'.') {
            self.digits()?;
        }
        if self.take(b'e') || self.take(b'E') {
            if !self.take(b'+') {
                self.take(b'-');
            }
            self.digits()?;
        }
        let text = str::from_utf8(&self.text[start..self.at]).map_err(|_| "not a number")?;
        match text.parse::<f64>() {
            Ok(number) if number.is_finite() => Ok(Value::Number(number)),
            _ => Err("this number is too large"),
        }
    }

    fn hex(&mut self) -> Step<u32> {
        let mut code = 0;
        for _ in 0..4 {
            let digit = self.peek().and_then(|b| char::from(b).to_digit(16));
            code = code * 16 + digit.ok_or("four hexadecimal digits were expected here")?;
            self.at += 1;
        }
        Ok(code)
    }

    fn string(&mut self) -> Step<Value> {
        self.at += 1;
        let mut out = Vec::new();
        let mut raw = false;
        loop {
            let start = self.at;
            while !matches!(self.peek(), None | Some(b'"' | b'\\' | 0..=0x1F)) {
                self.at += 1;
            }
            let part = &self.text[start..self.at];
            if let Err(error) = str::from_utf8(part) {
                self.at = start + error.valid_up_to();
                return Err("this is not UTF-8");
            }
            out.extend_from_slice(part);
            match self.peek() {
                None => return Err("the text ends inside a string"),
                Some(b'"') => {
                    self.at += 1;
                    break;
                }
                Some(b'\\') => raw |= self.escape(&mut out)?,
                Some(_) => return Err("a control character must be written as \\u00.."),
            }
        }
        if !raw {
            return String::from_utf8(out).map(Value::Text).map_err(|_| "this is not UTF-8");
        }
        // Bytes given one by one can still form valid text. There is only one form for each string.
        Ok(match String::from_utf8(out) {
            Ok(text) => Value::Text(text),
            Err(error) => Value::Bytes(error.into_bytes()),
        })
    }

    /// Reads what follows a backslash. Returns true for a byte that is not text.
    fn escape(&mut self, out: &mut Vec<u8>) -> Step<bool> {
        let start = self.at;
        self.at += 1;
        let sign = self.peek().ok_or("the text ends inside a string")?;
        self.at += 1;
        let plain = match sign {
            b'"' | b'\\' | b'/' => sign,
            b'b' => 8,
            b'f' => 12,
            b'n' => b'\n',
            b'r' => b'\r',
            b't' => b'\t',
            b'u' => {
                let mut code = self.hex()?;
                if (0xD800..0xDC00).contains(&code) && self.text[self.at..].starts_with(b"\\u") {
                    self.at += 2;
                    let low = self.hex()?;
                    if !(0xDC00..0xE000).contains(&low) {
                        self.at = start;
                        return Err("half of a surrogate pair");
                    }
                    code = 0x10000 + ((code - 0xD800) << 10) + (low - 0xDC00);
                } else if (0xDC80..=0xDCFF).contains(&code) {
                    out.push((code - 0xDC00) as u8);
                    return Ok(true);
                }
                let Some(letter) = char::from_u32(code) else {
                    self.at = start;
                    return Err("half of a surrogate pair");
                };
                out.extend_from_slice(letter.encode_utf8(&mut [0; 4]).as_bytes());
                return Ok(false);
            }
            _ => {
                self.at = start;
                return Err("unknown sign after a backslash");
            }
        };
        out.push(plain);
        Ok(false)
    }
}

impl Value {
    /// The value on one line, as the control socket needs it.
    pub fn line(&self) -> String {
        let mut out = String::new();
        self.write(&mut out, None);
        out
    }

    /// The value with line breaks and a line break at the end, for files that a person may read.
    pub fn pretty(&self) -> String {
        let mut out = String::new();
        self.write(&mut out, Some(0));
        out.push('\n');
        out
    }

    fn write(&self, out: &mut String, indent: Option<usize>) {
        match self {
            Value::Null => out.push_str("null"),
            Value::Bool(true) => out.push_str("true"),
            Value::Bool(false) => out.push_str("false"),
            // JSON has no sign for "not a number". None of our own values can be one.
            Value::Number(number) if !number.is_finite() => out.push_str("null"),
            Value::Number(number) => _ = write!(out, "{number}"),
            Value::Text(text) => write_text(out, text),
            Value::Bytes(bytes) => {
                out.push('"');
                for chunk in bytes.utf8_chunks() {
                    write_plain(out, chunk.valid());
                    for byte in chunk.invalid() {
                        _ = write!(out, "\\udc{byte:02x}");
                    }
                }
                out.push('"');
            }
            Value::List(items) => {
                let items = items.iter().map(|item| (None, item));
                write_all(out, indent, ['[', ']'], items);
            }
            Value::Object(fields) => {
                let fields = fields.iter().map(|(name, value)| (Some(name.as_str()), value));
                write_all(out, indent, ['{', '}'], fields);
            }
        }
    }
}

fn write_all<'a>(
    out: &mut String,
    indent: Option<usize>,
    [open, close]: [char; 2],
    items: impl ExactSizeIterator<Item = (Option<&'a str>, &'a Value)>,
) {
    let inner = indent.map(|n| n + 2);
    let empty = items.len() == 0;
    let new_line = |out: &mut String, indent: Option<usize>| {
        if let Some(spaces) = indent {
            _ = write!(out, "\n{:spaces$}", "");
        }
    };
    out.push(open);
    for (number, (name, value)) in items.enumerate() {
        if number > 0 {
            out.push_str(if indent.is_some() { "," } else { ", " });
        }
        new_line(out, inner);
        if let Some(name) = name {
            write_text(out, name);
            out.push_str(": ");
        }
        value.write(out, inner);
    }
    if !empty {
        new_line(out, indent);
    }
    out.push(close);
}

fn write_text(out: &mut String, text: &str) {
    out.push('"');
    write_plain(out, text);
    out.push('"');
}

fn write_plain(out: &mut String, text: &str) {
    for letter in text.chars() {
        match letter {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\t' => out.push_str("\\t"),
            '\0'..='\x1F' | '\x7F' => _ = write!(out, "\\u{:04x}", u32::from(letter)),
            _ => out.push(letter),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn read(text: &str) -> Value {
        parse(text.as_bytes()).unwrap_or_else(|error| panic!("{text}: {error}"))
    }

    #[test]
    fn values() {
        assert_eq!(read(" null "), Value::Null);
        assert_eq!(read("-12.5e1"), Value::Number(-125.0));
        assert_eq!(read("0"), Value::Number(0.0));
        assert_eq!(read("9007199254740991"), Value::Number(9_007_199_254_740_991.0));
        assert_eq!(read("[]"), Value::List(vec![]));
        assert_eq!(
            read("{\"a\": [true, {}], \"b\": \"\"}"),
            Value::Object(vec![
                ("a".into(), Value::List(vec![Value::Bool(true), Value::Object(vec![])])),
                ("b".into(), Value::Text(String::new())),
            ])
        );
    }

    #[test]
    fn strings() {
        assert_eq!(read(r#""\"\\\/\b\f\n\r\t""#), Value::Text("\"\\/\u{8}\u{c}\n\r\t".into()));
        assert_eq!(read(r#""\u3042\ud842\udfb7 あ""#), Value::Text("あ𠮷 あ".into()));
        assert_eq!(read(r#""\u0000""#), Value::Text("\0".into()));
    }

    /// Python's json.dumps(os.fsdecode(b"/a/\x83Q.fdi")) gives this text.
    #[test]
    fn file_names_that_are_not_text() {
        let value = read(r#""/a/\udc83Q.fdi""#);
        assert_eq!(value, Value::Bytes(b"/a/\x83Q.fdi".to_vec()));
        assert_eq!(value.line(), r#""/a/\udc83Q.fdi""#);
        assert_eq!(read(&value.line()), value);
        // Python never writes valid UTF-8 this way, but if somebody does, it is text again.
        assert_eq!(read(r#""\udce3\udc81\udc82""#), Value::Text("あ".into()));
    }

    #[test]
    fn mistakes_have_a_place() {
        for (text, line, column) in [
            ("", 1, 1),
            ("{", 1, 2),
            ("{\"a\":1,}", 1, 8),
            ("{\"a\":1,\n \"a\":2}", 2, 2),
            ("[1 2]", 1, 4),
            ("[1,]", 1, 4),
            ("01", 1, 2),
            ("1.", 1, 3),
            ("+1", 1, 1),
            ("1e999", 1, 6),
            ("tru", 1, 1),
            ("NaN", 1, 1),
            ("{} {}", 1, 4),
            ("\"a", 1, 3),
            ("\"\t\"", 1, 2),
            (r#""\x""#, 1, 2),
            (r#""\u12g4""#, 1, 6),
            (r#""\ud800""#, 1, 2),
            (r#""\ud800A""#, 1, 2),
            (r#""\udc7f""#, 1, 2),
            ("{1:2}", 1, 2),
        ] {
            let error = parse(text.as_bytes()).expect_err(text);
            assert_eq!((error.line, error.column), (line, column), "{text}: {error}");
        }
        assert_eq!(parse(b"\"ab\xFFc\"").unwrap_err().column, 4);
    }

    /// The time must grow with the length of the text and not with its square. With the square this takes minutes.
    #[test]
    fn an_object_with_very_many_names() {
        let mut text = String::from("{");
        (0..300_000).for_each(|number| _ = write!(text, "\"k{number}\":0,"));
        let start = std::time::Instant::now();
        let error = parse((text.clone() + "\"k7\":0}").as_bytes()).unwrap_err();
        assert_eq!((error.reason, error.column), ("this name occurs twice", text.len() + 1));
        let Value::Object(fields) = read(&(text + "\"k\":0}")) else { panic!() };
        assert_eq!((fields.len(), &*fields[7].0), (300_001, "k7"));
        assert!(start.elapsed().as_secs() < 20, "{:?}", start.elapsed());
    }

    #[test]
    fn depth_is_limited() {
        let deep = |n: usize| "[".repeat(n) + &"]".repeat(n);
        assert!(parse(deep(DEEPEST).as_bytes()).is_ok());
        assert!(parse(deep(100_000).as_bytes()).is_err());
    }

    #[test]
    fn writing_and_reading_again() {
        let text = "{\"a\": [1, -2.5, \"x\\\"\\\\\\n\\u0001\"], \"b\": {}, \"c\": [], \"d\": null}";
        assert_eq!(read(text).line(), text);
        assert_eq!(read(&read(text).pretty()), read(text));
        assert_eq!(
            read("{\"a\":[1,{\"b\":2}]}").pretty(),
            "{\n  \"a\": [\n    1,\n    {\n      \"b\": 2\n    }\n  ]\n}\n"
        );
    }
}
