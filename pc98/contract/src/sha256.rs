// SPDX-License-Identifier: LGPL-2.1-or-later
// axp98 is Copyright (C) 2026 by Eugene Flanagin. Licensed under LGPL-2.1-or-later.

//! SHA-256, written from FIPS PUB 180-4. It names files, disks and pictures; nothing secret depends on it.

/// The SHA-256 of some bytes, as 64 small hexadecimal digits.
pub fn hex(data: &[u8]) -> String {
    let mut hash = Sha256::default();
    hash.update(data);
    hash.finish()
}

/// A SHA-256 that is taken piece by piece.
#[derive(Clone)]
pub struct Sha256 {
    state: [u32; 8],
    rest: Vec<u8>,
    length: u64,
}

impl Default for Sha256 {
    fn default() -> Self {
        Self { state: START, rest: Vec::new(), length: 0 }
    }
}

impl Sha256 {
    /// Adds bytes.
    pub fn update(&mut self, mut data: &[u8]) {
        self.length += data.len() as u64;
        if !self.rest.is_empty() {
            let (first, later) = data.split_at(data.len().min(64 - self.rest.len()));
            self.rest.extend_from_slice(first);
            data = later;
            if self.rest.len() < 64 {
                return;
            }
            let block = std::mem::take(&mut self.rest);
            block.as_chunks().0.iter().for_each(|block| self.block(block));
        }
        let (blocks, rest) = data.as_chunks();
        blocks.iter().for_each(|block| self.block(block));
        self.rest.extend_from_slice(rest);
    }

    /// The result, as 64 small hexadecimal digits.
    pub fn finish(mut self) -> String {
        let bits = self.length * 8;
        let zeros = (119 - self.rest.len()) % 64;
        self.update(&[&[0x80], &[0; 63][..zeros], &bits.to_be_bytes()].concat());
        self.state.iter().map(|word| format!("{word:08x}")).collect()
    }

    fn block(&mut self, block: &[u8; 64]) {
        let mut w = [0u32; 64];
        for (word, bytes) in w.iter_mut().zip(block.as_chunks().0) {
            *word = u32::from_be_bytes(*bytes);
        }
        for t in 16..64 {
            let s0 = w[t - 15].rotate_right(7) ^ w[t - 15].rotate_right(18) ^ (w[t - 15] >> 3);
            let s1 = w[t - 2].rotate_right(17) ^ w[t - 2].rotate_right(19) ^ (w[t - 2] >> 10);
            w[t] = w[t - 16].wrapping_add(s0).wrapping_add(w[t - 7]).wrapping_add(s1);
        }
        let [mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut h] = self.state;
        for t in 0..64 {
            let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
            let t1 = h.wrapping_add(s1).wrapping_add((e & f) ^ (!e & g)).wrapping_add(K[t]).wrapping_add(w[t]);
            let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
            let t2 = s0.wrapping_add((a & b) ^ (a & c) ^ (b & c));
            (h, g, f, e) = (g, f, e, d.wrapping_add(t1));
            (d, c, b, a) = (c, b, a, t1.wrapping_add(t2));
        }
        for (word, add) in self.state.iter_mut().zip([a, b, c, d, e, f, g, h]) {
            *word = word.wrapping_add(add);
        }
    }
}

/// The first 32 bits of the fractional parts of the square roots of the first 8 primes.
const START: [u32; 8] = fractions::<8>(2);
/// The first 32 bits of the fractional parts of the cube roots of the first 64 primes.
const K: [u32; 64] = fractions::<64>(3);

/// Computes both tables from their definition in the standard.
const fn fractions<const N: usize>(power: u32) -> [u32; N] {
    let (mut table, mut count, mut prime) = ([0; N], 0, 2u128);
    while count < N {
        let mut divisor = 2;
        while divisor * divisor <= prime && prime % divisor != 0 {
            divisor += 1;
        }
        if divisor * divisor > prime {
            // The largest number whose power is not above prime * 2^(32 * power) is the root * 2^32, rounded down.
            let (wanted, mut root, mut bit) = (prime << (32 * power), 0u128, 1u128 << 36);
            while bit > 0 {
                let next = root | bit;
                if next.pow(power) <= wanted {
                    root = next;
                }
                bit >>= 1;
            }
            table[count] = root as u32;
            count += 1;
        }
        prime += 1;
    }
    table
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The examples that NIST publishes with the standard.
    #[test]
    fn published_examples() {
        for (text, wanted) in [
            ("", "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"),
            ("abc", "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"),
            (
                "abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq",
                "248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1",
            ),
        ] {
            assert_eq!(hex(text.as_bytes()), wanted, "{text}");
        }
        assert_eq!(hex(&vec![b'a'; 1_000_000]), "cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0");
    }

    #[test]
    fn pieces_give_the_same_result() {
        let data: Vec<u8> = (0..300u32).map(|n| (n * 7) as u8).collect();
        for size in [1, 3, 55, 56, 63, 64, 65, 128, 299] {
            let mut hash = Sha256::default();
            data.chunks(size).for_each(|piece| hash.update(piece));
            assert_eq!(hash.finish(), hex(&data), "{size}");
        }
    }
}
