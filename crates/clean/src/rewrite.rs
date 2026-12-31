//! Writes what one disk holds to another, which then stands on none of the first one's layers in virtax. The new disk
//! comes with an empty file system, so each page is compared and written where it differs, zeros too.

use std::fs::File;
use std::io::{Seek, SeekFrom};
use std::os::fd::AsRawFd;
use std::os::unix::fs::FileExt;

const PAGE: usize = 4096;
const CHUNK: usize = 1 << 20;

pub fn rewrite(args: &[String]) -> Result<String, String> {
    let [from, to] = args else { return Err("rewrite needs the disk to read and the disk to write".into()) };
    let source = File::open(from).map_err(|e| format!("opening {from}: {e}"))?;
    let target = File::options().read(true).write(true).open(to).map_err(|e| format!("opening {to}: {e}"))?;
    let (size, room) = (length(&source, from)?, length(&target, to)?);
    if size != room {
        return Err(format!("the disks are not of one size: {size} and {room} bytes"));
    }
    let threads = std::thread::available_parallelism().map_or(1, |n| n.get().min(4)) as u64;
    let share = size.div_ceil(threads).next_multiple_of(CHUNK as u64);
    let written = std::thread::scope(|scope| {
        let (source, target) = (&source, &target);
        let parts: Vec<_> = (0..threads)
            .map(|n| scope.spawn(move || part(source, target, n * share, ((n + 1) * share).min(size))))
            .collect();
        let mut written = 0;
        for one in parts {
            written += one.join().map_err(|_| "a part of the writing ended early".to_owned())??;
        }
        Ok::<u64, String>(written)
    })?;
    target.sync_all().map_err(|e| format!("making the new disk whole: {e}"))?;
    Ok(serde_json::json!({ "bytes": size, "bytes_written": written }).to_string())
}

fn length(disk: &File, name: &str) -> Result<u64, String> {
    // Seeking gives a block device's size too, where metadata says 0.
    let mut disk = disk;
    disk.seek(SeekFrom::End(0)).map_err(|e| format!("the size of {name}: {e}"))
}

fn part(source: &File, target: &File, begin: u64, end: u64) -> Result<u64, String> {
    let (mut new, mut old) = (vec![0u8; CHUNK], vec![0u8; CHUNK]);
    let (mut at, mut written) = (begin, 0);
    while at < end {
        let size = CHUNK.min((end - at) as usize);
        source.read_exact_at(&mut new[..size], at).map_err(|e| format!("reading at {at}: {e}"))?;
        target.read_exact_at(&mut old[..size], at).map_err(|e| format!("reading the new disk at {at}: {e}"))?;
        for (page, (new, old)) in new[..size].chunks(PAGE).zip(old[..size].chunks(PAGE)).enumerate() {
            if new != old {
                let place = at + (page * PAGE) as u64;
                target.write_all_at(new, place).map_err(|e| format!("writing at {place}: {e}"))?;
                written += new.len() as u64;
            }
        }
        // Kept in the file cache, two disks would fill the machine's memory. It is advice: how it ends changes nothing.
        for disk in [source, target] {
            // SAFETY: an open file and plain numbers.
            unsafe { libc::posix_fadvise(disk.as_raw_fd(), at as _, size as _, libc::POSIX_FADV_DONTNEED) };
        }
        at += size as u64;
    }
    Ok(written)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_new_disk_holds_the_same_and_nothing_of_its_own() {
        let folder = std::env::temp_dir().join(format!("nobody-rewrite-{}", std::process::id()));
        std::fs::create_dir_all(&folder).unwrap();
        let named = |name: &str| folder.join(name).to_str().unwrap().to_owned();
        let mut wanted = vec![0u8; 5 * CHUNK + 3 * PAGE];
        for at in [0, PAGE + 7, 2 * CHUNK - 1, 5 * CHUNK + 3 * PAGE - 1] {
            wanted[at] = 9;
        }
        let mut had = vec![0u8; wanted.len()];
        had[3 * CHUNK..3 * CHUNK + 900].fill(5);
        std::fs::write(named("from"), &wanted).unwrap();
        std::fs::write(named("to"), &had).unwrap();
        let said = rewrite(&[named("from"), named("to")]).unwrap();
        assert_eq!(std::fs::read(named("to")).unwrap(), wanted);
        assert!(said.contains(&format!("\"bytes_written\":{}", 5 * PAGE)), "{said}");
        std::fs::write(named("small"), &had[PAGE..]).unwrap();
        assert!(rewrite(&[named("from"), named("small")]).is_err());
        std::fs::remove_dir_all(folder).unwrap();
    }
}
