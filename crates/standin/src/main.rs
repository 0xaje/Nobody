//! nobody-standin LOG CA NAME=ADDRESS:PORT=mail|web...
//!
//! Inside a sealed copy, in place of the services that the app would reach outside: takes every mail and every web request,
//! answers that all is well, and sends nothing on. LOG gets one JSON object a line: when, which service, how much, and for a
//! web request its method and its path without what follows a question mark. What was sent is not kept.
//!
//! Each answers with TLS too, when the app begins with it or a mail program asks for STARTTLS. For that it makes an authority of its
//! own at each start, for these names alone. Its certificate goes to the file CA; its key is never written anywhere.

use std::fs::{File, OpenOptions};
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{TcpListener, TcpStream};
use std::process::ExitCode;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use rcgen::{BasicConstraints, CertificateParams, DnType, GeneralSubtree, IsCa, Issuer, KeyPair, KeyUsagePurpose, NameConstraints};
use rustls::pki_types::{PrivateKeyDer, PrivatePkcs8KeyDer};
use rustls::{ServerConfig, ServerConnection, StreamOwned};

const LINE: u64 = 64 << 10;
const MOST: u64 = 64 << 20;
const AT_ONCE: usize = 64;
const USAGE: &str = "usage: nobody-standin LOG CA NAME=ADDRESS:PORT=mail|web...";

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

/// How far TLS is on a connection.
#[derive(Clone, Copy, PartialEq)]
enum Tls {
    /// Not there, and a mail program is not told of it.
    Quiet,
    Offered,
    On,
}

/// What a talk came to: its end, or a wish to go on with TLS.
#[derive(Debug, PartialEq)]
enum Came {
    End,
    Starttls,
}

fn say(to: &mut impl Write, text: &str) -> Option<()> {
    to.write_all(format!("{text}\r\n").as_bytes()).ok()?;
    to.flush().ok()
}

fn mail<S: Read + Write>(name: &str, from: &mut BufReader<S>, log: &Log, tls: Tls, greet: bool) -> Option<Came> {
    macro_rules! say {
        ($text:expr) => {
            say(from.get_mut(), $text)?
        };
    }
    if greet {
        say!("220 nobody stand-in");
    }
    let mut people = 0;
    loop {
        let said = line(from)?;
        let word = said.split_whitespace().next().unwrap_or("").to_ascii_uppercase();
        match word.as_str() {
            "EHLO" => say!(if tls == Tls::Offered { "250-nobody\r\n250-STARTTLS\r\n250-AUTH PLAIN LOGIN\r\n250 8BITMIME" } else { "250-nobody\r\n250-AUTH PLAIN LOGIN\r\n250 8BITMIME" }),
            "STARTTLS" if tls != Tls::On => {
                say!("220 go on");
                return Some(Came::Starttls);
            }
            "AUTH" => {
                // PLAIN can come in one line or be asked for; LOGIN asks for a name and a password.
                let whole = said.split_whitespace().count() > 2;
                let asks = if said.to_ascii_uppercase().contains("LOGIN") { 2 - usize::from(whole) } else { usize::from(!whole) };
                for _ in 0..asks {
                    say!("334 ");
                    line(from)?;
                }
                say!("235 fine")
            }
            "RCPT" => {
                people += 1;
                say!("250 fine")
            }
            "RSET" => {
                people = 0;
                say!("250 fine")
            }
            "DATA" => {
                say!("354 go on");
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
                note(log, serde_json::json!({"to": name, "kind": "mail", "recipients": people, "bytes": bytes, "tls": tls == Tls::On}));
                people = 0;
                say!("250 taken, and sent to nobody")
            }
            "QUIT" => {
                say!("221 bye");
                return Some(Came::End);
            }
            _ => say!("250 fine"),
        }
    }
}

fn web<S: Read + Write>(name: &str, from: &mut BufReader<S>, log: &Log, tls: Tls) -> Option<Came> {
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
                "expect" => from.get_mut().write_all(b"HTTP/1.1 100 Continue\r\n\r\n").ok()?,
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
        note(log, serde_json::json!({"to": name, "kind": "web", "method": method.chars().take(16).collect::<String>(), "path": path.chars().take(300).collect::<String>(), "bytes": bytes, "tls": tls == Tls::On}));
        let body = if method == "HEAD" { "" } else { "{\"ok\":true,\"stand_in\":true}" };
        let end = if last { "Connection: close\r\n" } else { "" };
        let to = from.get_mut();
        to.write_all(format!("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n{end}Content-Length: {}\r\n\r\n{body}", body.len()).as_bytes()).ok()?;
        to.flush().ok()?;
        if last {
            return Some(Came::End);
        }
    }
}

