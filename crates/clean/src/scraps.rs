//! What could be an email or a phone in the memory a server can write, and in its files: also where no query shows it,
//! such as a deleted row in memory that was given back. The engine decides which of these are already known.

use std::collections::HashSet;
use std::fs::File;
use std::os::unix::fs::FileExt;
use std::path::PathBuf;

const PIECE: usize = 4 << 20;
/// How far a text is followed to each side.
const REACH: usize = 128;

fn local(b: &u8) -> bool {
    b.is_ascii_alphanumeric() || b"._%+-".contains(b)
}

fn find(bytes: &[u8], out: &mut HashSet<Vec<u8>>) {
    for (at, byte) in bytes.iter().enumerate() {
        if *byte == b'@' {
            let before = bytes[at.saturating_sub(REACH)..at].iter().rev().take_while(|b| local(b)).count();
            let after = bytes[at + 1..].iter().take(REACH).take_while(|b| b.is_ascii_alphanumeric() || b".-".contains(b)).count();
            if before > 0 && after > 3 && bytes[at + 1..at + 1 + after].contains(&b'.') {
                out.insert(bytes[at - before..at + 1 + after].to_vec());
            }
        } else if *byte == b'+' {
            let after = bytes[at + 1..].iter().take(18).take_while(|b| b.is_ascii_digit() || b" ().-".contains(b)).count();
            if after >= 7 {
                out.insert(bytes[at..at + 1 + after].to_vec());
            }
        }
    }
}

fn stretch(file: &File, from: u64, to: u64, room: &mut [u8], out: &mut HashSet<Vec<u8>>) {
    let mut at = from;
    while at < to {
        // Each piece goes a little into the next, so that nothing is cut at its end alone.
        let length = room.len().min((to - at) as usize);
        if file.read_exact_at(&mut room[..length], at).is_ok() {
            find(&room[..length], out);
        }
        at += PIECE as u64;
    }
}

/// One text a line, in base64.
pub fn all(pid: &str, folder: &str) -> Result<String, String> {
    use base64::Engine;
    let _: u32 = pid.parse().map_err(|_| "the process is not a number")?;
    let (mut out, mut room) = (HashSet::new(), vec![0; PIECE + 2 * REACH]);
    let maps = std::fs::read_to_string(format!("/proc/{pid}/maps")).map_err(|e| format!("reading the maps: {e}"))?;
    let memory = File::open(format!("/proc/{pid}/mem")).map_err(|e| format!("reading the memory: {e}"))?;
    for line in maps.lines() {
        let mut words = line.split_whitespace();
        let (Some(range), Some(rights)) = (words.next(), words.next()) else { continue };
        let Some((from, to)) = range.split_once('-') else { continue };
        if let (true, Ok(from), Ok(to)) = (rights.starts_with("rw"), u64::from_str_radix(from, 16), u64::from_str_radix(to, 16)) {
            stretch(&memory, from, to, &mut room, &mut out);
        }
    }
    let mut folders = vec![PathBuf::from(folder)];
    while let Some(folder) = folders.pop() {
        for entry in std::fs::read_dir(&folder).map_err(|e| format!("reading {}: {e}", folder.display()))?.flatten() {
            let about = entry.metadata().map_err(|e| e.to_string())?;
            if about.is_dir() {
                folders.push(entry.path());
            } else if about.is_file() {
                let file = File::open(entry.path()).map_err(|e| format!("opening {}: {e}", entry.path().display()))?;
                stretch(&file, 0, about.len(), &mut room, &mut out);
            }
        }
    }
    let lines: Vec<_> = out.iter().map(|t| base64::engine::general_purpose::STANDARD.encode(t)).collect();
    Ok(lines.join("\n"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn it_finds_what_looks_like_an_email_or_a_phone_and_no_more() {
        let mut out = HashSet::new();
        find(b"\x00\x0eada@gone.test\x80root@localhost\x00+1555 000-1111\xff +12 a@b.c", &mut out);
        let mut out: Vec<_> = out.into_iter().map(|t| String::from_utf8(t).unwrap()).collect();
        out.sort();
        assert_eq!(out, ["+1555 000-1111", "ada@gone.test"]);
    }

    #[test]
    fn it_reads_its_own_memory_and_a_folder() {
        let folder = std::env::temp_dir().join(format!("nobody-{}-scraps", std::process::id()));
        std::fs::create_dir_all(folder.join("in")).unwrap();
        // Across the end of a piece.
        let mut bytes = vec![0u8; PIECE + 50];
        bytes[PIECE - 5..PIECE + 9].copy_from_slice(b"file@gone.test");
        std::fs::write(folder.join("in/a"), &bytes).unwrap();
        // Zeros around it, as what else lies in this memory is not known.
        let mut held = vec![0u8; 64];
        held[20..36].copy_from_slice(b"memory@gone.test");
        let said = all(&std::process::id().to_string(), &folder.display().to_string()).unwrap();
        use base64::Engine;
        for text in ["file@gone.test", "memory@gone.test"] {
            let text = base64::engine::general_purpose::STANDARD.encode(text);
            assert!(said.lines().any(|l| l == text), "{text}");
        }
        assert_eq!(held[20], b'm');
        std::fs::remove_dir_all(folder).unwrap();
    }
}
