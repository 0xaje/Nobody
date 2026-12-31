import dataclasses
import hashlib
import secrets
from pathlib import Path
from types import SimpleNamespace

import pytest

from nobody import inventory, policy
from nobody.errors import Refused

ONE = policy.parse(Path("examples/shop/privacy.yaml").read_text(encoding="utf-8"))
TWO = policy.parse(Path("examples/shop/privacy-two.yaml").read_text(encoding="utf-8"))
EMAIL, NAME, PHONE = ONE.fields
TOKEN = secrets.token_hex(16)


def machine(asked, emails, names, *, order=sorted):
    """A machine with these customers, without the credentials that need a real database."""
    # In the example the second shop has a token of its own too: left out, as there is one token here.
    asked = dataclasses.replace(asked, credentials=tuple(c for c in asked.credentials if c.elsewhere or (asked is ONE and c.hash == "sha256")))
    hashed = hashlib.sha256(TOKEN.encode()).hexdigest()
    database = SimpleNamespace(in_order=order, values=lambda field: [hashed])
    guest = SimpleNamespace(must=lambda *a, **k: TOKEN.encode() + b"\n")
    return inventory.Read(guest, asked, database, [(EMAIL, emails, True), (NAME, names, False)], {})


def test_a_customer_is_the_same_invented_person_on_both():
    for reads in ([ONE, TWO], [TWO, ONE]):
        first, second = inventory.decide(
            [machine(reads[0], ["ada@shop.example", "bob@shop.example"], ["Ada Lovelace"]), machine(reads[1], ["ada@shop.example", "cy@shop.example"], ["Ada Lovelace", "Cy Young"])]
        )
        assert first.pairs is second.pairs and inventory.shared([first, second]) == 2
        made = [first.pairs[e] for e in ("ada@shop.example", "bob@shop.example", "cy@shop.example")]
        assert made == sorted(made) and len(set(made)) == 3
        # Whichever machine the token is met on first, its hash is that of its replacement.
        assert first.pairs[hashlib.sha256(TOKEN.encode()).hexdigest()] == hashlib.sha256(first.pairs[TOKEN].encode()).hexdigest()
        assert sorted([len(first.secrets), len(second.secrets)]) == [0, 1]


def test_what_does_not_fit_together_is_refused():
    with pytest.raises(Refused, match="different orders"):
        inventory.decide([machine(ONE, ["a@shop.example", "b@shop.example"], []), machine(TWO, ["a@shop.example", "b@shop.example"], [], order=lambda v: sorted(v, reverse=True))])
    with pytest.raises(Refused, match="none has it"):
        inventory.decide([machine(TWO, ["a@shop.example"], [])])
