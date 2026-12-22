"""test_extensibility_settings — custom shortcuts + theme tokens (SG-0175, D-EXT-5/D-EXT-7).

The two JSON-string settings validate their parsed content, mirroring
the frontend modules shared/shortcuts.js and shared/theme_tokens.js:
an invalid map is a 422 on PUT (nothing stored) and resets to '{}' on
read-migration. The frontend schema drift test pins the keys/types.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# --- Test environment (must run before backend imports) ---------------------
ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "mainfiles")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

os.environ["TEST_MODE"] = "1"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:////tmp/sangam_test_ext_settings_{os.getpid()}.db"
from cryptography.fernet import Fernet  # noqa: E402

os.environ.setdefault("MASTER_KEY", Fernet.generate_key().decode())

import pytest  # noqa: E402
from backend.schema_migration import (  # noqa: E402
    _THEME_TOKENS,
    migrate_settings,
    validate_custom_shortcuts,
    validate_custom_theme_tokens,
    validate_settings,
)


# ----------------------------------------------------------------------------
# FIN-1 drift: the Python theme-token table mirrors shared/theme_tokens.js
# ----------------------------------------------------------------------------
def _parse_theme_tokens_js() -> dict[str, str]:
    """name -> kind for every entry in THEME_TOKENS (shared/theme_tokens.js)."""
    import re  # noqa: PLC0415

    text = (ROOT / "mainfiles/frontend/js/shared/theme_tokens.js").read_text(encoding="utf-8")
    entries = re.findall(r"name:\s*'(--[\w-]+)'[^}]*?kind:\s*'(color|length)'", text)
    assert entries, "no THEME_TOKENS entries parsed from theme_tokens.js"
    assert len(entries) == len({n for n, _ in entries}), "duplicate token in theme_tokens.js"
    return dict(entries)


class TestThemeTokenDrift:
    def test_theme_token_table_matches_js(self) -> None:
        """FIN-1: _THEME_TOKENS == THEME_TOKENS in shared/theme_tokens.js.

        The two sides validate the same rules; a token added in JS fails
        loudly here until the Python table is updated (and vice versa).
        """
        js_tokens = _parse_theme_tokens_js()
        assert set(js_tokens) == set(_THEME_TOKENS), (
            f"tokens only in JS: {sorted(set(js_tokens) - set(_THEME_TOKENS))}; "
            f"tokens only in Python: {sorted(set(_THEME_TOKENS) - set(js_tokens))}")
        for name, kind in js_tokens.items():
            assert _THEME_TOKENS[name] == kind, name

    def test_token_count_is_50_grouped(self) -> None:
        """FIN-1 grouped set 13 → 41; P38-CUSTOMIZE → 49; FIX11-UI
        adds --border-control (field boundary) → 50, both sides."""
        assert len(_THEME_TOKENS) == 50
        assert len(_parse_theme_tokens_js()) == 50


# ----------------------------------------------------------------------------
# customShortcuts content validation (mirrors shared/shortcuts.js)
# ----------------------------------------------------------------------------
class TestValidateCustomShortcuts:
    def test_empty_map_and_empty_string_valid(self) -> None:
        assert validate_custom_shortcuts("{}") is True
        assert validate_custom_shortcuts("") is False  # not JSON

    @pytest.mark.parametrize("binding", [
        "ctrl+k", "ctrl+shift+t", "alt+w", "ctrl+,", "/", "f5", "ctrl+f12",
        "shift+f1", "ctrl+alt+shift+x", "meta+k",  # meta is an alias for ctrl
    ])
    def test_valid_bindings(self, binding: str) -> None:
        assert validate_custom_shortcuts(json.dumps({"toggle-theme": binding})) is True

    @pytest.mark.parametrize("binding", [
        "k",            # single letter without a modifier hijacks typing
        "ctrl+",        # missing key
        "ctrl+shift",   # modifiers only, no key
        "ctrl+enter",   # named keys other than f-keys are not accepted
        "ctrl+space",
        "ctrl+shift+w",  # browser-reserved
        "ctrl+w", "ctrl+t", "ctrl+n", "ctrl+q",
        "meta+w",        # meta aliases to ctrl, so this is ctrl+w
        "ctrl+ctrl+k",  # repeated modifier
        "ctrl+ctrl",    # repeated modifier, no key
        "cmd+k",        # unknown modifier
        "ctrl+shift+alt+meta+k",  # too many modifiers (4)
        "", 42, None, ["ctrl+k"],
    ])
    def test_invalid_bindings(self, binding) -> None:
        assert validate_custom_shortcuts(json.dumps({"toggle-theme": binding})) is False

    def test_unknown_action_rejected(self) -> None:
        assert validate_custom_shortcuts(json.dumps({"explode": "ctrl+k"})) is False

    def test_duplicate_binding_rejected(self) -> None:
        assert validate_custom_shortcuts(
            json.dumps({"toggle-theme": "ctrl+shift+y", "new-chat": "ctrl+shift+y"})) is False
        # meta+k normalizes to ctrl+k, so it collides with ctrl+k.
        assert validate_custom_shortcuts(
            json.dumps({"toggle-theme": "meta+k", "new-chat": "ctrl+k"})) is False

    def test_not_json_or_not_object(self) -> None:
        assert validate_custom_shortcuts("not json") is False
        assert validate_custom_shortcuts('["ctrl+k"]') is False
        assert validate_custom_shortcuts(42) is False
        assert validate_custom_shortcuts(None) is False

    def test_full_valid_map(self) -> None:
        assert validate_custom_shortcuts(json.dumps({
            "toggle-theme": "ctrl+shift+y",
            "new-chat": "ctrl+alt+n",
            "focus-composer": "f2",
        })) is True


# ----------------------------------------------------------------------------
# customThemeTokens content validation (mirrors shared/theme_tokens.js)
# ----------------------------------------------------------------------------
class TestValidateCustomThemeTokens:
    def test_empty_map_valid(self) -> None:
        assert validate_custom_theme_tokens("{}") is True

    @pytest.mark.parametrize("value", [
        "#96501A", "#abc", "#11223344", "rgb(150, 80, 26)",
        "rgba(150,80,26,0.5)", "rgba(1, 2, 3)", "hsl(25, 70%, 35%)", "hsla(25, 70%, 35%, 0.5)",
    ])
    def test_valid_colors(self, value: str) -> None:
        assert validate_custom_theme_tokens(json.dumps({"--accent": value})) is True

    @pytest.mark.parametrize("value", [
        "red",            # named colors are not accepted
        "#12", "#gggggg", "rgb(300, 0, 0)", "rgb(1, 2)", "rgb(1,2,3,0.5)",
        "hsl(400, 50%, 50%)", "hsl(10, 150%, 50%)",
        "hsl(10, 50%, 150%)", "", 42, None,
    ])
    def test_invalid_colors(self, value) -> None:
        assert validate_custom_theme_tokens(json.dumps({"--accent": value})) is False

    @pytest.mark.parametrize("value", ["0px", "14px", "64px", "65px", "999px", "1.5rem", "4rem", "0rem"])
    def test_valid_lengths(self, value: str) -> None:
        assert validate_custom_theme_tokens(json.dumps({"--radius-md": value})) is True

    @pytest.mark.parametrize("value", ["1000px", "63rem", "14", "1em", "-2px", "14pt"])
    def test_invalid_lengths(self, value: str) -> None:
        assert validate_custom_theme_tokens(json.dumps({"--radius-md": value})) is False

    def test_unknown_token_rejected(self) -> None:
        assert validate_custom_theme_tokens(json.dumps({"--nope": "#fff"})) is False

    def test_wrong_kind_rejected(self) -> None:
        assert validate_custom_theme_tokens(json.dumps({"--accent": "14px"})) is False
        assert validate_custom_theme_tokens(json.dumps({"--radius-md": "#fff"})) is False

    def test_not_json_or_not_object(self) -> None:
        assert validate_custom_theme_tokens("nope") is False
        assert validate_custom_theme_tokens('["--accent"]') is False

    # FIN-1 (D-FIN-1-1): the 28 new tokens validate with the same rules.
    @pytest.mark.parametrize("name", [
        "--bg-elevated-3", "--bg-hover", "--bg-active",
        "--text-disabled", "--border-soft",
        "--success", "--success-soft", "--warning", "--warning-soft",
        "--danger", "--danger-soft", "--info", "--info-soft",
        "--reasoning", "--reasoning-soft",
        "--code-block-bg", "--code-block-border-hover",
        "--code-block-header-bg", "--code-block-header-border",
        "--code-block-btn-hover-bg",
    ])
    def test_new_color_tokens_accept_colors(self, name: str) -> None:
        assert validate_custom_theme_tokens(json.dumps({name: "#1E7D2D"})) is True
        assert validate_custom_theme_tokens(json.dumps({name: "14px"})) is False

    @pytest.mark.parametrize("name", [
        "--radius-xs", "--radius-sm", "--radius-lg", "--radius-xl",
        "--radius-4", "--radius-10", "--radius-12", "--radius-pill",
    ])
    def test_new_radius_tokens_accept_lengths(self, name: str) -> None:
        assert validate_custom_theme_tokens(json.dumps({name: "10px"})) is True
        assert validate_custom_theme_tokens(json.dumps({name: "#fff"})) is False

    def test_old_tokens_unchanged(self) -> None:
        """FIN-1 (D-FIN-1-4): the original 13 tokens keep their rules."""
        old = {
            "--accent": "#2F6FB3", "--accent-soft": "#7A4212",
            "--on-accent": "#FFF9F0", "--bg-base": "#F4F1EA",
            "--bg-surface": "#F8F6F1", "--bg-elevated": "#FBFAF6",
            "--bg-elevated-2": "#E8E2D3", "--text-primary": "#201D17",
            "--text-secondary": "#5F594F", "--text-tertiary": "#5F594D",
            "--border": "#E3DED1", "--border-strong": "#CFC5B4",
            "--radius-md": "14px",
        }
        assert validate_custom_theme_tokens(json.dumps(old)) is True

    def test_full_50_token_map_valid(self) -> None:
        full = {name: ("10px" if kind == "length" else "#112233")
                for name, kind in _THEME_TOKENS.items()}
        assert len(full) == 50
        assert validate_custom_theme_tokens(json.dumps(full)) is True


# ----------------------------------------------------------------------------
# Settings pipeline: validate_settings + migrate_settings
# ----------------------------------------------------------------------------
class TestSettingsPipeline:
    def test_valid_maps_pass_validate_settings(self) -> None:
        errors = validate_settings({
            "customShortcuts": json.dumps({"toggle-theme": "ctrl+shift+y"}),
            "customThemeTokens": json.dumps({"--accent": "#2F6FB3"}),
        })
        assert errors == []

    def test_invalid_maps_listed_as_errors(self) -> None:
        errors = validate_settings({
            "customShortcuts": json.dumps({"toggle-theme": "ctrl+w"}),
            "customThemeTokens": json.dumps({"--accent": "red"}),
        })
        assert errors == ["customShortcuts", "customThemeTokens"]

    def test_migrate_resets_invalid_maps_to_default(self) -> None:
        migrated, report = migrate_settings({
            "customShortcuts": json.dumps({"toggle-theme": "k"}),
            "customThemeTokens": "not json",
            "theme": "light",
        })
        assert migrated["customShortcuts"] == "{}"
        assert migrated["customThemeTokens"] == "{}"
        assert migrated["theme"] == "light"
        assert set(report["reset_keys"]) == {"customShortcuts", "customThemeTokens"}


# ----------------------------------------------------------------------------
# HTTP: PUT /user/settings 422s invalid maps, stores valid ones
# ----------------------------------------------------------------------------
class TestExtensibilitySettingsApi:
    PROD_DB_MARKER = "history/sangam.db"

    @pytest.fixture
    def api_client(self, tmp_path):
        from backend.config import settings  # noqa: PLC0415
        from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: PLC0415
        from backend.extensions.registry import extensions as _ext  # noqa: PLC0415
        from backend.main import create_app  # noqa: PLC0415
        from fastapi.testclient import TestClient  # noqa: PLC0415

        settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp_path}/test.db"
        assert self.PROD_DB_MARKER not in str(settings.DATABASE_URL), "SAFETY ABORT"
        reset_engine_for_testing()
        _ext.state_path = tmp_path / "extensions_state.json"

        import asyncio  # noqa: PLC0415

        async def _create_all():
            engine = get_engine()
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

        asyncio.run(_create_all())

        app = create_app()
        with TestClient(app) as client:
            yield client

    @staticmethod
    def _auth_headers(client) -> dict[str, str]:
        creds = {"username": "ext_settings_user", "password": "StrongPass123!"}
        resp = client.post("/api/auth/register", json=creds)
        if resp.status_code == 201:
            data = resp.json()
        else:
            resp = client.post("/api/auth/login", json=creds)
            assert resp.status_code == 200, resp.text
            data = resp.json()
        return {
            "Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"],
        }

    def test_put_valid_shortcuts_stores_them(self, api_client) -> None:
        headers = self._auth_headers(api_client)
        resp = api_client.put("/api/user/settings", json={
            "settings": {"customShortcuts": json.dumps({"toggle-theme": "ctrl+shift+y"})},
        }, headers=headers)
        assert resp.status_code == 200, resp.text
        stored = api_client.get("/api/user/settings", headers=headers).json()["settings"]
        assert stored["customShortcuts"] == json.dumps({"toggle-theme": "ctrl+shift+y"})

    def test_put_invalid_shortcuts_422_and_nothing_stored(self, api_client) -> None:
        headers = self._auth_headers(api_client)
        resp = api_client.put("/api/user/settings", json={
            "settings": {"customShortcuts": json.dumps({"toggle-theme": "ctrl+w"})},
        }, headers=headers)
        assert resp.status_code == 422, resp.text
        stored = api_client.get("/api/user/settings", headers=headers).json()["settings"]
        assert "customShortcuts" not in stored

    def test_put_valid_theme_tokens_stores_them(self, api_client) -> None:
        headers = self._auth_headers(api_client)
        resp = api_client.put("/api/user/settings", json={
            "settings": {"customThemeTokens": json.dumps({"--accent": "#2F6FB3", "--radius-md": "10px"})},
        }, headers=headers)
        assert resp.status_code == 200, resp.text
        stored = api_client.get("/api/user/settings", headers=headers).json()["settings"]
        assert stored["customThemeTokens"] == json.dumps({"--accent": "#2F6FB3", "--radius-md": "10px"})

    def test_put_invalid_theme_tokens_422_and_nothing_stored(self, api_client) -> None:
        headers = self._auth_headers(api_client)
        resp = api_client.put("/api/user/settings", json={
            "settings": {"customThemeTokens": json.dumps({"--accent": "red"})},
        }, headers=headers)
        assert resp.status_code == 422, resp.text
        stored = api_client.get("/api/user/settings", headers=headers).json()["settings"]
        assert "customThemeTokens" not in stored

    def test_put_new_fin1_tokens_stores_them(self, api_client) -> None:
        """FIN-1: the 28 new tokens pass the same PUT validation."""
        headers = self._auth_headers(api_client)
        tokens = {"--bg-elevated-3": "#DED7C8", "--text-disabled": "#827A6D",
                  "--success-soft": "rgba(30,125,45,.13)",
                  "--code-block-bg": "#F0EDE6", "--radius-pill": "999px"}
        resp = api_client.put("/api/user/settings", json={
            "settings": {"customThemeTokens": json.dumps(tokens)},
        }, headers=headers)
        assert resp.status_code == 200, resp.text
        stored = api_client.get("/api/user/settings", headers=headers).json()["settings"]
        assert stored["customThemeTokens"] == json.dumps(tokens)

    def test_put_unknown_fin1_token_422(self, api_client) -> None:
        """FIN-1: a token outside the 50 (e.g. the syntax palette) is refused."""
        headers = self._auth_headers(api_client)
        resp = api_client.put("/api/user/settings", json={
            "settings": {"customThemeTokens": json.dumps({"--hljs-keyword": "#d73a49"})},
        }, headers=headers)
        assert resp.status_code == 422, resp.text

    def test_put_duplicate_shortcuts_422(self, api_client) -> None:
        headers = self._auth_headers(api_client)
        resp = api_client.put("/api/user/settings", json={
            "settings": {"customShortcuts": json.dumps({
                "toggle-theme": "ctrl+shift+y", "new-chat": "ctrl+shift+y"})},
        }, headers=headers)
        assert resp.status_code == 422, resp.text
