// Copyright (C) 2026 by Eugene Flanagin. Licensed under BSD-3-Clause; see ../../../LICENSE.

//! The processor's picture in a Wayland window.
//!
//! SDL 3.4 can bring a picture to a Wayland window only through OpenGL or Vulkan. A PC without a working graphics
//! driver would then have no window at all. So this file gives the points to the compositor in shared memory, with the
//! core protocol of Wayland alone (`wl_shm`). SDL keeps the window; only its content comes from here.

use std::{
    cell::Cell,
    ffi::{CStr, c_char, c_int, c_long, c_void},
    ptr::{null, null_mut},
};

use sdl3::{Error, video::Window};

/// A `struct wl_interface`. Only its address is used.
type Interface = c_void;
/// A `struct wl_proxy`, the client's side of an object of the compositor.
type Proxy = c_void;

/// A `union wl_argument`.
#[repr(C)]
#[derive(Clone, Copy)]
union Argument {
    int: i32,
    uint: u32,
    text: *const c_char,
    object: *mut Proxy,
    /// The whole width of the union.
    all: u64,
}

fn int(int: i32) -> Argument {
    let mut argument = Argument { all: 0 };
    argument.int = int;
    argument
}

fn uint(uint: u32) -> Argument {
    let mut argument = Argument { all: 0 };
    argument.uint = uint;
    argument
}

/// The place of a new object in the arguments. The library fills it.
const NEW: Argument = Argument { all: 0 };

unsafe extern "C" {
    pub(crate) fn dlopen(name: *const c_char, flags: c_int) -> *mut c_void;
    pub(crate) fn dlsym(library: *mut c_void, name: *const c_char) -> *mut c_void;
    fn memfd_create(name: *const c_char, flags: u32) -> c_int;
    fn ftruncate(file: c_int, length: c_long) -> c_int;
    fn mmap(at: *mut c_void, length: usize, access: c_int, flags: c_int, file: c_int, offset: c_long) -> *mut c_void;
    fn munmap(at: *mut c_void, length: usize) -> c_int;
    fn close(file: c_int) -> c_int;
}

pub(crate) const RTLD_NOW: c_int = 2;
const MFD_CLOEXEC: u32 = 1;
const PROT_READ_WRITE: c_int = 1 | 2;
const MAP_SHARED: c_int = 1;
const MAP_FAILED: *mut c_void = usize::MAX as *mut c_void;

// The numbers of the requests, from the file wayland.xml of the protocol.
const DISPLAY_GET_REGISTRY: u32 = 1;
const REGISTRY_BIND: u32 = 0;
const SHM_CREATE_POOL: u32 = 0;
const POOL_CREATE_BUFFER: u32 = 0;
const POOL_DESTROY: u32 = 1;
const BUFFER_DESTROY: u32 = 0;
const SURFACE_ATTACH: u32 = 1;
const SURFACE_DAMAGE: u32 = 2;
const SURFACE_COMMIT: u32 = 6;
/// `WL_SHM_FORMAT_XRGB8888`, which every compositor must know.
const XRGB8888: u32 = 1;

macro_rules! library {
    ($($name:ident: fn($($argument:ty),*) $(-> $result:ty)?;)* => $($data:ident)*) => {
        /// The functions of libwayland-client. It is loaded at run time, as SDL does it, so that a PC with only X11
        /// does not need it.
        struct Library {
            $($name: unsafe extern "C" fn($($argument),*) $(-> $result)?,)*
            $($data: *const Interface,)*
        }

        impl Library {
            fn load() -> Option<Self> {
                // Safety: the names are C strings. The functions have had these forms since libwayland 1.11, and the
                // library is never closed.
                unsafe {
                    let library = dlopen(c"libwayland-client.so.0".as_ptr(), RTLD_NOW);
                    if library.is_null() {
                        return None;
                    }
                    let find = |name: &CStr| {
                        let found = dlsym(library, name.as_ptr());
                        (!found.is_null()).then_some(found)
                    };
                    $(let $name = find(CStr::from_bytes_with_nul_unchecked(
                        concat!(stringify!($name), "\0").as_bytes()))?;)*
                    $(let $data = find(CStr::from_bytes_with_nul_unchecked(
                        concat!(stringify!($data), "\0").as_bytes()))?;)*
                    Some(Self {
                        $($name: std::mem::transmute::<*mut c_void, unsafe extern "C" fn($($argument),*) $(-> $result)?>($name),)*
                        $($data,)*
                    })
                }
            }
        }
    };
}

