// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Drawing into memory: areas, letters, and laying one picture over another.

use pc98_contract::{engine::Picture, text::Font};

use crate::letters::{Place, columns, place};

/// Red, green, blue, and how much it covers: 0 nothing, 255 everything.
pub type Colour = [u8; 4];

/// The colours of the panel. A test checks that every text can be read well on its ground.
pub mod colour {
    use super::Colour;

    /// Lies over the picture of the program, outside the panel.
    pub const SHADE: Colour = [0, 0, 0, 150];
    /// The ground of the panel.
    pub const GROUND: Colour = [16, 24, 44, 255];
    /// The bar with the title, and the bar at the bottom.
    pub const BAR: Colour = [38, 58, 106, 255];
    /// Lines.
    pub const EDGE: Colour = [122, 148, 198, 255];
    /// A button.
    pub const BUTTON: Colour = [46, 64, 102, 255];
    /// The place that the keyboard or the controller is at.
    pub const FOCUS: Colour = [255, 214, 92, 255];
    /// Text.
    pub const INK: Colour = [240, 244, 250, 255];
    /// Text that explains.
    pub const SOFT: Colour = [178, 193, 220, 255];
    /// Text on [`FOCUS`].
    pub const DARK: Colour = [16, 24, 44, 255];
    /// The letter that a button has on the keyboard, and what the screen of the program says.
    pub const KEY: Colour = [255, 214, 92, 255];
    /// Trouble.
    pub const ALARM: Colour = [255, 158, 140, 255];
    /// A drive that reads.
    pub const READS: Colour = [96, 230, 130, 255];
    /// A drive that writes.
    pub const WRITES: Colour = [255, 150, 70, 255];
    /// A drive that does nothing.
    pub const IDLE: Colour = [72, 86, 112, 255];
}

/// A rectangle in points of the panel.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Area {
    /// Left edge.
    pub x: i32,
    /// Upper edge.
    pub y: i32,
    /// Width.
    pub width: i32,
    /// Height.
    pub height: i32,
}

impl Area {
    /// Makes an area.
    pub fn new(x: i32, y: i32, width: i32, height: i32) -> Self {
        Self { x, y, width, height }
    }

    /// First column to the right of it.
    pub fn right(self) -> i32 {
        self.x + self.width
    }

    /// First row below it.
    pub fn bottom(self) -> i32 {
        self.y + self.height
    }

    /// True when the point lies in it.
    pub fn holds(self, x: i32, y: i32) -> bool {
        (self.x..self.right()).contains(&x) && (self.y..self.bottom()).contains(&y)
    }

    /// True when the two share a point.
    pub fn meets(self, other: Self) -> bool {
        self.x < other.right() && other.x < self.right() && self.y < other.bottom() && other.y < self.bottom()
    }

    /// True when the other lies completely in it.
    pub fn contains(self, other: Self) -> bool {
        self.x <= other.x && self.y <= other.y && other.right() <= self.right() && other.bottom() <= self.bottom()
    }

    /// The same, smaller by `by` points on every side.
    pub fn inner(self, by: i32) -> Self {
        Self::new(self.x + by, self.y + by, self.width - 2 * by, self.height - 2 * by)
    }
}

/// Something to draw.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Shape {
    /// A filled area.
    Fill(Area, Colour),
    /// The edge of an area, one point thick.
    Frame(Area, Colour),
    /// One line of text, 16 points high.
    Text {
        /// Left edge.
        x: i32,
        /// Upper edge.
        y: i32,
        /// The text.
        text: String,
        /// Its colour.
        colour: Colour,
        /// Drawn twice, one point apart.
        bold: bool,
    },
}

/// A picture with transparent parts, to be laid over the picture of the program.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Image {
    /// Points in a row.
    pub width: usize,
    /// Rows.
    pub height: usize,
    /// Red, green, blue and cover for each point, row by row without gaps. The colours are not multiplied by the cover
    /// (SDL_BLENDMODE_BLEND).
    pub rgba: Vec<u8>,
}

impl Image {
    /// A picture that covers nothing.
    pub fn clear(width: usize, height: usize) -> Self {
        Self { width, height, rgba: vec![0; width * height * 4] }
    }

    /// The colour of a point.
    pub fn at(&self, x: usize, y: usize) -> Colour {
        self.rgba.as_chunks::<4>().0[y * self.width + x]
    }

