//! SQLite has no server to ask, and an image seldom has its command. So the cleaner has SQLite itself, and opens the file
//! beside the app, with the same locks.
//!
//! What SQLite does not show by a query is read from the file's own pages: older versions of rows in the write-ahead log,
//! rows on pages that are free again, and what is left in the unused parts of pages
//! (https://www.sqlite.org/fileformat2.html).

use base64::Engine;
use rusqlite::fallible_iterator::FallibleIterator;
use rusqlite::types::ValueRef;
use rusqlite::{Batch, Connection, OpenFlags};
use serde_json::{json, Value};
use std::collections::HashSet;
use std::path::PathBuf;
use std::time::Duration;

fn open(path: &str) -> Result<Connection, String> {
    let flags = OpenFlags::SQLITE_OPEN_READ_WRITE | OpenFlags::SQLITE_OPEN_NO_MUTEX;
    let said = Connection::open_with_flags(path, flags).and_then(|c| c.busy_timeout(Duration::from_secs(5)).map(|()| c));
    said.map_err(|e| told(&e))
}

/// SQLite's own words can quote a value, so only its code is passed on.
fn told(why: &rusqlite::Error) -> String {
    match why {
        rusqlite::Error::SqliteFailure(code, _) => format!("SQLite says {:?} ({})", code.code, code.extended_code),
        _ => "SQLite did not take the question".into(),
    }
}

/// Runs statements, and gives the rows of the last one that has any.
pub fn ask(path: &str, sql: &str) -> Result<Value, String> {
    let open = open(path)?;
    let mut statements = Batch::new(&open, sql);
    let mut out = Vec::new();
    while let Some(mut statement) = statements.next().map_err(|e| told(&e))? {
        let width = statement.column_count();
        let mut rows = statement.raw_query();
        let mut found = Vec::new();
        while let Some(row) = rows.next().map_err(|e| told(&e))? {
            let mut cells = Vec::new();
            for number in 0..width {
                cells.push(match row.get_ref(number).map_err(|e| told(&e))? {
                    ValueRef::Null => Value::Null,
                    ValueRef::Integer(n) => json!(n),
                    ValueRef::Real(n) => json!(n),
                    ValueRef::Text(text) => json!(std::str::from_utf8(text).map_err(|_| "a text is not UTF-8")?),
                    ValueRef::Blob(bytes) => json!({"bytes": bytes.len()}),
                });
            }
            found.push(cells);
        }
        if width > 0 {
            out = found;
        }
    }
    Ok(json!(out))
}

/// A number of one to nine bytes, and how long it is.
fn varint(bytes: &[u8]) -> Option<(u64, usize)> {
    let mut out = 0u64;
    for (at, &byte) in bytes.iter().take(9).enumerate() {
        if at == 8 {
            return Some((out << 8 | u64::from(byte), 9));
        }
        out = out << 7 | u64::from(byte & 0x7f);
        if byte & 0x80 == 0 {
            return Some((out, at + 1));
        }
    }
    None
}

/// The texts of a record by the place of their columns; None for a column that has no text. Where the record goes on in
/// another page, the text there is None as well, and the second value says that something was cut.
fn record(cell: &[u8]) -> Option<(Vec<Option<String>>, bool)> {
    let (header, begin) = varint(cell)?;
    let (header, mut at, mut out, mut cut) = (header as usize, begin, Vec::new(), false);
    if header < begin || header > cell.len() {
        return None;
    }
    let mut data = header;
    while at < header {
        let (kind, length) = varint(&cell[at..header])?;
        at += length;
        let size = match kind {
            0..=4 => kind as usize,
            5 => 6,
            6 | 7 => 8,
            8 | 9 => 0,
            10 | 11 => return None,
            _ => usize::try_from((kind - 12) / 2).ok()?,
        };
        let end = data.checked_add(size)?;
        let held = cell.get(data..end);
        cut |= held.is_none();
        let text = (kind >= 13 && kind % 2 == 1).then_some(held).flatten();
        out.push(text.and_then(|t| std::str::from_utf8(t).ok()).map(str::to_owned));
        data = end;
    }
    Some((out, cut))
}

struct Page {
    rows: Vec<Vec<Option<String>>>,
    /// Records that go on in another page.
    cut: usize,
    /// What lies in no cell, if anything does.
    unused: Vec<Vec<u8>>,
}

