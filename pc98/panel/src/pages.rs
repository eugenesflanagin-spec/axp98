// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! What stands on each page of the panel.

use pc98_contract::{
    control::{Command, DiskSize, Setting},
    engine::Drive,
    job::{DiskSpeed, KeyMode, Language, PadMode, Shape as PictureShape, SoundBoard},
    keys,
};

use crate::{
    draw::{Area, colour},
    facts::{Inside, model_name},
    letters::{cut, tidy, width, wrap},
    messages::{Table, Text},
    page::{Id, LINE, List, Page, ROW, Spot},
    panel::{Act, Asking, Name, Panel, other_drive},
};

/// Height of a line in a list.
const ITEM: i32 = 18;

/// Keys for the panel that PC-98 programs do not need and that a keyboard may have, by SDL's names. The setting takes
/// any other name too.
const PANEL_KEYS: [&str; 7] = ["Right Ctrl", "Right Alt", "F11", "F12", "ScrollLock", "Pause", "Application"];

/// Special keys: the name in the contract and the words on the key.
const SPECIAL: [(&str, &str); 15] = [
    ("stop", "STOP"),
    ("copy", "COPY"),
    ("help", "HELP"),
    ("xfer", "XFER"),
    ("nfer", "NFER"),
    ("home", "HOME CLR"),
    ("roll-up", "ROLL UP"),
    ("roll-down", "ROLL DOWN"),
    ("ins", "INS"),
    ("del", "DEL"),
    ("vf1", "vf.1"),
    ("vf2", "vf.2"),
    ("vf3", "vf.3"),
    ("vf4", "vf.4"),
    ("vf5", "vf.5"),
];

/// Keys that lock on a real PC-98, and GRPH, which does nothing alone.
const HOLD: [(&str, &str); 3] = [("kana", "KANA"), ("caps", "CAPS"), ("grph", "GRPH")];

/// The command for the speed of the next start.
const SPEED_COMMAND: &str = "pc98run --speed fast --remember FILE";

type Button = (Id, Option<char>, String, Act);

impl Panel {
    /// The open page.
    pub(crate) fn page(&self) -> Page<Act> {
        let view = self.views.last().expect("there is always a page");
        match &view.name {
            Name::Disks => self.disks(view.focus, view.first),
            Name::NewDisk => self.new_disk(view.focus),
            Name::Speed => self.speed(view.focus),
            Name::Sound => self.sound(view.focus),
            Name::Picture => self.picture(view.focus),
            Name::Keys => self.keys(view.focus),
            Name::Special => self.special(view.focus),
            Name::Saves => self.saves(view.focus, view.first),
            Name::More => self.more(view.focus),
            Name::About => self.about(view.focus),
            Name::Ask(asking) => self.asking(view.focus, view.first, asking),
        }
    }

    fn sub_page(&self, focus: Option<Id>, title: Text) -> Page<Act> {
        Page::new(self.size, focus, self.text(title), &self.facts.title, self.text(Text::HintPage))
    }

    fn back(&self) -> Button {
        let text = if self.views.len() > 1 { Text::Back } else { Text::GoOn };
        (("back", 0), None, self.text(text).to_owned(), Act::Back)
    }

    /// The last row of a page: what the command is doing or has done, and "Back".
    fn finish(&self, mut page: Page<Act>) -> Page<Act> {
        page.y = page.end - ROW;
        let right = {
            let (id, key, label, act) = self.back();
            page.button(page.left(), id, key, &label, act)
        };
        let room = ((page.right() - right) / 8 - 2).max(0) as usize;
        let status = if self.is_waiting() { Some(self.text(Text::OneMoment)) } else { self.status.as_deref() };
        page.text(right + 16, page.y + 2, &cut(status.unwrap_or_default(), room), colour::KEY);
        page
    }

