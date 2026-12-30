# Handoff, 30 December 2026

Read `AGENTS.md` (rules), `SPEC.md` (all features, none may be dropped), `STATUS.md` (the truth), `DECISIONS.md`, then this.

## Next steps, in order

1. **Finish the checks on a cleaned copy.** In the last whole job (job-7e1c55a250) the outside check of memory was clean:
   524,288 of 524,288 pages read, 0 matches, 0 unresolved splits. The app was healthy, with the same processes. Then the
   disk check lost its connection. It now runs detached in the inspector (`_detached` in `engine/nobody/check.py`), on two
   processors, and lets go of the file cache as it reads. None of these three changes has been seen to finish yet.
2. On a fork, both old values on disk were gone after the scrub. No whole disk check has confirmed it.
3. **Run one whole job** (`lab/job.sh --leave`) and see it end verified, the bug check on the cleaned copy included. That
   bug check has never run.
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
