# Status

Labels: **working** (runs on real virtax and passes its tests), **experimental** (runs, limits or tests incomplete),
**blocked** (a named problem is being worked on), **not yet implemented**.

Last updated 31 December 2026.

| Group | Status | What is true today |
| --- | --- | --- |
| Development host | experimental | virtax 0.1.29 on Boxd and 0.1.27 on the laptop, single node: on a Boxd machine (4 processors, 16 GiB, kernel 6.18.0-boxd7), and in a disposable VM under WSL2 on a laptop |
| Example shop | working | listmonk 6.2.0 and Postgres 17 with 200 invented customers, and the real bug triggered |
| Whole pipeline, `python -m nobody make` | experimental | **First verified copy on 31 December** (job-1ed69bbf97, on Boxd, 67 s): memory and disk read whole, 0 matches, app healthy, bug present. 4 of 4 such jobs verified. With a real value put back after cleaning, in memory or on disk, both jobs were refused (`tests/live/planted.py`). On virtax 0.1.29 two of the first three jobs were refused, for real leftovers: a secret inside a base64 sign-in header, and a page of virtax's agent that moved after the map was made. Since both fixes: 7 of 7 cleanings with 0 matches in memory, 3 of 3 whole jobs verified, both planted values refused. One example app, one database |
| Sealing | experimental | In the copy, attempts to reach the internet, a name and the source's database all fail, while the same attempt inside works |
| Cleaning a live copy | experimental | listmonk and Postgres stay the same processes with the same open transaction. 200 customers, healthy, `amcheck` passes on 11 indexes. About 30 s on Boxd, 90 to 230 s on the laptop |
| F8 memory inspection from outside | experimental | 2 GiB in 7 to 20 s, 0 pages unread. In the last whole job: clean, 0 matches |
| Freed memory | experimental | `nobody_wipe` clears free pages, freed kernel blocks and network buffers. One whole job, 0 matches after it |
| virtax's agent in the guest | experimental | The module replaces the old password in its memory, also where it lies across two pages, in rounds until one finds none |
| F9 disk inspection | experimental | A 10 GiB disk read whole in 15 to 64 s: 0 matches, 0 splits in the verified copy |
| F38 values across pages | experimental | Finds values that a header of Postgres's log cuts in two (5 real ones found on a disk an earlier version had passed over). Unit tests. **Limit:** a part of a value whose other part is nowhere is not reported |
| F13 bug preservation | experimental | Present in a verified copy. In a fork of a cleaned copy, absent after restarting listmonk, as in the original. Not tried against the public fix |
| Machine record in the control plane | experimental | The copy's variables get the invented password, and the frozen point's record is checked: 0 values. Machines with secrets from a store are refused |
| Separation (F41, F42) | experimental | In the main command on virtax 0.1.29 with `patches/virtax`. Memory is merged into one layer of the copy's own (0 matches in that layer alone), and the disk is written anew and compared byte for byte over 10 GiB. **With the source machine and every other point deleted, the copy still works:** 200 customers, bug present, memory and disk read whole with 0 matches (`tests/live/source_gone.py`). 3 of 3 whole jobs with separation verified, about 107 s each. Values planted in memory and on disk still refused. Normal virtax refuses the new disk, and the job is then refused. One worker, one example app. See decision 12 |
| Nobody Proof | experimental | Signed evidence, judged by a program of its own from the file alone. `tests/live/proof.py` passed 11 of 11 on 31 December, before the later changes: 302 single-byte changes never genuine; expired, revoked or wrong-policy files, and files signed for other memory, disks or configuration, open nothing |
| Release and `nobody open` | experimental | A copy is released only after its proof allows it, and opened only if memory, disks and configuration are read again with the same digests |
| Credentials tried both ways | experimental | The database password, an API token and an account's password: the copy's fail on the source and work on the copy, and the other way round. 3 of 3 in a verified job (job-5e6d52dd15) |
| F6 detection | experimental | `nobody detect`, and in the main command: a column that looks personal and is not in the policy stops the job. In the example it found the 3 listed columns and 5 others, which are listmonk's own settings and account names. Email, phone, card and name; Postgres only. Not measured for what it misses |
| Recovery after a crash | experimental | Killed at each of 16 stages (`tests/live/killed.py`): nothing was ever released, the copy was sealed, production was the same. Clearing up afterwards failed in 3 cases, see bugs 005 and 006: fixed, and being tested again |
| Unreadable data | experimental | A disk with one page that cannot be read: inconclusive (`tests/live/unreadable.sh`) |
| Offline report | experimental | `nobody report`: one HTML page from the signed file, no script and no network. Unit tests |
| Setup on a fresh server | not yet proven | `lab/server.sh` was written from steps that were each run, but has not been run as a whole |
| Everything else in F1 to F45 | not yet implemented | Specified in `SPEC.md`. That includes the API, web application, teams, connected machines, daily copies and other databases |

No virtax bug has been confirmed. The bugs found in our own code are in `bugs/`.
