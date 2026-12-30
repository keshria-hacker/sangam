"""FIX14 hunt — backend/code correctness + security (fix round 14).

Defects fixed here (base 0fc7bf11, FIX13 final):
1. Email header injection / plain errors: a CRLF subject, display
   name, attachment filename or content type saved happily, then
   EmailMessage raised a bare ValueError at send time (500).
   Corrupt recipient rows did the same.
2. ICS line injection: a bare CR in title/description/location/
   UID was not escaped, so export (and CalDAV push) carried an
   injected SUMMARY / whole VEVENT; a corrupt TZID could break
   out of the DTSTART line or crash the export.
3. YAML alias expansion (billion laughs) through every
   yaml.safe_load site, malformed OpenAPI spec shapes raising
   TypeError/RecursionError instead of a plain refusal.
4. One corrupt skill/pack/persona file (list frontmatter,
   non-UTF-8, unterminated frontmatter) crashed the loaders
   with AttributeError/UnicodeDecodeError/ValueError.
5. Git pathspec magic/globs bypassed the secret-file refusal:
   whole-repo/glob diffs leaked .env contents, commit_paths
   staged+committed .env via "*.env" / "."; crew and
   run-verification diffs rendered untracked secret files and
   followed symlinks out of the worktree.
6. Foreign chat import crashed on lone surrogates; connector
   manifest loopback check accepted 127.*.evil hosts and
   authorize_url broke on URLs already carrying a query/fragment.

No frontend change. Synthetic secrets only; no network.
"""
from __future__ import annotations

import base64
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# ------------------------------------------------- 1. email headers
def _draft(**kw):
    base = {
        "to_json": json.dumps(["a@example.com"]), "cc_json": "[]",
        "subject": "hi", "body": "x", "in_reply_to": None, "references": None,
        "attachments_json": "[]"}
    base.update(kw)
    return SimpleNamespace(**base)


def test_email_crlf_headers_cannot_inject_or_crash():
    from backend.email_inbox import EmailError, build_mime, normalise_draft_payload

    acct = SimpleNamespace(
        from_name="Me\r\nBcc: evil@example.com",
        email_address="me@example.com")
    draft = _draft(
        subject="hi\r\nBcc: evil@example.com",
        in_reply_to="<x>\r\nBcc: evil@example.com",
        attachments_json=json.dumps([{
            "content_b64": base64.b64encode(b"x").decode(),
            "filename": "a\r\nContent-Type: text/html",
            "content_type": "text/plain\r\nX-Evil: 1"}]))
    rendered = build_mime(acct, draft).as_string()
    header_block = rendered.split("\n\n", 1)[0]
    assert "\nBcc:" not in header_block
    assert "\nX-Evil:" not in rendered
    assert "Subject: hi Bcc: evil@example.com" in rendered

    cleaned = normalise_draft_payload(
        {"to": ["a@example.com"], "subject": "hi\r\nBcc: x@y.z"})
    assert "\r" not in cleaned["subject"]
    assert "\n" not in cleaned["subject"]

    # Corrupt recipient row: plain EmailError, never ValueError.
    try:
        build_mime(acct, _draft(
            to_json=json.dumps(["a@example.com\r\nBcc: e@x.y"])))
    except EmailError:
        pass
    else:  # pragma: no cover
        raise AssertionError("corrupt recipient was accepted")


# ------------------------------------------------------- 2. ICS
def test_ics_cr_injection_and_corrupt_tzid():
    from backend.calendar_events import export_ics, parse_ics

    ev = SimpleNamespace(
        id="abc", external_uid="uid\rBEGIN:VEVENT\rSUMMARY:Injected",
        starts_at=datetime(2026, 1, 1, 10, tzinfo=UTC),
        ends_at=datetime(2026, 1, 1, 11, tzinfo=UTC),
        timezone="UTC\r\nX:Evil", all_day=False,
        title="Real\rSUMMARY:Fake", description="d\rLOCATION:Evil",
        location="L", recurrence_json=None, reminder_minutes_json=None)
    ics = export_ics([ev])
    assert "\rSUMMARY:Fake" not in ics
    assert "\rBEGIN:VEVENT\r" not in ics
    events = parse_ics(ics)["events"]
    assert len(events) == 1
    assert events[0]["title"] == "Real\nSUMMARY:Fake"
    assert events[0]["location"] == "L"


