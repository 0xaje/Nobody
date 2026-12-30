import base64
import hashlib
import hmac
import struct

import pytest

from nobody.adapters.postgres import jsonb_text, scram, unpack
from nobody.errors import Refused
from nobody.policy import Field

FIELD = Field("t", "c", None)


def jsonb(pairs: dict[str, str]) -> bytes:
    """An object of texts as Postgres stores it, with every entry a length."""
    parts = [*pairs, *pairs.values()]
    entries = [len(p.encode()) for p in parts]
    return struct.pack(f"<I{len(parts)}I", 0x20000000 | len(pairs), *entries) + "".join(parts).encode()


def test_a_key_of_jsonb_is_read():
    data = jsonb({"tier": "gold", "phone": "+15550100"})
    assert jsonb_text(data, "phone") == "+15550100"
    assert jsonb_text(data, "mail") is None


def test_stored_values_lose_their_header_and_what_cannot_be_read_is_refused():
    assert unpack(bytes([(5 + 1) << 1 | 1]) + b"amara", FIELD) == b"amara"
    long = b"x" * 200
    assert unpack(struct.pack("<I", (len(long) + 4) << 2) + long, FIELD) == long
    for raw in (b"\x01\x12" + b"0" * 16, struct.pack("<I", 100 << 2 | 2) + b"0" * 96):
        with pytest.raises(Refused):
            unpack(raw, FIELD)


def test_a_new_role_secret_fits_its_password_and_the_old_length():
    def verifier(password: str, salt: bytes) -> str:
        salted = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 4096)
        stored = hashlib.sha256(hmac.digest(salted, b"Client Key", "sha256")).digest()
        server = hmac.digest(salted, b"Server Key", "sha256")
        return "SCRAM-SHA-256$4096:{}${}:{}".format(*(base64.b64encode(b).decode() for b in (salt, stored, server)))

    old = verifier("old", b"0123456789abcdef")
    new = scram("new", old)
    salt = base64.b64decode(new.split(":")[1].split("$")[0])
    assert new == verifier("new", salt) and len(new) == len(old) and salt != b"0123456789abcdef"
