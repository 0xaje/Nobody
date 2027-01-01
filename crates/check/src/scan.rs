//! The search itself: every byte of a source, and every page edge.
//!
//! A value that crosses two pages which are not neighbours leaves its first part at the end of one page and the rest at
//! the start of another, and one of the two parts is at least half of it. So the longer halves are looked for at every
//! edge first. Where none is, no value is split anywhere, whatever the page order. Where one is, its other part is
//! looked for, and the guest's page tables say whether the two pages follow each other.

use crate::digest::Pieces;
use crate::forms::{Needle, Needles};
use crate::module::PAGE;
use crate::source::Source;
use crate::tables;
use aho_corasick::{AhoCorasick, AhoCorasickKind};
use serde::Serialize;
use std::collections::{BTreeMap, HashMap, HashSet};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::Mutex;

pub const CHUNK: u64 = 4 << 20;
/// A longer half under this many bytes also turns up by chance, so alone it is a warning.
const TELLING: usize = 5;

#[derive(Serialize, Clone, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub struct Finding {
    pub value: String,
    pub kind: String,
    pub form: &'static str,
    /// Where it begins, in bytes from the source's start.
    pub at: u64,
    /// For a value across two pages that are not neighbours: where its second part is.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub then: Option<u64>,
}

/// The source in equal parts, for a picture of it: how many pages of each hold anything, and how many findings begin there.
/// Each is a row of numbers with commas between them.
#[derive(Serialize, Default, Debug)]
pub struct Map {
    pub parts: usize,
    pub used: String,
    pub matches: String,
}

const PARTS: u64 = 512;

fn runs(mut pages: Vec<u64>) -> Vec<(u64, u64)> {
    pages.sort_unstable();
    let mut out: Vec<(u64, u64)> = Vec::new();
    for page in pages {
        match out.last_mut() {
            Some((from, many)) if *from + *many == page => *many += 1,
            _ => out.push((page, 1)),
        }
    }
    out
}

fn row(parts: impl Iterator<Item = u64>) -> String {
    parts.map(|n| n.to_string()).collect::<Vec<_>>().join(",")
}

/// The two parts of a value at the edges of pages that nothing shows to follow each other.
#[derive(Serialize, Debug)]
pub struct Split {
    pub value: String,
    pub kind: String,
    pub form: &'static str,
    /// How many bytes of the value end the one page, and how many begin the other.
    pub parts: (usize, usize),
    /// Where those parts begin, in bytes from the source's start. There can be more pages like the second.
    pub places: (u64, u64),
}

#[derive(Serialize, Default, Debug)]
pub struct Told {
    /// Of the bytes that were searched (see digest.rs). Absent when any page could not be read.
    pub digest: Option<String>,
    pub pages: u64,
    pub pages_read: u64,
    pub pages_zero: u64,
    pub pages_failed: u64,
    pub values: usize,
    pub values_too_short: usize,
    pub matches: usize,
    pub matches_by_form: BTreeMap<&'static str, usize>,
    pub map: Map,
    /// Every page on which findings begin, and how many.
    pub pages_matched: Vec<(u64, u32)>,
    /// Of a machine's memory: the runs of pages that hold anything, as the first and how many.
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub pages_used: Vec<(u64, u64)>,
    /// The first findings, by value id and place, never by the value.
    pub findings: Vec<Finding>,
    pub address_spaces: usize,
    pub pages_mapped: u64,
    /// Both parts of a value are at page edges, and nothing shows whether the pages follow each other.
    pub splits_unresolved: usize,
    /// The first of them, by value id and place, never by the value.
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub splits: Vec<Split>,
    /// The same with parts too short to tell from chance.
    pub splits_faint: usize,
}

struct Edges<'a> {
    needles: Vec<(&'a Needle, bool)>,
    /// By length, by hash: the needles whose first (or last) bytes of that length are looked for.
    ends: Vec<(usize, HashMap<u64, Vec<usize>>)>,
    starts: Vec<(usize, HashMap<u64, Vec<usize>>)>,
}

#[derive(Clone, Copy, PartialEq, Eq, Hash, Debug)]
struct Half {
    page: u64,
    needle: usize,
    /// How many of the needle's bytes come before the edge.
    split: usize,
    /// Whether the page holds the first part, at its end.
    first: bool,
    /// How far into its page a second part begins: 0, or after the header of a page of Postgres's log.
    skip: usize,
}

