//! nobody-clean: changes listed values inside a sealed copy. It never says whether the copy is safe.
//!
//!   nobody-clean swap  < SEALED   holds every other process still, then replaces values in their memory and in files
//!   nobody-clean scrub            overwrites free memory and free disk space, within limits
//!   nobody-clean rewrite FROM TO  writes what one disk holds to another of the same size
//!   nobody-clean redis read PORT SECRET     everything Redis holds, in base64: only for a machine that is thrown away
//!   nobody-clean redis rename PORT SECRET < SEALED   gives names in Redis that hold a value their new ones; SECRET is the
//!                                 file with Redis's password, or -
//!   nobody-clean redis queues PORT SECRET            how much waits in its lists and streams
//!   nobody-clean redis whole PORT SECRET             looks up everything in Redis by name, and has its files written anew
//!   nobody-clean sqlite ask FILE < SQL              asks a SQLite database, beside the app that has it open
//!   nobody-clean sqlite old FILE  what its log, its free pages and unused parts of pages hold: only for a machine that is
//!                                 thrown away
//!   nobody-clean innodb FOLDER    reads every page of MySQL's tables, and counts those with a wrong checksum
//!   nobody-clean scraps PID FOLDER    what looks like an email or a phone in a server's memory and files, in base64:
//!                                 only for a machine that is thrown away
//!   nobody-clean reach WHERE...   tries to open a connection to each HOST:PORT, and says which it could
//!
//! `swap` first prints a public key, made for this run alone, and then reads the pairs sealed to it (a libsodium sealed
//! box) from standard input: whatever carries them here, such as virtax's agent in the machine, only ever holds what it
//! cannot open. Opened, PAIRS is one JSON object a line, {"from": BASE64, "to": BASE64}. The answer is counts, never
//! values.

mod free;
mod innodb;
mod places;
mod redis;
mod rewrite;
mod scraps;
mod sqlite;
mod swap;

use serde::{Deserialize, Serialize};
use std::collections::HashSet;
use std::fs::{self, File};
use std::io::{Read, Seek, SeekFrom, Write};
use std::os::unix::fs::{FileExt, MetadataExt, OpenOptionsExt};
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::time::{Duration, Instant};
use swap::{zero, Pair, Swaps};

const CHUNK: usize = 4 << 20;
const PAGE: u64 = 4096;

