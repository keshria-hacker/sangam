"""test_extension_contract — the versioned extension contract (SG-0172, D-EXT-1–D-EXT-3).

The contract module allowlists the public import surface; the guard test
AST-scans the shipped example extension and fails if it uses a hidden
internal import. The example registers, lists, and toggles end to end.
"""
from __future__ import annotations

import ast
import importlib
import os
import sys
from pathlib import Path

# --- Test environment (must run before backend imports) ---------------------
ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "mainfiles")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

os.environ["TEST_MODE"] = "1"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:////tmp/sangam_test_ext_contract_{os.getpid()}.db"
from cryptography.fernet import Fernet  # noqa: E402

os.environ.setdefault("MASTER_KEY", Fernet.generate_key().decode())

import pytest  # noqa: E402
from backend.extensions.contract import (  # noqa: E402
    CONTRACT_VERSION,
    PUBLIC_SURFACE,
    is_public_import,
)
from backend.extensions.examples import hello_extension  # noqa: E402
from backend.extensions.manifest import SEMVER_RE  # noqa: E402
from backend.extensions.registry import ExtensionRegistry  # noqa: E402
from backend.tools.registry import ToolRegistry  # noqa: E402

EXAMPLE_PATH = ROOT / "mainfiles/backend/extensions/examples/hello_extension.py"


def _backend_imports(path: Path) -> set[str]:
    """Every ``backend.*`` module imported by the file (AST, no execution)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("backend."):
                    modules.add(alias.name)
        elif (
            isinstance(node, ast.ImportFrom)
            and node.module
            and node.module.startswith("backend.")
        ):
            modules.add(node.module)
    return modules


class TestContractSurface:
    def test_contract_version_is_valid_semver(self) -> None:
        assert SEMVER_RE.match(CONTRACT_VERSION)

    def test_public_surface_roots_are_importable(self) -> None:
        for root in PUBLIC_SURFACE:
            module = importlib.import_module(root)
            assert module is not None

    def test_is_public_import(self) -> None:
        assert is_public_import("backend.extensions")
        assert is_public_import("backend.extensions.manifest")
        assert is_public_import("backend.extensions.contract")
        assert is_public_import("backend.contracts")
        assert is_public_import("backend.tools.schemas")
        assert is_public_import("backend.tools.registry")
        assert is_public_import("backend.skills.registry")
        assert is_public_import("backend.feature_flags")
        # Internal modules are not public, whatever they contain.
        assert not is_public_import("backend.llm")
        assert not is_public_import("backend.auth")
        assert not is_public_import("backend.database")
        assert not is_public_import("backend.api_routes.settings_routes")
        assert not is_public_import("backend.tools.builtin")
        assert not is_public_import("os")


class TestExampleGuard:
    def test_example_uses_only_the_public_surface(self) -> None:
        """The guard: fails if the example uses a hidden internal import."""
        imports = _backend_imports(EXAMPLE_PATH)
        assert imports, "example imports nothing from backend.* — unexpected"
        hidden = sorted(m for m in imports if not is_public_import(m))
        assert hidden == [], f"example uses hidden internal imports: {hidden}"

    def test_example_package_init_uses_only_the_public_surface(self) -> None:
        init_path = EXAMPLE_PATH.parent / "__init__.py"
        imports = _backend_imports(init_path)
        hidden = sorted(m for m in imports if not is_public_import(m))
        assert hidden == [], f"examples/__init__ uses hidden imports: {hidden}"

    def test_example_manifest_version_is_the_contract_version(self) -> None:
        assert hello_extension.MANIFEST.version == CONTRACT_VERSION
        assert hello_extension.MANIFEST.name == "tool:hello_extension"

    def test_example_handler_is_pure(self) -> None:
        assert hello_extension.hello() == "Hello from the Sangam extension contract!"
        assert hello_extension.TOOL.read_only is True
        assert hello_extension.TOOL.safety_level == "safe"


class TestExampleRegistration:
    def test_register_into_isolated_registries(self, tmp_path: Path) -> None:
        tools = ToolRegistry()
        extensions = ExtensionRegistry()
        extensions.state_path = tmp_path / "extensions_state.json"
        manifest = hello_extension.register_example(tools, extensions)
        assert manifest is not None
        assert manifest.name == "tool:hello_extension"
        assert tools.get("hello_extension") is hello_extension.TOOL
        assert extensions.get("tool:hello_extension") is not None
        assert extensions.is_enabled("tool:hello_extension") is True
        assert extensions.disable("tool:hello_extension") is True
        assert extensions.is_enabled("tool:hello_extension") is False
        assert extensions.enable("tool:hello_extension") is True

    def test_register_is_idempotent(self, tmp_path: Path) -> None:
        tools = ToolRegistry()
        extensions = ExtensionRegistry()
        extensions.state_path = tmp_path / "extensions_state.json"
        first = hello_extension.register_example(tools, extensions)
        second = hello_extension.register_example(tools, extensions)
        assert first.name == second.name == "tool:hello_extension"
        assert len(extensions.list_all()) == 1


# ----------------------------------------------------------------------------
# HTTP API: the example lists and toggles through GET /extensions
# ----------------------------------------------------------------------------
class TestExampleApi:
    PROD_DB_MARKER = "history/sangam.db"

    @pytest.fixture
    def api_client(self, tmp_path):
        from backend.config import settings  # noqa: PLC0415
        from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: PLC0415
        from backend.extensions.registry import extensions as _ext  # noqa: PLC0415
        from backend.main import create_app  # noqa: PLC0415
        from backend.tools.registry import registry as tool_registry  # noqa: PLC0415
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
        # Register the example through the public surface only, before the
        # first request seeds the extension registry.
        manifest = hello_extension.register_example(tool_registry, _ext)
        assert manifest is not None
        try:
            with TestClient(app) as client:
                yield client
        finally:
            tool_registry.unregister("hello_extension")
            _ext.unregister("tool:hello_extension")

    @staticmethod
    def _auth_headers(client) -> dict[str, str]:
        creds = {"username": "ext_contract_user", "password": "StrongPass123!"}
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

    def test_example_listed_with_contract_version(self, api_client) -> None:
        headers = self._auth_headers(api_client)
        resp = api_client.get("/api/extensions", headers=headers)
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["contract_version"] == CONTRACT_VERSION
        by_name = {e["name"]: e for e in data["extensions"]}
        assert "tool:hello_extension" in by_name
        entry = by_name["tool:hello_extension"]
        assert entry["kind"] == "tool"
        assert entry["version"] == CONTRACT_VERSION
        assert entry["enabled"] is True

    def test_example_toggle_roundtrip(self, api_client) -> None:
        headers = self._auth_headers(api_client)
        resp = api_client.post(
            "/api/extensions/tool:hello_extension/disable", headers=headers
        )
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"name": "tool:hello_extension", "enabled": False}
        resp = api_client.post(
            "/api/extensions/tool:hello_extension/enable", headers=headers
        )
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"name": "tool:hello_extension", "enabled": True}
