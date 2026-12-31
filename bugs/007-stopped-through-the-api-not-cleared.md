# A job stopped through the HTTP API was not cleared up

**Where:** Nobody\
**Version:** Nobody, commits 5ce6257 to d7d4f06; virtax 0.1.29\
**Server:** Boxd machine, 8 processors, 32 GiB, Ubuntu 24.04, kernel 6.18.0-boxd7, KVM (nested)\
**How serious:** minor: a machine, a point, disks and networks stay, all sealed. Nothing was released

**What we ran:** `tests/live/api.py`: start a job through the API, then `DELETE` it while it cleans.

**What we expected:** the job stops, and all it made is removed.

**What happened:** it stopped, and 7 things were left. The API said nothing of it.

**How often:** always.

**Cause:** confirmed. The API started `nobody recover` with the option `--id` and a name that is no job's id, which the command refuses. The unit test's stand-in for the command did not check that.

**Our fix:** the option is given only to a job. The API also says of a job whether it has `cleared` up.

**Test that proves it is solved:** `tests/unit/test_serve.py`, whose stand-in now refuses as the command does, and `tests/live/api.py`.

**Status:** fixed; the live test is being repeated
