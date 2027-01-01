//! nobody-standin LOG NAME=ADDRESS:PORT=mail|web...
//!
//! Inside a sealed copy, in place of the services that the app would reach outside: takes every mail and every web request,
//! answers that all is well, and sends nothing on. LOG gets one JSON object a line: when, which service, how much, and for a
//! web request its method and its path without what follows a question mark. What was sent is not kept.

use std::fs::{File, OpenOptions};
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{TcpListener, TcpStream};
use std::process::ExitCode;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

const LINE: u64 = 64 << 10;
const MOST: u64 = 64 << 20;
const AT_ONCE: usize = 64;

type Log = Arc<Mutex<File>>;

fn note(log: &Log, mut what: serde_json::Value) {
    what["at"] = SystemTime::now().duration_since(UNIX_EPOCH).map_or(0, |d| d.as_secs()).into();
    if let Ok(mut file) = log.lock() {
        let _ = file.write_all(format!("{what}\n").as_bytes());
    }
}

/// One line without its end. None when the other side is gone, or sends no end.
fn line(from: &mut impl BufRead) -> Option<String> {
    let mut said = Vec::new();
    from.take(LINE).read_until(b'\n', &mut said).ok()?;
    (said.last() == Some(&b'\n')).then(|| String::from_utf8_lossy(&said).trim_end().to_string())
}

fn mail(name: &str, from: &mut impl BufRead, to: &mut impl Write, log: &Log) -> Option<()> {
    let mut say = |text: &str| to.write_all(format!("{text}\r\n").as_bytes()).ok();
    say("220 nobody stand-in")?;
    let mut people = 0;
    loop {
        let said = line(from)?;
        let word = said.split_whitespace().next().unwrap_or("").to_ascii_uppercase();
        match word.as_str() {
            "EHLO" => say("250-nobody\r\n250-AUTH PLAIN LOGIN\r\n250 8BITMIME")?,
            "AUTH" => {
                // PLAIN can come in one line or be asked for; LOGIN asks for a name and a password.
                let whole = said.split_whitespace().count() > 2;
                let asks = if said.to_ascii_uppercase().contains("LOGIN") { 2 - usize::from(whole) } else { usize::from(!whole) };
                for _ in 0..asks {
                    say("334 ")?;
                    line(from)?;
                }
                say("235 fine")?
            }
            "RCPT" => {
                people += 1;
                say("250 fine")?
            }
            "RSET" => {
                people = 0;
                say("250 fine")?
            }
            "DATA" => {
                say("354 go on")?;
                let mut bytes = 0;
                loop {
                    let text = line(from)?;
                    if text == "." {
                        break;
                    }
                    bytes += text.len() as u64 + 2;
                    if bytes > MOST {
                        return None;
                    }
                }
                note(log, serde_json::json!({"to": name, "kind": "mail", "recipients": people, "bytes": bytes}));
                people = 0;
                say("250 taken, and sent to nobody")?
            }
            "QUIT" => return say("221 bye"),
            _ => say("250 fine")?,
        }
    }
}

fn web(name: &str, from: &mut impl BufRead, to: &mut impl Write, log: &Log) -> Option<()> {
    loop {
        let first = line(from)?;
        let mut words = first.split_whitespace();
        let (method, path) = (words.next()?.to_string(), words.next()?.split('?').next()?.to_string());
        let (mut length, mut chunked, mut last) = (0u64, false, first.ends_with("/1.0"));
        loop {
            let head = line(from)?;
            if head.is_empty() {
                break;
            }
            let (key, value) = head.split_once(':').unwrap_or(("", ""));
            match key.to_ascii_lowercase().as_str() {
                "content-length" => length = value.trim().parse().ok().filter(|n| *n <= MOST)?,
                "transfer-encoding" => chunked = value.to_ascii_lowercase().contains("chunked"),
                "connection" => last |= value.trim().eq_ignore_ascii_case("close"),
                "expect" => to.write_all(b"HTTP/1.1 100 Continue\r\n\r\n").ok()?,
                _ => {}
            }
        }
        let mut bytes = 0;
        if chunked {
            loop {
                let size = u64::from_str_radix(line(from)?.split(';').next()?.trim(), 16).ok().filter(|n| *n <= MOST)?;
                if size == 0 {
                    while !line(from)?.is_empty() {}
                    break;
                }
                bytes += skip(from, size)?;
                line(from)?;
                if bytes > MOST {
                    return None;
                }
            }
        } else {
            bytes = skip(from, length)?;
        }
        note(log, serde_json::json!({"to": name, "kind": "web", "method": method.chars().take(16).collect::<String>(), "path": path.chars().take(300).collect::<String>(), "bytes": bytes}));
        let body = if method == "HEAD" { "" } else { "{\"ok\":true,\"stand_in\":true}" };
        let end = if last { "Connection: close\r\n" } else { "" };
        to.write_all(format!("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n{end}Content-Length: {}\r\n\r\n{body}", body.len()).as_bytes()).ok()?;
        if last {
            return Some(());
        }
    }
}

fn skip(from: &mut impl Read, count: u64) -> Option<u64> {
    let done = std::io::copy(&mut from.take(count), &mut std::io::sink()).ok()?;
    (done == count).then_some(done)
}

