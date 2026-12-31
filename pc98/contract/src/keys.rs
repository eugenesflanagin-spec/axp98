// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! Names for the keys of the PC-98 keyboard, the mouse buttons and the parts of a joystick.
//!
//! The numbers are the scan codes that the keyboard sends (NEC, *PC-9800 Series Technical Data Book*): bit 7 is set
//! when a key is released.

use crate::form::words;

/// Set in a scan code when the key is released.
pub const RELEASED: u8 = 0x80;

/// Every key with its name. Names are in small letters; letters, digits and signs name themselves.
pub const KEYS: [(&str, u8); 104] = [
    ("esc", 0x00),
    ("1", 0x01),
    ("2", 0x02),
    ("3", 0x03),
    ("4", 0x04),
    ("5", 0x05),
    ("6", 0x06),
    ("7", 0x07),
    ("8", 0x08),
    ("9", 0x09),
    ("0", 0x0A),
    ("-", 0x0B),
    ("^", 0x0C),
    ("yen", 0x0D),
    ("bs", 0x0E),
    ("tab", 0x0F),
    ("q", 0x10),
    ("w", 0x11),
    ("e", 0x12),
    ("r", 0x13),
    ("t", 0x14),
    ("y", 0x15),
    ("u", 0x16),
    ("i", 0x17),
    ("o", 0x18),
    ("p", 0x19),
    ("@", 0x1A),
    ("[", 0x1B),
    ("return", 0x1C),
    ("a", 0x1D),
    ("s", 0x1E),
    ("d", 0x1F),
    ("f", 0x20),
    ("g", 0x21),
    ("h", 0x22),
    ("j", 0x23),
    ("k", 0x24),
    ("l", 0x25),
    (";", 0x26),
    (":", 0x27),
    ("]", 0x28),
    ("z", 0x29),
    ("x", 0x2A),
    ("c", 0x2B),
    ("v", 0x2C),
    ("b", 0x2D),
    ("n", 0x2E),
    ("m", 0x2F),
    (",", 0x30),
    (".", 0x31),
    ("/", 0x32),
    ("_", 0x33),
    ("space", 0x34),
    ("xfer", 0x35),
    ("roll-up", 0x36),
    ("roll-down", 0x37),
    ("ins", 0x38),
    ("del", 0x39),
    ("up", 0x3A),
    ("left", 0x3B),
    ("right", 0x3C),
    ("down", 0x3D),
    ("home", 0x3E),
    ("help", 0x3F),
    ("kp-minus", 0x40),
    ("kp-divide", 0x41),
    ("kp-7", 0x42),
    ("kp-8", 0x43),
    ("kp-9", 0x44),
    ("kp-multiply", 0x45),
    ("kp-4", 0x46),
    ("kp-5", 0x47),
    ("kp-6", 0x48),
    ("kp-plus", 0x49),
    ("kp-1", 0x4A),
    ("kp-2", 0x4B),
    ("kp-3", 0x4C),
    ("kp-equal", 0x4D),
    ("kp-0", 0x4E),
    ("kp-comma", 0x4F),
    ("kp-period", 0x50),
    ("nfer", 0x51),
    ("vf1", 0x52),
    ("vf2", 0x53),
    ("vf3", 0x54),
    ("vf4", 0x55),
    ("vf5", 0x56),
    ("stop", 0x60),
    ("copy", 0x61),
    ("f1", 0x62),
    ("f2", 0x63),
    ("f3", 0x64),
    ("f4", 0x65),
    ("f5", 0x66),
    ("f6", 0x67),
    ("f7", 0x68),
    ("f8", 0x69),
    ("f9", 0x6A),
    ("f10", 0x6B),
    ("shift", 0x70),
    ("caps", 0x71),
    ("kana", 0x72),
    ("grph", 0x73),
    ("ctrl", 0x74),
];

/// The scan code of a key.
pub fn code(name: &str) -> Option<u8> {
    KEYS.iter().find(|(known, _)| *known == name).map(|(_, code)| *code)
}

/// The name of a key. Bit 7 is ignored.
pub fn name(code: u8) -> Option<&'static str> {
    KEYS.iter().find(|(_, known)| *known == code & !RELEASED).map(|(name, _)| *name)
}

words! {
    /// The two buttons of the PC-98 mouse.
    MouseButton {
        /// Left button.
        Left = "left",
        /// Right button.
        Right = "right",
    }
}

words! {
    /// A direction or trigger of a joystick.
    PadPart {
        /// Up.
        Up = "up",
        /// Down.
        Down = "down",
        /// Left.
        Left = "left",
        /// Right.
        Right = "right",
        /// First trigger.
        Trigger1 = "trigger-1",
        /// Second trigger.
        Trigger2 = "trigger-2",
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn names_and_codes_are_unique() {
        for (at, (name, code)) in KEYS.iter().enumerate() {
            assert!(KEYS[..at].iter().all(|(n, c)| n != name && c < code), "{name}");
            assert_eq!(super::code(name), Some(*code));
            assert_eq!(super::name(code | RELEASED), Some(*name));
        }
        assert_eq!(code("Return"), None);
        assert_eq!(name(0x57), None);
    }
}
