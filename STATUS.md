# Status

Labels: **working** (runs on real virtax and passes its tests), **experimental** (runs, limits or tests incomplete),
**blocked** (a named problem is being worked on), **not yet implemented**.

Last updated 31 December 2026.

| Group | Status | What is true today |
| --- | --- | --- |
| Development host | experimental | virtax 0.1.27 on Linux 7.0, in a disposable VM under WSL2 on a laptop. Single node |
| Example shop | working | listmonk 6.2.0 and Postgres 17 with 200 invented customers, and the real bug triggered |
| Whole pipeline, `python -m nobody make` | blocked | The last whole job passed every stage up to the memory check, then lost its connection in the disk check. **No copy has ever been verified** |
| Sealing | experimental | In the copy, attempts to reach the internet, a name and the source's database all fail, while the same attempt inside works |
| Cleaning a live copy | experimental | listmonk and Postgres stay the same processes with the same open transaction. 200 customers, healthy, `amcheck` passes on 11 indexes. Takes about 230 s |
| F8 memory inspection from outside | experimental | 2 GiB in 7 to 20 s, 0 pages unread. In the last whole job: clean, 0 matches |
| Freed memory | experimental | `nobody_wipe` clears free pages, freed kernel blocks and network buffers. One whole job, 0 matches after it |
| virtax's agent in the guest | experimental | The module replaces the old password in its memory. One whole job, 0 matches after it |
| F9 disk inspection | experimental | A 10 GiB disk of a cleaned copy read whole by the detached check: 0 matches, 1 possible split value not explained, so inconclusive |
| F38 values across pages | experimental | Unit tests, and real address spaces rebuilt. No live planted split yet |
| F13 bug preservation | experimental | In a fork of a cleaned copy (job-7e1c55a250) the bug check says present, and absent after restarting listmonk, as in the original. Seen once, apart from a whole job. Not tried against the public fix |
| Machine record in the control plane | experimental | The copy's variables get the invented password, and the frozen point's record is checked: 0 values. Machines with secrets from a store are refused |
| Everything else in F1 to F45 | not yet implemented | Specified in `SPEC.md`. That includes separation, signed evidence, the final CLI, API, web app and other databases |

No copy has been separated or released yet. No virtax bug has been confirmed, so `bugs/` is empty.
