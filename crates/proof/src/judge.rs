//! Whether evidence is enough to release a copy. It does not take the evidence's own word "verified" for it: each check
//! has to be there and to have passed. What is missing counts as failed.

use serde_json::Value;

/// Why the copy may not be released. Empty: it may.
pub fn judge(evidence: &str, now: u64, revoked: &str, policy: Option<&str>) -> Vec<String> {
    let Ok(all) = serde_json::from_str::<Value>(evidence) else { return vec!["the evidence is not JSON".into()] };
    let mut why = Vec::new();
    let mut need = |met: bool, what: &str| {
        if !met {
            why.push(what.to_owned());
        }
    };
    let number = |place: &str| all.pointer(place).and_then(Value::as_u64);
    let text = |place: &str| all.pointer(place).and_then(Value::as_str).unwrap_or("");
    let yes = |place: &str| all.pointer(place) == Some(&Value::Bool(true));

    need(text("/format") == "nobody-evidence/1", "the evidence has a form this program does not know");
    need(text("/result") == "verified", "the job did not end verified");
    let job = text("/job");
    need(!job.is_empty() && !revoked.lines().any(|line| line.trim() == job), "the release was revoked, or names no job");
    // From the future is as wrong as too old: one of the clocks lies.
    need(number("/made_at").is_some_and(|made| made <= now + 300), "the evidence is not from the past");
    need(number("/expires_at").is_some_and(|ends| now < ends), "the evidence has expired");

    need(is_digest(&all["policy"]["digest"]) && policy.is_none_or(|p| p == text("/policy/digest")), "the copy was made under another policy");

    need(number("/checks/memory_before/matches").is_some_and(|n| n > 0), "the check found nothing before cleaning either");
    let memory = &all["checks"]["memory"];
    need(clean(memory) && memory["address_spaces"].as_u64().is_some_and(|n| n > 0), "memory was not found clean and whole");
    need(is_digest(&memory["digest"]) && memory["digest"] == all["artifact"]["memory"]["digest"], "the memory checked is not the artifact's");
    let (disks, theirs) = (all["checks"]["disks"].as_array(), all["artifact"]["disks"].as_array());
    let same = |one: &Value, other: &Value| clean(one) && is_digest(&one["digest"]) && one["digest"] == other["digest"];
    need(
        matches!((disks, theirs), (Some(d), Some(t)) if !d.is_empty() && d.len() == t.len() && d.iter().zip(t).all(|(d, t)| same(d, t))),
        "a disk was not found clean and whole, or is not the artifact's",
    );
    need(!text("/artifact/point").is_empty() && is_digest(&all["artifact"]["config"]), "the artifact is not named whole");
    need(number("/checks/record/values_found") == Some(0), "virtax's record of the copy was not found clean");
    need(number("/checks/network/reached") == Some(0) && number("/checks/network/tried").is_some_and(|n| n > 0), "the copy was not shown to be sealed");
    need(text("/checks/app/health").starts_with("healthy") && number("/checks/app/same_processes").is_some_and(|n| n > 0), "the app was not shown to go on");
    need(text("/checks/bug/before") == "present" && text("/checks/bug/after") == "present", "the bug was not present before and after");
    let secrets = number("/policy/credentials");
    let tried = [number("/checks/credentials/refused_by_source"), number("/checks/credentials/accepted_by_copy")];
    need(secrets.is_some() && tried == [secrets; 2], "the copy's credentials were not shown to fail on the source and work in the copy");
    if yes("/policy/cache") {
        let keys = (number("/checks/cache/renamed/keys"), number("/checks/cache/looked_up/keys"));
        need(matches!(keys, (Some(a), Some(b)) if a > 0 && b > 0), "not everything in the cache was looked up again after cleaning");
    }
    if all.pointer("/policy/group").is_some_and(|g| !g.is_null()) {
        // One of them may have no check of its own. That another's passed is what its engine released it for.
        let together = &all["checks"]["together"];
        let said = together.get("together").is_some_and(|t| t.is_null() || t.as_str().is_some_and(|t| t.starts_with("connected")));
        need(said, "the machines of the group were not tried together");
    }
    need(yes("/checks/source/unchanged"), "the source was not shown to be unchanged");
    if all.pointer("/policy/separate") != Some(&Value::Bool(false)) {
        let layers = number("/checks/separation/source_layers");
        need(yes("/checks/separation/disks_written_anew") && layers == Some(0), "the copy was not separated from its source");
    }
    why
}

/// Judged from the numbers, not only from the checker's word.
fn clean(answer: &Value) -> bool {
    let number = |name: &str| answer[name].as_u64();
    answer["result"] == "clean"
        && number("matches") == Some(0)
        && number("splits_unresolved") == Some(0)
        && number("pages_failed") == Some(0)
        && number("values").is_some_and(|n| n > 0)
        && number("pages").is_some_and(|n| n > 0 && number("pages_read") == Some(n))
}

