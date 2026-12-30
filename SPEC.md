# Nobody: build master plan

Dec 30, 2026

Nobody is a complete infrastructure product, built in three layers. This is the single master specification for the code area. **No feature may be removed from it without the owner’s approval.** Technical dependencies decide the order of work, not the scope.

## 1. The product in one page

|  |  |
| --- | --- |
| **Name** | Nobody |
| **Tagline** | Production, with nobody in it. |
| **Closing line** | The bug came with us. The customers didn’t. |
| **What it does** | Turns a running virtax machine into a separate, working copy that keeps the bug and contains no listed customer value |
| **Competition** | [Virtax holiday hackathon](https://virtax.dev/hackathon/) |
| **Closes** | 2 January 2027, 23:59 Lagos time. Our own target is 20:00 |
| **Main command** | `nobody make shop-prod --policy privacy.yaml --bug checks/bug.sh` |

**The claim we must prove:** this copy still runs the same process, still shows the same real bug, holds no listed customer value in the places and forms we checked, and does not depend on production’s stored memory or disk layers.

Any part of that claim that is not proven must be removed from the README and the video.

## 2. Where each idea came from

### Claude’s original design

- Copy the running machine, seal the copy and clean it
- Clean the database, process memory, file cache, old logs and deleted disk space
- Check the result from outside the machine
- Refuse release if anything is left
- Postgres, MySQL and Redis
- Automatic detection of sensitive data
- Several connected machines cleaned together
- Scheduled clean copies
- One report page

### What ChatGPT added

- Proof that the bug survives cleaning
- “Inconclusive” as a result, treated as a refusal
- Coverage shown beside every result
- Hard tests with planted values
- Signed evidence with no customer values or raw hashes of them
- A separate clean copy that does not rest on production’s layers
- Safe behaviour if Nobody itself crashes
- A policy file with an expiry time
- Before-and-after comparison of important state

### Added in our discussion

- Use a **real bug from a real open-source application**
- Move the separate clean copy near the front of the build
- Report any genuine virtax problem we find

### The complete product

ChatGPT’s full specification, approved by the owner, adds the developer product and the commercial platform: environments, library, workspaces, incidents, AI agent workspaces, policies, API, SDKs, web application, teams, audit, automation and resource management. It also adds Nobody Proof and the engineering corrections in F35 to F43.

## 3. Core features and the three layers

| # | Feature | From | Finished when |
| --- | --- | --- | --- |
| 1 | Copy and seal | Both | The copy runs with no route in or out, and production is unchanged |
| 2 | Clean the live copy | Claude | The app keeps its process and passes its health checks |
| 3 | Outside check | Claude | Every planted value is found, and a clean copy returns zero |
| 4 | Real bug preserved | ChatGPT and discussion | The same bug check fails the same way before and after |
| 5 | Separate clean copy | ChatGPT | The copy works after production’s points and layers are gone |
| 6 | Refuse by default | Both | Found, unread or interrupted always means not released |
| 7 | Hard tests | ChatGPT | All planted-value tests in section 9 pass |
| 8 | Signed evidence | ChatGPT | Changing one byte makes verification fail |
| 9 | Login and credential replacement | ChatGPT | The copy’s login and keys do not work on the original |
| 10 | MySQL and Redis | Claude | Each passes the same tests as Postgres |
| 11 | Automatic detection | Both | Finds the seeded emails, phones, cards and names, with misses reported |
| 12 | Connected machines | Both | One customer has the same invented identity on both machines |
| 13 | Daily copies and expiry | Both | A scheduled run replaces the old copy only after a pass |
| 14 | Report page | Both | Every number comes from the signed evidence file |
| 15 | Public run | Both | Anyone can repeat the core result with one command |

### The three layers

All three layers belong to the product. The 15 features above are the heart of Layer 1. Every feature is listed in full in F1 to F45.

| Layer | What it contains | Feature groups |
| --- | --- | --- |
| **1. Core engineering** | Capture, quarantine, discovery, cleaning, outside check, app continuity, bug preservation, state comparison, separation, hard tests, Nobody Proof and refusal | F2–F4, F6–F14, F16, F28–F30, F35–F43 |
| **2. Developer product** | Environments, policies, library, workspaces, incidents, AI agents, regression tests, CLI, API, SDKs, CI, automation and web application | F1, F5, F15, F17–F24, F31–F34 |
| **3. Commercial platform** | Organisations, teams, access control, audit, resources and commercial deployment | F25–F27, F44, F45 |

### Feature status labels

| Label | Meaning |
| --- | --- |
| **Working** | Runs on real infrastructure and passes its tests |
| **Experimental** | Runs, but its tests or limits are incomplete |
| **Blocked** | A named problem is not solved yet, and its owner is still working on it |
| **Not yet implemented** | Specified only |

Keep the status of every group in `STATUS.md`. The product, README and video must use the same labels.

### Seven flagship capabilities

1. Preserve the same supported running application process.
2. Preserve a real, reproducible production bug.
3. Independently verify removal of listed sensitive values within the declared scope.
4. Produce an artifact independent of production’s sensitive backing layers.
5. Automatically refuse unsafe or inconclusive environments.
6. Preserve the original production environment without unauthorised change.
7. Publish independently reproducible engineering evidence.

## 4. How the system fits together

| Part | Language | Runs where | Job |
| --- | --- | --- | --- |
| `nobody` controller | Python, official virtax SDK | Operator’s machine | Runs the stages and records progress |
| `nobody-clean` | Rust, static binary | Inside the sealed copy | Changes data in databases, memory and disk |
| `nobody-check` | Rust, static binary | Worker host, as root | Reads the copy’s memory from outside |
| Inspector machine | Small Linux image | Separate sealed machine | Reads a copy of the raw disk |
| `nobody-sever` | Rust, plus a virtax patch if needed | Worker host | Separates the clean copy from production’s layers |
| Report | One HTML file | Any browser | Shows the evidence |

**Separation rule:** `nobody-clean` never decides whether a copy is safe. `nobody-check` shares no search code with it and takes no result from it.

### Stage order

1. **Prepare.** Validate the policy. Record the original’s process, health and bug result.
2. **Capture.** Make a point of the running machine.
3. **Seal.** Fork it onto a new empty network with egress set to false and no public port.
4. **Prove the seal.** Try an outside address, DNS and the original machine. All must fail.
5. **Clean.** Run section 5.
6. **Test the app.** Health, process, data relationships and bug.
7. **Freeze.** Pause the copy and capture the candidate point.
8. **Check.** While it is still paused, scan its memory and disk.
9. **Separate.** Remove dependence on production’s layers.
10. **Check again.** Start a copy of the final result and repeat steps 6 and 8.
11. **Release or refuse.** Write signed evidence. Only a pass gets the released label.
12. **Clean up.** Delete the sealed copy, the first point and temporary disks.

Pausing before capture matters: the state we checked must be exactly the state we release.

## 5. Cleaning the live copy

### Building the replacement list

- Read the listed columns from the database.
- Give each real value one invented value with the **same byte length and character type**.
- Use a random key created for this job. Never store it in the copy.
- Reject an invented value that matches any real value or creates a duplicate.
- Send the list through the cleaner’s standard input. Never write it to a file or pass it as a command argument.
- Treat values under six bytes carefully. A name such as “Ada” also appears in ordinary code, so check it in known fields and report that limit.

### Order of cleaning

1. **Stop the app’s processes** with SIGSTOP. Leave the database running.
2. **Change the database** through its own commands. Respect foreign keys and unique columns.
3. **Remove database history.** Rebuild tables and indexes, refresh statistics, checkpoint, rotate the write-ahead log and clear database logs.
4. **Clean the app’s memory** through `/proc/PID/mem`, searching by virtual address so values crossing pages are found.
5. **Clean the database’s memory** through supported database operations first. If old values remain, try a controlled database restart inside the copy, provided the app process and bug survive. Use raw memory changes only where tests prove them safe. Otherwise refuse.
6. **Replace logins and credentials** used by the app.
7. **Clean files:** app logs, temporary files, shell history and swap if present.
8. **Clean what is left behind:** drop the file cache, then overwrite free memory and disk space in small, limited steps. Keep safety margins, timeouts, health checks and a way to cancel. Never assume this removed everything; the outside check decides.
9. **Wipe the cleaner’s own list** and exit.
10. **Resume** the database, then the app.

### When direct replacement is unsafe

Replacing bytes can break a lookup table keyed by email, a checksum, a signature or compressed data. Use this order:

1. Ask the app to change or rebuild that data through an adapter.
2. Replace bytes directly only for plain values that nothing else depends on.
3. Otherwise, refuse and name the unsupported structure.

## 6. The outside check

### Memory

- Virtax’s module has a read call that returns a machine’s memory as that machine sees it.
- Its control device is root-only, so `nobody-check` needs root on the worker.
- Record total pages, pages read, zero pages and failed pages. One failed page makes the result inconclusive.
- Physical pages are not next to each other in the way the app sees them. Rebuild each process’s virtual address order from outside, using the guest’s page tables, and search across the joined pages. Partial matches at page edges are a warning, not proof. Mark any required area that cannot be rebuilt as inconclusive.

### Disk

- Copy the candidate point’s disks.
- Attach the copies to the sealed inspector machine without mounting them.
- Read every block, including space from deleted files.

### Forms to search

- Plain UTF-8 and UTF-16
- Base64 in all three alignments
- Hexadecimal, upper and lower case
- URL-encoded and JSON-escaped
- Changed letter case for emails

### Results

| Result | Meaning | Released? |
| --- | --- | --- |
| Verified | All checks passed inside the stated coverage | Yes |
| Refused | A value, policy failure or broken app was found | No |
| Inconclusive | Something required could not be checked | No |
| Expired | The policy’s time limit has passed | No |

Every result must say what was not checked, including compressed and encrypted data.

## 7. Separating the copy from production

This is the feature most likely to move Nobody towards first place. It is also unproven.

**Start investigating it on day one**, alongside virtax setup, the outside memory check, bug selection and the cleaner.

### What the source shows

Findings from virtax commit `534513f`, read on 30 December:

- A machine’s memory is a stack of layers. A clean page sits above the original page.
- The kernel module can merge several layers into one. For each page it keeps **only the highest version**, so old values hidden underneath are left out of the merged layer.
- The worker will not merge a layer that another machine still uses. Production still uses ours, so this will not happen by itself.
- The merge function appears to leave the old layers in place for other machines. That must be tested.
- An open virtax issue reports that disk layers holding data are never merged, so disk needs its own solution.

### Routes to test, in order

1. **Inside the same cluster.** Add a narrow “separate this machine” order to the worker that uses the module’s merge. Give the clean copy its own merged memory layer. Solve disk by writing the visible contents to new storage.
2. **Into a second, empty cluster.** Move the clean machine to storage that never held production. [Ferry](https://github.com/iftikar0016/ferry) reports moving running machines between clusters, so the approach is credible. Study it, credit it and write our own.
3. **Clean disk only.** Write the clean disk to new storage and boot it. This loses the live state, so it does not meet the full claim.

### Proof required

1. Inspect every memory and disk dependency of the final artifact. Different layer names alone are not proof.
2. Show that no protected production layer is needed.
3. Restore the artifact in an independent test environment.
4. Pass the app and bug checks after restoration.
5. Pass the full outside privacy check after restoration.
6. On disposable test infrastructure only, delete the synthetic source and its points, then repeat steps 3 to 5.

**Never delete a real production machine to demonstrate independence.**

**Wording:** say the copy “does not depend on production’s layers”. Do not say “no page is shared”, because a merge can reuse unchanged pages in RAM.

**Licences:** changes to virtax’s kernel module fall under GPL-2.0. Changes to its core stay under virtax’s core licence. Keep them in a `patches/` folder, separate from our own code.

## 8. The real bug

The bug is not chosen yet. Choose one that meets every point:

- It is publicly reported in an open-source app, with a known affected version and a fix
- It depends on live state, so a restart or database export makes it disappear
- It can be triggered reliably
- One script can say “present” or “absent”
- The app stores customer details in Postgres and in memory
- It runs in a virtax OCI machine with 2 to 4 GB of memory
- It does not depend on the customer’s actual name or email

Test five candidates and keep the most reliable. **Do not plant a bug and call it real.**

| Machine | Bug before | Bug after |
| --- | --- | --- |
| Original | Present | Present and unchanged |
| Restarted copy | Present | Absent, which shows live state matters |
| Nobody copy | Present | Present |
| Nobody copy with the public fix | Present | Absent |

## 9. Tests that decide whether it works

### First test

Use one real app, one database and one invented customer:

1. The original has the bug.
2. The sealed copy cannot reach anything outside.
3. After cleaning, the app has the same process ID and start time.
4. The session’s cart remains, with a new login token.
5. The bug still happens.
6. The outside check finds zero listed values.
7. Planting one value causes a refusal.

### Hard tests

| Plant a value in | Expected |
| --- | --- |
| App heap | Found |
| Across two memory pages | Found or marked inconclusive |
| Freed memory | Found |
| Database log | Found |
| Deleted file | Found |
| Base64, hex and UTF-16 text | Found |
| The cleaner’s own memory | Found if not wiped |
| Unlisted column | Shown by automatic detection |
| Compressed file | Reported as not checked |

### Failure tests

- Kill the controller at every stage. The copy must stay sealed and unreleased.
- Make one memory read fail. The result must be inconclusive.
- Change the evidence file. Verification must fail.
- Compare production’s data, process and configuration before and after.
- Repeat the full run at least ten times and publish every result, including failures.

### Measurements to publish

- Capture time and production pause time
- Time for each stage and total time
- Memory and disk scan speed
- Planted values found, missed and falsely reported
- Extra memory and storage used
- Hardware and software versions

## 10. Policy and evidence

### Policy file

```yaml
version: 1
source: shop-prod
fields:
  - customers.full_name
  - customers.email
  - customers.phone
detect: [email, phone, card]
credentials: replace
checks:
  health: ./checks/health.sh
  bug: ./checks/bug.sh
require:
  unread_pages: 0
  matches: 0
  separate_from_source: true
expires_after: 24h
```

### Evidence file

- Machine and point identifiers
- Software and policy versions
- Memory and disk coverage
- Number of matches before and after, by location
- App, bug, network and separation results
- Known limits and expiry time
- An Ed25519 signature

Never include customer values or plain hashes of them. Names and phone numbers can be guessed from hashes. The signature shows the file was not changed; it does not prove the check itself was correct.

## 11. How the main adapters work

**MySQL.** Rebuild changed tables. Handle undo logs, redo logs, binary logs and the buffer pool.

**Redis.** Change values and rename keys through Redis commands. Rewrite the append-only file and snapshot. Do not edit key bytes directly, because lookups would break.

**Automatic detection.** Use clear rules for emails, phones and cards. Use column names for people’s names. Suggest fields for approval; never claim to find everything.

**Connected machines.** Pause traffic, pause both machines, capture both, then fork them onto one sealed network. Use one replacement list for both. Existing connections may break because forks get new addresses, so test reconnection and report the behaviour.

**Daily copies.** Keep the last verified copy until the next one passes. Then remove the old one.

## 12. Offline report

Build one page that opens without a server:

1. The result: verified, refused or inconclusive
2. A map of memory, before and after cleaning
3. Matches by location
4. App and bug results
5. Whether production’s layers are still needed
6. What was not checked
7. Commands to repeat the run

Use dark and light themes, readable type and clear labels as well as colour. All values come from the evidence file. Never show the original customer text.

The offline report works beside the full web application in F31. Both read the same signed evidence.

## 13. Repository

```text
nobody/
  README.md  STATUS.md  ARCHITECTURE.md  THREAT-MODEL.md
  SECURITY.md  LIMITS.md  RECOVERY.md  AGENTS.md
  apps/web/            full web application
  apps/api/            public REST API over the engine
  engine/              Python controller, jobs, policies, state
  cli/                 nobody command
  crates/clean/        changes data inside the copy
  crates/check/        outside memory and disk check
  crates/sever/        separation from production
  crates/proof/        Nobody Proof and evidence signing
  adapters/            postgres, mysql, redis, sqlite, brokers,
                       runtimes, sessions, credentials
  sdk/                 python, typescript, rust
  plugins/             adapter and verification plugin kits
  integrations/        github, gitlab, generic-ci
  patches/virtax/      only if needed
  policies/  examples/shop/  benchmarks/  results/  docs/
  tests/               unit, integration, privacy, adversarial,
                       regression, distributed, recovery
  .github/workflows/   public run
```

### README order

1. One sentence and one measured result
2. Ordinary copy beside Nobody copy
3. One command to run it
4. How it uses virtax
5. What was hard
6. Results and public run
7. Limits
8. What was built during the hackathon, including AI assistance
9. Projects that taught us something, such as Porta and Ferry

## Complete feature specification: F1 to F16

These groups cover the engine and the controls around it. Every group starts as **not yet implemented**.

### F1. Environment management

- **Add and find:** register existing virtax machines, import supported application environments, and discover infrastructure, machines and application dependencies.
- **Monitor:** machine health and resource use.
- **Organise:** multiple production, staging and development environments, project groups, ownership details, search and filters.
- **Configure:** privacy policies and health checks for each environment.
- **Track:** supported and unsupported workloads, infrastructure configuration history, and capture and sanitisation history.
- **Manage the full life cycle** from registration to removal. Production access stays read-only wherever possible.

### F2. Capture engine

- **Start a capture:** manually, on a schedule, through the API or from an incident.
- **Record:** unique identifiers, checkpoint lineage, duration, resource use and history.
- **Validate:** checkpoint integrity, and detect incomplete or inconsistent captures.
- **Coordinate:** application-aware captures and captures across several machines, with explicit consistency checks.
- **Control:** capture management, safe cancellation and failure recovery.

### F3. Quarantine and network management

- **Deny by default:** public ingress, external egress, production networks, unauthorised DNS and cloud metadata addresses.
- **Prevent accidents:** no real emails, payments or notifications. Provide controlled test replacements for outside services.
- **Limit access:** independent machine identities and restricted operator access.
- **Watch:** detect unexpected network activity and record connection attempts.
- **Contain:** quarantine failed environments automatically, apply expiry policies and clean up abandoned environments safely.
- **Workspaces:** allow controlled network access only for verified developer workspaces.

### F4. Sensitive-data discovery

- **Methods:** database schema inspection, structured data discovery, dictionaries, patterns, custom detectors, cross-references and encoded values.
- **Targets:** application logs, infrastructure secrets, authentication material, confidential business information and user-generated content.
- **Results:** value inventories, data classes and confidence levels.
- **Control:** inclusion and exclusion rules, with human approval of suggested fields.
- **Gaps:** report inaccessible regions and unsupported data structures.
- **Optional:** local machine-learning classification. Never send customer data to an external AI provider or depend on a paid AI service.

### F5. Privacy policy management

- **Policy types:** reusable, organisation-wide and environment-specific, with inheritance and templates.
- **Policy as code:** version control, comparison and validation.
- **Data rules:** sensitive columns and files, custom patterns, permitted changes and credential replacement.
- **Checking rules:** application invariants, memory and storage inspection, network isolation and minimum coverage.
- **Release rules:** approvals, evidence retention and environment expiry.
- **Enforcement:** apply the correct policies automatically. Edit them through the CLI and web application.

### F6. Synthetic data engine

- **Generate:** names, emails, phone numbers, addresses, customer identifiers and transaction references.
- **Preserve:** format, byte length where needed, relationships, uniqueness and supported non-sensitive statistics.
- **Stay consistent:** the same replacement across supported systems, and repeatable output inside an authorised job.
- **Configure:** locale and replacement seeds.
- **Check:** detect collisions, validate consistency and label the data as synthetic.
- **Protect:** never include the original-to-synthetic mapping in a released environment.

### F7. Database adapter framework

- **Databases:** PostgreSQL, MySQL, Redis and SQLite, with a documented interface for future adapters.
- **Map:** schemas and sensitive columns.
- **Preserve and validate:** foreign keys, unique values, transactions, indexes and database integrity.
- **Inspect:** old rows, write-ahead logs, transaction logs, database cache, temporary files, backups and leftover storage.
- **Change:** database credentials, with application compatibility checks.
- **Prove:** adapter-specific correctness, integration and privacy tests. Do not call a database supported until they pass.

### F8. Memory inspection and runtime adapters

- **Find:** processes and their readable and writable memory regions.
- **Inspect:** heap, stack, anonymous mappings, shared memory, mapped files, application caches, values across pages, and freed memory where accessible.
- **Change safely:** runtime-aware and application-specific adapters, with controlled pause and resume.
- **Detect:** unsupported structures and memory corruption.
- **Clean:** temporary buffers and the cleaner’s own memory.
- **Record:** detailed coverage and memory change manifests.
- **Check again:** repeat memory verification, including after the app resumes.

### F9. Filesystem and storage management

- **Scan:** files, archived logs, sensitive documents, deleted-file remains, unused space, swap, database storage, backups and supported archives.
- **Sanitise:** configuration files, application logs and temporary files.
- **Validate:** file permissions and filesystem integrity.
- **Report:** storage coverage, encrypted regions, inaccessible regions and storage-layer lineage.
- **Export:** independent sanitised disks and storage exports, with integrity checks and restoration tests.

### F10. Cache and session sanitisation

- Inspect application caches and session storage, and sanitise Redis caches.
- Change sessions to synthetic identities while keeping supported in-memory state.
- Rebuild cache keys and validate cache consistency.
- Replace production login material with development-only credentials.
- Provide application-specific session adapters and synthetic identity mapping.
- Prove that copied sessions cannot sign in to production and that useful app state still works.

### F11. Credentials and machine identity

- **Detect:** API keys, access tokens, database credentials, SSH keys, TLS private keys and service account credentials.
- **Inspect:** environment variables, process arguments and credential files.
- **Replace in the copy:** development credentials, machine identity, SSH host identity and cloud service configuration.
- **Isolate:** production integrations.
- **Prove:** record each type of change and test that copied credentials are restricted.
- Never revoke or change the credentials used by the original production system.

### F12. Application continuity engine

- **Before and after:** health checks, API responses and performance.
- **Processes:** identity, start time, unexpected restarts and background workers.
- **Data:** database integrity, transactions, relationships, caches and message queues.
- **Application:** sessions, dependencies, invariants, corrupted structures and synthetic user workflows.
- **Extend:** custom correctness tests written by developers.
- Release requires both privacy verification and application correctness.

### F13. Bug preservation engine

- **Capture:** incident state and incident-specific checkpoints.
- **Define:** developer bug assertions and reusable reproduction scripts.
- **Compare:** failures before and after, failure signatures and execution traces.
- **Protect:** preserve application relationships and detect changes that alter the bug.
- **Refuse:** unsupported claims that a bug was preserved.
- **Use:** sanitised debugging exports and independent investigation forks.
- **Fix:** validate and compare proposed fixes, then keep regression scenarios.
- The real open-source bug is the main demonstration. The engine must work with other applications.

### F14. Differential state verification

- **Compare:** memory regions, storage blocks, process details, database relationships, app output, sessions and network configuration.
- **Track:** intended changes, unexpected changes and unexpected state loss.
- **Configure:** permitted-change policies.
- **Record:** application state fingerprints, change manifests and exportable before-and-after evidence.
- **Protect the source:** verify the original infrastructure’s integrity.
- Allow for normal runtime changes. Equal raw memory is not the only measure of correctness.

### F15. Privacy regression engine

- Compare application versions and sanitisation results across releases.
- Detect new database fields, processes, storage locations and forms of sensitive data.
- Compare inspection coverage and find values that earlier runs missed.
- Run privacy and application continuity regression tests automatically.
- Enforce policy when coverage falls.
- Connect to CI/CD, produce clear developer reports and keep regression history.

### F16. Multi-machine sanitisation

- **Find and group:** related machines and complete application environments.
- **Capture:** coordinate machines and build an isolated application network.
- **Preserve:** internal service relationships and one synthetic identity for each customer across machines.
- **Sanitise:** distributed caches, database replicas, background workers and message brokers.
- **Inspect:** message queues.
- **Verify:** cross-machine consistency and distributed application behaviour.
- **Release and restore:** one decision for the whole environment, then restore the complete application.
- Support every distributed consistency claim with a real test.

## Complete feature specification: F17 to F34

These groups turn the engine into a product that teams can use every day.

### F17. Sanitised environment library

- Save verified sanitised points, name them and organise them.
- Create reusable templates, version histories and version comparisons.
- Fork or restore verified environments on demand.
- Manage expiry, verification renewal and release revocation.
- Control access by project.
- Archive old debugging environments and link them to incidents and GitHub issues.
- Show full lineage, with search and filters.

### F18. Developer workspaces

- **Create:** one command gives each developer an independent fork with chosen CPU and memory.
- **Connect:** secure SSH, a browser terminal, controlled network access and temporary development credentials.
- **Work:** share, checkpoint, roll back and clone workspaces.
- **Manage:** health, resource use, developer access policies, expiry and automatic cleanup.

### F19. Incident management

- Create incidents and attach production captures, failure descriptions, logs and traces.
- Define bug assertions and create sanitised investigation environments.
- Assign developers and compare their investigation forks.
- Track attempted fixes, retest behaviour and save verified regression scenarios.
- Export incident evidence and archive completed investigations.
- Developers can investigate without automatically receiving production customer data.

### F20. AI coding agent workspaces

- Give each agent an independent sanitised fork with a synthetic identity and no production credentials.
- Restrict its network, files and permissions.
- Monitor operations, record activity and expire workspaces automatically.
- Compare fixes from several agents and test them against preserved bugs.
- Prevent direct production changes. A person must approve moving a change into a production workflow.
- Let organisations connect their own coding agents. Never require a paid AI service.

### F21. Complete CLI

The main command stays: `nobody make shop-prod --policy privacy.yaml --bug checks/bug.sh`

| Area | Commands cover |
| --- | --- |
| Setup | Initialisation, environment registration and listing |
| Capture | Creation and inspection |
| Policy | Validation and application |
| Engine | Scan, sanitise, independently verify, check bug and compare state |
| Evidence | Export and verify |
| Release | Approve and revoke |
| Workspaces | Create and destroy |
| Operations | Schedules, audit history, resources, job cancellation and artifact restoration |

Include JSON output, real progress, useful errors and documented exit codes.

### F22. Public API and SDKs

- **API:** REST with OpenAPI documentation and typed responses.
- **Access:** authentication and scoped credentials.
- **Jobs:** safe repeated creation, background execution, cancellation, live progress and webhooks.
- **Management:** environments, policies, workspaces, releases and evidence.
- **SDKs:** Python, TypeScript and a Rust integration library.
- **Extension:** an adapter development framework and custom verification plugins.
- The API calls the existing engine. It never contains a second version of the engine.

### F23. CI/CD integrations

- GitHub Actions, GitLab CI and a generic CI integration.
- Pull-request environments, automatic sanitised environments and automatic cleanup.
- Privacy regression, application compatibility and incident reproduction tests.
- Release-policy enforcement and approval gates.
- Evidence publishing and build status reports.

### F24. Automation and scheduling

- **Schedule:** production captures, sanitisation, daily refreshes and privacy regression tests.
- **Trigger:** jobs from events and environments from incidents.
- **Maintain:** verification renewal, environment expiry, cleanup and policy compliance.
- **Control:** retry policies, resource-aware scheduling, notification rules, pause and resume.
- **Record:** job history.
- Keep the last verified environment until its replacement passes every required check.

### F25. Organisations and teams

- Organisation accounts, project workspaces, team invitations and activity history.
- Role-based access with environment-level and policy-level permissions.
- Separate operator, reviewer, security administrator, developer and read-only auditor roles.
- Release approval workflows.
- Single sign-on, service accounts, access expiry and access revocation.

### F26. Audit and compliance support

- Record all operations, policy changes, environment access and release approvals.
- Keep sanitisation evidence, verification coverage and credential-change records.
- Report security events and link records to incidents.
- Set retention policies and organisation controls.
- Export evidence and generate audit reports.
- Do not claim certification or universal compliance without independent assessment.

### F27. Resource management

- **Allocate:** CPU, memory and storage.
- **Limit:** concurrent jobs, workspace quotas and resource budgets.
- **Schedule:** sanitisation queues, priorities and resource-aware jobs.
- **Monitor:** infrastructure use, storage growth and copy-on-write savings.
- **Recover:** clean up environments, cancel jobs and resume interrupted jobs.
- **Report:** compute use through resource dashboards.
- Core features must run on self-hosted infrastructure without a paid service.

### F28. Reliability and recovery

- Save job state and checkpoint each pipeline stage.
- Make infrastructure actions safe to repeat, retry and cancel.
- Detect infrastructure failures and recover partly completed operations.
- Clean up orphaned resources.
- Verify again after interruption and detect stale results.
- Monitor controller health.
- Back up and restore platform metadata, with recovery documentation.
- An interrupted controller must never release an unverified environment.

### F29. Security architecture

- **Access:** least privilege, scoped service credentials, and separate production and development credentials.
- **Data:** encryption in transit and at rest where applicable, restricted mappings, protected temporary values, secure cleanup and no sensitive values in logs.
- **System:** protected host operations, resource isolation, safe defaults and adapter integrity checks.
- **Supply chain:** dependency scanning and software supply-chain verification.
- **Documentation:** threat model, trust boundaries, administrator powers and vulnerability reporting.

### F30. Evidence reporting

- Signed JSON, standalone HTML and PDF reports, with audit-friendly summaries.
- Independent evidence verification, tamper detection and comparison across jobs.
- Scanner, adapter and policy versions, plus artifact lineage.
- Benchmarks, application continuity, bug preservation and known limits.
- Evidence retention, release expiry and release revocation.
- Never publish original customer values or raw hashes of them.

### F31. Full web application

| Area | Pages |
| --- | --- |
| Start | Landing page, dashboard and overview, documentation |
| Environments | Environment management, environment details, capture history |
| Sanitisation | Create sanitisation, live pipeline, memory inspector, storage inspector, database inspector |
| Proof | Verification centre, state comparison, bug preservation, adversarial testing, evidence management |
| Use | Environment library, developer workspaces, incident management |
| Control | Privacy policies, automation, integrations, resource management |
| Organisation | Team management, audit logs, settings |

This is 26 pages. Add authentication, onboarding, organisation setup and account management. Every page must do real work with real infrastructure. Do not create empty placeholder pages.

### F32. Live sanitisation view

Show the following from real backend events:

- Current stage, capture status and quarantine status
- Progress for discovery, memory, database, storage and independent verification
- Application, bug and storage-independence results
- Resource use and actual duration
- Errors, unresolved findings and the final release decision

### F33. Interactive memory inspector

- Zoomable, interactive maps of memory regions and pages.
- Filters by process.
- Counts of sensitive matches, before-and-after views and change history.
- Coverage overlays and unreadable-region markers.
- Cross-page evidence and independent scanner results.
- Use only real inspection results. Customer information stays hidden.

### F34. Brand and design system

| Element | Choice |
| --- | --- |
| Supporting line | Preserve the problem. Remove the people. |
| Obsidian | #101418 |
| Graphite | #222A30 |
| Verified mint | #66E3B4 |
| Cloud white | #F1F5F3 |
| Interface type | Geist or Inter |
| Technical type | JetBrains Mono |

- Light and dark themes, responsive layouts and accessible contrast.
- Professional navigation, consistent header and footer, and reusable components.
- Meaningful motion, smooth interactions and real-time infrastructure feedback.
- Keyboard navigation and accessible forms.
- Clear empty, loading and error states.
- Technical visualisations and a complete documentation experience.

## Complete feature specification: F35 to F45

These groups set the engineering rules and the long-term business.

### F35. Nobody Proof

Nobody Proof is a signed record tied to one exact sanitised artifact. It includes:

- The artifact and its privacy policy
- Cleaner and scanner versions
- Application, bug, network and storage-independence results
- Coverage, known limits and release expiry

The release system must check Nobody Proof before giving access. `nobody proof verify` must work independently. It records which checks ran and what they found. It is not a mathematical guarantee that all sensitive information is gone.

### F36. Release exactly what was checked

- Make the checked artifact unchangeable.
- Tie the evidence to a cryptographic manifest of its memory, disks and configuration.
- Prevent changes between checking and release.
- Require a new decision after any change.
- Never accept proof from another artifact with a similar machine identifier.

### F37. Independent trust boundary

- Keep the cleaner and checker separate.
- Keep signing keys and the original-value inventory outside the guest and released artifact.
- Never let the cleaner approve a release or let the guest change verification results.
- Verify again after separation.
- Record trusted components and administrators.
- Treat missing evidence as a refusal.

### F38. Correct cross-page checking

Reconstruct virtual addresses from outside, or prove another reliable method. Partial matches alone are not enough. Mark any required area that cannot be fully checked as inconclusive, never verified.

### F39. Safe database memory changes

Use database operations, runtime-aware adapters, consistency tools and controlled application changes first. Verify the internal state. Use raw memory replacement only where it is proven safe. Refuse or document unsupported structures.

### F40. Limited cleanup of leftover data

Use resource limits, safety margins, timeouts, health monitoring, cancellation, recovery and independent verification. Filling and freeing space does not prove that every old value is gone.

### F41. Proof of artifact independence

Inspect every backing layer, memory dependency and disk dependency. Restore the artifact in an independent environment. Then repeat the app, bug and privacy checks. Delete sources only on designated disposable test infrastructure.

### F42. Early separation research

Run this work alongside virtax setup, outside memory inspection, bug selection and the cleaner. Record a clear result: possible, possible with a virtax patch, or blocked.

### F43. Extended verification tests

- **Accuracy:** precision, recall, false positives and false negatives.
- **Scanner:** unsupported encodings and interruptions.
- **Evidence:** changed artifacts, stale evidence, expired results and policy version mismatches.
- **Release:** unauthorised attempts.
- **System:** credential isolation, application dependencies, source integrity and resource exhaustion.
- **Adapters:** runtime correctness and distributed consistency.
- **Restoration:** repeated restoration.
- Publish failures as well as successes.

### F44. Commercial product

- A useful, self-hosted community edition remains free.
- Support organisation-wide policies, enterprise access, advanced scheduling and central audit reports.
- Support multi-machine orchestration, advanced adapters and extended evidence retention.
- Allow managed infrastructure, dedicated deployment and enterprise support.
- Add subscriptions and billing where appropriate. The free core must never depend on billing.
- Add no paid service without the owner’s approval.

### F45. Target customers

Software engineering teams, fintech companies, e-commerce platforms, SaaS companies, security teams, platform engineers, AI development teams, software consultancies, database engineering teams and organisations investigating production incidents.

## How the parts fit together

| Possible conflict | Decision |
| --- | --- |
| API or CLI | Both call one engine library. Rules live in the engine only |
| Python or Rust | Python runs jobs and the API. Rust changes memory, checks it and signs proof |
| Offline report or web application | Build both. They read the same Nobody Proof |
| CLI-only use or team platform | The CLI works alone with local job state. The team platform uses PostgreSQL for metadata and its job queue |
| Reuse an environment or check it every time | Reuse the same unchanged artifact until its proof expires or is revoked |
| Developer changes a workspace | The proof covers the starting artifact only. A changed workspace needs a new check before it can be released or shared as verified |
| Replace credentials or revoke them | Replace them in the copy. Leave production unchanged |
| Whole-machine privacy claim | Say only what was checked, how it was checked and what remains unknown |

## 14. Build schedule

All times are Lagos time. Three tracks run side by side, and none of them is optional. The submission date is a checkpoint, not the end of the product. Work continues until every feature group is working.

| When | Core engine | Separation and proof | Product and platform |
| --- | --- | --- | --- |
| **30 Dec, morning** | Register the entry, get virtax running, fork and seal | Test memory and disk separation | Shared data model, API contract, permissions and design system |
| **30 Dec, afternoon** | Read memory from outside, choose the real bug | Record a first feasibility result | Environments, captures, job state and CLI foundation |
| **31 Dec, morning** | Postgres and app cleaning | Build the chosen separation route | Policy engine, API and web application foundation |
| **31 Dec, afternoon** | Disk check, refusal and **first test** | Nobody Proof format and signing | Connect live events to the pipeline page |
| **31 Dec, evening** | Fix problems found by the first test | Test restoration | Library, workspaces and evidence pages |
| **1 Jan, morning** | MySQL, Redis, SQLite and runtime adapters | Prove separation | Incidents, bug preservation, state comparison and memory inspector |
| **1 Jan, afternoon** | Sessions, credentials, storage and discovery | Hard tests and artifact-bound release | Automation, SDKs, CI and AI agent workspaces |
| **1 Jan, evening** | Connected machines, brokers and replicas | Recovery and accuracy tests | Teams, roles, audit and resource management |
| **2 Jan, morning** | Privacy regression and benchmarks | Ten full runs | Remaining pages, integrations and documentation |
| **2 Jan, 13:00** | Freeze the submission version | Publish all results | Update every status label |
| **2 Jan, 15:00** | Fresh-machine test | Check public run | Finish README and record video |
| **2 Jan, 20:00** | Submit after the owner approves | Save confirmation | Keep the complete specification |
| **After submission** | Continue all unfinished engine work | Continue proof and scale tests | Continue Layers 2 and 3 until complete |

**If a feature is not finished at submission:** keep it in the specification, label its true status and continue it afterwards. Never remove it, fake it or weaken the core.

**If the first test fails:** mark live cleaning as blocked and write a bug report. Its owners stay on the problem until it is solved. Only jobs that do not depend on it continue. The submission then claims only what works.

## 15. Where to run it

| Choice | Use | Status |
| --- | --- | --- |
| Boxd machine | Main development and video | Ask in Discord. An offer was mentioned, but is not confirmed |
| GitHub’s free runner | Public proof and backup development | Other entrants report that it works |
| Rented server | Final backup | Needs your approval before spending |

Minimum: Linux 6.17 or later, KVM, root access and systemd. Pin one virtax version and record it. Use only machines we can erase.

## 16. Jobs for the code area

| Job | Owner | Feature groups | Can start |
| --- | --- | --- | --- |
| A. Virtax, capture, quarantine and controller | Agent 1 | F2, F3, F28 | Now |
| B. Outside checker, cross-page and disk checks | Agent 2 | F37, F38, checking parts of F8 and F9 | Now |
| C. Real bug, continuity and bug preservation | Agent 3 | F12–F14 | Now |
| D. Cleaner, databases, sessions and credentials | Agent 4 | F4, F6–F11, F39, F40 | Now |
| E. Separation from production | Agent 5 | F41, F42 | Now |
| F. Nobody Proof, hard tests, release and evidence | Agent 6 | F30, F35, F36, F43 | Now |
| G. Connected machines and privacy regression | Agent 7 | F15, F16 | After the first test |
| H. Environments, policies, CLI, API and SDKs | Agent 8 | F1, F5, F21, F22 | Now |
| I. Library, workspaces, incidents and AI agents | Agent 9 | F17–F20 | After job H’s data model |
| J. Web application and design | Agent 10 | F31–F34 | Now, using job H’s API |
| K. CI, automation and resources | Agent 11 | F23, F24, F27 | After job H’s data model |
| L. Teams, audit, security and commercial layer | Agent 12 | F25, F26, F29, F44, F45 | Permissions now; the rest after job H |

One agent can take several jobs if fewer are available. Keep the jobs and features the same.

The cleaner and checker must have different owners. One agent can do several jobs if needed, but should not review its own checker.

### Instructions to paste into the code area

```text
Build Nobody using this master specification. It contains the complete
product: all core features and F1 to F45, across three layers.

Start jobs A to F, H and J now. Permissions work in job L can also start.
Start separation research immediately. Run the other jobs when their
dependencies are ready.

Rules:
1. Never remove, reduce or merge away a feature without the owner's approval.
2. Solve every problem before you move to your next task. Never abandon
   a problem, skip it, hide it or leave it for later.
3. A problem is solved only when its cause is known, the fix works on
   real infrastructure, and a test stops it from coming back.
4. Write a bug report for every bug, using the template in this plan.
   Save it in bugs/ and tell the owner. the owner posts it.
5. Never fake a virtax call, scan, result, benchmark, page or screenshot.
6. Never change the original production machine or its credentials.
7. Use invented customers and disposable test infrastructure only.
8. Never print, log or commit values from the replacement list.
9. The cleaner cannot approve its own work.
10. Unread, unknown, missing or interrupted means not released.
11. Release only the exact artifact that was checked.
12. The API, CLI and web application use the same engine.
13. Interface work must not weaken or delay the core engineering.
14. Label every feature working, experimental, blocked or not yet
    implemented. Update STATUS.md after every job.
15. Read virtax's docs and source before using a virtax feature.
16. Commit small working changes. Record failures and limits.
17. Do not copy code from other entries. Credit ideas we learned from.
18. Do not spend money, contact anyone, publish or submit without
    the owner's approval.

After each job, report what works, the command that proves it,
what failed, how it was solved, new bug reports, the feature status
and the next step.
```

### Solve every problem before moving on

**No agent may start its next task while a problem in its current task is unsolved.**

1. **Stop and reproduce it.** Record the exact command, input and output.
2. **Find the cause.** Do not guess or hide the error.
3. **Fix it** and run the failed step again on real infrastructure.
4. **Add a test** that fails without the fix and passes with it.
5. **Run the earlier tests again** to show nothing else broke.
6. **Write the bug report**, then continue.

If the first fix fails, try another. If the agent needs access, a server, money or a decision, it must tell the owner immediately, say exactly what is needed and keep the problem open.

If the cause is in virtax, report it, then build and test a safe workaround or patch. The task stays open until that solution works. Other agents can continue their own jobs, unless they depend on the broken part.

### Bug reports

Write a report for every bug, whether it is in Nobody, virtax or another tool. Save each one as `bugs/NNN-short-name.md`, ready for the owner to copy.

| Where the bug is | Where the owner posts it |
| --- | --- |
| Virtax | #virtax-bugs on the boxd Discord, or a [GitHub issue](https://github.com/boxd-sh/virtax/issues) |
| Virtax, and it is a security problem | **Private email only:** contact@boxd.sh, with the subject `[SECURITY VIRTAX]`. Never post it publicly |
| Nobody | Our own GitHub issues |
| Another open-source tool | That project’s bug tracker |

Before reporting a virtax bug, test the newest release and search existing issues. Report only what we reproduced. Never include customer values, keys or tokens.

#### Bug report template

```text
Title: [what goes wrong, in one sentence]

Where: virtax / Nobody / other
Version and commit:
Server: CPU, memory, Linux version, kernel, KVM or nested
How serious: data loss / security / crash / wrong result / minor

What we ran:
1.
2.

What we expected:

What happened:

Exact error or log:

How often: [for example, 7 of 10 runs]

Smallest way to reproduce it:

Cause: confirmed / suspected / unknown

Our fix or workaround:

Test that proves it is solved:

Existing issues checked:

Status: open / workaround works / solved
```

Keep a list in `bugs/README.md` with each bug’s number, title, status and public link after the owner posts it.

## 17. Three-minute video

| Time | Show |
| --- | --- |
| 0:00–0:20 | The real app with its real bug. A restart makes the bug disappear |
| 0:20–0:40 | An ordinary virtax copy. The outside check finds the invented customers |
| 0:40–1:15 | `nobody make` cleans the sealed copy |
| 1:15–1:40 | Same process, same cart, same bug, zero listed values |
| 1:40–2:05 | Production is removed. The clean copy still runs |
| 2:05–2:25 | One value is planted. Nobody refuses |
| 2:25–2:50 | Repeat results, limits and the public run |
| 2:50–3:00 | “The bug came with us. The customers didn’t.” |

## 18. Main risks

| Risk | What we do |
| --- | --- |
| Memory changes crash the app | Use adapters, then refuse unsupported structures |
| Old values stay in kernel memory | Clear caches and free memory, then let the outside check decide |
| Separation cannot be finished | Say clearly that the copy still depends on protected production storage |
| Virtax changes during the event | Pin the version and test upgrades separately |
| Real bug is unreliable | Test five candidates early |
| Similar entry appears | Search again on 1 January and correct our claims |

## 19. Submission checklist

- [ ] Team registered and every member is 18 or over
- [ ] Every member joined #virtax-hackathon
- [ ] Repository starred and our repository is public
- [ ] README says what it does, how to run it and what is new
- [ ] Core run passes ten times, with no unsolved problem in any feature we claim works
- [ ] Public run link works
- [ ] Limits and unfinished features are listed
- [ ] No real personal data or secret is in the repository or its history
- [ ] Video is under 3 minutes and opens without signing in
- [ ] the owner gives final approval
- [ ] Form submitted and confirmation saved

## 20. What is known today

**Read in virtax’s documentation or source:** live capture, forks, sealed network setting, outside memory reading and memory-layer merging.

**Not tested by us:** the live app surviving cleaning, the full outside check, separation from production, every database adapter and every time estimate.

**Not decided:** the real app and bug, the server and the separation route.

**Status:** every feature group from F1 to F45 is approved. All build groups are **not yet implemented**. Nothing has been built or submitted yet.
