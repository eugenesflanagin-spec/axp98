// Neetan, Copyright (c) 2026 neetan developer team, BSD-3-Clause. Changes are Copyright (C) 2026 by Eugene Flanagin.

//! SDL's own renderer: OpenGL, or the processor.

use std::ffi::CStr;

use sdl3::{
    Error,
    render::{BlendMode, PixelFormat, Rect, Renderer, ScaleMode, Texture},
    surface::Surface,
    video::Window,
};

use crate::{Layer, Shot, is_software, wayland::Memory};

/// The texture of one layer.
struct Slot {
    texture: Texture,
    size: (u32, u32),
    stamp: u64,
}

pub(crate) struct Drawer {
    /// Dropped before the renderer.
    slots: Vec<Option<Slot>>,
    renderer: Renderer,
    driver: String,
    /// Where the renderer draws, when it does not draw into the window itself. Dropped after it.
    sheet: Option<Sheet>,
}

/// A picture of the whole window in memory, and the way from there into a Wayland window.
struct Sheet {
    surface: Surface,
    memory: Memory,
}

impl Drawer {
    pub(crate) fn open_gl(window: &Window, only_hardware: bool) -> Result<Self, Error> {
        let mut drawer = Self::new(window, c"opengl").or_else(|_| Self::new(window, c"opengles2"))?;
        let device = drawer.renderer.opengl_name().unwrap_or_default();
        if only_hardware && is_software(&device) {
            return Err(Error(format!("OpenGL has no graphics card here, only {device}")));
        }
        drawer.driver = format!("{}: {device}", drawer.driver);
        // Without it a picture can be cut in two. Not every driver can do it, and it is not worth a failure.
        let _ = drawer.renderer.set_vsync(true);
        Ok(drawer)
    }

    pub(crate) fn software(window: &Window) -> Result<Self, Error> {
        // SDL would bring the finished picture to the window with OpenGL or Vulkan.
        sdl3::hint::set(sdl3::hint::FRAMEBUFFER_ACCELERATION, "0", true)?;
        Self::new(window, c"software").or_else(|error| {
            let memory = Memory::new(window).unwrap_or(Err(error))?;
            let (width, height) = window.size_in_pixels();
            let surface = Surface::for_wayland(width, height)?;
            let renderer = Renderer::for_surface(&surface)?;
            let driver = renderer.name();
            Ok(Self { slots: Vec::new(), renderer, driver, sheet: Some(Sheet { surface, memory }) })
        })
    }

    fn new(window: &Window, name: &CStr) -> Result<Self, Error> {
        let renderer = window.create_renderer(name)?;
        let driver = renderer.name();
        Ok(Self { slots: Vec::new(), renderer, driver, sheet: None })
    }

    pub(crate) fn driver(&self) -> &str {
        &self.driver
    }

    /// A sheet must be as large as the window.
    fn fit(&mut self, window: &Window) -> Result<(), Error> {
        let size = window.size_in_pixels();
        if let Some(sheet) = self.sheet.as_mut().filter(|sheet| sheet.surface.dimensions() != size) {
            let surface = Surface::for_wayland(size.0, size.1)?;
            self.slots.clear();
            self.renderer = Renderer::for_surface(&surface)?;
            sheet.surface = surface;
        }
        Ok(())
    }

    fn compose(&mut self, layers: &[Layer]) -> Result<(), Error> {
        self.renderer.clear_with_color(0, 0, 0, 255)?;
        self.slots.resize_with(self.slots.len().max(layers.len()), || None);
        for (slot, layer) in self.slots.iter_mut().zip(layers) {
            let size = (layer.width, layer.height);
            if slot.as_ref().is_none_or(|slot| slot.size != size) {
                let texture = self.renderer.create_streaming_texture(PixelFormat::Rgba32, layer.width, layer.height)?;
                texture.set_blend_mode(BlendMode::Blend)?;
                *slot = Some(Slot { texture, size, stamp: !layer.stamp });
            }
            let Some(slot) = slot else { continue };
            if slot.stamp != layer.stamp {
                slot.texture.update(None, layer.rgba, layer.width * 4)?;
                slot.stamp = layer.stamp;
            }
            slot.texture.set_scale_mode(if layer.smooth { ScaleMode::Linear } else { ScaleMode::Pixelart })?;
            let place = layer.place;
            let place = Rect { x: place.x, y: place.y, w: place.width as i32, h: place.height as i32 };
            self.renderer.render_texture(&slot.texture, None, Some(place))?;
        }
        Ok(())
    }

    pub(crate) fn draw(&mut self, window: &Window, layers: &[Layer]) -> Result<bool, Error> {
        self.fit(window)?;
        self.compose(layers)?;
        match &mut self.sheet {
            None => self.renderer.present().map(|()| true),
            Some(sheet) => {
                self.renderer.flush()?;
                sheet.memory.show(sheet.surface.dimensions(), |points| sheet.surface.copy_rows(points))
            }
        }
    }

    pub(crate) fn shot(&mut self, window: &Window, layers: &[Layer]) -> Result<Shot, Error> {
        self.fit(window)?;
        self.compose(layers)?;
        let surface = self.renderer.read_pixels()?;
        let (width, height) = surface.dimensions();
        let mut rgba = surface.to_rgba8()?;
        rgba.as_chunks_mut().0.iter_mut().for_each(|point: &mut [u8; 4]| point[3] = 255);
        Ok(Shot { width, height, rgba })
    }
}
