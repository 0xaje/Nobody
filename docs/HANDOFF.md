# Handoff, 30 December 2026

Read `AGENTS.md` (rules), `SPEC.md` (all features, none may be dropped), `STATUS.md` (the truth), `DECISIONS.md`, then this.

## Next steps, in order

1. **Explain the one possible split value on disk.** The last whole job (job-7e1c55a250) had a clean memory check: every
   page read, 0 matches. Its frozen disk was then checked apart from the job, detached: 2,621,440 of 2,621,440 pages read,
   0 matches, but 1 value that may be split across pages, so the answer is inconclusive and the copy may not be released.
   One such split was there in earlier jobs too. Have the checker say where it is, then see what lies there: a real half of
   a value has to be cleared, and one that chance explains has to be proven so. Do not loosen the rule to pass.
   That check took 653 s, on battery and before the checker let go of the file cache; measure it again.
2. **Done on 31 December: the bug check on a cleaned copy.** In a fork of the same frozen copy: 200 customers and healthy,
   bug present, absent after restarting listmonk. The day before, virtax did not answer there; the laptop was on battery
   and short of memory, and the cause was not shown.
3. **Run one whole job** (`lab/job.sh --leave`) and see it end verified, the bug check on the cleaned copy included. The
   VM was restarted on 31 December: `shop-prod` lost its open transaction, so trigger the bug again first.
4. **Prove refusal:** plant a listed value after cleaning, and see the job refused.
5. **The machine's own record:** the database password in the machine's variables travels with a point.
6. **Separation** from the source: delete the source and its points, `merge`, `export`. Then signed evidence, and on
   through `SPEC.md`.

## Running it

In the WSL distribution, as root, with the lab VM running (`lab/vm.sh run`) and virtax installed in it
(`lab/install-virtax.sh`). In the VM, `~/virtax.env` holds virtax's address and token (never print it), `~/venv` has
`virtax==0.1.27 pynacl pyyaml bcrypt pytest`, and `examples/shop/up.sh` makes the example shop.

    lab/build.sh                      tests, then builds both programs
    lab/job.sh --leave                one whole job, about 9 minutes; the journal is in ~/.nobody/jobs
    lab/vm.sh ssh 'bash -s' < lab/tidy.sh     removes what jobs left
    python -m pytest -q               unit tests, in the VM's ~/nobody

The kernel module is built on its own: `crates/clean/module/build.sh VIRTAX_SOURCE /root/target/module`. `lab/job.sh`
copies it into the VM.

The VM's one worker has room for two or three 2 GiB machines, so tidy up after a job run with `--leave`. A sleeping laptop
breaks a run: keep it plugged in, with standby off. Never touch the machine `shop-prod` except to capture it: it holds the triggered bug.

## Boxd

Nothing has been made there. Before spending credits, make one small machine and check that `/dev/kvm` exists and that the
kernel is 6.17 or later: virtax needs both. Do not install virtax 0.1.27 on Boxd until the organisers confirm it works with
their kernel. Stop machines when idle.

Boxd's documentation shows a machine on kernel 6.18 and `/dev/kvm` handed on to a container. Neither has been tried by us.

## Keeping secrets out

`git config core.hooksPath .githooks` turns on a check that stops a commit holding what looks like a password or key. On
30 December GitGuardian flagged commit a85aa0f (f926e06 after the authors were corrected): an invented password in
`tests/unit/test_record.py`. It was never a real one, and tests now make such values up as they run.
