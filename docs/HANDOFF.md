# Handoff, 30 December 2026

Read `AGENTS.md` (rules), `SPEC.md` (all features, none may be dropped), `STATUS.md` (the truth), `DECISIONS.md`, then this.

## Next steps, in order

1. **Finish the wiper.** `crates/clean/module/nobody_wipe.c` builds with `build.sh VIRTAX_SOURCE` (4 to 5 minutes the
   first time). To do:
   - add `nobody-check occupied REGION`, which writes one bit per page that is not all zeros. Region offsets matched
     guest page numbers on a 2 GiB machine; machines over 3 GiB are untested;
   - replace the memory filling in `scrub()` (`crates/clean/src/main.rs`) by loading the module with `finit_module`, after
     sync, trim and dropping caches. `ECANCELED` is its success;
   - before that, lower `min_free_kbytes`, and set it back after. The kernel keeps small per-processor lists of free pages
     that the module does not empty yet (run the taking on each processor);
   - call it from `Job.clean` in `engine/nobody/pipeline.py`.
   Not known: whether the module loads, whether all symbols it needs are exported, and how fast it is.
2. **Explain the 24 of 200 sampled matches in larger kernel pages** and the 2 matches and 1 split on the disk.
   `nobody-check` prints each finding's place; `/proc/kpageflags` in the copy says what a page is.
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

`lab/build.sh`, `lab/job.sh` and `lab/tidy.sh` were tidied up from private scripts for this handoff and have not been run
in this form.

The VM's one worker has room for two or three 2 GiB machines, so tidy up after a job run with `--leave`. A sleeping laptop
breaks a run. Never touch the machine `shop-prod` except to capture it: it holds the triggered bug.

## Boxd

Nothing has been made there. Before spending credits, make one small machine and check that `/dev/kvm` exists and that the
kernel is 6.17 or later: virtax needs both. Do not install virtax 0.1.27 on Boxd until the organisers confirm it works with
their kernel. Stop machines when idle.
