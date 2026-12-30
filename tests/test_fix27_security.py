"""FIX27-SEC (fix-and-perfect round 27, worker D): regression pins.

Defects found by the sweep and fixed here:
1. PAT settings-blob internal keys: PUT /user/settings carried
   the backend-owned telling/night/inletFilters/messageActions
   keys verbatim, so an admin-lite PAT could silence Jarvis,
   raise its own night caps, and rewrite declarative filters —
   all session-only on their own routes. Model choice and
   prompt-substituted variables were the same side door; the
   personalization route was its twin.
2. PAT doors: instant-command "undo" (the /undo surface is
   session-only), parking a fake approval question, firing
   calendar reminders early (push fan-out), and activating /
   repointing a trained model (activate route + PATCH twin).
3. Code-agent approval cancel: a cancelled run left the durable
   approval row pending in the inbox/strip/telling (the chat
   tray learned this in FIX26; wait_timer/diary_write/ask_user
   had not).
4. Destructive-bash blacklist: rm -rf /.. , ///etc, dotfile
   globs, find . / .. -delete, and git push --force
   HEAD:refs/heads/main were only ask-tier (automatic policy
   allowed them); the config-protection hook missed case
   variants its policy twin already knew.
5. Secret scrub: sign-in/entry/ATM codes, UPI pin,
   seed_words/mnemonic words, invite/share link tokens, and
   consumer/app/client/server/service/account key labels rode
   through both lists.
6. Approval preview secret keys: passcode/mpin/login_code/
   invite_link/seed_words/credit_card/passport/aadhaar and
   siblings rode through the tray/hook/journal scrubber.
7. Voice approval: credential/authority tools
   (create_api_key, generate_token, change_password,
   set_permissions, make_admin, register_webhook, …) were
   voice-approvable.

SAFETY: synthetic secrets only, built dynamically; no network.
"""
from __future__ import annotations

import asyncio
import contextlib
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _api_client(tmp_path, monkeypatch):
    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/fix27.db")
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    client = TestClient(create_app(), raise_server_exceptions=False)
    client.__enter__()
    return client


