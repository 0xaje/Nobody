//! Finds listed values in bytes and puts the invented ones in their place, never changing a length.
//!
//! This search is the cleaner's own. The checker has another one, so that one mistake cannot hide in both.

use std::collections::HashMap;

/// Shorter forms also occur in ordinary code and are left to the database's own commands.
pub const SHORTEST: usize = 6;

pub struct Pair {
    pub from: Vec<u8>,
    pub to: Vec<u8>,
}

pub struct Swaps {
    /// Longest first within one key, so that a longer value wins over one it begins with.
    by_start: HashMap<[u8; 4], Vec<(Vec<u8>, Vec<u8>)>>,
    /// One bit for each hash of the first four bytes of a form: nearly every place is passed over here.
    starts: Vec<u64>,
    pub longest: usize,
    /// Encoded forms that cannot be replaced, as the new one has another length.
    pub forms_left: usize,
}

/// Every page of Postgres's log begins at a multiple of this, in its files and in its shared memory.
const LOG_PAGE: usize = 4096;

/// How long the header is, if these bytes begin a log page that goes on with a record from the page before
/// (postgres/src/include/access/xlog_internal.h).
fn log_header(page: &[u8]) -> Option<usize> {
    const GOES_ON: u16 = 1;
    const LONG: u16 = 2;
    let head = page.get(..40)?;
    let (magic, flags) = (u16::from_le_bytes([head[0], head[1]]), u16::from_le_bytes([head[2], head[3]]));
    let address = u64::from_le_bytes(head[8..16].try_into().ok()?);
    let is = matches!(magic >> 8, 0xd0 | 0xd1) && flags < 16 && flags & GOES_ON != 0 && address % LOG_PAGE as u64 == 0;
    is.then_some(if flags & LONG != 0 { 40 } else { 24 })
}

fn bit(key: [u8; 4]) -> usize {
    (u32::from_le_bytes(key).wrapping_mul(0x9e37_79b1) >> 11) as usize
}

impl Swaps {
    pub fn new(pairs: &[Pair]) -> Result<Swaps, String> {
        let mut made = Swaps { by_start: HashMap::new(), starts: vec![0; 1 << 15], longest: 0, forms_left: 0 };
        for (number, pair) in pairs.iter().enumerate() {
            if pair.from.contains(&0) || pair.to.contains(&0) {
                return Err(format!("pair {} holds a zero byte", number + 1));
            }
            if pair.from.len() != pair.to.len() {
                return Err(format!("pair {} changes the length", number + 1));
            }
            let (from, to) = (forms(&pair.from), forms(&pair.to));
            for (from, to) in from.into_iter().zip(to) {
                if from.len() < SHORTEST {
                    continue;
                }
                // Percent-encoding makes three bytes of a "/", so a new hash can be longer than the old one in that form
                // alone. The form is left as it is and counted; where it does occur, the outside check finds it.
                if from.len() != to.len() {
                    made.forms_left += 1;
                    continue;
                }
                made.longest = made.longest.max(from.len());
                let key = [from[0], from[1], from[2], from[3]];
                made.starts[bit(key) / 64] |= 1 << (bit(key) % 64);
                let list = made.by_start.entry(key).or_default();
                if !list.iter().any(|(seen, _)| *seen == from) {
                    list.push((from, to));
                }
            }
        }
        for list in made.by_start.values_mut() {
            list.sort_by_key(|(from, _)| std::cmp::Reverse(from.len()));
        }
        Ok(made)
    }

    /// Changes `bytes`, which begin at a page, in place, and calls `changed` with each place and its new bytes. Returns
    /// how many values there were.
    pub fn apply(&self, bytes: &mut [u8], mut changed: impl FnMut(usize, &[u8])) -> usize {
        self.across_log_pages(bytes, &mut changed) + self.straight(bytes, &mut changed)
    }