/// Postgres puts a header before each page of its log, and a record goes on after it. Where that is so, how long it is.
/// It may take other pages for such a one: they are then only looked at in one more place.
fn log_header(page: &[u8]) -> usize {
    let goes_on = page[1] & 0xfe == 0xd0 && page[2] & 0xf1 == 1 && page[3] == 0;
    match (goes_on, page[2] & 2) {
        (false, _) => 0,
        (true, 0) => 24,
        (true, _) => 40,
    }
}

const EMPTY: u64 = 0xcbf2_9ce4_8422_2325;

fn more(hash: u64, byte: u8) -> u64 {
    (hash ^ u64::from(byte)).wrapping_mul(0x0000_0100_0000_01b3)
}

/// A part's hash, taken from the page's edge inwards, so that the hashes of all lengths come from one pass.
fn hash(part: &[u8], at_the_end: bool) -> u64 {
    if at_the_end {
        part.iter().rev().fold(EMPTY, |h, &b| more(h, b))
    } else {
        part.iter().fold(EMPTY, |h, &b| more(h, b))
    }
}

impl<'a> Edges<'a> {
    /// `wanted` says which parts to look for, as (needle, split, whether the first part).
    fn new(needles: &'a Needles, wanted: impl Iterator<Item = (usize, usize, bool)>) -> Edges<'a> {
        let list: Vec<_> =
            needles.exact.iter().map(|n| (n, false)).chain(needles.folded.iter().map(|n| (n, true))).collect();
        let mut ends: BTreeMap<usize, HashMap<u64, Vec<usize>>> = BTreeMap::new();
        let mut starts = ends.clone();
        for (needle, split, first) in wanted {
            let bytes = &list[needle].0.bytes;
            let (into, part) =
                if first { (&mut ends, &bytes[..split]) } else { (&mut starts, &bytes[split..]) };
            into.entry(part.len()).or_default().entry(hash(part, first)).or_default().push(needle);
        }
        Edges { needles: list, ends: ends.into_iter().collect(), starts: starts.into_iter().collect() }
    }

    fn longer_halves(needles: &Needles) -> Vec<(usize, usize, bool)> {
        let mut out = Vec::new();
        for (index, needle) in needles.exact.iter().chain(&needles.folded).enumerate() {
            let length = needle.bytes.len();
            out.extend((1..length).map(|split| (index, split, split * 2 >= length)));
        }
        out
    }

    fn look(&self, number: u64, page: &[u8], lower: &[u8], out: &mut Vec<Half>) {
        let header = log_header(page);
        let sides = [(true, 0, &self.ends), (false, 0, &self.starts), (false, header, &self.starts)];
        for (first, skip, table) in &sides[..if header == 0 { 2 } else { 3 }] {
            let (first, skip) = (*first, *skip);
            for (bytes, folds) in [(&page[skip..], false), (&lower[skip..], true)] {
                let size = bytes.len();
                let (mut hash, mut hashed) = (EMPTY, 0);
                // The table is in order of length.
                for (length, parts) in table.iter().take_while(|(length, _)| *length <= size) {
                    while hashed < *length {
                        hash = more(hash, if first { bytes[size - 1 - hashed] } else { bytes[hashed] });
                        hashed += 1;
                    }
                    let seen = if first { &bytes[size - length..] } else { &bytes[..*length] };
                    for &needle in parts.get(&hash).into_iter().flatten() {
                        let (one, its) = self.needles[needle];
                        let split = if first { *length } else { one.bytes.len() - length };
                        let part = if first { &one.bytes[..split] } else { &one.bytes[split..] };
                        if its == folds && part == seen {
                            out.push(Half { page: number, needle, split, first, skip });
                        }
                    }
                }
            }
        }
    }
}

fn automaton(needles: &[Needle], folds: bool) -> Result<Option<AhoCorasick>, String> {
    if needles.is_empty() {
        return Ok(None);
    }
    AhoCorasick::builder()
        .ascii_case_insensitive(folds)
        .kind(Some(AhoCorasickKind::ContiguousNFA))
        .build(needles.iter().map(|n| &n.bytes))
        .map(Some)
        .map_err(|e| format!("building the search: {e}"))
}

/// Calls `each` with every chunk of the source, on `threads` threads: where it begins, its bytes, and how many of them
/// are its own; one more page is read after them where there is one, for values that cross into it. Returns the pages
/// that could not be read.
pub fn chunks(source: &dyn Source, threads: usize, each: impl Fn(u64, &[u8], usize) + Sync) -> u64 {
    let next = AtomicU64::new(0);
    let failed = AtomicU64::new(0);
    std::thread::scope(|scope| {
        for _ in 0..threads {
            scope.spawn(|| {
                let mut buffer = vec![0u8; CHUNK as usize + PAGE];
                loop {
                    let from = next.fetch_add(CHUNK, Ordering::Relaxed);
                    if from >= source.size() {
                        return;
                    }
                    let own = CHUNK.min(source.size() - from) as usize;
                    let all = (own as u64 + PAGE as u64).min(source.size() - from) as usize;
                    if source.read(from, &mut buffer[..all]).is_err() {
                        // Page by page, to lose only those that fail. Joining is lost at a failed page, and any
                        // failed page already makes the result inconclusive.
                        for at in (0..all).step_by(PAGE) {
                            let page = &mut buffer[at..at + PAGE];
                            if source.read(from + at as u64, page).is_err() {
                                page.fill(0);
                                failed.fetch_add(u64::from(at < own), Ordering::Relaxed);
                            }
                        }
                    }
                    each(from, &buffer[..all], own);
                }
            });
        }
    });
    failed.into_inner()
}

/// Where anything can be: every stretch of pages that are not all zeros, with as much on both sides as one value is long,
/// as the UTF-16 forms begin or end in a zero byte. Stretches that then touch are one, so that nothing is seen twice.
fn spans(bytes: &[u8], longest: usize) -> Vec<std::ops::Range<usize>> {
    let mut out: Vec<std::ops::Range<usize>> = Vec::new();
    for (number, page) in bytes.chunks(PAGE).enumerate() {
        if page.iter().all(|&b| b == 0) {
            continue;
        }
        let from = (number * PAGE).saturating_sub(longest);
        let to = (number * PAGE + page.len() + longest).min(bytes.len());
        match out.last_mut() {
            Some(last) if last.end >= from => last.end = to,
            _ => out.push(from..to),
        }
    }
    out
}

/// One bit for each page, the lowest first: set where the page holds anything, or could not be read.
pub fn occupied(source: &dyn Source) -> Vec<u8> {
    let pages = (source.size() / PAGE as u64) as usize;
    let mut bits = vec![0u8; pages.div_ceil(8)];
    let mut buffer = vec![0u8; 1024 * PAGE];
    for first in (0..pages).step_by(1024) {
        let bytes = &mut buffer[..(pages - first).min(1024) * PAGE];
        let read = source.read((first * PAGE) as u64, bytes).is_ok();
        for (number, page) in bytes.chunks(PAGE).enumerate() {
            if !read || page.iter().any(|&b| b != 0) {
                bits[(first + number) / 8] |= 1 << ((first + number) % 8);
            }
        }
    }
    bits
}

pub struct Asked {
    pub threads: usize,
    /// Whether the source is a machine's memory, whose page tables say which pages follow each other.
    pub memory: bool,
    pub most_findings: usize,
}

pub fn run(source: &dyn Source, needles: &Needles, asked: &Asked) -> Result<Told, String> {
    let page_size = PAGE as u64;
    if source.size() == 0 || source.size() % page_size != 0 {
        return Err("the source is empty or not whole pages, so nothing would be checked".into());
    }
    if needles.longest() > PAGE {
        return Err("a listed value is longer than a page in one of its forms, which this check does not do".into());
    }
    let searches = [(automaton(&needles.exact, false)?, &needles.exact), (automaton(&needles.folded, true)?, &needles.folded)];
    let edges = Edges::new(needles, Edges::longer_halves(needles).into_iter());
    let zero = AtomicU64::new(0);
    let parts = PARTS.min(source.size() / page_size);
    let part = |at: u64| (u128::from(at) * u128::from(parts) / u128::from(source.size())) as usize;
    let used: Vec<AtomicU64> = (0..parts).map(|_| AtomicU64::new(0)).collect();
    let filled = Mutex::new(Vec::new());
    let found = Mutex::new(Vec::new());
    let halves = Mutex::new(Vec::new());
    let candidates = Mutex::new(Vec::new());
    let finding = |needle: &Needle, at: u64, then: Option<u64>| {
        let value = &needles.values[needle.value];
        Finding { value: value.id.clone(), kind: value.kind.clone(), form: needle.form, at, then }
    };

    let pieces = Pieces::new(source.size());
    let failed = chunks(source, asked.threads, |from, bytes, own| {
        pieces.add(from, &bytes[..own]);
        let (mut here, mut parts, mut tops, mut full) = (Vec::new(), Vec::new(), Vec::new(), Vec::new());
        for span in spans(bytes, needles.longest()) {
            for (search, list) in &searches {
                let Some(search) = search else { continue };
                for hit in search.find_overlapping_iter(&bytes[span.clone()]) {
                    let at = span.start + hit.start();
                    if at < own {
                        here.push(finding(&list[hit.pattern().as_usize()], from + at as u64, None));
                    }
                }
            }
        }
        for at in (0..own).step_by(PAGE) {
            let page = &bytes[at..at + PAGE];
            if page.iter().all(|&b| b == 0) {
                zero.fetch_add(1, Ordering::Relaxed);
                continue;
            }
            used[part(from + at as u64)].fetch_add(1, Ordering::Relaxed);
            let number = (from + at as u64) / page_size;
            edges.look(number, page, &page.to_ascii_lowercase(), &mut parts);
            if asked.memory {
                full.push(number);
                tops.extend(tables::kernel_half(page, source.size()).map(|half| (number, half)));
            }
        }
        filled.lock().unwrap().extend(full);
        found.lock().unwrap().extend(here);
        halves.lock().unwrap().extend(parts);
        candidates.lock().unwrap().extend(tops);
    });
    let mut found = found.into_inner().unwrap();
    let halves: Vec<Half> = halves.into_inner().unwrap();

    let mut told = Told {
        digest: pieces.whole(failed),
        pages: source.size() / page_size,
        pages_failed: failed,
        pages_zero: zero.into_inner() - failed.min(source.size() / page_size),
        values: needles.values.len(),
        values_too_short: needles.too_short,
        ..Default::default()
    };
    told.pages_read = told.pages - failed;

    // The other parts of the halves found, wherever they are.
    let wanted: HashSet<(usize, usize, bool)> = halves.iter().map(|h| (h.needle, h.split, !h.first)).collect();
    let others = Mutex::new(HashMap::<(usize, usize, bool), Vec<(u64, usize)>>::new());
    if !wanted.is_empty() {
        let edges = Edges::new(needles, wanted.iter().copied());
        let again = chunks(source, asked.threads, |from, bytes, own| {
            let mut parts = Vec::new();
            for at in (0..own).step_by(PAGE) {
                let page = &bytes[at..at + PAGE];
                edges.look((from + at as u64) / page_size, page, &page.to_ascii_lowercase(), &mut parts);
            }
            let mut others = others.lock().unwrap();
            for part in parts {
                others.entry((part.needle, part.split, part.first)).or_default().push((part.page, part.skip));
            }
        });
        told.pages_failed = told.pages_failed.max(again);
        told.pages_read = told.pages - told.pages_failed;
    }
    let others = others.into_inner().unwrap();

    let tops = tables::tops(&candidates.into_inner().unwrap());
    let touched: HashSet<u64> = halves.iter().map(|h| h.page).collect();
    let walked = if asked.memory && !tops.is_empty() {
        tables::walk(source, &tops, &touched).map_err(|e| format!("walking the page tables: {e}"))?
    } else {
        tables::Walked::default()
    };
    told.address_spaces = walked.spaces;
    told.pages_mapped = walked.mapped;

    for half in &halves {
        let (needle, _) = edges.needles[half.needle];
        let Some(pages) = others.get(&(half.needle, half.split, !half.first)) else { continue };
        let (mut joined, mut apart) = (false, false);
        for &(page, skip) in pages {
            let (before, after) = if half.first { (half.page, page) } else { (page, half.page) };
            let skip = half.skip.max(skip) as u64;
            if before + 1 == after && skip == 0 {
                // Neighbours: the straight search has counted it.
                joined = true;
            } else if before + 1 == after || walked.joined.contains(&(before, after)) {
                joined = true;
                found.push(finding(needle, (before + 1) * page_size - half.split as u64, Some(after * page_size + skip)));
            } else {
                apart = true;
            }
        }
        if apart && !joined {
            let longer = half.split.max(needle.bytes.len() - half.split);
            if longer < TELLING {
                told.splits_faint += 1;
                continue;
            }
            told.splits_unresolved += 1;
            if told.splits.len() < 20 {
                let whole = finding(needle, 0, None);
                let (page, skip) = pages[0];
                let (before, after) = if half.first { (half.page, page) } else { (page, half.page) };
                told.splits.push(Split {
                    value: whole.value,
                    kind: whole.kind,
                    form: whole.form,
                    parts: (half.split, needle.bytes.len() - half.split),
                    places: ((before + 1) * page_size - half.split as u64, after * page_size + half.skip.max(skip) as u64),
                });
            }
        }
    }

    found.sort();
    found.dedup();
    told.matches = found.len();
    let mut places = vec![0u64; parts as usize];
    let mut on = BTreeMap::<u64, u32>::new();
    for one in &found {
        places[part(one.at)] += 1;
        // They are in the order of values, not of places.
        *on.entry(one.at / page_size).or_default() += 1;
        *told.matches_by_form.entry(one.form).or_default() += 1;
    }
    told.pages_matched = on.into_iter().collect();
    told.pages_used = runs(filled.into_inner().unwrap());
    told.map = Map {
        parts: parts as usize,
        used: row(used.into_iter().map(AtomicU64::into_inner)),
        matches: row(places.into_iter()),
    };
    found.truncate(asked.most_findings);
    told.findings = found;
    Ok(told)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::forms::Value;
    use crate::source::Held;

    const EMAIL: &[u8] = b"amara.nwosu@example.test";

    fn needles() -> Needles {
        Needles::new(vec![Value { id: "v1".into(), kind: "email".into(), bytes: EMAIL.to_vec() }])
    }

    fn held(pages: usize) -> Held {
        Held { bytes: vec![0; pages * PAGE], fails: vec![] }
    }

    fn told(source: &Held, memory: bool) -> Told {
        run(source, &needles(), &Asked { threads: 2, memory, most_findings: 10 }).unwrap()
    }

    #[test]
    fn the_map_says_where_things_are() {
        let mut source = held(2048);
        put(&mut source, 2047 * PAGE + 9, EMAIL);
        put(&mut source, 5, EMAIL);
        put(&mut source, PAGE, b"something else");
        let pages = told(&source, true);
        assert_eq!((pages.pages_matched, pages.pages_used), (vec![(0, 1), (2047, 1)], vec![(0, 2), (2047, 1)]));
        let map = told(&source, false).map;
        let read = |row: &str| row.split(',').map(|n| n.parse::<u64>().unwrap()).collect::<Vec<_>>();
        let (used, matches) = (read(&map.used), read(&map.matches));
        assert_eq!((map.parts, used.len(), matches.len()), (512, 512, 512));
        assert_eq!((used[0], used[511], used.iter().sum::<u64>()), (2, 1, 3));
        assert_eq!((matches[0], matches[511], matches.iter().sum::<u64>()), (1, 1, 2));
    }

    fn put(source: &mut Held, at: usize, bytes: &[u8]) {
        source.bytes[at..at + bytes.len()].copy_from_slice(bytes);
    }

    #[test]
    fn a_clean_source_has_none_and_every_page_is_accounted_for() {
        let told = told(&held(9), false);
        assert_eq!((told.matches, told.pages, told.pages_read, told.pages_zero), (0, 9, 9, 9));
    }

    #[test]
    fn a_value_is_found_once_in_any_letter_case_and_across_chunks() {
        for at in [5, PAGE - 3, CHUNK as usize - 7, CHUNK as usize + PAGE - 1] {
            let mut source = held(1030);
            put(&mut source, at, b"Amara.NWOSU@example.test");
            let told = told(&source, false);
            assert_eq!((told.matches, told.findings[0].at), (1, at as u64), "at {at}");
        }
    }

    #[test]
    fn a_wide_value_at_the_edge_of_empty_pages_is_found() {
        for big in [false, true] {
            let wide: Vec<u8> = EMAIL.iter().flat_map(|&b| if big { [0, b] } else { [b, 0] }).collect();
            for at in [3 * PAGE - 1, 3 * PAGE, 4 * PAGE - wide.len(), 4 * PAGE - wide.len() + 1] {
                let mut source = held(9);
                put(&mut source, at, &wide);
                // Among zeros the same bytes also read as the other UTF-16 form, one byte along.
                let form = if big { "utf-16be" } else { "utf-16le" };
                let found = told(&source, false).findings;
                let right = found.iter().filter(|f| f.form == form && f.at == at as u64).count();
                assert_eq!(right, 1, "{form} at {at}: {found:?}");
            }
        }
    }

    #[test]
    fn the_map_of_pages_that_hold_anything_is_exact() {
        let mut source = held(11);
        put(&mut source, 0, b"x");
        put(&mut source, 9 * PAGE - 1, b"xy");
        assert_eq!(occupied(&source), [0b0000_0001, 0b0000_0011]);
    }

    #[test]
    fn a_value_that_a_log_page_header_cuts_in_two_is_found() {
        for (flags, header) in [(5u8, 24), (3, 40)] {
            // The second is at the end of one chunk and the start of the next.
            for page in [1, CHUNK as usize / PAGE] {
                for split in 1..EMAIL.len() {
                    let mut source = held(page + 2);
                    put(&mut source, page * PAGE - split, &EMAIL[..split]);
                    put(&mut source, page * PAGE, &[0x16, 0xd1, flags, 0, 1, 0, 0, 0]);
                    put(&mut source, page * PAGE + header, &EMAIL[split..]);
                    let told = told(&source, false);
                    assert_eq!((told.matches, told.splits_unresolved), (1, 0), "page {page}, split {split}, header {header}");
                }
            }
        }
    }

    #[test]
    fn a_split_nothing_explains_is_unresolved() {
        for split in 1..EMAIL.len() {
            let mut source = held(8);
            put(&mut source, 3 * PAGE - split, &EMAIL[..split]);
            put(&mut source, 6 * PAGE, &EMAIL[split..]);
            let told = told(&source, false);
            assert_eq!((told.matches, told.splits_unresolved), (0, 1), "split {split}");
            assert_eq!(told.splits[0].parts, (split, EMAIL.len() - split));
        }
    }

    #[test]
    fn one_half_alone_is_no_value() {
        let mut source = held(8);
        put(&mut source, 3 * PAGE - 12, &EMAIL[..12]);
        assert_eq!(told(&source, false).splits_unresolved, 0);
    }

    /// Pages 2 and 6 follow each other in one address space: tables in pages 10 to 13, the kernel's in 14.
    #[test]
    fn a_split_is_found_through_the_page_tables() {
        let mut source = held(16);
        let entry = |page: u64| (page * PAGE as u64 | 1).to_le_bytes();
        for (table, index, to) in [(10, 0, 11), (11, 0, 12), (12, 0, 13), (13, 7, 2), (13, 8, 6)] {
            put(&mut source, table * PAGE + index * 8, &entry(to));
        }
        for index in [300, 400, 511] {
            put(&mut source, 10 * PAGE + index * 8, &entry(14));
        }
        put(&mut source, 3 * PAGE - 12, &EMAIL[..12]);
        put(&mut source, 6 * PAGE, &EMAIL[12..]);
        let told = told(&source, true);
        assert_eq!((told.matches, told.splits_unresolved, told.address_spaces), (1, 0, 1));
        assert_eq!(told.findings[0].then, Some(6 * PAGE as u64));
    }

    #[test]
    fn a_page_that_fails_is_counted_and_the_rest_is_still_searched() {
        let mut source = held(8);
        source.fails = vec![3];
        put(&mut source, 5 * PAGE, EMAIL);
        let told = told(&source, false);
        assert_eq!((told.pages_failed, told.pages_read, told.matches), (1, 7, 1));
    }
}
