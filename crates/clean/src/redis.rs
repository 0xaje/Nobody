//! Redis finds a key, a field of a hash and a member of a set by a hash of its name, and keeps when a key ends under its
//! name as well. Changed in place, such a name would still be there and never be found again. So names are changed first,
//! by Redis's own commands. All other values are left for the replacing in memory that follows.

use crate::swap::Swaps;
use serde::Serialize;
use std::collections::HashSet;
use std::io::{BufRead, BufReader, Write};
use std::net::TcpStream;
use std::time::Duration;

#[derive(Debug, PartialEq)]
pub enum Reply {
    Nothing,
    Number(i64),
    Text(Vec<u8>),
    List(Vec<Reply>),
}

impl Reply {
    fn text(self) -> Result<Vec<u8>, String> {
        match self {
            Reply::Text(text) => Ok(text),
            Reply::Number(number) => Ok(number.to_string().into_bytes()),
            _ => Err("Redis answered in another form".into()),
        }
    }

    fn list(self) -> Result<Vec<Reply>, String> {
        if let Reply::List(all) = self { Ok(all) } else { Err("Redis answered in another form".into()) }
    }

    fn number(self) -> Result<i64, String> {
        if let Reply::Number(number) = self { Ok(number) } else { Err("Redis answered in another form".into()) }
    }

    fn texts(self) -> Result<Vec<Vec<u8>>, String> {
        self.list()?.into_iter().map(Reply::text).collect()
    }
}

pub struct Redis(BufReader<TcpStream>);

impl Redis {
    /// SECRET is a file with the password, or "-" for none: an argument would be seen by every process.
    pub fn open(port: &str, secret: &str) -> Result<Redis, String> {
        let port: u16 = port.parse().map_err(|_| "the port is not a number")?;
        let stream = TcpStream::connect(("127.0.0.1", port)).map_err(|e| format!("connecting to Redis: {e}"))?;
        stream.set_read_timeout(Some(Duration::from_secs(60))).map_err(|e| e.to_string())?;
        let mut redis = Redis(BufReader::new(stream));
        if secret != "-" {
            let word = std::fs::read(secret).map_err(|e| format!("reading Redis's password: {e}"))?;
            redis.ask(&[b"AUTH", word.trim_ascii()])?;
        }
        Ok(redis)
    }

    /// An error is told by its first word alone, as the rest can quote what was asked.
    pub fn ask(&mut self, words: &[&[u8]]) -> Result<Reply, String> {
        let mut out = format!("*{}\r\n", words.len()).into_bytes();
        for word in words {
            out.extend_from_slice(format!("${}\r\n", word.len()).as_bytes());
            out.extend_from_slice(word);
            out.extend_from_slice(b"\r\n");
        }
        self.0.get_mut().write_all(&out).map_err(|e| format!("asking Redis: {e}"))?;
        read(&mut self.0).map_err(|why| format!("{}: {why}", String::from_utf8_lossy(words[0])))
    }

    fn setting(&mut self, name: &str) -> Result<Vec<u8>, String> {
        let said = self.ask(&[b"CONFIG", b"GET", name.as_bytes()])?.texts()?;
        said.into_iter().nth(1).ok_or(format!("Redis has no setting {name}"))
    }

    /// The numbers of the databases that hold anything.
    fn databases(&mut self) -> Result<Vec<String>, String> {
        let said = String::from_utf8(self.ask(&[b"INFO", b"keyspace"])?.text()?).map_err(|_| "INFO is not text")?;
        Ok(said.lines().filter_map(|l| Some(l.strip_prefix("db")?.split_once(':')?.0.to_owned())).collect())
    }

    /// Everything a cursor goes through: keys, or what one key holds.
    fn all(&mut self, what: &[u8], key: Option<&[u8]>) -> Result<Vec<Vec<u8>>, String> {
        let (mut cursor, mut out) = (b"0".to_vec(), Vec::new());
        loop {
            let mut words = vec![what];
            words.extend(key);
            words.extend([&cursor[..], b"COUNT", b"1000"]);
            let mut said = self.ask(&words)?.list()?.into_iter();
            let (Some(next), Some(found)) = (said.next(), said.next()) else { return Err("a scan answered in another form".into()) };
            out.extend(found.texts()?);
            cursor = next.text()?;
            if cursor == b"0" {
                return Ok(out);
            }
        }
    }

    /// Several commands at once, so that no other client sees what lies between them.
    fn together(&mut self, commands: &[Vec<&[u8]>]) -> Result<(), String> {
        self.ask(&[b"MULTI"])?;
        for command in commands {
            self.ask(command)?;
        }
        self.ask(&[b"EXEC"])?.list().map(|_| ())
    }
}

