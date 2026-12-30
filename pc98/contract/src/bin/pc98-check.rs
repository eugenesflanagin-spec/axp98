// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! `pc98-check KIND FILE...` reads files with the same code as pc98play and says what is wrong with them.
//!
//! KIND is `job`, `commands`, `events`, `question` or `piece`. A file of commands or events has one JSON object on
//! each line. With `--print` the file is printed again as this program understood it.

use std::{path::Path, process::ExitCode};

use pc98_contract::{
    control::{Notice, Order, Question, exit},
    form::FormError,
    job::Job,
    roms::RomPiece,
};

fn main() -> ExitCode {
    let mut arguments: Vec<_> = std::env::args_os().skip(1).collect();
    let print = arguments.first().is_some_and(|first| first == "--print");
    if print {
        arguments.remove(0);
    }
    let kind = arguments.first().and_then(|kind| kind.to_str()).unwrap_or("").to_owned();
    let known = ["job", "commands", "events", "question", "piece"].contains(&&*kind);
    if arguments.len() < 2 || !known {
        eprintln!("usage: pc98-check [--print] job|commands|events|question|piece FILE...");
        return exit::USAGE.into();
    }
    let mut good = true;
    for file in &arguments[1..] {
        match check(&kind, Path::new(file)) {
            Ok(text) if print => print!("{text}"),
            Ok(_) => println!("{}: good", file.display()),
            Err(error) => {
                good = false;
                eprintln!("{}: {error}", file.display());
            }
        }
    }
    if good { exit::GOOD.into() } else { exit::FAILED.into() }
}

fn check(kind: &str, path: &Path) -> Result<String, FormError> {
    if kind == "piece" {
        let raw = path.with_extension("bin");
        return RomPiece::load(path)
            .map(|piece| piece.to_json(&raw.file_name().unwrap_or_default().to_string_lossy()).pretty());
    }
    let text = std::fs::read(path).map_err(|error| FormError { place: String::new(), reason: error.to_string() })?;
    let lines = |read: fn(&[u8]) -> Result<String, FormError>| {
        let mut out = String::new();
        for (number, line) in text.split(|byte| *byte == b'\n').enumerate() {
            if !line.is_empty() {
                let line = read(line)
                    .map_err(|error| FormError { place: format!("line {}", number + 1), reason: error.to_string() })?;
                out += &line;
                out.push('\n');
            }
        }
        Ok(out)
    };
    match kind {
        "job" => Job::from_json(&text).map(|job| job.to_json().pretty()),
        "question" => Question::from_json(&text).map(|question| question.to_json().pretty()),
        "commands" => lines(|line| Order::from_json(line).map(|order| order.to_line())),
        _ => lines(|line| Notice::from_json(line).map(|notice| notice.to_line())),
    }
}
