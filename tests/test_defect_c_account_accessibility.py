"""Defect lane C: delete account (13) + colour-vision mode (14).

Delete account must remove the account and everything it owns,
leave other accounts and legacy ownerless rows untouched, and
refuse wrong password / wrong typed confirmation / no CSRF /
paired phone / API token. Colour-vision palettes must keep status
colours AA-readable and mutually distinguishable under simulated
deuteranopia/protanopia/tritanopia, persist per user through the
settings schema, and stay off first load (lazy palette module).
Every credential here is synthetic.
"""
from __future__ import annotations

import asyncio
import gzip
import hashlib
import json
import math
import os
import re
import secrets
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
_FE = _ROOT / "mainfiles" / "frontend"

PASSWORD = "StrongPass123!"


def _client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, _register_models, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/a.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    (tmp_path / "uploads").mkdir(exist_ok=True)
    reset_engine_for_testing()
    _register_models()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return TestClient(create_app())


def _register(client, username="owner_one"):
    r = client.post("/api/auth/register",
                    json={"username": username, "password": PASSWORD})
    assert r.status_code in (200, 201), r.text
    return r.json()


def _headers(auth):
    return {"Authorization": f"Bearer {auth['access_token']}",
            "X-CSRF-Token": auth["csrf_token"]}


def _seed_world(tmp_path):
    """Owner + other account + legacy rows, across many tables."""
    from backend.account_security_models import PersonalApiToken
    from backend.agent_approval_models import AgentApproval
    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.goal_models import Task
    from backend.lan_pairing import PairedDevice
    from backend.models import (
        Chat,
        ChatGeneratedMedia,
        ChatGeneratedMediaOwnership,
        ChatMediaReference,
        Message,
        Project,
        ProviderKey,
        UploadedFile,
        User,
        UserPreference,
    )
    from sqlalchemy import select

    upload = tmp_path / "uploads" / "mine.txt"
    upload.write_text("owner bytes", encoding="utf-8")
    other_upload = tmp_path / "uploads" / "theirs.txt"
    other_upload.write_text("other bytes", encoding="utf-8")

    async def _seed():
        async with AsyncSessionLocal() as db:
            me = await db.scalar(select(User).where(
                User.username == "owner_one"))
            salt = secrets.token_hex(16)
            other = User(id="otheruser001", username="other_one",
                         password_salt=salt,
                         password_hash=_hash_password(PASSWORD, salt))
            db.add(other)
            await db.flush()
            db.add_all([
                Project(id="proj-mine", user_id=me.id, name="Mine"),
                Project(id="proj-theirs", user_id=other.id, name="Theirs"),
            ])
            await db.flush()
            db.add_all([
                UserPreference(user_id=me.id,
                               settings_json='{"colourVision":'
                                             '"deuteranopia"}'),
                UserPreference(user_id=other.id, settings_json="{}"),
                # Own chat, legacy chat, NULL-owner chat only visible
                # through my project, other account's chat in my
                # project, other account's own chat.
                Chat(id="chat-mine", title="mine", owner_id=me.id),
                Chat(id="chat-legacy", title="legacy", owner_id=None),
                Chat(id="chat-projnull", title="projnull", owner_id=None,
                     project_id="proj-mine"),
                Chat(id="chat-otherin", title="otherin",
                     owner_id=other.id, project_id="proj-mine"),
                Chat(id="chat-theirs", title="theirs", owner_id=other.id),
                Message(id="msg-mine", chat_id="chat-mine", role="user",
                        content="my words"),
                Message(id="msg-legacy", chat_id="chat-legacy",
                        role="user", content="legacy words"),
                Message(id="msg-theirs", chat_id="chat-theirs",
                        role="user", content="their words"),
                ProviderKey(id="key-mine", provider_id="openai",
                            user_id=me.id, api_key_encrypted=b"enc:x"),
                ProviderKey(id="key-legacy", provider_id="openai",
                            user_id=None, api_key_encrypted=b"enc:y"),
                ProviderKey(id="key-theirs", provider_id="openai",
                            user_id=other.id, api_key_encrypted=b"enc:z"),
                PairedDevice(
                    id="dev-mine", user_id=me.id,
                    token_hash=hashlib.sha256(b"synthetic-dev").hexdigest(),
                    expires_at=datetime.now(UTC) + timedelta(days=30)),
                PersonalApiToken(
                    id="pat-mine", user_id=me.id, name="synthetic",
                    token_hash=hashlib.sha256(b"synthetic-pat").hexdigest(),
                    prefix="sg_pat_x"),
                UploadedFile(id="file-mine", owner_id=me.id,
                             filename="mine.txt", extension="txt",
                             stored_path=str(upload)),
                UploadedFile(id="file-theirs", owner_id=other.id,
                             filename="theirs.txt", extension="txt",
                             stored_path=str(other_upload)),
                UploadedFile(id="file-legacy", owner_id=None,
                             filename="legacy.txt", extension="txt",
                             stored_path=""),
                # Other account's task inside my project: survives,
                # detached. My task in their project: deleted.
                Task(id="task-theirs", user_id=other.id,
                     project_id="proj-mine", title="their task"),
                Task(id="task-mine", user_id=me.id,
                     project_id="proj-theirs", title="my task"),
                ChatGeneratedMedia(id="media-mine", kind="image",
                                   filename="a.png",
                                   mime_type="image/png",
                                   content=b"mine"),
                ChatGeneratedMediaOwnership(media_id="media-mine",
                                            owner_id=me.id),
                AgentApproval(id="appr-mine", run_id="run-mine",
                              tool="write_file", args_json="{}",
                              status="pending"),
            ])
            await db.flush()
            db.add(ChatMediaReference(message_id="msg-mine",
                                      media_id="media-mine"))
            # Agent run owned by me (approval above points at it).
            from backend.models import AgentRun
            db.add(AgentRun(id="run-mine", user_id=me.id, kind="agent",
                            title="mine", status="done"))
            await db.commit()
            return me.id

    return asyncio.run(_seed())


