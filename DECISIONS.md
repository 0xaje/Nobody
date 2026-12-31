# Decisions

## 1. Development runs in a VM on a laptop (30 December 2026)

virtax needs Linux 6.17 or later and KVM. WSL2 gives KVM but an older kernel, so an Ubuntu 26.04 VM runs inside a WSL
distribution of its own (`lab/`). It costs nothing and can be erased. Timings from it are not benchmarks to publish as
virtax's own speed, and they stop being true if the laptop sleeps during a run.

## 2. Page edges are checked by halves

A value split across two pages that are not neighbours leaves at least half of itself at one page's edge. The checker
looks for those halves at every edge. If there are none, no split value exists, whatever the page order. If there are,
the guest's page tables decide, and what they cannot decide is inconclusive. Halves under five bytes also occur by
chance, so they are reported as not checked instead.

## 3. The real bug is listmonk issue 3331

https://github.com/knadh/listmonk/issues/3331, version 6.2.0, fixed by commit 9df31451. A malformed CSV line makes an
import return without closing its queue. A worker waits forever, holding an open database transaction, and the next valid
import of the same people waits on it. Restarting listmonk clears it.

What follows from the open transaction:

- Restarting Postgres would remove the bug, so the plan's fallback of a database restart cannot be used here.
- The transaction holds a lock on `subscribers`, which rebuilding the table or its indexes needs. Planned instead:
  replacements of the same length that also keep the sort order, so that the indexes stay right without a rebuild.
  Not yet built or proven.

The bug check starts an import, so it runs only in throwaway forks, never in the original or the copy to be released.

## 4. The machine's own record counts as a place to check

virtax keeps a machine's command line and variables in its control plane, outside the memory and the disks, and a point
carries them. A value or password there survives any cleaning of the guest, so the record has to be checked too.

## 5. The list of values is read in one fork and handed over sealed

Values are read in a throwaway fork, dead and uncommitted rows included. The cleaner prints a key for that run only, and
the list goes to it in a sealed box, so that virtax's agent in the guest never holds it in plain text.

## 6. Nothing inside a copy may be killed by a signal

Postgres is process 1 in the example's container. It adopts orphans, and takes one that a signal killed for a crash of
its own: it restarts, and the bug is gone. Helpers end by themselves, with time limits of their own.

## 7. The lab's clock is the processor's counter

On `kvm-clock` a forked machine's clock was seen to stand still. With `tsc` as the VM's clock, forks' clocks ran.

## 8. Freed memory is cleared from inside the kernel, in place

Filling memory from a process failed: in a fork the first use of a page is copied by the host, at about 1.3 MB/s here, so
time ran out. Taking all free pages in a kernel module froze the machine, as even the kernel's description of each page
has to be copied. Now the outside checker maps which pages hold anything, and the module asks for each of those, under
the allocator's lock, whether it is free, and clears it where it lies. The checker still judges the result.

## 9. What must stay the same process

The app's programs, the database server with its helpers, and every connection that holds a transaction open. Idle
connections come and go as the app likes, so they are not compared.

## 10. Postgres's log is read across its page headers

Each 8 KiB page of the write-ahead log begins with a header, also in the middle of a record, so a value there is in two
parts with 24 or 40 other bytes between them. The cleaner and the checker each join the parts, with code of their own. A
possible split that looked like chance led to this: 14 of a value's 16 bytes were really there.

## 11. Freed memory is cleared in rounds

The outside map of used pages is older than the command that uses it. Starting that command made virtax's agent copy the
old password into pages that were not on the map. Each round has a new map, and the rounds end when one finds nothing.

## 12. A copy is separated by merging its memory and writing its disks anew (31 December 2026)

**Memory.** The worker does not merge layers that another machine uses, but its host module does, and leaves them for the
others. `nobody-sever` asks the module for it, on the paused clean copy, just after a point was taken of it: then all the
copy holds is in the layers that are merged. The worker takes the chain from the module when it starts, so it is restarted,
which leaves the machines running. An old value under a newer page could stay in a layer unseen, so the check is made
again on the merged layer alone. In a trial the source's layer alone gave 15,457 matches, and the merged one 0.

**Disks.** Virtax merges no disk layers that hold data (its issue 3053). So `nobody-clean rewrite` writes the clean disk to a
new one, in a sealed machine, and `nobody-check same` compares the two byte for byte. Virtax starts a machine from a point
only over disks made of the point's own layers, and refused the new disk: "the devices do not line up with the point".
`patches/virtax` adds one narrow exception: a disk with the label `virtax.same-as` naming the point's disk. Size, readiness
and "nothing written since" are judged as before, and without the label nothing changes. The cluster takes the word of
whoever sets the label, so this is for operators only, and Nobody sets it only after the comparison.

The final machine is then started, frozen, and only then checked: what is released is what was checked. With normal virtax
such a job is refused with that reason. `separate_from_source: false` makes a copy that still rests on the source's layers.