fn skip(from: &mut impl Read, count: u64) -> Option<u64> {
    let done = std::io::copy(&mut from.take(count), &mut std::io::sink()).ok()?;
    (done == count).then_some(done)
}

/// The app is in the same machine as we are, so nobody can keep what it says for a quantum computer of later.
#[allow(deprecated)]
fn provider() -> Arc<rustls::crypto::CryptoProvider> {
    Arc::new(rustls::crypto::ring::default_provider())
}

/// Certificates for NAMES by an authority made here, and that authority's own certificate as text.
fn authority(names: &[String]) -> Result<(Vec<Arc<ServerConfig>>, String), Box<dyn std::error::Error>> {
    let years = (rcgen::date_time_ymd(2025, 1, 1), rcgen::date_time_ymd(2045, 1, 1));
    let mut about = CertificateParams::new(Vec::new())?;
    (about.not_before, about.not_after) = years;
    about.distinguished_name.push(DnType::CommonName, "Nobody stand-ins of this machine");
    about.is_ca = IsCa::Ca(BasicConstraints::Constrained(0));
    about.key_usages = vec![KeyUsagePurpose::KeyCertSign, KeyUsagePurpose::CrlSign];
    // Whoever got its key could still pretend to be nobody but these.
    about.name_constraints = Some(NameConstraints { permitted_subtrees: names.iter().map(|n| GeneralSubtree::DnsName(n.clone())).collect(), excluded_subtrees: Vec::new() });
    let key = KeyPair::generate()?;
    let shown = about.self_signed(&key)?.pem();
    let issuer = Issuer::new(about, key);
    let mut out = Vec::new();
    for name in names {
        let mut about = CertificateParams::new(vec![name.clone()])?;
        (about.not_before, about.not_after) = years;
        about.distinguished_name.push(DnType::CommonName, "Nobody stand-in");
        about.use_authority_key_identifier_extension = true;
        about.extended_key_usages = vec![rcgen::ExtendedKeyUsagePurpose::ServerAuth];
        let key = KeyPair::generate()?;
        let chain = vec![about.signed_by(&key, &issuer)?.der().clone()];
        let key = PrivateKeyDer::Pkcs8(PrivatePkcs8KeyDer::from(key.serialize_der()));
        let with = ServerConfig::builder_with_provider(provider()).with_safe_default_protocol_versions()?;
        out.push(Arc::new(with.with_no_client_auth().with_single_cert(chain, key)?));
    }
    Ok((out, shown))
}

fn talk<S: Read + Write>(name: &str, kind: &str, from: &mut BufReader<S>, log: &Log, tls: Tls, greet: bool) -> Option<Came> {
    if kind == "mail" {
        mail(name, from, log, tls, greet)
    } else {
        web(name, from, log, tls)
    }
}

fn with_tls(name: &str, kind: &str, came: TcpStream, log: &Log, config: &Arc<ServerConfig>, greet: bool) -> Option<Came> {
    let mut from = BufReader::new(StreamOwned::new(ServerConnection::new(config.clone()).ok()?, came));
    let ended = talk(name, kind, &mut from, log, Tls::On, greet);
    from.get_mut().conn.send_close_notify();
    let _ = from.get_mut().flush();
    ended
}

