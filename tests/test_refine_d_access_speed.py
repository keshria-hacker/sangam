"""Refine lane D: first-open speed, colour-vision, delete safety.

Reproduced gaps pinned here:
- Colour-vision palette lost to inline custom-theme-token vars, so a
  user with custom --success/--danger never saw the palette (whole
  app claim failed); focus ring was not palette-controlled either.
- Three textarea :focus rules after the global ring suppressed the
  keyboard outline (border colour only); the welcome language
  option's keyboard focus was background-only.
- Delete-account left the per-username settings cache (and pinned
  chat ids / dictation words) in localStorage; a fresh account with
  the same username would hydrate the deleted account's settings.
- Lazy-route preload used one global import lock in list order, so
  first-open requests (notifications/telling/voice/models) queued
  behind ~90 unrelated module imports in the warm thread.
Every credential here is synthetic.
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
_FE = _ROOT / "mainfiles" / "frontend"
PASSWORD = "StrongPass123!"


def _client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import (
        Base, _register_models, get_engine, reset_engine_for_testing)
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


def _register(client, username):
    r = client.post("/api/auth/register",
                    json={"username": username, "password": PASSWORD})
    assert r.status_code in (200, 201), r.text
    return r.json()


def _headers(auth):
    return {"Authorization": f"Bearer {auth['access_token']}",
            "X-CSRF-Token": auth["csrf_token"]}


# ---------------------------------------------------------- colour vision

def test_palette_beats_inline_custom_tokens_and_sets_focus_ring():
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
const m = await import('./mainfiles/frontend/js/shared/theme_tokens.js');
const out = {};
for (const mode of ['deuteranopia', 'protanopia', 'tritanopia']) {
  m.applyColourVision(mode);
  out[mode] = styles.get('sangam-colour-vision').textContent;
}
console.log(JSON.stringify(out));
"""
    out = subprocess.run(["node", "--input-type=module", "-e", script],
                         check=False, cwd=_ROOT, capture_output=True,
                         text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    css = json.loads(out.stdout.strip().splitlines()[-1])
    for mode, text in css.items():
        # !important: inline custom-theme-token vars on <html> must
        # not silently defeat the accessibility palette.
        for var in ("--success:", "--warning:", "--danger:",
                    "--info:", "--focus-ring:"):
            assert f"{var}" in text and "!important" in text, (mode, var)
        assert "--success:#" in text.replace(" ", "")
        assert text.count("!important") >= 10, mode


def test_keyboard_focus_ring_not_suppressed():
    css = (_FE / "css/style.css").read_text(encoding="utf-8")
    # Global ring exists and is 3px.
    assert ":focus-visible{outline:3px solid var(--focus-ring)" in css
    # Textarea rules that sat after the global ring must only
    # suppress the mouse-focus outline, never keyboard focus.
    # RO-E: Design/Image tab textarea rules live in surfaces.css.
    surfaces = (_FE / "css/surfaces.css").read_text(encoding="utf-8")
    for sel in (".ds-brief-row textarea", ".ds-guide textarea",
                ".image-studio-form textarea", ".vary-form textarea"):
        assert f"{sel}:focus:not(:focus-visible)" in surfaces, sel
        assert f"{sel}:focus{{outline:none" not in surfaces, sel
    # Welcome language option: keyboard focus needs a ring, not
    # background tint alone.
    assert ".auth-lang-option:focus{background:var(--bg-hover);" \
        "outline:2px solid var(--focus-ring)" in css


def _lum(rgb):
    def ch(v):
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a, b):
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def test_focus_ring_accents_clear_3_to_1():
    # Accent hexes from style.css [data-accent] rules (light/dark);
    # focus ring is rgba(accent,.9/.75) — solid accent is the best
    # case, so require margin over the 3:1 non-text floor.
    light = ["#8A4B12", "#255C9E", "#006B62", "#2F5D3A", "#5B3A6E",
             "#9A3B26"]
    dark = ["#DFA66B", "#8EC0FF", "#72DEC8", "#8FC49A", "#C9A8E0",
            "#E8A58C"]
    for hexv in light:
        rgb = tuple(int(hexv[i:i + 2], 16) for i in (1, 3, 5))
        assert _contrast(rgb, (0xF3, 0xED, 0xE0)) >= 3.4, hexv
    for hexv in dark:
        rgb = tuple(int(hexv[i:i + 2], 16) for i in (1, 3, 5))
        assert _contrast(rgb, (0x1C, 0x1A, 0x17)) >= 3.4, hexv


