// Neetan, Copyright (c) 2026 neetan developer team, BSD-3-Clause. Changes are Copyright (C) 2026 by Eugene Flanagin.

//! The graphics card, through SDL's GPU interface.

use std::ffi::{CStr, c_char};

use sdl3::{
    Error,
    gpu::{
        ColorTargetDescriptor, ColorTexture, GpuCommandBuffer, GpuDevice, GpuGraphicsPipeline, GpuSampler, GpuTexture,
        GpuTransferBuffer, GraphicsPipelineDescriptor, RawWindow, SDL_FColor, SDL_GPU_BLENDFACTOR_ONE,
        SDL_GPU_BLENDFACTOR_ONE_MINUS_SRC_ALPHA, SDL_GPU_BLENDFACTOR_SRC_ALPHA, SDL_GPU_BLENDOP_ADD,
        SDL_GPU_CULLMODE_NONE, SDL_GPU_FILLMODE_FILL, SDL_GPU_FILTER_LINEAR, SDL_GPU_FRONTFACE_COUNTER_CLOCKWISE,
        SDL_GPU_LOADOP_CLEAR, SDL_GPU_PRESENTMODE_MAILBOX, SDL_GPU_PRESENTMODE_VSYNC,
        SDL_GPU_PRIMITIVETYPE_TRIANGLELIST, SDL_GPU_SAMPLECOUNT_1, SDL_GPU_SAMPLERADDRESSMODE_CLAMP_TO_EDGE,
        SDL_GPU_SAMPLERMIPMAPMODE_NEAREST, SDL_GPU_SHADERFORMAT_SPIRV, SDL_GPU_SHADERSTAGE_FRAGMENT,
        SDL_GPU_SHADERSTAGE_VERTEX, SDL_GPU_STOREOP_STORE, SDL_GPU_SWAPCHAINCOMPOSITION_SDR,
        SDL_GPU_TEXTUREFORMAT_R8G8B8A8_UNORM, SDL_GPU_TEXTURETYPE_2D, SDL_GPU_TEXTUREUSAGE_COLOR_TARGET,
        SDL_GPU_TEXTUREUSAGE_SAMPLER, SDL_GPU_TRANSFERBUFFERUSAGE_DOWNLOAD, SDL_GPU_TRANSFERBUFFERUSAGE_UPLOAD,
        SDL_GPUColorTargetBlendState, SDL_GPUColorTargetDescription, SDL_GPUDepthStencilState,
        SDL_GPUGraphicsPipelineTargetInfo, SDL_GPUMultisampleState, SDL_GPURasterizerState, SDL_GPUSamplerCreateInfo,
        SDL_GPUTextureCreateInfo, SDL_GPUTextureFormat, SDL_GPUTextureUsageFlags, SDL_GPUTransferBufferCreateInfo,
        SDL_GPUTransferBufferUsage, SDL_GPUVertexInputState, SDL_PROP_GPU_DEVICE_CREATE_DEBUGMODE_BOOLEAN,
        SDL_PROP_GPU_DEVICE_CREATE_FEATURE_ANISOTROPY_BOOLEAN,
        SDL_PROP_GPU_DEVICE_CREATE_FEATURE_CLIP_DISTANCE_BOOLEAN,
        SDL_PROP_GPU_DEVICE_CREATE_FEATURE_DEPTH_CLAMPING_BOOLEAN,
        SDL_PROP_GPU_DEVICE_CREATE_FEATURE_INDIRECT_DRAW_FIRST_INSTANCE_BOOLEAN,
        SDL_PROP_GPU_DEVICE_CREATE_SHADERS_SPIRV_BOOLEAN,
        SDL_PROP_GPU_DEVICE_CREATE_VULKAN_REQUIRE_HARDWARE_ACCELERATION_BOOLEAN, ShaderDescriptor, TextureRegion,
        TextureSamplerBinding, TextureTransferInfo,
    },
    properties::Properties,
    video::Window,
};

use crate::{Layer, Shot, is_software};

/// Shots are made in this format.
const PLAIN: SDL_GPUTextureFormat = SDL_GPU_TEXTUREFORMAT_R8G8B8A8_UNORM;

/// The texture of one layer, and the memory through which its points go to the graphics card.
struct Slot {
    texture: GpuTexture,
    transfer: GpuTransferBuffer,
    size: (u32, u32),
    stamp: u64,
}

pub(crate) struct Card {
    slots: Vec<Option<Slot>>,
    sampler: GpuSampler,
    pipeline: GpuGraphicsPipeline,
    /// The same for [`PLAIN`], made when it is needed.
    plain: Option<GpuGraphicsPipeline>,
    driver: String,
    claim: Claim,
}