fn read(from: &mut impl BufRead) -> Result<Reply, String> {
    let mut line = Vec::new();
    from.read_until(b'\n', &mut line).map_err(|e| format!("reading Redis's answer: {e}"))?;
    let line = line.strip_suffix(b"\r\n").ok_or("Redis ended the connection")?;
    let (kind, rest) = line.split_first().ok_or("Redis gave an empty answer")?;
    let number = || std::str::from_utf8(rest).ok().and_then(|t| t.parse::<i64>().ok()).ok_or("Redis's answer has no number");
    match kind {
        b'+' => Ok(Reply::Text(rest.to_vec())),
        b'-' => Err(format!("Redis refused it ({})", String::from_utf8_lossy(rest.split(|&b| b == b' ').next().unwrap_or(b"")))),
        b':' => Ok(Reply::Number(number()?)),
        b'$' | b'*' if number()? < 0 => Ok(Reply::Nothing),
        b'$' => {
            let mut text = vec![0; number()? as usize + 2];
            from.read_exact(&mut text).map_err(|e| format!("reading Redis's answer: {e}"))?;
            text.truncate(text.len() - 2);
            Ok(Reply::Text(text))
        }
        b'*' => (0..number()?).map(|_| read(from)).collect::<Result<_, _>>().map(Reply::List),
        _ => Err("Redis's answer has another form".into()),
    }
}

#[derive(Serialize, Default, Debug)]
pub struct Renamed {
    pub keys: usize,
    pub keys_renamed: usize,
    pub members_renamed: usize,
}

/// Everything Redis holds in any database, as texts: names, values, fields and members. Only for a machine that is thrown
/// away, as it has the real ones on its output.
pub fn texts(redis: &mut Redis) -> Result<HashSet<Vec<u8>>, String> {
    fn flat(reply: Reply, out: &mut HashSet<Vec<u8>>) {
        match reply {
            Reply::Text(text) => drop(out.insert(text)),
            Reply::List(all) => all.into_iter().for_each(|one| flat(one, out)),
            _ => {}
        }
    }
    let mut out = HashSet::new();
    for database in redis.databases()? {
        redis.ask(&[b"SELECT", database.as_bytes()])?;
        for key in redis.all(b"SCAN", None)? {
            let ask: Vec<&[u8]> = match &redis.ask(&[b"TYPE", &key])?.text()?[..] {
                b"none" => continue,
                b"string" => vec![b"GET", &key],
                b"list" => vec![b"LRANGE", &key, b"0", b"-1"],
                b"hash" => vec![b"HGETALL", &key],
                b"set" => vec![b"SMEMBERS", &key],
                b"zset" => vec![b"ZRANGE", &key, b"0", b"-1"],
                b"stream" => vec![b"XRANGE", &key, b"-", b"+"],
                _ => return Err("a key is of a kind that is not known here".into()),
            };
            flat(redis.ask(&ask)?, &mut out);
            out.insert(key);
        }
    }
    Ok(out)
}

/// Changes every name that holds a listed value, and has the snapshot on disk written without compression from now on,
/// as a value in compressed text would not be found.
pub fn rename(redis: &mut Redis, swaps: &Swaps) -> Result<Renamed, String> {
    if redis.setting("list-compress-depth")? != b"0" {
        return Err("Redis compresses its lists, so values in them could not be found".into());
    }
    redis.ask(&[b"CONFIG", b"SET", b"rdbcompression", b"no"])?;
    let new = |name: &[u8]| {
        let mut new = name.to_vec();
        (swaps.apply(&mut new, |_, _| ()) > 0).then_some(new)
    };
    for channel in redis.ask(&[b"PUBSUB", b"CHANNELS"])?.texts()? {
        if new(&channel).is_some() {
            return Err("a channel that a client listens to has a listed value in its name".into());
        }
    }
    let mut told = Renamed::default();
    for database in redis.databases()? {
        redis.ask(&[b"SELECT", database.as_bytes()])?;
        let keys: HashSet<Vec<u8>> = redis.all(b"SCAN", None)?.into_iter().collect();
        for mut key in keys {
            told.keys += 1;
            if let Some(to) = new(&key) {
                // It may have ended by itself since. One that is there already is never written over.
                if redis.ask(&[b"EXISTS", &key])?.number()? == 0 {
                    continue;
                }
                if redis.ask(&[b"RENAMENX", &key, &to])?.number()? != 1 {
                    return Err("an invented name is the name of another key".into());
                }
                key = to;
                told.keys_renamed += 1;
            }
            told.members_renamed += members(redis, &key, &new)?;
        }
    }
    Ok(told)
}

