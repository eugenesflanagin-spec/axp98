// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! A person in front of the window: keys, mouse, clipboard, and what is really on the screen.
//!
//! `tests/room.sh x11` and `tests/room.sh wayland` run these tests on a private screen. Everywhere else they are left
//! out.

mod common;

use std::{
    fs,
    io::Write,
    os::unix::fs::PermissionsExt,
    process::{Command as Process, Stdio},
    time::{Duration, Instant},
};

use common::{Folder, Line, Player, count, job, program};
use pc98_contract::{
    control::{Command, DrawingPath, Event, PictureOf, Session, Setting, StopReason},
    job::{Display, Drawing, Job, KeyMode, Pace, Shape},
    sha256,
};

const RIGHT_CTRL: &str = "105";
const ALT: &str = "64";

/// The X display with the picture of the whole screen.
fn screen() -> String {
    std::env::var("AXP98_TEST_SCREEN").expect("start these tests with tests/room.sh")
}

fn is_wayland() -> bool {
    std::env::var_os("WAYLAND_DISPLAY").is_some()
}

/// The scaling of the desktop: 1.5 for 150 %.
fn scale() -> f64 {
    std::env::var("ROOM_SCALE").ok().and_then(|scale| scale.parse().ok()).unwrap_or(1.0)
}

/// With scaling, a desktop gives sizes in whole units of its own, so a window can be a little larger or smaller. That
/// can happen twice: for the height, and for the width that fits to it.
fn assert_size(found: (u32, u32), expected: (u32, u32)) {
    let off = if scale() == 1.0 { 0 } else { (2.0 * scale()).ceil() as u32 };
    let is_near = found.0.abs_diff(expected.0) <= off && found.1.abs_diff(expected.1) <= off;
    assert!(is_near, "{found:?} instead of {expected:?}");
}

fn wait(milliseconds: u64) {
    std::thread::sleep(Duration::from_millis(milliseconds));
}

/// Moves the keyboard and the mouse, as a person would. Keys are given as numbers where the name is not enough:
/// `xdotool` also presses Left Ctrl for "Control_R".
fn hands(words: &str) -> String {
    let output = Process::new("xdotool").args(words.split(' ')).env("DISPLAY", screen()).output().unwrap();
    assert!(output.status.success(), "{words}: {}", String::from_utf8_lossy(&output.stderr));
    wait(120);
    String::from_utf8(output.stdout).unwrap()
}

fn with_panel_key(key: &str) {
    hands(&format!("keydown {RIGHT_CTRL}"));
    hands(&format!("key {key}"));
    hands(&format!("keyup {RIGHT_CTRL}"));
}

/// The whole screen as red, green, blue and one more byte for each point.
fn look() -> Vec<u8> {
    let output =
        Process::new("import").args(["-window", "root", "-depth", "8", "rgba:-"]).env("DISPLAY", screen()).output();
    let picture = output.unwrap().stdout;
    assert_eq!(picture.len(), 1600 * 1000 * 4);
    picture
}

/// Waits until a window can be seen on the empty screen, and then until it has the keyboard. On a busy PC this takes
/// longer than usual.
fn wait_for_the_window() {
    wait(200);
    let until = Instant::now() + Duration::from_secs(20);
    loop {
        let picture = look();
        if picture.as_chunks::<4>().0.iter().any(|point| point != &picture[..4]) {
            break;
        }
        assert!(Instant::now() < until, "there is no window");
        wait(100);
    }
    wait(500);
    if !is_wayland() {
        // Not every window manager gives a new window the keyboard.
        hands(&format!("windowfocus {}", window()));
    }
}

/// The points of the screen in a rectangle, only every `step`th one.
fn part(picture: &[u8], (x, y): (usize, usize), (width, height): (usize, usize), step: usize) -> Vec<u8> {
    let mut points = Vec::new();
    for row in (y..y + height).step_by(step) {
        for column in (x..x + width).step_by(step) {
            points.extend_from_slice(&picture[(row * 1600 + column) * 4..][..3]);
            points.push(255);
        }
    }
    points
}

struct Desk {
    player: Player,
    line: Line,
    folder: Folder,
}