/// The device, and the window that it has taken. The other parts above are dropped before it.
struct Claim {
    device: GpuDevice,
    window: *mut RawWindow,
}

impl Drop for Claim {
    fn drop(&mut self) {
        // Safety: the window was claimed with this device. `Presenter` owns both and drops this first.
        unsafe { self.device.release_window_raw(self.window) }
    }
}

impl Card {
    pub(crate) fn new(window: &Window, only_hardware: bool) -> Result<Self, Error> {
        let device = device(only_hardware)?;
        let (system, name) = device.names();
        if only_hardware && is_software(&name) {
            return Err(Error(format!("{system} has no graphics card here, only {name}")));
        }
        device.claim_window(window)?;
        let claim = Claim { device, window: window.raw() };
        let device = &claim.device;
        // The newest picture replaces one that waits, and nothing here waits for the monitor. Every system has VSYNC.
        let mode = if device.window_supports_present_mode(window, SDL_GPU_PRESENTMODE_MAILBOX) {
            SDL_GPU_PRESENTMODE_MAILBOX
        } else {
            SDL_GPU_PRESENTMODE_VSYNC
        };
        device.set_swapchain_parameters(window, SDL_GPU_SWAPCHAINCOMPOSITION_SDR, mode)?;
        // One less picture on the way than SDL has by default. A refusal changes nothing.
        let _ = device.set_allowed_frames_in_flight(1);
        let sampler = device.create_sampler(&SDL_GPUSamplerCreateInfo {
            min_filter: SDL_GPU_FILTER_LINEAR,
            mag_filter: SDL_GPU_FILTER_LINEAR,
            mipmap_mode: SDL_GPU_SAMPLERMIPMAPMODE_NEAREST,
            address_mode_u: SDL_GPU_SAMPLERADDRESSMODE_CLAMP_TO_EDGE,
            address_mode_v: SDL_GPU_SAMPLERADDRESSMODE_CLAMP_TO_EDGE,
            address_mode_w: SDL_GPU_SAMPLERADDRESSMODE_CLAMP_TO_EDGE,
            ..Default::default()
        })?;
        let pipeline = pipeline(device, device.swapchain_texture_format(window))?;
        Ok(Self { slots: Vec::new(), sampler, pipeline, plain: None, driver: format!("{system}: {name}"), claim })
    }

    pub(crate) fn driver(&self) -> &str {
        &self.driver
    }

    pub(crate) fn draw(&mut self, window: &Window, layers: &[Layer]) -> Result<bool, Error> {
        let mut commands = self.claim.device.acquire_command_buffer()?;
        // A command buffer that has asked for the window must be submitted, even after an error.
        let target = match commands.acquire_swapchain_texture(window) {
            Ok(Some(target)) => target,
            Ok(None) => return commands.submit().map(|()| false),
            Err(error) => return commands.submit().and(Err(error)),
        };
        let size = (target.width(), target.height());
        let uploaded = upload(&self.claim.device, &mut self.slots, &mut commands, layers);
        if uploaded.is_ok() {
            compose(&self.slots, &self.sampler, &self.pipeline, &mut commands, &target, size, layers);
        }
        commands.submit()?;
        uploaded.map(|()| true)
    }

    pub(crate) fn shot(&mut self, (width, height): (u32, u32), layers: &[Layer]) -> Result<Shot, Error> {
        let device = &self.claim.device;
        let plain = match &mut self.plain {
            Some(plain) => plain,
            empty => empty.insert(pipeline(device, PLAIN)?),
        };
        let target = texture(device, (width, height), SDL_GPU_TEXTUREUSAGE_COLOR_TARGET)?;
        let bytes = width as usize * height as usize * 4;
        let back = transfer_buffer(device, bytes, SDL_GPU_TRANSFERBUFFERUSAGE_DOWNLOAD)?;
        let mut commands = device.acquire_command_buffer()?;
        let uploaded = upload(device, &mut self.slots, &mut commands, layers);
        if uploaded.is_ok() {
            compose(&self.slots, &self.sampler, plain, &mut commands, &target, (width, height), layers);
            let region = whole(&target, (width, height));
            commands.begin_copy_pass().download_from_texture(&region, &rows(&back, (width, height)));
        }
        commands.submit()?;
        uploaded?;
        device.wait_for_idle()?;
        let mut rgba = vec![0; bytes];
        let from = device.map_transfer_buffer(&back, false)?;
        // Safety: the buffer has `bytes` bytes, the device has finished, and `rgba` is as long.
        unsafe { std::ptr::copy_nonoverlapping(from, rgba.as_mut_ptr(), bytes) };
        device.unmap_transfer_buffer(&back);
        rgba.as_chunks_mut().0.iter_mut().for_each(|point: &mut [u8; 4]| point[3] = 255);
        Ok(Shot { width, height, rgba })
    }
}

