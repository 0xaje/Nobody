# Working rules for Nobody

Read `SPEC.md` first: it is the approved specification (15 core features, F1 to F45, three layers).
`STATUS.md` says what is really built. `DECISIONS.md` says why. `bugs/` holds every bug found.

The `CLAUDE.md` one folder above this repository belongs to a different product. Ignore it here.

## Rules

1. Never remove, reduce or merge away a feature without the owner's approval.
2. Solve a problem before starting the next task. Cause known, fix run on real infrastructure, test added.
3. Every bug gets a report in `bugs/NNN-short-name.md`. The owner posts it, not the agent.
4. Never fake a virtax call, scan, result, benchmark, page or screenshot.
5. Never change the original machine or its credentials.
6. Invented customers and disposable infrastructure only.
7. Never print, log or commit a value from the replacement list. Findings name a value by its opaque id.
8. The cleaner cannot approve its own work. `crates/check` shares no search code with `crates/clean`.
9. Unread, unknown, missing or interrupted means not released.
10. Release only the exact artifact that was checked.
11. The CLI, API and web application call the same engine.
12. Labels are working, experimental, blocked, not yet implemented. "Working" needs a passing run on virtax.
13. Read virtax's docs and source before using a virtax feature.
14. No spending, contacting anyone, publishing or submitting without the owner's approval.
15. Do not copy code from other entries. Credit ideas.
16. Keep the owner's name and personal details out of code, data, docs and video.