impl Desk {
    fn new(name: &str, change: impl FnOnce(&mut Job)) -> Self {
        let folder = Folder::new(name);
        let mut job = job(&folder);
        job.control.as_mut().unwrap().pace = Pace::Real;
        job.window.drawing = Drawing::Software;
        change(&mut job);
        hands("mousemove 1500 900");
        let mut player = Player::start(&job, &folder);
        let mut line = player.connect();
        line.next();
        wait_for_the_window();
        hands("mousemove 800 500");
        wait(200);
        Self { player, line, folder }
    }

    fn text_of(&mut self, word: &str) -> String {
        self.line.text_of(word)
    }

    /// True while the machine runs.
    fn runs(&mut self) -> bool {
        let mut time = || {
            self.line.text();
            self.line.heard.last().unwrap().time
        };
        let before = time();
        wait(150);
        time() > before
    }

    fn picture(&mut self, of: PictureOf) -> (u32, u32, String) {
        let file = self.folder.path(&format!("{}.png", self.line.heard.len()));
        match self.line.ask(Command::Screenshot { file, of }) {
            Event::Picture { width, height, sha256, .. } => (width, height, sha256),
            other => panic!("{other:?}"),
        }
    }

    fn end(mut self) {
        self.line.done(Command::Quit { lose_changes: false });
        assert_eq!(self.player.end().code(), Some(0));
    }
}

fn window() -> String {
    hands("search --onlyvisible --name ^Test.Title").lines().last().unwrap().to_owned()
}

/// Where the picture of the machine begins on the screen: below the title bar, if there is one.
fn corner(picture: &[u8], size: (usize, usize)) -> (usize, usize) {
    let white = |x: usize, y: usize| picture[(y * 1600 + x) * 4..][..3] == [255; 3];
    // The test pattern has a white line around it.
    for y in 0..=1000 - size.1 {
        for x in 0..=1600 - size.0 {
            if (0..size.0).step_by(7).all(|along| white(x + along, y) && white(x + along, y + size.1 - 1))
                && (0..size.1).step_by(7).all(|down| white(x, y + down) && white(x + size.0 - 1, y + down))
            {
                return (x, y);
            }
        }
    }
    panic!("the picture is not on the screen");
}

/// All ways of drawing put the same points on the screen, and they are those that the machine has made.
#[test]
#[ignore = "needs tests/room.sh"]
fn what_is_on_the_screen() {
    let session = if is_wayland() { "wayland" } else { "x11" };
    let mut sums = Vec::new();
    for (wish, path) in [(Drawing::Software, "software"), (Drawing::OpenGl, "opengl"), (Drawing::Gpu, "gpu")] {
        let mut desk = Desk::new("screen", |job| {
            job.control.as_mut().unwrap().pace = Pace::Steps;
            job.window.drawing = wish;
        });
        desk.line.run_until(1.5);
        let machine = desk.picture(PictureOf::Machine);
        // Notes lie over the picture for a while.
        wait(6500);
        let screen = look();
        let corner = corner(&screen, (1280, 800));
        let seen = part(&screen, corner, (1280, 800), 2);
        assert_eq!(sha256::hex(&seen), machine.2, "{path}");
        // Every point is two points large.
        let large = part(&screen, corner, (1280, 800), 1);
        assert!(large.as_chunks::<{ 1280 * 4 }>().0.iter().enumerate().all(|(row, line)| {
            line.as_chunks::<4>()
                .0
                .iter()
                .enumerate()
                .all(|(column, point)| point == &seen[(row / 2 * 640 + column / 2) * 4..][..4])
        }));
        // With a desktop scaling, the window can be a little larger than the picture.
        let (width, height, sum) = desk.picture(PictureOf::Window);
        assert!((1280..=1283).contains(&width) && (800..=803).contains(&height), "{width} x {height}");
        if (width, height) == (1280, 800) {
            assert_eq!(sum, sha256::hex(&large), "{path}");
        }
        let window = desk.line.events().into_iter().find(|event| matches!(event, Event::Window { .. })).cloned();
        match window {
            Some(Event::Window { session: ours, path: way, driver }) => {
                println!("{session}: {way} with {driver}");
                assert_eq!((ours.to_string(), way.to_string()), (session.into(), path.into()));
            }
            other => panic!("{other:?}"),
        }
        sums.push(machine.2);
        desk.end();
    }
    assert!(sums.iter().all(|sum| *sum == sums[0]), "{sums:?}");
}

