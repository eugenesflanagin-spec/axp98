// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! A question or a message in a window of its own: `pc98play --ask FILE` and `pc98play --message FILE`.

use pc98_contract::{
    control::Question,
    text::{FONT_SIZE, Font},
};

use crate::{
    draw::{Area, Image},
    messages::{Lang, Table, Text},
    page::{Id, Page, Way},
    pages::question,
    panel::{Input, Key, Pad},
};

/// What a place on the page does.
#[derive(Debug, Clone, PartialEq)]
pub(crate) enum Act {
    Show(usize),
    Choose(u32),
}

/// How a question ended.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Answer {
    /// The number of the answer, from 1. A message ends with 1.
    Number(u32),
    /// Closed without an answer. The window program ends with
    /// [`NO_ANSWER`](pc98_contract::control::exit::NO_ANSWER) then; for a message this is as good as an answer.
    Closed,
}

/// A question or a message.
#[derive(Debug, Clone)]
pub struct Dialog {
    question: Question,
    lang: Lang,
    size: (i32, i32),
    focus: Id,
    first: usize,
}

impl Dialog {
    /// Makes the dialog. The answer that the question names as its default is in focus.
    pub fn new(question: Question, lang: Lang) -> Self {
        let focus = ("answer", (question.default as usize).saturating_sub(1).min(question.choices.len().max(1) - 1));
        let mut dialog = Self { question, lang, size: (640, 400), focus, first: 0 };
        dialog.settle();
        dialog
    }

    /// The height that shows everything, between 200 and 640 points, for a width of 640. The window opens in this
    /// size times a whole number.
    pub fn wanted_height(&self) -> i32 {
        let mut page = self.clone();
        page.size = (640, 640);
        let page = page.page();
        let list = page.list.expect("the page has a list of answers");
        if list.shown < list.all { 640 } else { page.full_height().clamp(200, 640) }
    }

    /// The size of the picture in points.
    pub fn resize(&mut self, width: i32, height: i32) {
        self.size = (width.clamp(640, 1 << 14), height.clamp(200, 1 << 14));
        self.settle();
    }

    pub(crate) fn page(&self) -> Page<Act> {
        let table = Table::built_in();
        let choices = &self.question.choices;
        let help = if choices.is_empty() { "" } else { table.text(Text::HintChoice, self.lang) };
        let frame = Area::new(0, 0, self.size.0, self.size.1);
        let page = Page::framed(self.size, frame, Some(self.focus), &self.question.title, "", help);
        let answers = if choices.is_empty() {
            vec![(table.text(Text::Ok, self.lang).to_owned(), Act::Choose(1))]
        } else {
            choices.iter().zip(1..).map(|(text, number)| (text.clone(), Act::Choose(number))).collect()
        };
        let parts = [self.question.text.clone(), String::new(), String::new()];
        question(page, Some(self.focus), self.first, &parts, answers, Act::Show)
    }

    fn settle(&mut self) {
        self.first = self.page().list.map_or(0, |list| list.first);
    }

    /// Takes an input. Returns the answer when there is one.
    pub fn input(&mut self, input: Input) -> Option<Answer> {
        let page = self.page();
        let all = page.list.map_or(1, |list| list.all);
        let mut act = None;
        let mut step = |way| self.focus = page.step(self.focus, way).unwrap_or(self.focus);
        match input {
            Input::Key(Key::Up | Key::Left, _) | Input::Pad(Pad::Up | Pad::Left) | Input::Wheel(i32::MIN..=-1) => {
                step(Way::Up);
            }
            Input::Key(Key::Down | Key::Right, _) | Input::Pad(Pad::Down | Pad::Right) | Input::Wheel(1..) => {
                step(Way::Down);
            }
            Input::Key(Key::Tab, shift) => step(if shift { Way::Before } else { Way::Next }),
            Input::Key(Key::Home | Key::PageUp, _) => self.focus.1 = 0,
            Input::Key(Key::End | Key::PageDown, _) => self.focus.1 = all - 1,
            Input::Key(Key::Digit(digit @ 1..), _) if usize::from(digit) <= all => {
                act = Some(Act::Choose(u32::from(digit)));
            }
            Input::Key(Key::Enter, _) | Input::Pad(Pad::Go) => act = page.find(self.focus).map(|spot| spot.act.clone()),
            Input::Key(Key::Escape, _) | Input::Pad(Pad::Back) => return Some(Answer::Closed),
            Input::Point { x, y } => {
                if let Some(spot) = page.under(x, y).filter(|spot| !spot.mouse_only) {
                    self.focus = spot.id;
                }
            }
            Input::Press { x, y, other: false } => act = page.under(x, y).map(|spot| spot.act.clone()),
            _ => {}
        }
        match act {
            Some(Act::Choose(number)) => return Some(Answer::Number(number)),
            Some(Act::Show(line)) => self.focus = ("answer", line),
            None => {}
        }
        self.settle();
        None
    }

    /// The picture. It covers the whole window. `font` is a font file in V98 order.
    pub fn draw(&self, font: &[u8]) -> Image {
        static NO_FONT: [u8; FONT_SIZE] = [0; FONT_SIZE];
        let font = Font::new(font).unwrap_or_else(|| Font::new(&NO_FONT).expect("it has the right size"));
        self.page().draw(font)
    }

    /// The page as text, for tests.
    pub fn dump(&self) -> String {
        self.page().dump()
    }
}