    /// "These choices hold until the window is closed."
    fn how_long(&self) -> &'static str {
        self.text(if self.facts.settings_kept { Text::SettingsKept } else { Text::SettingsLast })
    }

    fn set(setting: Setting) -> Act {
        Act::Give(Command::Set(setting), None)
    }

    fn on_off(&self, now: bool, make: fn(bool) -> Setting) -> Vec<(String, bool, Act)> {
        let value = |flag: bool, text| (self.text(text).to_owned(), now == flag, Self::set(make(flag)));
        vec![value(false, Text::Off), value(true, Text::On)]
    }

    // ---- the first page

    fn disks(&self, focus: Option<Id>, first: usize) -> Page<Act> {
        let target = self.target_drive();
        let other = other_drive(target);
        let names = [("drive", self.drive_name(target)), ("other", self.drive_name(other))];
        let help = self.say(Text::HintDisks, &names);
        let machine = format!("{}, {} MHz", model_name(self.facts.model), number(self.facts.mhz));
        let mut page = Page::new(self.size, focus, &self.facts.title, &machine, &help);

        for drive in [Drive::Fdd1, Drive::Fdd2] {
            self.drive_row(&mut page, drive);
        }
        if self.facts.model.has_cd_drive() {
            self.drive_row(&mut page, Drive::Cd);
        }
        self.state_row(&mut page);
        page.gap(4);

        let buttons = self.disks_buttons(target);
        let mut trial = page.clone();
        trial.buttons(buttons.clone());
        let bottom = page.end - (trial.y - page.y);

        if self.facts.disks.is_empty() {
            page.paragraph(self.text(Text::NoDisks), colour::SOFT);
        } else {
            let choice = [Drive::Fdd1, Drive::Fdd2]
                .map(|drive| (self.drive_name(drive).to_owned(), drive == target, Act::Target(drive)));
            page.choice("target", self.text(Text::GoesInto), choice.into());
            page.gap(4);
            let list = page.window("disk", self.facts.disks.len(), first, ITEM, bottom - 6);
            self.list(&mut page, list, |panel, page, at, area| panel.disk_row(page, at, area));
        }
        page.y = bottom;
        page.buttons(buttons);
        page
    }

    fn disks_buttons(&self, target: Drive) -> Vec<Button> {
        let button = |id, key, text, act| ((id, 0), Some(key), self.text(text).to_owned(), act);
        let mut buttons = vec![
            button("new-disk", 'N', Text::NewDisk, Act::Open(Name::NewDisk)),
            button("add-disk", 'A', Text::AddDisk, Act::Add(target)),
        ];
        if self.facts.model.has_cd_drive() {
            buttons.push(button("add-cd", 'C', Text::AddCd, Act::Add(Drive::Cd)));
        }
        buttons.extend([
            button("saves", 'E', Text::Saves, Act::Open(Name::Saves)),
            button("copy", 'T', Text::CopyText, Act::Give(Command::Copy, Some(self.text(Text::DidCopy).to_owned()))),
            button("speed", 'S', Text::Speed, Act::Open(Name::Speed)),
            button("sound", 'O', Text::Sound, Act::Open(Name::Sound)),
            button("picture", 'P', Text::Picture, Act::Open(Name::Picture)),
            button("keys", 'K', Text::Keys, Act::Open(Name::Keys)),
            button("more", 'M', Text::More, Act::Open(Name::More)),
            button("go-on", 'G', Text::GoOn, Act::GoOn),
        ]);
        buttons
    }

    /// Name of the drive, the disk in it, notes, and "Take out".
    fn drive_row(&self, page: &mut Page<Act>, drive: Drive) {
        let y = page.y + 2;
        page.text(page.left(), y, self.drive_name(drive), colour::INK);
        let start = page.left() + 12 * 8;
        match self.facts.inside(drive) {
            None => page.text(start, y, self.text(Text::Empty), colour::SOFT),
            Some(Inside { number, label, protect }) => {
                let take = self.text(Text::TakeOut);
                let button = page.right() - (width(take) as i32 + 2) * 8;
                page.button(button, ("take-out", drive as usize), None, take, Act::Eject(drive));
                let mut notes = Vec::new();
                if *protect && drive != Drive::Cd {
                    notes.push(self.text(Text::Protected));
                }
                if self.facts.last_read == Some(drive) {
                    notes.push(self.text(Text::ReadLast));
                }
                let notes = notes.join(self.text(Text::Comma));
                let end = button - 16 - width(&notes) as i32 * 8;
                page.text(end, y, &notes, colour::SOFT);
                let mut room = ((end - start) / 8 - 1).max(0) as usize;
                let mut x = start;
                if let Some(number) = number {
                    let disk = self.say(Text::Disk, &[("number", &number.to_string())]);
                    page.text(x, y, &disk, if *label == disk { colour::INK } else { colour::SOFT });
                    if *label == disk {
                        room = 0;
                    }
                    let used = width(&disk) + 1;
                    x += used as i32 * 8;
                    room = room.saturating_sub(used);
                }
                page.text(x, y, &cut(label, room), colour::INK);
            }
        }
        page.gap(ROW + 1);
    }

    /// One line on how things stand: what a command does, a failed save with "Try again", or whether all is saved.
    fn state_row(&self, page: &mut Page<Act>) {
        let room = page.columns();
        let y = page.y + 2;
        if self.is_waiting() {
            page.text(page.left(), y, self.text(Text::OneMoment), colour::KEY);
        } else if let Some((disk, _)) = &self.facts.failed {
            let again = self.text(Text::TryAgain);
            let button = page.right() - (width(again) as i32 + 2) * 8;
            let act = Act::Give(Command::Save, Some(self.text(Text::AllSaved).to_owned()));
            page.button(button, ("try-again", 0), None, again, act);
            let message = Table::built_in().message("save-failed").expect("a test looks for every code used here");
            let (text, _) = message.say(self.lang(), &[("disk", &cut(&tidy(disk), 20))]);
            page.text(page.left(), y, &cut(&text, ((button - page.left()) / 8 - 1) as usize), colour::ALARM);
        } else if let Some(status) = &self.status {
            page.text(page.left(), y, &cut(status, room), colour::KEY);
        } else if self.facts.unsaved.is_empty() {
            page.text(page.left(), y, self.text(Text::AllSaved), colour::SOFT);
        } else {
            // The names are cut and not the sentence, so that its end can be read.
            let disks = tidy(&self.facts.unsaved.join(self.text(Text::Comma)));
            let rest = width(&self.say(Text::NotSaved, &[("disks", "")]));
            let text = self.say(Text::NotSaved, &[("disks", &cut(&disks, room.saturating_sub(rest)))]);
            page.text(page.left(), y, &text, colour::INK);
        }
        page.gap(ROW);
    }

    /// Draws the visible lines of a list, with a row at each end that tells how many more there are.
    fn list(&self, page: &mut Page<Act>, list: List, row: impl Fn(&Self, &mut Page<Act>, usize, Area)) {
        page.list = Some(list);
        let area = |page: &Page<Act>| Area::new(page.left() - 8, page.y, page.right() - page.left() + 16, ITEM);
        let more = |page: &mut Page<Act>, id: Id, text, count: usize, line| {
            if count > 0 {
                let text = self.say(text, &[("count", &count.to_string())]);
                let spot = Spot { id, area: area(page), act: Act::Show(line), key: None, mouse_only: true };
                let ink = page.spot(spot, None, colour::SOFT);
                page.text(page.left() + 4 * 8, page.y + 1, &text, ink);
            }
            page.y += ITEM;
        };
        let after = list.all - list.first - list.shown;
        let scrolls = list.shown < list.all;
        if scrolls {
            more(page, ("list-up", 0), Text::MoreAbove, list.first, list.first.saturating_sub(list.shown));
        }
        for at in list.first..list.first + list.shown {
            row(self, page, at, area(page));
            page.y += ITEM;
        }
        if scrolls {
            let line = (list.first + 2 * list.shown - 1).min(list.all - 1);
            more(page, ("list-down", 0), Text::MoreBelow, after, line);
        }
    }

    fn disk_row(&self, page: &mut Page<Act>, at: usize, area: Area) {
        let disk = &self.facts.disks[at];
        let spot = Spot { id: ("disk", at), area, act: Act::Insert(at), key: None, mouse_only: false };
        let ink = page.spot(spot, None, colour::INK);
        let dark = ink == colour::DARK;
        let inside = [Drive::Fdd1, Drive::Fdd2]
            .into_iter()
            .find(|drive| self.facts.inside(*drive).is_some_and(|inside| inside.number == Some(disk.number)));
        let named = self.named.iter().find(|(number, _)| *number == disk.number);
        let (note, own) = match (inside, named) {
            (Some(drive), _) => (self.say(Text::InDrive, &[("drive", self.drive_name(drive))]), colour::SOFT),
            (None, Some((_, words))) => (self.say(Text::ScreenSays, &[("words", &cut(words, 24))]), colour::KEY),
            (None, None) => (String::new(), ink),
        };
        let y = page.y + 1;
        let number = format!("{:>3}", disk.number);
        page.text(page.left(), y, &number, if dark { ink } else { colour::KEY });
        let start = page.left() + (number.len() as i32 + 1) * 8;
        let end = page.right() - width(&note) as i32 * 8;
        page.text(end, y, &note, if dark { ink } else { own });
        let label =
            if disk.label.is_empty() { self.say(Text::Disk, &[("number", number.trim())]) } else { disk.label.clone() };
        page.text(start, y, &cut(&label, ((end - start) / 8 - 1).max(0) as usize), ink);
    }

    // ---- the other pages

    fn new_disk(&self, focus: Option<Id>) -> Page<Act> {
        let mut page = self.sub_page(focus, Text::NewDisk);
        page.paragraph(self.text(Text::NewDiskAbout), colour::SOFT);
        page.gap(10);
        let sizes = [(DiskSize::Large, Text::SizeLarge), (DiskSize::Small, Text::SizeSmall)];
        let sizes = sizes.map(|(size, text)| (self.text(text).to_owned(), size == self.new_size, Act::NewSize(size)));
        page.choice("size", self.text(Text::Size), sizes.into());
        page.gap(8);
        let drives = [Some(Drive::Fdd1), Some(Drive::Fdd2), None].map(|drive| {
            let name = drive.map_or(self.text(Text::NoDrive), |drive| self.drive_name(drive));
            (name.to_owned(), drive == self.new_drive, Act::NewDrive(drive))
        });
        page.choice("new-drive", self.text(Text::NewDiskGoes), drives.into());
        page.gap(16);
        page.buttons(vec![(("make", 0), None, self.text(Text::MakeDisk).to_owned(), Act::Make)]);
        self.finish(page)
    }

    fn speed(&self, focus: Option<Id>) -> Page<Act> {
        let facts = &self.facts;
        let mut page = self.sub_page(focus, Text::Speed);
        let values = [("model", model_name(facts.model)), ("mhz", &number(facts.mhz))];
        page.paragraph(&self.say(Text::SpeedNow, &values), colour::INK);
        page.gap(4);
        page.paragraph(self.text(Text::SpeedHow), colour::SOFT);
        page.paragraph(SPEED_COMMAND, colour::KEY);
        page.paragraph(self.text(Text::SpeedWords), colour::SOFT);
        page.gap(12);
        let speeds = [(DiskSpeed::Fast, Text::DiskFast), (DiskSpeed::Real, Text::DiskReal)].map(|(speed, text)| {
            (self.text(text).to_owned(), speed == facts.settings.disk, Self::set(Setting::Disk(speed)))
        });
        page.choice("disk-speed", self.text(Text::DiskWaiting), speeds.into());
        page.paragraph(self.text(Text::DiskAbout), colour::SOFT);
        page.gap(12);
        page.choice("smooth", self.text(Text::Smooth), self.on_off(facts.settings.smooth, Setting::Smooth));
        let percent = number((60.0 / facts.picture_hz.max(1.0) - 1.0) * 100.0);
        page.paragraph(&self.say(Text::SmoothAbout, &[("percent", &percent)]), colour::SOFT);
        page.gap(8);
        page.paragraph(self.how_long(), colour::SOFT);
        self.finish(page)
    }

    fn sound(&self, focus: Option<Id>) -> Page<Act> {
        let facts = &self.facts;
        let mut page = self.sub_page(focus, Text::Sound);
        let volume = facts.settings.volume;
        // The present value is always among them, so that the focus begins there and not at silence.
        let mut values: Vec<u8> = (0..=100).step_by(10).chain([volume]).collect();
        values.sort_unstable();
        values.dedup();
        let values =
            values.into_iter().map(|value| (format!("{value:>3}"), value == volume, Self::set(Setting::Volume(value))));
        page.choice("volume", self.text(Text::Volume), values.collect());
        page.gap(4);
        page.paragraph(&self.say(Text::VolumeNow, &[("volume", &volume.to_string())]), colour::INK);
        page.gap(12);
        let board = match facts.board {
            SoundBoard::Board26k => "PC-9801-26K",
            SoundBoard::Board86 => "PC-9801-86",
            SoundBoard::Both => "PC-9801-86 + PC-9801-26K",
            SoundBoard::None => self.text(Text::BoardNone),
        };
        page.paragraph(&self.say(Text::Board, &[("board", board)]), colour::INK);
        page.gap(4);
        page.paragraph(self.text(Text::MidiAbout), colour::SOFT);
        page.gap(12);
        page.paragraph(self.how_long(), colour::SOFT);
        self.finish(page)
    }

    fn picture(&self, focus: Option<Id>) -> Page<Act> {
        let settings = &self.facts.settings;
        let mut page = self.sub_page(focus, Text::Picture);
        let mut scales: Vec<Option<u8>> = std::iter::once(None).chain((1..=6).map(Some)).collect();
        if !scales.contains(&settings.scale) {
            scales.push(settings.scale);
        }
        let scales = scales.into_iter().map(|scale| {
            let times = |times: u8| self.say(Text::ScaleTimes, &[("number", &times.to_string())]);
            let name = scale.map_or_else(|| self.text(Text::ScaleAuto).to_owned(), times);
            (name, scale == settings.scale, Self::set(Setting::Scale(scale)))
        });
        page.choice("scale", self.text(Text::Scale), scales.collect());
        page.gap(12);
        let shapes = [(PictureShape::Square, Text::ShapeSquare), (PictureShape::FourThree, Text::ShapeMonitor)];
        let shapes = shapes.map(|(shape, text)| {
            (self.text(text).to_owned(), shape == settings.shape, Self::set(Setting::Shape(shape)))
        });
        page.choice("shape", self.text(Text::Shape), shapes.into());
        page.gap(12);
        page.choice("full-screen", self.text(Text::FullScreen), self.on_off(settings.fullscreen, Setting::Fullscreen));
        page.paragraph(self.text(Text::FullScreenAbout), colour::SOFT);
        page.gap(12);
        let languages = [
            (Language::Auto, Text::LanguageAuto),
            (Language::English, Text::LanguageEnglish),
            (Language::Japanese, Text::LanguageJapanese),
        ];
        let languages = languages.map(|(language, text)| {
            (self.text(text).to_owned(), language == settings.language, Self::set(Setting::Language(language)))
        });
        page.choice("language", self.text(Text::Language), languages.into());
        page.gap(12);
        page.paragraph(self.how_long(), colour::SOFT);
        self.finish(page)
    }

    fn keys(&self, focus: Option<Id>) -> Page<Act> {
        let facts = &self.facts;
        let settings = &facts.settings;
        let mut page = self.sub_page(focus, Text::Keys);
        let modes = [(KeyMode::Position, Text::KeyPosition), (KeyMode::Character, Text::KeyCharacter)];
        let modes = modes
            .map(|(mode, text)| (self.text(text).to_owned(), mode == settings.keys, Self::set(Setting::Keys(mode))));
        page.choice("key-mode", self.text(Text::KeyMode), modes.into());
        page.paragraph(self.text(Text::KeyModeAbout), colour::SOFT);
        page.gap(8);
        let mut names: Vec<&str> = PANEL_KEYS.to_vec();
        names.retain(|name| *name == settings.panel_key || facts.key_places.iter().all(|(_, place)| place != name));
        if !names.contains(&&*settings.panel_key) {
            names.push(&settings.panel_key);
        }
        let names = names.into_iter().map(|name| {
            let chosen = name == settings.panel_key;
            (key_label(name), chosen, Self::set(Setting::PanelKey(name.to_owned())))
        });
        page.choice("panel-key", self.text(Text::PanelKey), names.collect());
        page.paragraph(self.text(Text::PanelKeyAbout), colour::SOFT);
        page.gap(8);
        let modes =
            [(PadMode::Joystick, Text::PadJoystick), (PadMode::Keys, Text::PadKeys), (PadMode::Off, Text::PadOff)];
        let modes =
            modes.map(|(mode, text)| (self.text(text).to_owned(), mode == settings.pad, Self::set(Setting::Pad(mode))));
        page.choice("pad-mode", self.text(Text::PadMode), modes.into());
        let found = if facts.controllers.is_empty() {
            self.text(Text::PadsNone).to_owned()
        } else {
            self.say(Text::PadsFound, &[("names", &tidy(&facts.controllers.join(", ")))])
        };
        page.text(page.left(), page.y, &cut(&found, page.columns()), colour::SOFT);
        page.gap(LINE + 10);
        let special = self.text(Text::SpecialKeys).to_owned();
        page.buttons(vec![(("special", 0), None, format!("{special}..."), Act::Open(Name::Special))]);
        page.gap(6);
        page.paragraph(self.how_long(), colour::SOFT);
        self.finish(page)
    }

    fn special(&self, focus: Option<Id>) -> Page<Act> {
        let facts = &self.facts;
        let mut page = self.sub_page(focus, Text::SpecialKeys);
        page.paragraph(self.text(Text::SpecialAbout), colour::SOFT);
        page.gap(8);
        let button = |at: usize, (name, label): (&str, &str), hold: bool| {
            let key = keys::code(name).expect("a test looks for every key used here");
            let mut text = label.to_owned();
            if let Some((_, place)) = facts.key_places.iter().find(|(known, _)| *known == key) {
                text = format!("{text} = {}", cut(&key_label(place), 14));
            }
            if hold && facts.held.contains(&key) {
                text = format!("{text}: {}", self.text(Text::KeyDown));
            }
            ((if hold { "hold" } else { "press" }, at), None, text, Act::Press(key, hold))
        };
        page.buttons(SPECIAL.into_iter().enumerate().map(|(at, key)| button(at, key, false)).collect());
        page.gap(12);
        page.paragraph(self.text(Text::HoldAbout), colour::SOFT);
        page.gap(4);
        page.buttons(HOLD.into_iter().enumerate().map(|(at, key)| button(at, key, true)).collect());
        self.finish(page)
    }

    fn saves(&self, focus: Option<Id>, first: usize) -> Page<Act> {
        let facts = &self.facts;
        let mut page = self.sub_page(focus, Text::Saves);
        page.paragraph(
            self.text(if facts.sessions.is_empty() { Text::SavesNone } else { Text::SavesAbout }),
            colour::SOFT,
        );
        page.gap(4);

        let mut quick = vec![(
            ("quick-save", 0),
            None,
            self.text(Text::QuickSave).to_owned(),
            Act::Give(Command::QuickSave, Some(self.text(Text::DidQuickSave).to_owned())),
        )];
        if facts.quick_save {
            let act = Act::GiveAndGoOn(Command::QuickLoad, Some(self.text(Text::DidQuickLoad).to_owned()));
            quick.push((("quick-load", 0), None, self.text(Text::QuickLoad).to_owned(), act));
        }
        let mut trial = page.clone();
        trial.paragraph(self.text(Text::QuickAbout), colour::SOFT);
        trial.buttons(quick.clone());
        let bottom = page.end - ROW - 12 - (trial.y - page.y);

        if !facts.sessions.is_empty() {
            let list = page.window("session", facts.sessions.len(), first, ITEM, bottom - 6);
            self.list(&mut page, list, |panel, page, at, area| {
                let spot = Spot { id: ("session", at), area, act: Act::GoBack(at), key: None, mouse_only: false };
                let ink = page.spot(spot, None, colour::INK);
                let label = cut(&tidy(&panel.facts.sessions[at].label), page.columns());
                page.text(page.left(), page.y + 1, &label, ink);
            });
        }
        page.y = bottom;
        page.paragraph(self.text(Text::QuickAbout), colour::SOFT);
        page.buttons(quick);
        self.finish(page)
    }

    fn more(&self, focus: Option<Id>) -> Page<Act> {
        let mut page = self.sub_page(focus, Text::More);
        let one = |page: &mut Page<Act>, id, text, act| {
            page.buttons(vec![((id, 0), None, self.text(text).to_owned(), act)]);
            page.gap(8);
        };
        one(&mut page, "paste", Text::Paste, Act::Paste);
        one(&mut page, "special", Text::SpecialKeys, Act::Open(Name::Special));
        one(&mut page, "save", Text::SaveNow, Act::Give(Command::Save, Some(self.text(Text::AllSaved).to_owned())));
        if self.facts.report_file.is_some() {
            page.buttons(vec![(("report", 0), None, self.text(Text::Report).to_owned(), Act::Report)]);
            page.gap(2);
            page.paragraph(self.text(Text::ReportAbout), colour::SOFT);
            page.gap(8);
        }
        one(&mut page, "about", Text::About, Act::Open(Name::About));
        page.gap(12);
        one(&mut page, "close", Text::CloseTitle, Act::Give(Command::Quit { lose_changes: false }, None));
        self.finish(page)
    }

    fn about(&self, focus: Option<Id>) -> Page<Act> {
        let mut page = self.sub_page(focus, Text::About);
        page.paragraph(self.text(Text::AboutWindow), colour::INK);
        page.gap(8);
        if !self.facts.engine.is_empty() {
            page.paragraph(&self.say(Text::AboutEngine, &[("engine", &tidy(&self.facts.engine))]), colour::INK);
            page.gap(8);
        }
        page.paragraph("axp98 is Copyright (C) 2026 by Eugene Flanagin.", colour::SOFT);
        page.paragraph("Licensed under LGPL-2.1-or-later.", colour::SOFT);
        page.paragraph(concat!(env!("CARGO_PKG_NAME"), " ", env!("CARGO_PKG_VERSION")), colour::SOFT);
        page.paragraph(env!("CARGO_PKG_REPOSITORY"), colour::SOFT);
        self.finish(page)
    }

    fn asking(&self, focus: Option<Id>, first: usize, asking: &Asking) -> Page<Act> {
        let help = if asking.choices.len() > 1 { Text::HintChoice } else { Text::HintPage };
        let make = |height| {
            let page = Page::with_height(self.size, height, focus, &self.facts.title, "", self.text(help));
            question(page, focus, first, &asking.parts, asking.choices.clone(), Act::Show)
        };
        // Twice: the first time shows how high it has to be.
        make(make(self.size.1.min(640) - 16).full_height())
    }

    /// True while the first digit of a longer number stands there.
    pub fn is_typing(&self) -> bool {
        self.typed()
    }
}