    /// Postgres writes a header at the start of every page of its log, also in the middle of a record, and so in the
    /// middle of a value. Joins what is on both sides of each such header, and changes both parts.
    fn across_log_pages(&self, bytes: &mut [u8], changed: &mut impl FnMut(usize, &[u8])) -> usize {
        let (mut count, most) = (0, self.longest.saturating_sub(1));
        for page in (LOG_PAGE..bytes.len()).step_by(LOG_PAGE) {
            let Some(header) = log_header(&bytes[page..]) else { continue };
            let (begin, rest) = (page.saturating_sub(most), page + header);
            let mut joined = [&bytes[begin..page], &bytes[rest..bytes.len().min(rest + most)]].concat();
            let cut = page - begin;
            let mut found = Vec::new();
            self.straight(&mut joined, &mut |at, to: &[u8]| {
                if at < cut && at + to.len() > cut {
                    found.push((at, to.to_vec()));
                }
            });
            zero(&mut joined);
            for (at, to) in found {
                let (first, second) = to.split_at(cut - at);
                for (place, part) in [(begin + at, first), (rest, second)] {
                    bytes[place..place + part.len()].copy_from_slice(part);
                    changed(place, part);
                }
                count += 1;
            }
        }
        count
    }

    fn straight(&self, bytes: &mut [u8], changed: &mut impl FnMut(usize, &[u8])) -> usize {
        let (mut at, mut count) = (0, 0);
        while at + SHORTEST <= bytes.len() {
            let key = [bytes[at], bytes[at + 1], bytes[at + 2], bytes[at + 3]];
            // No form has two zero bytes in a row, so none begins before the last of these.
            if key == [0; 4] {
                at += 3;
                continue;
            }
            if self.starts[bit(key) / 64] >> (bit(key) % 64) & 1 == 0 {
                at += 1;
                continue;
            }
            let hit = self.by_start.get(&key).and_then(|list| list.iter().find(|(from, _)| bytes[at..].starts_with(from)));
            if let Some((from, to)) = hit {
                bytes[at..at + from.len()].copy_from_slice(to);
                changed(at, to);
                count += 1;
                at += from.len();
            } else {
                at += 1;
            }
        }
        count
    }

    pub fn wipe(&mut self) {
        for (from, to) in self.by_start.values_mut().flatten() {
            zero(from);
            zero(to);
        }
        self.by_start.clear();
    }
}

/// Writes zeros the compiler may not leave out.
pub fn zero(bytes: &mut [u8]) {
    for byte in bytes {
        // SAFETY: `byte` is a valid, exclusive reference.
        unsafe { std::ptr::write_volatile(byte, 0) };
    }
}

const TABLE: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

/// The forms of a value, always in the same order, so that those of two values pair up.
/// What the kernel module replaces: every form of every pair, longest first, each as its length, the real bytes and the
/// new ones, all but the lengths inverted, with a zero after the last. A form longer than a length can say is left out:
/// where it does occur, the outside check finds it.
pub fn for_module(pairs: &[Pair]) -> Result<Vec<u8>, String> {
    let mut all: Vec<(Vec<u8>, Vec<u8>)> = Vec::new();
    let mut seen = std::collections::HashSet::new();
    for pair in pairs {
        if pair.from.is_empty() || pair.from.len() > 255 || pair.from.len() != pair.to.len() {
            return Err("a value is empty, longer than 255 bytes, or not as long as its replacement".into());
        }
        // The value itself first: a short one has to be there too.
        let from = std::iter::once(pair.from.clone()).chain(forms(&pair.from));
        let to = std::iter::once(pair.to.clone()).chain(forms(&pair.to));
        for (number, (from, to)) in from.zip(to).enumerate() {
            let fits = number == 0 || (SHORTEST..=255).contains(&from.len()) && from.len() == to.len();
            if fits && from != to && seen.insert(from.clone()) {
                all.push((from, to));
            }
        }
    }
    all.sort_by_key(|(from, _)| std::cmp::Reverse(from.len()));
    // As large as it will be: a list that grows leaves pieces of itself behind.
    let size = all.iter().map(|(from, _)| 1 + 2 * from.len()).sum::<usize>() + 1;
    let mut out = Vec::with_capacity(size);
    for (from, to) in &mut all {
        out.push(from.len() as u8);
        out.extend(from.iter().chain(to.iter()).map(|b| !b));
        zero(from);
        zero(to);
    }
    out.push(0);
    for mut from in seen {
        zero(&mut from);
    }
    Ok(out)
}

