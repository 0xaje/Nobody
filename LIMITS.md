# Limits

What Nobody does not do, or does not prove. A verified copy is one in which the listed values were not found in the places
and forms below. It is not a promise that no personal data is left.

**What is looked for**

- Only the values of the fields and credentials that the policy lists. `detect` suggests more columns, and it misses some: 10 of 39 invented ones in [the measurement](results/discovery.md), such as names of places whose given names it does not know.
- As UTF-8, UTF-16, base64 in all three alignments, hexadecimal, URL-encoded and JSON-escaped text; emails in any letter case.
- Compressed files (gzip, bzip2, xz, zip, and zstd where the machine has its tool) are opened in the source's fork. One that holds a
  listed value has to be dropped by the policy, or the job is refused. Nothing compressed is opened in memory, and nothing encrypted.
- With `invent: {repeat: true}`, a customer becomes the same invented person in every copy. Whoever has the key for that can test whether
  a person they guess is among the customers. Keep it as you keep the signing key. In a column with an index, the invented values have to sort as the
  real ones do. Their first letters therefore stay the same only until a customer is added or removed.
- Invented phone numbers look real, so one may happen to be somebody's. A copy cannot reach the outside, so nobody is called.
- Postgres values that are compressed or stored apart from their rows are refused.
- Values so short that they turn up by chance are counted in `values_too_short` and not looked for.
- Part of a value whose other part is nowhere is not reported.

**Where**

- All of the machine's memory, every block of its disks, and virtax's record of it (its variables, command and labels).
- A page that cannot be read makes the result inconclusive.

**What it works with today**

- Machines with Postgres in them, and Redis if there is one. The example, listmonk 6.2.0 with Postgres 17 and 200 invented
  customers, is the only real app it was tried on.
- SQLite: one file, in UTF-8. Refused: tables WITHOUT ROWID, rows longer than a page in a listed table, virtual tables such as
  full-text indexes, page checksums and encryption, an open transaction. Names of deleted people are found while their table still
  has the page they were on; their emails and phones wherever they are in the file or its log. Tried on a small app of our own.
- A copy ends by the clock of the machine that checks it. Where that clock is behind, it can be opened for as much longer.
- Each job restarts virtax's worker once, near its end. Machines go on running, but what asks the worker for something in those
  seconds fails, such as a `vx machine exec` of somebody else. Nobody's own commands wait for each other.
- MySQL 8.0.30 or newer with InnoDB, not MariaDB. Refused: an open transaction, compressed, encrypted or partitioned tables,
  full-text indexes, histograms, indexes of expressions, rows longer than 7,000 bytes, a buffer pool over 1 GiB. Emails and phones
  of deleted people are looked for in the server's own memory and files. Their names are only cleared away with old pages, and
  nothing checks that none is left in the server's freed memory.
- In Redis, emails and phones that no listed field has are found by their form. Names of people that only Redis has are not found.
- Connected machines: two were tried, on one worker. Connections open between them are not kept. A database replica and its primary are
  not supported: a replica that streams would be cut off.
- Queues: what waits in Redis's lists and streams is counted before and after. RabbitMQ, Kafka and other brokers have no adapter. Their
  memory and files are cleaned and checked like those of any program, but nobody tried whether they then still work.
- Stand-ins for outside services take mail and web requests, with TLS or without. For TLS the workspace trusts an authority made for it. A program that read its list
  of authorities before that, or brings a list of its own, as Java, Node.js and some Python libraries do, has to be given `/run/nobody-standin.pem` or started again. An app that
  calls an address by number is only seen to try in vain.
- People have roles in the API only: whoever can run the command on the computer can do everything. The API listens on one computer, and needs something in front of it for https. Whoever may put files in its policies folder can run scripts in
  copies.
- virtax 0.1.29 with the patch in `patches/virtax`, on one worker, on x86-64. With normal virtax a separate copy is refused.
- Values are replaced by others of the same length. A copy that keeps checksums over them would be refused or break, and
  the app's own checks have to show that.

**What the proof says**

- The signature shows that the file was not changed, and which key signed it. It does not prove that the checks were right.
- Whoever has the signing key, or is root on the worker, can make a false one. See `THREAT-MODEL.md`.
- It is about the copy as it was checked. What a machine made from it does later is not covered.
- The label `virtax.same-as` is taken on trust by the patched virtax. Nobody sets it only after comparing the disks.