fn serve(name: &str, kind: &str, came: TcpStream, log: &Log, config: &Arc<ServerConfig>) {
    // A program that begins with TLS speaks first, and its first byte says so. One that sends mail without it waits for us.
    let _ = came.set_read_timeout(Some(if kind == "mail" { Duration::from_millis(300) } else { Duration::from_secs(60) }));
    let mut first = [0];
    let begins = matches!(came.peek(&mut first), Ok(1)) && first[0] == 0x16;
    let _ = came.set_read_timeout(Some(Duration::from_secs(60)));
    let _ = came.set_write_timeout(Some(Duration::from_secs(60)));
    let ended = if begins {
        with_tls(name, kind, came, log, config, true)
    } else {
        // Between mail servers, on port 25, TLS is optional, and a program that tries it might not know our authority.
        let offer = if name.ends_with(":25") { Tls::Quiet } else { Tls::Offered };
        let mut from = BufReader::new(came);
        match talk(name, kind, &mut from, log, offer, true) {
            // What came behind the STARTTLS without TLS stays in the buffer, and is thrown away with it.
            Some(Came::Starttls) => with_tls(name, kind, from.into_inner(), log, config, false),
            ended => ended,
        }
    };
    if ended.is_none() {
        // That something came is worth knowing, also when the app did not trust our authority and hung up.
        note(log, serde_json::json!({"to": name, "kind": kind, "broke_off": true, "tls": begins}));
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
    let [file, shown, services @ ..] = args else { return Err(USAGE.into()) };
    if services.is_empty() {
        return Err(USAGE.into());
    }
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
    let names: Vec<String> = doors.iter().map(|(name, _, _)| name.split(':').next().unwrap_or(name).to_string()).collect();
    let (configs, ours) = authority(&names).map_err(|e| format!("making certificates: {e}"))?;
    std::fs::write(shown, ours).map_err(|e| format!("writing {shown}: {e}"))?;
    println!("ready");
    let threads: Vec<_> = doors
        .into_iter()
        .zip(configs)
        .map(|((name, kind, door), config)| {
            let (log, busy) = (log.clone(), busy.clone());
            std::thread::spawn(move || {
                for came in door.incoming().flatten() {
                    if busy.fetch_add(1, Ordering::SeqCst) >= AT_ONCE {
                        busy.fetch_sub(1, Ordering::SeqCst);
                        continue;
                    }
                    let (name, kind, log, busy, config) = (name.clone(), kind.clone(), log.clone(), busy.clone(), config.clone());
                    std::thread::spawn(move || {
                        serve(&name, &kind, came, &log, &config);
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

    /// What the other side says, and room for our answers.
    struct Pair<'a>(&'a [u8], Vec<u8>);

    impl Read for Pair<'_> {
        fn read(&mut self, into: &mut [u8]) -> std::io::Result<usize> {
            self.0.read(into)
        }
    }

    impl Write for Pair<'_> {
        fn write(&mut self, from: &[u8]) -> std::io::Result<usize> {
            self.1.write(from)
        }

        fn flush(&mut self) -> std::io::Result<()> {
            Ok(())
        }
    }

    fn pair(said: &[u8]) -> BufReader<Pair<'_>> {
        BufReader::new(Pair(said, Vec::new()))
    }

    #[test]
    fn a_mail_is_taken_and_not_kept() {
        let (log, path) = log();
        let said = b"EHLO x\r\nAUTH LOGIN\r\nbmFtZQ==\r\nd29yZA==\r\nMAIL FROM:<a@b>\r\nRCPT TO:<ada@shop.test>\r\nRCPT TO:<bob@shop.test>\r\nDATA\r\nSubject: hello\r\n\r\nsecret words\r\n.\r\nQUIT\r\n";
        let mut both = pair(said);
        assert_eq!(mail("smtp:25", &mut both, &log, Tls::Quiet, true), Some(Came::End));
        let codes: Vec<String> = String::from_utf8(both.into_inner().1).unwrap().lines().map(|l| l[..3].to_string()).collect();
        assert_eq!(codes, ["220", "250", "250", "250", "334", "334", "235", "250", "250", "250", "354", "250", "221"]);
        let kept = std::fs::read_to_string(&path).unwrap();
        assert!(kept.contains("\"recipients\":2") && !kept.contains("ada") && !kept.contains("secret"));
        std::fs::remove_file(path).unwrap();
    }

    #[test]
    fn web_requests_are_answered_one_after_the_other() {
        let (log, path) = log();
        let said = b"POST /v1/charge?card=4242 HTTP/1.1\r\nHost: pay\r\nContent-Length: 5\r\n\r\nhelloPOST /b HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n3\r\nabc\r\n0\r\n\r\nGET /c HTTP/1.1\r\nConnection: close\r\n\r\n";
        let mut both = pair(said);
        assert_eq!(web("pay:80", &mut both, &log, Tls::Quiet), Some(Came::End));
        assert_eq!(String::from_utf8(both.into_inner().1).unwrap().matches("200 OK").count(), 3);
        let kept = std::fs::read_to_string(&path).unwrap();
        assert!(kept.contains("/v1/charge") && !kept.contains("4242") && kept.contains("\"bytes\":3"));
        std::fs::remove_file(path).unwrap();
    }

    #[test]
    fn what_is_too_long_or_torn_ends() {
        let (log, path) = log();
        assert!(web("x", &mut pair(b"GET / HTTP/1.1\r\nContent-Length: 99999999999\r\n\r\n"), &log, Tls::Quiet).is_none());
        assert!(web("x", &mut pair(&vec![b'a'; 1 << 20]), &log, Tls::Quiet).is_none());
        assert!(mail("x", &mut pair(b"DATA\r\nnever ends"), &log, Tls::Quiet, true).is_none());
        std::fs::remove_file(path).unwrap();
    }

    /// A real client on a real connection: it trusts the authority from the file, and nothing else.
    #[test]
    fn tls_from_the_first_byte_and_after_starttls() {
        let (log, path) = log();
        let (configs, shown) = authority(&["pay.example".into(), "mail.example".into()]).unwrap();
        let mut trusted = rustls::RootCertStore::empty();
        use rustls::pki_types::pem::PemObject;
        trusted.add(rustls::pki_types::CertificateDer::from_pem_slice(shown.as_bytes()).unwrap()).unwrap();
        let client = Arc::new(
            rustls::ClientConfig::builder_with_provider(provider())
                .with_safe_default_protocol_versions()
                .unwrap()
                .with_root_certificates(trusted)
                .with_no_client_auth(),
        );
        let reach = |name: &'static str, kind: &'static str, config: &Arc<ServerConfig>| {
            let door = TcpListener::bind("127.0.0.1:0").unwrap();
            let to = TcpStream::connect(door.local_addr().unwrap()).unwrap();
            let (came, log, config) = (door.accept().unwrap().0, log.clone(), config.clone());
            (to, std::thread::spawn(move || serve(name, kind, came, &log, &config)))
        };
        let wrap = |to: TcpStream, name: &'static str| StreamOwned::new(rustls::ClientConnection::new(client.clone(), name.try_into().unwrap()).unwrap(), to);

        let (to, server) = reach("pay.example:443", "web", &configs[0]);
        let mut to = wrap(to, "pay.example");
        to.write_all(b"GET /v1 HTTP/1.1\r\nConnection: close\r\n\r\n").unwrap();
        let mut said = String::new();
        to.read_to_string(&mut said).unwrap();
        assert!(said.starts_with("HTTP/1.1 200"));
        server.join().unwrap();

        let (to, server) = reach("mail.example:587", "mail", &configs[1]);
        let mut to = BufReader::new(to);
        assert!(line(&mut to).unwrap().starts_with("220"));
        to.get_mut().write_all(b"EHLO x\r\n").unwrap();
        let offers: Vec<String> = (0..4).map(|_| line(&mut to).unwrap()).collect();
        assert!(offers.contains(&"250-STARTTLS".to_string()));
        to.get_mut().write_all(b"STARTTLS\r\n").unwrap();
        assert!(line(&mut to).unwrap().starts_with("220"));
        let mut to = BufReader::new(wrap(to.into_inner(), "mail.example"));
        to.get_mut().write_all(b"MAIL FROM:<a@b>\r\nRCPT TO:<c@d>\r\nDATA\r\nhi\r\n.\r\nQUIT\r\n").unwrap();
        let codes: Vec<String> = (0..5).map(|_| line(&mut to).unwrap()[..3].to_string()).collect();
        assert_eq!(codes, ["250", "250", "354", "250", "221"]);
        server.join().unwrap();

        // Another name than its own is not believed.
        let (to, server) = reach("pay.example:443", "web", &configs[0]);
        assert!(wrap(to, "mail.example").write_all(b"GET / HTTP/1.1\r\n\r\n").is_err());
        server.join().unwrap();

        let kept = std::fs::read_to_string(&path).unwrap();
        assert_eq!(kept.matches("\"tls\":true").count(), 3, "{kept}");
        assert_eq!(kept.matches("broke_off").count(), 1);
        std::fs::remove_file(path).unwrap();
    }
}
