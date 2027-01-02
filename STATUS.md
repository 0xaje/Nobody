# Status

Labels: **working** (runs on real virtax and passes its tests), **experimental** (runs, limits or tests incomplete),
**blocked** (a named problem is being worked on), **not yet implemented**.

Last updated 2 January 2027. The first table has every group of [the plan](SPEC.md); what is missing in each is said there. The second has the engine's parts and the tests behind them.

## The plan's groups

"Live" means on real virtax, on a Boxd machine, with the test named. `product.py`, `service.py`, `group.py`, `options.py` and `sdk.py` are in `tests/live` and ran on 2 January, as did `api.py`, `planted.py`, `approval.py`, `daily.py` and `hooks.py`.

| Group | Status | What is true today, and what is missing |
| --- | --- | --- |
| F1 Environments | working | Found, added, looked at, their history (`product.py`, `service.py`). Moved in from another tool only as a list |
| F2 Capture | working | By hand, by a schedule or for an incident; kept sealed, made from later (`product.py`) |
| F3 Quarantine | working | No way out in any copy; stand-ins for mail and web services show what the app tried to send (`product.py`). With TLS or without |
| F4 Discovery | experimental | Emails, phones, cards, names, bank accounts, social security numbers, addresses, dates of birth, own patterns and words, secrets, logs, compressed files (`options.py`). [Measured](results/discovery.md) in Postgres and in Python: 29 of 39 columns seen, 4 of 19 innocent ones suspected. No machine learning, which the plan calls optional |
| F5 Policies | working | One extends another, templates, comparison, the organisation's rules (`service.py`) |
| F6 Invented data | working | Same length, order and person everywhere; names of five places. The same people in every copy is an option |
| F7 Databases | working | Postgres, MySQL, SQLite, Redis, each with one app; adapters of others can be added ([docs/ADAPTERS.md](docs/ADAPTERS.md)). Not MariaDB, and no database replicas |
| F8 Memory | working | All pages from outside, before and after, with the program each belongs to. No adapters for a runtime's own objects, such as Java's |
| F9 Files and storage | working | Every block of every disk; old logs left out on request (`options.py`). Encrypted data is not opened |
| F10 Cache and sessions | experimental | Redis and sessions of the example shop. No other app's own session format |
| F11 Credentials and identity | working | Passwords, tokens, hashes; each tried both ways. A new machine id and SSH host keys (`options.py`). Cloud accounts are found by form and not replaced with working ones |
| F12 App continuity | working | Same processes, health, answers, a policy's own checks (`options.py`) |
| F13 Bug preservation | working | In all 100 runs, and in three fixes tried side by side (`product.py`). One real bug, one made on purpose |
| F14 State comparison | working | Rows, queues, files, programs, ports; what was lost can refuse a copy (`options.py`) |
| F15 Privacy regression | working | Each job against the last verified one, and it can refuse: a policy that leaves out a column is refused, by name (`sdk.py`) |
| F16 Connected machines | experimental | Two, with one list, queues counted, opened on one sealed network, where they work together (`group.py`). Redis's queues only; connections open between them are not kept |
| F17 Library | working | Names, tags, lineage, archive (`product.py`, `service.py`) |
| F18 Workspaces | working | Shell, save and go back, clone, sleep, other size, limits by person (`product.py`, `service.py`). In the browser a shell takes a line at a time; SSH over `vx` |
| F19 Incidents | working | From the capture to the accepted fix, and exported (`product.py`) |
| F20 AI agents' workspaces | working | No way online, own role, a person accepts (`product.py`, `service.py`). Tried with scripts in an agent's place, not with a coding agent |
| F21 Command line | working | All of the plan's areas, `--json`, documented ends |
| F22 API and SDKs | working | About 90 routes with OpenAPI (`api.py`, `service.py`), webhooks (`hooks.py`). The three SDKs on a real job (`sdk.py`) |
| F23 CI | working | GitHub Actions on GitHub's own machine. Environments for pull requests, the wait for approval and GitLab: written and unit tested, not run there |
| F24 Schedules | working | A schedule runs by itself, a job waits for another (`service.py`); a paused one does nothing, a failed one is tried again (`sdk.py`). Renewal: unit tests |
| F25 Teams | experimental | Seven roles, projects, invitations, tokens that end (`service.py`). Single sign-on: tried with a provider of our own in tests, not with a real one |
| F26 Audit | working | A chained log, reports, retention, backup. No certification is claimed |
| F27 Resources | working | Limits, use, priorities; a job asks for room first (bug 013) |
| F28 Recovery | working | Killed at each of 16 stages on 31 December (`killed.py`). Interrupted jobs are cleared and begun again, not resumed half-way, as half a check proves nothing |
| F29 Security | working | [THREAT-MODEL.md](THREAT-MODEL.md), [SECURITY.md](SECURITY.md); dependencies checked at each push. Encryption of the disks is left to the computer |
| F30 Reports | working | Signed JSON, HTML, PDF, comparison of jobs (`product.py`) |
| F31 Web application | experimental | Every page of the plan, over the same API, with real data. Looked at in a browser; most buttons of the new pages not yet used on real virtax |
| F32 Live view | experimental | The stages as they happen, from the job's own journal |
| F33 Memory inspector | experimental | Each page of memory, before and after, by program, from a real job |
| F34 Design | experimental | The plan's colours and type, light and dark, narrow screens. Keyboard use not yet tried throughout |
| F35 to F42 | working | Proof, exact release, separate checker, values across pages, safe changes, limited clean-up and independence: see the second table |
| F43 Verification tests | working | `accuracy.py`, `proof.py`, `planted.py`, `killed.py`, and `nobody challenge`, which attacks Nobody's own defences |
| F44 Product | experimental | The whole of it can be run by anyone for nothing ([docs/DEPLOY.md](docs/DEPLOY.md)). No paid service, billing or support is offered |
| F45 Customers | not yet implemented | Nobody has used it yet but us |

