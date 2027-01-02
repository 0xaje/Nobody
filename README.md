# Nobody

**Production, with nobody in it.** Nobody turns a running virtax machine into a separate working copy that keeps the real bug
and holds none of the customer values you list.

**100 of 100 runs in a row were verified on real virtax, in about 2 minutes 13 seconds each.** Each has a [signed file](results/README.md).

| Checked from outside | Ordinary virtax copy | Nobody copy |
| --- | --- | --- |
| Listed customer values and passwords in memory | **about 8,800** | **0** |
| on disk, every block, deleted files included | not cleaned | **0** |
| The app and database are the same running processes | yes | yes |
| The real bug ([listmonk #3331](https://github.com/knadh/listmonk/issues/3331)) | present | **present** |
| Has a way out to the internet or to production | as you set it | none, and tried |
| Passwords and API token work on the original | yes | **no**, each tried |
| Needs production's memory and disk layers | yes | **no**: still works with production deleted |

Some bugs live only in a running process. This one does: an import hangs until listmonk is restarted, so a database dump or a
restart loses it. The people who could fix it should not have to be given the customers to see it.

## Run it

On an empty Ubuntu 24.04 server (x86-64, KVM, kernel 6.17 or later, 16 GiB of memory, 60 GiB of disk) **that you can erase**:

    git clone https://github.com/0xaje/Nobody && cd Nobody
    lab/server.sh

That installs virtax 0.1.29, builds it with our small patch, builds Nobody, starts an example shop with 200 invented customers
and the real bug, and makes a copy. It took 22 minutes [on an empty GitHub machine](https://github.com/0xaje/Nobody/actions/runs/52982989241),
16 of them building virtax. After that, the one command is:

    nobody make shop-prod --policy examples/shop/privacy.yaml --bug examples/shop/checks/bug.sh

It ends with VERIFIED, REFUSED or INCONCLUSIVE, and a signed file. Only VERIFIED releases a copy.

| Then | |
| --- | --- |
| `nobody proof verify JOB.proof` | judges the signed file by itself |
| `nobody open JOB.proof` | reads the copy again, and starts it only if it is still byte for byte what was checked |
| `nobody report JOB.proof --out page.html` | a page that opens offline, with memory before and after |
| `nobody detect --policy FILE` | suggests columns with personal data that the policy misses |
| `nobody revoke JOB`, `nobody recover` | withdraws a copy; clears up after a crash |
| `nobody make ... --replace`, `nobody expire` | [a fresh copy every day](examples/daily.md): the last good one stays until the next has passed |
| `nobody serve --policies DIR` | an HTTP API and a web page on this computer, that run these same commands. [SDKs](sdk/README.md) for Python, TypeScript and Rust |
| `nobody person add NAME --role ROLE`, `nobody approve JOB`, `nobody audit` | roles for the API, approval by a second person when the policy asks for it, and a log of what was done |
| `nobody hook add NAME URL` | signed webhooks: what happened to jobs and copies, sent while `nobody serve` runs |
| `ci/run.py --policy P --test T` | [in CI](ci/README.md): runs your test against a sealed copy of production, for GitHub Actions ([a run](https://github.com/0xaje/Nobody/actions/runs/53209844174)), GitLab and others |

## How it uses virtax

- **Live points and forks.** The source is captured while it runs. Everything else happens in forks, each alone on a new
  network with `egress` off. The source is only read, and looked at again at the end.
- **Memory read from the host.** `nobody-check` reads all of a machine's memory through virtax's host module, page by page,
  and walks the guest's page tables to join values that lie across two pages. The guest is not asked, and cannot lie.
- **A merge of memory layers.** A fork's memory rests on its source's layers. Virtax does not merge layers that another machine
  uses. `nobody-sever` has the module merge them under the paused clean copy, so the old values underneath are gone too.
- **A disk written anew,** compared byte for byte, and a [small patch to virtax](patches/README.md) that lets a machine go on
  from a point over such a disk.
- **A kernel module in the guest,** built for virtax's own guest kernel, that clears freed memory no process can reach.
- **The control plane's record.** Variables and commands are kept outside memory and disk. They are cleaned and checked too.

## What was hard

- **Cleaning without a restart.** The bug holds a database transaction open, so Postgres cannot be restarted and tables cannot
  be rebuilt. Files and shared memory are changed together while every process is held still. The invented values have the
  same length and sort the same way, so the indexes stay right, and Postgres's own `amcheck` confirms it.
- **Values hide.** In freed memory, network buffers, base64 sign-in headers, across the page headers of Postgres's log, in
  virtax's own agent, and in the memory of the very cleaner that removes them. The outside check found each of these and refused
  the copy, until each was dealt with. See [bugs/](bugs/README.md) and [DECISIONS.md](DECISIONS.md).
- **Being sure.** The cleaner is never believed. The checker shares no code with it, and one page it cannot read means
  no release.
- **Releasing exactly what was checked.** The checks and the signed file have digests of the same bytes: memory, disks and
  configuration.

## Results

- **A hundred runs in a row, each listed however it ended:** [results/](results/README.md). All were verified: 8,781 to 8,891 matches in
  memory before, 0 after, in 2 GiB of memory and 10 GiB of disk read whole, with the bug in every copy. Reading memory from the host goes at 2.35 GiB a second. Ten runs
  two days before found 13,259 to 14,147 before cleaning. Why it was more then was not looked into.
- **An app with SQLite:** [verified](results/sqlite.proof), with five deleted customers, who were only in old pages of its log, found and
  replaced as well. The example, a [small help desk](examples/desk/inside/desk.py), and its bug are ours.
- **With Redis beside Postgres:** [verified too](results/redis.proof), with customers that are only in Redis found and replaced, and
  all 207 keys looked up again.
- **Listmonk's own public fix, tried in the copy** ([test](tests/live/fix.py)): the bug is there; after a restart it is gone, so it is
  live state; the same broken file brings it back; with the fix, it does not. All without a customer.
- **After the copy** ([test](tests/live/product.py)): a workspace with a shell for each developer and one for an AI agent that cannot go online, three fixes
  tried side by side, a second person who accepts one, and the incident exported. The same [over HTTP](tests/live/service.py), by people with different rights.
- **Two connected machines** copied together (`nobody together`, [test](tests/live/group.py)): both verified ([1](results/together-shop-prod.proof),
  [2](results/together-shop-two.proof)). Each customer is the same invented person on both, and the copies find each other again.
- **An app with MySQL 8.0:** [verified](results/mysql.proof). The same help desk: 15,948 matches in memory before, 0 after, and 0 on
  disk. Every page's checksum and every index of its tables is right afterwards, and the bug is still there.
- **Killed at each of its stages:** nothing was ever released, the copy had no way out, and production was unchanged.
  `nobody recover` first left things behind in 3 cases ([bugs 005 and 006](bugs/README.md)). Fixed, and all stages pass.
- **A real value put back after cleaning,** in memory or on disk: refused, by the check that should see it.
- **Production and every other machine and point deleted:** the copy still ran, with its bug, 0 matches and none of production's memory layers.
- **The signed file attacked:** any changed byte, an expired, revoked or other policy's file, or one signed for other memory,
  another disk or another configuration opens nothing.
- **The checker measured:** 1,200 values in each of 10 readings, 0 missed, and 0 of as many lookalikes counted. What it cannot
  read, such as compressed data, is [listed too](results/accuracy.md).
- **A disk with one unreadable page:** inconclusive.

Each has its test in [`tests/live`](tests/live).

## Limits

One real example app, with Postgres and with or without Redis, one small one of our own with SQLite or MySQL, one virtax worker, x86-64. Only listed values are looked for, in the forms named in
[LIMITS.md](LIMITS.md), and not inside compressed or encrypted data. The signature shows that the result was not changed, not
that the check was right. Every part of [the plan](SPEC.md) that is code has been begun, and not every one is finished: [STATUS.md](STATUS.md) says for each what was tried on real virtax, what only in unit tests, and what is missing.

More: [ARCHITECTURE.md](ARCHITECTURE.md), [THREAT-MODEL.md](THREAT-MODEL.md), [SECURITY.md](SECURITY.md),
[RECOVERY.md](RECOVERY.md).

## What was built during the hackathon

All of it, from 30 December 2026: the engine, the four Rust programs, the kernel module, the virtax patch, the example and the
tests. No earlier code was used. It was written with AI assistance (Claude), directed and approved by the team.

Other people's work it stands on: [virtax](https://github.com/boxd-sh/virtax), [listmonk](https://github.com/knadh/listmonk),
Postgres, and the libraries in `Cargo.lock` and `pyproject.toml`. [Ferry](https://github.com/iftikar0016/ferry), which reports
moving running machines between clusters, and Porta, another entry, taught us something while planning. No code was taken from
either.

## Licence

Apache-2.0 ([LICENSE](LICENSE)), except the kernel module `crates/clean/module` (GPL-2.0) and `patches/virtax`, which is under
virtax's own licence.
