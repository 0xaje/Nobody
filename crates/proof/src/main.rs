//! nobody-proof: signs a job's evidence, and judges a signed one by itself.
//!
//!   nobody-proof key FILE                          makes a signing key in FILE, and FILE.pub, which others may have
//!   nobody-proof sign FILE < EVIDENCE > PROOF
//!   nobody-proof verify PROOF --trust PUB [--at SECONDS] [--revoked LIST] [--policy DIGEST]
//!
//! Exit codes of verify: 0 the copy may be released; 1 the file was changed or signed by another key; 3 it is genuine,
//! and the copy may not be released; 2 it could not run.
//!
//! A proof is the evidence as it was given, and one last line with the key and the signature, so that anyone can read
//! it. Every byte counts: the evidence is signed as bytes, and the last line has only one way to be written.

mod judge;

use ed25519_dalek::{Signature, Signer, SigningKey, VerifyingKey};
use std::fs;
use std::io::{Read, Write};
use std::os::unix::fs::OpenOptionsExt;
use std::process::ExitCode;
use std::time::{SystemTime, UNIX_EPOCH};

const MARK: &str = "nobody-proof-1 ed25519";
const PURPOSE: &[u8] = b"nobody-proof-1\0";

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let args: Vec<&str> = args.iter().map(String::as_str).collect();
    let done = match args[..] {
        ["key", file] => new_key(file).map(|()| ExitCode::SUCCESS),
        ["sign", file] => sign(file).map(|()| ExitCode::SUCCESS),
        ["verify", proof, ref rest @ ..] => verify(proof, rest),
        _ => Err("usage: nobody-proof key FILE | sign FILE | verify PROOF --trust PUB [--at SECONDS] [--revoked LIST] [--policy DIGEST]".into()),
    };
    done.unwrap_or_else(|why| {
        eprintln!("nobody-proof: {why}");
        ExitCode::from(2)
    })
}

fn new_key(file: &str) -> Result<(), String> {
    let mut seed = [0u8; 32];
    getrandom::getrandom(&mut seed).map_err(|e| format!("no random bytes: {e}"))?;
    let key = SigningKey::from_bytes(&seed);
    // Never over a key that is there: what it signed could not be told from a stranger's any more.
    let mut out = fs::File::options().write(true).create_new(true).mode(0o600).open(file).map_err(|e| format!("making {file}: {e}"))?;
    writeln!(out, "{}", hex(&seed)).map_err(|e| format!("writing {file}: {e}"))?;
    let public = format!("{file}.pub");
    fs::write(&public, format!("{}\n", hex(key.verifying_key().as_bytes()))).map_err(|e| format!("writing {public}: {e}"))
}

fn sign(file: &str) -> Result<(), String> {
    let text = fs::read_to_string(file).map_err(|e| format!("reading {file}: {e}"))?;
    let key = SigningKey::from_bytes(&unhex(text.trim()).ok_or(format!("{file} holds no key"))?);
    let mut evidence = String::new();
    std::io::stdin().read_to_string(&mut evidence).map_err(|e| format!("reading the evidence: {e}"))?;
    serde_json::from_str::<serde_json::Value>(&evidence).map_err(|e| format!("the evidence is not JSON: {e}"))?;
    print!("{}", seal(&key, evidence.trim_end()));
    Ok(())
}

fn seal(key: &SigningKey, evidence: &str) -> String {
    let signature = key.sign(&[PURPOSE, evidence.as_bytes()].concat());
    format!("{evidence}\n{MARK} {} {}\n", hex(key.verifying_key().as_bytes()), hex(&signature.to_bytes()))
}

