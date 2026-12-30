"""SB-07 (SAFE-0 Batch 2): untrusted definitions cannot widen authority.

Anchors verified before fixing, each test names the hole it closes:

* per-agent MCP tools/call executed with NO policy evaluation —
  approval_policy (default/always_ask/read_only/automatic) and the
  never-Always floor were all bypassed by an external MCP client;
* the artifact MCP consent record (KV ``mcp:bindings``) could be
  written through the generic artifact-KV surface — self-binding;
* MCP enable approval hashed only the command string: env values,
  local code content and unpinned npx/uvx downloads were outside
  the approval, and the subprocess inherited Sangam's whole env;
* imported OpenAPI servers/operations started enabled, with no
  preview and no host confirmation (a spec fetched from A could
  declare base host B and receive the auth secret), and dynamic
  tool tiers were invisible to the chat policy gate;
* skill import/install accepted a client-echoed preview, installed
  extra unpreviewed files, and built the destination from an
  unvalidated frontmatter id (path traversal), symlinks included.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# ---------------------------------------------------------- preview tokens
def test_preview_token_binds_user_kind_digest_and_burns():
    from backend.preview_tokens import (
        digest_of,
        mint_preview_token,
        redeem_preview_token,
    )

    digest = digest_of({"a": 1})
    token = mint_preview_token(kind="skill-import", user_id="u1",
                               digest=digest)
    assert not redeem_preview_token(token, kind="skill-import",
                                    user_id="u2", digest=digest)
    assert not redeem_preview_token(token, kind="openapi-import",
                                    user_id="u1", digest=digest)
    assert not redeem_preview_token(token, kind="skill-import",
                                    user_id="u1", digest=digest_of({"a": 2}))
    assert redeem_preview_token(token, kind="skill-import",
                                user_id="u1", digest=digest)
    # Single-use: replay is refused.
    assert not redeem_preview_token(token, kind="skill-import",
                                    user_id="u1", digest=digest)
    assert not redeem_preview_token("forged.token", kind="skill-import",
                                    user_id="u1", digest=digest)
    assert not redeem_preview_token(None, kind="skill-import",
                                    user_id="u1", digest=digest)


def test_paired_device_cannot_import_install_or_enable():
    from backend.effect_kernel import paired_device_allows

    for method, path in [
            ("POST", "/api/skills/install"),
            ("POST", "/api/skills/install/dry-run"),
            ("POST", "/api/skills/import/preview"),
            ("POST", "/api/skills/import/install"),
            ("POST", "/api/skills/foo/update"),
            ("POST", "/api/mcp-servers"),
            ("POST", "/api/mcp-servers/x/enable"),
            ("POST", "/api/tools/openapi/preview"),
            ("POST", "/api/tools/openapi/servers"),
            ("PATCH", "/api/tools/openapi/servers/x"),
            ("POST", "/api/artifacts/a1/mcp/bindings")]:
        assert not paired_device_allows(method, path), (method, path)
    # Ordinary paired use stays allowed.
    assert paired_device_allows("GET", "/api/skills")
    assert paired_device_allows("POST", "/api/chats")


# ------------------------------------------------- dynamic tool chat gate
@pytest.fixture()
def dynamic_tools():
    from backend.tools.registry import registry
    from backend.tools.schemas import ToolDefinition

    defs = [
        ToolDefinition(name="api_sb07_getthing", description="read",
                       parameters={}, safety_level="safe", read_only=True),
        ToolDefinition(name="api_sb07_makething", description="write",
                       parameters={}, safety_level="caution",
                       read_only=False),
        ToolDefinition(name="api_sb07_cleanup", description="delete-ish",
                       parameters={}, safety_level="destructive",
                       read_only=False, requires_confirmation=True),
        ToolDefinition(name="mcp_sb07_wipe", description="wipe",
                       parameters={}, safety_level="destructive",
                       read_only=False, requires_confirmation=True),
    ]
    for d in defs:
        registry.register(d)
    yield
    for d in defs:
        registry.unregister(d.name)


def test_dynamic_tool_tiers_gate_every_policy(dynamic_tools):
    from backend.permission_policy import DEFAULT_POLICY

    ev = DEFAULT_POLICY.evaluate
    # Safe read-only imported op: owner enabled it; default allows,
    # always_ask still asks.
    assert ev("api_sb07_getthing", {}).decision == "allow"
    assert ev("api_sb07_getthing", {},
              approval_policy="always_ask").decision == "ask"
    # Caution (write) and destructive dynamic tools ask per call —
    # automatic and stored allow_always cannot cover them.
    for name in ("api_sb07_makething", "api_sb07_cleanup", "mcp_sb07_wipe"):
        assert ev(name, {}).decision == "ask", name
        assert ev(name, {}, approval_policy="automatic").decision == "ask", name
        assert ev(name, {}, stored_choice="allow_always").decision == "ask", name
        assert ev(name, {}, stored_choice="deny_always").decision == "deny", name
    # Unregistered dynamic name fails closed.
    assert ev("api_sb07_ghost", {},
              approval_policy="automatic").decision == "ask"


# ------------------------------------------------------ per-agent MCP gate
def _agent(policy, tools):
    return SimpleNamespace(name="Gate Agent", approval_policy=policy,
                           tool_names=json.dumps(tools), model_id=None,
                           mcp_enabled=True, id="agent1")


def test_agent_mcp_policy_gate_ask_deny_readonly():
    from backend.agent_mcp import execute_mcp_tool

    async def run():
        # Default policy: execute_code is ask-tier; no approval in
        # time -> nothing executes.
        out = await execute_mcp_tool(
            None, _agent("default", ["execute_code"]), "u1",
            "execute_code", {"code": "print(1)", "language": "python"},
            approval_timeout=0.05)
        assert not out["ok"] and "not approved in time" in out["error"]
        # Read-only agent: non-read-only tool refused outright.
        out = await execute_mcp_tool(
            None, _agent("read_only", ["execute_code"]), "u1",
            "execute_code", {"code": "print(1)", "language": "python"},
            approval_timeout=0.05)
        assert not out["ok"] and "read-only" in out["error"]
        # Automatic does not cover a destructive/floor tool per call.
        out = await execute_mcp_tool(
            None, _agent("automatic", ["delete_note"]), "u1",
            "delete_note", {"note_id": "n1"}, approval_timeout=0.05)
        assert not out["ok"] and "not approved in time" in out["error"]
        # Automatic allows a non-destructive ask-tier tool.
        out = await execute_mcp_tool(
            None, _agent("automatic", ["execute_code"]), "u1",
            "execute_code", {"code": "print(6 * 7)", "language": "python"})
        assert out["ok"], out
        assert out["result"]["stdout"] == "42\n"

    asyncio.run(run())


def test_agent_mcp_approval_then_executes():
    from backend.agent_mcp import execute_mcp_tool
    from backend.code_agent import _approval_gates, resolve_approval

    async def run():
        task = asyncio.create_task(execute_mcp_tool(
            None, _agent("always_ask", ["execute_code"]), "u1",
            "execute_code", {"code": "print(2 + 3)", "language": "python"},
            approval_timeout=10))
        for _ in range(200):
            if _approval_gates:
                break
            await asyncio.sleep(0.01)
        assert _approval_gates, "approval gate never appeared"
        approval_id = next(iter(_approval_gates))
        # Another account cannot approve it.
        assert not resolve_approval(approval_id, True, owner_id="other")
        assert resolve_approval(approval_id, True, owner_id="u1")
        out = await task
        assert out["ok"] and out["result"]["stdout"] == "5\n"

    asyncio.run(run())


# ------------------------------------------------------------ consent KV
def test_reserved_consent_key_refused_by_generic_kv():
    from backend.artifact_kv import (
        KVValidationError,
        is_reserved_key,
        validate_key,
    )

    assert is_reserved_key("mcp:bindings")
    assert is_reserved_key("MCP:anything")
    for key in ("mcp:bindings", "mcp:other"):
        with pytest.raises(KVValidationError):
            validate_key(key)
    assert validate_key("notes:today") == "notes:today"


# ------------------------------------------------------- MCP enable covers
def test_mcp_download_pinning_required():
    from backend.mcp_catalogue import CATALOGUE, validate_command

    for bad in (["npx", "-y", "some-server"],
                ["npx", "-y", "some-server@latest"],
                ["npx", "-y", "@scope/server"],
                ["uvx", "some-server"],
                ["uvx", "some-server>=1.0"]):
        with pytest.raises(ValueError, match="Pin the exact version"):
            validate_command(bad)
    for good in (["npx", "-y", "some-server@1.2.3"],
                 ["npx", "-y", "@scope/server@2025.4.8"],
                 ["uvx", "some-server==2026.12.18"],
                 ["uvx", "some-server@2026.12.18"],
                 ["python", "server.py"]):
        assert validate_command(good)
    # Every catalogue command is pinned.
    for entry in CATALOGUE:
        command = [p.replace("{folder}", "/tmp/x")
                   for p in entry["command"]]
        assert validate_command(command), entry["id"]


def test_mcp_approval_target_covers_env_code_and_download(tmp_path):
    from backend.mcp_catalogue import approval_target, set_env
    from backend.mcp_catalogue_models import McpServerRow

    script = tmp_path / "server.py"
    script.write_text("print('v1')\n", encoding="utf-8")
    row = McpServerRow(
        id="mcp-1", user_id="u1", name="local", catalogue_id="",
        transport="stdio",
        command_json=json.dumps(["python", str(script)]), url="",
        enabled=False)
    set_env(row, {"MY_API_KEY": "value-one"})
    target1 = approval_target(row)
    assert "env: MY_API_KEY" in target1
    assert "value-one" not in target1  # fingerprint, never the value
    assert "code:" in target1 and "sha256:" in target1
    # Env value change changes the approval.
    set_env(row, {"MY_API_KEY": "value-two"})
    assert approval_target(row) != target1
    # Code content change changes the approval.
    set_env(row, {"MY_API_KEY": "value-one"})
    script.write_text("print('v2')\n", encoding="utf-8")
    assert approval_target(row) != target1
    # Download spec + pin state are in the target.
    row.command_json = json.dumps(["npx", "-y", "srv@1.2.3"])
    set_env(row, {})
    assert "download: srv@1.2.3 (pinned)" in approval_target(row)
    row.command_json = json.dumps(["npx", "-y", "srv"])
    assert "UNPINNED" in approval_target(row)


def test_mcp_subprocess_env_scrubbed():
    from backend.mcp.client import scrubbed_subprocess_env

    env = scrubbed_subprocess_env(
        {"MY_API_KEY": "configured"},
        base={"PATH": "/usr/bin", "HOME": "/home/u",
              "MASTER_KEY": "nope", "OPENAI_API_KEY": "nope",
              "SANGAM_SECRET": "nope"})
    assert env == {"PATH": "/usr/bin", "HOME": "/home/u",
                   "MY_API_KEY": "configured"}


def test_mcp_destructive_hint_raises_tier_never_lowers():
    from backend.mcp.bridge import mcp_tool_to_definition
    from backend.mcp.client import MCPTool

    async def handler(**kw):  # pragma: no cover - never called
        return None

    client = SimpleNamespace(call_tool=handler)
    plain = mcp_tool_to_definition(
        "srv", MCPTool(name="read_thing"), client)
    assert plain.safety_level == "caution" and not plain.read_only
    destructive = mcp_tool_to_definition(
        "srv", MCPTool(name="wipe", destructive_hint=True), client)
    assert destructive.safety_level == "destructive"
    assert destructive.requires_confirmation


# ------------------------------------------------------------------ OpenAPI
def test_openapi_parse_default_off_and_effect_tiers():
    from backend.openapi_tools import parse_spec

    parsed = parse_spec({
        "openapi": "3.0.0", "info": {"title": "T", "version": "1"},
        "servers": [{"url": "https://api.example.com"}],
        "paths": {
            "/things": {"get": {"operationId": "listThings",
                                "responses": {}}},
            "/things/{id}/delete": {"get": {"operationId": "deleteThing",
                                            "responses": {}}},
            "/mail": {"post": {"operationId": "sendMail",
                               "responses": {}}},
            "/things/{id}": {"delete": {"operationId": "removeThing",
                                        "responses": {}}},
        }})
    ops = {o["operation_id"]: o for o in parsed["operations"]}
    assert all(o["enabled"] is False for o in ops.values())
    assert ops["listthings"]["tier"] == "safe"
    assert ops["listthings"]["effect"] == "read"
    # GET that declares delete is confirm-tier, not a safe read.
    assert ops["deletething"]["tier"] == "confirm"
    assert ops["sendmail"]["tier"] == "confirm"
    assert ops["removething"]["effect"] == "destructive"


# ------------------------------------------------------------------- skills
def _skill_dir(tmp_path, name="good-skill", skill_id=None, extra=None):
    src = tmp_path / name
    src.mkdir(parents=True)
    (src / "SKILL.md").write_text(
        f"---\nid: {skill_id or name}\nname: Good Skill\n"
        "description: Does a thing.\n---\nBody.\n", encoding="utf-8")
    for rel, text in (extra or {}).items():
        target = src / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return src


def test_skill_id_traversal_refused(tmp_path):
    from backend.skills.verify import dry_run_install, validate_skill_id

    for bad in ("../../evil", "..", "a/b", "a\\b", "UPPER", "-x",
                "x" * 65, "", None, 42):
        with pytest.raises(ValueError):
            validate_skill_id(bad)
    src = _skill_dir(tmp_path, skill_id="../../evil")
    with pytest.raises(ValueError):
        dry_run_install(src)


def test_skill_symlink_bundle_refused(tmp_path):
    from backend.skills.verify import dry_run_install

    src = _skill_dir(tmp_path)
    secret = tmp_path / "secret.txt"
    secret.write_text("secret", encoding="utf-8")
    (src / "leak.txt").symlink_to(secret)
    with pytest.raises(ValueError, match="symlink"):
        dry_run_install(src)


def test_skill_exact_set_install(tmp_path, monkeypatch):
    from backend.skills import verify

    monkeypatch.setattr(verify, "USER_SKILLS_ROOT", tmp_path / "skills")
    monkeypatch.setattr(verify, "LOCK_FILE",
                        tmp_path / "skills" / "skills-lock.json")
    src = _skill_dir(tmp_path, extra={"notes.md": "hi"})
    preview = verify.dry_run_install(src)
    # Extra unpreviewed file: exact-set refuses.
    (src / "sneaky.py").write_text("print('x')", encoding="utf-8")
    with pytest.raises(ValueError, match="changed since preview"):
        verify.install_skill(src, expected_files=preview["files"])
    (src / "sneaky.py").unlink()
    result = verify.install_skill(src, expected_files=preview["files"])
    assert result["name"] == "good-skill"
    assert (tmp_path / "skills" / "good-skill" / "SKILL.md").exists()


def test_curated_import_exact_set_and_traversal(tmp_path, monkeypatch):
    from backend.skills import verify
    from backend.skills.importer import install_curated, preview_curated_import

    monkeypatch.setattr(verify, "USER_SKILLS_ROOT", tmp_path / "skills")
    monkeypatch.setattr(verify, "LOCK_FILE",
                        tmp_path / "skills" / "skills-lock.json")
    files = {"SKILL.md": b"---\nid: imp-skill\nname: Imp\n"
                         b"description: Imported.\n---\nBody.\n"}

    def fetcher(owner, repo, skill, ref):
        return {"commit": "abc123def456", "files": dict(files)}

    preview = preview_curated_import("o", "r", "imp-skill",
                                     fetcher=fetcher)
    assert preview["destination"] == "config/skills/imp-skill"

    def drifted(owner, repo, skill, ref):
        return {"commit": "abc123def456",
                "files": {**files, "extra.py": b"print('x')"}}

    with pytest.raises(ValueError, match="file set changed"):
        install_curated(preview, fetcher=drifted)
    result = install_curated(preview, fetcher=fetcher)
    assert result["name"] == "imp-skill"

    def traversing(owner, repo, skill, ref):
        return {"commit": "abc123def456",
                "files": {**files, "../evil.py": b"x"}}

    with pytest.raises(ValueError, match="not allowed"):
        preview_curated_import("o", "r", "imp-skill",
                               fetcher=traversing)


def test_curated_import_preview_names_real_destination():
    from backend.skills.importer import preview_curated_import

    def fetcher(owner, repo, skill, ref):
        return {"commit": "abc123def456", "files": {
            "SKILL.md": b"---\nid: other-skill\nname: Other\n"
                        b"description: Other.\n---\nBody.\n"}}

    preview = preview_curated_import("o", "r", "imp-skill",
                                     fetcher=fetcher)
    assert preview["dest_name"] == "other-skill"
    assert preview["destination"] == "config/skills/other-skill"

    def traversing_id(owner, repo, skill, ref):
        return {"commit": "abc123def456", "files": {
            "SKILL.md": b"---\nid: ../../evil\nname: Evil\n"
                        b"description: Evil.\n---\nBody.\n"}}

    with pytest.raises(ValueError):
        preview_curated_import("o", "r", "imp-skill",
                               fetcher=traversing_id)


def test_require_session_refuses_pat_and_paired():
    from backend.preview_tokens import require_session
    from fastapi import HTTPException

    for kind in ("pat", "paired_device", None):
        request = SimpleNamespace(state=SimpleNamespace(auth_kind=kind))
        with pytest.raises(HTTPException) as exc:
            require_session(request)
        assert exc.value.status_code == 403
    require_session(SimpleNamespace(
        state=SimpleNamespace(auth_kind="session")))
