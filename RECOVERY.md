# Recovery

**A job was interrupted** (crash, kill, power):

    nobody recover

It finds the jobs whose program is gone, marks them interrupted and removes all their machines, points, disks and networks.
Nothing of such a job was released, because the signed file is written last. Until then its machines have no way out. If
something could not be removed yet, it says so: run it again.

**virtax's worker was restarting at that moment.** A job restarts it once. Running machines go on. Wait a few seconds, then
recover.

**A copy must not be used any more:** `nobody revoke JOB`. The list is in `~/.nobody/jobs/revoked`.

**The signing key is lost.** Old files can still be verified with the `.pub` file. A new key is made at the next job, and
others need its new `.pub`.

**The signing key is stolen.** Tell everyone who trusts it to delete the `.pub` file. Move the key away, and make the copies again.

**What to back up:** `~/.nobody`, which has the key, the journals, the signed files and the list of revoked jobs. It has no
customer value.
