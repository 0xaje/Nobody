# SDKs

- [Python](python/nobody_client.py) and [TypeScript](typescript/nobody.ts): the HTTP API of `nobody serve`. One file each, to copy
  into your project. They are on no package index.
- [Rust](rust/src/lib.rs): runs the `nobody` command where virtax is, and reads its JSON.

Python and TypeScript also have `webhook(secret, headers, body)`: it gives the message of a webhook back, or an error when Nobody
did not sign it in the last five minutes.

All of them reach the same engine as the command. None can approve a copy that its checks refused.
