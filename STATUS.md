# Status

Labels: **working** (runs on real virtax and passes its tests), **experimental** (runs, limits or tests incomplete),
**blocked** (a named problem is being worked on), **not yet implemented**.

Last updated 31 December 2026.

| Group | Status | What is true today |
| --- | --- | --- |
| Development host | experimental | virtax 0.1.29 on Boxd and 0.1.27 on the laptop, single node: on a Boxd machine (4 processors, 16 GiB, kernel 6.18.0-boxd7), and in a disposable VM under WSL2 on a laptop |
| Example shop | working | listmonk 6.2.0 and Postgres 17 with 200 invented customers, and the real bug triggered |
| Whole pipeline, `python -m nobody make` | working | **10 of 10 runs in a row verified** on 31 December on Boxd (8 processors), 130 to 134 s each: 13,259 to 14,147 matches in memory before, 0 after, 0 on disk, bug present, source unchanged. Signed files in `results/`. A real value put back after cleaning, in memory or on disk, is refused (`tests/live/planted.py`). One example app |
| Sealing | experimental | In the copy, attempts to reach the internet, a name and the source's database all fail, while the same attempt inside works |
| Cleaning a live copy | experimental | listmonk and Postgres stay the same processes with the same open transaction. 200 customers, healthy, `amcheck` passes on 11 indexes. About 30 s on Boxd, 90 to 230 s on the laptop |
| F8 memory inspection from outside | experimental | 2 GiB in 7 to 20 s, 0 pages unread. In the last whole job: clean, 0 matches |
| Freed memory | experimental | `nobody_wipe` clears free pages, freed kernel blocks and network buffers. One whole job, 0 matches after it |
| virtax's agent in the guest | experimental | The module replaces the old password in its memory, also where it lies across two pages, in rounds until one finds none |
| F9 disk inspection | experimental | A 10 GiB disk read whole in 15 to 64 s: 0 matches, 0 splits in the verified copy |
| F38 values across pages | experimental | Finds values that a header of Postgres's log cuts in two (5 real ones found on a disk an earlier version had passed over). Unit tests. **Limit:** a part of a value whose other part is nowhere is not reported |
| F13 bug preservation | working | Present in every verified copy. `tests/live/fix.py` on 31 December: absent after a restart, present again after the same broken file, and absent with listmonk's own public fix and that file. One bug in one app |
| Machine record in the control plane | experimental | The copy's variables get the invented password, and the frozen point's record is checked: 0 values. Machines with secrets from a store are refused |
| Separation (F41, F42) | working | In the main command on virtax 0.1.29 with `patches/virtax`. Memory is merged into one layer of the copy's own, and the disk is written anew and compared byte for byte. **With the source machine and every other machine and point deleted, the copy still works:** 200 customers, bug present, memory and disk read whole with 0 matches, 0 of the source's layers (`tests/live/source_gone.py`, passed again on 31 December with the final programs). Normal virtax refuses the new disk, and the job is then refused. One worker, one example app. See decision 12 |
| Nobody Proof | working | Signed evidence, judged by a program of its own from the file alone. `tests/live/proof.py` passed 11 of 11 again on 31 December with a copy of the shop with Redis: 302 single-byte changes never genuine; expired, revoked or wrong-policy files, and files signed for other memory, disks or configuration, open nothing |
| Release and `nobody open` | experimental | A copy is released only after its proof allows it, and opened only if memory, disks and configuration are read again with the same digests |
| Credentials tried both ways | experimental | The database password, an API token and an account's password: the copy's fail on the source and work on the copy, and the other way round. 3 of 3 in a verified job (job-5e6d52dd15) |
| F6 detection | experimental | `nobody detect`, and in the main command: a column that looks personal and is not in the policy stops the job. In the example it found the 3 listed columns and 5 others, which are listmonk's own settings and account names. Email, phone, card and name; Postgres only. Not measured for what it misses |
| Recovery after a crash | working | `tests/live/killed.py` on 31 December: killed at each of 16 stages, while clearing up, and three times while a copy was being opened. Each time nothing unfinished was released, the machines left were sealed, production was the same, and `nobody recover` removed everything else. The first ten stages and the rest were run one after the other, as the test itself had a mistake (bug 008) |
| Unreadable data | experimental | A disk with one page that cannot be read: inconclusive (`tests/live/unreadable.sh`) |
| Offline report | experimental | `nobody report`: one HTML page from the signed file, no script and no network. Unit tests |
| Setup on a fresh server | working | `lab/server.sh`, on an empty GitHub machine with Ubuntu 24.04: from nothing to a verified copy in 22 minutes ([run](https://github.com/0xaje/Nobody/actions/runs/52982989241)). Again with the newer code and the Redis tests ([run](https://github.com/0xaje/Nobody/actions/runs/53006780421)) |
| Redis beside the database | experimental | `examples/shop/privacy-cache.yaml`: one whole job verified (`results/redis.proof`). 207 keys looked up again after cleaning, 3 customers who are only in Redis replaced, its password tried both ways. Emails and phones that only Redis has are found, names are not |
| SQLite | experimental | `examples/desk`: one whole job verified on 31 December (`results/sqlite.proof`): 7,713 matches in memory before, 0 after; 5 customers who were deleted and only in old pages of the log replaced too; every index checked by SQLite. One small app of our own, with a bug made on purpose |
| MySQL 8.0.30 or newer | experimental | `examples/desk/up.sh NAME mysql`: one whole job verified on 31 December in 2 min 41 s (`results/mysql.proof`): 15,948 matches in memory before, 0 after, 0 on disk; every page's checksum right, 5 indexes checked by MySQL, both database passwords new. One run of one small app of our own |
| Daily copies and expiry | experimental | `make --replace`, `copies`, `expire`. Unit tests; not run on real virtax |
| F16 connected machines | experimental | `nobody together`: paused and captured at one moment, one list for all, all released or none. One live run on 31 December: two shops both verified, and on one sealed network the copies still agree on the same 200 people, with a token of one that opens the other. A program killed while it holds a machine paused, or hanging: the machine ran again after 0.1 s and 4.1 s (`tests/live/guard.py`). Two machines, one worker; connections that were open are not kept |
| F22 HTTP API | working | `nobody serve`, on 127.0.0.1 only, with a full and a reading token. It runs the same command. `tests/live/api.py` passed on 31 December: a job started, stopped and cleared up after; a whole job verified, its report, opened, closed, revoked, and nothing left behind. No SDKs, webhooks or users yet |
| F22 SDKs | experimental | `sdk`: Python and TypeScript over the API, Rust over the command. Tested against the real service with a stand-in for the engine; not used on a real job. No webhooks and no plugins |
| F23 CI | experimental | `ci/run.py`, `action.yml`, `ci/gitlab.yml`. Run by hand on 31 December with the help desk: a fix passed in 22 s and the desk without it failed in 27 s, each in a sealed copy that was then removed. Not yet run inside GitHub Actions or GitLab. No approval gates |
| Web application | experimental | One page over the API: jobs as they run, evidence, verify, open, revoke. Watching real jobs, their evidence and verifying were tried in a browser. Its buttons to start, stop, open and revoke use the tested API but were not clicked on a real job |
| F43 accuracy of the checker | working | `tests/live/accuracy.py`: 1,200 invented values in each of 10 rows of forms, 0 missed, 0 lookalikes counted; compressed, encrypted and other unknown forms are not found, as `LIMITS.md` says. Results in `results/accuracy.md`. In random data, not in real memory |
| Everything else in F1 to F45 | not yet implemented | Specified in `SPEC.md`. That includes teams, roles and single sign-on |

No virtax bug has been confirmed. The bugs found in our own code are in `bugs/`.
