# Architecture

```text
operator's side                       virtax worker                         sealed networks
+------------------+   virtax SDK    +------------------------------+     +--------------------+
| nobody (Python)  | --------------> | source  --point-->  fork     | --> | copy               |
|  journal, policy |                 |                              |     |  app, Postgres     |
|  list of values  | -- sealed box ----------------------------------->   |  nobody-clean      |
|                  |                 | virtax-host module           |     |  nobody_wipe.ko    |
| nobody-proof     | <-- answers --- |  nobody-check  reads memory  |     +--------------------+
|  signing key     |                 |  nobody-sever  merges layers |     | inspector          |
+------------------+                 +------------------------------+     |  nobody-check disk |
                                                                          +--------------------+
```

| Part | Where | Does |
| --- | --- | --- |
| `engine/nobody` | Operator | Runs the stages, keeps the journal, holds the list of values in memory only |
| `crates/clean` | In the copy | Replaces values in files, process memory and Postgres's shared memory while every process is held still |
| `crates/clean/module` | In the copy's kernel | Clears freed pages, freed kernel blocks and network buffers, which no process can reach |
| `crates/check` | On the worker, and in the inspector | Reads all memory through virtax's host module and all blocks of the disks. Follows the guest's page tables, to join values that lie across pages |
| `crates/sever` | On the worker | Merges the copy's memory layers into one of its own |
| `crates/proof` | Anywhere | Signs the evidence. Judges a signed file from that file alone |
| `patches/virtax` | virtax's control plane | Lets a machine start from a point over a disk that was written anew |

## One job

1. **capture** a point of the running source, and note its processes, health and configuration.
2. **inventory**: in a throwaway fork, read the values, try the bug and look for personal data the policy lacks.
3. **seal**: fork again onto a new network with no way out, and try to get out.
4. **clean**, then test the app: same processes, same open transaction, whole indexes.
5. **freeze**: pause it and capture.
6. **separate**: merge the memory, write the disks anew, compare them byte for byte, start a machine on them, freeze that.
7. **check** the frozen machine from outside: record, memory, disks.
8. **test the bug** in a throwaway fork of it, and every credential both ways.
9. **take digests** of the point's own memory, disks and configuration.
10. **look at the source again**: it must be as it was.
11. **sign**, and have `nobody-proof` judge the signed file. Only its yes releases the copy.

The order matters: what is released is the frozen thing that was checked, not something like it.

`nobody together` does steps 1 and 2 for several machines at once, with one list, and the rest for each. Then it starts all the copies on
one sealed network, to see that they find each other. `nobody serve` has an HTTP API and a web page that start these same commands.

`nobody open` goes the other way: it judges the file, starts the copy sealed, reads its memory, disks and configuration
again, and gives it out only if all digests are the signed ones.

Why things are as they are is in `DECISIONS.md`. How each part was tested, and what was not, is in `STATUS.md`.