fn is_digest(value: &Value) -> bool {
    value.as_str().is_some_and(|d| d.len() == 64 && d.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f')))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn good() -> Value {
        let scan = |d: &str| {
            json!({ "result": "clean", "matches": 0, "splits_unresolved": 0, "pages_failed": 0, "values": 4, "pages": 9,
                "pages_read": 9, "address_spaces": 3, "digest": d.repeat(64) })
        };
        json!({
            "format": "nobody-evidence/1", "job": "job-1", "result": "verified", "made_at": 1000, "expires_at": 2000,
            "policy": { "separate": true, "credentials": 3, "digest": "e".repeat(64) },
            "artifact": { "point": "pnt_1", "config": "c".repeat(64), "memory": { "digest": "a".repeat(64) }, "disks": [{ "digest": "b".repeat(64) }] },
            "checks": {
                "memory_before": { "matches": 5 }, "memory": scan("a"), "disks": [scan("b")],
                "record": { "values_found": 0 }, "network": { "tried": 3, "reached": 0 },
                "app": { "health": "healthy: 200 customers", "same_processes": 9 },
                "bug": { "before": "present", "after": "present" }, "source": { "unchanged": true },
                "credentials": { "refused_by_source": 3, "accepted_by_copy": 3 },
                "separation": { "disks_written_anew": true, "source_layers": 0 }
            }
        })
    }

    fn told(evidence: &Value) -> Vec<String> {
        judge(&evidence.to_string(), 1500, "job-0\n", None)
    }

    /// Every place in the evidence that is not an object or a list.
    fn leaves(value: &Value, at: String, out: &mut Vec<String>) {
        match value {
            Value::Object(map) => map.iter().for_each(|(k, v)| leaves(v, format!("{at}/{k}"), out)),
            Value::Array(list) => list.iter().enumerate().for_each(|(n, v)| leaves(v, format!("{at}/{n}"), out)),
            _ => out.push(at),
        }
    }

    #[test]
    fn good_evidence_passes_and_without_any_one_part_it_does_not() {
        assert_eq!(told(&good()), Vec::<String>::new());
        let mut places = Vec::new();
        leaves(&good(), String::new(), &mut places);
        assert!(places.len() > 30);
        for place in places {
            // Only what a disk's check has no use for may be missing.
            let needless = place == "/checks/disks/0/address_spaces" || place == "/policy/separate";
            let mut less = good();
            *less.pointer_mut(&place).unwrap() = Value::Null;
            assert_eq!(told(&less).is_empty(), needless, "{place}");
        }
    }

    #[test]
    fn a_failed_check_a_wrong_time_and_a_revoked_job_are_no_release() {
        for (place, value) in [
            ("/result", json!("refused")),
            ("/checks/memory/matches", json!(1)),
            ("/checks/memory/pages_read", json!(8)),
            ("/checks/disks", json!([])),
            ("/checks/memory/digest", json!("d".repeat(64))),
            ("/artifact/disks/0/digest", json!("d".repeat(64))),
            ("/checks/bug/after", json!("absent")),
            ("/checks/network/reached", json!(1)),
            ("/checks/separation/source_layers", json!(1)),
            ("/checks/source/unchanged", json!(false)),
            ("/checks/credentials/refused_by_source", json!(2)),
        ] {
            let mut bad = good();
            *bad.pointer_mut(place).unwrap() = value;
            assert!(!told(&bad).is_empty(), "{place}");
        }
        let mut cached = good();
        cached["policy"]["cache"] = json!(true);
        assert_eq!(told(&cached).len(), 1);
        cached["checks"]["cache"] = json!({ "renamed": { "keys": 9 }, "looked_up": { "keys": 9 } });
        assert!(told(&cached).is_empty());
        let mut grouped = good();
        grouped["policy"]["group"] = json!({ "of": 2 });
        assert_eq!(told(&grouped).len(), 1);
        grouped["checks"]["together"] = json!({ "together": "alone" });
        assert_eq!(told(&grouped).len(), 1);
        grouped["checks"]["together"] = json!({ "together": "connected: 200 customers" });
        assert!(told(&grouped).is_empty());
        let good = good().to_string();
        assert!(judge(&good, 1999, "", None).is_empty());
        assert!(!judge(&good, 2000, "", None).is_empty());
        assert!(judge(&good, 1500, "", Some(&"e".repeat(64))).is_empty());
        assert!(!judge(&good, 1500, "", Some(&"f".repeat(64))).is_empty());
        assert!(!judge(&good, 100, "", None).is_empty());
        assert!(!judge(&good, 1500, "job-0\n job-1 \n", None).is_empty());
    }
}