    fn put(&mut self, x: i32, y: i32, colour: Colour) {
        if x >= 0 && y >= 0 && (x as usize) < self.width && (y as usize) < self.height {
            self.rgba.as_chunks_mut::<4>().0[y as usize * self.width + x as usize] = colour;
        }
    }

    /// Draws a shape. What lies outside the picture is left out.
    pub fn draw(&mut self, shape: &Shape, font: Font) {
        match shape {
            Shape::Fill(area, colour) => {
                let columns =
                    area.x.clamp(0, self.width as i32) as usize..area.right().clamp(0, self.width as i32) as usize;
                for y in area.y.max(0)..area.bottom().min(self.height as i32) {
                    let row = y as usize * self.width;
                    self.rgba.as_chunks_mut::<4>().0[row + columns.start..row + columns.end.max(columns.start)]
                        .fill(*colour);
                }
            }
            Shape::Frame(area, colour) => {
                for (x, y, width, height) in [
                    (area.x, area.y, area.width, 1),
                    (area.x, area.bottom() - 1, area.width, 1),
                    (area.x, area.y, 1, area.height),
                    (area.right() - 1, area.y, 1, area.height),
                ] {
                    self.draw(&Shape::Fill(Area::new(x, y, width, height), *colour), font);
                }
            }
            Shape::Text { x, y, text, colour, bold } => {
                let mut x = *x;
                for letter in text.chars() {
                    for shift in 0..=i32::from(*bold) {
                        self.letter(x + shift, *y, letter, *colour, font);
                    }
                    x += columns(letter) as i32 * 8;
                }
            }
        }
    }

    fn letter(&mut self, x: i32, y: i32, letter: char, colour: Colour, font: Font) {
        let halves = match place(letter) {
            Place::Half(code) => [Some(font.half_16(code)), None],
            Place::Full(jis) => [font.full_16(jis, false), font.full_16(jis, true)],
            Place::Nowhere => [None, None],
        };
        let empty = halves.iter().flatten().all(|rows| rows.iter().all(|row| *row == 0));
        if empty && !letter.is_whitespace() {
            // The font does not have it: a box, as wide as the letter.
            let width = columns(letter) as i32 * 8;
            self.draw(&Shape::Frame(Area::new(x + 1, y + 2, width - 2, 12), colour), font);
            return;
        }
        for (half, left) in halves.into_iter().zip([x, x + 8]) {
            for (row, bits) in half.into_iter().flatten().zip(y..) {
                for column in 0..8 {
                    if row & 0x80 >> column != 0 {
                        self.put(left + column, bits, colour);
                    }
                }
            }
        }
    }

    /// Lays this picture over another one with `scale` points for each of its own. The upper left corner comes to
    /// `x`, `y`. This is what a graphics card does with the picture of the panel; the software path and tests use it.
    pub fn lay_over(&self, below: &mut Self, x: i32, y: i32, scale: usize) {
        for row in 0..self.height * scale {
            for column in 0..self.width * scale {
                let (to_x, to_y) = (x + column as i32, y + row as i32);
                if to_x < 0 || to_y < 0 || to_x as usize >= below.width || to_y as usize >= below.height {
                    continue;
                }
                let [red, green, blue, cover] = self.at(column / scale, row / scale);
                let under = below.at(to_x as usize, to_y as usize);
                let mix = |over: u8, under: u8| {
                    let cover = u32::from(cover);
                    ((u32::from(over) * cover + u32::from(under) * (255 - cover) + 127) / 255) as u8
                };
                let cover = 255 - mix(0, 255 - under[3]);
                below.put(to_x, to_y, [mix(red, under[0]), mix(green, under[1]), mix(blue, under[2]), cover]);
            }
        }
    }
}

