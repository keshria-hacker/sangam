"""FIX28-SEC (fix-and-perfect round 28, worker D): regression pins.

1. PAT settings doors: pixelRagEnabled (document-image indexing,
   the webSearchEnabled privacy twin) and voiceAutoSpeak /
   voiceAutoSend / browserVoiceOutput (Jarvis speaks aloud /
   auto-sends voice — telling/send precedents) were PAT-writable
   in the settings blob; browser_voice_output was the same side
   door on the personalization route. Life-reminder notify-due
   was the unblocked twin of calendar reminders/run.
2. Destructive bash: rm -rf /.* , /etc/.* , ~/.* , $HOME/.* ,
   /home/<user>/.* (every dotfile under a protected root), any
   deep path ending in /.. (/home/<user>/Documents/.. is home),
   chmod -R on /home/<user>/. , find <root> -exec rm,
   truncate onto a device, and mke2fs/mkswap were only ask-tier.
3. Secret scrub (both lists): mfa/totp/authentication/sms/
   whatsapp/email code, lock code, session cookie "is" form,
   recovery/security/license/activation/product/serial key
   labels, and magic/reset/verify/auth link path tokens rode
   through.
4. Approval preview keys: access_key/recovery_key/mfa_code/
   lock_code/pem/seed/driving_license and siblings rode through
   the tray/hook/journal scrubber.
5. Voice approval: generate_key/recovery_key/ssh_key compounds
   and 2fa/totp/mfa/ssh/gpg/trust/enroll/owner tools were
   voice-approvable.

SAFETY: synthetic secrets only, built dynamically; no network.
"""
from __future__ import annotations

import asyncio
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
                        f"sqlite+aiosqlite:///{tmp_path}/fix28.db")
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


