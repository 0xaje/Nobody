"""nobody: makes a working copy of a running virtax machine that holds no listed customer value, and proves it.

Exit codes: 0 done and released; 1 refused, or a proof that was changed; 3 inconclusive, expired or revoked; 2 the command
itself was wrong."""

from __future__ import annotations

import argparse
import functools
import json
import os
import sys
from pathlib import Path

import virtax

from . import captures, challenge, compare, copies, desk, detect, environments, evidence, fixes, group, hooks, incidents, library, office, pdf, people, policies, policy, recover, release, report, resources, schedules, serve, sso, workspaces
from .check import Checker
from .cluster import Cluster
from .errors import Inconclusive, Refused
from .pipeline import Job
from .sever import Severer
from .turn import turn

MORE = {"compare": compare, "regress": compare, "history": compare, "workspace": workspaces, "fix": fixes, "incident": incidents, "capture": captures, "copy": copies, "resources": resources, "env": environments, "schedule": schedules, "policy": policies, "records": office, "challenge": challenge}
"""Commands that a module of their own takes care of."""
HOME = Path(os.environ.get("NOBODY_HOME", Path.home() / ".nobody"))


def arguments() -> argparse.Namespace:
    asked = argparse.ArgumentParser(prog="nobody", description=__doc__.partition("\n")[0])
    asked.add_argument("--programs", type=Path, default=Path(os.environ.get("NOBODY_PROGRAMS", "/usr/local/bin")), help="the folder with Nobody's own programs")
    asked.add_argument("--key", type=Path, default=HOME / "proof.key", help="the key that signs proofs; made when there is none")
    asked.add_argument("--jobs", type=Path, default=HOME / "jobs", help="where journals and proofs are kept")
    asked.add_argument("--inspector-image", default="docker.io/library/busybox:1.37-musl")
    asked.add_argument("--json", action="store_true", help="answer in JSON only")
    asked.add_argument("--id", help=argparse.SUPPRESS)
    do = asked.add_subparsers(dest="do", required=True)
    make = do.add_parser("make", help="copy, clean, separate and check a machine")
    make.add_argument("source", nargs="?", help="an environment, or a machine's name or id; the policy's unless given")
    make.add_argument("--policy", type=Path, help="the environment's own unless given")
    make.add_argument("--bug", type=Path, help="the script that says present or absent; the policy's unless given")
    make.add_argument("--leave", action="store_true", help="keep the job's machines, to look at a failure")
    make.add_argument("--replace", action="store_true", help="when the new copy is released, remove older ones of the same source and bug")
    make.add_argument("--name", help="what the copy is called in the library")
    make.add_argument("--capture", help="start from a capture that was kept, instead of the machine as it is now")
    make.add_argument("--incident", help="the incident that the copy is for")
    several = do.add_parser("together", help="copy connected machines at one moment, with the same invented people in each; all are released or none")
    several.add_argument("policies", type=Path, nargs="+", help="a policy for each machine")
    proof = do.add_parser("proof", help="judge a proof by itself").add_subparsers(dest="proof", required=True).add_parser("verify")
    proof.add_argument("file", type=Path)
    proof.add_argument("--trust", type=Path, help="the public key to trust; this machine's own unless given")
    proof.add_argument("--policy", type=Path, help="also demand that the copy was made under this very policy")
    look = do.add_parser("detect", help="suggest columns that seem to hold personal data; reads a throwaway copy")
    look.add_argument("source", nargs="?")
    look.add_argument("--policy", type=Path, help="the environment's own unless given")
    shown = do.add_parser("report", help="make a page from a proof, that opens without a network, or a PDF if the name ends so")
    shown.add_argument("file", type=Path)
    shown.add_argument("--trust", type=Path)
    shown.add_argument("--out", type=Path, required=True)
    give = do.add_parser("open", help="start a sealed machine from a verified copy, if it is still what was checked")
    give.add_argument("files", type=Path, nargs="+", metavar="file", help="all the files of a group that was made together, to start them on one sealed network")
    give.add_argument("--trust", type=Path)
    revoke = do.add_parser("revoke", help="let a job's copy never be opened again")
    revoke.add_argument("job")
    shut = do.add_parser("close", help="remove a machine that open made")
    shut.add_argument("job", help="the job that open said")
    yes = do.add_parser("approve", help="let a verified copy be opened, when its policy asks for another person's approval")
    yes.add_argument("job")
    who = do.add_parser("person", help="who may use the API, and as what").add_subparsers(dest="person", required=True)
    who.add_parser("list")
    for what, words in (("add", "shows the person's token, once"), ("invite", "shows a code, once, that the person changes for a token in the web page"), ("change", "the role, the projects, or how long")):
        new = who.add_parser(what, help=words)
        new.add_argument("name")
        new.add_argument("--role", choices=list(people.ROLES), required=what != "change")
        new.add_argument("--days", type=int, help="access ends after so many days")
        new.add_argument("--project", action="append", help="sees only this project; may be given several times")
        if what == "change":
            new.add_argument("--all-projects", action="store_true")
        else:
            new.add_argument("--service", action="store_true", help="a program, and not a person")
            new.add_argument("--email", help="who signs in with this address is this person")
    sign = do.add_parser("sso", help="sign in with the organisation's own accounts (OpenID Connect)").add_subparsers(dest="sso", required=True)
    new = sign.add_parser("set", help="the client's secret is read from standard input")
    new.add_argument("issuer", help="such as https://accounts.example.com")
    new.add_argument("client")
    sign.add_parser("off")
    who.add_parser("remove").add_argument("name")
    do.add_parser("audit", help="what was done, and whether the log is whole")
    tell = do.add_parser("hook", help="tell other programs what happened, while nobody serve runs").add_subparsers(dest="hook", required=True)
    tell.add_parser("list")
    new = tell.add_parser("add", help="shows the secret that messages are signed with, once")
    new.add_argument("name")
    new.add_argument("url", help="https://..., or http:// on this computer; - reads it from standard input")
    new.add_argument("--event", action="append", default=[], choices=hooks.EVENTS, help="only these; may be given several times")
    for what, words in (("remove", None), ("test", "send a message of the type hook.test now")):
        tell.add_parser(what, help=words).add_argument("name")
    web = do.add_parser("serve", help="the HTTP API and the web page, for this computer only")
    web.add_argument("--policies", type=Path, required=True, help="the folder with the policies that may be used")
    web.add_argument("--port", type=int, default=8765)
    web.add_argument("--url", help="where people reach it, when something in front of it adds https: https://nobody.example.com")
    do.add_parser("copies", help="list the verified copies that there are")
    do.add_parser("expire", help="remove copies whose time is over")
    for module in dict.fromkeys(MORE.values()):
        module.commands(do)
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
        **({"id": given.id} if given.id else {}),
    )


