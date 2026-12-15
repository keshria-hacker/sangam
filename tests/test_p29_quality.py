"""P29-QUALITY — calm, honest startup output (Abhishek laptop photo,
2026-12-15): Sangam was running but looked broken — dozens of
"Tool 'x' already registered, overwriting" warnings, literal "%d"
log lines, a pydantic ``schema`` shadow UserWarning, and no plain
"Sangam is running — open <address>" banner.
"""
from __future__ import annotations

import importlib.util
import logging
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "mainfiles")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
os.environ.setdefault("TEST_MODE", "1")


# ---------------------------------------------------------------------------
# (1) Duplicate tool registrations eliminated at source
# ---------------------------------------------------------------------------

def test_register_builtin_tools_is_exactly_once(caplog):
    from backend.tools.builtin import register_builtin_tools
    from backend.tools.registry import registry

    register_builtin_tools()
    before = registry.list_all()
    assert len(before) == len(set(before)), "duplicate tool names registered"
    for name in ("create_project", "list_goals_tasks", "create_goal",
                 "create_task", "update_task_status", "edit_photo",
                 "extract_web_page", "everyday_tool"):
        assert name in before
    with caplog.at_level(logging.DEBUG):
        register_builtin_tools()
        register_builtin_tools()
    assert "already registered" not in caplog.text
    assert registry.list_all() == before, "re-register changed the tool list"


def test_register_builtin_tools_restores_missing_and_keeps_disabled(caplog):
    """Exactly-once must not break the restore-after-clear contract, and
    must not silently re-enable a tool the user disabled."""
    from backend.tools.builtin import register_builtin_tools
    from backend.tools.registry import registry

    register_builtin_tools()
    assert registry.unregister("diary_write")
    registry.disable("web_search")
    try:
        with caplog.at_level(logging.DEBUG):
            register_builtin_tools()
        assert "already registered" not in caplog.text
        assert registry.get("diary_write") is not None, "missing tool not restored"
        assert registry.is_enabled("web_search") is False, "disabled tool re-enabled"
    finally:
        registry.enable("web_search")
        register_builtin_tools()


def test_initialize_extensions_twice_no_duplicate_warnings(caplog):
    from backend.extensions import initialize_extensions
    from backend.tools.registry import registry

    initialize_extensions()
    before = registry.list_all()
    with caplog.at_level(logging.DEBUG):
        initialize_extensions()
        initialize_extensions()
    assert "already registered" not in caplog.text
    assert registry.list_all() == before


def test_extension_register_identical_manifest_is_idempotent(tmp_path, caplog):
    from backend.extensions import ExtensionKind, ExtensionManifest, ExtensionRegistry

    reg = ExtensionRegistry(state_path=tmp_path / "state.json")
    manifest = ExtensionManifest(
        name="capability:demo", version="1.0.0", kind=ExtensionKind.CAPABILITY,
        description="Demo")
    reg.register(manifest)
    with caplog.at_level(logging.DEBUG):
        reg.register(ExtensionManifest(
            name="capability:demo", version="1.0.0",
            kind=ExtensionKind.CAPABILITY, description="Demo"))
    assert "already registered" not in caplog.text
    assert len(reg.list_all()) == 1
    # A genuinely changed manifest still updates, without a scary warning.
    with caplog.at_level(logging.DEBUG):
        reg.register(ExtensionManifest(
            name="capability:demo", version="1.1.0",
            kind=ExtensionKind.CAPABILITY, description="Demo v2"))
    assert "already registered" not in caplog.text
    assert reg.get("capability:demo").version == "1.1.0"
    assert len(reg.list_all()) == 1


def test_capability_extension_reregister_no_duplicate_warnings(caplog):
    from backend.memory import register_memory_extension
    from backend.skills.packs import register_pack_extensions

    register_memory_extension()
    register_pack_extensions()
    with caplog.at_level(logging.DEBUG):
        assert register_memory_extension() is True
        register_pack_extensions()
    assert "already registered" not in caplog.text


def test_per_tool_registration_is_not_info_noise(caplog):
    """65 'Registered tool: x' INFO lines flood the startup window;
    the summary counts carry the signal, per-item lines are DEBUG."""
    from backend.tools.registry import ToolRegistry
    from backend.tools.schemas import ToolDefinition

    reg = ToolRegistry()
    with caplog.at_level(logging.DEBUG, logger="backend.tools.registry"):
        reg.register(ToolDefinition(name="demo_tool", description="d",
                                    parameters={}))
    noisy = [r for r in caplog.records if r.levelno >= logging.INFO]
    assert noisy == [], [r.getMessage() for r in noisy]


# ---------------------------------------------------------------------------
# (2) No broken %d-style formatting on the loguru logger
# ---------------------------------------------------------------------------