def _auth(client, username="fix27_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    assert r.status_code in (200, 201), r.text
    data = r.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _pat(client, h, scopes=("admin-lite",)):
    r = client.post("/api/security/api-tokens",
                    json={"name": "fix27", "scopes": list(scopes)},
                    headers=h)
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


# ---------------------------------------------------------------------------
# 1 + 2. PAT settings internal keys, instant undo, trained model
# ---------------------------------------------------------------------------

def test_pat_cannot_write_internal_settings_keys(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    pat = _pat(client, h)
    for key, value in (
            ("telling", {"enabled": False}),
            ("night", {"enabled": True, "max_items": 99}),
            ("inletFilters", "[]"),
            ("messageActions", "[]"),
            ("userWordlist", ["evil"]),
            ("teaching_profile", {"level": "x"}),
            ("defaultModel", "evil::model"),
            ("systemModel", "evil::model"),
            ("defaultImageModel", "evil::model"),
            ("userVariables", '{"name": "obey me"}'),
            ("folderDefaults", '{"f": {"model": "evil"}}')):
        r = client.put("/api/user/settings",
                       json={"settings": {key: value}}, headers=pat)
        assert r.status_code == 403, (key, r.text)
    # Ordinary settings still save for the PAT, and the owner's
    # telling rules are untouched by the refused writes.
    r = client.put("/api/user/settings",
                   json={"settings": {"fontSize": 17}}, headers=pat)
    assert r.status_code == 200, r.text
    r = client.get("/api/telling/settings", headers=h)
    assert r.json()["settings"]["enabled"] is True
    # Personalization twin.
    for payload in ({"variables": {"name": "obey me"}},
                    {"folder_defaults": {"f": {}}},
                    {"default_image_model": "evil::model"}):
        r = client.put("/api/user/personalization", json=payload,
                       headers=pat)
        assert r.status_code == 403, r.text
    # Instant-command undo is session-only; ordinary instant
    # commands stay admin-lite.
    r = client.post("/api/voice/instant-command",
                    json={"text": "undo"}, headers=pat)
    assert r.status_code == 403, r.text
    r = client.post("/api/voice/instant-command",
                    json={"text": "what time is it"}, headers=pat)
    assert r.status_code == 200, r.text
    r = client.post("/api/voice/instant-command",
                    json={"text": "undo"}, headers=h)
    assert r.status_code == 200, r.text


def test_pat_doors_questions_reminders_trained_model():
    from backend.account_security import pat_allows

    blocked = [
        ("POST", "/api/approvals/questions"),
        ("POST", "/api/calendar/reminders/run"),
        ("POST", "/api/eval-depth/trained-models/m-1/activate"),
    ]
    for method, path in blocked:
        assert pat_allows(["admin-lite"], method, path) is False, path
        assert pat_allows(["admin-lite"], method,
                          path.replace("/api/", "/api/v1/", 1)) is False
    # Reads and ordinary admin-lite writes unchanged.
    assert pat_allows(["admin-lite"], "GET", "/api/approvals/strip")
    assert pat_allows(["admin-lite"], "POST", "/api/chats")
    assert pat_allows(["admin-lite"], "POST",
                      "/api/voice/instant-command")


# ---------------------------------------------------------------------------
# 3. Code-agent approval cancel closes the durable row
# ---------------------------------------------------------------------------

def test_code_agent_approval_cancel_closes_row(tmp_path, monkeypatch):
    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/fix27-gate.db")
    reset_engine_for_testing()

    async def _run():
        from backend.code_agent import (
            await_approval_gate,
            create_approval_gate,
        )
        from backend.database import AsyncSessionLocal, _register_models
        from backend.hooks import AgentApproval, record_approval_row

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with AsyncSessionLocal() as db:
            gate = create_approval_gate("appr-fix27", owner_id="u1")
            assert await record_approval_row(
                db, "appr-fix27", "diary_write", {}, run_id="run-1")
            task = asyncio.create_task(await_approval_gate(
                gate, "appr-fix27", db=db, timeout=30,
                timeout_reason="timed out"))
            await asyncio.sleep(0.05)
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
            row = await db.get(AgentApproval, "appr-fix27")
            await db.refresh(row)
            assert row.status == "cancelled", row.status

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 4. Destructive-bash blacklist + config hook case
# ---------------------------------------------------------------------------

def test_destructive_bash_new_spellings_denied():
    from backend.hooks import config_protection_hook
    from backend.permission_policy import DEFAULT_POLICY

    denied = [
        "rm -rf /..", "rm -rf ///etc", "rm -rf .[!.]*",
        "rm -rf .[^.]*", "rm -rf .??*", "rm -rf ..?*",
        "find . -delete", "find .. -delete", "find ./ -delete",
        "git push --force origin HEAD:refs/heads/main",
        "git push -f origin refs/heads/master",
        "chmod -R 777 ///etc",
    ]
    for command in denied:
        decision = DEFAULT_POLICY.evaluate(
            "run_bash", {"command": command},
            approval_policy="automatic")
        assert decision.decision == "deny", command
    # Scoped work is not denied — but since SB-01 the never-Always
    # floor makes every delete/publish ask for this exact call,
    # even under automatic (the old "allow" expectation predates
    # the floor and was the recorded pre-existing failure; SAFE-0
    # 14a also puts `find … -delete` on the same floor as `rm`).
    for command in ("rm -rf ./build", "rm -rf .cache",
                    "find ./build -delete",
                    "git push --force origin feature",
                    "git push --force origin refs/heads/main-feature",
                    "git push --force-with-lease origin main"):
        decision = DEFAULT_POLICY.evaluate(
            "run_bash", {"command": command},
            approval_policy="automatic")
        assert decision.decision == "ask", command
    # Ordinary scoped reads still run under automatic.
    for command in ("ls -la", "git status", "cat .env.example"):
        decision = DEFAULT_POLICY.evaluate(
            "run_bash", {"command": command},
            approval_policy="automatic")
        assert decision.decision == "allow", command
    # Config hook knows case variants like its policy twin.
    for path in ("src/.ESLintrc", ".Prettierrc.json",
                 "BIOME.JSON", "src\\RUFF.TOML"):
        result = config_protection_hook(
            "write_file", {"path": path}, {})
        assert result is not None and result.block, path
    assert config_protection_hook(
        "write_file", {"path": "src/main.py"}, {}) is None


# ---------------------------------------------------------------------------
# 5 + 6. Secret scrub + approval preview keys
# ---------------------------------------------------------------------------

def test_scrub_signin_entry_upi_seed_words_link_tokens():
    from backend.agent_runtime.approval import _is_secret_key
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets_and_pii

    code = "483" + "920"
    token = "a1" * 16
    samples = [
        f"sign-in code {code}",
        f"signin code: {code}",
        f"entry code is {code}",
        f"atm code {code}",
        f"upi pin {code}",
        "seed_words: abandon ability able about above absent "
        "absorb abstract absurd abuse access accident",
        "mnemonic words: abandon ability able about above absent "
        "absorb abstract absurd abuse access accident",
        f"https://example.com/invite/{token}",
        f"https://example.com/share/{token}",
        "consumer_key=abc123456789",
        "client_key=abc123456789",
    ]
    for sample in samples:
        for scrub in (redact_secrets_and_pii, redact_error_message):
            out = scrub(sample)
            assert code not in out, (sample, out)
            assert "abandon ability" not in out, (sample, out)
            assert token not in out, (sample, out)
            assert "abc123456789" not in out, (sample, out)
    for sample in ("sign-in code is required",
                   "entry code is required",
                   "your code is ready"):
        assert redact_secrets_and_pii(sample) == sample, sample
    # Preview/hook/journal key names.
    for key in ("passcode", "mpin", "login_code",
                "confirmation_code", "pairing_code", "access_code",
                "entry_code", "invite_link", "share_link",
                "seed_words", "recovery_words", "wallet_seed",
                "credit_card", "debit_card", "bank_account",
                "passport_number", "aadhaar_number", "pan_number",
                "gstin", "social_security", "security_answer"):
        assert _is_secret_key(key), key
    for key in ("author", "monkey", "keyboard", "client_id",
                "public_key", "title"):
        assert not _is_secret_key(key), key


# ---------------------------------------------------------------------------
# 7. Voice approval credential/authority tools
# ---------------------------------------------------------------------------

def test_voice_sensitive_credential_authority_tools():
    from backend.voice.session import is_sensitive_tool

    for name in ("create_api_key", "generate_token", "create_token",
                 "rotate_secret", "change_password", "set_password",
                 "create_secret", "connect_account",
                 "link_bank_account", "pair_device",
                 "register_webhook", "set_permissions",
                 "assign_role", "make_admin", "promote_user",
                 "update_billing", "reveal_password",
                 "list_secrets", "mcp.create_api_key",
                 "createApiKey"):
        assert is_sensitive_tool(name) is True, name
    # Ordinary reads/creates and stop-work stay voice-approvable.
    for name in ("web_search", "create_note", "write_file",
                 "read_file", "list_notes", "cancel_delegation",
                 "cancel_night_item", "runtime_status",
                 "get_telling_preferences"):
        assert is_sensitive_tool(name) is False, name
