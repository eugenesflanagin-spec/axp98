// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Starts the real program without a window and talks with it over the control socket.
#![allow(dead_code)]

use std::{
    fs,
    io::{BufRead, BufReader, Write},
    os::unix::net::UnixStream,
    path::{Path, PathBuf},
    process::{Child, Command as Process, ExitStatus, Stdio},
    time::{Duration, Instant},
};

use pc98_contract::{
    control::{Command, Event, KeyAction, Notice, Order},
    engine::Drive,
    job::{BootDevice, Control, Drawing, Floppy, Job, Model, Pace, Title},
    keys,
};

/// Size of a 1.2 MB floppy.
pub const FLOPPY: usize = 1_261_568;

/// A folder that goes away with the test.
pub struct Folder(pub PathBuf);

impl Folder {
    pub fn new(name: &str) -> Self {
        let path = std::env::temp_dir().join(format!("pc98play-{}-{name}", std::process::id()));
        _ = fs::remove_dir_all(&path);
        fs::create_dir_all(path.join("title/media")).unwrap();
        Self(path.canonicalize().unwrap())
    }

    pub fn path(&self, name: &str) -> PathBuf {
        self.0.join(name)
    }
}

impl Drop for Folder {
    fn drop(&mut self) {
        _ = Process::new("chmod").arg("-R").arg("u+rwX").arg(&self.0).status();
        _ = fs::remove_dir_all(&self.0);
    }
}

/// A job with two floppies in the drives and a third one, which runs in steps.
pub fn job(folder: &Folder) -> Job {
    let title = Title { id: "test-title".into(), name: "Test Title".into(), app_id: "pc98run".into() };
    let mut job = Job::new(title, folder.path("title"), Model::Pc9801Ra, BootDevice::Fdd1);
    for number in 1..=3 {
        let file = folder.path(&format!("title/media/disk {number}.hdm"));
        let mut bytes = vec![number as u8; FLOPPY];
        bytes[FLOPPY - 4..].fill(0);
        fs::write(&file, bytes).unwrap();
        let drive = [Some(Drive::Fdd1), Some(Drive::Fdd2), None][number as usize - 1];
        job.floppies.push(Floppy { number, file, label: format!("Part {number}"), protect: false, drive });
    }
    job.machine.date = Some(pc98_contract::job::DateTime::parse("1993-04-01T12:00:00").unwrap());
    if !with_window() {
        // Tests leave the graphics card in peace.
        job.window.drawing = Drawing::Software;
    }
    job.control = Some(Control { socket: folder.path("control"), pace: Pace::Steps });
    job
}

/// An empty D88 image of a 640 KB floppy, with a letter as its name.
pub fn small_floppy(name: u8) -> Vec<u8> {
    let mut disk = vec![0; 0x2B0];
    disk[0] = name;
    // A 640 KB disk with 80 cylinders.
    disk[0x1B] = 0x10;
    for track in 0..160_u8 {
        let start = (disk.len() as u32).to_le_bytes();
        let entry = 0x20 + 4 * usize::from(track);
        disk[entry..entry + 4].copy_from_slice(&start);
        for sector in 1..=8 {
            // Cylinder, head, number, size; eight sectors in the track; nothing special; 512 bytes.
            disk.extend([track / 2, track % 2, sector, 2, 8, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 2]);
            disk.extend([0; 512]);
        }
    }
    let size = (disk.len() as u32).to_le_bytes();
    disk[0x1C..0x20].copy_from_slice(&size);
    disk
}

/// An empty Anex86 hard-disk image with about so many megabytes.
pub fn hard_disk(megabytes: usize) -> Vec<u8> {
    let (heads, sectors, size) = (8, 17, 512);
    let cylinders = (megabytes << 20) / (heads * sectors * size);
    let bytes = cylinders * heads * sectors * size;
    let mut disk = vec![0; 4096 + bytes];
    for (at, value) in [4096, bytes, size, sectors, heads, cylinders].into_iter().enumerate() {
        disk[8 + 4 * at..12 + 4 * at].copy_from_slice(&(value as u32).to_le_bytes());
    }
    disk
}

/// How often the program has written to a disk, which the test pattern counts in the last four bytes.
pub fn count(file: &Path) -> u32 {
    let bytes = fs::read(file).unwrap();
    assert_eq!(bytes.len(), FLOPPY);
    u32::from_le_bytes(*bytes.last_chunk().unwrap())
}

/// The user of the tests wants real windows on the display of the moment.
fn with_window() -> bool {
    std::env::var_os("AXP98_TEST_WINDOW").is_some()
}

pub fn program() -> Process {
    let mut program = Process::new(env!("CARGO_BIN_EXE_pc98play"));
    if !with_window() {
        program.env("SDL_VIDEO_DRIVER", "offscreen");
        // For the case that a test forgets it: no driver of a graphics card is found.
        program.env("VK_DRIVER_FILES", "/nonexistent").env("LIBGL_ALWAYS_SOFTWARE", "1");
    }
    if std::env::var_os("AXP98_TEST_SOUND").is_none() {
        program.env("SDL_AUDIO_DRIVER", "dummy");
    }
    program
}

