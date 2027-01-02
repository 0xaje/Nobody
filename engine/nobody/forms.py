"""How emails, phones, cards and other personal data look. Postgres is given the same forms, so they keep to what both understand."""

from __future__ import annotations

import re

from .names import NAMES

EMAIL = r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"
# With a plus or brackets, or in groups: a bare row of digits is more often a number of something else. Those without a
# plus may not follow a colon, as times and addresses do.
PHONE = (
    r"((^|[^0-9A-Za-z.])\+[1-9][0-9 ().-]{6,16}[0-9]"
    r"|(^|[^0-9A-Za-z.:-])(\([0-9]{2,4}\) ?[0-9]{3,4}[ -][0-9]{3,4}|0[0-9]{2,4}[ -][0-9]{3,4}[ -][0-9]{3,4}))($|[^0-9A-Za-z:-])"
)
CARD = r"(^|[^0-9])([2-6][0-9]{3}([ -]?[0-9]{4}){2}[ -]?[0-9]{1,7})($|[^0-9])"
IBAN = r"(^|[^0-9A-Za-z])([A-Z]{2}[0-9]{2}( ?[0-9A-Z]{4}){2,7}( ?[0-9A-Z]{1,3})?)($|[^0-9A-Za-z])"
SSN = r"(^|[^0-9-])[0-8][0-9]{2}-[0-9]{2}-[0-9]{4}($|[^0-9-])"
# A number and a street, in the order of English, German and Dutch, French, or Spanish and Italian.
_WORD = r"[A-Z][A-Za-z'.-]+"
ADDRESS = (
    rf"(^|[^0-9A-Za-z])([0-9]{{1,5}}[A-Za-z]?,? ({_WORD} ){{1,3}}(Street|St|Road|Rd|Avenue|Ave|Lane|Ln|Drive|Dr|Close|Crescent|Cres|Boulevard|Blvd|Way|Court|Ct|Place|Pl|Square|Sq|Terrace)($|[^A-Za-z])"
    rf"|({_WORD} ?){{1,3}}([Ss]tra(ss|ß)e|[Ss]tr\.|[Ww]eg|[Pp]latz|[Aa]llee|straat|laan|plein|gracht) ?[0-9]{{1,4}}"
    r"|[0-9]{1,4}( bis| ter)?,? ([Rr]ue|[Aa]venue|[Bb]oulevard|[Pp]lace|[Cc]hemin|[Ii]mpasse) "
    r"|(Calle|Avenida|Plaza|Paseo|Via|Viale|Piazza|Corso|Rua) [^0-9]{2,40}[0-9]{1,4})"
)
_GIVEN = "|".join(sorted({name for there in NAMES.values() for names in there.values() for name in names}))
PERSON = rf"^(((Mr|Mrs|Ms|Dr)\.? )?({_GIVEN})( ({_WORD}|[a-z]{{2,3}}|[A-Z])){{1,3}}|{_WORD}, ({_GIVEN})( {_WORD}| [A-Z]\.?)?)$"
"""A whole value that begins with a given name we know. One alone says little: see detect."""

FORMS = {"email": re.compile(EMAIL), "phone": re.compile(PHONE), "card": re.compile(CARD), "iban": re.compile(IBAN), "ssn": re.compile(SSN), "address": re.compile(ADDRESS), "person": re.compile(PERSON)}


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
