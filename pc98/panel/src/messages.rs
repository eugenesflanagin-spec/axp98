// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! The table `messages.json`: every text of the window in two languages.
//!
//! [`Text`] names the short texts of the panel. A message, that is a stop, a question or a note, is found by its code,
//! because the launcher and the engine use the same codes.

use std::sync::OnceLock;

use pc98_contract::{
    control::Question,
    engine::{EngineError, ErrorKind},
    form::Word,
    job::Language,
    json::{self, Value},
};

/// The file itself, for a program that installs it or reads it in another way.
pub const FILE: &str = include_str!("../messages.json");

/// A language of the panel.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum Lang {
    /// English.
    En,
    /// Japanese.
    Ja,
}

impl Lang {
    /// Both languages.
    pub const ALL: [Self; 2] = [Self::En, Self::Ja];

    /// The language for the setting `window.language`. `locale` is the locale of the desktop, for example the first
    /// of the variables LC_ALL, LC_MESSAGES and LANG that is not empty: `ja_JP.UTF-8`.
    pub fn choose(setting: Language, locale: &str) -> Self {
        match setting {
            Language::English => Self::En,
            Language::Japanese => Self::Ja,
            Language::Auto => {
                let word = locale.split(['_', '.', '@', '-', ':']).next().unwrap_or_default();
                if word.eq_ignore_ascii_case("ja") || word.eq_ignore_ascii_case("japanese") {
                    Self::Ja
                } else {
                    Self::En
                }
            }
        }
    }
}

/// A text in both languages.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Pair {
    /// English.
    pub en: String,
    /// Japanese.
    pub ja: String,
}

impl Pair {
    /// The text in one language.
    pub fn get(&self, lang: Lang) -> &str {
        match lang {
            Lang::En => &self.en,
            Lang::Ja => &self.ja,
        }
    }
}

macro_rules! texts {
    ($($name:ident = $id:literal,)+) => {
        /// The short texts of the panel, by the names that they have in `messages.json`.
        #[allow(missing_docs)]
        #[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
        pub enum Text { $($name,)+ }

        impl Text {
            /// Every text with its name.
            pub const ALL: &'static [(Self, &'static str)] = &[$((Self::$name, $id),)+];
        }
    };
}

texts! {
    Drive1 = "drive-1",
    Drive2 = "drive-2",
    DriveCd = "drive-cd",
    DriveHardDisk = "drive-hard-disk",
    Disk = "disk",
    DiskWithLabel = "disk-with-label",
    Comma = "comma",
    Empty = "empty",
    TakeOut = "take-out",
    Protected = "protected",
    ReadLast = "read-last",
    GoesInto = "goes-into",
    InDrive = "in-drive",
    ScreenSays = "screen-says",
    MoreAbove = "more-above",
    MoreBelow = "more-below",
    NoDisks = "no-disks",
    NewDisk = "new-disk",
    AddDisk = "add-disk",
    AddCd = "add-cd",
    Speed = "speed",
    Sound = "sound",
    Picture = "picture",
    Keys = "keys",
    CopyText = "copy-text",
    Saves = "saves",
    More = "more",
    GoOn = "go-on",
    Back = "back",
    HintDisks = "hint-disks",
    HintPage = "hint-page",
    HintChoice = "hint-choice",
    HintCareful = "hint-careful",
    SecondDigit = "second-digit",
    OneMoment = "one-moment",
    AllSaved = "all-saved",
    NotSaved = "not-saved",
    TryAgain = "try-again",
    DidInsert = "did-insert",
    DidEject = "did-eject",
    DidMake = "did-make",
    DidCopy = "did-copy",
    DidQuickSave = "did-quick-save",
    DidQuickLoad = "did-quick-load",
    DidReport = "did-report",
    DidGoBack = "did-go-back",
    SaveDisk = "save-disk",
    NewDiskAbout = "new-disk-about",
    Size = "size",
    SizeLarge = "size-large",
    SizeSmall = "size-small",
    NewDiskGoes = "new-disk-goes",
    NoDrive = "no-drive",
    MakeDisk = "make-disk",
    SpeedNow = "speed-now",
    SpeedHow = "speed-how",
    SpeedWords = "speed-words",
    DiskWaiting = "disk-waiting",
    DiskFast = "disk-fast",
    DiskReal = "disk-real",
    DiskAbout = "disk-about",
    Smooth = "smooth",
    SmoothAbout = "smooth-about",
    On = "on",
    Off = "off",
    Volume = "volume",
    VolumeNow = "volume-now",
    Board = "board",
    BoardNone = "board-none",
    MidiAbout = "midi-about",
    Scale = "scale",
    ScaleAuto = "scale-auto",
    ScaleTimes = "scale-times",
    Shape = "shape",
    ShapeSquare = "shape-square",
    ShapeMonitor = "shape-monitor",
    FullScreen = "full-screen",
    FullScreenAbout = "full-screen-about",
    Language = "language",
    LanguageAuto = "language-auto",
    LanguageEnglish = "language-english",
    LanguageJapanese = "language-japanese",
    KeyMode = "key-mode",
    KeyPosition = "key-position",
    KeyCharacter = "key-character",
    KeyModeAbout = "key-mode-about",
    PanelKey = "panel-key",
    PanelKeyAbout = "panel-key-about",
    PadMode = "pad-mode",
    PadJoystick = "pad-joystick",
    PadKeys = "pad-keys",
    PadOff = "pad-off",
    PadsFound = "pads-found",
    PadsNone = "pads-none",
    SpecialKeys = "special-keys",
    SpecialAbout = "special-about",
    HoldAbout = "hold-about",
    KeyDown = "key-down",
    SavesAbout = "saves-about",
    SavesNone = "saves-none",
    QuickSave = "quick-save",
    QuickLoad = "quick-load",
    QuickAbout = "quick-about",
    Paste = "paste",
    SaveNow = "save-now",
    Report = "report",
    ReportAbout = "report-about",
    About = "about",
    AboutWindow = "about-window",
    AboutEngine = "about-engine",
    CloseTitle = "close-title",
    SettingsLast = "settings-last",
    SettingsKept = "settings-kept",
    Ok = "ok",
    DidNotWork = "did-not-work",
}