## 13. The signed file has digests of the very bytes that were checked (31 December 2026)

The checker makes its digest of memory and of each disk while it searches them. After the last check the frozen point's own
bytes are read again, memory through a region over its layers and disks through new copies, and must give the same digests:
those of the point are signed, so what is released is what was checked. `nobody open` reads them a third time, from the copy
it has just started, sealed, before it says which machine it is.

`nobody-proof` judges a signed file from that file alone, and something missing counts as failed. The engine writes that a
copy is released only after that program allows it. The signature shows who signed and that nothing was changed since.

## 14. Every credential is tried both ways (31 December 2026)

In throwaway forks, the copy's password or token must work on the copy and fail on the source, and the source's the other way
round. That the right one works shows that the way of trying works. Postgres in Docker lets anyone in from 127.0.0.1, so
the database is tried over the machine's network address.

## 15. Clearing up is written down first (31 December 2026)

Each command writes a journal before it makes anything, and later what must stay. `nobody recover` takes up every journal
whose program is gone and that does not say it has cleared up. Things are found by the job's id in their names, also regions of
memory, as a crash can come before an id is written down.

## 16. A column that looks personal and is not in the policy stops the job (31 December 2026)

With `detect`, every column of the database is searched, and keys inside JSON too. What is found must be listed as a field or a
credential, or under `reviewed`, by a person. A warning would be passed over. It can miss some, and says so.

## 17. Redis: names by its own commands, values in memory (31 December 2026)

Redis finds a key by the hash of its name, so a name replaced in memory would never be found again. `nobody-clean redis rename`
renames keys, fields and members with Redis's own commands, keeping values, scores and times to live. Values are then
replaced in memory with everything else. Afterwards every name is looked up again and Redis writes its files anew.
A cache can know customers whom the database has forgotten, so emails and phones that only Redis has are listed too.

## 18. Connected machines: one moment, one list, all or none (31 December 2026)

The machines are paused together for the capture. Before that a guardian, a process of its own, waits to resume them, should the
program be killed. One list serves all, so a customer is the same invented person on each. Columns that share values are put in
order together, and refused when their databases sort them differently. Each copy is cleaned and checked by itself, then all are
started on one sealed network, where the policy's `together` check has to say `connected`. If one is not released, all that were
are revoked. Connections that were open between the machines are not kept, as each copy is first alone on its network.

## 19. The HTTP API runs the command (31 December 2026)

`nobody serve` starts the same `nobody` command for every action, so there is no second engine, and a job survives the service.
It listens on 127.0.0.1 only and checks the `Host` header, so that a web page elsewhere cannot reach it under another name.
One can only name a policy that lies in the service's folder. Taking policies or scripts from a request would let whoever has the
token run programs in copies of production. There is a second token that can only read.

## 20. SQLite: the cleaner brings its own (31 December 2026)

An app opens a SQLite file itself, so there is no server to ask, and images seldom have the `sqlite3` command. `nobody-clean` has
SQLite in it and opens the file beside the app, with the same locks. Values are replaced in place, as with Postgres (decision on
that above), as an open file cannot be exchanged under a running app. The log has a checksum for each page, so it is emptied before
the replacing and again after. Deleted rows stay in the log and in free pages, where no query shows them: `nobody-clean sqlite old`
reads those pages by the file format. A piece of a row whose ends cannot be told stops the job. At the end SQLite compares every
index with its table, and every listed column is read once more.

## 21. MySQL: its own commands for old data, in place for the rest (31 December 2026)

We tried it on a real server first, and looked for every value in its files and memory after each step. Rebuilding tables, emptying
undo logs, dropping binary logs, making the redo log anew and filling the buffer pool removed all old values from the files and from
the pages in memory. Scraps stayed in memory that the server had given back. So the cleaner also looks for anything like an email or a
phone in the server's memory and files that no column has. Those go on the list, are replaced, and are checked from outside like the rest.

Live values are replaced in place, so open connections go on. Each InnoDB page has a checksum, which the cleaner makes anew when the old
one was right; at the end every page is read and compared. Three things would have broken quietly: the adaptive hash index finds
rows by a hash of their old bytes, so it is off meanwhile; both logs have checksums over their contents, so new ones are started; and the
server remembers a hash of each password it let in, so the old password would still have opened the copy until `FLUSH PRIVILEGES`.

## 22. SDKs and CI only call what is there (31 December 2026)

The Python and TypeScript SDKs are one file each and speak to `nobody serve`; the Rust one runs the command. A test compares the first
two with the API's own description, so a new route cannot be forgotten. The CI script uses a valid copy again, but only one that the
independent `nobody-proof` accepts for this very policy. "There was no copy" has an exit code of its own, 3, as a CI that reads
it as a pass would hide the very thing it is for. The machine is removed when the test fails and when the CI job is cancelled.
A pull request from a fork must never run it: the runner is a machine of the owner's, and the test is the author's code.
