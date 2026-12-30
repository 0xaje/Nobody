# Status

Labels: **working** (runs on real virtax and passes its tests), **experimental** (runs, limits or tests incomplete),
**blocked** (a named problem is being worked on), **not yet implemented**.

Last updated 30 December 2026.

| Group | Status | What is true today |
| --- | --- | --- |
| Development host | experimental | virtax 0.1.27 on Linux 7.0, in a disposable VM under WSL2 on a laptop. Single node |
| F8 memory inspection, outside part | experimental | `nobody-check memory` read all 262,144 pages of a running 1 GiB fork in 4.7 s: planted value found 25 times, control value 0 times |
| F9 disk inspection | not yet implemented | `nobody-check disk` reads a file or device; never run on a virtax disk |
| F38 values across pages | experimental | Unit tests, and 6 address spaces rebuilt from one live machine. No live planted split yet |
| F13 bug preservation | experimental | Bug chosen: listmonk issue 3331 (v6.2.0). Not yet reproduced on virtax |
| Everything else in F1 to F45 | not yet implemented | Specified in `SPEC.md` |

No copy has been cleaned, separated or released yet.