/// One page of a tree. None when it is not one, such as a page of the free list that only lists others.
fn page(bytes: &[u8], first: bool) -> Option<Page> {
    let head = if first { 100 } else { 0 };
    let short = |at: usize| Some(usize::from(u16::from_be_bytes(bytes.get(at..at + 2)?.try_into().ok()?)));
    let kind = *bytes.get(head)?;
    let (leaf, table) = match kind {
        13 => (true, true),
        10 => (true, false),
        5 => (false, true),
        2 => (false, false),
        _ => return None,
    };
    let pointers = head + if leaf { 8 } else { 12 };
    let count = short(head + 3)?;
    let end = pointers + 2 * count;
    if end > bytes.len() {
        return None;
    }
    let mut used = vec![false; bytes.len()];
    used[..end].fill(true);
    let mut out = Page { rows: Vec::new(), cut: 0, unused: Vec::new() };
    for number in 0..count {
        let start = short(pointers + 2 * number)?;
        let mut at = start + if leaf { 0 } else { 4 };
        if start < end || at >= bytes.len() {
            return None;
        }
        if table && !leaf {
            at += varint(&bytes[at..])?.1;
            used[start..at.min(bytes.len())].fill(true);
            continue;
        }
        let (payload, length) = varint(&bytes[at..])?;
        at += length;
        if table {
            at += varint(bytes.get(at..)?)?.1;
        }
        // How much of a record stays in its page is a rule of the format.
        let (size, payload) = (bytes.len(), usize::try_from(payload).ok()?);
        let most = if table { size - 35 } else { (size - 12) * 64 / 255 - 23 };
        let local = if payload <= most {
            payload
        } else {
            let least = (size - 12) * 32 / 255 - 23;
            let kept = least + (payload - least) % (size - 4);
            if kept <= most { kept } else { least }
        };
        let last = at + local + if payload > local { 4 } else { 0 };
        let (cells, cut) = record(bytes.get(at..at + local)?)?;
        out.cut += usize::from(cut || payload > local);
        out.rows.push(cells);
        used[start..last.min(size)].fill(true);
    }
    let mut at = 0;
    while at < used.len() {
        if used[at] {
            at += 1;
            continue;
        }
        let to = at + used[at..].iter().take_while(|u| !**u).count();
        out.unused.push(bytes[at..to].to_vec());
        at = to;
    }
    Some(out)
}

/// Whether these bytes could hold an email or a phone at all. What they are is for the engine, which knows the values.
fn telling(bytes: &[u8]) -> bool {
    bytes.contains(&b'@') || bytes.windows(7).any(|w| w.iter().all(u8::is_ascii_digit))
}

/// All rows that lie in the write-ahead log and in free pages, and what the unused parts of all pages still hold.
/// One JSON object a line, for each page that has any of it.
pub fn old(path: &str) -> Result<String, String> {
    let read = |name: &str| match std::fs::read(name) {
        Ok(bytes) => Ok(bytes),
        Err(why) if why.kind() == std::io::ErrorKind::NotFound => Ok(Vec::new()),
        Err(why) => Err(format!("reading {name}: {why}")),
    };
    let file = read(path)?;
    if !file.starts_with(b"SQLite format 3\0") || file.len() < 512 {
        return Err("the file is not a SQLite database, or is encrypted".into());
    }
    let size = match u16::from_be_bytes([file[16], file[17]]) {
        1 => 65536,
        size => usize::from(size),
    };
    // Each page that has a place in a tree now. The others are free, or go on with a long record.
    let said = ask(path, "SELECT pageno FROM dbstat WHERE pagetype <> 'overflow'")?;
    let placed: HashSet<u64> = said.as_array().into_iter().flatten().filter_map(|row| row[0].as_u64()).collect();
    let mut lines = Vec::new();
    let mut look = |number: u64, bytes: &[u8], from: &str| {
        let found = page(bytes, number == 1);
        let left = match &found {
            Some(page) => page.unused.clone(),
            None if from == "file" => Vec::new(),
            None => vec![bytes.to_vec()],
        };
        let left: Vec<String> =
            left.iter().filter(|l| telling(l)).map(|l| base64::engine::general_purpose::STANDARD.encode(l)).collect();
        // The rows of a page in use are there for a query to see.
        let (rows, cut) = found.filter(|_| from != "file").map_or((Vec::new(), 0), |p| (p.rows, p.cut));
        if !rows.is_empty() || !left.is_empty() {
            lines.push(json!({"page": number, "from": from, "rows": rows, "cut": cut, "left": left}).to_string());
        }
    };
    for (number, bytes) in file.chunks_exact(size).enumerate() {
        let number = number as u64 + 1;
        look(number, bytes, if placed.contains(&number) { "file" } else { "free" });
    }
    // Every frame there is, also those from before the log began anew.
    let log = read(&format!("{path}-wal"))?;
    for frame in log.get(32..).unwrap_or_default().chunks_exact(24 + size) {
        look(u64::from(u32::from_be_bytes([frame[0], frame[1], frame[2], frame[3]])), &frame[24..], "log");
    }
    Ok(lines.join("\n"))
}