/// A page with a message and answers below each other, for a question inside the panel and for `pc98play --ask`. `show`
/// makes the act that brings an answer onto the page when not all of them fit.
pub(crate) fn question<A: Clone>(
    mut page: Page<A>,
    focus: Option<Id>,
    first: usize,
    parts: &[String; 3],
    choices: Vec<(String, A)>,
    show: impl Fn(usize) -> A,
) -> Page<A> {
    let left = Area::new(page.left(), 0, page.right() - page.left(), ROW);
    let answers: Vec<_> = choices.iter().map(|(text, _)| wrap(text, page.columns() - 5)).collect();
    let heights: Vec<_> = answers.iter().map(|lines| (lines.len() - 1) as i32 * LINE + ROW + 4).collect();
    let [what, advice, detail] = parts;
    // The answers get at least a part of the page, so that a long list can be used. The text gets the rest.
    let whole = page.end;
    page.end = whole - heights.iter().sum::<i32>().min((whole - page.y) * 2 / 5) - 12;
    page.paragraph(what, colour::INK);
    for (text, ink) in [(detail, colour::ALARM), (advice, colour::SOFT)] {
        if !text.is_empty() {
            page.gap(6);
            page.paragraph(text, ink);
        }
    }
    page.gap(12);
    page.end = whole;

    let line = focus.filter(|id| id.0 == "answer").map(|id| id.1);
    let (first, shown) = rows(&heights, first, line, whole - page.y, ROW);
    page.list = Some(List { name: "answer", first, shown, all: choices.len() });
    let hidden = |page: &mut Page<A>, id, sign: &str, count: usize, line| {
        if count > 0 {
            let area = Area { y: page.y, ..left };
            let ink = page.spot(Spot { id, area, act: show(line), key: None, mouse_only: true }, None, colour::SOFT);
            page.text(page.left() + 4 * 8, page.y + 2, &format!("{sign} {count}"), ink);
        }
        page.gap(ROW);
    };
    let scrolls = shown < choices.len();
    let after = choices.len() - first - shown;
    if scrolls {
        hidden(&mut page, ("list-up", 0), "▲", first, first.saturating_sub(1));
    }
    for at in first..first + shown {
        let area = Area { y: page.y, height: heights[at] - 4, ..left };
        let spot = Spot { id: ("answer", at), area, act: choices[at].1.clone(), key: None, mouse_only: false };
        let ink = page.spot(spot, Some(colour::BUTTON), colour::INK);
        if at < 9 && choices.len() > 1 {
            let own = if ink == colour::DARK { ink } else { colour::KEY };
            page.text(page.left() + 8, page.y + 2, &(at + 1).to_string(), own);
        }
        for (line, y) in answers[at].iter().zip((page.y + 2..).step_by(LINE as usize)) {
            page.text(page.left() + 4 * 8, y, line, ink);
        }
        page.gap(heights[at]);
    }
    if scrolls {
        hidden(&mut page, ("list-down", 0), "▼", after, (first + shown).min(choices.len() - 1));
    }
    page
}