/// The evidence, when the file is exactly what the trusted key signed.
fn open<'a>(proof: &'a [u8], trusted: &VerifyingKey) -> Result<&'a str, String> {
    let text = std::str::from_utf8(proof).map_err(|_| "it is not text")?;
    let (evidence, last) = text.strip_suffix('\n').and_then(|t| t.rsplit_once('\n')).ok_or("it has no signature")?;
    let words = last.strip_prefix(MARK).and_then(|l| l.strip_prefix(' ')).and_then(|l| l.split_once(' '));
    let (key, signature) = words.ok_or("its last line is not a signature")?;
    if unhex::<32>(key).ok_or("its key cannot be read")? != *trusted.as_bytes() {
        return Err("another key signed it than the one you trust".into());
    }
    let signature = Signature::from_bytes(&unhex(signature).ok_or("its signature cannot be read")?);
    // Strict: a signature has one form only.
    trusted
        .verify_strict(&[PURPOSE, evidence.as_bytes()].concat(), &signature)
        .map_err(|_| "it is not what was signed: something in it was changed")?;
    Ok(evidence)
}

fn verify(file: &str, options: &[&str]) -> Result<ExitCode, String> {
    let (mut trust, mut at, mut revoked, mut policy) = (None, None, String::new(), None);
    let mut rest = options.iter();
    while let Some(option) = rest.next() {
        let value = rest.next().ok_or(format!("{option} needs a value"))?;
        match *option {
            "--trust" => trust = Some(fs::read_to_string(value).map_err(|e| format!("reading {value}: {e}"))?),
            "--at" => at = Some(value.parse::<u64>().map_err(|_| "--at is a time in seconds since 1970")?),
            // Unreadable is no empty list: the copy might be on it.
            "--revoked" => revoked = fs::read_to_string(value).map_err(|e| format!("reading {value}: {e}"))?,
            "--policy" => policy = Some(*value),
            _ => return Err(format!("{option} is unknown")),
        }
    }
    let trust = trust.ok_or("--trust is needed: a signature says nothing without a key you trust")?;
    let trusted = VerifyingKey::from_bytes(&unhex(trust.trim()).ok_or("the trusted key cannot be read")?)
        .map_err(|_| "the trusted key is none")?;
    let proof = fs::read(file).map_err(|e| format!("reading {file}: {e}"))?;
    let now = match at {
        Some(at) => at,
        None => SystemTime::now().duration_since(UNIX_EPOCH).map_err(|e| e.to_string())?.as_secs(),
    };
    let evidence = match open(&proof, &trusted) {
        Ok(evidence) => evidence,
        Err(why) => {
            println!("{}", serde_json::json!({ "genuine": false, "release": false, "why": [why] }));
            return Ok(ExitCode::from(1));
        }
    };
    let said = judge::judge(evidence, now, &revoked, policy);
    println!("{}", serde_json::json!({ "genuine": true, "release": said.is_empty(), "why": said }));
    Ok(ExitCode::from(if said.is_empty() { 0 } else { 3 }))
}

fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

/// Exactly N bytes in small letters: a second way to write them would be a change nobody sees.
fn unhex<const N: usize>(text: &str) -> Option<[u8; N]> {
    if text.len() != 2 * N || !text.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f')) {
        return None;
    }
    let mut out = [0; N];
    for (at, byte) in out.iter_mut().enumerate() {
        *byte = u8::from_str_radix(&text[2 * at..2 * at + 2], 16).ok()?;
    }
    Some(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn changing_any_one_byte_breaks_a_proof() {
        let key = SigningKey::from_bytes(&[7; 32]);
        let proof = seal(&key, "{\n  \"result\": \"verified\"\n}").into_bytes();
        assert!(open(&proof, &key.verifying_key()).is_ok());
        for at in 0..proof.len() {
            for bit in 0..8 {
                let mut changed = proof.clone();
                changed[at] ^= 1 << bit;
                assert!(open(&changed, &key.verifying_key()).is_err(), "byte {at}, bit {bit}");
            }
            let mut shorter = proof.clone();
            shorter.remove(at);
            assert!(open(&shorter, &key.verifying_key()).is_err(), "without byte {at}");
            let mut longer = proof.clone();
            longer.insert(at, b' ');
            assert!(open(&longer, &key.verifying_key()).is_err(), "one more at {at}");
        }
        assert!(open(&[&proof[..], b"\n"].concat(), &key.verifying_key()).is_err());
        assert!(open(&proof, &SigningKey::from_bytes(&[8; 32]).verifying_key()).is_err());
    }
}
