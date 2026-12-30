//! nobody-clean: changes listed values inside a sealed copy. It never says whether the copy is safe.
//!
//!   nobody-clean swap  < PAIRS    holds every other process still, then replaces values in their memory and in files
//!   nobody-clean scrub            overwrites free memory and free disk space, within limits
//!
//! PAIRS is one JSON object a line, {"from": BASE64, "to": BASE64}. It is read from standard input alone, so that it
//! is never in a file or an argument. The answer is counts, never values.

mod swap;

use serde::{Deserialize, Serialize};
use std::fs::{self, File};
use std::io::{BufRead, Write};
use std::os::unix::fs::{FileExt, MetadataExt};
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::time::{Duration, Instant};
use swap::{zero, Pair, Swaps};

const CHUNK: usize = 4 << 20;

#[derive(Default, Serialize)]
struct Told {
    processes: usize,
    memory_changed: usize,
    /// Places in memory the cleaner may not write, such as a read-only mapping: left for the outside check to judge.
    memory_left: usize,
    memory_unread: usize,
    files_changed: usize,
    file_places_changed: usize,
    files_unread: usize,
    held_ms: u128,
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let done = match args.first().map(String::as_str) {
        Some("swap") => swap_all(),
        Some("scrub") => scrub(),
        _ => Err("usage: nobody-clean swap < PAIRS | nobody-clean scrub".into()),
    };
    match done {
        Ok(said) => {
            println!("{said}");
            ExitCode::SUCCESS
        }
        Err(why) => {
            eprintln!("nobody-clean: {why}");
            ExitCode::FAILURE
        }
    }
}

fn read_pairs() -> Result<Vec<Pair>, String> {
    #[derive(Deserialize)]
    struct Line {
        from: String,
        to: String,
    }
    use base64::Engine;
    let decode = |text: &str| base64::engine::general_purpose::STANDARD.decode(text);
    let mut pairs = Vec::new();
    for (number, line) in std::io::stdin().lock().lines().enumerate() {
        let mut line = line.map_err(|e| format!("reading the pairs: {e}"))?;
        // What is wrong is said by its line alone: the parser's own words can quote it.
        let bad = || format!("line {} of the pairs is not valid", number + 1);
        let mut said: Line = serde_json::from_str(&line).map_err(|_| bad())?;
        let pair = Pair { from: decode(&said.from).map_err(|_| bad())?, to: decode(&said.to).map_err(|_| bad())? };
        // SAFETY: the strings are not used as text again.
        unsafe {
            zero(line.as_bytes_mut());
            zero(said.from.as_bytes_mut());
            zero(said.to.as_bytes_mut());
        }
        pairs.push(pair);
    }
    if pairs.is_empty() { Err("no pairs were given".into()) } else { Ok(pairs) }
}

/// Every other process, held still until this is dropped, whichever way the cleaner ends.
struct Held(Vec<i32>);

impl Drop for Held {
    fn drop(&mut self) {
        for &pid in &self.0 {
            // SAFETY: sends a signal; touches no memory of ours.
            unsafe { libc::kill(pid, libc::SIGCONT) };
        }
    }
}

fn processes() -> Vec<i32> {
    let me = std::process::id() as i32;
    let entries = fs::read_dir("/proc").into_iter().flatten().flatten();
    entries
        .filter_map(|e| e.file_name().to_str()?.parse().ok())
        // A kernel thread has no program and no memory of its own.
        .filter(|&pid| pid != me && fs::read_link(format!("/proc/{pid}/exe")).is_ok())
        .collect()
}

fn hold() -> Held {
    let mut held = Held(Vec::new());
    // Again until none is new: one may have started another before it stopped.
    loop {
        let new: Vec<i32> = processes().into_iter().filter(|pid| !held.0.contains(pid)).collect();
        if new.is_empty() {
            break;
        }
        for pid in new {
            // SAFETY: as above.
            unsafe { libc::kill(pid, libc::SIGSTOP) };
            held.0.push(pid);
        }
    }
    let until = Instant::now() + Duration::from_secs(2);
    for pid in &held.0 {
        let stopped = || {
            fs::read_to_string(format!("/proc/{pid}/stat"))
                .map_or(true, |stat| matches!(stat.rsplit(')').next().and_then(|s| s.trim().chars().next()), Some('T' | 't' | 'Z')))
        };
        while !stopped() && Instant::now() < until {
            std::thread::sleep(Duration::from_millis(1));
        }
    }
    held
}

fn swap_all() -> Result<String, String> {
    let mut pairs = read_pairs()?;
    let mut swaps = Swaps::new(&pairs)?;
    for pair in &mut pairs {
        zero(&mut pair.from);
        zero(&mut pair.to);
    }
    let mut told = Told::default();
    let mut buffer = vec![0u8; CHUNK + swaps.longest];
    let began = Instant::now();
    let held = hold();
    told.processes = held.0.len();
    for &pid in &held.0 {
        memory(pid, &swaps, &mut buffer, &mut told);
    }
    let mut files = Vec::new();
    let device = fs::metadata("/").map_err(|e| format!("looking at /: {e}"))?.dev();
    walk(Path::new("/"), device, &mut files);
    for path in files {
        file(&path, &swaps, &mut buffer, &mut told);
    }
    // SAFETY: takes no argument.
    unsafe { libc::sync() };
    drop(held);
    told.held_ms = began.elapsed().as_millis();
    zero(&mut buffer);
    swaps.wipe();
    serde_json::to_string(&told).map_err(|e| e.to_string())
}

