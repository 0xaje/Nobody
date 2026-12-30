//! Free space on a mounted file system that a trim leaves alone. A trim only reaches whole pieces of the disk's own size,
//! so that a single free block between two files keeps what a deleted file had in it.

use std::fs::{self, File};
use std::os::fd::AsRawFd;
use std::os::unix::fs::{FileExt, OpenOptionsExt};

/// How much is looked at on both ends of a stretch of free space. More than any disk trims in one piece.
const END: u64 = 1 << 20;
const BLOCK: usize = 4096;

/// `struct fsmap` of linux/fsmap.h.
#[repr(C)]
#[derive(Clone, Copy, Default)]
struct Piece {
    device: u32,
    flags: u32,
    physical: u64,
    owner: u64,
    offset: u64,
    length: u64,
    reserved: [u64; 3],
}

const MANY: usize = 1024;

/// `struct fsmap_head`, with room for the answers.
#[repr(C)]
struct Asked {
    iflags: u32,
    oflags: u32,
    count: u32,
    entries: u32,
    reserved: [u64; 6],
    keys: [Piece; 2],
    pieces: [Piece; MANY],
}

const GETFSMAP: u64 = 0xc0c0_583b;
const SPECIAL_OWNER: u32 = 0x10;
const LAST: u32 = 0x20;
const OWN_FREE: u64 = 1;

/// Every stretch of free space: its device, and where it begins and ends in bytes.
fn stretches(root: &File) -> std::io::Result<Vec<(u32, u64, u64)>> {
    let most = Piece { device: u32::MAX, flags: u32::MAX, physical: u64::MAX, owner: u64::MAX, offset: u64::MAX, ..Default::default() };
    let mut asked = Box::new(Asked {
        iflags: 0,
        oflags: 0,
        count: MANY as u32,
        entries: 0,
        reserved: [0; 6],
        keys: [Piece::default(), most],
        pieces: [Piece::default(); MANY],
    });
    let mut out = Vec::new();
    loop {
        // SAFETY: the kernel reads the head and writes at most `count` pieces, for which there is room.
        if unsafe { libc::ioctl(root.as_raw_fd(), GETFSMAP as _, &mut *asked as *mut Asked) } != 0 {
            return Err(std::io::Error::last_os_error());
        }
        let got = &asked.pieces[..(asked.entries as usize).min(MANY)];
        out.extend(
            got.iter()
                .filter(|p| p.flags & SPECIAL_OWNER != 0 && p.owner == OWN_FREE)
                .map(|p| (p.device, p.physical, p.physical + p.length)),
        );
        match got.last() {
            Some(last) if last.flags & LAST == 0 => asked.keys[0] = *last,
            _ => return Ok(out),
        }
    }
}

/// The parts of a stretch that a trim may have left: all of a short one, both ends of a long one.
fn ends(from: u64, to: u64) -> Vec<(u64, u64)> {
    if to - from <= 2 * END {
        vec![(from, to)]
    } else {
        vec![(from, from + END), (to - END, to)]
    }
}

fn disk(device: u32) -> Result<File, String> {
    // The kernel's own packing of a device's two numbers.
    let (major, minor) = (device >> 8 & 0xfff, device & 0xff | device >> 12 & 0xfff00);
    let about = fs::read_to_string(format!("/sys/dev/block/{major}:{minor}/uevent")).map_err(|e| format!("naming the disk: {e}"))?;
    let name = about.lines().find_map(|l| l.strip_prefix("DEVNAME=")).ok_or("the disk has no name")?;
    let mut how = File::options();
    how.read(true).write(true).custom_flags(libc::O_DIRECT);
    how.open(format!("/dev/{name}")).map_err(|e| format!("opening the disk: {e}"))
}

/// Clears what is left in free space. Answers how many bytes that was, in how many stretches it looked, and at how much.
/// Nothing else may be writing: the caller has stopped the app and written
/// everything out. That each block was still free afterwards is checked, as it would otherwise be a file's.
pub fn clear() -> Result<(u64, usize, u64), String> {
    let root = File::open("/").map_err(|e| format!("opening /: {e}"))?;
    let free = |when: &str| stretches(&root).map_err(|e| format!("asking for the free space {when}: {e}"));
    let mut room = vec![0u8; END as usize * 2 + BLOCK];
    let skip = room.as_ptr().align_offset(BLOCK);
    let zeros = Box::new(Aligned([0; BLOCK]));
    let (mut cleared, mut open): (Vec<(u32, u64)>, Option<(u32, File)>) = (Vec::new(), None);
    let (before, mut looked) = (free("before")?, 0);
    for &(device, from, to) in &before {
        if open.as_ref().is_none_or(|(d, _)| *d != device) {
            open = Some((device, disk(device)?));
        }
        let Some((_, disk)) = &open else { continue };
        for (from, to) in ends(from, to) {
            let bytes = &mut room[skip..skip + (to - from) as usize];
            looked += to - from;
            disk.read_exact_at(bytes, from).map_err(|e| format!("reading free space: {e}"))?;
            for (number, block) in bytes.chunks(BLOCK).enumerate() {
                if block.iter().any(|&b| b != 0) {
                    let at = from + (number * BLOCK) as u64;
                    disk.write_all_at(&zeros.0[..block.len()], at).map_err(|e| format!("clearing free space: {e}"))?;
                    cleared.push((device, at));
                }
            }
        }
    }
    let after = free("after")?;
    let still = |&(device, at): &(u32, u64)| after.iter().any(|&(d, from, to)| d == device && (from..to).contains(&at));
    if !cleared.iter().all(still) {
        return Err("a block was taken for a file while it was being cleared".into());
    }
    Ok(((cleared.len() * BLOCK) as u64, before.len(), looked))
}

#[repr(align(4096))]
struct Aligned([u8; BLOCK]);

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_kernels_structures_have_its_sizes() {
        assert_eq!(size_of::<Piece>(), 64);
        assert_eq!(size_of::<Asked>() - MANY * 64, 192);
    }

    #[test]
    fn a_short_stretch_is_looked_at_whole_and_a_long_one_at_both_ends() {
        assert_eq!(ends(4096, 8192), [(4096, 8192)]);
        assert_eq!(ends(0, 2 * END), [(0, 2 * END)]);
        assert_eq!(ends(0, 10 * END), [(0, END), (9 * END, 10 * END)]);
    }
}
