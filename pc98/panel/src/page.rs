// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! A page: what is drawn, and the places that a person can choose. The same page serves the keyboard, the mouse and
//! the controller, so none of them can do less than the others.

use pc98_contract::text::Font;

use crate::{
    draw::{Area, Colour, Image, Shape, colour},
    letters::{cut, width, wrap},
};

/// Height of a button and of a line in a list.
pub const ROW: i32 = 20;
/// From one line of text to the next.
pub const LINE: i32 = 18;
/// Space between two buttons.
const GAP: i32 = 8;

/// The fixed name of a place on a page. The number tells the lines of a list apart.
pub type Id = (&'static str, usize);

/// A place that can be chosen. `A` is what happens then.
#[derive(Debug, Clone, PartialEq)]
pub struct Spot<A> {
    /// Its name.
    pub id: Id,
    /// Where it is.
    pub area: Area,
    /// What happens.
    pub act: A,
    /// The key that chooses it at once.
    pub key: Option<char>,
    /// Only for the mouse; keyboard and controller have another way.
    pub mouse_only: bool,
}

/// The part of a long list that is on the page.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct List {
    /// The name in the [`Id`] of its lines.
    pub name: &'static str,
    /// First line on the page.
    pub first: usize,
    /// Lines on the page.
    pub shown: usize,
    /// All lines.
    pub all: usize,
}

/// A direction on a page.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Way {
    /// Up.
    Up,
    /// Down.
    Down,
    /// Left.
    Left,
    /// Right.
    Right,
    /// The next place in reading order, and after the last one the first.
    Next,
    /// The place before.
    Before,
}

/// What a page looks like at one moment.
#[derive(Debug, Clone)]
pub struct Page<A> {
    /// Size of the picture.
    pub size: (i32, i32),
    /// What to draw, in this order.
    pub shapes: Vec<Shape>,
    /// What can be chosen, in reading order.
    pub spots: Vec<Spot<A>>,
    /// The list, if there is one.
    pub list: Option<List>,
    /// The box of the page.
    pub frame: Area,
    /// Where the next thing comes, and where the page must stop.
    pub y: i32,
    /// Lower end of the space for content.
    pub end: i32,
    /// Where the focus begins, if not at the first place: the present value of the first choice.
    pub start: Option<Id>,
    focus: Option<Id>,
}

impl<A: Clone> Page<A> {
    /// A page in the middle of the picture, with a title, a note on the right of the bar, and a line of help at the
    /// bottom.
    pub fn new(size: (i32, i32), focus: Option<Id>, title: &str, note: &str, help: &str) -> Self {
        Self::with_height(size, size.1.min(640) - 16, focus, title, note, help)
    }

    /// The same with a height of its own.
    pub fn with_height(size: (i32, i32), height: i32, focus: Option<Id>, title: &str, note: &str, help: &str) -> Self {
        let wide = size.0.min(880) - 16;
        let frame = Area::new((size.0 - wide) / 2, (size.1 - height) / 2, wide, height);
        Self::framed(size, frame, focus, title, note, help)
    }

    /// The same in a box of any size.
    pub fn framed(size: (i32, i32), frame: Area, focus: Option<Id>, title: &str, note: &str, help: &str) -> Self {
        let bar = Area::new(frame.x, frame.y, frame.width, 24);
        let foot = Area::new(frame.x, frame.bottom() - 22, frame.width, 22);
        let mut page = Self {
            size,
            shapes: vec![
                Shape::Fill(Area::new(0, 0, size.0, size.1), colour::SHADE),
                Shape::Fill(frame, colour::GROUND),
                Shape::Fill(bar, colour::BAR),
                Shape::Fill(foot, colour::BAR),
                Shape::Frame(frame, colour::EDGE),
            ],
            spots: Vec::new(),
            list: None,
            frame,
            y: bar.bottom() + 8,
            end: foot.y - 6,
            start: None,
            focus,
        };
        let room = page.columns();
        let note = cut(note, room / 2);
        let left = room - if note.is_empty() { 0 } else { width(&note) + 2 };
        page.shapes.push(Shape::Text {
            x: page.left(),
            y: bar.y + 4,
            text: cut(title, left),
            colour: colour::INK,
            bold: true,
        });
        page.text(page.right() - width(&note) as i32 * 8, bar.y + 4, &note, colour::SOFT);
        page.text(page.left(), foot.y + 3, &cut(help, room), colour::SOFT);
        page
    }

    /// Left edge of the text.
    pub fn left(&self) -> i32 {
        self.frame.x + 16
    }

