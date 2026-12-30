# Handoff, 30 December 2026

Read `AGENTS.md` (rules), `SPEC.md` (all features, none may be dropped), `STATUS.md` (the truth), `DECISIONS.md`, then this.

## Next steps, in order

1. **Clear the last values in memory.** The wiper works and is connected: 9,060 matches fell to 53 in a whole job. Left,
   all found and explained on a fork:
   - about 40 in freed small kernel blocks (slab), left by network messages. Plan: in the module, on each processor,
     allocate, zero and free some hundreds of blocks of every `kmalloc` size and kind, before the pages are cleared;
   - 9 of the real database password in memory of virtax's own agent, which runs outside the container's process
     namespace, so that the cleaner cannot see it. `set_env` changes the record, but the agent's old copy stays. Plan:
     give the module the few credential pairs, to replace in every marked page.
2. **Clear the last values on disk.** Two old blocks of a deleted `.pgpass`. ext4 had set them aside for new small files,
   so neither the trim nor its map of free space shows them. Plan, before trimming in `scrub()`: with the app stopped,
   open and unlink a file, `fallocate` more than is free (it fails with `ENOSPC` and makes ext4 give such blocks back),
   close it and sync.
3. **Get one job to pass whole**, the bug check on the cleaned copy included.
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
breaks a run. Never touch the machine `shop-prod` except to capture it: it holds the triggered bug.

## Boxd

Nothing has been made there. Before spending credits, make one small machine and check that `/dev/kvm` exists and that the
kernel is 6.17 or later: virtax needs both. Do not install virtax 0.1.27 on Boxd until the organisers confirm it works with
their kernel. Stop machines when idle.