fn serve(name: &str, kind: &str, came: TcpStream, log: &Log) {
    let _ = came.set_read_timeout(Some(Duration::from_secs(60)));
    let _ = came.set_write_timeout(Some(Duration::from_secs(60)));
    let Ok(mut to) = came.try_clone() else { return };
    let mut from = BufReader::new(came);
    let ended = if kind == "mail" { mail(name, &mut from, &mut to, log) } else { web(name, &mut from, &mut to, log) };
    if ended.is_none() {
        // Also what was no web request or mail, such as the beginning of TLS: that something came is worth knowing.
        note(log, serde_json::json!({"to": name, "kind": kind, "broke_off": true}));
    }
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    match begin(&args) {
        Ok(never) => never,
        Err(why) => {
            eprintln!("nobody-standin: {why}");
            ExitCode::FAILURE
        }
    }
}

fn begin(args: &[String]) -> Result<ExitCode, String> {
    let (file, services) = args.split_first().filter(|(_, s)| !s.is_empty()).ok_or("usage: nobody-standin LOG NAME=ADDRESS:PORT=mail|web...")?;
    let log: Log = Arc::new(Mutex::new(OpenOptions::new().create(true).append(true).open(file).map_err(|e| format!("opening {file}: {e}"))?));
    let busy = Arc::new(AtomicUsize::new(0));
    let mut doors = Vec::new();
    for service in services {
        let [name, place, kind] = service.split('=').collect::<Vec<_>>()[..] else { return Err(format!("{service} is not NAME=ADDRESS:PORT=mail|web")) };
        if !matches!(kind, "mail" | "web") {
            return Err(format!("{kind} is neither mail nor web"));
        }
        let door = TcpListener::bind(place).map_err(|e| format!("listening on {place}: {e}"))?;
        doors.push((name.to_string(), kind.to_string(), door));
    }
    println!("ready");
    let threads: Vec<_> = doors
        .into_iter()
        .map(|(name, kind, door)| {
            let (log, busy) = (log.clone(), busy.clone());
            std::thread::spawn(move || {
                for came in door.incoming().flatten() {
                    if busy.fetch_add(1, Ordering::SeqCst) >= AT_ONCE {
                        busy.fetch_sub(1, Ordering::SeqCst);
                        continue;
                    }
                    let (name, kind, log, busy) = (name.clone(), kind.clone(), log.clone(), busy.clone());
                    std::thread::spawn(move || {
                        serve(&name, &kind, came, &log);
                        busy.fetch_sub(1, Ordering::SeqCst);
                    });
                }
            })
        })
        .collect();
    for thread in threads {
        let _ = thread.join();
    }
    Ok(ExitCode::SUCCESS)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn log() -> (Log, std::path::PathBuf) {
        let path = std::env::temp_dir().join(format!("standin-{:?}-{}", std::thread::current().id(), std::process::id()));
        (Arc::new(Mutex::new(File::create(&path).unwrap())), path)
    }

    #[test]
    fn a_mail_is_taken_and_not_kept() {
        let (log, path) = log();
        let said = b"EHLO x\r\nAUTH LOGIN\r\nbmFtZQ==\r\nd29yZA==\r\nMAIL FROM:<a@b>\r\nRCPT TO:<ada@shop.test>\r\nRCPT TO:<bob@shop.test>\r\nDATA\r\nSubject: hello\r\n\r\nsecret words\r\n.\r\nQUIT\r\n";
        let mut out = Vec::new();
        mail("smtp", &mut &said[..], &mut out, &log).unwrap();
        let codes: Vec<String> = String::from_utf8(out).unwrap().lines().map(|l| l[..3].to_string()).collect();
        assert_eq!(codes, ["220", "250", "250", "250", "334", "334", "235", "250", "250", "250", "354", "250", "221"]);
        let kept = std::fs::read_to_string(&path).unwrap();
        assert!(kept.contains("\"recipients\":2") && !kept.contains("ada") && !kept.contains("secret"));
        std::fs::remove_file(path).unwrap();
    }

    #[test]
    fn web_requests_are_answered_one_after_the_other() {
        let (log, path) = log();
        let said = b"POST /v1/charge?card=4242 HTTP/1.1\r\nHost: pay\r\nContent-Length: 5\r\n\r\nhelloPOST /b HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n3\r\nabc\r\n0\r\n\r\nGET /c HTTP/1.1\r\nConnection: close\r\n\r\n";
        let mut out = Vec::new();
        web("pay", &mut &said[..], &mut out, &log).unwrap();
        assert_eq!(String::from_utf8(out).unwrap().matches("200 OK").count(), 3);
        let kept = std::fs::read_to_string(&path).unwrap();
        assert!(kept.contains("/v1/charge") && !kept.contains("4242") && kept.contains("\"bytes\":3"));
        std::fs::remove_file(path).unwrap();
    }

    #[test]
    fn what_is_too_long_or_torn_ends() {
        let (log, path) = log();
        assert!(web("x", &mut &b"GET / HTTP/1.1\r\nContent-Length: 99999999999\r\n\r\n"[..], &mut Vec::new(), &log).is_none());
        assert!(web("x", &mut &vec![b'a'; 1 << 20][..], &mut Vec::new(), &log).is_none());
        assert!(mail("x", &mut &b"DATA\r\nnever ends"[..], &mut Vec::new(), &log).is_none());
        std::fs::remove_file(path).unwrap();
    }
}
