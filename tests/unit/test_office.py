"""Projects, invitations, single sign-on, records and backups."""

import base64
import http.server
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

from nobody import desk, environments, incidents, office, people, policies, serve, sso
from nobody.errors import Refused

COMMAND = None
MINE, THEIRS = "job-aaaaaaaaaa", "job-bbbbbbbbbb"


@pytest.fixture
def service(tmp_path, monkeypatch):
    import sys

    monkeypatch.setenv("PYTHONPATH", str(Path("engine").resolve()))
    monkeypatch.setenv("NOBODY_HOME", str(home := tmp_path / "home"))
    (jobs := tmp_path / "jobs").mkdir()
    for job, source in ((MINE, "shop-prod"), (THEIRS, "bank")):
        (jobs / f"{job}.json").write_text(json.dumps({"job": job, "what": "make", "source": source, "began": "2020", "result": "refused", "why": "x", "released": False, "stages": []}))
    for name, source, project in (("shop", "shop-prod", "web"), ("bank", "bank", "money")):
        environments.records(home).add({"name": name, "source": source, "project": project, "policy": None, "stage": "production", "owner": None, "notes": "", "seen": [], "health": None})
        incidents.records(home).add({"name": f"in-{name}", "source": source, "policy": None, "title": "", "state": "open"})
    made = serve.Service(jobs=jobs, policies=Path("examples/shop").resolve(), key=tmp_path / "k", programs=tmp_path, home=home, command=[sys.executable, "-m", "nobody", "--json", "--jobs", str(jobs)])
    server = serve.serve(made, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    made.port = server.server_address[1]
    yield made
    server.shutdown()


class Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


def ask(service, method, path, body=None, token=None, **headers):
    data = json.dumps(body).encode() if body is not None else None
    given = {"Authorization": f"Bearer {token}"} if token else {}
    request = urllib.request.Request(f"http://127.0.0.1:{service.port}{path}", data, given | {k.replace("_", "-"): v for k, v in headers.items()}, method=method)
    try:
        with urllib.request.build_opener(Stay).open(request, timeout=20) as got:
            return got.status, got.read(), got.headers
    except urllib.error.HTTPError as why:
        return why.code, why.read(), why.headers


def told(answer):
    return answer[0], json.loads(answer[1])


def test_who_has_one_project_sees_nothing_of_another(service):
    web = service.people.add("ada", "operator", projects=["web"])
    for path, key, name in (("jobs", "jobs", "job"), ("environments", "environments", "name"), ("incidents", "incidents", "name"), ("policies", "policies", "name")):
        code, said = told(ask(service, "GET", f"/v1/{path}", token=web))
        assert code == 200 and len(said[key]) >= 1, path
        assert not any("bank" in str(one.values()) or one[name] == THEIRS for one in said[key])
        assert len(json.loads(ask(service, "GET", f"/v1/{path}", token=service.all)[1])[key]) >= len(said[key])
    assert ask(service, "GET", f"/v1/jobs/{MINE}", token=web)[0] == 200
    for method, path, body in (
        ("GET", f"/v1/jobs/{THEIRS}", None),
        ("DELETE", f"/v1/jobs/{THEIRS}", None),
        ("GET", f"/v1/jobs/{MINE}/compare/{THEIRS}", None),
        ("GET", "/v1/environments/bank", None),
        ("POST", "/v1/environments/bank/look", {}),
        ("DELETE", "/v1/environments/bank", None),
        ("GET", "/v1/incidents/in-bank", None),
        ("POST", "/v1/incidents/in-bank/note", {"text": "x"}),
        ("POST", "/v1/captures", {"name": "c", "source": "bank"}),
        ("POST", "/v1/incidents", {"name": "c", "title": "x", "source": "bank"}),
    ):
        assert ask(service, method, path, body, token=web)[0] == 404, path
    for path, body in (("environments", {"name": "x", "source": "bank"}), ("environments", {"name": "x", "project": "money"}), ("schedules", {"name": "x", "what": "expire", "when": "1h"})):
        assert ask(service, "POST", f"/v1/{path}", body, token=web)[0] == 403
    # A machine cannot be taken into one's project by a change either.
    assert ask(service, "PUT", "/v1/environments/shop", {"project": "money"}, token=web)[0] == 403
    assert environments.records(service.home).get("bank")["project"] == "money"
    looks = service.people.add("aud", "auditor", projects=["web"])
    assert [ask(service, "GET", f"/v1/{p}", token=looks)[0] for p in ("audit", "people", "records")] == [403] * 3
    with pytest.raises(Refused, match="every project"):
        service.people.add("adm", "admin", projects=["web"])


def test_a_machine_cannot_be_claimed_through_an_environment_of_its_own(service):
    """Otherwise who has one project could read another's copies by adding its machine to their own."""
    web = service.people.add("ada", "operator", projects=["web"])
    assert ask(service, "POST", "/v1/environments", {"name": "mine", "source": "bank", "project": "web"}, token=web)[0] == 403
    assert ask(service, "PUT", "/v1/environments/shop", {"source": "bank"}, token=web)[0] == 403
    assert ask(service, "GET", f"/v1/jobs/{THEIRS}", token=web)[0] == 404


def test_an_invitation_is_used_once(service):
    code, said = told(ask(service, "POST", "/v1/people", {"name": "bob", "role": "developer", "projects": ["web"]}, token=service.all))
    assert code == 201 and "token" not in said
    assert ask(service, "GET", "/v1/me", token=said["code"])[0] == 401
    code, joined = told(ask(service, "POST", "/v1/join", {"code": said["code"]}))
    assert code == 200 and told(ask(service, "GET", "/v1/me", token=joined["token"]))[1]["projects"] == ["web"]
    assert ask(service, "POST", "/v1/join", {"code": said["code"]})[0] == 403
    assert ask(service, "POST", "/v1/people", {"name": "eve", "role": "admin"}, token=joined["token"])[0] == 403
    assert ask(service, "PUT", "/v1/people/bob", {"role": "reviewer", "projects": ["money"]}, token=service.all)[0] == 200
    me = told(ask(service, "GET", "/v1/me", token=joined["token"]))[1]
    assert (me["role"], me["projects"]) == ("reviewer", ["money"])
    assert ask(service, "DELETE", "/v1/people/bob", token=service.all)[0] == 200
    assert ask(service, "GET", "/v1/me", token=joined["token"])[0] == 401
    assert said["code"] not in service.audit.path.read_text() and joined["token"] not in service.people.path.read_text()


@pytest.fixture
def provider():
    """A sign-in service, which says of whoever comes what `claims` has."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            at = self.server.at
            self.say({"issuer": at, "authorization_endpoint": f"{at}/authorize", "token_endpoint": f"{at}/token"})

        def do_POST(self):
            form = {k: v[0] for k, v in urllib.parse.parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()).items()}
            self.server.forms.append(form)
            claims = {"iss": self.server.at, "aud": "nobody", "exp": time.time() + 60, "nonce": self.server.nonce, "email": "Ada@shop.test", "email_verified": True} | self.server.claims
            middle = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
            self.say({"id_token": f"e30.{middle}.x"})

        def say(self, what):
            body = json.dumps(what).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.at, server.claims, server.forms, server.nonce = f"http://127.0.0.1:{server.server_address[1]}", {}, [], ""
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()


def begin(service, provider):
    code, _, headers = ask(service, "GET", "/sign-in")
    asked = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(headers["Location"]).query).items()}
    assert code == 302 and asked["code_challenge_method"] == "S256" and asked["redirect_uri"].endswith("/callback")
    provider.nonce = asked["nonce"]
    return asked


def test_signing_in_with_the_organisations_accounts(service, provider):
    assert told(ask(service, "GET", "/v1/door")) == (200, {"sso": False}) and ask(service, "GET", "/sign-in")[0] == 403
    service.door.begin_with(provider.at, "nobody", "x")
    service.people.add("ada", "operator", email="ada@shop.test")
    asked = begin(service, provider)
    code, _, headers = ask(service, "GET", f"/callback?state={asked['state']}&code=c")
    assert code == 200 and "HttpOnly" in headers["Set-Cookie"] and "SameSite=Strict" in headers["Set-Cookie"]
    import hashlib

    challenge = base64.urlsafe_b64encode(hashlib.sha256(provider.forms[0]["code_verifier"].encode()).digest()).rstrip(b"=").decode()
    assert challenge == asked["code_challenge"]
    cookie = headers["Set-Cookie"].partition(";")[0]
    assert told(ask(service, "GET", "/v1/me", Cookie=cookie))[1]["name"] == "ada"
    # Another site's form has the cookie at most, and never the header.
    assert ask(service, "DELETE", f"/v1/jobs/{MINE}", Cookie=cookie)[0] == 401
    assert ask(service, "DELETE", f"/v1/jobs/{MINE}", Cookie=cookie, X_Nobody="1")[0] == 409
    assert ask(service, "GET", f"/callback?state={asked['state']}&code=c")[0] == 403
    assert ask(service, "POST", "/sign-out", {}, Cookie=cookie, X_Nobody="1")[0] == 200
    assert ask(service, "GET", "/v1/me", Cookie=cookie)[0] == 401


@pytest.mark.parametrize(
    "claims",
    [{"email_verified": False}, {"email_verified": "true"}, {"email": "eve@shop.test"}, {"aud": "other"}, {"aud": ["nobody", "other"]}, {"iss": "https://elsewhere.test"}, {"exp": 1}, {"nonce": "old"}, {"nonce": None}],
)
def test_a_sign_in_that_is_not_right_opens_nothing(service, provider, claims):
    service.door.begin_with(provider.at, "nobody", "x")
    service.people.add("ada", "operator", email="ada@shop.test")
    asked = begin(service, provider)
    provider.claims = claims
    code, _, headers = ask(service, "GET", f"/callback?state={asked['state']}&code=c")
    assert code == 403 and not headers["Set-Cookie"] and not service.door.sessions.exists()


def test_who_is_removed_is_out_of_the_browser_too(service, provider):
    service.door.begin_with(provider.at, "nobody", "x")
    service.people.add("ada", "operator", email="ada@shop.test")
    _, token = service.door.finish(begin(service, provider)["state"], "c")
    assert service.door.who(token).name == "ada"
    service.people.remove("ada")
    assert service.door.who(token) is None
    with pytest.raises(Refused, match="not https"):
        sso.ask("http://elsewhere.test/x")


@pytest.fixture
def here(service, monkeypatch):
    monkeypatch.delenv("NOBODY_PERSON", raising=False)
    return desk.Desk(service.home, service.jobs, service.programs, service.key, service.key, True, lambda *a, **b: None)


def test_a_report_says_what_was_done_and_escapes_it(service, here, tmp_path):
    service.audit.write("<b>eve</b>", "open", MINE, "refused: the role developer may not do this")
    (service.jobs / f"{MINE}.json").write_text(json.dumps({"job": MINE, "what": "make", "source": "shop-prod", "began": "2099-01-01T00:00:00+00:00", "result": "refused", "why": "x", "released": False, "stages": []}))
    one = office.gather(here, 30, "Lagos")
    assert [j["job"] for j in one["jobs"]] == [MINE] and one["log"]["whole"]
    page = office.page([one, one | {"controller": "Berlin"}])
    assert "Lagos" in page and "Berlin" in page and "&lt;b&gt;eve" in page and "<b>eve" not in page
    assert ask(service, "GET", "/v1/records", token=service.read)[0] == 200


def test_evidence_goes_when_the_organisation_says_so(here):
    (here.jobs / f"{MINE}.json").write_text(json.dumps({"job": MINE, "what": "make", "source": "s", "released": False, "cleared": True, "result": "refused"}))
    later = time.time() + 40 * 86400
    assert office.over(here, later) == []
    policies.rule(here.home, "keep_days", "30")
    assert office.over(here) == [] and office.over(here, later) == [MINE]
    # One that is not cleared up is kept, or what it left could not be found any more.
    assert [p.stem for p in here.jobs.glob("*.json")] == [THEIRS]


def test_a_backup_comes_back_whole_and_has_no_secret_unasked(here, tmp_path):
    here.key.write_text("the key")
    count = office.backup(here, tmp_path / "b.tgz", False)
    assert (tmp_path / "b.tgz").stat().st_mode & 0o77 == 0
    new = desk.Desk(tmp_path / "new", tmp_path / "new" / "jobs", here.programs, here.key, here.key, True, lambda *a, **b: None)
    assert office.restore(new, tmp_path / "b.tgz") == count
    assert sorted(p.name for p in new.jobs.glob("*")) == sorted(p.name for p in here.jobs.glob("*"))
    assert environments.records(new.home).get("shop") == environments.records(here.home).get("shop")
    assert not list(new.home.glob("*.token"))
    with pytest.raises(Refused, match="empty place"):
        office.restore(new, tmp_path / "b.tgz")


def test_people_from_before_projects_still_come_in(tmp_path):
    (tmp_path / "people.json").write_text(json.dumps([{"name": "old", "role": "auditor", "digest": "x", "until": None}]))
    assert people.People(tmp_path / "people.json").all()[0].projects is None
