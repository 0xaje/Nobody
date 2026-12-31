# Security

Please report a problem in Nobody that could expose data through a private advisory on this repository (Security, Report a
vulnerability), not in a public issue. Do not include real customer values, passwords or keys.

Problems in virtax itself go to contact@boxd.sh.

What Nobody needs on the worker: root, to read a machine's memory through virtax's control device, and to restart the worker
after a merge. It opens no port. The signing key is made on first use as `~/.nobody/proof.key`, readable by its owner only,
and is never copied into a machine. Give others `proof.key.pub`.

Everything in the examples is invented, and made anew by each run. `.githooks/pre-commit` stops a commit that looks as if it
holds a key or password: turn it on with `git config core.hooksPath .githooks`.