def test_colour_vision_saved_per_user(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    one = _register(client, "vision_one")
    # Second account created directly (registration closes after 1st
    # in some modes is not assumed; use login-or-register guard).
    r = client.post("/api/auth/register",
                    json={"username": "vision_two", "password": PASSWORD})
    if r.status_code not in (200, 201):
        # Seed second user in DB and log in.
        from backend.auth import _hash_password
        from backend.database import AsyncSessionLocal
        from backend.models import User
        import secrets

        async def _seed():
            async with AsyncSessionLocal() as db:
                salt = secrets.token_hex(16)
                db.add(User(id="visiontwo001", username="vision_two",
                            password_salt=salt,
                            password_hash=_hash_password(PASSWORD, salt)))
                await db.commit()

        asyncio.run(_seed())
        r = client.post("/api/auth/login",
                        json={"username": "vision_two",
                              "password": PASSWORD})
        assert r.status_code == 200, r.text
    two = r.json()
    client.cookies.clear()
    put = client.put("/api/user/settings",
                     json={"settings": {"colourVision": "tritanopia"}},
                     headers=_headers(one))
    assert put.status_code == 200, put.text
    got_one = client.get("/api/user/settings",
                         headers=_headers(one)).json()["settings"]
    got_two = client.get("/api/user/settings",
                         headers=_headers(two)).json()["settings"]
    assert got_one.get("colourVision") == "tritanopia"
    assert got_two.get("colourVision") in (None, "off")


# ------------------------------------------------------------ delete acct

def test_delete_revokes_all_own_sessions_keeps_other(tmp_path,
                                                      monkeypatch):
    client = _client(tmp_path, monkeypatch)
    auth = _register(client, "delete_me")
    # Second session for same account + another account's session.
    second = client.post("/api/auth/login",
                         json={"username": "delete_me",
                               "password": PASSWORD}).json()
    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User
    import secrets

    async def _seed():
        async with AsyncSessionLocal() as db:
            salt = secrets.token_hex(16)
            db.add(User(id="survivor0001", username="survivor",
                        password_salt=salt,
                        password_hash=_hash_password(PASSWORD, salt)))
            await db.commit()

    asyncio.run(_seed())
    other = client.post("/api/auth/login",
                        json={"username": "survivor",
                              "password": PASSWORD}).json()

    client.cookies.clear()
    r = client.post("/api/auth/delete-account",
                    json={"password": PASSWORD,
                          "confirmation": "delete_me"},
                    # Login is single-session (prior session revoked at login);
    # delete with the live one, both must be dead after.
    headers=_headers(second))
    assert r.status_code == 200, r.text
    client.cookies.clear()
    for dead in (auth, second):
        assert client.get("/api/auth/me",
                          headers=_headers(dead)).status_code == 401
    assert client.get("/api/auth/me",
                      headers=_headers(other)).status_code == 200


def test_delete_ui_purges_device_caches():
    profile = (_FE / "js/features/settings/preferences_section.js"
               ).read_text(encoding="utf-8")
    # Per-username settings cache must go, or a same-name fresh
    # account hydrates the deleted account's settings.
    assert "sangam:settings-cache:" in profile
    assert "sangam.dictation.words" in profile
    assert "sangam-pinned-chats" in profile


# ------------------------------------------------------------------- speed

def test_lazy_preload_priority_and_per_module_locks():
    from backend import lazy_routes

    order = lazy_routes.preload_order()
    names = [n for n, _ in lazy_routes.LAZY_ROUTE_MODULES]
    assert sorted(order) == sorted(names)
    assert len(order) == len(set(order))
    # First-open auto-fetch modules preload before the long tail.
    head = order[:len(lazy_routes.PRELOAD_PRIORITY)]
    assert head == list(lazy_routes.PRELOAD_PRIORITY)
    for needed in ("notifications_routes", "ambient_routes",
                   "voice_routes", "providers_routes", "models_routes"):
        assert needed in head
    # Concurrent first hits to different modules must not serialise
    # behind one global lock held by the preload thread.
    assert lazy_routes._module_lock("voice_routes") is not \
        lazy_routes._module_lock("ambient_routes")
    assert lazy_routes._module_lock("voice_routes") is \
        lazy_routes._module_lock("voice_routes")