/// What a message is.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Kind {
    /// Something cannot go on. There is always something to do.
    Stop,
    /// Somebody has to choose.
    Question,
    /// Good to know. Nobody has to do anything.
    Note,
}

/// A message of the table.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Message {
    /// Its fixed name.
    pub code: String,
    /// What it is.
    pub kind: Kind,
    /// The programs that show it: `pc98play`, `pc98run`.
    pub by: Vec<String>,
    /// One or two sentences that say what is the matter.
    pub text: Pair,
    /// One or two sentences that say what to do. Only a note can be without.
    pub advice: Option<Pair>,
    /// Fixed answers of a question.
    pub choices: Vec<Pair>,
}

impl Message {
    /// The sentences with the values filled in: what is the matter, and what to do.
    pub fn say(&self, lang: Lang, values: &[(&str, &str)]) -> (String, String) {
        let advice = self.advice.as_ref().map_or("", |advice| advice.get(lang));
        (fill(self.text.get(lang), values), fill(advice, values))
    }

    /// The message as a question file for `pc98play --ask` or `--message`. `choices` are used when the message has no
    /// fixed answers of its own.
    pub fn question(&self, lang: Lang, title: &str, values: &[(&str, &str)], choices: &[String]) -> Question {
        let (text, advice) = self.say(lang, values);
        let fixed = self.choices.iter().map(|choice| fill(choice.get(lang), values)).collect::<Vec<_>>();
        Question {
            title: title.to_owned(),
            text: [text, advice].join("\n").trim_end().to_owned(),
            choices: if fixed.is_empty() { choices.to_vec() } else { fixed },
            default: 1,
        }
    }
}

/// Puts values into the places of a text: `{number}`. A value is not searched for places again.
pub fn fill(text: &str, values: &[(&str, &str)]) -> String {
    let mut out = String::new();
    let mut rest = text;
    while let Some(start) = rest.find('{') {
        out.push_str(&rest[..start]);
        rest = &rest[start..];
        let found =
            values.iter().find(|(name, _)| rest[1..].strip_prefix(name).is_some_and(|after| after.starts_with('}')));
        match found {
            Some((name, value)) => {
                out.push_str(value);
                rest = &rest[name.len() + 2..];
            }
            None => {
                out.push('{');
                rest = &rest[1..];
            }
        }
    }
    out.push_str(rest);
    out
}

/// The names of the places in a text, sorted.
pub fn places(text: &str) -> Vec<&str> {
    let mut names: Vec<_> = text.split('{').skip(1).filter_map(|part| Some(part.split_once('}')?.0)).collect();
    names.sort_unstable();
    names
}

/// The whole table.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Table {
    texts: Vec<Pair>,
    messages: Vec<Message>,
}

