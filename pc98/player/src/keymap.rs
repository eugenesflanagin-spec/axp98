// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! From the keyboard of the desktop to the keyboard of the PC-98.
//!
//! The numbers of the places are those of the USB standard, which SDL uses too. The places of XFER, NFER, STOP, COPY,
//! HELP, GRPH and of the signs on a keyboard with American keys are those of Neetan, so that nobody has to learn two
//! sets.

use pc98_contract::keys;

/// Places by their USB numbers.
pub mod place {
    pub const RETURN: u32 = 40;
    pub const ESCAPE: u32 = 41;
    pub const TAB: u32 = 43;
    pub const LEFT_BRACKET: u32 = 47;
    pub const RIGHT_BRACKET: u32 = 48;
    pub const BACKSLASH: u32 = 49;
    pub const NON_US_HASH: u32 = 50;
    pub const GRAVE: u32 = 53;
    pub const HOME: u32 = 74;
    pub const PAGE_UP: u32 = 75;
    pub const END: u32 = 77;
    pub const PAGE_DOWN: u32 = 78;
    pub const RIGHT: u32 = 79;
    pub const LEFT: u32 = 80;
    pub const DOWN: u32 = 81;
    pub const UP: u32 = 82;
    pub const KP_ENTER: u32 = 88;
    pub const KP_1: u32 = 89;
    pub const KP_9: u32 = 97;
    pub const KP_0: u32 = 98;
    pub const KP_PERIOD: u32 = 99;
}

/// The keys that are not letters or digits.
const PLACES: [(u32, &str); 68] = [
    (place::RETURN, "return"),
    (place::ESCAPE, "esc"),
    (42, "bs"),
    (place::TAB, "tab"),
    (44, "space"),
    (45, "-"),
    (46, "^"),
    (51, ";"),
    (52, ":"),
    (54, ","),
    (55, "."),
    (56, "/"),
    (57, "caps"),
    (58, "f1"),
    (59, "f2"),
    (60, "f3"),
    (61, "f4"),
    (62, "f5"),
    (63, "f6"),
    (64, "f7"),
    (65, "f8"),
    (66, "f9"),
    (67, "f10"),
    (68, "vf1"),
    (69, "vf2"),
    (104, "vf3"),
    (105, "vf4"),
    (106, "vf5"),
    (70, "copy"), // Print Screen
    (71, "kana"), // Scroll Lock
    (72, "stop"), // Pause
    (73, "ins"),
    (place::HOME, "home"),
    (place::PAGE_UP, "roll-up"),
    (76, "del"),
    (place::END, "help"),
    (place::PAGE_DOWN, "roll-down"),
    (place::RIGHT, "right"),
    (place::LEFT, "left"),
    (place::DOWN, "down"),
    (place::UP, "up"),
    (84, "kp-divide"),
    (85, "kp-multiply"),
    (86, "kp-minus"),
    (87, "kp-plus"),
    (place::KP_ENTER, "return"),
    (89, "kp-1"),
    (90, "kp-2"),
    (91, "kp-3"),
    (92, "kp-4"),
    (93, "kp-5"),
    (94, "kp-6"),
    (95, "kp-7"),
    (96, "kp-8"),
    (97, "kp-9"),
    (place::KP_0, "kp-0"),
    (place::KP_PERIOD, "kp-period"),
    (100, "_"),    // the key beside the left Shift of European keyboards
    (101, "nfer"), // Menu
    (103, "kp-equal"),
    (133, "kp-comma"),
    // Keys that only Japanese keyboards have: ro, katakana/hiragana, yen, henkan, muhenkan.
    (135, "_"),
    (136, "kana"),
    (137, "yen"),
    (138, "xfer"),
    (139, "nfer"),
    (226, "grph"), // left Alt
    (230, "xfer"), // right Alt
];

/// The signs whose keys lie at another place on Japanese keyboards: American, then Japanese.
const SIGNS: [(u32, Option<&str>, Option<&str>); 5] = [
    (place::GRAVE, Some("@"), None),
    (place::LEFT_BRACKET, Some("["), Some("@")),
    (place::RIGHT_BRACKET, Some("]"), Some("[")),
    (place::BACKSLASH, Some("yen"), Some("]")),
    (place::NON_US_HASH, Some("]"), Some("]")),
];

