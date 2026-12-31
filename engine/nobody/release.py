"""Gives out a machine made from a verified copy. The proof is checked first, and then that the copy is still the very
thing the proof is about: its memory, disks and configuration are read again and compared with the signed digests."""

from __future__ import annotations

import json
from pathlib import Path

from . import evidence
from .check import Checker
from .cluster import Cluster, Guest
from .errors import Inconclusive, Refused
from .sever import Severer, let_go

LABEL = "nobody.released"


def signed(proof: Path) -> dict:
    """The evidence in a proof. Only for one that nobody-proof has called genuine."""
    return json.loads(proof.read_bytes().rstrip(b"\n").rpartition(b"\n")[0])


def give(cluster: Cluster, checker: Checker, severer: Severer, inspector, proof: Path, said: dict, job: str) -> Guest:
    """`inspector` makes a sealed machine that disks are attached to. The caller removes it, whatever happens."""
    if not said["release"]:
        # As `proof verify` ends: a changed file is refused, and one that is genuine but expired or revoked is no answer now.
        raise (Inconclusive if said["genuine"] else Refused)("the proof does not allow a release: " + "; ".join(said["why"]))
    artifact = signed(proof)["artifact"]
    point = cluster.client.point.get(artifact["point"])
    if evidence.configuration(point) != artifact["config"]:
        raise Refused("the copy's configuration is not the one that was checked")
    name, disks = f"{job}-open", []
    network = cluster.network(name)
    machine = None
    try:
        # It runs from here on, but sealed: nobody is told of it before the comparison is done.
        machine = cluster.fork(point, network, name, disks)
        if severer.digest(checker, machine, job) != artifact["memory"]["digest"]:
            raise Refused("the copy's memory is not what was checked")
        found = checker.digests(cluster, inspector().machine, point, disks)
        if [d["digest"] for d in found] != [d["digest"] for d in artifact["disks"]]:
            raise Refused("a disk of the copy is not what was checked")
        for looked_at in disks[len(point.disks) :]:
            let_go(lambda one=looked_at: cluster.client.disk.remove(one))
    except BaseException:
        if machine:
            cluster.remove(machine)
        for disk in disks:
            let_go(lambda one=disk: cluster.client.disk.remove(one))
        cluster.client.network.remove(network)
        raise
    return Guest(cluster.client, machine)
