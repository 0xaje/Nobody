"""Redis beside the database, in the same machine: a cache or a store of sessions.

It finds names of keys and members by their hash, so those are changed by its own commands (`nobody-clean redis rename`).
Values are replaced in memory with everything else. Then each name is looked up again, and Redis writes its files anew.
"""

from __future__ import annotations

import base64
import json
import re

from .. import detect
from ..cluster import Guest
from ..errors import Inconclusive, Refused
from ..policy import Cache

CLEANER = "/run/nobody-clean"
FOUND = {"email": re.compile(detect.EMAIL), "phone": re.compile(detect.PHONE)}


class Redis:
    def __init__(self, guest: Guest, cache: Cache) -> None:
        self.guest, self.cache = guest, cache
        self.where = [str(cache.port), cache.secret or "-"]

    def strangers(self, listed: set[str]) -> dict[str, list[str]]:
        """In the fork that is thrown away: emails and phones that Redis has and no listed field does, such as those of
        a customer who was deleted from the database. By kind."""
        said = self.guest.must("reading Redis", [CLEANER, "redis", "read", *self.where], seconds=120)
        known, out = {v.lower() for v in listed}, {}
        for line in said.split():
            text = base64.b64decode(line).decode("utf-8", errors="replace")
            for kind, form in FOUND.items():
                for match in form.finditer(text):
                    # The form of a phone takes in the character before and the one after.
                    value = match[0] if kind == "email" else next(g for g in re.findall(r"[+(0-9][0-9 ().-]+[0-9]", match[0]))
                    # A listed one behind other text, as in user-ada@..., is replaced where it is.
                    if not any(value[n:].lower() in known for n in range(len(value))):
                        out.setdefault(kind, set()).add(value)
        return {kind: sorted(values) for kind, values in out.items()}

    def accepts(self, password: str) -> bool:
        command = 'IFS= read -r REDISCLI_AUTH; export REDISCLI_AUTH; exec redis-cli --no-auth-warning -p "$0" PING'
        done = self.guest.run(["sh", "-c", command, str(self.cache.port)], password.encode() + b"\n", seconds=30)
        said = done.text + done.errors.decode(errors="replace")
        if "PONG" in said and "WRONGPASS" not in said:
            return True
        if "WRONGPASS" in said or "NOAUTH" in said:
            return False
        raise Inconclusive("signing in to Redis neither worked nor was refused")

    def rename(self, pairs: bytes) -> dict:
        return json.loads(self.guest.sealed("renaming in Redis", [CLEANER, "redis", "rename", *self.where], pairs, seconds=120))

    def whole(self) -> dict:
        told = json.loads(self.guest.must("looking everything up in Redis", [CLEANER, "redis", "whole", *self.where], seconds=120))
        if not told["keys"]:
            raise Refused("Redis holds nothing, so nothing shows that it still works")
        return told