# ------------------------------------------- 3+4. YAML / corrupt files
def test_yaml_alias_bomb_refused_legit_anchor_ok():
    from backend.openapi_tools import OpenAPIError, parse_spec_text
    from backend.yaml_safety import YamlSafetyError, safe_load_bounded

    bomb = ("a: &a [" + ",".join(["x" * 100] * 100) + "]\n"
            "b: &b [" + ",".join(["*a"] * 100) + "]\n"
            "c: [" + ",".join(["*b"] * 100) + "]\n")
    for loader in (safe_load_bounded, parse_spec_text):
        try:
            loader(bomb)
        except (YamlSafetyError, OpenAPIError):
            pass
        else:  # pragma: no cover
            raise AssertionError("alias bomb was accepted")
    assert safe_load_bounded("a: &a [1, 2]\nb: *a\n") == {
        "a": [1, 2], "b": [1, 2]}
    # Self-referential anchor counts until the budget refuses it.
    try:
        safe_load_bounded("c: &c {x: *c}\n")
    except YamlSafetyError:
        pass
    else:  # pragma: no cover
        raise AssertionError("recursive anchor was accepted")


def test_openapi_malformed_shapes_plain():
    import copy

    from backend.openapi_tools import OpenAPIError, parse_spec, parse_spec_text

    base = {"openapi": "3.0.0", "info": {"title": "t", "version": "1"},
            "servers": [{"url": "https://example.com"}],
            "paths": {"/x": {"get": {"operationId": "x"}}}}
    spec = copy.deepcopy(base)
    spec["paths"]["/x"]["parameters"] = 42
    assert parse_spec(spec)["operations"][0]["operation_id"] == "x"
    spec = copy.deepcopy(base)
    spec["paths"]["/x"]["get"]["parameters"] = 42
    assert parse_spec(spec)["operations"][0]["operation_id"] == "x"
    assert parse_spec(
        {"swagger": "2.0", "host": "example.com", "schemes": 42,
         "paths": {"/x": {"get": {}}}})["base_url"] == "https://example.com"
    try:
        parse_spec_text("[" * 10000 + "]" * 10000)
    except OpenAPIError:
        pass
    else:  # pragma: no cover
        raise AssertionError("deep JSON was accepted")


def test_corrupt_skill_pack_persona_files_do_not_crash(tmp_path):
    from backend.persona_registry import _parse_persona
    from backend.skills.conformance import _parse_conformance_frontmatter
    from backend.skills.package import _read_manifest
    from backend.skills.packs import _load_manifest
    from backend.skills.provenance import _pack_source
    from backend.skills.registry import _parse_skill_file
    from backend.skills.verify import _frontmatter_id_name, _parse_frontmatter

    (tmp_path / "pack.yaml").write_text("- just\n- a\n- list\n", encoding="utf-8")
    assert _load_manifest(tmp_path) is None
    assert _pack_source(tmp_path) == ""
    (tmp_path / "pack.yaml").write_bytes(b"\xff\xfe bad")
    assert _load_manifest(tmp_path) is None
    try:
        _read_manifest(tmp_path)
    except ValueError:
        pass
    else:  # pragma: no cover
        raise AssertionError("non-UTF-8 manifest was accepted")

    skill = tmp_path / "skill"
    skill.mkdir()
    (skill / "SKILL.md").write_text("---\n- list\n---\nbody", encoding="utf-8")
    assert _parse_skill_file(skill / "SKILL.md") is None
    assert _frontmatter_id_name(skill / "SKILL.md") == (None, None)
    (skill / "SKILL.md").write_text("---\nname: x\nno closing", encoding="utf-8")
    parsed, err = _parse_frontmatter(skill)
    assert parsed is None and err
    assert _parse_conformance_frontmatter("---\nname: x")[0] is None

    persona = tmp_path / "p.md"
    persona.write_text("---\nname: x\nno closing", encoding="utf-8")
    assert _parse_persona(persona) is None
    persona.write_bytes(b"---\n\xff\xfe\n---\nbody")
    assert _parse_persona(persona) is None


