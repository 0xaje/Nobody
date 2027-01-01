"""Signing in with the organisation's own accounts (OpenID Connect, code flow with PKCE). It says who somebody is, by the address
that the provider has verified. What that person may do is decided here, by `nobody person add --email`."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .errors import Refused
from .people import People, Person, alone

HOURS = 8
WAIT = 600


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_: object) -> None:
        return None


def _near(url: str) -> bool:
    to = urllib.parse.urlsplit(url)
    return bool(to.hostname) and (to.scheme == "https" or (to.scheme == "http" and to.hostname in ("127.0.0.1", "localhost", "::1")))


def ask(url: str, form: dict[str, str] | None = None) -> dict:
    if not _near(url):
        raise Refused("the sign-in service has an address that is not https")
    data = urllib.parse.urlencode(form).encode() if form else None
    try:
        with urllib.request.build_opener(_Stay).open(urllib.request.Request(url, data, {"Accept": "application/json", "User-Agent": "Nobody"}), timeout=10) as got:
            told = json.loads(got.read(1 << 20))
    except urllib.error.HTTPError as why:
        why.close()
        raise Refused(f"the sign-in service answered {why.code}") from None
    except (OSError, ValueError):
        raise Refused("the sign-in service cannot be reached") from None
    if not isinstance(told, dict):
        raise Refused("the sign-in service answered something else")
    return told


class SignOn:
    def __init__(self, home: Path) -> None:
        self.path, self.sessions = home / "sso.json", home / "sessions.json"
        self.people = People(home / "people.json")
        self.open: dict[str, tuple[str, str, str, float]] = {}
        """Sign-ins under way, by state: the nonce, the PKCE verifier, where it comes back to, and until when."""

    @property
    def set(self) -> dict | None:
        return json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else None

    def _write(self, path: Path, what: object) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        new = path.with_suffix(".new")
        with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as file:
            json.dump(what, file)
        new.replace(path)

    def begin_with(self, issuer: str, client: str, secret: str) -> dict:
        issuer = issuer.rstrip("/")
        told = ask(issuer + "/.well-known/openid-configuration")
        if str(told.get("issuer", "")).rstrip("/") != issuer or not all(_near(str(told.get(k, ""))) for k in ("authorization_endpoint", "token_endpoint")):
            raise Refused("that is not the configuration of this issuer")
        self._write(self.path, {"issuer": told["issuer"], "client": client, "secret": secret, "authorize": told["authorization_endpoint"], "token": told["token_endpoint"]})
        return {"issuer": told["issuer"], "client": client}

    def start(self, back: str) -> str:
        """Where the browser goes."""
        how = self.set
        if not how:
            raise Refused("single sign-on is not set up here")
        now = time.time()
        self.open = {k: v for k, v in self.open.items() if v[3] > now}
        if len(self.open) > 1000:
            raise Refused("too many sign-ins are under way")
        state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
        self.open[state] = (nonce, verifier, back, now + WAIT)
        proof = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        wants = {"response_type": "code", "client_id": how["client"], "redirect_uri": back, "scope": "openid email", "state": state, "nonce": nonce, "code_challenge": proof, "code_challenge_method": "S256"}
        return how["authorize"] + ("&" if "?" in how["authorize"] else "?") + urllib.parse.urlencode(wants)

    def finish(self, state: str, code: str) -> tuple[Person, str]:
        """The person and a token for the browser, which ends after some hours."""
        how, begun = self.set, self.open.pop(state, None)
        if not how or not begun or begun[3] < time.time() or not code:
            raise Refused("this sign-in was not begun here, or took too long: begin again")
        nonce, verifier, back, _ = begun
        told = ask(how["token"], {"grant_type": "authorization_code", "code": code, "redirect_uri": back, "client_id": how["client"], "client_secret": how["secret"], "code_verifier": verifier})
        try:
            middle = str(told["id_token"]).split(".")[1]
            claims = json.loads(base64.urlsafe_b64decode(middle + "=" * (-len(middle) % 4)))
            meant = claims["aud"] if isinstance(claims["aud"], list) else [claims["aud"]]
            # It came straight from the token endpoint over TLS, which the standard (OpenID Connect Core, 3.1.3.7) takes in
            # place of its signature.
            good = claims["iss"] == how["issuer"] and how["client"] in meant and (len(meant) == 1 or claims.get("azp") == how["client"])
            good = good and claims["exp"] > time.time() and secrets.compare_digest(str(claims.get("nonce", "")), nonce)
        except (KeyError, IndexError, ValueError, TypeError):
            raise Refused("the sign-in service sent no right answer") from None
        if not good:
            raise Refused("the sign-in service's answer is for somebody else, or too old")
        email = str(claims.get("email", "")).lower()
        if claims.get("email_verified") is not True or not email:
            raise Refused("the sign-in service has not verified your address")
        person = next((p for p in self.people.all() if p.email == email and (p.until is None or p.until > time.time())), None)
        if not person:
            raise Refused("nobody here has this address: ask an administrator to add you")
        token = secrets.token_urlsafe(32)
        with alone(self.sessions):
            kept = [s for s in self._all() if s["until"] > time.time()]
            self._write(self.sessions, [*kept, {"digest": hashlib.sha256(token.encode()).hexdigest(), "person": person.name, "until": int(time.time()) + HOURS * 3600}])
        return person, token

    def _all(self) -> list[dict]:
        return json.loads(self.sessions.read_text(encoding="utf-8")) if self.sessions.exists() else []

    def who(self, token: str) -> Person | None:
        """As the person is now: who was removed or changed since is that at once."""
        digest = hashlib.sha256(token.encode()).hexdigest()
        one = next((s for s in self._all() if secrets.compare_digest(s["digest"], digest) and s["until"] > time.time()), None)
        return next((p for p in self.people.all() if one and p.name == one["person"] and p.email and (p.until is None or p.until > time.time())), None)

    def end(self, token: str) -> None:
        digest = hashlib.sha256(token.encode()).hexdigest()
        with alone(self.sessions):
            self._write(self.sessions, [s for s in self._all() if s["digest"] != digest])
