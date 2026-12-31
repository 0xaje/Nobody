# Threat model

**What is protected:** the listed values of the source machine, and the source machine itself.

| Who | Trusted? | Why |
| --- | --- | --- |
| The operator, and root on the worker | Yes | They can read the source's memory already |
| virtax and the host's kernel | Yes | They hold every machine's memory and disks |
| `nobody-check` and `nobody-proof` | Yes | They decide. They are small, and share no code with the cleaner |
| `nobody-clean` and its kernel module | **No** | It runs inside the copy. Its word that something was cleaned is never taken |
| The copy: its app, database and kernel | **No** | It cannot change a result: memory is read from the host, and disks in another machine |
| Whoever is given a copy | **No** | They get only what passed |

| What could go wrong | What stops it |
| --- | --- |
| The copy sends mail or takes payments | It starts on a new network with no way out, and is seen to fail at reaching the internet, a name and the source |
| Something is left in it | The outside check reads all memory and all disk blocks. One match, or one unread page, and it is not released |
| The old value lies in a layer under a newer one | Memory is merged into one layer and the disk written anew, and both are read again after that |
| The checks pass, and the copy is then changed | The signed file has a digest of the memory, the disks and the configuration. `nobody open` reads them again before it gives a machine out |
| The signed file is changed | Any changed byte breaks the signature |
| Somebody gives themselves a copy | A policy can ask for approval by another person. The API holds to it; whoever is administrator of the machine can go around it |
| An old or withdrawn copy is used | The file has an end date, and `nobody revoke` stops it |
| Nobody crashes | No signed file exists until the end, and nothing is released without one. The copy stays sealed. `nobody recover` removes it |
| The list of real values leaks | It lives in the engine's memory, and goes into the copy only in a box sealed for the cleaner's one run. It is never written to a file, a log or the signed file |
| Another web page or computer uses the API | It listens on 127.0.0.1 only, checks the `Host` header, and needs a token that is in no cookie. A caller can only name a policy that is already there, never send one |
| One of several connected copies is not clean | None of the group is released |
| Pausing connected machines for the capture leaves them paused | A process of its own resumes them, also when the job is killed |
| A login of the copy opens the source | Each credential is tried both ways in throwaway forks |

**Not protected against:** a dishonest operator, a stolen signing key, a fault in virtax or the kernel, and personal data that
the policy does not list.
