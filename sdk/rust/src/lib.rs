//! Nobody from Rust: it runs the `nobody` command where virtax runs, and reads its JSON.
//!
//! ```no_run
//! let nobody = nobody_client::Nobody::new("nobody");
//! let made = nobody.make("privacy.yaml".as_ref())?;
//! if made.released {
//!     let machine = nobody.open(&made.proof)?;
//!     // ... use machine.opened, which is sealed ...
//!     nobody.close(&machine.job)?;
//! }
//! # Ok::<(), nobody_client::Error>(())
//! ```

use serde::{de::DeserializeOwned, Deserialize};
use std::ffi::{OsStr, OsString};
use std::path::{Path, PathBuf};
use std::process::Command;

/// How the command ended, when it was not with success.
#[derive(Debug)]
pub enum Error {
    /// It could not be started, or said something that is not its JSON.
    Broken(String),
    /// 1: refused. The reason is its own.
    Refused(String),
    /// 3: inconclusive, expired or revoked. It is not a yes.
    Inconclusive(String),
    /// 2: the command was used wrongly.
    Usage(String),
}

impl std::fmt::Display for Error {
    fn fmt(&self, out: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Broken(why) => write!(out, "nobody did not answer: {why}"),
            Self::Refused(why) => write!(out, "refused: {why}"),
            Self::Inconclusive(why) => write!(out, "inconclusive: {why}"),
            Self::Usage(why) => write!(out, "used wrongly: {why}"),
        }
    }
}

impl std::error::Error for Error {}

#[derive(Debug, Deserialize)]
pub struct Made {
    pub job: String,
    pub result: String,
    pub released: bool,
    /// The signed file.
    pub proof: PathBuf,
}

#[derive(Debug, Deserialize)]
pub struct Opened {
    /// The machine.
    pub opened: String,
    /// What `close` wants.
    pub job: String,
}

#[derive(Debug, Deserialize)]
pub struct Verdict {
    pub genuine: bool,
    pub release: bool,
    pub why: Vec<String>,
}

pub struct Nobody {
    command: OsString,
    before: Vec<OsString>,
}

impl Nobody {
    pub fn new(command: impl Into<OsString>) -> Self {
        Self { command: command.into(), before: Vec::new() }
    }

    /// Something that goes before every command, such as `--programs` and its folder.
    pub fn arg(mut self, one: impl Into<OsString>) -> Self {
        self.before.push(one.into());
        self
    }

    fn run<T: DeserializeOwned>(&self, what: &[&OsStr]) -> Result<T, Error> {
        let done = Command::new(&self.command).args(&self.before).arg("--json").args(what).output().map_err(|e| Error::Broken(e.to_string()))?;
        let said: serde_json::Value = serde_json::from_slice(&done.stdout).unwrap_or_default();
        let last = String::from_utf8_lossy(&done.stderr).trim().lines().last().unwrap_or("it said nothing").to_owned();
        let why = match &said["why"] {
            serde_json::Value::String(why) => why.clone(),
            serde_json::Value::Array(all) => all.iter().filter_map(|w| w.as_str()).collect::<Vec<_>>().join("; "),
            _ => last,
        };
        match done.status.code() {
            Some(0) => serde_json::from_value(said).map_err(|e| Error::Broken(e.to_string())),
            Some(1) => Err(Error::Refused(why)),
            Some(2) => Err(Error::Usage(why)),
            Some(3) => Err(Error::Inconclusive(why)),
            _ => Err(Error::Broken(why)),
        }
    }

    /// A whole job. It takes minutes. `Ok` only when the copy was released.
    pub fn make(&self, policy: &Path) -> Result<Made, Error> {
        self.run(&["make".as_ref(), "--policy".as_ref(), policy.as_ref()])
    }

    pub fn verify(&self, proof: &Path) -> Result<Verdict, Error> {
        self.run(&["proof".as_ref(), "verify".as_ref(), proof.as_ref()])
    }

    /// Reads the copy again and starts a sealed machine from it.
    pub fn open(&self, proof: &Path) -> Result<Opened, Error> {
        self.run(&["open".as_ref(), proof.as_ref()])
    }

    pub fn close(&self, job: &str) -> Result<(), Error> {
        self.run::<serde_json::Value>(&["close".as_ref(), job.as_ref()]).map(drop)
    }

    pub fn revoke(&self, job: &str) -> Result<(), Error> {
        self.run::<serde_json::Value>(&["revoke".as_ref(), job.as_ref()]).map(drop)
    }
}

#[cfg(all(test, unix))]
mod tests {
    use super::*;

    /// A shell in place of the command, that says SAID and ends with CODE.
    fn nobody(said: &str, code: u8) -> Nobody {
        Nobody::new("sh").arg("-c").arg(format!("echo '{said}'; echo last >&2; exit {code}"))
    }

    #[test]
    fn a_release_is_read_and_anything_else_is_an_error() {
        let said = r#"{"job": "job-0123456789", "result": "verified", "released": true, "proof": "/a.proof", "more": 1}"#;
        assert!(nobody(said, 0).make("p".as_ref()).unwrap().released);
        assert!(matches!(nobody(r#"{"why": "a value is left"}"#, 1).make("p".as_ref()), Err(Error::Refused(why)) if why == "a value is left"));
        assert!(matches!(nobody(r#"{"why": ["old", "revoked"]}"#, 3).verify("p".as_ref()), Err(Error::Inconclusive(why)) if why == "old; revoked"));
        assert!(matches!(nobody("", 2).close("job"), Err(Error::Usage(why)) if why == "last"));
        assert!(matches!(nobody("not JSON", 0).open("p".as_ref()), Err(Error::Broken(_))));
        assert!(matches!(Nobody::new("/no/such").close("job"), Err(Error::Broken(_))));
    }
}