#[derive(Default, Serialize)]
struct Told {
    processes: usize,
    memory_changed: usize,
    /// Places in memory the cleaner may not write, such as a read-only mapping: left for the outside check to judge.
    memory_left: usize,
    memory_unread: usize,
    memory_bytes: u64,
    memory_ms: u128,
    files_changed: usize,
    file_places_changed: usize,
    files_unread: usize,
    /// Encoded forms that could not be replaced, whether or not they occur.
    forms_left: usize,
    held_ms: u128,
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let done = match args.first().map(String::as_str) {
        Some("swap") => swap_all(),
        Some("scrub") => scrub(),
        Some("wipe") => wipe(&args[1..]),
        Some("rewrite") => rewrite::rewrite(&args[1..]),
        Some("redis") => in_redis(&args[1..]),
        Some("scraps") if args.len() == 3 => scraps::all(&args[1], &args[2]),
        Some("innodb") if args.len() == 2 => innodb::check(&args[1]),
        Some("sqlite") => sqlite::run(&args[1..]),
        Some("places") => places::all(),
        Some("reach") => reach(&args[1..]),
        _ => Err("usage: nobody-clean swap < SEALED | scrub | wipe MODULE MAP [replace < SEALED] | rewrite FROM TO | redis read|rename|queues|whole PORT SECRET | sqlite ask|old FILE | innodb FOLDER | scraps PID FOLDER | places | reach HOST:PORT...".into()),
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
    use base64::Engine;
    // The secret key is overwritten when it is dropped, at the end of this function.
    let secret = crypto_box::SecretKey::generate(&mut crypto_box::aead::OsRng);
    let public = base64::engine::general_purpose::STANDARD.encode(secret.public_key().as_bytes());
    println!("{public}");
    std::io::stdout().flush().map_err(|e| format!("saying the key: {e}"))?;
    let mut sealed = Vec::new();
    std::io::stdin().lock().read_to_end(&mut sealed).map_err(|e| format!("reading the pairs: {e}"))?;
    let mut opened = secret.unseal(&sealed).map_err(|_| "the pairs were not sealed to this run's key")?;
    let pairs = parse(&mut opened);
    zero(&mut opened);
    pairs
}

fn parse(text: &mut [u8]) -> Result<Vec<Pair>, String> {
    #[derive(Deserialize)]
    struct Line {
        from: String,
        to: String,
    }
    use base64::Engine;
    let decode = |text: &str| base64::engine::general_purpose::STANDARD.decode(text);
    let mut pairs = Vec::new();
    for (number, line) in text.split(|&b| b == b'\n').filter(|l| !l.is_empty()).enumerate() {
        // What is wrong is said by its line alone: the parser's own words can quote it.
        let bad = || format!("line {} of the pairs is not valid", number + 1);
        let mut said: Line = serde_json::from_slice(line).map_err(|_| bad())?;
        let pair = Pair { from: decode(&said.from).map_err(|_| bad())?, to: decode(&said.to).map_err(|_| bad())? };
        // SAFETY: the strings are not used as text again.
        unsafe {
            zero(said.from.as_bytes_mut());
            zero(said.to.as_bytes_mut());
        }
        pairs.push(pair);
    }
    if pairs.is_empty() { Err("no pairs were given".into()) } else { Ok(pairs) }
}

/// Tries every place at the same time and gives each three seconds. It ends by itself: where the machine's first process
/// is the customer's own program, a helper killed by a signal is handed to that program, and Postgres for one then
/// believes that a server of its own crashed.
fn reach(places: &[String]) -> Result<String, String> {
    use std::net::{TcpStream, ToSocketAddrs};
    let (say, hear) = std::sync::mpsc::channel();
    for (number, place) in places.iter().cloned().enumerate() {
        let say = say.clone();
        std::thread::spawn(move || {
            let addresses = place.to_socket_addrs().map(|found| found.collect::<Vec<_>>()).unwrap_or_default();
            let opened = addresses.iter().any(|to| TcpStream::connect_timeout(to, Duration::from_secs(3)).is_ok());
            let _ = say.send((number, !addresses.is_empty(), opened));
        });
    }
    drop(say);
    let mut answers: Vec<_> = places.iter().map(|p| (p, false, false)).collect();
    let until = Instant::now() + Duration::from_secs(8);
    while let Ok((number, named, opened)) = hear.recv_timeout(until.saturating_duration_since(Instant::now())) {
        (answers[number].1, answers[number].2) = (named, opened);
    }
    let said: Vec<_> =
        answers.iter().map(|(to, named, opened)| serde_json::json!({"to": to, "named": named, "opened": opened})).collect();
    serde_json::to_string(&said).map_err(|e| e.to_string())
}

/// Every other process, held still until this is dropped, whichever way the cleaner ends: a guardian process hears of
/// each one through a pipe, and lets them go once the pipe closes, which it also does when the cleaner is killed.
struct Held {
    pids: Vec<i32>,
    guardian: i32,
    pipe: Option<File>,
}

impl Held {
    fn new() -> Result<Held, String> {
        use std::os::fd::FromRawFd;
        let mut ends = [0; 2];
        // SAFETY: the kernel writes two descriptors there; each is then owned once.
        let (mut hears, tells) = unsafe {
            if libc::pipe2(ends.as_mut_ptr(), libc::O_CLOEXEC) != 0 {
                return Err("making the guardian's pipe".into());
            }
            (File::from_raw_fd(ends[0]), File::from_raw_fd(ends[1]))
        };
        // SAFETY: this process has one thread, so the child may go on as usual.
        match unsafe { libc::fork() } {
            -1 => Err("starting the guardian".into()),
            0 => {
                drop(tells);
                // SAFETY: takes no pointer. Whatever ends the cleaner's own group leaves the guardian running.
                unsafe { libc::setsid() };
                let mut pids = Vec::new();
                let _ = hears.read_to_end(&mut pids);
                for pid in pids.chunks_exact(4) {
                    // SAFETY: sends a signal.
                    unsafe { libc::kill(i32::from_le_bytes([pid[0], pid[1], pid[2], pid[3]]), libc::SIGCONT) };
                }
                std::process::exit(0)
            }
            guardian => Ok(Held { pids: Vec::new(), guardian, pipe: Some(tells) }),
        }
    }

