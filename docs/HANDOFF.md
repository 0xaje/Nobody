# Handoff, 2 January 2027

Read `AGENTS.md` (rules), `SPEC.md` (all features, none may be dropped), `STATUS.md` (the truth), `DECISIONS.md`, then this.

## Next steps, in order

1. What `STATUS.md` calls experimental, and each "missing" in its first table. None may be dropped.
2. The web pages used on real virtax: each button, and all of it by keyboard.
3. The team's own steps are in `docs/SUBMIT.md`.

Run with today's programs: a hundred runs in a row, `product.py`, `group.py`, `service.py`, `options.py`, `sdk.py`,
`api.py`, `planted.py`, `approval.py`, `daily.py`, `hooks.py`. With those of 31 December or 1 January: `killed.py`, `proof.py`, `source_gone.py`, `fix.py`, `guard.py`.

A known limit: a part of a value whose other part is nowhere is not reported by the checker.

## Running it

In the WSL distribution, as root, with the lab VM running (`lab/vm.sh run`) and virtax installed in it
(`lab/install-virtax.sh`). In the VM, `~/virtax.env` holds virtax's address and token (never print it), `~/venv` has
`virtax==0.1.29 pynacl pyyaml bcrypt pytest`, and `examples/shop/up.sh` makes the example shop.

    lab/build.sh                      tests, then builds our four programs
    lab/job.sh --leave                one whole job, about 9 minutes; the journal is in ~/.nobody/jobs
    lab/vm.sh ssh 'bash -s' < lab/tidy.sh     removes what jobs left
    python -m pytest -q               unit tests, in the VM's ~/nobody

The kernel module is built on its own: `crates/clean/module/build.sh VIRTAX_SOURCE /root/target/module`. `lab/job.sh`
copies it into the VM.

The VM's one worker has room for two or three 2 GiB machines, so tidy up after a job run with `--leave`. A sleeping laptop
breaks a run: keep it plugged in, with standby off. Never touch the machine `shop-prod` except to capture it: it holds the triggered bug.

## The live tests

Run on the lab, from `~/nobody/engine`, with `. ~/virtax.env`, `NOBODY_PROGRAMS=$HOME/bin` and `PYTHONPATH=.`. Each says PASSED
or FAILED: `proof.py` (40 s), `planted.py`, `source_gone.py` (it deletes `shop-prod`: run `examples/shop/up.sh` after it),
`unreadable.sh`, `killed.py` (a quarter of an hour; name stages to run only those), `product.py` (4 min), `group.py` (5 min), `service.py` (3 min), `options.py` (4 min). Never copy new code there while one runs.

## Boxd

`lab/boxd.sh` makes and uses a machine there; its steps were first done by hand on 31 December, and the script as a whole has
been run from nothing (about 100 s). The organisers confirmed 0.1.27 on Boxd's kernel 6.18.0-boxd7; it needs `linux-headers-$(uname -r)`, which
`lab/install-virtax.sh` adds. A whole job takes about 2 minutes there. The machine has 8 processors and 32 GiB since 31 December. virtax's storage there is a file of 56 GiB, of which it keeps a quarter for what is new; a copy takes 3 GiB while it is made. `shop-cache` is a second shop, with Redis, that `shop-prod` is connected to. Wake it with `lab/boxd.sh wake`, which also sets its clock. Hibernate the machine when idle: `lab/boxd.sh sleep`.

## Keeping secrets out

`git config core.hooksPath .githooks` turns on a check that stops a commit holding what looks like a password or key. On
30 December GitGuardian flagged commit a85aa0f (f926e06 after the authors were corrected): an invented password in
`tests/unit/test_record.py`. It was never a real one, and tests now make such values up as they run.