## The engine

| Part | Status | What is true today |
| --- | --- | --- |
| Development host | experimental | virtax 0.1.29 on Boxd and 0.1.27 on the laptop, single node: on a Boxd machine (4 processors, 16 GiB, kernel 6.18.0-boxd7), and in a disposable VM under WSL2 on a laptop |
| Example shop | working | listmonk 6.2.0 and Postgres 17 with 200 invented customers, and the real bug triggered |
| Whole pipeline, `python -m nobody make` | working | **100 of 100 runs in a row verified** on 1 and 2 January on Boxd (8 processors), 130 to 141 s each: 8,781 to 8,891 matches in memory before, 0 after, 0 on disk, bug present, source unchanged. Signed files in `results/`. A real value put back after cleaning, in memory or on disk, is refused (`tests/live/planted.py`). One example app |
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
| SQLite | experimental | `examples/desk`: one whole job verified on 31 December (`results/sqlite.proof`): 7,713 matches in memory before, 0 after; 5 customers who were deleted and only in old pages of the log replaced too; every index checked by SQLite. One small app of our own, with a bug made on purpose. `proof.py` passed, and `planted.py`: a value put back in memory or on disk is refused |
| MySQL 8.0.30 or newer | experimental | `examples/desk/up.sh NAME mysql`: one whole job verified on 31 December in 2 min 41 s (`results/mysql.proof`): 15,948 matches in memory before, 0 after, 0 on disk; every page's checksum right, 5 indexes checked by MySQL, both database passwords new. One run of one small app of our own. `proof.py` passed, and a value put back in memory or on disk is refused |
| Daily copies and expiry | working | `make --replace`, `copies`, `expire`. `tests/live/daily.py` passed on 31 December: a refused job leaves yesterday's copy, a verified one takes its place, and a copy whose time is over is removed and does not open |
| F22 HTTP API | working | `nobody serve`, on 127.0.0.1 only, with a full and a reading token. It runs the same command. `tests/live/api.py` passed on 31 December: a job started, stopped and cleared up after; a whole job verified, its report, opened, closed, revoked, and nothing left behind. People with roles have their own tokens (F25) |
| F22 webhooks | working | `nobody hook`. Signed messages (standardwebhooks.com) about jobs and copies while `nobody serve` runs, sent again until they arrive, once and in order. `tests/live/hooks.py` passed on 1 January, with the receiver down at first and the service started again in between. To an address on the same machine only so far; https not tried live |
| F22 SDKs | experimental | `sdk`: Python and TypeScript over the API, Rust over the command. Tested against the real service with a stand-in for the engine; not used on a real job. They check webhooks. |
| F23 GitHub Actions | working | `action.yml` with `ci/run.py`. On 1 January on a machine of GitHub's own, with the help desk: the fix passed in 90 s, making the copy included, and the desk without it failed in 20 s with the same copy, as it has to ([run](https://github.com/0xaje/Nobody/actions/runs/53209844174)). |
| F43 accuracy of the checker | working | `tests/live/accuracy.py`: 1,200 invented values in each of 10 rows of forms, 0 missed, 0 lookalikes counted; compressed, encrypted and other unknown forms are not found, as `LIMITS.md` says. Results in `results/accuracy.md`. In random data, not in real memory |

No virtax bug has been confirmed. The bugs found in our own code are in `bugs/`.