library! {
    wl_proxy_create_wrapper: fn(*mut Proxy) -> *mut Proxy;
    wl_proxy_wrapper_destroy: fn(*mut Proxy);
    wl_proxy_set_queue: fn(*mut Proxy, *mut c_void);
    wl_proxy_marshal_array: fn(*mut Proxy, u32, *mut Argument);
    wl_proxy_marshal_array_constructor_versioned:
        fn(*mut Proxy, u32, *mut Argument, *const Interface, u32) -> *mut Proxy;
    wl_proxy_add_listener: fn(*mut Proxy, *const c_void, *mut c_void) -> c_int;
    wl_proxy_destroy: fn(*mut Proxy);
    wl_display_create_queue: fn(*mut c_void) -> *mut c_void;
    wl_event_queue_destroy: fn(*mut c_void);
    wl_display_roundtrip_queue: fn(*mut c_void, *mut c_void) -> c_int;
    wl_display_dispatch_queue_pending: fn(*mut c_void, *mut c_void) -> c_int;
    wl_display_flush: fn(*mut c_void) -> c_int;
    => wl_registry_interface wl_shm_interface wl_shm_pool_interface wl_buffer_interface
}

/// The callbacks of a `wl_registry`.
#[repr(C)]
struct RegistryEvents {
    global: unsafe extern "C" fn(*mut c_void, *mut Proxy, u32, *const c_char, u32),
    gone: unsafe extern "C" fn(*mut c_void, *mut Proxy, u32),
}

static REGISTRY_EVENTS: RegistryEvents = RegistryEvents { global: found, gone };

/// Notes the number under which the compositor offers its shared memory.
unsafe extern "C" fn found(data: *mut c_void, _: *mut Proxy, number: u32, interface: *const c_char, _version: u32) {
    // Safety: `data` is the `Cell` in `Memory::new`, which waits for this call; the name is a C string.
    unsafe {
        if CStr::from_ptr(interface) == c"wl_shm" {
            (*data.cast::<Cell<Option<u32>>>()).set(Some(number));
        }
    }
}

unsafe extern "C" fn gone(_: *mut c_void, _: *mut Proxy, _: u32) {}

/// The callback of a `wl_buffer`.
#[repr(C)]
struct BufferEvents {
    release: unsafe extern "C" fn(*mut c_void, *mut Proxy),
}

static BUFFER_EVENTS: BufferEvents = BufferEvents { release: released };

unsafe extern "C" fn released(busy: *mut c_void, _: *mut Proxy) {
    // Safety: the box in `Buffer::busy` lives as long as the buffer, and events come only while the queue is worked on.
    unsafe { (*busy.cast::<Cell<bool>>()).set(false) }
}

/// A picture in memory that the compositor reads too.
struct Buffer {
    object: *mut Proxy,
    points: *mut c_void,
    length: usize,
    /// The compositor still shows it, so nothing may be written.
    busy: Box<Cell<bool>>,
}

/// One picture on the screen, one that waits, one to draw.
const BUFFERS: usize = 3;

/// The memory that this program and the compositor share.
pub(crate) struct Memory {
    library: Library,
    display: *mut c_void,
    surface: *mut Proxy,
    queue: *mut c_void,
    shm: *mut Proxy,
    size: (u32, u32),
    buffers: Vec<Buffer>,
}

impl Memory {
    /// `None` when the window is not a Wayland window. The window must live longer.
    pub(crate) fn new(window: &Window) -> Option<Result<Self, Error>> {
        let (display, surface) = window.wayland()?;
        Some(Self::connect(display, surface).ok_or_else(|| Error("Wayland offers no shared memory".into())))
    }

    fn connect(display: *mut c_void, surface: *mut Proxy) -> Option<Self> {
        let library = Library::load()?;
        let number = Cell::new(None);
        // Safety: `display` is the connection of SDL. The objects get a queue of their own, so that neither side takes
        // events of the other. The callback writes to `number` only during the round trip here.
        unsafe {
            let queue = (library.wl_display_create_queue)(display);
            let wrapper = (library.wl_proxy_create_wrapper)(display);
            if queue.is_null() || wrapper.is_null() {
                return None;
            }
            (library.wl_proxy_set_queue)(wrapper, queue);
            let registry = library.make(wrapper, DISPLAY_GET_REGISTRY, &mut [NEW], library.wl_registry_interface, 1);
            (library.wl_proxy_wrapper_destroy)(wrapper);
            let mut shm = null_mut();
            if !registry.is_null() {
                let events = (&raw const REGISTRY_EVENTS).cast();
                (library.wl_proxy_add_listener)(registry, events, (&raw const number).cast_mut().cast());
                (library.wl_display_roundtrip_queue)(display, queue);
                if let Some(number) = number.get() {
                    let mut arguments = [uint(number), Argument { text: c"wl_shm".as_ptr() }, uint(1), NEW];
                    shm = library.make(registry, REGISTRY_BIND, &mut arguments, library.wl_shm_interface, 1);
                }
                (library.wl_proxy_destroy)(registry);
            }
            if shm.is_null() {
                (library.wl_event_queue_destroy)(queue);
                return None;
            }
            Some(Self { library, display, surface, queue, shm, size: (0, 0), buffers: Vec::new() })
        }
    }