/// Copies the points of every layer that has changed.
fn upload(
    device: &GpuDevice,
    slots: &mut Vec<Option<Slot>>,
    commands: &mut GpuCommandBuffer,
    layers: &[Layer],
) -> Result<(), Error> {
    slots.resize_with(slots.len().max(layers.len()), || None);
    for (slot, layer) in slots.iter_mut().zip(layers) {
        let size = (layer.width, layer.height);
        if slot.as_ref().is_none_or(|slot| slot.size != size) {
            *slot = Some(Slot {
                texture: texture(device, size, SDL_GPU_TEXTUREUSAGE_SAMPLER)?,
                transfer: transfer_buffer(device, layer.rgba.len(), SDL_GPU_TRANSFERBUFFERUSAGE_UPLOAD)?,
                size,
                stamp: !layer.stamp,
            });
        }
        let Some(slot) = slot.as_mut().filter(|slot| slot.stamp != layer.stamp) else { continue };
        let to = device.map_transfer_buffer(&slot.transfer, true)?;
        // Safety: the buffer was made for a picture of this size, and `Layer::check` has compared the length.
        unsafe { std::ptr::copy_nonoverlapping(layer.rgba.as_ptr(), to, layer.rgba.len()) };
        device.unmap_transfer_buffer(&slot.transfer);
        commands.begin_copy_pass().upload_to_texture(&rows(&slot.transfer, size), &whole(&slot.texture, size), true);
        slot.stamp = layer.stamp;
    }
    Ok(())
}

/// Draws the layers on black.
fn compose(
    slots: &[Option<Slot>],
    sampler: &GpuSampler,
    pipeline: &GpuGraphicsPipeline,
    commands: &mut GpuCommandBuffer,
    target: &dyn ColorTexture,
    size: (u32, u32),
    layers: &[Layer],
) {
    let pass = commands.begin_render_pass(&ColorTargetDescriptor {
        texture: target,
        clear_color: SDL_FColor { r: 0.0, g: 0.0, b: 0.0, a: 1.0 },
        load_op: SDL_GPU_LOADOP_CLEAR,
        store_op: SDL_GPU_STOREOP_STORE,
    });
    pass.bind_graphics_pipeline(pipeline);
    for (slot, layer) in slots.iter().zip(layers) {
        let place = layer.place;
        let seen = i64::from(place.x) < i64::from(size.0)
            && i64::from(place.y) < i64::from(size.1)
            && i64::from(place.x) + i64::from(place.width) > 0
            && i64::from(place.y) + i64::from(place.height) > 0;
        let Some(slot) = slot.as_ref().filter(|_| seen) else { continue };
        pass.set_viewport([place.x as f32, place.y as f32, place.width as f32, place.height as f32]);
        pass.bind_fragment_samplers(0, &[TextureSamplerBinding { texture: &slot.texture, sampler }]);
        // The block `Layer` of layer.frag.glsl; its size is a multiple of 16 bytes.
        let mut uniforms = [0; 16];
        uniforms[0..4].copy_from_slice(&(layer.width as f32).to_ne_bytes());
        uniforms[4..8].copy_from_slice(&(layer.height as f32).to_ne_bytes());
        uniforms[8..12].copy_from_slice(&u32::from(layer.smooth).to_ne_bytes());
        pass.push_fragment_uniform_data(0, &uniforms);
        pass.draw_primitives(3, 1, 0, 0);
    }
}

fn device(only_hardware: bool) -> Result<GpuDevice, Error> {
    let properties = Properties::new()?;
    let set = |name: *const c_char, value| {
        // Safety: the names are C strings of SDL that live as long as the program.
        properties.set_bool_cstr(unsafe { CStr::from_ptr(name) }, value)
    };
    set(SDL_PROP_GPU_DEVICE_CREATE_SHADERS_SPIRV_BOOLEAN, true)?;
    set(SDL_PROP_GPU_DEVICE_CREATE_VULKAN_REQUIRE_HARDWARE_ACCELERATION_BOOLEAN, only_hardware)?;
    // What is not used is not asked for, so that old graphics cards are not refused.
    for unused in [
        SDL_PROP_GPU_DEVICE_CREATE_DEBUGMODE_BOOLEAN,
        SDL_PROP_GPU_DEVICE_CREATE_FEATURE_CLIP_DISTANCE_BOOLEAN,
        SDL_PROP_GPU_DEVICE_CREATE_FEATURE_DEPTH_CLAMPING_BOOLEAN,
        SDL_PROP_GPU_DEVICE_CREATE_FEATURE_INDIRECT_DRAW_FIRST_INSTANCE_BOOLEAN,
        SDL_PROP_GPU_DEVICE_CREATE_FEATURE_ANISOTROPY_BOOLEAN,
    ] {
        set(unused, false)?;
    }
    GpuDevice::with_properties(&properties)
}

