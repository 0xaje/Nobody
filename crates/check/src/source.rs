//! What is read: a machine's memory through virtax's module, or a disk or image as a file.

use crate::module::{Module, PAGE};
use std::fs::File;
use std::io::{self, Seek, SeekFrom};
use std::os::unix::fs::FileExt;

pub trait Source: Sync {
    /// In bytes, a whole number of pages.
    fn size(&self) -> u64;
    /// Fills `into` from `from`, both whole pages. An error means nothing of it may be trusted.
    fn read(&self, from: u64, into: &mut [u8]) -> io::Result<()>;
}

pub struct Memory {
    pub module: Module,
    pub region: String,
    pub size: u64,
}

impl Source for Memory {
    fn size(&self) -> u64 {
        self.size
    }
    fn read(&self, from: u64, into: &mut [u8]) -> io::Result<()> {
        self.module.read(&self.region, from, into)
    }
}

pub struct Image {
    file: File,
    size: u64,
    whole: u64,
}

impl Image {
    pub fn open(path: &str) -> io::Result<Image> {
        let mut file = File::open(path)?;
        // Seeking gives a block device's size too, where metadata says 0.
        let size = file.seek(SeekFrom::End(0))?;
        Ok(Image { file, size, whole: size.div_ceil(PAGE as u64) * PAGE as u64 })
    }
}

impl Source for Image {
    fn size(&self) -> u64 {
        self.whole
    }
    fn read(&self, from: u64, into: &mut [u8]) -> io::Result<()> {
        let there = self.size.saturating_sub(from).min(into.len() as u64) as usize;
        self.file.read_exact_at(&mut into[..there], from)?;
        into[there..].fill(0);
        Ok(())
    }
}

/// Bytes held in memory, with pages that can be made to fail: for the tests.
#[cfg(test)]
pub struct Held {
    pub bytes: Vec<u8>,
    pub fails: Vec<u64>,
}

#[cfg(test)]
impl Source for Held {
    fn size(&self) -> u64 {
        self.bytes.len() as u64
    }
    fn read(&self, from: u64, into: &mut [u8]) -> io::Result<()> {
        let pages = from / PAGE as u64..(from + into.len() as u64) / PAGE as u64;
        if self.fails.iter().any(|page| pages.contains(page)) {
            return Err(io::Error::other("this page fails"));
        }
        into.copy_from_slice(&self.bytes[from as usize..from as usize + into.len()]);
        Ok(())
    }
}
