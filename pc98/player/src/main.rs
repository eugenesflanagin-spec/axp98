// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! `pc98play` shows one PC-98 title in a window of its own. `README.md` in this folder describes it.
//!
//! | Thread | Module |
//! |---|---|
//! | main: window, input, panel | [`app`], [`view`], [`layout`], [`keymap`], [`pads`] |
//! | machine: the engine | [`machine`], [`hands`], [`disks`], [`pace`], [`sound`] |
//! | saves | [`disks`] |
//! | sound device | SDL |
//! | control socket | [`control`] |
//! | helpers: reading images, writing pictures | [`disks`], [`app`] |
//! | bell: wakes the main thread | [`mail`] |
//! | desktop: notices when the desktop goes away | `pc98_present::lost`, [`goodbye`] |

mod app;
mod asking;
mod control;
mod disks;
mod engines;
mod frame;
mod goodbye;
mod hands;
mod keymap;
mod layout;
mod machine;
mod mail;
mod pace;
mod pads;
mod pointer;
mod roms;
mod sound;
mod stand_in;
mod system;
mod view;

use std::{ffi::OsString, path::Path, process::ExitCode};

use pc98_contract::{
    control::{Question, exit},
    form::FormError,
    job::Job,
};
// Later: `use pc98_media as media;` and so on.
use stand_in::{media, panel, store};

const HELP: &str = "\
pc98play shows one PC-98 title in a window. The program pc98run starts it.

  pc98play --job FILE      run the title of a job file
  pc98play --ask FILE      show a question and print the number of the answer
  pc98play --message FILE  show a message
  pc98play --version       print the version
  pc98play --help          print this text

Exit codes: 0 good, 1 failed, 2 wrong command line or file, 3 closed without an
answer, 4 this title or this computer cannot do it.
";

/// The largest job or question file that is read.
const LARGEST: u64 = 16 << 20;

fn read(path: &Path) -> Result<Vec<u8>, String> {
    use std::io::Read;
    let file = std::fs::File::open(path).map_err(system::words)?;
    let mut bytes = Vec::new();
    file.take(LARGEST + 1).read_to_end(&mut bytes).map_err(system::words)?;
    if bytes.len() as u64 > LARGEST { Err("the file is too large".into()) } else { Ok(bytes) }
}

/// Reads a file of the contract and does something with it.
fn with<T>(path: &OsString, form: impl Fn(&[u8]) -> Result<T, FormError>, work: impl FnOnce(T) -> u8) -> u8 {
    match read(path.as_ref()).and_then(|bytes| form(&bytes).map_err(|error| error.to_string())) {
        Ok(value) => work(value),
        Err(error) => {
            eprintln!("pc98play: {error}");
            exit::USAGE
        }
    }
}

fn main() -> ExitCode {
    let arguments: Vec<OsString> = std::env::args_os().skip(1).collect();
    let words: Vec<_> = arguments.iter().map(|word| word.to_str().unwrap_or_default()).collect();
    let code = match words[..] {
        ["--job", _] => with(&arguments[1], Job::from_json, app::play),
        ["--ask", _] => with(&arguments[1], Question::from_json, |question| {
            if question.choices.is_empty() {
                eprintln!("pc98play: choices: a question needs answers");
                return exit::USAGE;
            }
            asking::ask(question)
        }),
        ["--message", _] => with(&arguments[1], Question::from_json, asking::message),
        ["--version"] => {
            println!("pc98play {}", env!("CARGO_PKG_VERSION"));
            exit::GOOD
        }
        ["--help"] => {
            print!("{HELP}");
            exit::GOOD
        }
        _ => {
            eprint!("{HELP}");
            exit::USAGE
        }
    };
    ExitCode::from(code)
}