impl Table {
    /// The table that is built in.
    pub fn built_in() -> &'static Self {
        static TABLE: OnceLock<Table> = OnceLock::new();
        TABLE.get_or_init(|| Self::from_json(FILE.as_bytes()).expect("a test reads the same file"))
    }

    /// Reads a table. Every text needs both languages, every stop and question an advice, and both languages need the
    /// same places for values.
    pub fn from_json(file: &[u8]) -> Result<Self, String> {
        let value = json::parse(file).map_err(|error| error.to_string())?;
        let mut all = Fields::new("the file", &value)?;
        if all.need("format")? != &Value::Number(1.0) {
            return Err("only format 1 is known".into());
        }
        all.need("about")?;
        let mut found = Fields::new("texts", all.need("texts")?)?;
        let texts = Text::ALL.iter().map(|(_, id)| pair(id, found.need(id)?)).collect::<Result<_, _>>()?;
        found.end()?;
        let mut messages: Vec<Message> = Vec::new();
        for item in list("messages", all.need("messages")?)? {
            let message = read_message(item)?;
            if messages.iter().any(|known| known.code == message.code) {
                return Err(format!("{} occurs twice", message.code));
            }
            messages.push(message);
        }
        all.end()?;
        Ok(Self { texts, messages })
    }

    /// A short text.
    pub fn text(&self, text: Text, lang: Lang) -> &str {
        self.texts[text as usize].get(lang)
    }

    /// The message with a code.
    pub fn message(&self, code: &str) -> Option<&Message> {
        self.messages.iter().find(|message| message.code == code)
    }

    /// All messages in the order of the file.
    pub fn messages(&self) -> &[Message] {
        &self.messages
    }

    /// Every text in every language, for tests of fonts and layouts.
    pub fn everything(&self) -> impl Iterator<Item = &str> {
        let of_messages = self.messages.iter().flat_map(|m| m.choices.iter().chain([&m.text]).chain(&m.advice));
        self.texts.iter().chain(of_messages).flat_map(|pair| [&*pair.en, &*pair.ja])
    }
}

/// Something that went wrong, in words for the user.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Trouble {
    /// A code of the table. With an unknown code the panel says "That did not work."
    pub code: String,
    /// Values for the places in the text.
    pub values: Vec<(String, String)>,
    /// One more line, for example what the system says: "No space left on device". It may be empty.
    pub detail: String,
}

impl Trouble {
    /// Trouble with a code and nothing else.
    pub fn new(code: &str) -> Self {
        Self { code: code.to_owned(), values: Vec::new(), detail: String::new() }
    }

    /// Trouble for which there is no message, only the words of the system.
    pub fn plain(detail: impl Into<String>) -> Self {
        Self { code: String::new(), values: Vec::new(), detail: detail.into() }
    }

    /// Adds a value.
    pub fn with(mut self, name: &str, value: impl Into<String>) -> Self {
        self.values.push((name.to_owned(), value.into()));
        self
    }

    /// Adds the line with the words of the system.
    pub fn because(mut self, detail: impl Into<String>) -> Self {
        self.detail = detail.into();
        self
    }

    /// What is the matter, what to do, and the words of the system. Parts that do not exist are empty.
    pub fn say(&self, lang: Lang) -> [String; 3] {
        let table = Table::built_in();
        let values: Vec<_> = self.values.iter().map(|(name, value)| (&**name, &**value)).collect();
        let (text, advice) = match table.message(&self.code) {
            Some(message) => message.say(lang, &values),
            None => (table.text(Text::DidNotWork, lang).to_owned(), String::new()),
        };
        [text, advice, self.detail.clone()]
    }
}

/// Every kind of error of the engine has a message with the same name.
impl From<EngineError> for Trouble {
    fn from(error: EngineError) -> Self {
        Self::new(<ErrorKind as Word>::word(error.kind)).because(error.reason)
    }
}

/// The fields of an object of the file. What nobody has taken is an error.
struct Fields<'a> {
    of: String,
    rest: Vec<(&'a str, &'a Value)>,
}

impl<'a> Fields<'a> {
    fn new(of: &str, value: &'a Value) -> Result<Self, String> {
        match value {
            Value::Object(fields) => {
                Ok(Self { of: of.to_owned(), rest: fields.iter().map(|(name, value)| (&**name, value)).collect() })
            }
            _ => Err(format!("{of} must be an object")),
        }
    }

    fn maybe(&mut self, name: &str) -> Option<&'a Value> {
        let at = self.rest.iter().position(|(known, _)| *known == name)?;
        Some(self.rest.remove(at).1)
    }

    fn need(&mut self, name: &str) -> Result<&'a Value, String> {
        self.maybe(name).ok_or_else(|| format!("{}: \"{name}\" is missing", self.of))
    }

    fn end(self) -> Result<(), String> {
        self.rest.first().map_or(Ok(()), |(name, _)| Err(format!("{}: \"{name}\" is not known", self.of)))
    }
}