fn members(redis: &mut Redis, key: &[u8], new: &impl Fn(&[u8]) -> Option<Vec<u8>>) -> Result<usize, String> {
    let mut count = 0;
    match &redis.ask(&[b"TYPE", key])?.text()?[..] {
        b"string" | b"list" | b"none" => {}
        b"hash" => {
            for pair in redis.all(b"HSCAN", Some(key))?.chunks_exact(2) {
                let Some(to) = new(&pair[0]) else { continue };
                // Redis 7.4 can let a single field end. An older one does not know the question.
                let ends = redis.ask(&[b"HPTTL", key, b"FIELDS", b"1", &pair[0]]);
                if ends.ok().and_then(|r| r.list().ok()?.into_iter().next()?.number().ok()).is_some_and(|t| t >= 0) {
                    return Err("a field that ends by itself has a listed value in its name".into());
                }
                redis.together(&[vec![b"HSET", key, &to, &pair[1]], vec![b"HDEL", key, &pair[0]]])?;
                count += 1;
            }
        }
        b"set" => {
            for member in redis.all(b"SSCAN", Some(key))? {
                let Some(to) = new(&member) else { continue };
                redis.together(&[vec![b"SREM", key, &member], vec![b"SADD", key, &to]])?;
                count += 1;
            }
        }
        b"zset" => {
            for pair in redis.all(b"ZSCAN", Some(key))?.chunks_exact(2) {
                let Some(to) = new(&pair[0]) else { continue };
                redis.together(&[vec![b"ZREM", key, &pair[0]], vec![b"ZADD", key, &pair[1], &to]])?;
                count += 1;
            }
        }
        b"stream" => {
            for group in redis.ask(&[b"XINFO", b"GROUPS", key])?.list()? {
                let name = group.list()?.into_iter().nth(1).ok_or("a stream's group has no name")?.text()?;
                let mut names = vec![name.clone()];
                for consumer in redis.ask(&[b"XINFO", b"CONSUMERS", key, &name])?.list()? {
                    names.push(consumer.list()?.into_iter().nth(1).ok_or("a consumer has no name")?.text()?);
                }
                if names.iter().any(|n| new(n).is_some()) {
                    return Err("a stream's group or consumer has a listed value in its name".into());
                }
            }
        }
        _ => return Err("a key is of a kind that is not known here".into()),
    }
    Ok(count)
}

#[derive(Serialize, Default, Debug)]
pub struct Whole {
    pub keys: usize,
    pub members: usize,
    pub ending: usize,
}

/// Looks up by name everything that a scan shows. What was changed only in place would be shown and not be found.
pub fn whole(redis: &mut Redis) -> Result<Whole, String> {
    let mut told = Whole::default();
    for database in redis.databases()? {
        redis.ask(&[b"SELECT", database.as_bytes()])?;
        let mut lost = 0;
        for key in redis.all(b"SCAN", None)?.into_iter().collect::<HashSet<_>>() {
            let ends = redis.ask(&[b"PTTL", &key])?.number()?;
            let kind = redis.ask(&[b"TYPE", &key])?.text()?;
            told.keys += 1;
            told.ending += usize::from(ends >= 0);
            lost += usize::from(ends == -2);
            let (scan, step, ask): (&[u8], usize, &[u8]) = match &kind[..] {
                b"hash" => (b"HSCAN", 2, b"HEXISTS"),
                b"set" => (b"SSCAN", 1, b"SISMEMBER"),
                b"zset" => (b"ZSCAN", 2, b"ZSCORE"),
                _ => continue,
            };
            for member in redis.all(scan, Some(&key))?.chunks_exact(step) {
                told.members += 1;
                lost += usize::from(matches!(redis.ask(&[ask, &key, &member[0]])?, Reply::Number(0) | Reply::Nothing));
            }
        }
        // A key that ended between the scan and the question was no loss, and is not there when it is scanned again.
        if lost > 0 {
            let mut still = 0;
            for key in redis.all(b"SCAN", None)? {
                still += usize::from(redis.ask(&[b"EXISTS", &key])?.number()? == 0);
            }
            if still > 0 || lost > told.ending {
                return Err(format!("{lost} names in Redis are there and cannot be found"));
            }
        }
    }
    Ok(told)
}

/// What waits in Redis as a queue does: in its lists, and in its streams with their readers. Counts alone, as a name can be a
/// customer's.
#[derive(Serialize, Default, Debug, PartialEq)]
pub struct Queues {
    pub lists: i64,
    pub list_entries: i64,
    pub streams: i64,
    pub stream_entries: i64,
    pub stream_groups: i64,
    pub stream_pending: i64,
}

