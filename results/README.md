# Results

10 of 10 runs in a row were verified and released. Every run is listed, however it ended.

| Run | Signed file | Result | Seconds | In memory before | In memory after | On disk after | Bug |
| ---: | --- | --- | ---: | ---: | ---: | ---: | --- |
| 1 | [job-d842b92c8e](2026-12-31/job-d842b92c8e.proof) | verified | 132 | 14,147 | 0 | 0 | present |
| 2 | [job-c1f9b565a7](2026-12-31/job-c1f9b565a7.proof) | verified | 133 | 13,462 | 0 | 0 | present |
| 3 | [job-dfbb6fcad7](2026-12-31/job-dfbb6fcad7.proof) | verified | 134 | 13,647 | 0 | 0 | present |
| 4 | [job-e3db6e2ba8](2026-12-31/job-e3db6e2ba8.proof) | verified | 133 | 13,791 | 0 | 0 | present |
| 5 | [job-ad08dce092](2026-12-31/job-ad08dce092.proof) | verified | 134 | 13,883 | 0 | 0 | present |
| 6 | [job-e46fdf4ba3](2026-12-31/job-e46fdf4ba3.proof) | verified | 131 | 13,796 | 0 | 0 | present |
| 7 | [job-5bf7fa6af9](2026-12-31/job-5bf7fa6af9.proof) | verified | 131 | 13,483 | 0 | 0 | present |
| 8 | [job-cc5f5ccc03](2026-12-31/job-cc5f5ccc03.proof) | verified | 134 | 13,516 | 0 | 0 | present |
| 9 | [job-4b220ef745](2026-12-31/job-4b220ef745.proof) | verified | 130 | 13,259 | 0 | 0 | present |
| 10 | [job-296e1d1221](2026-12-31/job-296e1d1221.proof) | verified | 132 | 13,660 | 0 | 0 | present |

## Time

Seconds, median (least to most) of the released runs.

| Stage | Seconds |
| --- | ---: |
| capture | 0.2 (0.2 to 0.3) |
| inventory | 12.2 (11.7 to 12.7) |
| seal | 3.3 (3.3 to 3.4) |
| before cleaning | 2.7 (2.1 to 3.3) |
| clean | 26.7 (26.4 to 27.1) |
| test the app | 0.2 (0.2 to 0.3) |
| freeze | 0.3 (0.3 to 0.4) |
| separate memory | 2.3 (2.2 to 2.5) |
| separate disks | 38.7 (38.1 to 39.3) |
| start apart | 1.0 (1.0 to 1.1) |
| check the record | 0.0 (0.0 to 0.0) |
| check memory | 0.9 (0.9 to 1.0) |
| check disks | 20.6 (20.5 to 20.7) |
| test the bug | 7.7 (7.6 to 7.8) |
| take the artifact's digests | 14.8 (12.7 to 15.6) |
| look at the source again | 0.3 (0.3 to 0.3) |
| all | 131.7 (128.8 to 133.0) |

## Checking speed

| Read | GiB a second |
| --- | ---: |
| Memory, searched from the host | 2.25 (2.07 to 2.39) |
| Disk, searched in the inspector machine | 0.59 (0.56 to 0.61) |

## Where

A Boxd machine with 8 processors, kernel 6.18.0-boxd7, virtax 0.1.29 with `patches/virtax`. All runs used the same programs, whose digests are in the signed files.

The source is the example shop with 200 invented customers. To check a file yourself:

    nobody-proof verify 2026-12-31/job-d842b92c8e.proof --trust proof.key.pub --at 1798728596

`--at` is the moment to judge it for: these files expire after a day, and their copies were deleted.