    /// Right edge of the text.
    pub fn right(&self) -> i32 {
        self.left() + self.columns() as i32 * 8
    }

    /// Columns between the two edges.
    pub fn columns(&self) -> usize {
        ((self.frame.width - 32) / 8) as usize
    }

    /// Writes a text at a place. An empty one leaves no trace.
    pub fn text(&mut self, x: i32, y: i32, text: &str, colour: Colour) {
        if !text.is_empty() {
            self.shapes.push(Shape::Text { x, y, text: text.to_owned(), colour, bold: false });
        }
    }

    /// Writes a paragraph over the whole width and goes on below it. What does not fit above the end is cut.
    pub fn paragraph(&mut self, text: &str, colour: Colour) {
        let mut lines = wrap(text, self.columns());
        let room = ((self.end - self.y) / LINE).max(0) as usize;
        if lines.len() > room {
            lines.truncate(room);
            if let Some(last) = lines.last_mut() {
                *last = cut(&format!("{last}……"), self.columns());
            }
        }
        for line in lines {
            self.text(self.left(), self.y, &line, colour);
            self.y += LINE;
        }
    }

    /// Leaves a gap.
    pub fn gap(&mut self, points: i32) {
        self.y += points;
    }

    /// Adds a place that can be chosen and draws its ground. Returns the colour for its text.
    pub fn spot(&mut self, spot: Spot<A>, ground: Option<Colour>, ink: Colour) -> Colour {
        let focus = self.focus == Some(spot.id);
        if let Some(ground) = if focus { Some(colour::FOCUS) } else { ground } {
            self.shapes.push(Shape::Fill(spot.area, ground));
        }
        self.spots.push(spot);
        if focus { colour::DARK } else { ink }
    }

    /// A button with its key at `x` in the present row. Returns its right edge.
    pub fn button(&mut self, x: i32, id: Id, key: Option<char>, label: &str, act: A) -> i32 {
        let label = cut(label, self.columns().saturating_sub(4));
        let named = key.map_or(0, |_| 2);
        let area = Area::new(x, self.y, (width(&label) + named + 2) as i32 * 8, ROW);
        let ink = self.spot(Spot { id, area, act, key, mouse_only: false }, Some(colour::BUTTON), colour::INK);
        if let Some(key) = key {
            let own = if ink == colour::DARK { ink } else { colour::KEY };
            self.text(x + 8, self.y + 2, &key.to_string(), own);
        }
        self.text(x + 8 + named as i32 * 8, self.y + 2, &label, ink);
        area.right()
    }

    /// Buttons one after the other, in as many rows as they need.
    pub fn buttons(&mut self, buttons: Vec<(Id, Option<char>, String, A)>) {
        let mut x = self.left();
        for (id, key, label, act) in buttons {
            let needs = (width(&label) + 2 + key.map_or(0, |_| 2)) as i32 * 8;
            if x > self.left() && x + needs > self.right() {
                x = self.left();
                self.y += ROW + 4;
            }
            x = self.button(x, id, key, &label, act) + GAP;
        }
        self.y += ROW;
    }

    /// A choice: a name, and the possible values, of which one is marked. The values stand beside the name, or in
    /// rows of their own when that is too narrow.
    pub fn choice(&mut self, name: &'static str, label: &str, values: Vec<(String, bool, A)>) {
        self.text(self.left(), self.y + 2, label, colour::INK);
        let indent = self.left() + (width(label).max(20) + 1) as i32 * 8;
        let mut x = indent;
        for (at, (value, chosen, act)) in values.into_iter().enumerate() {
            let needs = (width(&value) + 5) as i32 * 8;
            if x > indent && x + needs > self.right() {
                x = indent;
                self.y += ROW + 2;
            }
            let area = Area::new(x, self.y, needs, ROW);
            let spot = Spot { id: (name, at), area, act, key: None, mouse_only: false };
            if chosen {
                self.start.get_or_insert(spot.id);
            }
            let ink =
                self.spot(spot, chosen.then_some(colour::BUTTON), if chosen { colour::INK } else { colour::SOFT });
            self.text(x + 8, self.y + 2, if chosen { "●" } else { "○" }, ink);
            self.text(x + 32, self.y + 2, &value, ink);
            x = area.right();
        }
        self.y += ROW + 3;
    }

    /// The height of the frame with which the content fills the page.
    pub fn full_height(&self) -> i32 {
        self.frame.height - (self.end - self.y).max(0)
    }