/// The PC-98 key at this place. `japanese`: the keyboard has the layout of Japan, which is that of the PC-98.
pub fn key_at(place: u32, japanese: bool) -> Option<u8> {
    if let 4..=29 = place {
        let letter = [b'a' + (place - 4) as u8];
        return keys::code(std::str::from_utf8(&letter).ok()?);
    }
    if let 30..=39 = place {
        return Some((place - 29) as u8);
    }
    if let Some((_, american, japan)) = SIGNS.iter().find(|(known, ..)| *known == place) {
        return keys::code((if japanese { *japan } else { *american })?);
    }
    match place {
        224 | 228 => keys::code("ctrl"),
        225 | 229 => keys::code("shift"),
        _ => PLACES.iter().find(|(known, _)| *known == place).and_then(|(_, name)| keys::code(name)),
    }
}

/// The places that do the work of the special keys, for the panel. `without` is the key for the panel itself.
pub fn special_places(japanese: bool, without: Option<u32>) -> Vec<(u8, u32)> {
    ["xfer", "nfer", "stop", "copy", "help", "grph", "kana", "home", "vf1", "vf2"]
        .iter()
        .filter_map(|name| {
            let code = keys::code(name)?;
            let mut places = (70..=230).filter(|place| *place < 107 || *place > 134);
            // The Japanese keys only for those who have them.
            let place = places.find(|place| {
                key_at(*place, japanese) == Some(code) && Some(*place) != without && (japanese || *place != 136)
            });
            place.or_else(|| (58..70).find(|place| key_at(*place, japanese) == Some(code))).map(|place| (code, place))
        })
        .collect()
}

/// Keys that stay down when they are pressed once, until they are pressed again.
pub fn locks(code: u8) -> bool {
    [keys::code("caps"), keys::code("kana")].contains(&Some(code))
}

/// True when the key gives a character, which then comes as text and not as a key.
pub fn gives_text(place: u32, key: u32, num_lock: bool) -> bool {
    const FROM_PLACE: u32 = 1 << 30;
    match place {
        84..=87 | 103 | 133 => true,
        place::KP_1..=place::KP_PERIOD => num_lock,
        _ => key & FROM_PLACE == 0 && key >= 0x20 && key != 0x7F,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn name(place: u32, japanese: bool) -> &'static str {
        key_at(place, japanese).and_then(keys::name).unwrap_or("")
    }

    #[test]
    fn letters_and_digits() {
        assert_eq!((name(4, false), name(29, false)), ("a", "z"));
        assert_eq!((name(30, false), name(38, false), name(39, false)), ("1", "9", "0"));
    }

    #[test]
    fn every_name_in_the_table_exists() {
        for (place, name) in PLACES {
            assert!(keys::code(name).is_some(), "{name}");
            assert_eq!(key_at(place, false), keys::code(name), "{name}");
        }
    }

    /// Every key of the PC-98 can be reached with a keyboard that has only the usual keys.
    #[test]
    fn every_key_has_a_place() {
        for (name, code) in keys::KEYS {
            assert!((0..256).any(|place| key_at(place, false) == Some(code)), "{name}");
        }
    }

    #[test]
    fn japanese_keyboards_have_the_layout_of_the_pc_98() {
        let row = [place::LEFT_BRACKET, place::RIGHT_BRACKET, place::NON_US_HASH, 137, 135];
        assert_eq!(row.map(|place| name(place, true)), ["@", "[", "]", "yen", "_"]);
        let row = [place::GRAVE, place::LEFT_BRACKET, place::RIGHT_BRACKET, place::BACKSLASH];
        assert_eq!(row.map(|place| name(place, false)), ["@", "[", "]", "yen"]);
    }

    #[test]
    fn special_keys_are_named_by_what_the_keyboard_has() {
        let places = |japanese| special_places(japanese, Some(228));
        let of = |name: &str, japanese| {
            places(japanese).iter().find(|(code, _)| Some(*code) == keys::code(name)).map(|(_, place)| *place)
        };
        assert_eq!(of("nfer", false), Some(101));
        assert_eq!(of("kana", false), Some(71));
        assert_eq!(of("vf1", false), Some(68));
        assert_eq!(of("grph", true), Some(226));
        assert_eq!(places(false).len(), 10);
    }

    #[test]
    fn which_keys_give_text() {
        assert!(gives_text(4, u32::from(b'a'), false));
        assert!(gives_text(47, 0xFC, false));
        assert!(!gives_text(place::RETURN, 13, false) && !gives_text(42, 8, false) && !gives_text(76, 0x7F, false));
        assert!(!gives_text(58, 1 << 30 | 58, false));
        assert!(gives_text(89, 1 << 30 | 89, true) && !gives_text(89, 1 << 30 | 89, false));
    }
}
