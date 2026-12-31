//! Whether two disks hold the same, byte for byte. What cannot be read is never taken for the same.

use crate::source::Source;
use serde::Serialize;

const CHUNK: u64 = 1 << 20;

#[derive(Serialize, Debug, PartialEq)]
pub struct Told {
    pub result: &'static str,
    pub bytes: u64,
    pub bytes_compared: u64,
    /// Where they first differ or one of them could not be read, to the megabyte.
    pub first: Option<u64>,
}

impl Told {
    pub fn code(&self) -> u8 {
        match self.result {
            "same" => 0,
            "different" => 1,
            _ => 3,
        }
    }
}

pub fn compare(one: &dyn Source, other: &dyn Source) -> Told {
    let bytes = one.size();
    let mut told = Told { result: "different", bytes, bytes_compared: 0, first: None };
    if bytes != other.size() {
        return told;
    }
    let (mut left, mut right) = (vec![0u8; CHUNK as usize], vec![0u8; CHUNK as usize]);
    while told.bytes_compared < bytes {
        let at = told.bytes_compared;
        let size = CHUNK.min(bytes - at) as usize;
        if one.read(at, &mut left[..size]).is_err() || other.read(at, &mut right[..size]).is_err() {
            return Told { result: "inconclusive", first: Some(at), ..told };
        }
        if left[..size] != right[..size] {
            return Told { first: Some(at), ..told };
        }
        told.bytes_compared += size as u64;
    }
    // Two empty disks prove nothing.
    told.result = if bytes > 0 { "same" } else { "inconclusive" };
    told
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::source::Held;

    fn held(change: Option<usize>, fails: &[u64]) -> Held {
        let mut bytes = vec![3u8; 3 << 20];
        if let Some(at) = change {
            bytes[at] = 4;
        }
        Held { bytes, fails: fails.to_vec() }
    }

    #[test]
    fn one_changed_byte_or_one_unread_page_is_not_the_same() {
        assert_eq!(compare(&held(None, &[]), &held(None, &[])).code(), 0);
        for at in [0, (1 << 20) + 5, (3 << 20) - 1] {
            assert_eq!(compare(&held(None, &[]), &held(Some(at), &[])).code(), 1);
        }
        assert_eq!(compare(&held(None, &[]), &held(None, &[700])).code(), 3);
        assert_eq!(compare(&held(None, &[700]), &held(None, &[])).code(), 3);
        let short = Held { bytes: vec![3u8; 2 << 20], fails: vec![] };
        assert_eq!(compare(&held(None, &[]), &short).code(), 1);
        let none = || Held { bytes: vec![], fails: vec![] };
        assert_eq!(compare(&none(), &none()).code(), 3);
    }
}