    /// Finds the part of a list that fits between here and `end`, with the line in focus on it. `first` is where the
    /// list stood before. Returns the first line, and how many there are.
    pub fn window(&self, name: &'static str, all: usize, first: usize, row: i32, end: i32) -> List {
        let room = ((end - self.y) / row).max(1) as usize;
        if all <= room {
            return List { name, first: 0, shown: all, all };
        }
        // One row at each end tells how many lines are hidden there.
        let shown = room.saturating_sub(2).max(1);
        let mut first = first.min(all - shown);
        if let Some((of, line)) = self.focus
            && of == name
        {
            first = first.clamp((line + 1).saturating_sub(shown), line);
        }
        List { name, first, shown, all }
    }

    /// The place with a name.
    pub fn find(&self, id: Id) -> Option<&Spot<A>> {
        self.spots.iter().find(|spot| spot.id == id)
    }

    /// The place under the pointer.
    pub fn under(&self, x: i32, y: i32) -> Option<&Spot<A>> {
        self.spots.iter().find(|spot| spot.area.holds(x, y))
    }

    /// Where the focus goes from `from`. `None` when there is nothing in that direction.
    pub fn step(&self, from: Id, way: Way) -> Option<Id> {
        // A line of a list that is not on the page yet.
        if let Some(list) = self.list
            && from.0 == list.name
        {
            match way {
                Way::Down | Way::Next if from.1 + 1 < list.all => return Some((list.name, from.1 + 1)),
                Way::Up | Way::Before if from.1 > 0 => return Some((list.name, from.1 - 1)),
                _ => {}
            }
        }
        let spots: Vec<_> = self.spots.iter().filter(|spot| !spot.mouse_only).collect();
        let at = spots.iter().position(|spot| spot.id == from)?;
        let here = spots[at].area;
        let middle = |area: Area| area.x + area.width / 2;
        let aside = |area: Area| {
            // Nothing, when one stands over the other.
            if area.x < here.right() && here.x < area.right() { 0 } else { (middle(area) - middle(here)).abs() }
        };
        let near = |good: &dyn Fn(Area) -> Option<i32>| {
            let found = spots.iter().filter_map(|spot| Some((good(spot.area)?, aside(spot.area), spot.id)));
            found.min_by_key(|(far, aside, _)| (*far, *aside)).map(|(_, _, id)| id)
        };
        match way {
            Way::Down => near(&|area| (area.y > here.y).then_some(area.y)),
            Way::Up => near(&|area| (area.y < here.y).then_some(-area.y)),
            Way::Right => near(&|area| (area.y == here.y && area.x > here.x).then_some(area.x)),
            Way::Left => near(&|area| (area.y == here.y && area.x < here.x).then_some(-area.x)),
            Way::Next => Some(spots[(at + 1) % spots.len()].id),
            Way::Before => Some(spots[(at + spots.len() - 1) % spots.len()].id),
        }
    }

    /// Draws the page.
    pub fn draw(&self, font: Font) -> Image {
        let mut image = Image::clear(self.size.0 as usize, self.size.1 as usize);
        for shape in &self.shapes {
            image.draw(shape, font);
        }
        image
    }

    /// The page as text, for tests and for reading: one line for each row, with the texts at their columns. `[ ]`
    /// stands around what can be chosen, `> <` around what is in focus.
    pub fn dump(&self) -> String {
        let mut rows: Vec<(i32, Vec<(i32, String)>)> = Vec::new();
        let mut put = |y: i32, x: i32, text: String| match rows.iter_mut().find(|(row, _)| *row == y) {
            Some((_, texts)) => texts.push((x, text)),
            None => rows.push((y, vec![(x, text)])),
        };
        for shape in &self.shapes {
            if let Shape::Text { x, y, text, .. } = shape {
                put(*y, *x, text.clone());
            }
        }
        for spot in &self.spots {
            let [left, right] = if self.focus == Some(spot.id) { [">", "<"] } else { ["[", "]"] };
            let y = spot.area.y + ((spot.area.height - 16) / 2).min(2);
            put(y, spot.area.x, left.into());
            put(y, spot.area.right() - 8, right.into());
        }
        rows.sort_by_key(|(y, _)| *y);
        let mut out = String::new();
        for (_, mut texts) in rows {
            texts.sort_by_key(|(x, _)| *x);
            let mut line = String::new();
            for (x, text) in texts {
                let column = ((x - self.frame.x) / 8) as usize;
                line.extend(std::iter::repeat_n(' ', column.saturating_sub(width(&line))));
                line.push_str(&text);
            }
            out.push_str(line.trim_end());
            out.push('\n');
        }
        out
    }
}