pub fn queues(redis: &mut Redis) -> Result<Queues, String> {
    let mut told = Queues::default();
    for database in redis.databases()? {
        redis.ask(&[b"SELECT", database.as_bytes()])?;
        for key in redis.all(b"SCAN", None)?.into_iter().collect::<HashSet<_>>() {
            match &redis.ask(&[b"TYPE", &key])?.text()?[..] {
                b"list" => {
                    told.lists += 1;
                    told.list_entries += redis.ask(&[b"LLEN", &key])?.number()?;
                }
                b"stream" => {
                    told.streams += 1;
                    told.stream_entries += redis.ask(&[b"XLEN", &key])?.number()?;
                    for group in redis.ask(&[b"XINFO", b"GROUPS", &key])?.list()? {
                        let said = group.list()?;
                        let at = said.iter().position(|r| *r == Reply::Text(b"pending".to_vec())).ok_or("Redis told nothing of what is pending")?;
                        let Some(Reply::Number(pending)) = said.get(at + 1) else { return Err("Redis answered in another form".into()) };
                        told.stream_groups += 1;
                        told.stream_pending += pending;
                    }
                }
                _ => {}
            }
        }
    }
    Ok(told)
}

/// Has Redis write its files anew: those that were changed in place have sums that do not fit any more.
pub fn files(redis: &mut Redis) -> Result<bool, String> {
    let log = redis.setting("appendonly")? == b"yes";
    if log {
        redis.ask(&[b"BGREWRITEAOF"])?;
    }
    let until = std::time::Instant::now() + Duration::from_secs(60);
    loop {
        let said = String::from_utf8(redis.ask(&[b"INFO", b"persistence"])?.text()?).map_err(|_| "INFO is not text")?;
        let is = |line: &str| said.lines().any(|l| l == line);
        let idle = is("rdb_bgsave_in_progress:0") && is("aof_rewrite_in_progress:0") && is("aof_rewrite_scheduled:0");
        if idle && log && !is("aof_last_bgrewrite_status:ok") {
            return Err("Redis could not write its log anew".into());
        }
        if idle {
            break;
        }
        if std::time::Instant::now() > until {
            return Err("Redis did not finish writing its files".into());
        }
        std::thread::sleep(Duration::from_millis(50));
    }
    redis.ask(&[b"SAVE"])?;
    Ok(log)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::swap::Pair;
    use std::process::{Child, Command, Stdio};

    struct Server(Child, std::path::PathBuf, String);

    impl Drop for Server {
        fn drop(&mut self) {
            let _ = self.0.kill();
            let _ = self.0.wait();
            let _ = std::fs::remove_dir_all(&self.1);
        }
    }

    /// A real one, where there is one: the lab and the public run install it. Elsewhere it says that it was not run.
    fn server(port: u16) -> Option<Server> {
        let folder = std::env::temp_dir().join(format!("nobody-redis-{}-{port}", std::process::id()));
        std::fs::create_dir_all(&folder).unwrap();
        let word = folder.join("word");
        std::fs::write(&word, "invented-word\n").unwrap();
        let mut start = Command::new("redis-server");
        start.args(["--port", &port.to_string(), "--appendonly", "yes", "--requirepass", "invented-word", "--dir"]).arg(&folder);
        let Ok(child) = start.stdout(Stdio::null()).spawn() else {
            assert!(std::env::var_os("NOBODY_NEEDS_REDIS").is_none(), "redis-server is not installed");
            eprintln!("NOT RUN: redis-server is not installed");
            return None;
        };
        Some(Server(child, folder, word.to_str().unwrap().into()))
    }

    fn open(server: &Server, port: u16) -> Redis {
        for _ in 0..100 {
            if let Ok(redis) = Redis::open(&port.to_string(), &server.2) {
                return redis;
            }
            std::thread::sleep(Duration::from_millis(50));
        }
        panic!("Redis does not answer")
    }

    const REAL: &[u8] = b"ada.real@example.test";
    const MADE: &[u8] = b"bob.made@example.test";

    fn swaps() -> Swaps {
        Swaps::new(&[Pair { from: REAL.to_vec(), to: MADE.to_vec() }]).unwrap()
    }

    fn with(before: &str, name: &[u8]) -> Vec<u8> {
        [before.as_bytes(), name].concat()
    }

    #[test]
    fn names_are_changed_and_everything_is_still_found_with_its_end_and_order() {
        let Some(server) = server(17391) else { return };
        let redis = &mut open(&server, 17391);
        let (key, plain) = (with("session:", REAL), b"plain".to_vec());
        redis.ask(&[b"SET", &key, REAL, b"EX", b"5000"]).unwrap();
        redis.ask(&[b"HSET", b"by-email", REAL, b"7", &plain, REAL]).unwrap();
        redis.ask(&[b"SADD", b"online", REAL, &plain]).unwrap();
        redis.ask(&[b"ZADD", b"seen", b"3.5", REAL, b"1", &plain]).unwrap();
        redis.ask(&[b"RPUSH", b"queue", REAL]).unwrap();
        redis.ask(&[b"SELECT", b"3"]).unwrap();
        redis.ask(&[b"SET", &key, b"other database"]).unwrap();

        let held = texts(redis).unwrap();
        assert!([&key[..], REAL, b"plain", b"other database", b"7"].iter().all(|t| held.contains(*t)), "{}", held.len());
        let told = rename(redis, &swaps()).unwrap();
        assert_eq!((told.keys, told.keys_renamed, told.members_renamed), (6, 2, 3));
        let made = with("session:", MADE);
        assert_eq!(redis.ask(&[b"GET", &made]).unwrap(), Reply::Text(b"other database".to_vec()));
        redis.ask(&[b"SELECT", b"0"]).unwrap();
        assert!(redis.ask(&[b"TTL", &made]).unwrap().number().unwrap() > 4900);
        assert_eq!(redis.ask(&[b"HGET", b"by-email", MADE]).unwrap(), Reply::Text(b"7".to_vec()));
        assert_eq!(redis.ask(&[b"HEXISTS", b"by-email", REAL]).unwrap(), Reply::Number(0));
        assert_eq!(redis.ask(&[b"SISMEMBER", b"online", MADE]).unwrap(), Reply::Number(1));
        assert_eq!(redis.ask(&[b"ZSCORE", b"seen", MADE]).unwrap(), Reply::Text(b"3.5".to_vec()));
        // Values are not names: they are left for the replacing in memory.
        assert_eq!(redis.ask(&[b"GET", &made]).unwrap(), Reply::Text(REAL.to_vec()));
        let whole = whole(redis).unwrap();
        assert_eq!((whole.keys, whole.members, whole.ending), (6, 6, 1));
        assert!(files(redis).unwrap());
        assert_eq!(rename(redis, &swaps()).unwrap().keys_renamed, 0);
    }

    #[test]
    fn what_waits_in_lists_and_streams_is_counted() {
        let Some(server) = server(17394) else { return };
        let redis = &mut open(&server, 17394);
        assert_eq!(queues(redis).unwrap(), Queues::default());
        redis.ask(&[b"RPUSH", b"mails", REAL, b"b", b"c"]).unwrap();
        redis.ask(&[b"SELECT", b"2"]).unwrap();
        redis.ask(&[b"RPUSH", &with("for:", REAL), b"x"]).unwrap();
        for _ in 0..4 {
            redis.ask(&[b"XADD", b"orders", b"*", b"who", REAL]).unwrap();
        }
        redis.ask(&[b"XGROUP", b"CREATE", b"orders", b"workers", b"0"]).unwrap();
        redis.ask(&[b"XGROUP", b"CREATE", b"orders", b"audit", b"$"]).unwrap();
        redis.ask(&[b"XREADGROUP", b"GROUP", b"workers", b"w1", b"COUNT", b"3", b"STREAMS", b"orders", b">"]).unwrap();
        let told = queues(redis).unwrap();
        assert_eq!(told, Queues { lists: 2, list_entries: 4, streams: 1, stream_entries: 4, stream_groups: 2, stream_pending: 3 });
    }

    #[test]
    fn a_name_in_use_and_compressed_lists_are_refused() {
        let Some(server) = server(17392) else { return };
        let redis = &mut open(&server, 17392);
        redis.ask(&[b"MSET", REAL, b"1", MADE, b"2"]).unwrap();
        assert!(rename(redis, &swaps()).unwrap_err().contains("another key"));
        redis.ask(&[b"CONFIG", b"SET", b"list-compress-depth", b"1"]).unwrap();
        assert!(rename(redis, &swaps()).unwrap_err().contains("compresses"));
    }

    #[test]
    fn an_error_never_quotes_what_was_asked() {
        let mut said = &b"-ERR unknown command 'ada.real@example.test'\r\n"[..];
        assert_eq!(read(&mut said).unwrap_err(), "Redis refused it (ERR)");
        assert!(read(&mut &b"$5\r\nab"[..]).is_err() && read(&mut &b""[..]).is_err());
    }
}
