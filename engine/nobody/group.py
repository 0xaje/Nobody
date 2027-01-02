"""Connected machines, copied together. They are captured at one moment and share one list, so that a customer becomes the
same invented person on each. All of them are released, or none is."""

from __future__ import annotations

import time
from contextlib import ExitStack

from . import guard, inventory
from .errors import Refused
from .pipeline import Job


def run(jobs: list[Job]) -> list[dict]:
    name = "+".join(sorted(job.policy.source for job in jobs))
    for job in jobs:
        job.group = {"machines": name, "of": len(jobs), "by": jobs[0].id}
        job.begin("make")
    ended = [job.attempt(lambda job=job: None) for job in jobs]
    ended = _all(jobs, ended, lambda: _take(jobs))
    for number, job in enumerate(jobs):
        if all(result == "verified" for result, _ in ended):
            job.say(f"{job.id}: {job.policy.source}")
            ended[number] = job.attempt(job.make)
    ended = _all(jobs, ended, lambda: _together(jobs))
    for job, (result, why) in zip(jobs, ended):
        if result == "verified" and any(other != "verified" for other, _ in ended):
            result, why = "refused", "another machine of the group was not verified, and they are released together or not at all"
        job.end(result, why)
    if any(job.journal["released"] for job in jobs) and not all(job.journal["released"] for job in jobs):
        # Signing one of them failed after another was signed.
        for job in jobs:
            job.revoke("another machine of the group could not be released")
    return [job.journal for job in jobs]


def _all(jobs: list[Job], ended: list, step) -> list:
    """A step for all of them: what stops one stops all."""
    if any(result != "verified" for result, _ in ended):
        return ended
    result, why = jobs[0].attempt(step)
    return ended if result == "verified" else [(result, why)] * len(jobs)


def _take(jobs: list[Job]) -> None:
    client = jobs[0].cluster.client
    with ExitStack() as stages:
        told = [stages.enter_context(job.stage("capture")) for job in jobs]
        for job in jobs:
            job.find()
        began = time.monotonic()
        with guard.paused(client, [job.source.id for job in jobs]):
            for job, one in zip(jobs, told):
                job.capture(one)
        for one in told:
            one["paused_together_seconds"] = round(time.monotonic() - began, 2)
    with ExitStack() as stages:
        told = [stages.enter_context(job.stage("inventory")) for job in jobs]
        for job, listed in zip(jobs, inventory.decide([job.read() for job in jobs], jobs[0].invent_key())):
            job.listed = listed
        for job, one in zip(jobs, told):
            job.judge(one)
            one["values_shared"] = inventory.shared([j.listed for j in jobs])


def _together(jobs: list[Job]) -> None:
    """The finished copies, as machines on one sealed network, where they find each other by the names they had."""
    first = jobs[0]
    with ExitStack() as stages:
        told = [stages.enter_context(job.stage("test them together")) for job in jobs]
        network = first.cluster.network(f"{first.id}-together")
        first.networks.append(network)
        guests = [job.fork(job.cluster.client.point.get(job.artifact["point"]), "together", network=network) for job in jobs]
        for job, guest, one in zip(jobs, guests, told):
            one["together"] = said = job.script(guest, job.policy.together, 60) if job.policy.together else None
            if said is not None and not said.startswith("connected"):
                raise Refused(f"{job.policy.source} did not find the other machines again")
        if all(one["together"] is None for one in told):
            raise Refused("no policy of the group has checks.together, so nothing shows that the copies work together")
        for job, guest in zip(jobs, guests):
            job.drop(guest)
