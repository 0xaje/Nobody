"""nobody: makes a working copy of a running virtax machine that holds no listed customer value, and proves it.

Exit codes: 0 done and released; 1 refused, or a proof that was changed; 3 inconclusive, expired or revoked; 2 the command
itself was wrong."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import virtax

from . import evidence, library, policy, recover, release, report
from .check import Checker
from .cluster import Cluster
from .errors import Inconclusive, Refused
from .pipeline import Job
from .sever import Severer

HOME = Path(os.environ.get("NOBODY_HOME", Path.home() / ".nobody"))


def arguments() -> argparse.Namespace:
    asked = argparse.ArgumentParser(prog="nobody", description=__doc__.partition("\n")[0])
    asked.add_argument("--programs", type=Path, default=Path(os.environ.get("NOBODY_PROGRAMS", "/usr/local/bin")), help="the folder with Nobody's own programs")
    asked.add_argument("--key", type=Path, default=HOME / "proof.key", help="the key that signs proofs; made when there is none")
    asked.add_argument("--jobs", type=Path, default=HOME / "jobs", help="where journals and proofs are kept")
    asked.add_argument("--inspector-image", default="docker.io/library/busybox:1.37-musl")
    asked.add_argument("--json", action="store_true", help="answer in JSON only")
    do = asked.add_subparsers(dest="do", required=True)
    make = do.add_parser("make", help="copy, clean, separate and check a machine")
    make.add_argument("source", nargs="?", help="the machine's name or id; the policy's unless given")
    make.add_argument("--policy", type=Path, required=True)
    make.add_argument("--bug", type=Path, help="the script that says present or absent; the policy's unless given")
    make.add_argument("--leave", action="store_true", help="keep the job's machines, to look at a failure")
    make.add_argument("--replace", action="store_true", help="when the new copy is released, remove older ones of the same source and bug")
    proof = do.add_parser("proof", help="judge a proof by itself").add_subparsers(dest="proof", required=True).add_parser("verify")
    proof.add_argument("file", type=Path)
    proof.add_argument("--trust", type=Path, help="the public key to trust; this machine's own unless given")
    proof.add_argument("--policy", type=Path, help="also demand that the copy was made under this very policy")
    look = do.add_parser("detect", help="suggest columns that seem to hold personal data; reads a throwaway copy")
    look.add_argument("source", nargs="?")
    look.add_argument("--policy", type=Path, required=True)
    shown = do.add_parser("report", help="make a page from a proof, that opens without a network")
    shown.add_argument("file", type=Path)
    shown.add_argument("--trust", type=Path)
    shown.add_argument("--out", type=Path, required=True)
    give = do.add_parser("open", help="start a sealed machine from a verified copy, if it is still what was checked")
    give.add_argument("file", type=Path)
    give.add_argument("--trust", type=Path)
    revoke = do.add_parser("revoke", help="let a job's copy never be opened again")
    revoke.add_argument("job")
    do.add_parser("copies", help="list the verified copies that there are")
    do.add_parser("expire", help="remove copies whose time is over")
    do.add_parser("recover", help="remove what interrupted jobs left behind")
    return asked.parse_args()


def new_job(client: virtax.Client, asked: policy.Policy, checks: Path, given: argparse.Namespace) -> Job:
    return Job(
        policy=asked,
        cluster=Cluster(client),
        checker=Checker(str(given.programs / "nobody-check")),
        cleaner=given.programs / "nobody-clean",
        wiper=given.programs / "nobody_wipe.ko",
        severer=Severer(given.programs / "nobody-sever"),
        checks=checks,
        inspector_image=given.inspector_image,
        folder=given.jobs,
        signer=evidence.Signer(given.programs / "nobody-proof", given.key),
        say=(lambda line: print(line, file=sys.stderr, flush=True)),
    )


def main() -> int:
    given = arguments()
    trust = getattr(given, "trust", None) or given.key.with_name(given.key.name + ".pub")
    revoked, judge = given.jobs / "revoked", given.programs / "nobody-proof"

    def answer(what: dict, words: str) -> None:
        print(json.dumps(what, indent=2) if given.json else words)

    if given.do == "revoke":
        if not (given.jobs / f"{given.job}.json").exists():
            print(f"no job is called {given.job}", file=sys.stderr)
            return 2
        with revoked.open("a", encoding="utf-8") as file:
            file.write(given.job + "\n")
        answer({"revoked": given.job}, f"revoked: {given.job}")
        return 0

    if given.do == "copies":
        there = library.copies(given.jobs)
        words = [f"{c.job}  {c.source}  {c.point}  until {report.when(c.expires_at)}" for c in there]
        answer({"copies": [vars(c) for c in there]}, "\n".join(words) or "no copies")
        return 0

    if given.do == "proof":
        said = evidence.verify(judge, given.file, trust, revoked, *(("--policy", policy.load(given.policy).digest) if given.policy else ()))
        words = "genuine" if said["genuine"] else "NOT GENUINE"
        answer(said, "\n".join([f"{words}, {'release allowed' if said['release'] else 'no release'}", *said["why"]]))
        return 0 if said["release"] else 3 if said["genuine"] else 1

    if given.do == "report":
        said = evidence.verify(judge, given.file, trust, revoked)
        if not said["genuine"]:
            answer(said, "NOT GENUINE, so there is no page: " + "; ".join(said["why"]))
            return 1
        given.out.write_text(report.page(release.signed(given.file), said), encoding="utf-8")
        answer(said | {"page": str(given.out)}, str(given.out))
        return 0

    with virtax.Client() as client:
        if given.do == "recover":
            done = recover.recover(Cluster(client), Checker(str(given.programs / "nobody-check")), Severer(given.programs / "nobody-sever"), given.jobs)
            answer(done, "\n".join(f"{job}: {'left: ' + ', '.join(left) if left else 'all removed'}" for job, left in done.items()) or "nothing to recover")
            return 1 if any(done.values()) else 0

        if given.do == "expire":
            over = library.expired(given.jobs)
            for copy in over:
                library.remove(Cluster(client), given.jobs, copy, "expired")
            answer({"removed": [c.job for c in over]}, "\n".join(f"removed: {c.job}" for c in over) or "none has expired")
            return 0

        if given.do == "open":
            said = evidence.verify(judge, given.file, trust, revoked)
            # A job only for its way of making a sealed helper, and of removing it.
            helper = new_job(client, None, Path(), given)
            helper.begin("open")
            keeps: list[str] = []
            try:
                guest = release.give(helper.cluster, helper.checker, helper.severer, lambda: helper.helper("release"), given.file, said, helper.id)
                keeps.append(f"{helper.id}-open")
            except (Refused, Inconclusive) as why:
                answer({"opened": None, "why": str(why)}, f"not opened: {why}")
                return 1 if isinstance(why, Refused) else 3
            finally:
                for left in helper.settle(keeps, "opened" if keeps else "refused"):
                    print(f"left behind: {left}", file=sys.stderr)
            answer({"opened": guest.machine}, guest.machine)
            return 0

        asked = policy.load(given.policy, given.source, getattr(given, "bug", None))
        job = new_job(client, asked, given.policy.parent, given)
        if given.do == "detect":
            job.begin("detect")
            try:
                found, passed_over = job.detect()
            finally:
                for left in job.settle([], "looked"):
                    print(f"left behind: {left}", file=sys.stderr)
            known = {*map(str, asked.fields), *(str(c.column) for c in asked.credentials)}
            rows = [{"field": s.field, "kind": s.kind, "rows": s.rows, "in_policy": s.field in known, "reviewed": s.field in asked.reviewed} for s in found]
            words = [f"{'in the policy' if r['in_policy'] else 'reviewed' if r['reviewed'] else 'NOT LISTED':13}  {r['kind']:5}  {r['rows']:6} rows  {r['field']}" for r in rows]
            words += [f"not looked into: {one}" for one in passed_over] + ["These are suggestions. Personal data in other forms is not found."]
            answer({"found": rows, "not_looked_into": passed_over}, "\n".join(words))
            return 0 if all(r["in_policy"] or r["reviewed"] for r in rows) else 1
        ended = job.run()
        if given.leave:
            job.journal["cleared"] = True
            job.write()
        else:
            for left in job.settle([job.artifact["point"]] if ended["released"] else []):
                print(f"left behind: {left}", file=sys.stderr)
        # Only now, with a new copy that passed: until then the last good one stays.
        older = library.replaced_by(given.jobs, ended["job"]) if given.replace and ended["released"] else []
        for copy in older:
            library.remove(Cluster(client), given.jobs, copy, f"replaced by {ended['job']}")
        words = [f"{ended['result'].upper()}" + (f": {ended['why']}" if "why" in ended else "")]
        words += [f"copy:  {job.artifact['point']}"] if ended["released"] else ["nothing was released"]
        words += [f"replaced: {c.job}" for c in older]
        answer(ended | {"proof": str(job.proof), "replaced": [c.job for c in older]}, "\n".join([*words, f"proof: {job.proof}"]))
        return 0 if ended["released"] else 3 if ended["result"] == "inconclusive" else 1


if __name__ == "__main__":
    sys.exit(main())