/// Which rows of different heights are on a page: the first one, and how many. When not all of them fit, two rows of
/// the height `more` are left free. `focus` is always among them.
fn rows(heights: &[i32], first: usize, focus: Option<usize>, room: i32, more: i32) -> (usize, usize) {
    let all = heights.len();
    if heights.iter().sum::<i32>() <= room {
        return (0, all);
    }
    let room = room - 2 * more;
    let shown = |first: usize| {
        let mut used = 0;
        let fits = heights[first..].iter().take_while(|height| {
            used += **height;
            used <= room
        });
        fits.count().max(1)
    };
    let mut first = first.min(all - 1).min(focus.unwrap_or(all - 1));
    while focus.is_some_and(|focus| focus >= first + shown(first)) {
        first += 1;
    }
    while first > 0 && first - 1 + shown(first - 1) == all {
        first -= 1;
    }
    (first, shown(first))
}

/// The name of a key, as it stands on most keyboards. SDL's own names are for programs.
fn key_label(name: &str) -> String {
    match name {
        "Application" => "Menu".to_owned(),
        "ScrollLock" => "Scroll Lock".to_owned(),
        "PrintScreen" => "Print Screen".to_owned(),
        "PageUp" => "Page Up".to_owned(),
        "PageDown" => "Page Down".to_owned(),
        _ => cut(&tidy(name), 40),
    }
}

