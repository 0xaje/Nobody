//! The guest's address spaces, rebuilt from outside from its page tables alone.
//!
//! Nothing the guest says is used: no symbol, no process list, no agent. On x86-64 every process's top table shares its
//! kernel half with every other's, so the top tables are found as the largest group of pages that look like one and
//! have the same kernel half.

use crate::module::PAGE;
use crate::source::Source;
use std::collections::{HashMap, HashSet};
use std::io;

const PRESENT: u64 = 1;
const LARGE: u64 = 1 << 7;
/// Accessed and dirty: the processor sets these at any time.
const MOVING: u64 = 0x60;
const ADDRESS: u64 = 0x000f_ffff_ffff_f000;

type Table = [u64; 512];

fn table(bytes: &[u8]) -> Table {
    let mut out = [0; 512];
    for (entry, eight) in out.iter_mut().zip(bytes.chunks_exact(8)) {
        *entry = u64::from_le_bytes(eight.try_into().unwrap_or_default());
    }
    out
}

/// The kernel half of a page that may be a top table, or None when it cannot be one.
pub fn kernel_half(page: &[u8], size: u64) -> Option<u64> {
    let last = u64::from_le_bytes(page[PAGE - 8..].try_into().ok()?);
    // Kernel text is mapped under the last entry; most pages are refused here.
    if last & (PRESENT | LARGE) != PRESENT || last & ADDRESS == 0 || last & ADDRESS >= size {
        return None;
    }
    let entries = table(page);
    let mut hash = 0xcbf2_9ce4_8422_2325u64;
    let mut present = 0;
    for (index, &entry) in entries.iter().enumerate() {
        if entry != 0 && (entry & (PRESENT | LARGE) != PRESENT || entry & ADDRESS >= size) {
            return None;
        }
        if index >= 256 {
            present += u32::from(entry != 0);
            hash = (hash ^ (entry & !MOVING)).wrapping_mul(0x0000_0100_0000_01b3).rotate_left(23);
        }
    }
    (present >= 3).then_some(hash)
}

/// The top tables among `candidates` (page number and kernel half): the largest group.
pub fn tops(candidates: &[(u64, u64)]) -> Vec<u64> {
    let mut groups: HashMap<u64, Vec<u64>> = HashMap::new();
    for &(page, half) in candidates {
        groups.entry(half).or_default().push(page);
    }
    groups.into_values().max_by_key(Vec::len).unwrap_or_default()
}

#[derive(Default)]
pub struct Walked {
    /// Pairs of physical pages (first, second) that some address space has one after the other, for the pages asked.
    pub joined: HashSet<(u64, u64)>,
    pub spaces: usize,
    pub mapped: u64,
}

/// Walks every address space and notes which physical pages follow which, for pairs that touch a page of `asked`.
pub fn walk(source: &dyn Source, tops: &[u64], asked: &HashSet<u64>) -> io::Result<Walked> {
    let mut walked = Walked { spaces: tops.len(), ..Default::default() };
    let mut kernel_done = false;
    for &top in tops {
        let mut walker = Walker { source, asked, walked: &mut walked, last: None };
        let entries = walker.table(top)?;
        // The kernel's half is the same in all of them: walked once.
        let until = if kernel_done { 256 } else { 512 };
        kernel_done = true;
        for (index, &entry) in entries.iter().enumerate().take(until) {
            walker.down(entry, (index as u64) << 27, 3)?;
        }
    }
    Ok(walked)
}

struct Walker<'a> {
    source: &'a dyn Source,
    asked: &'a HashSet<u64>,
    walked: &'a mut Walked,
    /// The virtual and physical page numbers mapped last.
    last: Option<(u64, u64)>,
}

impl Walker<'_> {
    fn table(&self, page: u64) -> io::Result<Table> {
        let mut bytes = vec![0u8; PAGE];
        self.source.read(page * PAGE as u64, &mut bytes)?;
        Ok(table(&bytes))
    }

    /// `entry` of a table one above `level`, whose first page is the virtual page `at`.
    fn down(&mut self, entry: u64, at: u64, level: u32) -> io::Result<()> {
        if entry & PRESENT == 0 {
            return Ok(());
        }
        let physical = (entry & ADDRESS) / PAGE as u64;
        if level == 0 {
            self.maps(at, physical, 1);
            return Ok(());
        }
        let span = 1u64 << (9 * level);
        if level < 3 && entry & LARGE != 0 {
            self.maps(at, physical & !(span - 1), span);
            return Ok(());
        }
        // A device's memory is no page of the machine's.
        if physical * PAGE as u64 >= self.source.size() {
            return Ok(());
        }
        for (index, &next) in self.table(physical)?.iter().enumerate() {
            self.down(next, at + index as u64 * (span >> 9), level - 1)?;
        }
        Ok(())
    }

    /// Pages inside a run follow each other physically too, which the straight scan covers: only the run's start joins.
    fn maps(&mut self, at: u64, physical: u64, count: u64) {
        self.walked.mapped += count;
        if let Some((before_at, before)) = self.last {
            if before_at + 1 == at && before + 1 != physical
                && (self.asked.contains(&before) || self.asked.contains(&physical))
            {
                self.walked.joined.insert((before, physical));
            }
        }
        self.last = Some((at + count - 1, physical + count - 1));
    }
}
