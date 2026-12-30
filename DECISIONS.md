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