fn text<'a>(of: &str, value: &'a Value) -> Result<&'a str, String> {
    match value {
        Value::Text(text) if !text.trim().is_empty() && !text.contains(char::is_control) => Ok(text),
        _ => Err(format!("{of} must be one line of text")),
    }
}

fn list<'a>(of: &str, value: &'a Value) -> Result<&'a [Value], String> {
    match value {
        Value::List(items) => Ok(items),
        _ => Err(format!("{of} must be a list")),
    }
}

fn pair(of: &str, value: &Value) -> Result<Pair, String> {
    let mut fields = Fields::new(of, value)?;
    let pair = read_pair(&mut fields)?;
    fields.end()?;
    Ok(pair)
}

fn read_pair(fields: &mut Fields) -> Result<Pair, String> {
    let (en, ja) = (fields.need("en")?, fields.need("ja")?);
    let (en, ja) = (text(&fields.of, en)?.to_owned(), text(&fields.of, ja)?.to_owned());
    if places(&en) != places(&ja) {
        return Err(format!("{}: both languages need the same places for values", fields.of));
    }
    Ok(Pair { en, ja })
}

fn read_message(value: &Value) -> Result<Message, String> {
    let mut fields = Fields::new("a message", value)?;
    let code = text("code", fields.need("code")?)?.to_owned();
    fields.of.clone_from(&code);
    let kind = match text(&code, fields.need("kind")?)? {
        "stop" => Kind::Stop,
        "question" => Kind::Question,
        "note" => Kind::Note,
        _ => return Err(format!("{code}: a message is a stop, a question or a note")),
    };
    let by = list(&code, fields.need("by")?)?
        .iter()
        .map(|name| match text(&code, name)? {
            name @ ("pc98play" | "pc98run") => Ok(name.to_owned()),
            _ => Err(format!("{code}: \"by\" names pc98play or pc98run")),
        })
        .collect::<Result<Vec<_>, _>>()?;
    let sentences = read_pair(&mut fields)?;
    let advice = fields.maybe("do").map(|value| pair(&code, value)).transpose()?;
    let choices = match fields.maybe("choices") {
        Some(value) => list(&code, value)?.iter().map(|item| pair(&code, item)).collect::<Result<_, _>>()?,
        None => Vec::new(),
    };
    fields.end()?;
    if by.is_empty() {
        return Err(format!("{code}: nobody shows it"));
    }
    if advice.is_none() && kind != Kind::Note {
        return Err(format!("{code}: does not say what to do"));
    }
    if choices.len() == 1 || !choices.is_empty() && kind != Kind::Question {
        return Err(format!("{code}: only a question has answers, and at least two"));
    }
    Ok(Message { code, kind, by, text: sentences, advice, choices })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::letters::{Place, place};

    #[test]
    fn the_file_is_good_and_can_be_drawn() {
        let table = Table::from_json(FILE.as_bytes()).unwrap();
        assert_eq!(&table, Table::built_in());
        for text in table.everything() {
            for letter in text.chars() {
                assert_ne!(place(letter), Place::Nowhere, "{letter} in {text}");
                // A PC-98 font has other signs at these two places.
                assert!(!matches!(letter, '\\' | '~'), "{text}");
            }
        }
    }

    /// Japanese sentences hold Japanese, and English ones none, apart from the names of the languages.
    #[test]
    fn no_text_stands_in_the_wrong_language() {
        let japanese = |text: &str| text.contains(|c| ('ぁ'..='ヿ').contains(&c) || ('一'..='龠').contains(&c));
        let table = Table::built_in();
        for message in table.messages() {
            assert!(!japanese(&message.text.en), "{}", message.code);
            assert!(japanese(&message.text.ja), "{}", message.code);
        }
        for (text, id) in Text::ALL {
            let both_equal = table.text(*text, Lang::En) == table.text(*text, Lang::Ja);
            assert!(!both_equal || matches!(*id, "ok" | "language-english"), "{id}");
            assert!(!japanese(table.text(*text, Lang::En)) || *id == "language-japanese", "{id}");
        }
    }

    #[test]
    fn every_error_of_the_engine_has_a_message() {
        for (word, kind) in ErrorKind::WORDS {
            assert!(Table::built_in().message(word).is_some(), "{word}");
            let trouble = Trouble::from(EngineError::new(*kind, "why"));
            let [text, advice, detail] = trouble.say(Lang::Ja);
            assert_ne!(text, Table::built_in().text(Text::DidNotWork, Lang::Ja));
            assert!(!advice.is_empty());
            assert_eq!(detail, "why");
        }
        let [text, advice, detail] = Trouble::plain("why").say(Lang::En);
        assert_eq!((&*text, &*advice, &*detail), ("That did not work.", "", "why"));
    }

    /// Messages that the design asks for by name and that no code of this crate uses.
    #[test]
    fn the_messages_of_the_design_are_there() {
        let table = Table::built_in();
        for (code, kind, by) in [
            ("hard-disk-taken", Kind::Note, "pc98run"), // 7.1, item 2: a ready hard disk goes before the floppies
            ("disk-not-found", Kind::Question, "pc98run"), // 7.1, item 3
            ("which-program", Kind::Question, "pc98run"),
            ("install-now", Kind::Question, "pc98run"),
            ("private-copy-only", Kind::Stop, "pc98run"), // 7.3
            ("patch-not-checked", Kind::Note, "pc98run"), // 7.5
            ("packed-file", Kind::Stop, "pc98run"),
            ("basic-part-missing", Kind::Stop, "pc98play"),
        ] {
            let message = table.message(code).unwrap_or_else(|| panic!("{code} is missing"));
            assert_eq!(message.kind, kind, "{code}");
            assert!(message.by.iter().any(|name| name == by), "{code}");
        }
    }

    #[test]
    fn faults_in_a_file_are_found() {
        let good = FILE;
        let broken = |from: &str, to: &str| {
            assert!(good.contains(from), "{from}");
            Table::from_json(good.replacen(from, to, 1).as_bytes()).unwrap_err()
        };
        assert_eq!(broken("\"ja\": \"空\"", "\"jp\": \"空\""), "empty: \"ja\" is missing");
        assert_eq!(broken("\"ja\": \"空\"", "\"ja\": \" \""), "empty must be one line of text");
        assert_eq!(broken("\"empty\": {", "\"emty\": {"), "texts: \"empty\" is missing");
        assert_eq!(broken("\"texts\": {", "\"texts\": {\"new\": 1,"), "texts: \"new\" is not known");
        assert_eq!(broken("ディスク{number}\"", "ディスク\""), "disk: both languages need the same places for values");
        assert_eq!(broken("\"code\": \"file\"", "\"code\": \"bad-state\""), "bad-state occurs twice");
        assert!(broken("\"kind\": \"note\"", "\"kind\": \"stop\"").ends_with("does not say what to do"));
        assert!(broken("\"by\": [\"pc98play\"]", "\"by\": []").ends_with("nobody shows it"));
        assert_eq!(broken("\"format\": 1", "\"format\": 2"), "only format 1 is known");
    }

    #[test]
    fn values_are_filled_in_once() {
        assert_eq!(fill("{a} and {b}, {c}", &[("a", "{b}"), ("b", "2")]), "{b} and 2, {c}");
        assert_eq!(fill("}{ {", &[("", "x")]), "}{ {");
        assert_eq!(places("{b} {a} {"), ["a", "b"]);
    }

    #[test]
    fn a_message_becomes_a_question_file() {
        let table = Table::built_in();
        for message in table.messages() {
            let values: Vec<_> = places(&message.text.en).into_iter().map(|name| (name, "X")).collect();
            for lang in Lang::ALL {
                let choices = ["GAME.EXE".to_owned(), "SETUP.EXE".to_owned()];
                let choices = if message.kind == Kind::Question { &choices[..] } else { &[] };
                let question = message.question(lang, "Title", &values, choices);
                question.to_json().unwrap();
                assert_eq!(question.choices.is_empty(), message.kind != Kind::Question);
                let left = question.choices.iter().chain([&question.text]).any(|text| text.contains('{'));
                assert!(!left, "{}: a place in the advice or in an answer is not in the text", message.code);
            }
        }
    }

    #[test]
    fn the_language_comes_from_the_setting_or_the_desktop() {
        for (locale, lang) in [
            ("ja_JP.UTF-8", Lang::Ja),
            ("ja", Lang::Ja),
            ("en_GB.UTF-8", Lang::En),
            ("C", Lang::En),
            ("", Lang::En),
            ("jam", Lang::En),
        ] {
            assert_eq!(Lang::choose(Language::Auto, locale), lang, "{locale}");
        }
        assert_eq!(Lang::choose(Language::English, "ja_JP"), Lang::En);
        assert_eq!(Lang::choose(Language::Japanese, "C"), Lang::Ja);
    }
}
