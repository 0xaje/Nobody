from pathlib import Path

import pytest

from nobody import policy

TEXT = Path("examples/shop/privacy.yaml").read_text(encoding="utf-8")


def test_the_example_is_read():
    read = policy.parse(TEXT)
    assert [str(f) for f in read.fields] == ["subscribers.email", "subscribers.name", "subscribers.attribs.phone"]
    assert read.separate and read.port == 5432 and len(read.credentials) == 3


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("unread_pages: 0", "unread_pages: 1"),
        ("matches: 0", "matches: 5"),
        ("version: 1", "version: 2"),
        ("fields:", "field:"),
        ("  - subscribers.email", "  - subscribers.email; DROP TABLE x"),
        ("expires_after: 24h", "expires_after: never"),
        ("hash: sha256, ", ""),
        ("role: listmonk", "role: \"x' OR true\""),
        ("kind: postgres", "kind: oracle"),
    ],
)
def test_a_weaker_or_misspelt_rule_is_refused(old, new):
    assert old in TEXT
    with pytest.raises(policy.BadPolicy):
        policy.parse(TEXT.replace(old, new))
