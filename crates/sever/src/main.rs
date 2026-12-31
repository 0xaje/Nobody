//! nobody-sever: gives a copy's memory a layer of its own. Run as root on the worker's host. It says nothing about what
//! the memory holds: `nobody-check` reads it again afterwards.
//!
//!   nobody-sever chain MACHINE   the layers under the machine's memory, lowest first, as virtax's worker has them
//!   nobody-sever memory MACHINE  merges all of them into one new layer, and leaves the old ones to whoever uses them
//!
//! The worker itself does not merge layers that another machine uses. Its module does, and the worker takes the chain
//! from the module when it starts. So it has to be restarted after a merge, which leaves the machines running.

use serde_json::Value;
use std::fs::File;
use std::os::fd::AsRawFd;
use std::process::ExitCode;
use std::time::{SystemTime, UNIX_EPOCH};

const CONTROL: &str = "/dev/virtax-control";
const HELD: &str = "/var/lib/virtax/worker/held.json";
const NAME: usize = 64;
const MOST_LAYERS: usize = 64;

type Name = [u8; NAME];

#[repr(C)]
struct Layer {
    name: Name,
    is: u32,
    reserved: u32,
}

#[repr(C)]
struct Region {
    name: Name,
    size: u64,
    depth: u32,
    reserved: u32,
    chain: [Layer; MOST_LAYERS],
}

/// The module's ABI, number 2: worker/kernel/c/abi.h in virtax.
#[repr(C)]
struct Merge {
    failure: u32,
    count: u32,
    layers: [Name; MOST_LAYERS],
    merged: Name,
    missing: Name,
    region: Region,
}

fn main() -> ExitCode {
    match answer() {
        Ok(said) => {
            println!("{said}");
            ExitCode::SUCCESS
        }
        Err(why) => {
            eprintln!("nobody-sever: {why}");
            ExitCode::FAILURE
        }
    }
}

fn answer() -> Result<String, String> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let [what, machine] = &args[..] else { return Err("usage: nobody-sever chain | memory MACHINE".into()) };
    let text = std::fs::read(HELD).map_err(|e| format!("reading {HELD}: {e}"))?;
    let held: Value = serde_json::from_slice(&text).map_err(|e| format!("{HELD}: {e}"))?;
    let (region, under) = only_region(&held, machine)?;
    match what.as_str() {
        "chain" => Ok(serde_json::json!({ "region": region, "under": under }).to_string()),
        "memory" => {
            let now = SystemTime::now().duration_since(UNIX_EPOCH).map_err(|e| e.to_string())?.as_nanos();
            let merged = format!("{machine}.{now:x}");
            let chain = merge(&region, &under, &merged)?;
            // What lies above the merged layer is the machine's own, which it writes to.
            if chain.len() != 2 || chain[0] != merged {
                return Err(format!("the merge left {} layers, not the merged one and the machine's own", chain.len()));
            }
            Ok(serde_json::json!({ "merged": merged, "layers": under.len() }).to_string())
        }
        _ => Err("usage: nobody-sever chain | memory MACHINE".into()),
    }
}

/// The machine's one region and the layers under it. More than one region is refused, not passed over.
fn only_region(held: &Value, machine: &str) -> Result<(String, Vec<String>), String> {
    let found = find(held, machine).ok_or(format!("this worker holds no machine {machine}"))?;
    let regions = found.get("regions").unwrap_or(found).as_array().ok_or("the worker's record has another form")?;
    let [region] = &regions[..] else { return Err(format!("the machine has {} memory regions, not one", regions.len())) };
    let name = region["name"].as_str().ok_or("the region has no name")?;
    let under = region["under"].as_array().ok_or("the region has no layers")?;
    let under: Option<Vec<String>> = under.iter().map(|l| l.as_str().map(str::to_owned)).collect();
    Ok((name.to_owned(), under.ok_or("a layer has no name")?))
}

fn find<'a>(value: &'a Value, key: &str) -> Option<&'a Value> {
    match value {
        Value::Object(map) => map.get(key).filter(|v| v.is_object() || v.is_array()).or_else(|| map.values().find_map(|v| find(v, key))),
        Value::Array(list) => list.iter().find_map(|v| find(v, key)),
        _ => None,
    }
}

fn name(text: &str) -> Result<Name, String> {
    let mut name = [0; NAME];
    if text.is_empty() || text.len() >= NAME {
        return Err(format!("a name of {} bytes does not fit the module", text.len()));
    }
    name[..text.len()].copy_from_slice(text.as_bytes());
    Ok(name)
}

fn text(name: &Name) -> String {
    let end = name.iter().position(|&b| b == 0).unwrap_or(NAME);
    String::from_utf8_lossy(&name[..end]).into_owned()
}

fn merge(region: &str, under: &[String], merged: &str) -> Result<Vec<String>, String> {
    if under.is_empty() || under.len() > MOST_LAYERS {
        return Err(format!("{} layers cannot be merged", under.len()));
    }
    // SAFETY: every field is an integer or an array of them, for which zeros are a value.
    let mut ask: Box<Merge> = Box::new(unsafe { std::mem::zeroed() });
    ask.count = under.len() as u32;
    for (to, from) in ask.layers.iter_mut().zip(under) {
        *to = name(from)?;
    }
    ask.merged = name(merged)?;
    ask.region.name = name(region)?;
    let control = File::options().read(true).write(true).open(CONTROL).map_err(|e| format!("opening {CONTROL}: {e}"))?;
    let command = (3u64 << 30) | ((std::mem::size_of::<Merge>() as u64) << 16) | ((b'x' as u64) << 8) | 13;
    // SAFETY: `ask` is the structure the module's ABI gives this call, and lives until it returns.
    let done = unsafe { libc::ioctl(control.as_raw_fd(), command as _, &mut *ask as *mut Merge) };
    if done < 0 {
        return Err(format!("the module did not merge the layers: {}", std::io::Error::last_os_error()));
    }
    if ask.failure != 0 {
        return Err(format!("the module refused the merge, failure {}", ask.failure));
    }
    Ok(ask.region.chain.iter().take(ask.region.depth as usize).map(|l| text(&l.name)).collect())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_structure_is_the_abi_s_size() {
        assert_eq!(std::mem::size_of::<Merge>(), 8 + 64 * 64 + 2 * 64 + 64 + 16 + 64 * 72);
    }

    #[test]
    fn the_layers_are_read_from_the_worker_s_record_or_refused() {
        let region = |n: &str| serde_json::json!({ "name": n, "under": ["a.1", "b.2"], "own": "b.3" });
        let one = serde_json::json!({ "x": [{ "m1": { "regions": [region("r")] } }] });
        assert_eq!(only_region(&one, "m1").unwrap(), ("r".into(), vec!["a.1".into(), "b.2".into()]));
        assert!(only_region(&one, "m2").is_err());
        let two = serde_json::json!({ "m1": { "regions": [region("r"), region("s")] } });
        assert!(only_region(&two, "m1").is_err());
        assert!(only_region(&serde_json::json!({ "m1": { "regions": [{ "name": "r" }] } }), "m1").is_err());
        assert!(name(&"x".repeat(64)).is_err());
    }
}