def test_no_percent_style_logging_on_loguru_modules():
    """main.py/auth.py log through loguru ({} formatting); a stdlib
    "%d" call there prints the literal %d and drops the number —
    exactly what the laptop photo showed. Stdlib-logger modules may
    keep % style; loguru modules may not."""
    offenders = []
    for path in (ROOT / "mainfiles" / "backend").rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        if "from loguru import" not in source:
            continue
        for lineno, line in enumerate(source.splitlines(), 1):
            if re.search(r'logger\.\w+\(\s*f?"[^"]*%[dsfr]', line):
                offenders.append(f"{path.relative_to(ROOT).as_posix()}:{lineno}: {line.strip()}")
    assert offenders == []


# ---------------------------------------------------------------------------
# (3) `schema` fields renamed, API contract preserved via alias
# ---------------------------------------------------------------------------

def test_schema_fields_renamed_with_alias_contract():
    from backend.api_routes.artifacts_routes import RegenerateIn
    from backend.api_routes.document_capability_routes import ExtractIn
    from backend.api_routes.output_validation_routes import OutputValidateIn

    for model, payload in (
        (OutputValidateIn, {"output": "{}", "schema": {"type": "object"}}),
        (ExtractIn, {"text": "hi", "schema": {"type": "object"}}),
        (RegenerateIn, {"schema": {"type": "object"}}),
    ):
        assert "schema" not in model.model_fields, model.__name__
        obj = model(**payload)  # external field name still accepted
        assert obj.json_schema == {"type": "object"}
        # OpenAPI / JSON-schema property name is unchanged for clients.
        assert "schema" in model.model_json_schema()["properties"]
        assert model(**obj.model_dump(by_alias=True)).json_schema == {"type": "object"}


def test_importing_schema_route_modules_emits_no_userwarning():
    code = (
        "import backend.api_routes.output_validation_routes\n"
        "import backend.api_routes.document_capability_routes\n"
        "import backend.api_routes.artifacts_routes\n"
        "print('clean')\n"
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "mainfiles")
    proc = subprocess.run(
        [sys.executable, "-W", "error::UserWarning", "-c", code],
        capture_output=True, text=True, cwd=ROOT, env=env, timeout=120,
        check=False)
    assert proc.returncode == 0, proc.stderr[-2000:]
    assert "clean" in proc.stdout
    assert "shadows" not in proc.stderr


# ---------------------------------------------------------------------------
# (4) One clear running banner with the exact address to open
# ---------------------------------------------------------------------------

def test_startup_banner_addresses():
    from backend.main import startup_banner

    # Direct uvicorn, defaults.
    assert "Sangam is running" in startup_banner({})
    assert "http://127.0.0.1:8001" in startup_banner({})
    # Launcher LAN+TLS: bound to all interfaces, user opens loopback https.
    banner = startup_banner({"SANGAM_BOUND_HOST": "0.0.0.0",
                             "SANGAM_BOUND_PORT": "8001", "SANGAM_TLS": "1"})
    assert "https://127.0.0.1:8001" in banner
    # Launcher flow: frontend address is the one to open.
    banner = startup_banner({"SANGAM_OPEN_URL": "http://127.0.0.1:5500",
                             "SANGAM_BOUND_HOST": "127.0.0.1",
                             "SANGAM_TLS": "0"})
    assert "http://127.0.0.1:5500" in banner
    assert "8001" not in banner
    # A specific bound host is shown as-is.
    banner = startup_banner({"SANGAM_BOUND_HOST": "192.168.1.42",
                             "SANGAM_BOUND_PORT": "9000", "SANGAM_TLS": "0"})
    assert "http://192.168.1.42:9000" in banner


def test_banner_printed_not_logged_so_address_is_not_redacted():
    # The log redactor redacts IPv4 in log records; a logged banner
    # would show http://[REDACTED]:8001 (seen in real capture).
    source = (ROOT / "mainfiles" / "backend" / "main.py").read_text(
        encoding="utf-8")
    assert "print(startup_banner()" in source


def test_launcher_passes_open_url_and_port_to_backend():
    spec = importlib.util.spec_from_file_location(
        "start_launcher_p29q", ROOT / "start.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    env = mod.backend_env(lan=False, tls=False)
    assert env["SANGAM_OPEN_URL"] == f"http://127.0.0.1:{mod.FRONTEND_PORT}"
    assert env["SANGAM_BOUND_PORT"] == str(mod.BACKEND_PORT)
    env = mod.backend_env(lan=True, tls=True)
    assert env["SANGAM_TLS"] == "1"
    assert env["SANGAM_BOUND_HOST"] == "0.0.0.0"
