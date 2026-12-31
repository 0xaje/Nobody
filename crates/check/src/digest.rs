//! One digest of all a source holds, taken from the very bytes that are searched, so that a result is tied to them.
//!
//! The source is cut into pieces of 4 MiB. The digest is SHA-256 over the words "nobody-content/1", a zero byte, the
//! size as 8 bytes, the lowest first, and SHA-256 of each piece in order; a piece of only zeros counts as 32 zero bytes.

use crate::scan::{chunks, CHUNK};
use crate::source::Source;
use sha2::{Digest, Sha256};
use std::sync::Mutex;

pub struct Pieces {
    size: u64,
    pieces: Mutex<Vec<Option<[u8; 32]>>>,
}

impl Pieces {
    pub fn new(size: u64) -> Pieces {
        Pieces { size, pieces: Mutex::new(vec![None; size.div_ceil(CHUNK) as usize]) }
    }

    pub fn add(&self, from: u64, bytes: &[u8]) {
        let piece = if bytes.iter().all(|&b| b == 0) { [0; 32] } else { Sha256::digest(bytes).into() };
        self.pieces.lock().unwrap()[(from / CHUNK) as usize] = Some(piece);
    }

    /// None when a piece is missing or any page could not be read.
    pub fn whole(self, failed: u64) -> Option<String> {
        if failed > 0 {
            return None;
        }
        let mut all = Sha256::new();
        all.update(b"nobody-content/1\0");
        all.update(self.size.to_le_bytes());
        for piece in self.pieces.into_inner().unwrap() {
            all.update(piece?);
        }
        Some(all.finalize().iter().map(|b| format!("{b:02x}")).collect())
    }
}

/// The digest alone, without a search.
pub fn of(source: &dyn Source, threads: usize) -> Option<String> {
    let pieces = Pieces::new(source.size());
    let failed = chunks(source, threads, |from, bytes, own| pieces.add(from, &bytes[..own]));
    pieces.whole(failed)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::source::Held;

    #[test]
    fn it_covers_every_byte_and_the_size_and_is_not_given_for_an_unread_page() {
        let size = 2 * CHUNK as usize + 3 * 4096;
        let digest = |change: Option<usize>, size: usize, fails: &[u64]| {
            let mut bytes = vec![0u8; size];
            bytes[CHUNK as usize + 9] = 7;
            if let Some(at) = change {
                bytes[at] ^= 1;
            }
            of(&Held { bytes, fails: fails.to_vec() }, 3)
        };
        let plain = digest(None, size, &[]).unwrap();
        assert_eq!(digest(None, size, &[]).unwrap(), plain);
        for at in [0, CHUNK as usize - 1, CHUNK as usize, size - 1] {
            assert_ne!(digest(Some(at), size, &[]).unwrap(), plain);
        }
        assert_ne!(digest(None, size + 4096, &[]).unwrap(), plain);
        assert_eq!(digest(None, size, &[5]), None);
        // Pieces that change places are another content.
        let (mut one, mut other) = (vec![0u8; size], vec![0u8; size]);
        one[0] = 1;
        other[CHUNK as usize] = 1;
        assert_ne!(of(&Held { bytes: one, fails: vec![] }, 2), of(&Held { bytes: other, fails: vec![] }, 2));
    }
}
