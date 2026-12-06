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
    migrate_settings,
    validate_custom_shortcuts,
    validate_custom_theme_tokens,
    validate_settings,
)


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

    @pytest.mark.parametrize("value", ["0px", "14px", "64px", "1.5rem", "4rem", "0rem"])
    def test_valid_lengths(self, value: str) -> None:
        assert validate_custom_theme_tokens(json.dumps({"--radius-md": value})) is True

    @pytest.mark.parametrize("value", ["65px", "4.5rem", "14", "1em", "-2px", "14pt"])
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

    def test_put_duplicate_shortcuts_422(self, api_client) -> None:
        headers = self._auth_headers(api_client)
        resp = api_client.put("/api/user/settings", json={
            "settings": {"customShortcuts": json.dumps({
                "toggle-theme": "ctrl+shift+y", "new-chat": "ctrl+shift+y"})},
        }, headers=headers)
        assert resp.status_code == 422, resp.text
