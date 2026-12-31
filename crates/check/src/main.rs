//! nobody-check: reads a machine's memory or disk from outside and looks for listed values.
//!
//!   nobody-check regions                    lists the memory regions virtax's module holds
//!   nobody-check memory REGION  < VALUES    checks one region
//!   nobody-check occupied REGION            writes one bit for each page, set where the page is not all zeros
//!   nobody-check disk PATH      < VALUES    checks a disk, an image or an exported memory layer
//!   nobody-check digest memory REGION      one digest of all it holds, as the checks give it too
//!   nobody-check digest disk PATH
//!   nobody-check same A B                  whether two disks hold the same, byte for byte
//!
//! It answers one JSON object. Exit codes: 0 clean, 1 something was found, 3 inconclusive, 2 it could not run.

mod digest;
mod forms;
mod module;
mod same;
mod scan;
mod source;
mod tables;

use forms::Needles;
use module::Module;
use scan::{Asked, Told};
use serde::Serialize;
use source::{Image, Memory, Source};
use std::process::ExitCode;
use std::time::Instant;

#[derive(Serialize)]
struct Answer {
    tool: &'static str,
    version: &'static str,
    source: String,
    result: &'static str,
    why: Vec<String>,
    seconds: f64,
    #[serde(flatten)]
    told: Told,
    not_checked: Vec<String>,
}

fn main() -> ExitCode {
    match answer() {
        Ok(code) => code,
        Err(why) => {
            eprintln!("nobody-check: {why}");
            ExitCode::from(2)
        }
    }
}

fn answer() -> Result<ExitCode, String> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let args: Vec<&str> = args.iter().map(String::as_str).collect();
    let module = || Module::open().map_err(|e| format!("opening {}: {e}", module::CONTROL));
    match args[..] {
        ["regions"] => {
            let regions = module()?.regions().map_err(|e| format!("listing regions: {e}"))?;
            println!("{}", serde_json::to_string_pretty(&regions).map_err(|e| e.to_string())?);
            Ok(ExitCode::SUCCESS)
        }
        ["memory", name] => {
            let module = module()?;
            let regions = module.regions().map_err(|e| format!("listing regions: {e}"))?;
            let region = regions.into_iter().find(|r| r.name == name).ok_or(format!("no region is named {name}"))?;
            check(&Memory { module, region: region.name, size: region.size }, format!("memory {name}"), true)
        }
        ["occupied", name] => {
            let module = module()?;
            let regions = module.regions().map_err(|e| format!("listing regions: {e}"))?;
            let region = regions.into_iter().find(|r| r.name == name).ok_or(format!("no region is named {name}"))?;
            let bits = scan::occupied(&Memory { module, region: region.name, size: region.size });
            std::io::Write::write_all(&mut std::io::stdout(), &bits).map_err(|e| format!("writing the map: {e}"))?;
            Ok(ExitCode::SUCCESS)
        }
        ["disk", path] => {
            let image = Image::open(path).map_err(|e| format!("opening {path}: {e}"))?;
            check(&image, format!("disk {path}"), false)
        }
        ["digest", "memory", name] => {
            let module = module()?;
            let regions = module.regions().map_err(|e| format!("listing regions: {e}"))?;
            let region = regions.into_iter().find(|r| r.name == name).ok_or(format!("no region is named {name}"))?;
            digest_of(&Memory { module, region: region.name, size: region.size })
        }
        ["digest", "disk", path] => digest_of(&Image::open(path).map_err(|e| format!("opening {path}: {e}"))?),
        ["same", one, other] => {
            let open = |path: &str| Image::open(path).map_err(|e| format!("opening {path}: {e}"));
            let told = same::compare(&open(one)?, &open(other)?);
            println!("{}", serde_json::to_string_pretty(&told).map_err(|e| e.to_string())?);
            Ok(ExitCode::from(told.code()))
        }
        _ => Err("usage: nobody-check regions | memory REGION | occupied REGION | disk PATH | digest memory REGION | digest disk PATH | same A B   (values on standard input)".into()),
    }
}

fn threads() -> usize {
    std::thread::available_parallelism().map_or(1, |n| n.get().min(8))
}

fn digest_of(source: &dyn Source) -> Result<ExitCode, String> {
    let digest = digest::of(source, threads());
    println!("{}", serde_json::json!({ "bytes": source.size(), "digest": digest }));
    Ok(ExitCode::from(if digest.is_some() { 0 } else { 3 }))
}

fn check(source: &dyn Source, name: String, memory: bool) -> Result<ExitCode, String> {
    let needles = Needles::new(forms::read(std::io::stdin().lock())?);
    let began = Instant::now();
    let told = scan::run(source, &needles, &Asked { threads: threads(), memory, most_findings: 200 })?;

    let mut why = Vec::new();
    if told.pages_failed > 0 {
        why.push(format!("{} pages could not be read", told.pages_failed));
    }
    if told.splits_unresolved > 0 {
        why.push(format!("{} values may be split across pages whose order is not known", told.splits_unresolved));
    }
    if memory && told.address_spaces == 0 {
        why.push("no address space was found in the memory, so values across pages cannot be ruled out".into());
    }
    let mut not_checked = vec!["compressed data".to_owned(), "encrypted data".to_owned()];
    if told.values_too_short > 0 {
        not_checked.push(format!(
            "{} values shorter than {} bytes, which also occur in ordinary code",
            told.values_too_short,
            forms::SHORTEST
        ));
    }
    if told.splits_faint > 0 {
        not_checked.push(format!("{} short fragments at page edges that chance also explains", told.splits_faint));
    }
    let (result, code) = if told.matches > 0 {
        why.insert(0, format!("{} matches of listed values", told.matches));
        ("found", 1)
    } else if !why.is_empty() {
        ("inconclusive", 3)
    } else {
        ("clean", 0)
    };
    let seconds = began.elapsed().as_secs_f64();
    let version = env!("CARGO_PKG_VERSION");
    let answer =
        Answer { tool: "nobody-check", version, source: name, result, why, seconds, told, not_checked };
    println!("{}", serde_json::to_string_pretty(&answer).map_err(|e| e.to_string())?);
    Ok(ExitCode::from(code))
}