fn forms(value: &[u8]) -> Vec<Vec<u8>> {
    let mut out = Vec::new();
    for text in [value.to_vec(), value.to_ascii_lowercase(), value.to_ascii_uppercase()] {
        out.push(text.iter().flat_map(|&b| [b, 0]).collect());
        out.push(text.iter().flat_map(|&b| [0, b]).collect());
        out.push(text.iter().flat_map(|b| format!("{b:02x}").into_bytes()).collect());
        out.push(text.iter().flat_map(|b| format!("{b:02X}").into_bytes()).collect());
        out.push(text.iter().flat_map(|&b| percent(b)).collect());
        out.extend((0..3).map(|shift| base64(&text, shift)));
        out.push(text);
    }
    out
}

fn percent(byte: u8) -> Vec<u8> {
    if byte.is_ascii_alphanumeric() || b"-_.~".contains(&byte) {
        vec![byte]
    } else {
        format!("%{byte:02X}").into_bytes()
    }
}

/// The base64 characters that hold bits of the value alone, when `shift` other bytes come before it in its group.
fn base64(value: &[u8], shift: usize) -> Vec<u8> {
    let bit = |at: usize| value[at / 8] >> (7 - at % 8) & 1;
    let skip = (6 - shift * 8 % 6) % 6;
    let whole = (value.len() * 8).saturating_sub(skip) / 6;
    (0..whole)
        .map(|c| TABLE[usize::from((0..6).fold(0u8, |acc, b| acc << 1 | bit(skip + c * 6 + b)))])
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn swaps() -> Swaps {
        Swaps::new(&[Pair { from: b"amara.eze@example.test".to_vec(), to: b"bqkfw.pzt@example.test".to_vec() }]).unwrap()
    }

    #[test]
    fn a_value_is_replaced_and_its_neighbours_are_not() {
        let mut bytes = b"<<amara.eze@example.test>> AMARA.EZE@EXAMPLE.TEST".to_vec();
        assert_eq!(swaps().apply(&mut bytes, |_, _| {}), 2);
        assert_eq!(bytes, b"<<bqkfw.pzt@example.test>> BQKFW.PZT@EXAMPLE.TEST");
    }

    #[test]
    fn a_value_that_a_log_page_header_cuts_in_two_is_replaced() {
        let (from, to) = (b"amara.eze@example.test", b"bqkfw.pzt@example.test");
        for (flags, header) in [(5u8, 24), (3, 40)] {
            for cut in 1..from.len() {
                let laid = |text: &[u8]| {
                    let mut bytes = vec![b'.'; 2 * LOG_PAGE];
                    bytes[LOG_PAGE - cut..LOG_PAGE].copy_from_slice(&text[..cut]);
                    let head = [&[0x16, 0xd1, flags, 0, 1, 0, 0, 0][..], &0x32a_2000u64.to_le_bytes(), &[7; 24]].concat();
                    bytes[LOG_PAGE..LOG_PAGE + header].copy_from_slice(&head[..header]);
                    bytes[LOG_PAGE + header..LOG_PAGE + header + text.len() - cut].copy_from_slice(&text[cut..]);
                    bytes
                };
                let mut bytes = laid(from);
                let mut written = bytes.clone();
                let count = swaps().apply(&mut bytes, |at, part| written[at..at + part.len()].copy_from_slice(part));
                assert_eq!(count, 1, "cut {cut}, header {header}");
                assert!(bytes == laid(to) && written == laid(to), "cut {cut}, header {header}");
            }
        }
    }

    #[test]
    fn the_base64_forms_are_those_of_the_encoded_text() {
        // "amara.eze@example.test" after no, one and two other bytes, as `base64` prints them.
        let text = [
            &b"YW1hcmEuZXplQGV4YW1wbGUudGVzdA"[..],
            b"eGFtYXJhLmV6ZUBleGFtcGxlLnRlc3Q",
            b"eHhhbWFyYS5lemVAZXhhbXBsZS50ZXN0",
        ];
        for whole in text {
            let mut bytes = whole.to_vec();
            assert_eq!(swaps().apply(&mut bytes, |_, _| {}), 1, "{}", String::from_utf8_lossy(whole));
            assert_eq!(bytes.len(), whole.len());
        }
    }

    #[test]
    fn forms_with_zero_bytes_are_found_among_zeros() {
        for before in 0..9 {
            for big in [false, true] {
                let wide = |t: &[u8]| t.iter().flat_map(|&b| if big { [0, b] } else { [b, 0] }).collect::<Vec<u8>>();
                let around = |t: &[u8]| [vec![0; before], wide(t), vec![0; 9]].concat();
                let mut bytes = around(b"amara.eze@example.test");
                assert_eq!(swaps().apply(&mut bytes, |_, _| {}), 1, "{before} {big}");
                assert_eq!(bytes, around(b"bqkfw.pzt@example.test"));
            }
        }
    }

    #[test]
    fn a_form_of_another_length_is_left_and_counted_and_the_others_are_replaced() {
        let swaps = Swaps::new(&[Pair { from: b"$2a$ab/cd.ef".to_vec(), to: b"$2a$abcd/.//".to_vec() }]).unwrap();
        assert!(swaps.forms_left > 0);
        let mut bytes = b"x$2a$ab/cd.efx %242a%24ab%2Fcd.ef".to_vec();
        assert_eq!(swaps.apply(&mut bytes, |_, _| {}), 1);
        assert_eq!(bytes, b"x$2a$abcd/.//x %242a%24ab%2Fcd.ef");
    }

    #[test]
    fn the_module_is_given_the_encoded_forms_too() {
        let pair = Pair { from: b"9f2c41d07be3".to_vec(), to: b"17aa0c5e88d2".to_vec() };
        let list = for_module(&[pair]).unwrap();
        assert_eq!(list.len(), list.capacity());
        let (mut at, mut entries) = (0, Vec::new());
        while list[at] != 0 {
            let length = usize::from(list[at]);
            let plain: Vec<u8> = list[at + 1..at + 1 + 2 * length].iter().map(|b| !b).collect();
            entries.push((plain[..length].to_vec(), plain[length..].to_vec()));
            at += 1 + 2 * length;
        }
        assert_eq!(at + 1, list.len());
        assert!(entries.windows(2).all(|two| two[0].0.len() >= two[1].0.len()));
        // As curl sends "shop:9f2c41d07be3": five bytes come before the value.
        let header = base64(b"shop:9f2c41d07be3", 0);
        let new = base64(b"shop:17aa0c5e88d2", 0);
        let within = |(from, to): &&(Vec<u8>, Vec<u8>)| {
            header.windows(from.len()).position(|w| w == &from[..]).is_some_and(|at| new[at..].starts_with(to))
        };
        assert_eq!(entries.iter().filter(within).count(), 1);
        assert!(entries.contains(&(b"9f2c41d07be3".to_vec(), b"17aa0c5e88d2".to_vec())));
    }

    #[test]
    fn a_pair_that_changes_the_length_is_refused_without_its_text() {
        let said = Swaps::new(&[Pair { from: b"amara@example.test".to_vec(), to: b"b".to_vec() }]).err().unwrap();
        assert!(!said.contains("amara"));
    }
}