/// `20` or `9.8`: at most one digit behind the point.
fn number(value: f64) -> String {
    let text = format!("{value:.1}");
    text.strip_suffix(".0").map_or(text.clone(), str::to_owned)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rows_of_different_heights() {
        assert_eq!(rows(&[20, 20, 20], 0, None, 60, 10), (0, 3));
        assert_eq!(rows(&[20, 20, 20], 0, None, 59, 10), (0, 1));
        assert_eq!(rows(&[20, 20, 20], 0, Some(2), 59, 10), (2, 1));
        assert_eq!(rows(&[20, 40, 20, 20], 0, Some(3), 70, 10), (2, 2));
        assert_eq!(rows(&[20, 40, 20, 20], 3, None, 70, 10), (2, 2));
        assert_eq!(rows(&[500, 500], 0, Some(1), 70, 10), (1, 1));
        for focus in 0..30 {
            let heights: Vec<_> = (0..30).map(|at| 20 + at % 4 * 18).collect();
            let (first, shown) = rows(&heights, focus / 2, Some(focus), 200, 20);
            assert!((first..first + shown).contains(&focus), "{focus}");
        }
    }

    #[test]
    fn numbers_for_people() {
        assert_eq!([number(20.0), number(9.8304), number(6.34)], ["20", "9.8", "6.3"]);
    }

    #[test]
    fn every_key_is_known() {
        for (name, _) in SPECIAL.iter().chain(&HOLD) {
            assert!(keys::code(name).is_some(), "{name}");
        }
        for code in ["save-failed", "close-unsaved", "go-back", "no-clipboard-text", "start-hint"] {
            assert!(Table::built_in().message(code).is_some(), "{code}");
        }
    }
}
