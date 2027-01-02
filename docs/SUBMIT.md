# Handing in

Deadline: **2 January 2027, 23:59 CET**. Aim for 20:00. The last hand-in counts, so hand in early and again if something improves.

- [x] Register the team at https://virtax.dev/hackathon
- [x] Every member joins the Boxd Discord, channel #virtax-hackathon
- [ ] Star https://github.com/boxd-sh/virtax
- [ ] Record the video, 3 minutes at most
- [ ] Hand in at https://virtax.dev/hackathon/submit: the repository, and the video

## The video: a screen recording, about 2 min 40 s

Show only the shop with invented customers. Before recording, close other windows and notifications, and never show
`virtax.env` or a token.

| Time | On screen | Say |
| --- | --- | --- |
| 0:00 | The bug: `vx machine exec` of `checks/bug.sh` prints `present` | This shop has a real bug, listmonk 3331. It lives only in the running process: restart it, or copy the database, and it is gone. To fix it somebody needs this very machine, and it is full of customers. |
| 0:20 | `nobody make shop-prod ...`, the stages passing | Nobody forks it while it runs, on a network with no way out, and never touches the original. |
| 0:40 | The stages of cleaning, sped up and labelled so | Every listed value is replaced in memory and on disk while the app keeps running. No restart, or the bug would be lost. |
| 1:05 | `VERIFIED`, then the report's two pictures of memory | A separate program reads all the memory from the host. Before: almost nine thousand customer values. After: zero. |
| 1:30 | The report's table | Same processes, same bug. Its passwords fail on production, and it does not rest on production's memory or disk any more. |
| 1:45 | `planted.py`, with a value put back | If one value is left, it refuses. We put one back to show that. |
| 2:00 | One byte of the signed file changed, `nobody proof verify` | The result is signed. One changed byte, and nothing opens. |
| 2:15 | `results/README.md`, and the public run on GitHub | A hundred runs in a row, all verified, and once on an empty GitHub machine, from nothing. |
| 2:30 | The name | The bug came with us. The customers didn’t. |