/// Without a graphics driver, the processor draws, and the title runs all the same.
#[test]
#[ignore = "needs tests/room.sh"]
fn without_a_graphics_driver() {
    for wish in [Drawing::Auto, Drawing::Gpu] {
        let folder = Folder::new("driver");
        let mut job = job(&folder);
        job.window.drawing = wish;
        let file = folder.path("job.json");
        fs::write(&file, job.to_json().unwrap().pretty()).unwrap();
        let mut start = program();
        start.arg("--job").arg(&file).env("VK_DRIVER_FILES", "/nonexistent").env("LIBGL_DRIVERS_PATH", "/nonexistent");
        start.env("__EGL_VENDOR_LIBRARY_FILENAMES", "/nonexistent");
        let mut player = Player { child: start.spawn().unwrap(), socket: folder.path("control") };
        let mut line = player.connect();
        line.run_until(1.0);
        let software = Event::Window {
            session: if is_wayland() { Session::Wayland } else { Session::X11 },
            path: DrawingPath::Software,
            driver: "software".into(),
        };
        assert!(line.events().contains(&&software), "{:?}", line.events());
        line.done(Command::Quit { lose_changes: false });
        player.end();
    }
}

#[test]
#[ignore = "needs tests/room.sh"]
fn keys_and_the_panel() {
    let mut desk = Desk::new("keys", |_| {});
    hands("keydown a");
    wait(1000);
    // Held for a second, it is still one key that went down once. The PC-98 repeats keys by itself.
    assert_eq!(desk.text_of("Key"), "Key     1D a down");
    hands("keyup a");
    assert_eq!(desk.text_of("Key"), "Key     1D a up");
    for (key, name) in [("Return", "return"), ("Escape", "esc"), ("Left", "left"), ("KP_5", "kp-5"), ("F10", "f10")] {
        hands(&format!("key {key}"));
        assert!(desk.text_of("Key").ends_with(&format!("{name} up")), "{key}: {}", desk.text_of("Key"));
    }
    // A key that keeps its state, as on a PC-98.
    hands("key Caps_Lock");
    assert!(desk.text_of("Key").ends_with("caps down"));
    hands("key Caps_Lock");
    assert!(desk.text_of("Key").ends_with("caps up"));

    hands("key F2");
    hands("keydown b");
    assert!(desk.runs());
    hands(&format!("key {RIGHT_CTRL}"));
    wait(200);
    assert!(!desk.runs());
    assert_eq!(count(&desk.folder.path("title/media/disk 1.hdm")), 1);
    hands("key Escape");
    wait(200);
    assert!(desk.runs());
    // The panel let go of the key, and its own keys did not reach the machine.
    assert_eq!(desk.text_of("Key"), "Key     2D b up");
    hands("keyup b");

    // Ctrl+Alt+Enter is the way for keyboards without that key.
    hands("key ctrl+alt+Return");
    wait(200);
    assert!(!desk.runs());
    hands("key ctrl+alt+Return");
    wait(200);
    assert!(desk.runs());

    // The upper edge is another one, but only for a pointer that stays there.
    let screen = look();
    let (x, y) = corner(&screen, (1280, 800));
    hands(&format!("mousemove {} {}", x + 600, y + 1));
    assert!(desk.runs());
    hands(&format!("mousemove {} {}", x + 600, y + 300));
    wait(500);
    assert!(desk.runs());
    hands(&format!("mousemove {} {}", x + 600, y + 1));
    wait(700);
    assert!(!desk.runs());
    desk.end();
}

