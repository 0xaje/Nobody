"""The pages say only what is true: every command on them is one, every policy can be read, and every request exists."""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from nobody import __main__ as command
from nobody import policy, serve

WEB = Path("engine/nobody/web")
TEXT = {p.name: p.read_text(encoding="utf-8") for p in WEB.glob("*.js")}
COMMANDS = sorted({re.sub(r"\$\{[^}]*\}", "x", m).partition(" < ")[0] for t in TEXT.values() for m in re.findall(r"[\"`n](nobody [a-z][^\"`\\]*)(?=[\"`\\])", t)})


@pytest.mark.parametrize("line", COMMANDS)
def test_every_command_on_the_pages_is_one(line, monkeypatch, capsys):
    words = line.split()[1:]
    monkeypatch.setattr(sys, "argv", ["nobody", *words, "--help"] if len(words) == 1 or line.startswith(("nobody proof verify FILE", "nobody report", "nobody open")) else ["nobody", *words])
    try:
        command.arguments()
    except SystemExit as end:
        assert end.code == 0, capsys.readouterr().err


def test_every_policy_on_the_pages_can_be_read(tmp_path):
    found = [m for t in TEXT.values() for m in re.findall(r"= `((?:# [^\n]*\n)?version: 1\n.*?)`;", t, re.S)]
    assert len(found) == 2
    for text in found:
        (path := tmp_path / "p.yaml").write_text(text)
        assert policy.load(path).fields


def test_every_request_of_the_pages_exists():
    asked = set()
    for text in (TEXT["pages.js"], TEXT["app.js"]):
        text = re.sub(r"\$\{p\}", "", text)
        asked |= {(("GET" if kind != "send" else ""), path) for kind, path in re.findall(r"\b(get|maybe)\([\"`](/[^\"`]+)[\"`]", text)}
        asked |= set(re.findall(r"\b(?:send|ask|save)\(\"([A-Z]+)\", [\"`](/[^\"`]+)[\"`]", text))
    assert len(asked) > 60
    for method, path in asked:
        if path in ("/sign-out", "/v1/join"):
            continue
        plain = "/v1" + re.sub(r"\$\{(?:what)\}", "pause", re.sub(r"\$\{(?!what)[^}]*\}", "job-0123456789", path))
        assert any(r.method == method and r.met(plain) is not None for r in serve.ROUTES), (method, path)


def test_nothing_is_read_as_html_and_nothing_comes_from_elsewhere():
    for name, text in TEXT.items():
        assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function", text), name
    for path in WEB.iterdir():
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"(?:src|href)=\"https?:|url\(|@import|from \"https?:", text), path


def test_a_button_keeps_the_focus_while_it_works():
    """A disabled one loses it, and who uses the keyboard begins again at the top."""
    assert not re.search(r"\bb\.disabled = true", "".join(TEXT.values()))


@pytest.mark.skipif(not shutil.which("node"), reason="node is not here")
def test_an_own_check_is_shown_as_it_ended(tmp_path):
    shutil.copy(WEB / "kit.js", tmp_path / "kit.mjs")
    told = [
        {"source": {}, "copy": {}},
        {"source": {"a.sh": {"passed": True}, "b.sh": {"passed": True}}, "copy": {"a.sh": {"passed": True}}},
        {"source": None, "copy": None},
    ]
    code = f"""globalThis.sessionStorage = globalThis.localStorage = {{ getItem: () => null }}; globalThis.location = {{ hash: "" }};
        const {{ ownChecks }} = await import("./kit.mjs"); console.log(JSON.stringify({json.dumps(told)}.map(ownChecks)));"""
    done = subprocess.run(["node", "--input-type=module", "-e", code], cwd=tmp_path, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    none, two, missing = json.loads(done.stdout)
    assert none == missing == []
    assert [(x["name"], x["good"]) for x in two] == [("a.sh", True), ("b.sh", False)]
