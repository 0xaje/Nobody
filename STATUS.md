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
| Cleaning a live copy | experimental | listmonk and Postgres stay the same processes with the same open transaction. 200 customers, healthy, `amcheck` passes on 11 indexes. Takes about 230 s |
| F8 memory inspection from outside | experimental | 2 GiB in 8 to 20 s, 0 pages unread. In the last whole job 9,000 matches before cleaning, 53 after |
| Freed memory | experimental | `nobody_wipe` clears the free pages an outside map marks, and threads' network buffers, in 2 to 24 s. Small freed kernel blocks still hold about 40 values |
| virtax's agent in the guest | blocked | Its memory keeps the machine's old password. The cleaner cannot see it from the container |
| F9 disk inspection | experimental | A 10 GiB virtax disk read whole in 120 to 145 s. 2 matches and 1 unresolved split remain, in blocks ext4 has set aside |
| F38 values across pages | experimental | Unit tests, and real address spaces rebuilt. No live planted split yet |
| F13 bug preservation | experimental | In forks of the source the bug check says present as captured and absent after restarting listmonk. **Not yet run on a cleaned copy**, nor against the public fix |
| Machine record in the control plane | experimental | The copy's variables get the invented password, and the frozen point's record is checked: 0 values. Machines with secrets from a store are refused |
| Everything else in F1 to F45 | not yet implemented | Specified in `SPEC.md`. That includes separation, signed evidence, the final CLI, API, web app and other databases |

No copy has been separated or released yet. No virtax bug has been confirmed, so `bugs/` is empty.