def _rows(table_name):
    from backend.database import AsyncSessionLocal, Base

    async def _read():
        async with AsyncSessionLocal() as db:
            table = Base.metadata.tables[table_name]
            return [dict(r) for r in
                    (await db.execute(table.select())).mappings()]

    return asyncio.run(_read())


def test_delete_account_wrong_password_and_confirmation_keep_account(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    auth = _register(client)
    _seed_world(tmp_path)

    r = client.post("/api/auth/delete-account",
                    json={"password": "WrongPass123!",
                          "confirmation": "owner_one"},
                    headers=_headers(auth))
    assert r.status_code == 401, r.text
    r = client.post("/api/auth/delete-account",
                    json={"password": PASSWORD,
                          "confirmation": "not-my-name"},
                    headers=_headers(auth))
    assert r.status_code == 422, r.text
    # Account and data untouched, session still works.
    assert client.get("/api/auth/me",
                      headers=_headers(auth)).status_code == 200
    assert {u["username"] for u in _rows("users")} == {
        "owner_one", "other_one"}
    assert len(_rows("chats")) == 5


def test_delete_account_requires_auth_and_csrf(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    auth = _register(client)
    body = {"password": PASSWORD, "confirmation": "owner_one"}
    # No credentials at all.
    client.cookies.clear()
    assert client.post("/api/auth/delete-account",
                       json=body).status_code == 401
    # Cookie session without the CSRF header: refused before routing.
    client.cookies.set("sangam_session", auth["access_token"])
    client.cookies.set("sangam_csrf", auth["csrf_token"])
    r = client.post("/api/auth/delete-account", json=body)
    assert r.status_code == 403, r.text
    assert len(_rows("users")) == 1


def test_delete_account_refuses_pat_and_paired_device(
        tmp_path, monkeypatch):
    from backend.effect_kernel import paired_device_refusal
    from backend.ratelimit import ENDPOINT_LIMITS

    assert paired_device_refusal("POST", "/api/auth/delete-account")
    assert paired_device_refusal("POST", "/api/v1/auth/delete-account")
    limits = ENDPOINT_LIMITS["/api/auth/delete-account"]
    assert limits[0].requests == 5 and limits[0].window_seconds == 60

    client = _client(tmp_path, monkeypatch)
    auth = _register(client)
    me_id = _seed_world(tmp_path)
    # Seed a real PAT (admin-lite) and try to delete with it.
    from backend.account_security_models import PersonalApiToken
    from backend.database import AsyncSessionLocal
    from backend.token_hash import hash_token

    raw_pat = "sg_pat_" + "x" * 32

    async def _mint():
        async with AsyncSessionLocal() as db:
            db.add(PersonalApiToken(
                id="pat-admin", user_id=me_id, name="synthetic",
                token_hash=hash_token(raw_pat), prefix="sg_pat_xxxxx",
                scopes_json='["admin-lite"]'))
            await db.commit()

    asyncio.run(_mint())
    client.cookies.clear()
    r = client.post(
        "/api/auth/delete-account",
        json={"password": PASSWORD, "confirmation": "owner_one"},
        headers={"Authorization": f"Bearer {raw_pat}"})
    assert r.status_code == 403, r.text
    assert len(_rows("users")) == 2
    assert auth  # session untouched by the refusal


def test_delete_account_removes_owned_keeps_other_and_legacy(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    auth = _register(client)
    _seed_world(tmp_path)

    r = client.post("/api/auth/delete-account",
                    json={"password": PASSWORD,
                          "confirmation": "owner_one"},
                    headers=_headers(auth))
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["registration_open"] is False  # other account remains
    assert data["rows_deleted"]["users"] == 1
    assert data["total_rows_deleted"] >= 15

    assert {u["username"] for u in _rows("users")} == {"other_one"}
    chats = {c["id"]: c for c in _rows("chats")}
    # Mine + NULL-owner-in-my-project gone; legacy and theirs stay;
    # other account's chat in my project survives, detached.
    assert set(chats) == {"chat-legacy", "chat-otherin", "chat-theirs"}
    assert chats["chat-otherin"]["project_id"] is None
    assert {m["id"] for m in _rows("messages")} == {
        "msg-legacy", "msg-theirs"}
    assert {p["id"] for p in _rows("projects")} == {"proj-theirs"}
    assert {k["id"] for k in _rows("provider_keys")} == {
        "key-legacy", "key-theirs"}
    assert _rows("paired_devices") == []
    assert _rows("personal_api_tokens") == []
    assert _rows("auth_sessions") == []
    assert {p["user_id"] for p in _rows("user_preferences")} == {
        "otheruser001"}
    files = {f["id"] for f in _rows("uploaded_files")}
    assert files == {"file-theirs", "file-legacy"}
    assert not (tmp_path / "uploads" / "mine.txt").exists()
    assert (tmp_path / "uploads" / "theirs.txt").exists()
    tasks = {t["id"]: t for t in _rows("tasks")}
    assert set(tasks) == {"task-theirs"}
    assert tasks["task-theirs"]["project_id"] is None
    assert _rows("chat_generated_media") == []
    assert _rows("agent_approvals") == []
    assert _rows("agent_runs") == []

    # Deleted account cannot sign in; the other account still can.
    client.cookies.clear()
    assert client.post("/api/auth/login", json={
        "username": "owner_one", "password": PASSWORD}).status_code == 401
    assert client.post("/api/auth/login", json={
        "username": "other_one", "password": PASSWORD}).status_code == 200


def test_delete_last_account_reopens_registration(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    auth = _register(client)
    r = client.post("/api/auth/delete-account",
                    json={"password": PASSWORD,
                          "confirmation": "owner_one"},
                    headers=_headers(auth))
    assert r.status_code == 200, r.text
    assert r.json()["registration_open"] is True
    assert "sangam_session" in r.headers.get("set-cookie", "")
    client.cookies.clear()
    status = client.get("/api/auth/status").json()
    assert status["registration_open"] is True
    assert status["authenticated"] is False
    _register(client, username="fresh_start")


# ------------------------------------------------------- colour vision

def _palette():
    script = """
import { COLOUR_VISION_PALETTES, COLOUR_VISION_MODES }
  from './mainfiles/frontend/js/shared/theme_tokens.js';
console.log(JSON.stringify({COLOUR_VISION_PALETTES, COLOUR_VISION_MODES}));
"""
    out = subprocess.run(["node", "--input-type=module", "-e", script],
                         check=False, cwd=_ROOT, capture_output=True,
                         text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


def _lum(rgb):
    def channel(v):
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (channel(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a, b):
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def _hex_rgb(value):
    return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))


# Vienot-style simulation matrices (sRGB approximation).
_SIM = {
    "deuteranopia": ((0.625, 0.375, 0), (0.7, 0.3, 0), (0, 0.3, 0.7)),
    "protanopia": ((0.567, 0.433, 0), (0.558, 0.442, 0),
                   (0, 0.242, 0.758)),
    "tritanopia": ((0.95, 0.05, 0), (0, 0.433, 0.567),
                   (0, 0.475, 0.525)),
}


def test_colour_vision_palettes_aa_and_distinguishable():
    data = _palette()
    assert data["COLOUR_VISION_MODES"] == [
        "off", "deuteranopia", "protanopia", "tritanopia"]
    grounds = {"light": [(0xF3, 0xED, 0xE0), (0xFC, 0xF9, 0xF1)],
               "dark": [(0x1C, 0x1A, 0x17), (0x2A, 0x26, 0x20),
                        (0, 0, 0)]}
    for mode, matrix in _SIM.items():
        for ground, bgs in grounds.items():
            colours = [_hex_rgb(c) for c in
                       data["COLOUR_VISION_PALETTES"][mode][ground]]
            assert len(colours) == 5
            for colour in colours:
                for bg in bgs:
                    assert _contrast(colour, bg) >= 4.5, (
                        mode, ground, colour, bg)
            # Success/warning/danger/info stay apart under the
            # simulated deficiency (not red-vs-green alone).
            simulated = [
                tuple(sum(row[i] * colour[i] for i in range(3))
                      for row in matrix)
                for colour in colours[:4]]
            for i in range(4):
                for j in range(i + 1, 4):
                    dist = math.dist(simulated[i], simulated[j])
                    assert dist >= 38, (mode, ground, i, j, dist)


def test_colour_vision_apply_and_off_in_node():
    script = """
const styles = new Map();
globalThis.document = {
  documentElement: { dataset: {}, style: { setProperty() {},
    removeProperty() {} }, getAttribute: () => 'light' },
  head: { appendChild(el) { styles.set(el.id, el); } },
  getElementById(id) { return styles.get(id) || null; },
  createElement() { return { id: '', textContent: '',
    remove() { styles.delete(this.id); } }; },
};
const m = await import(
  './mainfiles/frontend/js/shared/theme_tokens.js');
const applied = m.applyColourVision('deuteranopia');
const css = styles.get('sangam-colour-vision').textContent;
const off = m.applyColourVision('off');
const bogus = m.applyColourVision('rainbow');
console.log(JSON.stringify({ applied, off, bogus,
  hasSuccess: css.includes('--success:#0B3D91'),
  hasDark: css.includes('[data-theme="dark"]'),
  hasCue: css.includes('border-left:6px double'),
  removed: !styles.has('sangam-colour-vision'),
  dataset: document.documentElement.dataset.colourVision }));
"""
    out = subprocess.run(["node", "--input-type=module", "-e", script],
                         check=False, cwd=_ROOT, capture_output=True,
                         text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got == {"applied": "deuteranopia", "off": "off",
                   "bogus": "off", "hasSuccess": True, "hasDark": True,
                   "hasCue": True, "removed": True, "dataset": "off"}


def test_colour_vision_setting_persists_and_ui_present():
    schema = (_FE / "js/shared/settings_schema.js").read_text(
        encoding="utf-8")
    core = (_FE / "js/shared/settings_core.js").read_text(
        encoding="utf-8")
    backend = (_ROOT / "mainfiles/backend/schema_migration.py").read_text(
        encoding="utf-8")
    for text in (schema, core, backend):
        assert "colourVision" in text
        for mode in ("deuteranopia", "protanopia", "tritanopia"):
            assert mode in text
    design = (_FE / "js/features/settings/theme_tokens.js").read_text(
        encoding="utf-8")
    assert "'colourVision', 'Colour vision (colour-blind)'" in design
    assert "data-colour-vision-preview" in design
    appearance = (_FE / "js/features/settings/appearance.js").read_text(
        encoding="utf-8")
    assert "applyColourVision" in appearance
    assert "dataset.colourVision" in appearance
    # Palette module is lazy: no static import of shared/theme_tokens
    # from the eager appearance module.
    assert "from '../../shared/theme_tokens.js'" not in appearance
    search = (_FE / "js/features/settings/settings_page.js").read_text(
        encoding="utf-8")
    assert "Colour vision (colour-blind friendly)" in search
    assert "['Delete account'" in search


def test_delete_account_ui_present():
    profile = (_FE / "js/features/settings/preferences_section.js"
               ).read_text(encoding="utf-8")
    for needle in ("Delete account", "data-delete-account-password",
                   "data-delete-account-confirm", "btn-danger",
                   "/auth/delete-account", "cannot be undone"):
        assert needle in profile, needle
    privacy = (_FE / "js/features/settings/privacy.js").read_text(
        encoding="utf-8")
    assert "Delete account…" in privacy


def test_first_load_budget():
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [_FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    files = list(seen) + [_FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in files)
    assert source_gz <= 455_000, source_gz
