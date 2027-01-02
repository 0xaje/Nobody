# Bugs

Every bug found while building Nobody, in Nobody or elsewhere. None of these reports holds a customer's value or a key.

| Number | Title | Where | Status | Public link |
| --- | --- | --- | --- | --- |
| [001](001-value-cut-by-log-header.md) | The disk check passed over values that a page header of Postgres's log cuts in two | Nobody | solved | |
| [002](002-secret-inside-base64.md) | A password stayed in memory inside a base64 sign-in header | Nobody | solved | |
| [003](003-page-moved-after-map.md) | An old password stayed in a page that moved after the map was made | Nobody | solved | |
| [004](004-refused-open-left-a-disk.md) | A refused `nobody open` left a disk behind and did not say so | Nobody | solved | |
| [005](005-killed-job-kept-a-memory-region.md) | A job killed while it took digests left a memory region that recovery did not remove | Nobody | solved | |
| [006](006-killed-while-clearing-up.md) | A job killed after its end, while it cleared up, was not recovered | Nobody | solved | |
| [007](007-stopped-through-the-api-not-cleared.md) | A job stopped through the HTTP API was not cleared up | Nobody | solved | |
| [008](008-kill-test-missed-a-short-stage.md) | The kill test missed a stage that is over in 0.04 seconds, and counted that against every later one | Nobody | solved | |
| [009](009-expired-copy-ended-as-refused.md) | Opening an expired copy ended with 1, where our own description says 3 | Nobody | solved | |
| [010](010-two-jobs-at-once.md) | A job cut off another one that ran at the same time | Nobody | solved | |
| [011](011-missing-command-read-as-a-failed-test.md) | The CI step said "your test failed" when nothing was tested | Nobody | solved | |
| [012](012-progress-written-over-a-result.md) | The signed file said "done" where it should say what the machine held | Nobody | solved | |
| [013](013-full-storage-waits-for-ever.md) | A job stood still when virtax's storage was full | Nobody | solved | |
| [014](014-not-the-same-person-again.md) | With `repeat: true`, a customer's invented email was another one in the next copy | Nobody | solved | |
| [015](015-sdks-read-a-pdf-as-json.md) | Both SDKs read a PDF as JSON | Nobody | solved | |
| [016](016-own-check-shown-that-nobody-asked-for.md) | The verification page said "Yes" to two own checks that nobody had asked for | Nobody | solved | |
| [017](017-revoked-copy-still-offered.md) | A revoked copy was still offered as one that can be used | Nobody | solved | |

No bug in virtax has been confirmed. One thing was seen and could not be repeated: on 30 December, clocks of forked machines
stood still on a host whose own clock was `kvm-clock`. On 31 December, with virtax 0.1.29, 4 of 4 forks' clocks ran there.
