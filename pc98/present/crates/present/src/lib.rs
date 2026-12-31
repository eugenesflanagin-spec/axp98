// Neetan, Copyright (c) 2026 neetan developer team, BSD-3-Clause. Changes are Copyright (C) 2026 by Eugene Flanagin.
//
// Made after crates/sdl3_backend of Neetan: how the device, the swapchain and the pipeline are set up, and the order
// of the calls. The menu, the CRT and NTSC filters and the parts for other systems than Linux are not there. Layers,
// any picture size, a named way of drawing and reading back are new.

//! Shows pictures in a window, in one of three ways: with the graphics card ([`Way::Gpu`]), with OpenGL
//! ([`Way::OpenGl`]) or with the processor ([`Way::Software`]). At whole multiples all three give the same points.
#![deny(missing_docs)]

mod card;
pub mod lost;
mod renderer;
mod wayland;

pub use sdl3;
use sdl3::{Error, video::Window};

/// How the picture gets into the window.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Way {
    /// SDL's GPU interface, which is Vulkan on Linux.
    Gpu,
    /// SDL's renderer with OpenGL.
    OpenGl,
    /// SDL's renderer on the processor. The graphics card is not used.
    Software,
}

/// A rectangle in the window, in its real points. It may reach over the edges.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Place {
    /// Distance from the left edge.
    pub x: i32,
    /// Distance from the top edge.
    pub y: i32,
    /// Width.
    pub width: u32,
    /// Height.
    pub height: u32,
}

/// A picture and its place. The first layer is at the bottom.
#[derive(Clone, Copy, Debug)]
pub struct Layer<'a> {
    /// Points in a row.
    pub width: u32,
    /// Rows.
    pub height: u32,
    /// Red, green, blue and opacity for each point, row by row without gaps.
    pub rgba: &'a [u8],
    /// Another number for every other content. The points are copied to the graphics card only when it changes.
    pub stamp: u64,
    /// Where it is shown, and how large.
    pub place: Place,
    /// Mix the colours of neighbours. Otherwise the points stay sharp.
    pub smooth: bool,
}

impl Layer<'_> {
    fn check(&self) -> Result<(), Error> {
        let bytes = u64::from(self.width) * u64::from(self.height) * 4;
        if bytes == 0 || self.width > LARGEST || self.height > LARGEST || self.rgba.len() as u64 != bytes {
            return Err(Error(format!("a picture of {} x {} points cannot be shown", self.width, self.height)));
        }
        Ok(())
    }
}

/// The largest width and height of a layer. Every graphics system can do this.
pub const LARGEST: u32 = 4096;

/// A picture of the whole window.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Shot {
    /// Points in a row.
    pub width: u32,
    /// Rows.
    pub height: u32,
    /// Red, green, blue and 255 for each point.
    pub rgba: Vec<u8>,
}

enum Drawer {
    Card(card::Card),
    Renderer(renderer::Drawer),
}

/// A window and what draws into it.
pub struct Presenter {
    /// Dropped before the window.
    drawer: Drawer,
    way: Way,
    window: Window,
}

impl Presenter {
    /// Makes the window ready for this way of drawing. When it cannot, the window comes back for the next try.
    ///
    /// With `only_hardware`, a graphics driver that calculates everything on the processor counts as a failure: SDL's
    /// own software way does the same with less work.
    pub fn new(window: Window, way: Way, only_hardware: bool) -> Result<Self, (Window, Error)> {
        let drawer = match way {
            Way::Gpu => card::Card::new(&window, only_hardware).map(Drawer::Card),
            Way::OpenGl => renderer::Drawer::open_gl(&window, only_hardware).map(Drawer::Renderer),
            Way::Software => renderer::Drawer::software(&window).map(Drawer::Renderer),
        };
        match drawer {
            Ok(drawer) => Ok(Self { drawer, way, window }),
            Err(error) => Err((window, error)),
        }
    }

    /// The window.
    pub fn window(&self) -> &Window {
        &self.window
    }

    /// The window, for calls that change it.
    pub fn window_mut(&mut self) -> &mut Window {
        &mut self.window
    }

    /// Gives the window back, for another way of drawing.
    pub fn into_window(self) -> Window {
        drop(self.drawer);
        self.window
    }

    /// The way of drawing.
    pub fn way(&self) -> Way {
        self.way
    }

    /// The graphics system and the device, for example `vulkan: llvmpipe (LLVM 22.1.0, 256 bits)`.
    pub fn driver(&self) -> &str {
        match &self.drawer {
            Drawer::Card(card) => card.driver(),
            Drawer::Renderer(renderer) => renderer.driver(),
        }
    }

    /// Shows the layers on black. False: the window can take no picture now, for example because it is hidden.
    pub fn draw(&mut self, layers: &[Layer]) -> Result<bool, Error> {
        layers.iter().try_for_each(Layer::check)?;
        match &mut self.drawer {
            Drawer::Card(card) => card.draw(&self.window, layers),
            Drawer::Renderer(renderer) => renderer.draw(&self.window, layers),
        }
    }

    /// Draws the layers in the size of the window and reads the points back. The window does not change.
    pub fn shot(&mut self, layers: &[Layer]) -> Result<Shot, Error> {
        layers.iter().try_for_each(Layer::check)?;
        match &mut self.drawer {
            Drawer::Card(card) => card.shot(self.window.size_in_pixels(), layers),
            Drawer::Renderer(renderer) => renderer.shot(&self.window, layers),
        }
    }
}

/// True for the names of graphics drivers that calculate on the processor.
fn is_software(device: &str) -> bool {
    let device = device.to_ascii_lowercase();
    ["llvmpipe", "softpipe", "swrast", "software rasterizer", "swiftshader", "lavapipe"]
        .iter()
        .any(|name| device.contains(name))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn software_drivers_are_known() {
        for name in ["llvmpipe (LLVM 22.1.0, 256 bits)", "SwiftShader Device", "Software Rasterizer"] {
            assert!(is_software(name), "{name}");
        }
        for name in ["AMD Radeon RX 580 (radeonsi)", "Mesa Intel(R) UHD Graphics 620", "NVIDIA GeForce GTX 1060"] {
            assert!(!is_software(name), "{name}");
        }
    }

    #[test]
    fn a_layer_must_have_all_its_points() {
        let layer = |width, height, bytes: &'static [u8]| Layer {
            width,
            height,
            rgba: bytes,
            stamp: 0,
            place: Place::default(),
            smooth: false,
        };
        assert!(layer(2, 1, &[0; 8]).check().is_ok());
        for bad in [layer(2, 1, &[0; 7]), layer(2, 1, &[0; 9]), layer(0, 0, &[]), layer(LARGEST + 1, 1, &[0; 8])] {
            assert!(bad.check().is_err());
        }
    }
}