fn texture(
    device: &GpuDevice,
    (width, height): (u32, u32),
    usage: SDL_GPUTextureUsageFlags,
) -> Result<GpuTexture, Error> {
    device.create_texture(&SDL_GPUTextureCreateInfo {
        r#type: SDL_GPU_TEXTURETYPE_2D,
        format: PLAIN,
        usage,
        width,
        height,
        layer_count_or_depth: 1,
        num_levels: 1,
        sample_count: SDL_GPU_SAMPLECOUNT_1,
        ..Default::default()
    })
}

fn transfer_buffer(
    device: &GpuDevice,
    bytes: usize,
    usage: SDL_GPUTransferBufferUsage,
) -> Result<GpuTransferBuffer, Error> {
    let size = u32::try_from(bytes).map_err(|_| Error("the picture is too large".into()))?;
    device.create_transfer_buffer(&SDL_GPUTransferBufferCreateInfo { usage, size, ..Default::default() })
}

fn rows(transfer_buffer: &GpuTransferBuffer, (width, height): (u32, u32)) -> TextureTransferInfo<'_> {
    TextureTransferInfo { transfer_buffer, offset: 0, pixels_per_row: width, rows_per_layer: height }
}

fn whole(texture: &GpuTexture, (w, h): (u32, u32)) -> TextureRegion<'_> {
    TextureRegion { texture, mip_level: 0, layer: 0, x: 0, y: 0, z: 0, w, h, d: 1 }
}

fn pipeline(device: &GpuDevice, format: SDL_GPUTextureFormat) -> Result<GpuGraphicsPipeline, Error> {
    let shader = |code: &[u8], stage, samplers, uniforms| {
        device.create_shader(&ShaderDescriptor {
            code,
            entrypoint: c"main",
            format: SDL_GPU_SHADERFORMAT_SPIRV,
            stage,
            num_samplers: samplers,
            num_storage_textures: 0,
            num_storage_buffers: 0,
            num_uniform_buffers: uniforms,
        })
    };
    let vertex = shader(include_bytes!("../shaders/layer.vert.spv"), SDL_GPU_SHADERSTAGE_VERTEX, 0, 0)?;
    let fragment = shader(include_bytes!("../shaders/layer.frag.spv"), SDL_GPU_SHADERSTAGE_FRAGMENT, 1, 1)?;
    let targets = [SDL_GPUColorTargetDescription {
        format,
        blend_state: SDL_GPUColorTargetBlendState {
            src_color_blendfactor: SDL_GPU_BLENDFACTOR_SRC_ALPHA,
            dst_color_blendfactor: SDL_GPU_BLENDFACTOR_ONE_MINUS_SRC_ALPHA,
            color_blend_op: SDL_GPU_BLENDOP_ADD,
            src_alpha_blendfactor: SDL_GPU_BLENDFACTOR_ONE,
            dst_alpha_blendfactor: SDL_GPU_BLENDFACTOR_ONE_MINUS_SRC_ALPHA,
            alpha_blend_op: SDL_GPU_BLENDOP_ADD,
            enable_blend: true,
            ..Default::default()
        },
    }];
    device.create_graphics_pipeline(&GraphicsPipelineDescriptor {
        vertex_shader: &vertex,
        fragment_shader: &fragment,
        vertex_input_state: SDL_GPUVertexInputState::default(),
        primitive_type: SDL_GPU_PRIMITIVETYPE_TRIANGLELIST,
        rasterizer_state: SDL_GPURasterizerState {
            fill_mode: SDL_GPU_FILLMODE_FILL,
            cull_mode: SDL_GPU_CULLMODE_NONE,
            front_face: SDL_GPU_FRONTFACE_COUNTER_CLOCKWISE,
            enable_depth_clip: true,
            ..Default::default()
        },
        multisample_state: SDL_GPUMultisampleState { sample_count: SDL_GPU_SAMPLECOUNT_1, ..Default::default() },
        depth_stencil_state: SDL_GPUDepthStencilState::default(),
        target_info: SDL_GPUGraphicsPipelineTargetInfo {
            color_target_descriptions: targets.as_ptr(),
            num_color_targets: targets.len() as u32,
            ..Default::default()
        },
    })
}
