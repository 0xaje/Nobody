//! Which pages of the machine's memory belong to what, as the machine's own kernel says: for a picture of where values lie, and for
//! nothing that is checked. It tells numbers of pages and names of programs, and reads no page.

use serde::Serialize;
use std::collections::BTreeMap;
use std::fs::{self, File};
use std::io::Read;
use std::os::unix::fs::FileExt;

const PAGE: u64 = 4096;
/// Runs of pages: the first, and how many.
type Runs = Vec<(u64, u64)>;

#[derive(Serialize)]
struct Process {
    pid: u32,
    program: String,
    /// By what the pages are to it: heap, stack, its own, shared, or a file.
    pages: BTreeMap<&'static str, Runs>,
}

#[derive(Serialize)]
struct Places {
    processes: Vec<Process>,
    /// By what the kernel uses them for.
    kernel: BTreeMap<&'static str, Runs>,
    /// What could not be read.
    missing: Vec<String>,
}

fn runs(mut pages: Vec<u64>) -> Runs {
    pages.sort_unstable();
    pages.dedup();
    let mut out: Runs = Vec::new();
    for page in pages {
        match out.last_mut() {
            Some((from, many)) if *from + *many == page => *many += 1,
            _ => out.push((page, 1)),
        }
    }
    out
}

/// What a line of /proc/PID/maps is, and its addresses. None for what the kernel puts there itself.
fn part(line: &str) -> Option<(u64, u64, &'static str)> {
    let mut words = line.split_ascii_whitespace();
    let (from, to) = words.next()?.split_once('-')?;
    let rights = words.next()?;
    let name = words.nth(3).unwrap_or("");
    let kind = match name {
        "[heap]" => "heap",
        _ if name.starts_with("[stack") => "stack",
        _ if name.starts_with("[v") => return None,
        _ if rights.ends_with('s') => "shared",
        _ if name.starts_with('/') => "file",
        _ => "its own",
    };
    Some((u64::from_str_radix(from, 16).ok()?, u64::from_str_radix(to, 16).ok()?, kind))
}

/// The page's number in an entry of /proc/PID/pagemap, when it is in memory.
fn frame(entry: u64) -> Option<u64> {
    (entry >> 63 == 1).then_some(entry & ((1 << 55) - 1)).filter(|&page| page != 0)
}

/// What the flags of /proc/kpageflags say, as Documentation/admin-guide/mm/pagemap.rst numbers them.
fn used_for(flags: u64) -> Option<&'static str> {
    let has = |bit: u32| flags >> bit & 1 == 1;
    Some(match () {
        () if has(20) => return None,
        () if has(10) => "free",
        () if has(7) => "kernel objects",
        () if has(26) => "page tables",
        () if has(12) => "programs' own",
        () if has(5) || has(11) => "file cache",
        () if has(32) => "reserved",
        () => "kernel, other",
    })
}

fn eights(bytes: &[u8]) -> impl Iterator<Item = u64> + '_ {
    bytes.chunks_exact(8).map(|eight| u64::from_le_bytes(eight.try_into().unwrap_or_default()))
}

fn process(pid: u32) -> Option<Process> {
    let program = fs::read_link(format!("/proc/{pid}/exe")).ok()?.to_string_lossy().trim_end_matches(" (deleted)").to_owned();
    let maps = fs::read_to_string(format!("/proc/{pid}/maps")).ok()?;
    let pagemap = File::open(format!("/proc/{pid}/pagemap")).ok()?;
    let mut pages: BTreeMap<&'static str, Vec<u64>> = BTreeMap::new();
    let mut buffer = vec![0u8; 1 << 16];
    for (from, to, kind) in maps.lines().filter_map(part) {
        let (mut at, end) = (from / PAGE * 8, to / PAGE * 8);
        while at < end {
            let want = buffer.len().min((end - at) as usize);
            let Ok(got @ 1..) = pagemap.read_at(&mut buffer[..want], at) else { break };
            pages.entry(kind).or_default().extend(eights(&buffer[..got]).filter_map(frame));
            at += got as u64;
        }
    }
    Some(Process { pid, program, pages: pages.into_iter().map(|(kind, list)| (kind, runs(list))).collect() })
}

pub fn all() -> Result<String, String> {
    let own = std::process::id();
    let mut missing = Vec::new();
    let mut pids: Vec<u32> = fs::read_dir("/proc")
        .map_err(|e| format!("reading /proc: {e}"))?
        .flatten()
        .filter_map(|entry| entry.file_name().to_str()?.parse().ok())
        .filter(|&pid| pid != own)
        .collect();
    pids.sort_unstable();
    let processes: Vec<Process> = pids.into_iter().filter_map(process).collect();
    if processes.iter().all(|p| p.pages.values().all(Vec::is_empty)) {
        missing.push("the pages of processes".to_owned());
    }
    let mut kernel: BTreeMap<&'static str, Vec<u64>> = BTreeMap::new();
    let mut flags = Vec::new();
    match File::open("/proc/kpageflags").and_then(|mut file| file.read_to_end(&mut flags)) {
        Ok(_) => {
            for (page, one) in eights(&flags).enumerate() {
                if let Some(kind) = used_for(one) {
                    kernel.entry(kind).or_default().push(page as u64);
                }
            }
        }
        Err(why) => missing.push(format!("what the kernel uses pages for: {why}")),
    }
    let kernel = kernel.into_iter().map(|(kind, list)| (kind, runs(list))).collect();
    serde_json::to_string(&Places { processes, kernel, missing }).map_err(|e| e.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn pages_that_follow_each_other_are_one_run() {
        assert_eq!(runs(vec![7, 3, 4, 5, 4, 9]), [(3, 3), (7, 1), (9, 1)]);
        assert!(runs(vec![]).is_empty());
    }

    #[test]
    fn the_lines_of_a_process_are_told_apart() {
        let kind = |line| part(line).map(|p| p.2);
        assert_eq!(part("1000-3000 rw-p 00000000 00:00 0 [heap]"), Some((0x1000, 0x3000, "heap")));
        assert_eq!(kind("1000-3000 rw-p 00000000 00:00 0"), Some("its own"));
        assert_eq!(kind("1000-3000 rw-s 00000000 00:01 5 /dev/zero (deleted)"), Some("shared"));
        assert_eq!(kind("1000-3000 r-xp 00000000 08:01 5 /usr/bin/app"), Some("file"));
        assert_eq!(kind("7000-9000 rw-p 00000000 00:00 0 [stack]"), Some("stack"));
        assert_eq!(kind("7000-9000 r-xp 00000000 00:00 0 [vdso]"), None);
    }

    #[test]
    fn an_entry_says_a_page_only_when_it_is_there() {
        assert_eq!((frame(1 << 63 | 5), frame(5), frame(1 << 63)), (Some(5), None, None));
        assert_eq!((used_for(1 << 10), used_for(1 << 7), used_for(1 << 20)), (Some("free"), Some("kernel objects"), None));
    }

    /// The real thing, on the machine the tests run on. Only root is told the numbers of pages.
    #[test]
    fn a_program_that_runs_has_pages() {
        let mut child = std::process::Command::new("sleep").arg("20").spawn().unwrap();
        std::thread::sleep(std::time::Duration::from_millis(200));
        let told = process(child.id());
        child.kill().unwrap();
        child.wait().unwrap();
        let told = told.unwrap();
        assert!(told.program.ends_with("sleep") || told.program.contains("coreutils") || told.program.contains("busybox"));
        if unsafe { libc::geteuid() } == 0 {
            assert!(told.pages.values().flatten().map(|run| run.1).sum::<u64>() > 10);
        }
    }
}
