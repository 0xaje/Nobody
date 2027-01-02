# Security

Please report a problem in Nobody that could expose data through a private advisory on this repository (Security, Report a
vulnerability), not in a public issue. Do not include real customer values, passwords or keys.

Problems in virtax itself go to contact@boxd.sh.

What Nobody needs on the worker: root, to read a machine's memory through virtax's control device, and to restart the worker
after a merge. It opens no port. The signing key is made on first use as `~/.nobody/proof.key`, readable by its owner only,
and is never copied into a machine. Give others `proof.key.pub`.

**What we depend on** is checked on every push and every week: known holes in Python packages (`pip-audit`) and in Rust crates (`cargo audit`),
with a list of all parts for each (CycloneDX). See [checks.yml](.github/workflows/checks.yml). Versions of crates are fixed in `Cargo.lock`. The
digest of each program that took part in a job, the engine, and the adapter if it was somebody else's, are in the job's signed file.

**Secrets on disk**, all in `~/.nobody`, readable by their owner only: the signing key, the key for repeated invented names if a
policy asks for it, tokens of the service, and the secret for single sign-on. Of people's tokens only digests are kept. Encrypt the disk below it if the
host can be stolen: Nobody does not encrypt files itself. Between the service and a browser, https comes from what stands in front of
it ([docs/DEPLOY.md](docs/DEPLOY.md)).

Everything in the examples is invented, and made anew by each run. `.githooks/pre-commit` stops a commit that looks as if it
holds a key or password: turn it on with `git config core.hooksPath .githooks`.