#[test]
#[ignore = "needs tests/room.sh"]
fn the_mouse_is_caught_and_freed() {
    let mut desk = Desk::new("mouse", |_| {});
    let start = desk.text_of("Mouse");
    assert_eq!(start, "Mouse   320, 200");
    hands("mousemove_relative -- 50 0");
    assert_eq!(desk.text_of("Mouse"), start);
    // The first click catches the mouse and goes no further.
    hands("click 1");
    assert_eq!(desk.text_of("Mouse"), start);
    hands("mousemove_relative -- 37 -21");
    let place = desk.text_of("Mouse");
    if scale() == 1.0 {
        assert_eq!(place, "Mouse   357, 179");
    } else {
        // This desktop makes its own steps from those of the screen around it, and rounds.
        let mut numbers = place["Mouse".len()..].split(',').map(|number| number.trim().parse::<f64>().unwrap());
        let (x, y) = (numbers.next().unwrap(), numbers.next().unwrap());
        assert!((x - 320.0 - 37.0 / scale()).abs() <= 1.0 && (y - 200.0 + 21.0 / scale()).abs() <= 1.0, "{place}");
    }
    if !is_wayland() {
        assert_eq!(hands(&format!("getwindowname {}", window())).trim(), "Test Title - Right Ctrl frees the mouse");
    }
    hands("mousedown 1");
    hands("mousedown 3");
    assert_eq!(desk.text_of("Mouse"), format!("{place} left right"));
    hands("mouseup 1");
    hands("mouseup 3");
    assert_eq!(desk.text_of("Mouse"), place);
    for free in ["click 2", &format!("key {RIGHT_CTRL}"), "key ctrl+alt+Return"] {
        hands("mousedown 1");
        hands(free);
        hands("mouseup 1");
        hands("mousemove_relative -- 20 20");
        hands("key Escape");
        assert_eq!(desk.text_of("Mouse"), place, "{free}");
        hands("mousemove 800 500");
        hands("click 1");
        assert_eq!(desk.text_of("Mouse"), place, "{free}");
    }
    if !is_wayland() {
        hands(&format!("key {RIGHT_CTRL}"));
        assert_eq!(hands(&format!("getwindowname {}", window())).trim(), "Test Title");
    }
    desk.end();
}

/// The clipboard of the desktop.
fn put(text: &str) {
    let mut program = if is_wayland() { Process::new("wl-copy") } else { Process::new("xclip") };
    if !is_wayland() {
        program.args(["-in", "-selection", "clipboard"]);
    }
    let mut child = program.stdin(Stdio::piped()).stdout(Stdio::null()).stderr(Stdio::null()).spawn().unwrap();
    child.stdin.take().unwrap().write_all(text.as_bytes()).unwrap();
    child.wait().unwrap();
    wait(300);
}

fn get() -> String {
    let mut program = if is_wayland() { Process::new("wl-paste") } else { Process::new("xclip") };
    program.args(if is_wayland() { &["--no-newline"][..] } else { &["-out", "-selection", "clipboard"] });
    String::from_utf8(program.output().unwrap().stdout).unwrap()
}

#[test]
#[ignore = "needs tests/room.sh"]
fn the_panel_key_with_a_letter_or_digit() {
    let mut desk = Desk::new("letters", |_| {});
    with_panel_key("3");
    wait(200);
    assert!(desk.runs());
    let drives: Vec<_> = desk.line.events().into_iter().filter(|event| matches!(event, Event::Drive { .. })).collect();
    assert_eq!(drives.len(), 2, "{drives:?}");
    with_panel_key("c");
    let text = get();
    assert!(text.contains("axp98 test pattern  テスト画面  pc9801ra"), "{text}");
    put("セーブ 5 Ａ");
    with_panel_key("v");
    wait(1000);
    assert!(desk.line.text().iter().any(|line| line.trim() == "セーブ 5 Ａ"), "{:#?}", desk.line.text());
    let (width, height, _) = desk.picture(PictureOf::Window);
    assert_size((width, height), (1280, 800));
    with_panel_key("s");
    wait(300);
    // The height stays, so that the window does not leave the screen.
    let (width, height, _) = desk.picture(PictureOf::Window);
    assert_size((width, height), (1067, 800));
    with_panel_key("s");
    wait(300);
    let (width, height, _) = desk.picture(PictureOf::Window);
    assert_size((width, height), (1280, 800));
    desk.end();
}

#[test]
#[ignore = "needs tests/room.sh"]
fn full_screen() {
    let mut desk = Desk::new("full", |_| {});
    hands(&format!("keydown {ALT}"));
    hands("key Return");
    hands(&format!("keyup {ALT}"));
    wait(800);
    let (width, height, _) = desk.picture(PictureOf::Window);
    // Xvfb describes its monitor as smaller than its screen.
    let monitor = if is_wayland() { (1600, 1000) } else { (1280, 1024) };
    assert_size((width, height), monitor);
    if scale() == 1.0 {
        let (width, height) = (monitor.0 as usize, monitor.0 as usize * 400 / 640);
        assert_eq!(corner(&look(), (width, height)), (0, (monitor.1 as usize - height) / 2));
    }
    desk.line.done(Command::Set(Setting::Fullscreen(false)));
    wait(800);
    let (width, height, _) = desk.picture(PictureOf::Window);
    assert_size((width, height), (1280, 800));
    desk.line.done(Command::Set(Setting::Shape(Shape::Square)));
    desk.end();
}

