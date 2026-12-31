"""How emails, phones and cards look. Postgres is given the same forms, so they keep to what both understand."""

from __future__ import annotations

import re

EMAIL = r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"
# With a plus or brackets, or in groups: a bare row of digits is more often a number of something else. Those without a
# plus may not follow a colon, as times and addresses do.
PHONE = (
    r"((^|[^0-9A-Za-z.])\+[1-9][0-9 ().-]{6,16}[0-9]"
    r"|(^|[^0-9A-Za-z.:-])(\([0-9]{2,4}\) ?[0-9]{3,4}[ -][0-9]{3,4}|0[0-9]{2,4}[ -][0-9]{3,4}[ -][0-9]{3,4}))($|[^0-9A-Za-z:-])"
)
CARD = r"(^|[^0-9])([2-6][0-9]{3}([ -]?[0-9]{4}){2}[ -]?[0-9]{1,7})($|[^0-9])"

FORMS = {"email": re.compile(EMAIL), "phone": re.compile(PHONE), "card": re.compile(CARD)}


def strangers(text: str, known: set[str]) -> dict[str, set[str]]:
    """The emails and phones in TEXT that are none of KNOWN, which are in small letters. By kind."""
    out: dict[str, set[str]] = {}
    for kind in ("email", "phone"):
        for match in FORMS[kind].finditer(text):
            # The form of a phone takes in the character before and the one after.
            value = match[0] if kind == "email" else re.findall(r"[+(0-9][0-9 ().-]+[0-9]", match[0])[0]
            # A listed one behind other text, as in user-ada@..., is replaced where it is.
            if not any(value[n:].lower() in known for n in range(len(value))):
                out.setdefault(kind, set()).add(value)
    return out


def quoted(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'