/// The running program.
pub struct Player {
    pub child: Child,
    pub socket: PathBuf,
}

impl Player {
    pub fn start(job: &Job, folder: &Folder) -> Self {
        let file = folder.path("job.json");
        fs::write(&file, job.to_json().unwrap().pretty()).unwrap();
        let child = program().arg("--job").arg(&file).stdin(Stdio::null()).spawn().unwrap();
        Self { child, socket: job.control.as_ref().unwrap().socket.clone() }
    }

    pub fn connect(&mut self) -> Line {
        self.try_connect().expect("the program has ended")
    }

    /// `None` when the program ended before anybody could talk with it.
    pub fn try_connect(&mut self) -> Option<Line> {
        let until = Instant::now() + Duration::from_secs(20);
        loop {
            match UnixStream::connect(&self.socket) {
                Ok(stream) => return Some(Line::new(stream)),
                Err(error) => assert!(Instant::now() < until, "no socket: {error}"),
            }
            if self.child.try_wait().unwrap().is_some() {
                return None;
            }
            std::thread::sleep(Duration::from_millis(5));
        }
    }

    /// Waits for the end of the program.
    pub fn end(mut self) -> ExitStatus {
        let until = Instant::now() + Duration::from_secs(20);
        loop {
            if let Some(status) = self.child.try_wait().unwrap() {
                return status;
            }
            if Instant::now() > until {
                self.child.kill().unwrap();
                panic!("the program did not end");
            }
            std::thread::sleep(Duration::from_millis(5));
        }
    }
}

impl Drop for Player {
    fn drop(&mut self) {
        _ = self.child.kill();
        _ = self.child.wait();
    }
}

/// A connection.
pub struct Line {
    pub stream: UnixStream,
    input: BufReader<UnixStream>,
    last: u32,
    /// Everything that was heard.
    pub heard: Vec<Notice>,
}

impl Line {
    pub fn new(stream: UnixStream) -> Self {
        stream.set_read_timeout(Some(Duration::from_secs(20))).unwrap();
        let input = BufReader::new(stream.try_clone().unwrap());
        Self { stream, input, last: 0, heard: Vec::new() }
    }

    /// The next event, or `None` at the end.
    pub fn next(&mut self) -> Option<Notice> {
        let mut line = Vec::new();
        self.input.read_until(b'\n', &mut line).ok()?;
        assert_ne!(line.last(), Some(&b' '));
        if line.pop()? != b'\n' {
            return None;
        }
        let notice = Notice::from_json(&line).unwrap_or_else(|error| {
            panic!("{error}: {}", String::from_utf8_lossy(&line));
        });
        self.heard.push(notice.clone());
        Some(notice)
    }

    pub fn send(&mut self, command: Command) -> u32 {
        self.last += 1;
        let line = Order { id: Some(self.last), command }.to_line().unwrap();
        self.stream.write_all(format!("{line}\n").as_bytes()).unwrap();
        self.last
    }

    /// Gives a command and waits for its answer.
    pub fn ask(&mut self, command: Command) -> Event {
        let id = self.send(command);
        loop {
            let notice = self.next().expect("the answer is missing");
            if notice.id == Some(id) {
                return notice.event;
            }
            assert_eq!(notice.id, None);
        }
    }

    pub fn done(&mut self, command: Command) {
        let name = format!("{command:?}");
        assert_eq!(self.ask(command), Event::Done, "{name}");
    }

    pub fn refused(&mut self, command: Command) -> String {
        match self.ask(command) {
            Event::Refused { reason } => reason,
            other => panic!("not refused: {other:?}"),
        }
    }

    pub fn run_until(&mut self, seconds: f64) {
        self.done(Command::RunUntil { seconds });
    }

    pub fn tap(&mut self, key: &str) {
        self.done(Command::Key { key: keys::code(key).unwrap(), action: KeyAction::Tap });
    }

    /// The text screen as lines.
    pub fn text(&mut self) -> Vec<String> {
        match self.ask(Command::Text) {
            Event::Text { lines, layer } => {
                assert!(layer.is_some());
                lines
            }
            other => panic!("no text: {other:?}"),
        }
    }

    /// The line of the text screen that begins with this word.
    pub fn text_of(&mut self, word: &str) -> String {
        self.text().iter().map(|line| line.trim()).find(|line| line.starts_with(word)).unwrap_or_default().to_owned()
    }

    /// Everything that was heard up to now, without times and answers.
    pub fn events(&self) -> Vec<&Event> {
        self.heard.iter().filter(|notice| notice.id.is_none()).map(|notice| &notice.event).collect()
    }

    /// The rest until the connection ends.
    pub fn rest(&mut self) -> Vec<Event> {
        let mut rest = Vec::new();
        while let Some(notice) = self.next() {
            rest.push(notice.event);
        }
        rest
    }
}