def _auth(client, username="fix28_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    assert r.status_code in (200, 201), r.text
    data = r.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _pat(client, h, scopes=("admin-lite",)):
    r = client.post("/api/security/api-tokens",
                    json={"name": "fix28", "scopes": list(scopes)},
                    headers=h)
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_pat_cannot_flip_pixel_rag_or_voice_speak_send(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    pat = _pat(client, h)
    for key in ("pixelRagEnabled", "voiceAutoSpeak", "voiceAutoSend"):
        r = client.put("/api/user/settings",
                       json={"settings": {key: True}}, headers=pat)
        assert r.status_code == 403, (key, r.text)
    # RAT-A: browserVoiceOutput defaults True, so a PAT saving
    # True is a same-value no-op (full-blob saves must not
    # break) — but changing it either way is still refused:
    # turning it off, and turning it back on after the owner
    # turned it off.
    r = client.put("/api/user/settings",
                   json={"settings": {"browserVoiceOutput": True}},
                   headers=pat)
    assert r.status_code == 200, r.text
    r = client.put("/api/user/settings",
                   json={"settings": {"browserVoiceOutput": False}},
                   headers=pat)
    assert r.status_code == 403, r.text
    r = client.put("/api/user/settings",
                   json={"settings": {"browserVoiceOutput": False}},
                   headers=h)
    assert r.status_code == 200, r.text
    r = client.put("/api/user/settings",
                   json={"settings": {"browserVoiceOutput": True}},
                   headers=pat)
    assert r.status_code == 403, r.text
    # Personalization twin: voice output, like voice input.
    r = client.put("/api/user/personalization",
                   json={"browser_voice_output": True}, headers=pat)
    assert r.status_code == 403, r.text
    # Ordinary settings still save for the PAT; owner can flip them.
    r = client.put("/api/user/settings",
                   json={"settings": {"fontSize": 17}}, headers=pat)
    assert r.status_code == 200, r.text
    r = client.put("/api/user/settings",
                   json={"settings": {"pixelRagEnabled": True}}, headers=h)
    assert r.status_code == 200, r.text


def test_pat_life_reminder_notify_due_blocked():
    from backend.account_security import pat_allows

    assert pat_allows(["admin-lite"], "POST",
                      "/api/life/reminders/notify-due") is False
    assert pat_allows(["admin-lite"], "POST",
                      "/api/v1/life/reminders/notify-due") is False
    assert pat_allows(["admin-lite"], "POST", "/api/life/entries")
    assert pat_allows(["admin-lite"], "GET", "/api/life/entries")


def test_destructive_bash_dotfile_and_deep_parent_targets():
    from backend.permission_policy import DESTRUCTIVE_BASH_PATTERNS

    def denied(cmd):
        return any(p.search(cmd) for _, p, _ in DESTRUCTIVE_BASH_PATTERNS)

    for cmd in ("rm -rf /.*", "rm -rf /etc/.*", "rm -rf ~/.*",
                "rm -rf $HOME/.*", "rm -rf ${HOME}/.*",
                "rm -rf /home/user/.*", "rm -rf ./.*", "rm -rf ../.*",
                "rm -rf /home/user/Documents/..",
                "rm -rf ~/.config/..", "rm -rf a/b/../..",
                "chmod -R 777 /home/user/.", "chmod -R 777 /etc/.",
                "find / -exec rm -rf {} +", "find ~ -execdir rm {} ;",
                "find . -exec sudo rm {} +",
                "truncate -s 0 /dev/sda", "mke2fs /dev/sda",
                "mkswap /dev/sda"):
        assert denied(cmd), cmd
    for cmd in ("rm -rf ./build", "rm -rf /tmp/x",
                "rm -rf ./build/cache", "rm -rf node_modules",
                "find ./build -delete", "find ./build -exec rm {} +",
                "chmod -R 755 ./build", "truncate -s 0 app.log",
                "git push --force origin feature"):
        assert not denied(cmd), cmd


def test_secret_scrub_code_cookie_key_and_link_shapes():
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets_and_pii

    secret = "Ab3d" + "Ef6hIjKlMnOpQrStUv"
    leaks = [
        "mfa code is 482916", "totp code is 482916",
        "authentication code: 482916", "sms code: 482916",
        "whatsapp code: 482916", "email code: 482916",
        "lock code: 4829", f"session cookie is {secret}",
        f"recovery key: {secret}", f"security key: {secret}",
        f"license key: {secret}", f"activation key: {secret}",
        "product key: ABCDE-12345-FGHIJ",
        f"https://x.example/magic/{secret}",
        f"https://x.example/reset/{secret}",
        f"https://x.example/verify/{secret}",
        f"https://x.example/auth/{secret}",
    ]
    for text in leaks:
        for out in (redact_secrets_and_pii(text),
                    redact_error_message(text)):
            assert secret not in out, (text, out)
            assert "482916" not in out and "4829" not in out, (text, out)
            assert "ABCDE-12345" not in out, (text, out)
    for benign in ("mfa code is required", "lock code is required",
                   "session cookie is required",
                   "recovery key is stored safely",
                   "the key is in the drawer"):
        assert redact_secrets_and_pii(benign) == benign
        assert redact_error_message(benign) == benign


def test_approval_preview_secret_keys():
    from backend.agent_runtime.approval import _is_secret_key, _redact_preview

    for key in ("recovery_key", "security_key", "access_key",
                "consumer_key", "app_key", "client_key", "server_key",
                "service_key", "account_key", "mfa_code", "sms_code",
                "email_code", "authentication_code", "lock_code",
                "door_code", "gate_code", "alarm_code", "pem", "seed",
                "puk", "ifsc", "dob", "date_of_birth",
                "driving_license", "voter_id", "recovery_phrase",
                "backup_phrase", "security_question", "maiden_name"):
        assert _is_secret_key(key), key
    for key in ("author", "monkey", "keyboard", "client_id",
                "public_key", "key_id", "title"):
        assert not _is_secret_key(key), key
    secret = "Ab3d" + "Ef6hIjKlMnOpQrStUv"
    preview = str(_redact_preview({"recovery_key": secret,
                                   "title": "hello"}))
    assert secret not in preview and "hello" in preview


def test_voice_approval_key_and_2fa_tools():
    from backend.voice.session import is_sensitive_tool

    for tool in ("generate_key", "create_key", "make_key",
                 "issue_key", "add_key", "backup_key", "recovery_key",
                 "security_key", "ssh_key", "gpg_key",
                 "encryption_key", "master_key", "license_key",
                 "turn_off_2fa", "add_totp", "setup_mfa",
                 "generate_ssh", "add_gpg", "trust_device",
                 "enroll_device", "make_owner"):
        assert is_sensitive_tool(tool), tool
    for tool in ("create_note", "write_file", "web_search",
                 "read_file", "list_keys", "create_task"):
        assert not is_sensitive_tool(tool), tool
