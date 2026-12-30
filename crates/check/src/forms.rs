//! The listed values and the forms each one is searched in.
//!
//! Values arrive on standard input, one JSON object a line, and are never printed: a finding names a value by the
//! opaque id the controller gave it.

use base64::engine::general_purpose::{STANDARD_NO_PAD, URL_SAFE_NO_PAD};
use base64::Engine;
use serde::Deserialize;
use std::collections::HashSet;
use std::io::BufRead;

/// Shorter values also occur in ordinary code, so raw memory is not searched for them. They are counted and reported.
pub const SHORTEST: usize = 6;

#[derive(Deserialize)]
struct Line {
    id: String,
    kind: String,
    /// The value's bytes in standard base64.
    value: String,
}

pub struct Value {
    pub id: String,
    pub kind: String,
    pub bytes: Vec<u8>,
}

/// One byte string to look for, and what it stands for.
#[derive(Clone)]
pub struct Needle {
    pub value: usize,
    pub form: &'static str,
    pub bytes: Vec<u8>,
}

pub struct Needles {
    pub values: Vec<Value>,
    /// Compared byte for byte.
    pub exact: Vec<Needle>,
    /// Compared without regard to ASCII letter case; stored in lower case.
    pub folded: Vec<Needle>,
    pub too_short: usize,
}

pub fn read(input: impl BufRead) -> Result<Vec<Value>, String> {
    let mut values = Vec::new();
    for (number, line) in input.lines().enumerate() {
        let line = line.map_err(|e| format!("reading the values: {e}"))?;
        if line.trim().is_empty() {
            continue;
        }
        // serde's own message can quote the input, so it is not passed on.
        let said: Line =
            serde_json::from_str(&line).map_err(|_| format!("value line {} is not valid", number + 1))?;
        let bytes = base64::engine::general_purpose::STANDARD
            .decode(&said.value)
            .map_err(|_| format!("value line {} is not base64", number + 1))?;
        values.push(Value { id: said.id, kind: said.kind, bytes });
    }
    if values.is_empty() {
        return Err("no values were given, so nothing would be checked".into());
    }
    Ok(values)
}

impl Needles {
    pub fn new(values: Vec<Value>) -> Needles {
        let mut made = Needles { values, exact: Vec::new(), folded: Vec::new(), too_short: 0 };
        let mut seen: HashSet<(bool, Vec<u8>)> = HashSet::new();
        for index in 0..made.values.len() {
            let bytes = made.values[index].bytes.clone();
            if bytes.len() < SHORTEST {
                made.too_short += 1;
                continue;
            }
            let folds = made.values[index].kind == "email";
            for (form, form_bytes, fold) in forms(&bytes, folds) {
                let form_bytes = if fold { form_bytes.to_ascii_lowercase() } else { form_bytes };
                if form_bytes.len() < SHORTEST || !seen.insert((fold, form_bytes.clone())) {
                    continue;
                }
                let needle = Needle { value: index, form, bytes: form_bytes };
                if fold {
                    made.folded.push(needle);
                } else {
                    made.exact.push(needle);
                }
            }
        }
        made
    }

    pub fn longest(&self) -> usize {
        self.exact.iter().chain(&self.folded).map(|n| n.bytes.len()).max().unwrap_or(0)
    }
}

/// Every form of one value: its name, its bytes, and whether letter case is ignored.
fn forms(bytes: &[u8], folds: bool) -> Vec<(&'static str, Vec<u8>, bool)> {
    let mut out = vec![("utf-8", bytes.to_vec(), folds)];
    if let Ok(text) = std::str::from_utf8(bytes) {
        out.push(("utf-16le", text.encode_utf16().flat_map(u16::to_le_bytes).collect(), folds));
        out.push(("utf-16be", text.encode_utf16().flat_map(u16::to_be_bytes).collect(), folds));
        out.push(("json", json(text, false).into_bytes(), folds));
        // The digits of \u escapes come in either letter case. Without any, this is the form before it.
        if !text.is_ascii() {
            out.push(("json", json(text, true).into_bytes(), true));
        }
    }
    // The cleaner's kernel module is given the values like this. No copy of its list may be left behind either.
    out.push(("inverted", bytes.iter().map(|b| !b).collect(), false));
    // Hexadecimal digits are the same value in either letter case.
    out.push(("hex", bytes.iter().flat_map(|b| format!("{b:02x}").into_bytes()).collect(), true));
    out.push(("url", url(bytes, false).into_bytes(), folds));
    out.push(("url", url(bytes, true).into_bytes(), folds));
    for shift in 0..3 {
        out.push(("base64", aligned(&STANDARD_NO_PAD, bytes, shift), false));
        out.push(("base64", aligned(&URL_SAFE_NO_PAD, bytes, shift), false));
    }
    out
}

/// The base64 characters that depend on the value alone when `shift` unknown bytes come before it in its group of
/// three, whatever comes before and after.
fn aligned(engine: &impl Engine, bytes: &[u8], shift: usize) -> Vec<u8> {
    let mut padded = vec![0u8; shift];
    padded.extend_from_slice(bytes);
    let text = engine.encode(&padded).into_bytes();
    let first = (shift * 8).div_ceil(6);
    let last = padded.len() * 8 / 6;
    text[first..last].to_vec()
}

fn url(bytes: &[u8], plus: bool) -> String {
    let mut out = String::new();
    for &b in bytes {
        match b {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'_' | b'.' | b'~' => out.push(b as char),
            b' ' if plus => out.push('+'),
            _ => out.push_str(&format!("%{b:02X}")),
        }
    }
    out
}

fn json(text: &str, ascii: bool) -> String {
    let quoted = serde_json::to_string(text).unwrap_or_default();
    let inner = quoted.get(1..quoted.len().saturating_sub(1)).unwrap_or("");
    if !ascii {
        return inner.to_owned();
    }
    let mut out = String::new();
    for c in inner.chars() {
        if c.is_ascii() {
            out.push(c);
        } else {
            for unit in c.encode_utf16(&mut [0; 2]) {
                out.push_str(&format!("\\u{unit:04x}"));
            }
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn base64_is_found_at_every_alignment() {
        let value = b"amara.nwosu@example.test";
        for before in 0..7 {
            for after in 0..4 {
                let mut whole = vec![b'x'; before];
                whole.extend_from_slice(value);
                whole.extend(vec![b'y'; after]);
                let text = STANDARD_NO_PAD.encode(&whole).into_bytes();
                let hit = (0..3).any(|s| {
                    let n = aligned(&STANDARD_NO_PAD, value, s);
                    text.windows(n.len()).any(|w| w == n)
                });
                assert!(hit, "{before} before, {after} after");
            }
        }
    }

    #[test]
    fn a_short_value_is_counted_not_searched() {
        let made = Needles::new(vec![Value { id: "v1".into(), kind: "name".into(), bytes: b"Ada".to_vec() }]);
        assert_eq!((made.too_short, made.exact.len(), made.folded.len()), (1, 0, 0));
    }

    #[test]
    fn no_values_is_a_failure() {
        assert!(read(&b"\n"[..]).is_err());
    }

    #[test]
    fn a_bad_line_does_not_repeat_its_text() {
        let said = read(&b"{\"id\":\"a\",\"kind\":\"email\",\"value\":\"secret@@\"}\n"[..]).err().unwrap();
        assert!(!said.contains("secret"));
    }
}
