//! nobody-sever: gives a copy's memory a layer of its own. Run as root on the worker's host. It says nothing about what
//! the memory holds: `nobody-check` reads it again afterwards.
//!
//!   nobody-sever chain MACHINE   the layers under the machine's memory, lowest first, as virtax's worker has them
//!   nobody-sever memory MACHINE  merges all of them into one new layer, and leaves the old ones to whoever uses them
//!   nobody-sever hold MACHINE JOB  a region of our own over those layers, to read what the point it was made from holds
//!   nobody-sever let-go REGION OWN  removes that region again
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

#[repr(C)]
struct Create {
    size: u64,
    depth: u32,
    failure: u32,
    over: [Name; MOST_LAYERS],
    own: Name,
    missing: Name,
    region: Region,
}

/// Remove (a region) and Forget (a layer) have one form.
#[repr(C)]
struct Gone {
    name: Name,
    failure: u32,
    reserved: u32,
}

const OURS: &str = "nobody-look.";
const USAGE: &str = "usage: nobody-sever chain | memory MACHINE, hold MACHINE JOB, or let-go REGION OWN";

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
    if let [what, region, own] = &args[..] {
        if what == "let-go" && own.starts_with(OURS) {
            return let_go(region, own);
        }
    }
    let (what, machine, job) = match &args[..] {
        [what, machine] if what != "hold" => (what, machine, ""),
        [what, machine, job] if what == "hold" && plain(job) => (what, machine, job.as_str()),
        _ => return Err(USAGE.into()),
    };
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
        "hold" => {
            let size = find(&held, machine).and_then(|m| m.get("regions").unwrap_or(m).get(0)?.get("size")?.as_u64());
            hold(size.ok_or("the region has no size")?, &under, job)
        }
        _ => Err(USAGE.into()),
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

fn call<T>(number: u64, ask: &mut T) -> Result<(), String> {
    let control = File::options().read(true).write(true).open(CONTROL).map_err(|e| format!("opening {CONTROL}: {e}"))?;
    let command = (3u64 << 30) | ((std::mem::size_of::<T>() as u64) << 16) | ((b'x' as u64) << 8) | number;
    // SAFETY: `ask` is the structure the module's ABI gives this call, and lives until it returns.
    let done = unsafe { libc::ioctl(control.as_raw_fd(), command as _, ask as *mut T) };
    if done < 0 {
        return Err(format!("the module's call {number} failed: {}", std::io::Error::last_os_error()));
    }
    Ok(())
}

/// The job is part of the layer's name, so that what a crash leaves behind can be found by it.
fn plain(job: &str) -> bool {
    (1..=32).contains(&job.len()) && job.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-')
}

fn hold(size: u64, under: &[String], job: &str) -> Result<String, String> {
    if under.is_empty() || under.len() > MOST_LAYERS {
        return Err(format!("{} layers cannot be read together", under.len()));
    }
    let now = SystemTime::now().duration_since(UNIX_EPOCH).map_err(|e| e.to_string())?.as_nanos();
    let own = format!("{OURS}{job}.{now:x}");
    // SAFETY: every field is an integer or an array of them, for which zeros are a value.
    let mut ask: Box<Create> = Box::new(unsafe { std::mem::zeroed() });
    (ask.size, ask.depth, ask.own) = (size, under.len() as u32, name(&own)?);
    for (to, from) in ask.over.iter_mut().zip(under) {
        *to = name(from)?;
    }
    call(2, &mut *ask)?;
    if ask.failure != 0 {
        return Err(format!("the module made no region over the layers, failure {}", ask.failure));
    }
    Ok(serde_json::json!({ "region": text(&ask.region.name), "own": own }).to_string())
}

fn let_go(region: &str, own: &str) -> Result<String, String> {
    for (number, what) in [(9, region), (10, own)] {
        let mut ask = Gone { name: name(what)?, failure: 0, reserved: 0 };
        call(number, &mut ask)?;
        // Removing the region may forget its own layer with it: 1 then says that there is no such layer.
        if ask.failure != 0 && number == 9 {
            return Err(format!("the module did not remove the region, failure {}", ask.failure));
        }
    }
    Ok(serde_json::json!({ "gone": region }).to_string())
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
    call(13, &mut *ask)?;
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
        assert_eq!(std::mem::size_of::<Create>(), 16 + 66 * 64 + 64 + 16 + 64 * 72);
        assert_eq!(std::mem::size_of::<Gone>(), 72);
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
