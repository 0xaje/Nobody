# Status

Labels: **working** (runs on real virtax and passes its tests), **experimental** (runs, limits or tests incomplete),
**blocked** (a named problem is being worked on), **not yet implemented**.

Last updated 30 December 2026.

| Group | Status | What is true today |
| --- | --- | --- |
| Development host | experimental | virtax 0.1.27 on Linux 7.0, in a disposable VM under WSL2 on a laptop. Single node |
| Example shop | working | listmonk 6.2.0 and Postgres 17 with 200 invented customers, and the real bug triggered |
| Whole pipeline, `python -m nobody make` | blocked | Every stage up to the disk check has run. The copy is refused, because the outside check still finds listed values. **No copy has ever been verified** |
| Sealing | experimental | In the copy, attempts to reach the internet, a name and the source's database all fail, while the same attempt inside works |
| Cleaning a live copy | experimental | listmonk and Postgres stay the same processes with the same open transaction. 200 customers, healthy, `amcheck` passes on 11 indexes. Takes about 216 s |
| F8 memory inspection from outside | experimental | 2 GiB in 10 to 20 s, 0 pages unread. 9,060 matches before cleaning, 3,571 after |
| Freed memory | blocked | The 3,571 matches sit in free pages. Sampled: 176 of 200 in free memory, 24 in larger kernel pages not yet explained |
| `nobody_wipe` kernel module | not yet implemented | Written, and it builds for virtax's guest kernel. **Never loaded, not connected to the pipeline** |
| F9 disk inspection | experimental | A 10 GiB virtax disk read whole in about 123 s. 2 matches and 1 unresolved split remain after cleaning, cause unknown |
| F38 values across pages | experimental | Unit tests, and real address spaces rebuilt. No live planted split yet |
| F13 bug preservation | experimental | In forks of the source the bug check says present as captured and absent after restarting listmonk. **Not yet run on a cleaned copy**, nor against the public fix |
| Machine record in the control plane | not yet implemented | A point carries the database password in the machine's variables. Neither checked nor cleaned |
| Everything else in F1 to F45 | not yet implemented | Specified in `SPEC.md`. That includes separation, signed evidence, the final CLI, API, web app and other databases |

No copy has been separated or released yet. No virtax bug has been confirmed, so `bugs/` is empty.