#[test]
#[ignore = "needs tests/room.sh"]
fn typing_with_the_letters_of_the_keyboard() {
    let mut desk = Desk::new("typing", |job| job.input.keys = KeyMode::Character);
    hands("type Hello+World;(1)");
    wait(800);
    assert!(desk.line.text().iter().any(|line| line.trim() == "Hello+World;(1)"), "{:#?}", desk.line.text());
    // Keys without a letter still go to the machine as keys.
    hands("key Up");
    assert!(desk.text_of("Key").ends_with("up up"), "{}", desk.text_of("Key"));
    desk.end();
}

/// The desktop finds the icon and the group in the task bar with this name.
#[test]
#[ignore = "needs tests/room.sh"]
fn the_name_for_the_desktop() {
    let folder = Folder::new("name");
    let mut job = job(&folder);
    job.title.app_id = "pc98run-test-title".into();
    job.window.drawing = Drawing::Software;
    let file = folder.path("job.json");
    fs::write(&file, job.to_json().unwrap().pretty()).unwrap();
    let log = folder.path("log");
    let mut start = program();
    start.arg("--job").arg(&file).env("WAYLAND_DEBUG", "client").stderr(fs::File::create(&log).unwrap());
    let mut player = Player { child: start.spawn().unwrap(), socket: folder.path("control") };
    let mut line = player.connect();
    line.next();
    wait(500);
    if is_wayland() {
        let log = fs::read_to_string(&log).unwrap();
        assert!(log.contains("set_app_id(\"pc98run-test-title\")") && log.contains("set_title(\"Test Title\")"));
    } else {
        let output = Process::new("xprop").args(["-id", &window(), "WM_CLASS", "_NET_WM_PID"]).output().unwrap();
        let properties = String::from_utf8(output.stdout).unwrap();
        assert!(properties.contains("\"pc98run-test-title\""), "{properties}");
    }
    line.done(Command::Quit { lose_changes: false });
    player.end();
}

/// Another window gets the keyboard.
#[test]
#[ignore = "needs tests/room.sh"]
fn the_focus_goes_away() {
    let mut desk = Desk::new("focus", |_| {});
    hands("click 1");
    hands("keydown b");
    assert_eq!(desk.text_of("Key"), "Key     2D b down");
    let other = Desk::new("other", |_| {});
    assert_eq!(desk.text_of("Key"), "Key     2D b up");
    hands("keyup b");
    let before = desk.text_of("Mouse");
    hands("mousemove_relative -- 30 30");
    assert_eq!(desk.text_of("Mouse"), before);
    // It goes on in the background.
    assert!(desk.runs());
    other.end();
    desk.end();
}

fn press_the_close_button() {
    if is_wayland() {
        hands("key alt+F4");
    } else {
        hands(&format!("windowquit {}", window()));
    }
}

#[test]
#[ignore = "needs tests/room.sh"]
fn closing_the_window() {
    let mut desk = Desk::new("close", |_| {});
    hands("key F2");
    wait(100);
    let media = desk.folder.path("title/media");
    fs::set_permissions(&media, fs::Permissions::from_mode(0o555)).unwrap();
    press_the_close_button();
    wait(500);
    // Something would be lost, so the window stays and asks.
    assert!(!desk.runs());
    fs::set_permissions(&media, fs::Permissions::from_mode(0o755)).unwrap();
    press_the_close_button();
    let rest = desk.line.rest();
    assert_eq!(rest.last(), Some(&Event::Stopped { reason: StopReason::Closed }), "{rest:?}");
    assert_eq!(count(&desk.folder.path("title/media/disk 1.hdm")), 1);
    assert_eq!(desk.player.end().code(), Some(0));
}

/// Another screen inside the room that a test can switch off: an X server, or a Wayland desktop without a monitor.
struct OtherScreen {
    child: std::process::Child,
    name: &'static str,
    value: String,
}

