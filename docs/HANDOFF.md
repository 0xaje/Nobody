# Handoff, 31 December 2026

Read `AGENTS.md` (rules), `SPEC.md` (all features, none may be dropped), `STATUS.md` (the truth), `DECISIONS.md`, then this.

## Next steps, in order

1. **Done on 31 December:** 4 of 4 whole jobs verified on Boxd, and `tests/live/planted.py` refused in memory and on disk.
   The Boxd lab has run virtax 0.1.29 since, as 0.1.27 could start a machine over another machine's memory. The laptop's
   lab still has 0.1.27. The kernel module works on both.
2. **Done on 31 December:** separation from the source, in the main command (decision 12, `nobody-sever`, `engine/nobody/sever.py`).
   It needs virtax built with `patches/virtax` (`patches/README.md` says how), which the Boxd lab runs. `lab/boxd.sh make`
   installs normal virtax. The laptop's lab has 0.1.27, for which the patch was not tried.
3. **Signed evidence** (Nobody Proof), then the hard and failure tests, ten runs, and on through `SPEC.md`.

A known limit: a part of a value whose other part is nowhere is not reported by the checker.

## Running it

In the WSL distribution, as root, with the lab VM running (`lab/vm.sh run`) and virtax installed in it
(`lab/install-virtax.sh`). In the VM, `~/virtax.env` holds virtax's address and token (never print it), `~/venv` has
`virtax==0.1.29 pynacl pyyaml bcrypt pytest`, and `examples/shop/up.sh` makes the example shop.

    lab/build.sh                      tests, then builds our three programs
    lab/job.sh --leave                one whole job, about 9 minutes; the journal is in ~/.nobody/jobs
    lab/vm.sh ssh 'bash -s' < lab/tidy.sh     removes what jobs left
    python -m pytest -q               unit tests, in the VM's ~/nobody

The kernel module is built on its own: `crates/clean/module/build.sh VIRTAX_SOURCE /root/target/module`. `lab/job.sh`
copies it into the VM.

The VM's one worker has room for two or three 2 GiB machines, so tidy up after a job run with `--leave`. A sleeping laptop
breaks a run: keep it plugged in, with standby off. Never touch the machine `shop-prod` except to capture it: it holds the triggered bug.

## Boxd

`lab/boxd.sh` makes and uses a machine there; its steps were first done by hand on 31 December, and the script as a whole has
been run from nothing (about 100 s). The organisers confirmed 0.1.27 on Boxd's kernel 6.18.0-boxd7; it needs `linux-headers-$(uname -r)`, which
`lab/install-virtax.sh` adds. A whole job takes about 70 s there. Hibernate the machine when idle: `lab/boxd.sh sleep`.

## Keeping secrets out

`git config core.hooksPath .githooks` turns on a check that stops a commit holding what looks like a password or key. On
30 December GitGuardian flagged commit a85aa0f (f926e06 after the authors were corrected): an invented password in
`tests/unit/test_record.py`. It was never a real one, and tests now make such values up as they run.
