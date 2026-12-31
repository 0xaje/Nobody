//! The files of MySQL's InnoDB are made of pages, and each has a checksum of what is in it. A page that is changed in place
//! gets a new one, if its old one was right (mysql/storage/innobase/buf/checksum.cc, fil0types.h).

use crate::swap::Swaps;
use std::fs::File;
use std::os::unix::fs::FileExt;
use std::path::{Path, PathBuf};

/// The size unless the server was made with another, which the engine refuses.
pub const PAGE: usize = 16384;

/// CRC-32C, eight bytes at a time.
fn crc(bytes: &[u8]) -> u32 {
    const TABLES: [[u32; 256]; 8] = {
        let mut out = [[0u32; 256]; 8];
        let mut at = 0;
        while at < 256 {
            let (mut value, mut bit) = (at as u32, 0);
            while bit < 8 {
                value = if value & 1 == 1 { value >> 1 ^ 0x82f6_3b78 } else { value >> 1 };
                bit += 1;
            }
            out[0][at] = value;
            at += 1;
        }
        let mut table = 1;
        while table < 8 {
            let mut at = 0;
            while at < 256 {
                out[table][at] = out[table - 1][at] >> 8 ^ out[0][(out[table - 1][at] & 255) as usize];
                at += 1;
            }
            table += 1;
        }
        out
    };
    let mut value = !0u32;
    let mut eights = bytes.chunks_exact(8);
    for eight in &mut eights {
        let mixed = u64::from_le_bytes(eight.try_into().unwrap()) ^ u64::from(value);
        value = (0..8).fold(0, |sum, n| sum ^ TABLES[7 - n][(mixed >> (8 * n) & 255) as usize]);
    }
    !eights.remainder().iter().fold(value, |sum, &b| sum >> 8 ^ TABLES[0][((sum ^ u32::from(b)) & 255) as usize])
}

fn sum(page: &[u8]) -> [u8; 4] {
    (crc(&page[4..26]) ^ crc(&page[38..PAGE - 8])).to_be_bytes()
}

fn empty(page: &[u8]) -> bool {
    page.iter().all(|b| *b == 0)
}

fn right(page: &[u8]) -> bool {
    let sum = sum(page);
    page[..4] == sum && page[PAGE - 8..PAGE - 4] == sum
}

/// Whether the file is InnoDB's: its first page has a checksum that is right, which chance does not make so. The file of
/// pages written twice can begin with any page, so it is known by its name.
pub fn is(path: &Path) -> bool {
    let length = std::fs::metadata(path).map_or(0, |about| about.len());
    if length == 0 || length % PAGE as u64 != 0 {
        return false;
    }
    let mut first = vec![0; PAGE];
    path.extension().is_some_and(|e| e == "dblwr")
        || File::open(path).and_then(|f| f.read_exact_at(&mut first, 0)).is_ok() && !empty(&first) && right(&first)
}

/// Replaces values page by page. Returns how many there were.
pub fn swap(path: &Path, swaps: &Swaps) -> std::io::Result<usize> {
    let file = File::options().read(true).write(true).open(path)?;
    let (mut page, mut count) = (vec![0; PAGE], 0);
    for number in 0..file.metadata()?.len() / PAGE as u64 {
        let place = number * PAGE as u64;
        file.read_exact_at(&mut page, place)?;
        let was_right = right(&page);
        let found = swaps.apply(&mut page, |_, _| ());
        if found == 0 {
            continue;
        }
        if was_right {
            let sum = sum(&page);
            page[..4].copy_from_slice(&sum);
            page[PAGE - 8..PAGE - 4].copy_from_slice(&sum);
        }
        file.write_all_at(&page, place)?;
        count += found;
    }
    page.fill(0);
    Ok(count)
}

/// Reads every page of the data folder's tables, and counts those whose checksum is wrong. Those written twice are only
/// ever read when a page of a table is broken, and are not counted.
pub fn check(folder: &str) -> Result<String, String> {
    let (mut files, mut pages, mut wrong) = (0, 0u64, 0);
    let mut folders = vec![PathBuf::from(folder)];
    let mut bytes = vec![0; PAGE];
    while let Some(folder) = folders.pop() {
        for entry in std::fs::read_dir(&folder).map_err(|e| format!("reading {}: {e}", folder.display()))?.flatten() {
            let path = entry.path();
            if entry.file_type().is_ok_and(|kind| kind.is_dir()) {
                folders.push(path);
                continue;
            }
            let name = entry.file_name().to_string_lossy().into_owned();
            let table = name.ends_with(".ibd") || name.ends_with(".ibu") || name.starts_with("ibdata") || name.starts_with("undo_");
            if !table {
                continue;
            }
            files += 1;
            let file = File::open(&path).map_err(|e| format!("opening {name}: {e}"))?;
            for number in 0..file.metadata().map_err(|e| e.to_string())?.len() / PAGE as u64 {
                file.read_exact_at(&mut bytes, number * PAGE as u64).map_err(|e| format!("reading {name}: {e}"))?;
                pages += 1;
                wrong += u64::from(!empty(&bytes) && !right(&bytes));
            }
        }
    }
    Ok(serde_json::json!({"files": files, "pages": pages, "wrong": wrong}).to_string())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::swap::Pair;

    fn made() -> Vec<u8> {
        let mut page = vec![0u8; PAGE];
        page[200..213].copy_from_slice(b"ada@shop.test");
        let sum = sum(&page);
        page[..4].copy_from_slice(&sum);
        page[PAGE - 8..PAGE - 4].copy_from_slice(&sum);
        page
    }

    #[test]
    fn the_checksum_is_crc_32c() {
        // The check value of the polynomial's definition, and lengths beside eight.
        assert_eq!(crc(b"123456789"), 0xe306_9283);
        assert_eq!(crc(&[0; 32]), 0x8a91_36aa);
        assert_eq!(crc(b""), 0);
    }

    #[test]
    fn a_changed_page_has_a_right_checksum_and_a_wrong_one_stays_wrong() {
        let folder = std::env::temp_dir().join(format!("nobody-{}-innodb", std::process::id()));
        std::fs::create_dir_all(&folder).unwrap();
        let path = folder.join("people.ibd");
        let mut wrong = made();
        wrong[PAGE / 2] = 1;
        std::fs::write(&path, [made(), wrong, vec![0; PAGE]].concat()).unwrap();
        let swaps = Swaps::new(&[Pair { from: b"ada@shop.test".to_vec(), to: b"eve@made.test".to_vec() }]).unwrap();
        assert!(is(&path));
        assert_eq!(swap(&path, &swaps).unwrap(), 2);
        let bytes = std::fs::read(&path).unwrap();
        assert!(right(&bytes[..PAGE]) && bytes[200..213] == *b"eve@made.test");
        assert!(!right(&bytes[PAGE..2 * PAGE]) && bytes[PAGE + 200..PAGE + 213] == *b"eve@made.test");
        let said: serde_json::Value = serde_json::from_str(&check(&folder.display().to_string()).unwrap()).unwrap();
        assert_eq!(said, serde_json::json!({"files": 1, "pages": 3, "wrong": 1}));
        std::fs::remove_dir_all(folder).unwrap();
    }
}