/// A picture of the engine, with 200 rows doubled.
impl From<&Picture<'_>> for Image {
    fn from(picture: &Picture) -> Self {
        let rows = picture.rgba.chunks(picture.width * 4);
        let times = if picture.height == 200 { 2 } else { 1 };
        Self {
            width: picture.width,
            height: picture.height * times,
            rgba: rows.flat_map(|row| row.repeat(times)).collect(),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use pc98_contract::text::FONT_SIZE;

    fn font_with(at: usize, bytes: &[u8]) -> Vec<u8> {
        let mut file = vec![0; FONT_SIZE];
        file[at..at + bytes.len()].copy_from_slice(bytes);
        file
    }

    fn lit(image: &Image) -> Vec<(usize, usize)> {
        let points = (0..image.height).flat_map(|y| (0..image.width).map(move |x| (x, y)));
        points.filter(|(x, y)| image.at(*x, *y)[3] != 0).collect()
    }

    #[test]
    fn letters_come_from_the_font() {
        let text = |text: &str| Shape::Text { x: 2, y: 1, text: text.into(), colour: colour::INK, bold: false };
        let mut image = Image::clear(24, 20);
        image.draw(&text("A"), Font::new(&font_with(0x800 + 0x41 * 16, &[0x81])).unwrap());
        assert_eq!(lit(&image), [(2, 1), (9, 1)]);
        // The second row of the right half of the first kanji (3021h).
        let mut image = Image::clear(24, 20);
        image.draw(&text("亜"), Font::new(&font_with(0x1800 + 15 * 0xC00 + 32 + 17, &[0x01])).unwrap());
        assert_eq!(lit(&image), [(17, 2)]);
    }

    #[test]
    fn a_missing_letter_is_a_box_and_a_space_is_not() {
        let file = vec![0; FONT_SIZE];
        let font = Font::new(&file).unwrap();
        let mut image = Image::clear(40, 16);
        image.draw(&Shape::Text { x: 0, y: 0, text: " 　A".into(), colour: colour::INK, bold: false }, font);
        assert!(lit(&image).iter().all(|(x, _)| (24..32).contains(x)));
        assert_eq!(lit(&image).len(), 2 * 6 + 2 * 10);
    }

    #[test]
    fn nothing_is_drawn_outside() {
        let file = vec![0xFF; FONT_SIZE];
        let font = Font::new(&file).unwrap();
        let mut image = Image::clear(10, 10);
        for (x, y) in [(-5, -5), (8, 8), (-100, 3), (100, 100)] {
            let text = Shape::Text { x, y, text: "A亜".into(), colour: colour::INK, bold: true };
            for shape in [
                text,
                Shape::Fill(Area::new(x, y, 7, 7), colour::BAR),
                Shape::Frame(Area::new(x, y, 30, 30), colour::EDGE),
            ] {
                image.draw(&shape, font);
            }
        }
        assert_eq!(image.at(0, 0), colour::BAR);
    }

    #[test]
    fn laying_over_mixes_and_scales() {
        let mut below = Image { width: 4, height: 2, rgba: [200, 100, 0, 255].repeat(8) };
        let over = Image { width: 2, height: 1, rgba: vec![0, 0, 0, 0, 0, 200, 255, 128] };
        over.lay_over(&mut below, 0, 0, 2);
        assert_eq!(below.at(1, 1), [200, 100, 0, 255]);
        assert_eq!(below.at(2, 0), [100, 150, 128, 255]);
        over.lay_over(&mut below, 3, -1, 2);
        assert_eq!(below.at(3, 0), [100, 150, 128, 255]);
    }

    /// The contrast that the guidelines for accessible pages (WCAG 2) ask of text: 4.5 to 1, and 3 to 1 for signs.
    #[test]
    fn every_text_can_be_read() {
        let light = |colour: Colour| {
            let part = |value: u8| {
                let value = f64::from(value) / 255.0;
                if value <= 0.04045 { value / 12.92 } else { ((value + 0.055) / 1.055).powf(2.4) }
            };
            0.2126 * part(colour[0]) + 0.7152 * part(colour[1]) + 0.0722 * part(colour[2]) + 0.05
        };
        let contrast = |a, b| f64::max(light(a), light(b)) / f64::min(light(a), light(b));
        for ground in [colour::GROUND, colour::BAR, colour::BUTTON] {
            for ink in [colour::INK, colour::SOFT, colour::KEY] {
                assert!(contrast(ground, ink) >= 4.5, "{ground:?} {ink:?}");
            }
        }
        assert!(contrast(colour::GROUND, colour::ALARM) >= 4.5);
        assert!(contrast(colour::FOCUS, colour::DARK) >= 4.5);
        assert!(contrast(colour::FOCUS, colour::BUTTON) >= 3.0);
        for lamp in [colour::READS, colour::WRITES] {
            assert!(contrast(colour::IDLE, lamp) >= 3.0);
        }
    }
}