impl OtherScreen {
    fn new() -> Self {
        let sockets = || -> Vec<String> {
            let folder = std::env::var("XDG_RUNTIME_DIR").unwrap();
            let names = fs::read_dir(folder).unwrap().map(|entry| entry.unwrap().file_name().into_string().unwrap());
            names.filter(|name| name.starts_with("wayland-") && !name.ends_with(".lock")).collect()
        };
        let before = sockets();
        let (mut start, name) = if is_wayland() {
            let mut start = Process::new("wayfire");
            start.args(["-c", "/tmp/wayfire.ini"]).env_remove("WAYLAND_DISPLAY").env_remove("DISPLAY");
            start.env("WLR_BACKENDS", "headless").env("WLR_RENDERER", "pixman");
            (start, "WAYLAND_DISPLAY")
        } else {
            let mut start = Process::new("Xvfb");
            start.args([":8", "-screen", "0", "1600x1000x24", "-nolisten", "tcp"]);
            (start, "DISPLAY")
        };
        let child = start.stdout(Stdio::null()).stderr(Stdio::null()).spawn().unwrap();
        let until = Instant::now() + Duration::from_secs(20);
        let value = loop {
            assert!(Instant::now() < until, "the other screen does not start");
            wait(50);
            if is_wayland() {
                if let Some(name) = sockets().into_iter().find(|name| !before.contains(name)) {
                    break name;
                }
            } else if fs::exists("/tmp/.X11-unix/X8").unwrap() {
                break ":8".into();
            }
        };
        wait(300);
        Self { child, name, value }
    }

    /// As in a crash.
    fn switch_off(&mut self) {
        self.child.kill().unwrap();
        self.child.wait().unwrap();
        // What a server leaves behind that was not asked to end.
        let left = if is_wayland() {
            let socket = format!("{}/{}", std::env::var("XDG_RUNTIME_DIR").unwrap(), self.value);
            [format!("{socket}.lock"), socket]
        } else {
            ["/tmp/.X8-lock".into(), "/tmp/.X11-unix/X8".into()]
        };
        left.iter().for_each(|file| _ = fs::remove_file(file));
    }
}

impl Drop for OtherScreen {
    fn drop(&mut self) {
        self.switch_off();
    }
}

