//! Virtax's host module, read only: its list of memory regions and its read of one as the machine sees it.
//!
//! The structures are the module's ABI, number 2 (worker/kernel/c/abi.h and zig/abi.zig in virtax). Only the two calls
//! that change nothing are here. The control device is root's alone.

use std::fs::File;
use std::io;
use std::os::fd::AsRawFd;

pub const CONTROL: &str = "/dev/virtax-control";
pub const PAGE: usize = 4096;
const NAME: usize = 64;

#[repr(C)]
struct Read {
    region: [u8; NAME],
    from: u64,
    size: u64,
    buffer: u64,
    zeros: u64,
    capacity: u64,
    count: u64,
    failure: u32,
    reserved: u32,
}

#[repr(C)]
#[derive(Clone, Copy)]
struct Listed {
    region: [u8; NAME],
    own: [u8; NAME],
    memory: [u8; NAME],
    size: u64,
    held: u64,
    away: u64,
    taken: u32,
    mapped: u32,
}

#[repr(C)]
struct Regions {
    entries: u64,
    capacity: u64,
    from: u64,
    count: u64,
    total: u64,
}

#[repr(C)]
#[derive(Clone, Copy, Default)]
struct Pages {
    from: u64,
    size: u64,
}

const fn read_write(number: u64, size: usize) -> u64 {
    (3 << 30) | ((size as u64) << 16) | ((b'x' as u64) << 8) | number
}

#[derive(Clone, Debug, serde::Serialize)]
pub struct Region {
    pub name: String,
    /// The region's own layer, above the ones it shares.
    pub own: String,
    pub memory: String,
    pub size: u64,
}

pub struct Module(File);

fn text(name: &[u8; NAME]) -> String {
    let end = name.iter().position(|&b| b == 0).unwrap_or(NAME);
    String::from_utf8_lossy(&name[..end]).into_owned()
}

impl Module {
    pub fn open() -> io::Result<Module> {
        Ok(Module(File::options().read(true).write(true).open(CONTROL)?))
    }

    fn call<T>(&self, number: u64, argument: &mut T) -> io::Result<()> {
        let command = read_write(number, std::mem::size_of::<T>());
        // SAFETY: `argument` is the structure the module's ABI gives this call, and lives until it returns.
        let answer = unsafe { libc::ioctl(self.0.as_raw_fd(), command as _, argument as *mut T) };
        if answer < 0 { Err(io::Error::last_os_error()) } else { Ok(()) }
    }

    pub fn regions(&self) -> io::Result<Vec<Region>> {
        // SAFETY: every field is an integer or an array of them, for which zeros are a value.
        let mut entries: Vec<Listed> = vec![unsafe { std::mem::zeroed() }; 1024];
        let mut out = Vec::new();
        loop {
            let mut ask = Regions {
                entries: entries.as_mut_ptr() as u64,
                capacity: entries.len() as u64,
                from: out.len() as u64,
                count: 0,
                total: 0,
            };
            self.call(16, &mut ask)?;
            out.extend(entries[..ask.count as usize].iter().map(|e| Region {
                name: text(&e.region),
                own: text(&e.own),
                memory: text(&e.memory),
                size: e.size,
            }));
            if ask.count == 0 || out.len() as u64 >= ask.total {
                return Ok(out);
            }
        }
    }

    /// Reads `into.len()` bytes of the region from `from`, both whole pages.
    pub fn read(&self, region: &str, from: u64, into: &mut [u8]) -> io::Result<()> {
        let mut name = [0u8; NAME];
        if region.len() >= NAME {
            return Err(io::Error::other("the region's name is too long"));
        }
        name[..region.len()].copy_from_slice(region.as_bytes());
        // Runs of zeros are only named, never copied, so the buffer must be zeros already where they lie.
        into.fill(0);
        let mut zeros = vec![Pages::default(); into.len() / PAGE + 1];
        let mut ask = Read {
            region: name,
            from,
            size: into.len() as u64,
            buffer: into.as_mut_ptr() as u64,
            zeros: zeros.as_mut_ptr() as u64,
            capacity: zeros.len() as u64,
            count: 0,
            failure: 0,
            reserved: 0,
        };
        self.call(14, &mut ask)?;
        match ask.failure {
            0 => Ok(()),
            code => Err(io::Error::other(format!("virtax's module refused the read, failure {code}"))),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_structures_are_the_abi_s_size() {
        assert_eq!(std::mem::size_of::<Read>(), 120);
        assert_eq!(std::mem::size_of::<Listed>(), 224);
        assert_eq!(std::mem::size_of::<Regions>(), 40);
    }
}