pub fn run(args: &[String]) -> Result<String, String> {
    let [what, path] = args else { return Err("sqlite needs ask or old, and a file".into()) };
    if !PathBuf::from(path).is_file() {
        return Err("there is no such database file".into());
    }
    match what.as_str() {
        "ask" => {
            let sql = std::io::read_to_string(std::io::stdin()).map_err(|e| format!("reading the question: {e}"))?;
            ask(path, &sql).map(|rows| rows.to_string())
        }
        "old" => old(path),
        _ => Err("sqlite can ask and old".into()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn made(name: &str, sql: &str) -> (String, Connection) {
        let path = std::env::temp_dir().join(format!("nobody-{}-{name}.db", std::process::id()));
        for end in ["", "-wal", "-shm"] {
            let _ = std::fs::remove_file(format!("{}{end}", path.display()));
        }
        let open = Connection::open(&path).unwrap();
        open.execute_batch(sql).unwrap();
        (path.display().to_string(), open)
    }

    fn texts(path: &str) -> String {
        old(path).unwrap()
    }

    #[test]
    fn it_answers_beside_an_app_that_has_the_file_open() {
        let (path, _app) = made("ask", "PRAGMA journal_mode = WAL; CREATE TABLE t(a, b); INSERT INTO t VALUES (1, 'x'), (NULL, x'00');");
        assert_eq!(ask(&path, "SELECT 5; SELECT * FROM t; ").unwrap(), json!([[1, "x"], [null, {"bytes": 1}]]));
        // The words of a failure can hold a value.
        let why = ask(&path, "SELECT * FROM \"ada@shop.test\"").unwrap_err();
        assert!(!why.contains("ada"), "{why}");
    }

    #[test]
    fn an_older_version_of_a_row_is_found_in_the_log() {
        let (path, app) = made("log", "PRAGMA journal_mode = WAL; PRAGMA wal_autocheckpoint = 0; CREATE TABLE people(id INTEGER PRIMARY KEY, name TEXT, email TEXT);");
        app.execute_batch("INSERT INTO people VALUES (1, 'Ada Eze', 'ada@shop.test');").unwrap();
        app.execute_batch("UPDATE people SET name = 'Bola Oni', email = 'b@shop.test'; DELETE FROM people;").unwrap();
        let said = texts(&path);
        assert!(said.lines().any(|l| l.contains(r#""from":"log""#) && l.contains(r#"[null,"Ada Eze","ada@shop.test"]"#)), "{said}");
    }

    #[test]
    fn rows_of_a_dropped_table_are_found_in_its_free_pages() {
        let (path, app) = made("free", "PRAGMA secure_delete = OFF; CREATE TABLE gone(name TEXT, email TEXT); CREATE TABLE stays(a);");
        for number in 0..400 {
            app.execute("INSERT INTO gone VALUES (?1, ?2)", (format!("Name {number}"), format!("p{number}@shop.test"))).unwrap();
        }
        app.execute_batch("DROP TABLE gone").unwrap();
        let said = texts(&path);
        let found = (0..400).filter(|n| said.contains(&format!(r#""Name {n}","p{n}@shop.test""#))).count();
        // The first page of the free list is written over at its start, and its rows are given as they lie.
        assert!(found > 200, "{found}");
        assert!(said.contains(r#""from":"free""#));
    }

    #[test]
    fn what_a_deleted_row_leaves_in_its_page_is_given_as_it_lies() {
        let sql = "PRAGMA secure_delete = OFF; CREATE TABLE t(a, b); INSERT INTO t VALUES ('one', 'first@shop.test'), ('two', 'second@shop.test'); DELETE FROM t WHERE a = 'one';";
        let (path, _app) = made("left", sql);
        let left: Vec<u8> = texts(&path)
            .lines()
            .flat_map(|l| serde_json::from_str::<Value>(l).unwrap()["left"].as_array().unwrap().clone())
            .flat_map(|l| base64::engine::general_purpose::STANDARD.decode(l.as_str().unwrap()).unwrap())
            .collect();
        let left = String::from_utf8_lossy(&left);
        assert!(left.contains("first@shop.test") && !left.contains("second@shop.test"));
    }

    #[test]
    fn a_long_record_is_said_to_be_cut_and_a_damaged_page_does_no_harm() {
        let (path, _app) = made("cut", "PRAGMA journal_mode = WAL; CREATE TABLE t(a, b); INSERT INTO t VALUES (hex(zeroblob(9000)), 'x');");
        assert!(texts(&path).lines().any(|l| serde_json::from_str::<Value>(l).unwrap()["cut"] == 1));
        // Any bytes at all may lie in a free page.
        let mut state = 7u32;
        for _ in 0..20_000 {
            let mut bytes = [0u8; 512];
            for byte in &mut bytes {
                state = state.wrapping_mul(1_664_525).wrapping_add(1_013_904_223);
                *byte = (state >> 24) as u8;
            }
            (bytes[0], bytes[3]) = ([2, 5, 10, 13][state as usize % 4], 0);
            let _ = page(&bytes, false);
        }
    }

    #[test]
    fn what_is_no_database_is_refused() {
        let path = std::env::temp_dir().join(format!("nobody-{}-text", std::process::id()));
        std::fs::write(&path, [7u8; 5000]).unwrap();
        assert!(old(&path.display().to_string()).is_err());
    }
}