/// The desktop breaks down, or it ends before its programs when the user logs out. What the title has written is saved,
/// and nothing stays behind that nobody can see.
#[test]
#[ignore = "needs tests/room.sh"]
fn the_desktop_goes_away() {
    // OpenGL several times: SDL waits there for a desktop that is gone, but not every time.
    let ways = [Drawing::Software, Drawing::Gpu, Drawing::OpenGl, Drawing::OpenGl, Drawing::OpenGl, Drawing::OpenGl];
    let mut faults = Vec::new();
    for (round, drawing) in ways.into_iter().enumerate() {
        for writable in [true, false] {
            let mut other = OtherScreen::new();
            let folder = Folder::new("gone");
            let mut job = job(&folder);
            job.control.as_mut().unwrap().pace = Pace::Real;
            job.window.drawing = drawing;
            let file = folder.path("job.json");
            fs::write(&file, job.to_json().unwrap().pretty()).unwrap();
            let mut start = program();
            start.arg("--job").arg(&file).env(other.name, &other.value).stderr(Stdio::piped());
            let mut player = Player { child: start.spawn().unwrap(), socket: folder.path("control") };
            let mut line = player.connect();
            assert!(line.next().is_some(), "the program does not start");
            wait(700);
            // Not saved yet: that comes one second after the last write.
            line.tap("f2");
            let media = folder.path("title/media");
            if !writable {
                fs::set_permissions(&media, fs::Permissions::from_mode(0o555)).unwrap();
            }
            wait(100);
            other.switch_off();
            let began = Instant::now();
            let code = loop {
                if let Some(status) = player.child.try_wait().unwrap() {
                    break status.code();
                }
                if began.elapsed() > Duration::from_secs(5) {
                    break None;
                }
                wait(20);
            };
            _ = player.child.kill();
            let last = line.rest().pop();
            let mut words = String::new();
            std::io::Read::read_to_string(&mut player.child.stderr.take().unwrap(), &mut words).unwrap();
            let found = (code, count(&media.join("disk 1.hdm")), last, folder.path("control").exists());
            let expected = if writable {
                (Some(0), 1, Some(Event::Stopped { reason: StopReason::Signal }), false)
            } else {
                (Some(1), 0, Some(Event::Stopped { reason: StopReason::Failed }), false)
            };
            let explained = words.contains("The connection to the desktop is broken.")
                && (writable || words.contains("Disk 1 (Part 1) could not be saved."));
            if found != expected || !explained {
                faults.push(format!("{round} {drawing:?}, writable {writable}: {found:?} {words}"));
            }
        }
    }
    assert!(faults.is_empty(), "{faults:#?}");

    // A question is closed without an answer then.
    let folder = Folder::new("gone-ask");
    let file = folder.path("question.json");
    let mut other = OtherScreen::new();
    let mut children = Vec::new();
    for (way, choices) in [("--ask", r#", "choices": ["One", "Two"]"#), ("--message", "")] {
        fs::write(&file, format!(r#"{{"format": 1, "title": "Test Title", "text": "Which?"{choices}}}"#)).unwrap();
        let mut start = program();
        children.push(start.arg(way).arg(&file).env(other.name, &other.value).stdout(Stdio::piped()).spawn().unwrap());
        wait(900);
    }
    other.switch_off();
    wait(1000);
    for (mut child, code) in children.into_iter().zip([3, 0]) {
        let ended = child.try_wait().unwrap();
        _ = child.kill();
        let output = child.wait_with_output().unwrap();
        assert_eq!((ended.and_then(|status| status.code()), output.stdout), (Some(code), Vec::new()));
    }
}

/// Logging out sends several signals, some of them at once. None of them decides that changes are lost.
#[test]
#[ignore = "needs tests/room.sh"]
fn signals_while_a_disk_cannot_be_saved() {
    let mut desk = Desk::new("signals", |_| {});
    hands("key F2");
    wait(100);
    let media = desk.folder.path("title/media");
    fs::set_permissions(&media, fs::Permissions::from_mode(0o555)).unwrap();
    let id = desk.player.child.id().to_string();
    let signal = |names: &[&str]| {
        for name in names {
            assert!(Process::new("kill").args(["-s", name, &id]).status().unwrap().success());
        }
        wait(500);
    };
    for names in [&["TERM"][..], &["TERM"], &["TERM", "HUP"], &["INT", "TERM", "HUP"]] {
        signal(names);
        assert_eq!(desk.player.child.try_wait().unwrap(), None, "{names:?}");
        assert!(!desk.runs());
    }
    fs::set_permissions(&media, fs::Permissions::from_mode(0o755)).unwrap();
    signal(&["TERM", "HUP"]);
    assert_eq!(desk.line.rest().last(), Some(&Event::Stopped { reason: StopReason::Signal }));
    assert_eq!(desk.player.end().code(), Some(0));
    assert_eq!(count(&media.join("disk 1.hdm")), 1);
}

/// The window opens under a pointer that nobody moves: the answer in focus stays the one that the question names.
#[test]
#[ignore = "needs tests/room.sh"]
fn a_pointer_that_rests_chooses_nothing() {
    let folder = Folder::new("rest");
    let file = folder.path("question.json");
    let choices: Vec<_> = (1..=20).map(|number| format!("\"Answer {number}\"")).collect();
    let text = format!(
        r#"{{"format": 1, "title": "Test Title", "text": "Which?", "choices": [{}], "default": 2}}"#,
        choices.join(", ")
    );
    fs::write(&file, text).unwrap();
    for moved in [false, true] {
        // A place in the lower half of the window: X11 opens it at the top of the screen, wayfire in the middle.
        hands(if is_wayland() { "mousemove 560 600" } else { "mousemove 560 400" });
        let child = program().arg("--ask").arg(&file).stdout(Stdio::piped()).spawn().unwrap();
        wait_for_the_window();
        // A hand that only touches the mouse.
        hands("mousemove_relative -- 1 1");
        hands("mousemove_relative -- -1 0");
        if moved {
            // Over the height of a row, because there can be a gap between two of them.
            (0..4).for_each(|_| drop(hands("mousemove_relative -- 0 6")));
        }
        hands("key Return");
        let output = child.wait_with_output().unwrap();
        let answer: u32 = String::from_utf8(output.stdout).unwrap().trim().parse().unwrap();
        // The second answer is not the one that lies under the pointer.
        assert_eq!(answer != 2, moved, "{answer}");
    }

    // The same in the panel of a title: "Go on" is in focus when it opens.
    let mut desk = Desk::new("rest-panel", |_| {});
    hands("mousemove 800 500");
    hands("click 1");
    hands(&format!("key {RIGHT_CTRL}"));
    wait(300);
    assert!(!desk.runs());
    hands("mousemove_relative -- 1 0");
    hands("key Return");
    wait(300);
    assert!(desk.runs());
    desk.end();
}

#[test]
#[ignore = "needs tests/room.sh"]
fn questions_and_messages() {
    let folder = Folder::new("ask");
    let file = folder.path("question.json");
    let ask = |way: &str, choices: &str, act: &dyn Fn()| {
        let text = format!(r#"{{"format": 1, "title": "Test Title", "text": "Which one? どれ？"{choices}}}"#);
        fs::write(&file, text).unwrap();
        let mut start = program();
        let child = start.arg(way).arg(&file).stdout(Stdio::piped()).spawn().unwrap();
        hands("mousemove 1590 990");
        wait_for_the_window();
        act();
        let began = Instant::now();
        let output = child.wait_with_output().unwrap();
        assert!(began.elapsed() < Duration::from_secs(5));
        (output.status.code().unwrap(), String::from_utf8(output.stdout).unwrap())
    };
    let three = r#", "choices": ["One", "Two", "Three"]"#;
    let press = |key: &'static str| move || drop(hands(key));
    assert_eq!(ask("--ask", three, &press("key 2")), (0, "2\n".into()));
    assert_eq!(ask("--ask", three, &press("key Return")), (0, "1\n".into()));
    assert_eq!(ask("--ask", three, &press("key Down Down Return")), (0, "3\n".into()));
    assert_eq!(ask("--ask", three, &press("key Escape")), (3, String::new()));
    assert_eq!(ask("--ask", three, &press_the_close_button), (3, String::new()));
    // More answers than the window has room for: the keys reach all of them.
    let many: Vec<_> = (1..=60).map(|number| format!("\"Answer {number}\"")).collect();
    let many = format!(r#", "choices": [{}]"#, many.join(", "));
    assert_eq!(ask("--ask", &many, &press("key End Return")), (0, "60\n".into()));
    assert_eq!(ask("--ask", &many, &press("key End Up Return")), (0, "59\n".into()));
    assert_eq!(ask("--ask", &many, &press("key End Home Return")), (0, "1\n".into()));
    assert_eq!(ask("--message", "", &press("key Return")), (0, String::new()));
    assert_eq!(ask("--message", "", &press_the_close_button), (0, String::new()));
}

/// The window says why, and closes when that was read.
#[test]
#[ignore = "needs tests/room.sh"]
fn a_start_that_fails() {
    for (act, code) in [("key Return", 1), ("key Escape", 1), ("close", 1), ("key Return", 4)] {
        let folder = Folder::new("start");
        let mut job = job(&folder);
        job.control = None;
        if code == 4 {
            job.folder = Some(folder.path("title"));
        } else {
            fs::remove_file(&job.floppies[1].file).unwrap();
        }
        let file = folder.path("job.json");
        fs::write(&file, job.to_json().unwrap().pretty()).unwrap();
        hands("mousemove 1590 990");
        let mut child = program().arg("--job").arg(&file).stderr(Stdio::piped()).spawn().unwrap();
        wait_for_the_window();
        assert_eq!(child.try_wait().unwrap(), None);
        if act == "close" {
            press_the_close_button()
        } else {
            drop(hands(act))
        }
        let began = Instant::now();
        while child.try_wait().unwrap().is_none() && began.elapsed() < Duration::from_secs(5) {
            wait(20);
        }
        let ended = child.try_wait().unwrap();
        _ = child.kill();
        let output = child.wait_with_output().unwrap();
        assert_eq!(ended.and_then(|status| status.code()), Some(code), "{act}");
        assert_eq!(String::from_utf8(output.stderr).unwrap().lines().count(), 1);
    }
}

/// A display that does not exist: one sentence and an exit code, no crash.
#[test]
#[ignore = "needs tests/room.sh"]
fn a_display_that_is_not_there() {
    let folder = Folder::new("display");
    let mut job = job(&folder);
    job.window.display = if is_wayland() { Display::X11 } else { Display::Wayland };
    let file = folder.path("job.json");
    fs::write(&file, job.to_json().unwrap().pretty()).unwrap();
    let output = program().arg("--job").arg(&file).output().unwrap();
    assert_eq!(output.status.code(), Some(1));
    let text = String::from_utf8(output.stderr).unwrap();
    assert!(text.starts_with("pc98play: No window can be opened: ") && text.lines().count() == 1, "{text}");
    assert!(!folder.path("control").exists());
}
