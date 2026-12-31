import base64
from pathlib import Path
from types import SimpleNamespace

import pytest

from nobody import policy
from nobody.adapters.redis import Redis
from nobody.errors import Inconclusive

CACHED = Path("examples/shop/privacy-cache.yaml").read_text(encoding="utf-8")


def redis(*texts, out=b"", errors=b""):
    lines = b"\n".join(base64.b64encode(t.encode()) for t in texts)
    done = SimpleNamespace(code=0, out=out, errors=errors, text=out.decode())
    return Redis(SimpleNamespace(must=lambda *a, **k: lines, run=lambda *a, **k: done), policy.Cache(6379, None))


def test_only_those_that_no_field_has_are_strangers():
    held = redis("session:Ada@shop.example.test", '{"email":"old@shop.example.test","phone":"+15557700101"}', "user-ada@shop.example.test", "plain")
    assert held.strangers({"ada@shop.example.test", "+15550000000"}) == {"email": ["old@shop.example.test"], "phone": ["+15557700101"]}
    assert held.strangers({"ada@shop.example.test", "old@shop.example.test", "+15557700101"}) == {}


def test_signing_in_worked_or_was_refused_and_anything_else_is_neither():
    assert redis(out=b"PONG\n").accepts("x")
    assert not redis(errors=b"AUTH failed: WRONGPASS invalid\n", out=b"NOAUTH Authentication required.\n").accepts("x")
    with pytest.raises(Inconclusive):
        redis(errors=b"Could not connect to Redis").accepts("x")


def test_the_cache_in_a_policy():
    read = policy.parse(CACHED)
    assert read.cache == policy.Cache(6379, "/shop/redis-password") and [c.cache for c in read.credentials] == [False, False, False, True]
    for old, new in [("kind: redis", "kind: memcached"), ("cache: {kind: redis, port: 6379, secret: /shop/redis-password}", ""), ("cache: true", "cache: 1.5")]:
        assert old in CACHED
        with pytest.raises(policy.BadPolicy):
            policy.parse(CACHED.replace(old, new))