def about_make(job: Job, client: virtax.Client, given: argparse.Namespace) -> None:
    """What is asked of a job beside its policy, looked at before anything is made."""
    resources.limits(HOME).disk(HOME)
    resources.limits(HOME).storage(client)
    if given.name and (not people.NAME.fullmatch(given.name) or given.name.startswith("job-")):
        raise Refused("a copy's name has letters, digits and . _ -, and does not look like a job's")
    if given.incident:
        incidents.records(HOME).get(given.incident)
    if given.capture:
        one = captures.records(HOME).get(given.capture)
        if job.cluster.find(job.policy.source).id != one["machine"]:
            raise Refused(f"the capture {given.capture} is not of {job.policy.source}")
        job.kept = captures.whole(client, one)
    job.about |= {"name": given.name, "capture": given.capture, "incident": given.incident}


def main() -> int:
    given = arguments()
    if given.id and not serve.JOB.fullmatch(given.id):
        print("--id is not a job's id", file=sys.stderr)
        return 2
    trust = getattr(given, "trust", None) or given.key.with_name(given.key.name + ".pub")
    revoked, judge = given.jobs / "revoked", given.programs / "nobody-proof"

    def answer(what: dict, words: str) -> None:
        print(json.dumps(what, indent=2) if given.json else words)

    here = desk.Desk(HOME, given.jobs, given.programs, given.key, given.key.with_name(given.key.name + ".pub"), given.json, lambda client, asked, checks, **more: new_job(client, asked, checks, argparse.Namespace(**vars(given) | more)))
    if given.do in MORE:
        try:
            return MORE[given.do].run(given, here)
        except desk.Wrong as why:
            print(why, file=sys.stderr)
            here.json and print(json.dumps({"why": str(why)}))
            return 2
        except (Refused, Inconclusive) as why:
            here.answer({"why": str(why)}, f"{'refused' if isinstance(why, Refused) else 'inconclusive'}: {why}")
            return 1 if isinstance(why, Refused) else 3

    if given.do in ("make", "detect"):
        known = next((e for e in environments.records(HOME).all() if given.source and given.source in (e["name"], e["source"])), None)
        given.policy = given.policy or (Path(known["policy"]) if known and known["policy"] else None)
        given.source = known["source"] if known else given.source
        if not given.policy:
            print("a policy is needed: give --policy, or one to the environment with `nobody env change`", file=sys.stderr)
            return 2
    audit = people.Audit(HOME / "audit.log")
    if given.do == "audit":
        told = audit.read()
        lines = [f"{report.when(e['at'])}  {e['person']:16} {e['did']:8} {e['to']}  {e['came']}" if e else "a line that cannot be read" for e in told["entries"]]
        answer(told, "\n".join([*lines, f"whole, last digest {told['last']}" if told["whole"] else f"CHANGED at line {told['broken_at']}"]))
        return 0 if told["whole"] else 1

    if given.do in ("person", "approve"):
        everyone = people.People(HOME / "people.json")
        try:
            if given.do == "approve":
                file = given.jobs / f"{given.job}.proof"
                if not serve.JOB.fullmatch(given.job) or not file.exists():
                    print(f"no copy is called {given.job}", file=sys.stderr)
                    return 2
                one = people.approve(given.jobs, given.job, evidence.verify(judge, file, trust, revoked), people.me())
                answer(one, f"approved by {one['person']}: {given.job}")
            elif given.person == "list":
                there = [people.shown(p) for p in everyone.all()]
                answer({"people": there}, "\n".join(f"{p['name']:20} {p['role']:10} {'invited ' if p['invited'] else ''}{', '.join(p['projects']) if p['projects'] is not None else 'all projects'} {'until ' + report.when(p['until']) if p['until'] else ''}" for p in there) or "nobody yet")
            elif given.person == "change":
                one = everyone.change(given.name, given.role, given.project, given.all_projects, given.days)
                answer(people.shown(one), f"changed: {given.name}")
            elif given.person in ("add", "invite"):
                invited = given.person == "invite"
                token = everyone.add(given.name, given.role, given.days or (7 if invited else None), given.project, "service" if given.service else "person", given.email, invited)
                answer({"name": given.name, "role": given.role, "code" if invited else "token": token}, f"The {'code' if invited else 'token'} of {given.name}, shown only now:\n{token}")
            else:
                everyone.remove(given.name)
                answer({"removed": given.name}, f"removed: {given.name}")
        except Refused as why:
            answer({"why": str(why)}, f"refused: {why}")
            return 1
        # What comes through the API is logged there, with how it ended.
        if "NOBODY_PERSON" not in os.environ and (given.do == "approve" or given.person != "list"):
            audit.write(people.me(), given.do if given.do == "approve" else f"{given.person} person", given.job if given.do == "approve" else given.name, "done")
        return 0

    if given.do == "sso":
        door = sso.SignOn(HOME)
        try:
            if given.sso == "set":
                told = door.begin_with(given.issuer, given.client, sys.stdin.readline().strip())
            else:
                door.path.unlink(missing_ok=True)
                told = {"issuer": None}
        except Refused as why:
            answer({"why": str(why)}, f"refused: {why}")
            return 1
        audit.write(people.me(), f"{given.sso} sso", "", "done")
        answer(told, f"people sign in at {told['issuer']}" if told["issuer"] else "single sign-on is off")
        return 0

    if given.do == "hook":
        every = hooks.Hooks(HOME, given.jobs)
        try:
            if given.hook == "list":
                there = [{"name": h.name, "host": h.host, "events": h.events, "last": next((s for s in reversed(every.sent(h.name)) if s["came"] != "before the hook"), None)} for h in every.all()]
                answer({"hooks": there}, "\n".join(f"{h['name']:20} {h['host']:30} " + (f"{report.when(h['last']['at'])}  {h['last']['type']}  {h['last']['came']}" if h["last"] else "nothing sent yet") for h in there) or "no hooks")
                return 0
            if given.hook == "test":
                wrong = every.test(given.name)
                answer({"arrived": not wrong, "why": wrong}, wrong or "arrived")
                return 1 if wrong else 0
            if given.hook == "add":
                secret = every.add(given.name, sys.stdin.readline().strip() if given.url == "-" else given.url, given.event)
                answer({"name": given.name, "secret": secret}, f"The secret of {given.name}, shown only now:\n{secret}")
            else:
                every.remove(given.name)
                answer({"removed": given.name}, f"removed: {given.name}")
        except Refused as why:
            answer({"why": str(why)}, f"refused: {why}")
            return 1
        audit.write(people.me(), f"{given.hook} hook", given.name, "done")
        return 0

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
        words = [f"{c.job}  {c.source}  {c.point}  until {report.when(c.expires_at)}{'  REVOKED' if c.revoked else ''}" for c in there]
        answer({"copies": [vars(c) for c in there]}, "\n".join(words) or "no copies")
        return 0

    if given.do == "proof":
        said = evidence.verify(judge, given.file, trust, revoked, *(("--policy", policy.load(given.policy).digest) if given.policy else ()))
        said = people.held(said, given.file, given.jobs)
        words = "genuine" if said["genuine"] else "NOT GENUINE"
        answer(said, "\n".join([f"{words}, {'release allowed' if said['release'] else 'no release'}", *said["why"]]))
        return 0 if said["release"] else 3 if said["genuine"] else 1

    if given.do == "report":
        said = evidence.verify(judge, given.file, trust, revoked)
        if not said["genuine"]:
            answer(said, "NOT GENUINE, so there is no page: " + "; ".join(said["why"]))
            return 1
        told = release.signed(given.file)
        given.out.write_bytes(pdf.page(told, said) if given.out.suffix == ".pdf" else report.page(told, said).encode())
        answer(said | {"page": str(given.out)}, str(given.out))
        return 0

    if given.do == "serve":
        service = serve.Service(jobs=given.jobs, policies=given.policies, key=given.key, programs=given.programs, home=HOME, url=given.url)
        server = serve.serve(service, given.port)
        hooks.Hooks(HOME, given.jobs).watch()
        service.runner.watch()
        print(f"http://127.0.0.1:{server.server_address[1]}/\nThe token is in {HOME / 'api.token'}; {HOME / 'api-read.token'} can only read.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        return 0

    with turn(), virtax.Client() as client:
        if given.do == "recover":
            done = recover.recover(Cluster(client), Checker(str(given.programs / "nobody-check")), Severer(given.programs / "nobody-sever"), given.jobs)
            answer(done, "\n".join(f"{job}: {'left: ' + ', '.join(left) if left else 'all removed'}" for job, left in done.items()) or "nothing to recover")
            return 1 if any(done.values()) else 0

        if given.do == "close":
            path = given.jobs / f"{given.job}.json"
            told = json.loads(path.read_text(encoding="utf-8")) if serve.JOB.fullmatch(given.job) and path.exists() else {}
            if told.get("what") != "open":
                print(f"{given.job} is not a machine that open made", file=sys.stderr)
                return 2
            left = recover.remove(Cluster(client), given.job)
            if not left:
                path.write_text(json.dumps(told | {"result": "closed", "keeps": []}, indent=2) + "\n", encoding="utf-8")
            answer({"closed": given.job, "left": left, "why": ", ".join(left)}, "closed" if not left else f"left: {', '.join(left)}")
            return 1 if left else 0

        if given.do == "expire":
            over = library.expired(given.jobs)
            for copy in over:
                library.remove(Cluster(client), given.jobs, copy, "expired")
            gone = {"removed": [c.job for c in over], "workspaces": workspaces.over(here, client), "captures": captures.over(here, client), "evidence": office.over(here)}
            answer(gone, "\n".join(f"removed: {one}" for some in gone.values() for one in some) or "none has expired")
            return 0

        if given.do == "open":
            said = [people.held(evidence.verify(judge, file, trust, revoked), file, given.jobs) for file in given.files]
            # A job only for its way of making a sealed helper, and of removing it.
            helper = new_job(client, None, Path(), given)
            helper.begin("open")
            keeps: list[str] = []
            try:
                several = len(given.files) > 1
                if several and all(s["genuine"] for s in said):
                    release.one_group(given.files)
                network = helper.cluster.network(f"{helper.id}-open") if several else None
                inspector = functools.cache(lambda: helper.helper("release"))
                try:
                    guests = [release.give(helper.cluster, helper.checker, helper.severer, inspector, file, one, helper.id, network, n) for n, (file, one) in enumerate(zip(given.files, said), 1)]
                except BaseException:
                    # Those of the group that had already started go too: all of them are given out or none is.
                    recover.remove(helper.cluster, helper.id)
                    raise
                keeps += [f"{helper.id}-open", *(f"{helper.id}-open-{n + 1}" for n in range(len(guests) if several else 0))]
            except (Refused, Inconclusive) as why:
                answer({"opened": None, "why": str(why)}, f"not opened: {why}")
                return 1 if isinstance(why, Refused) else 3
            finally:
                for left in helper.settle(keeps, "opened" if keeps else "refused"):
                    print(f"left behind: {left}", file=sys.stderr)
            answer({"opened": guests[0].machine, "machines": [g.machine for g in guests], "job": helper.id}, "\n".join(g.machine for g in guests))
            return 0

        if given.do == "together":
            jobs = [new_job(client, policy.load(path), path.parent, given) for path in given.policies]
            if len({job.policy.source for job in jobs}) < 2:
                print("together needs policies of two machines or more", file=sys.stderr)
                return 2
            try:
                for job, path in zip(jobs, given.policies):
                    policies.obey(HOME, job.policy)
                    policies.keep(HOME, path, job.policy)
                resources.limits(HOME).disk(HOME)
                resources.limits(HOME).storage(client, len(jobs))
            except Refused as why:
                answer({"why": str(why), "jobs": []}, f"refused: {why}")
                return 1
            ended = group.run(jobs)
            for job in jobs:
                for left in job.settle([job.artifact["point"]] if job.journal["released"] else []):
                    print(f"left behind: {left}", file=sys.stderr)
            words = []
            for job in jobs:
                words += [f"{job.policy.source}: {job.journal['result'].upper()}" + (f": {job.journal['why']}" if "why" in job.journal else "")]
                words += [f"  copy:  {job.artifact['point']}" if job.journal["released"] else "  not released", f"  proof: {job.proof}"]
            answer({"jobs": [one | {"proof": str(job.proof)} for one, job in zip(ended, jobs)]}, "\n".join(words))
            return 0 if all(e["released"] for e in ended) else 1 if any(e["result"] == "refused" for e in ended) else 3

        asked = policy.load(given.policy, given.source, getattr(given, "bug", None))
        job = new_job(client, asked, given.policy.parent, given)
        job.about = {"policy_file": str(given.policy.resolve()), "bug_file": str(given.bug.resolve()) if getattr(given, "bug", None) else None}
        if given.do == "make":
            try:
                about_make(job, client, given)
                policies.obey(HOME, asked)
                policies.keep(HOME, given.policy, asked)
            except Refused as why:
                answer({"why": str(why), "released": False}, f"refused: {why}")
                return 1
        if given.do == "detect":
            job.begin("detect")
            try:
                found, passed_over = job.detect()
            finally:
                for left in job.settle([], "looked"):
                    print(f"left behind: {left}", file=sys.stderr)
            known = {*map(str, asked.fields), *(str(c.column) for c in asked.credentials)}
            rows = [{"field": s.field, "kind": s.kind, "rows": s.rows, "of": s.of, "sure": s.sure, "in_policy": s.field in known, "reviewed": s.field in asked.reviewed} for s in found]
            open_ones = detect.unnamed(job.secrets, asked)
            words = [f"{'in the policy' if r['in_policy'] else 'reviewed' if r['reviewed'] else 'NOT LISTED':13}  {r['kind']:10}  {r['rows']:6} of {r['of']:6} rows  {r['sure']:6}  {r['field']}" for r in rows]
            words += [f"not looked into: {one}" for one in passed_over] + [f"secret, NOT NAMED: {one}" for one in open_ones] + [f"{n} lines with an email: {path}" for path, n in job.logs.items()]
            words += ["These are suggestions. Personal data in other forms is not found."]
            answer({"found": rows, "not_looked_into": passed_over, "secrets": job.secrets, "secrets_not_named": open_ones, "logs": job.logs}, "\n".join(words))
            return 0 if all(r["in_policy"] or r["reviewed"] for r in rows) else 1
        ended = job.run()
        if given.leave:
            job.journal["cleared"] = True
            job.write()
        else:
            for left in job.settle([job.artifact["point"]] if ended["released"] else []):
                print(f"left behind: {left}", file=sys.stderr)
        if given.capture:
            captures.used(HOME, given.capture, ended["job"])
        if given.incident and ended["released"]:
            incidents.records(HOME).change(given.incident, lambda r: r["copies"].append(ended["job"]))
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