    fn stop(&mut self, pid: i32) -> Result<(), String> {
        // The guardian knows of it first, so that there is no instant in which nobody would let it go.
        let pipe = self.pipe.as_mut().ok_or("the guardian is gone")?;
        pipe.write_all(&pid.to_le_bytes()).map_err(|e| format!("telling the guardian: {e}"))?;
        // SAFETY: sends a signal.
        unsafe { libc::kill(pid, libc::SIGSTOP) };
        self.pids.push(pid);
        Ok(())
    }
}

impl Drop for Held {
    fn drop(&mut self) {
        self.pipe = None;
        // SAFETY: waits for this process's own child, which ends once the pipe is closed.
        unsafe { libc::waitpid(self.guardian, std::ptr::null_mut(), 0) };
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

fn hold() -> Result<Held, String> {
    let mut held = Held::new()?;
    // Again until none is new: one may have started another before it stopped.
    loop {
        let new: Vec<i32> =
            processes().into_iter().filter(|pid| *pid != held.guardian && !held.pids.contains(pid)).collect();
        if new.is_empty() {
            break;
        }
        for pid in new {
            held.stop(pid)?;
        }
    }
    let until = Instant::now() + Duration::from_secs(2);
    for pid in &held.pids {
        let stopped = || {
            fs::read_to_string(format!("/proc/{pid}/stat"))
                .map_or(true, |stat| matches!(stat.rsplit(')').next().and_then(|s| s.trim().chars().next()), Some('T' | 't' | 'Z')))
        };
        while !stopped() && Instant::now() < until {
            std::thread::sleep(Duration::from_millis(1));
        }
    }
    Ok(held)
}

fn in_redis(args: &[String]) -> Result<String, String> {
    let [what, port, secret] = args else { return Err("redis needs read, rename, queues or whole, a port and a file or -".into()) };
    let said = match what.as_str() {
        "read" => {
            use base64::Engine;
            let held = redis::texts(&mut redis::Redis::open(port, secret)?)?;
            let lines: Vec<_> = held.iter().map(|t| base64::engine::general_purpose::STANDARD.encode(t)).collect();
            return Ok(lines.join("\n"));
        }
        "rename" => {
            let mut pairs = read_pairs()?;
            let mut swaps = Swaps::new(&pairs)?;
            for pair in &mut pairs {
                zero(&mut pair.from);
                zero(&mut pair.to);
            }
            let told = redis::rename(&mut redis::Redis::open(port, secret)?, &swaps);
            swaps.wipe();
            serde_json::to_value(told?)
        }
        "queues" => serde_json::to_value(redis::queues(&mut redis::Redis::open(port, secret)?)?),
        "whole" => {
            let mut open = redis::Redis::open(port, secret)?;
            let (told, log) = (redis::whole(&mut open)?, redis::files(&mut open)?);
            serde_json::to_value(told).map(|mut told| {
                told["log_written_anew"] = log.into();
                told
            })
        }
        _ => return Err("redis can read, rename, queues and whole".into()),
    };
    Ok(said.map_err(|e| e.to_string())?.to_string())
}

fn swap_all() -> Result<String, String> {
    let mut pairs = read_pairs()?;
    let mut swaps = Swaps::new(&pairs)?;
    for pair in &mut pairs {
        zero(&mut pair.from);
        zero(&mut pair.to);
    }
    let mut told = Told { forms_left: swaps.forms_left, ..Told::default() };
    if swaps.longest > PAGE as usize {
        return Err("a value is longer than a page in one of its forms".into());
    }
    // One page more than a chunk, for values that cross into the next. Begins at a page, as reading past the file cache
    // asks for.
    let mut room = vec![0u8; CHUNK + 2 * PAGE as usize];
    let skip = room.as_ptr().align_offset(PAGE as usize);
    let buffer = &mut room[skip..skip + CHUNK + PAGE as usize];
    let mut seen = HashSet::new();
    let began = Instant::now();
    let held = hold()?;
    told.processes = held.pids.len();
    for &pid in &held.pids {
        memory(pid, &swaps, buffer, &mut seen, &mut told);
    }
    told.memory_ms = began.elapsed().as_millis();
    let mut files = Vec::new();
    for root in file_systems()? {
        let device = fs::metadata(&root).map_err(|e| format!("looking at {}: {e}", root.display()))?.dev();
        walk(&root, device, &mut files);
    }
    for path in files {
        file(&path, &swaps, buffer, &mut told);
    }
    // SAFETY: takes no argument.
    unsafe { libc::sync() };
    drop(held);
    told.held_ms = began.elapsed().as_millis();
    zero(buffer);
    swaps.wipe();
    serde_json::to_string(&told).map_err(|e| e.to_string())
}

/// What a shared mapping maps: its device, inode and page. Postgres's shared memory is in every one of its processes.
type Shared = (String, u64, u64);

/// Replaces in what a process has mapped, by virtual address, so that a value across two pages is seen whole. Only pages
/// that are there are read: reading one that never was used would make it.
fn memory(pid: i32, swaps: &Swaps, buffer: &mut [u8], seen: &mut HashSet<Shared>, told: &mut Told) {
    let Ok(maps) = fs::read_to_string(format!("/proc/{pid}/maps")) else { return };
    let open = |name: &str, write: bool| File::options().read(true).write(write).open(format!("/proc/{pid}/{name}"));
    let (Ok(memory), Ok(pagemap)) = (open("mem", true), open("pagemap", false)) else {
        told.memory_unread += 1;
        return;
    };
    for line in maps.lines() {
        let words: Vec<&str> = line.split_whitespace().collect();
        let [range, rights, offset, device, inode, ..] = words[..] else { continue };
        let Some((from, to)) = range.split_once('-') else { continue };
        let hex = |text: &str| u64::from_str_radix(text, 16);
        let (Ok(from), Ok(to), Ok(offset), Ok(inode)) = (hex(from), hex(to), hex(offset), inode.parse::<u64>()) else {
            continue;
        };
        let (writable, shared) = (rights.as_bytes().get(1) == Some(&b'w'), rights.as_bytes().get(3) == Some(&b's'));
        let name = words.get(5).copied().unwrap_or("");
        // What only shows a file is changed in the file. The kernel's own pages hold no text of anyone's.
        if !rights.starts_with('r')
            || (inode != 0 && !writable)
            || ["[vvar]", "[vvar_vclock]", "[vdso]", "[vsyscall]"].contains(&name)
        {
            continue;
        }
        let mut entries = vec![0u8; ((to - from) / PAGE * 8) as usize];
        if pagemap.read_exact_at(&mut entries, from / PAGE * 8).is_err() {
            told.memory_unread += 1;
            continue;
        }
        // In memory (bit 63) or in swap (bit 62), and not already done through another process.
        let wanted: Vec<bool> = entries
            .chunks_exact(8)
            .enumerate()
            .map(|(number, entry)| {
                let there = u64::from_le_bytes(entry.try_into().unwrap()) >> 62 != 0;
                there && (!shared || seen.insert((device.to_owned(), inode, offset / PAGE + number as u64)))
            })
            .collect();
        let mut page = 0;
        while page < wanted.len() {
            if !wanted[page] {
                page += 1;
                continue;
            }
            let end = page + wanted[page..].iter().take_while(|w| **w).count();
            run(&memory, from + page as u64 * PAGE, from + end as u64 * PAGE, writable, swaps, buffer, told);
            page = end;
        }
    }
}

fn run(memory: &File, from: u64, to: u64, writable: bool, swaps: &Swaps, buffer: &mut [u8], told: &mut Told) {
    let mut at = from;
    while at < to {
        let length = buffer.len().min((to - at) as usize);
        let bytes = &mut buffer[..length];
        if memory.read_exact_at(bytes, at).is_err() {
            told.memory_unread += 1;
        } else {
            swaps.apply(bytes, |place, new| {
                if writable && memory.write_all_at(new, at + place as u64).is_ok() {
                    told.memory_changed += 1;
                } else {
                    told.memory_left += 1;
                }
            });
            told.memory_bytes += length as u64;
        }
        at += CHUNK as u64;
    }
}

/// Where every file system that can hold a customer's file is mounted: disks, and those that live in memory. The rest,
/// such as /proc, only show what the kernel has.
fn file_systems() -> Result<Vec<PathBuf>, String> {
    let mounts = fs::read_to_string("/proc/self/mounts").map_err(|e| format!("reading the mounts: {e}"))?;
    const SHOWN: [&str; 16] = [
        "proc", "sysfs", "devpts", "mqueue", "cgroup", "cgroup2", "securityfs", "debugfs", "tracefs", "configfs", "bpf",
        "pstore", "fusectl", "binfmt_misc", "autofs", "nsfs",
    ];
    Ok(mounts
        .lines()
        .filter_map(|line| {
            let mut words = line.split(' ').skip(1);
            let (place, kind, rights) = (words.next()?, words.next()?, words.next()?);
            let read_only = rights.split(',').any(|r| r == "ro");
            (!SHOWN.contains(&kind) && !read_only).then(|| PathBuf::from(place.replace("\\040", " ")))
        })
        .collect())
}

/// The regular files on one file system, without following links or leaving the disk.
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

/// Reads a file past the file cache where its file system can: filling the cache would use up memory, and in a fork every
/// page used for the first time has to be copied by the host.
fn open_to_read(path: &Path) -> std::io::Result<File> {
    File::options().read(true).custom_flags(libc::O_DIRECT).open(path).or_else(|_| File::open(path))
}

fn file(path: &Path, swaps: &Swaps, buffer: &mut [u8], told: &mut Told) {
    if innodb::is(path) {
        match innodb::swap(path, swaps) {
            Ok(changed) => {
                told.files_changed += usize::from(changed > 0);
                told.file_places_changed += changed;
            }
            Err(_) => told.files_unread += 1,
        }
        return;
    }
    let Ok(source) = open_to_read(path) else {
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
                // Past the cache, a read has to begin at a block. Only the end of a file is ever read in part.
                Err(_) if length % 512 != 0 => break,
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

/// Overwrites what freed memory and deleted files left behind. It holds the other processes still meanwhile, so that
/// nothing else needs the memory it takes, and leaves 24 MiB of it and 256 MiB of disk alone. It stops after 45 seconds.
/// It proves nothing: the outside check decides.
fn scrub() -> Result<String, String> {
    let until = Instant::now() + Duration::from_secs(45);
    let held = hold()?;
    // SAFETY: takes no argument.
    unsafe { libc::sync() };
    let drop_caches = || fs::write("/proc/sys/vm/drop_caches", "3").map_err(|e| format!("dropping the file cache: {e}"));
    drop_caches()?;
    give_back()?;
    let trimmed = trim();
    let disk = if trimmed.is_none() { fill_disk(until)? } else { 0 };
    let (small, stretches, looked) = free::clear()?;
    drop_caches()?;

    drop(held);
    Ok(serde_json::json!({"disk_bytes": disk, "disk_trimmed_bytes": trimmed, "disk_cleared_bytes": small,
        "free_stretches": stretches, "free_bytes_looked_at": looked}).to_string())
}

/// Has the file system give back the blocks it has set aside for files to come, which neither a trim nor its map of free
/// space shows: asked for more than there is, ext4 lets go of them all. The file has no name, so none can be left over.
fn give_back() -> Result<(), String> {
    use std::os::fd::AsRawFd;
    let file = File::options()
        .write(true)
        .custom_flags(libc::O_TMPFILE)
        .mode(0o600)
        .open("/")
        .map_err(|e| format!("a file without a name: {e}"))?;
    let free = free_disk().ok_or("the free space is not known")?;
    // ext4 also keeps some blocks for emergencies, and would refuse before it is short enough to give anything back.
    let mut kept = Vec::new();
    for about in fs::read_dir("/sys/fs/ext4").into_iter().flatten().flatten() {
        let path = about.path().join("reserved_clusters");
        if let Ok(was) = fs::read_to_string(&path) {
            fs::write(&path, "0").map_err(|e| format!("{}: {e}", path.display()))?;
            kept.push((path, was));
        }
    }
    // SAFETY: an open file and plain numbers.
    let done = unsafe { libc::fallocate(file.as_raw_fd(), 0, 0, (free + (4 << 30)) as libc::off_t) };
    let why = std::io::Error::last_os_error();
    drop(file);
    for (path, was) in kept {
        fs::write(&path, was.trim()).map_err(|e| format!("setting back {}: {e}", path.display()))?;
    }
    // SAFETY: takes no argument.
    unsafe { libc::sync() };
    match done {
        -1 if matches!(why.raw_os_error(), Some(libc::ENOSPC | libc::EOPNOTSUPP)) => Ok(()),
        -1 => Err(format!("asking for more than the disk has: {why}")),
        _ => Err("the disk had more free space than it said".into()),
    }
}

/// Loads the kernel module that clears freed memory. It does its work while it loads, and then always refuses to stay.
fn wipe(args: &[String]) -> Result<String, String> {
    use std::os::fd::AsRawFd;
    let (module, hint, replaces) = match args {
        [module, hint] => (module, hint, false),
        [module, hint, word] if word == "replace" => (module, hint, true),
        _ => return Err("wipe needs the module and the map of pages, and may be told to replace".into()),
    };
    let file = File::open(module).map_err(|e| format!("opening the module: {e}"))?;
    let mut log = File::options().read(true).custom_flags(libc::O_NONBLOCK).open("/dev/kmsg").map_err(|e| format!("the kernel's log: {e}"))?;
    log.seek(SeekFrom::End(0)).map_err(|e| format!("the kernel's log: {e}"))?;
    let swaps = Path::new("/run/nobody-swaps");
    let mut words = format!("hint={hint}");
    let mut size = 0;
    if replaces {
        let mut pairs = read_pairs()?;
        let mut text = swap::for_module(&pairs)?;
        for pair in &mut pairs {
            zero(&mut pair.from);
            zero(&mut pair.to);
        }
        size = text.len();
        let written = fs::write(swaps, &text);
        zero(&mut text);
        written.map_err(|e| format!("the values for the module: {e}"))?;
        words += &format!(" swaps={}", swaps.display());
    }
    let words = std::ffi::CString::new(words).map_err(|e| e.to_string())?;
    // The module clears a thread's send buffer only while the thread is stopped.
    let held = hold()?;
    // SAFETY: an open file, a text that ends in a zero byte, and no flags.
    let done = unsafe { libc::syscall(libc::SYS_finit_module, file.as_raw_fd(), words.as_ptr(), 0) };
    let why = std::io::Error::last_os_error();
    drop(held);
    if replaces {
        // Written over where it lies, as a removed file's memory keeps what was in it.
        let over = File::options().write(true).open(swaps).and_then(|f| f.write_all_at(&vec![0u8; size], 0));
        over.and(fs::remove_file(swaps)).map_err(|e| format!("removing the values: {e}"))?;
    }
    if done == 0 || why.raw_os_error() != Some(libc::ECANCELED) {
        return Err(format!("the module did not do its work: {why}"));
    }

    // One record of the log for each read.
    let mut record = [0u8; 8192];
    while let Ok(length @ 1..) = log.read(&mut record) {
        let line = String::from_utf8_lossy(&record[..length]);
        if let Some((_, told)) = line.lines().next().and_then(|l| l.split_once("nobody_wipe: ")) {
            let told: serde_json::Map<String, serde_json::Value> = told
                .split_whitespace()
                .filter_map(|word| word.split_once('='))
                .filter_map(|(name, value)| Some((name.to_owned(), value.parse::<u64>().ok()?.into())))
                .collect();
            return serde_json::to_string(&told).map_err(|e| e.to_string());
        }
    }
    Err("the module said nothing of its work".into())
}

/// Tells the disk which blocks no file has, so that they read as zeros. None when the disk cannot do that.
fn trim() -> Option<u64> {
    #[repr(C)]
    struct Range {
        start: u64,
        length: u64,
        shortest: u64,
    }
    const FITRIM: libc::c_ulong = 0xc018_5879;
    let root = File::open("/").ok()?;
    let mut range = Range { start: 0, length: u64::MAX, shortest: 0 };
    // SAFETY: the kernel reads and writes one `Range`, which this is.
    let done = unsafe { libc::ioctl(std::os::fd::AsRawFd::as_raw_fd(&root), FITRIM as _, &mut range) };
    (done == 0).then_some(range.length)
}

fn fill_disk(until: Instant) -> Result<u64, String> {
    let filler = Path::new("/.nobody-scrub");
    let mut file = File::options().write(true).create_new(true).open(filler).map_err(|e| format!("the filler: {e}"))?;
    let (zeros, mut disk) = (vec![0u8; CHUNK], 0);
    while disk < 2 << 30 && Instant::now() < until && free_disk().is_some_and(|free| free > 256 << 20) {
        if file.write_all(&zeros).is_err() {
            break;
        }
        disk += CHUNK as u64;
    }
    let _ = file.sync_all();
    drop(file);
    fs::remove_file(filler).map_err(|e| format!("removing the filler: {e}"))?;
    Ok(disk)
}

fn free_disk() -> Option<u64> {
    // SAFETY: zeros are a value of this structure, and the path ends in a zero byte.
    unsafe {
        let mut about: libc::statvfs = std::mem::zeroed();
        (libc::statvfs(c"/".as_ptr(), &mut about) == 0).then(|| about.f_bavail as u64 * about.f_frsize as u64)
    }
}