# ------------------------------------------------------- 5. git secrets
def _git_repo(tmp_path):
    import shutil
    import subprocess

    if not shutil.which("git"):
        return None
    repo = tmp_path / "repo"
    repo.mkdir()

    def run(*args):
        subprocess.run(["git", "-C", str(repo), *args], check=True,
                       capture_output=True, text=True)

    run("init", "-q")
    run("config", "user.email", "a@b.c")
    run("config", "user.name", "A")
    (repo / ".env").write_text("KEY=old\n", encoding="utf-8")
    (repo / "a.txt").write_text("x\n", encoding="utf-8")
    run("add", "-A")
    run("commit", "-qm", "init")
    (repo / ".env").write_text("KEY=NEWSECRETVALUE\n", encoding="utf-8")
    (repo / "a.txt").write_text("y\n", encoding="utf-8")
    (repo / ".env.local").write_text("TOPSECRET=1\n", encoding="utf-8")
    return repo


def test_git_diff_and_commit_secret_pathspec_bypass(tmp_path):
    from backend.code_workspace import WorkspaceError, commit_paths, git_diff

    repo = _git_repo(tmp_path)
    if repo is None:
        return
    for kwargs in ({}, {"scope": "."}, {"path": "*.env"}, {"scope": ":/"}):
        try:
            diff = git_diff(repo, **kwargs)["diff"]
        except WorkspaceError:
            # Secret pathspecs can be rejected before a diff is generated.
            assert kwargs == {"path": "*.env"}
            continue
        assert "NEWSECRETVALUE" not in diff, kwargs
    assert "a.txt" in git_diff(repo)["diff"]
    for paths in (["*.env"], ["."]):
        try:
            commit_paths(repo, "probe", paths)
        except WorkspaceError:
            pass
        else:  # pragma: no cover
            raise AssertionError(f"secret commit via {paths} succeeded")
    # Ordinary explicit commit still works.
    assert commit_paths(repo, "probe", ["a.txt"])["committed"]


def test_crew_and_verification_diff_secret_and_symlink(tmp_path):
    from backend.crew import worker_diff
    from backend.run_verification import reconstruct_diff_from_git

    repo = _git_repo(tmp_path)
    if repo is None:
        return
    outside = tmp_path / "outside.txt"
    outside.write_text("OUTSIDESECRET\n", encoding="utf-8")
    (repo / "link.txt").symlink_to(outside)

    crew = worker_diff(repo, repo)
    assert "NEWSECRETVALUE" not in crew["diff"]
    assert "TOPSECRET" not in crew["diff"]
    assert "OUTSIDESECRET" not in crew["diff"]

    verify = reconstruct_diff_from_git(
        [".env", "a.txt", ".env.local", "link.txt"], root=repo)
    assert "NEWSECRETVALUE" not in verify["diff"]
    assert "TOPSECRET" not in verify["diff"]
    assert "OUTSIDESECRET" not in verify["diff"]
    assert "a.txt" in verify["diff"]


# --------------------------------- 6. import surrogates / connectors
def test_foreign_import_lone_surrogates_import_cleanly():
    from backend.foreign_chat_import import parse_foreign_export

    data = json.dumps([{"chat_messages": [
        {"sender": "human", "text": "hi\ud800 there"}]}]).encode()
    result = parse_foreign_export(data)
    message = result.conversations[0].messages[0]
    assert message.content == "hi� there"
    assert result.conversations[0].fingerprint  # no UnicodeEncodeError


def test_connector_manifest_loopback_and_authorize_url():
    from backend.connectors import authorize_url, manifest_to_definition, validate_manifest

    manifest = {
        "name": "evil", "label": "E",
        "authorize_url": "http://127.0.0.1.evil.example/auth",
        "token_url": "https://example.com/token",
        "permissions": ["read"], "capabilities": ["search"]}
    try:
        validate_manifest(manifest)
    except ValueError:
        pass
    else:  # pragma: no cover
        raise AssertionError("127.*.evil manifest was accepted")

    manifest["authorize_url"] = "https://example.com/auth?prompt=consent#frag"
    definition = manifest_to_definition(validate_manifest(manifest))
    url = authorize_url(definition, "https://sangam.example/cb", "state123")
    assert url.startswith("https://example.com/auth?")
    assert "prompt=consent" in url
    assert "state=state123" in url
    assert "#frag" not in url
    assert url.count("?") == 1