    /// Lets `draw` fill a free picture of this size and shows it. False when the compositor still has all pictures,
    /// for example because the window is hidden.
    pub(crate) fn show(&mut self, size: (u32, u32), draw: impl FnOnce(&mut [u8])) -> Result<bool, Error> {
        let (width, height) = (size.0 as i32, size.1 as i32);
        // Safety: every object is valid as long as `self`. A buffer is written only when the compositor has released
        // it, and its memory has 4 bytes for each point.
        unsafe {
            (self.library.wl_display_dispatch_queue_pending)(self.display, self.queue);
            if self.size != size {
                self.forget();
                for _ in 0..BUFFERS {
                    let buffer = self.buffer(width, height)?;
                    self.buffers.push(buffer);
                }
                self.size = size;
            }
            let Some(buffer) = self.buffers.iter().find(|buffer| !buffer.busy.get()) else { return Ok(false) };
            draw(std::slice::from_raw_parts_mut(buffer.points.cast(), buffer.length));
            buffer.busy.set(true);
            let send = |request, arguments: &mut [Argument]| {
                (self.library.wl_proxy_marshal_array)(self.surface, request, arguments.as_mut_ptr());
            };
            send(SURFACE_ATTACH, &mut [Argument { object: buffer.object }, int(0), int(0)]);
            // Counted in the units of the window, which are never smaller than a point here: more is cut off.
            send(SURFACE_DAMAGE, &mut [int(0), int(0), int(width), int(height)]);
            send(SURFACE_COMMIT, &mut []);
            (self.library.wl_display_flush)(self.display);
        }
        Ok(true)
    }

    /// Safety: only for a positive size.
    unsafe fn buffer(&self, width: i32, height: i32) -> Result<Buffer, Error> {
        let failed = |what: &str| Error(format!("{what}: {}", std::io::Error::last_os_error()));
        let length = width as usize * height as usize * 4;
        // Safety: system calls with checked results. The compositor gets its own copy of the file number.
        unsafe {
            let file = memfd_create(c"pc98play".as_ptr(), MFD_CLOEXEC);
            if file < 0 {
                return Err(failed("no shared memory"));
            }
            let mapped = if ftruncate(file, length as c_long) == 0 {
                mmap(null_mut(), length, PROT_READ_WRITE, MAP_SHARED, file, 0)
            } else {
                MAP_FAILED
            };
            if mapped == MAP_FAILED {
                let error = failed("no shared memory");
                close(file);
                return Err(error);
            }
            let library = &self.library;
            let mut arguments = [NEW, int(file), int(length as i32)];
            let pool = library.make(self.shm, SHM_CREATE_POOL, &mut arguments, library.wl_shm_pool_interface, 1);
            let mut object = null_mut();
            if !pool.is_null() {
                let mut arguments = [NEW, int(0), int(width), int(height), int(width * 4), uint(XRGB8888)];
                object = library.make(pool, POOL_CREATE_BUFFER, &mut arguments, library.wl_buffer_interface, 1);
                library.end(pool, POOL_DESTROY);
            }
            close(file);
            if object.is_null() {
                munmap(mapped, length);
                return Err(Error("Wayland gave no buffer".into()));
            }
            let busy = Box::new(Cell::new(false));
            let data = (&raw const *busy).cast_mut().cast();
            (library.wl_proxy_add_listener)(object, (&raw const BUFFER_EVENTS).cast(), data);
            Ok(Buffer { object, points: mapped, length, busy })
        }
    }

    /// Gives every buffer back. The compositor keeps what it still shows.
    fn forget(&mut self) {
        self.size = (0, 0);
        for buffer in self.buffers.drain(..) {
            // Safety: the buffer is valid, and nothing uses it after this.
            unsafe {
                self.library.end(buffer.object, BUFFER_DESTROY);
                munmap(buffer.points, buffer.length);
            }
        }
    }
}

impl Library {
    /// Sends a request that makes an object.
    ///
    /// Safety: `from` is valid, and the arguments are those of the request.
    unsafe fn make(
        &self,
        from: *mut Proxy,
        request: u32,
        arguments: &mut [Argument],
        interface: *const Interface,
        version: u32,
    ) -> *mut Proxy {
        // Safety: see above.
        unsafe {
            (self.wl_proxy_marshal_array_constructor_versioned)(
                from,
                request,
                arguments.as_mut_ptr(),
                interface,
                version,
            )
        }
    }

    /// Sends the request that ends an object, and frees it.
    ///
    /// Safety: `object` is valid and is not used again.
    unsafe fn end(&self, object: *mut Proxy, request: u32) {
        // Safety: see above. These requests have no arguments.
        unsafe {
            (self.wl_proxy_marshal_array)(object, request, null::<Argument>().cast_mut());
            (self.wl_proxy_destroy)(object);
        }
    }
}

impl Drop for Memory {
    fn drop(&mut self) {
        self.forget();
        // Safety: both are valid. Every object of the queue is gone when the queue goes.
        unsafe {
            (self.library.wl_proxy_destroy)(self.shm);
            (self.library.wl_event_queue_destroy)(self.queue);
        }
    }
}