/// Replaces in what a process has mapped, by virtual address, so that a value across two pages is seen whole.
fn memory(pid: i32, swaps: &Swaps, buffer: &mut [u8], told: &mut Told) {
    let Ok(maps) = fs::read_to_string(format!("/proc/{pid}/maps")) else { return };
    let Ok(memory) = File::options().read(true).write(true).open(format!("/proc/{pid}/mem")) else {
        told.memory_unread += 1;
        return;
    };
    for line in maps.lines() {
        let mut words = line.split_whitespace();
        let (Some(range), Some(rights)) = (words.next(), words.next()) else { continue };
        let name = words.nth(3).unwrap_or("");
        let Some((from, to)) = range.split_once('-') else { continue };
        let (Ok(from), Ok(to)) = (u64::from_str_radix(from, 16), u64::from_str_radix(to, 16)) else { continue };
        if !rights.starts_with('r') || ["[vvar]", "[vvar_vclock]", "[vdso]", "[vsyscall]"].contains(&name) {
            continue;
        }
        let writable = rights.as_bytes().get(1) == Some(&b'w');
        let mut at = from;
        while at < to {
            let length = buffer.len().min((to - at) as usize);
            let bytes = &mut buffer[..length];
            if memory.read_exact_at(bytes, at).is_err() {
                told.memory_unread += 1;
                at += CHUNK as u64;
                continue;
            }
            let (mut changed, mut left) = (0, 0);
            swaps.apply(bytes, |place, to| {
                if writable && memory.write_all_at(to, at + place as u64).is_ok() { changed += 1 } else { left += 1 }
            });
            told.memory_changed += changed;
            told.memory_left += left;
            at += CHUNK as u64;
        }
    }
}

/// The regular files on the root disk, without following links or leaving the disk.
fn walk(folder: &Path, device: u64, out: &mut Vec<PathBuf>) {
    for entry in fs::read_dir(folder).into_iter().flatten().flatten() {
        let Ok(about) = entry.metadata() else { continue };
        if about.dev() != device {
            continue;
        }
        if about.is_dir() {
            walk(&entry.path(), device, out);
        } else if about.is_file() && about.len() as usize >= swap::SHORTEST {
            out.push(entry.path());
        }
    }
}

fn file(path: &Path, swaps: &Swaps, buffer: &mut [u8], told: &mut Told) {
    let Ok(source) = File::open(path) else {
        told.files_unread += 1;
        return;
    };
    let mut target = None;
    let (mut at, mut changed) = (0u64, 0);
    loop {
        let mut length = 0;
        while length < buffer.len() {
            match source.read_at(&mut buffer[length..], at + length as u64) {
                Ok(0) => break,
                Ok(more) => length += more,
                Err(_) => {
                    told.files_unread += 1;
                    return;
                }
            }
        }
        let mut failed = false;
        swaps.apply(&mut buffer[..length], |place, to| {
            if target.is_none() {
                target = File::options().write(true).open(path).ok();
            }
            match &target {
                Some(file) if file.write_all_at(to, at + place as u64).is_ok() => changed += 1,
                _ => failed = true,
            }
        });
        told.files_unread += usize::from(failed);
        if length < buffer.len() {
            break;
        }
        at += CHUNK as u64;
    }
    told.files_changed += usize::from(changed > 0);
    told.file_places_changed += changed;
}

fn available_kib() -> Option<u64> {
    let about = fs::read_to_string("/proc/meminfo").ok()?;
    about.lines().find(|l| l.starts_with("MemAvailable:"))?.split_whitespace().nth(1)?.parse().ok()
}

/// Leaves a tenth of memory (at least 96 MiB) and 256 MiB of disk alone, and stops after 45 seconds.
fn scrub() -> Result<String, String> {
    let until = Instant::now() + Duration::from_secs(45);
    // SAFETY: takes no argument.
    unsafe { libc::sync() };
    fs::write("/proc/sys/vm/drop_caches", "3").map_err(|e| format!("dropping the file cache: {e}"))?;

    let filler = Path::new("/.nobody-scrub");
    let mut disk = 0u64;
    let ones = vec![0xffu8; CHUNK];
    let mut file = File::options().write(true).create_new(true).open(filler).map_err(|e| format!("the filler: {e}"))?;
    let most = 2u64 << 30;
    while disk < most && Instant::now() < until && free_disk().is_some_and(|free| free > 256 << 20) {
        if file.write_all(&ones).is_err() {
            break;
        }
        disk += CHUNK as u64;
    }
    let _ = file.sync_all();
    drop(file);
    fs::remove_file(filler).map_err(|e| format!("removing the filler: {e}"))?;
    let _ = fs::write("/proc/sys/vm/drop_caches", "3");

    let keep = (available_kib().ok_or("free memory is not known")? / 10).max(96 << 10);
    let mut blocks: Vec<Vec<u8>> = Vec::new();
    while Instant::now() < until && available_kib().is_some_and(|free| free > keep + (CHUNK as u64 >> 10)) {
        blocks.push(vec![0xff; CHUNK]);
    }
    let memory = blocks.len() * CHUNK;
    Ok(format!(
        "{{\"memory_bytes\":{memory},\"disk_bytes\":{disk},\"ran_out_of_time\":{}}}",
        Instant::now() >= until
    ))
}

fn free_disk() -> Option<u64> {
    // SAFETY: zeros are a value of this structure, and the path ends in a zero byte.
    unsafe {
        let mut about: libc::statvfs = std::mem::zeroed();
        (libc::statvfs(c"/".as_ptr(), &mut about) == 0).then(|| about.f_bavail as u64 * about.f_frsize as u64)
    }
}
