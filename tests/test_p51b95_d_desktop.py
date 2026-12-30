"""P51B95-D: frozen upgrade path — old .env preserved on first open.

Probed defects (existing/old data across rebuild/reinstall):
- Desktop shell left a cp1252 ("ANSI" Notepad) .env untouched, so
  the backend's utf-8-sig dotenv read raised UnicodeDecodeError on
  every start. start.py already rescued cp1252; the shell did not.
- A UTF-16 .env (Notepad "Unicode", PowerShell ``>``) was garbled
  by BOTH launchers: the real MASTER_KEY was not recognised, a new
  key was generated and the file rewritten as mixed garbage, so
  every provider key stored in the database became unreadable.
- The shell generated a rival MASTER_KEY into .env even when the
  environment already supplied one (the environment wins in the
  backend, so the file key would silently take over later).
- A symlinked .env was replaced by a regular file, orphaning the
  target the user had moved/shared.
- start.py read ``MASTER_KEY=" "`` / ``MASTER_KEY= # fill me`` as
  a real key while dotenv reads them empty (encryption silently
  broken); the shell parser already knew.
- The installer silently kept installed data over portable data
  without saying the portable copy was not copied.
"""
import importlib.util
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "mainfiles"))

from desktop import shell  # noqa: E402

KEY = "dGVzdGtleXRlc3RrZXl0ZXN0a2V5dGVzdGtleXRlc3Q="
BODY = f"MASTER_KEY={KEY}\nOPENAI_API_KEY=sk-old\n"


def _start_module():
    spec = importlib.util.spec_from_file_location(
        "sangam_start_p51b95", ROOT / "start.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _backend_reads(path: Path) -> dict:
    """What the backend's utf-8-sig dotenv read sees (must not raise)."""
    from dotenv import dotenv_values

    return dict(dotenv_values(path, encoding="utf-8-sig"))


@pytest.fixture(autouse=True)
def _no_env_key(monkeypatch):
    monkeypatch.delenv("MASTER_KEY", raising=False)


@pytest.mark.parametrize("encoding", ["utf-16", "utf-16-le", "utf-16-be",
                                      "utf-32"])
def test_shell_preserves_utf16_family_env(tmp_path, encoding):
    (tmp_path / ".env").write_bytes(BODY.encode(encoding))
    shell.ensure_master_key(tmp_path, frozen=True)
    assert _backend_reads(tmp_path / ".env") == {
        "MASTER_KEY": KEY, "OPENAI_API_KEY": "sk-old"}
    # Second open is a no-op: the preserved key is stable.
    before = (tmp_path / ".env").read_bytes()
    shell.ensure_master_key(tmp_path, frozen=True)
    assert (tmp_path / ".env").read_bytes() == before


def test_shell_transcodes_cp1252_env(tmp_path):
    body = f"# café\nMASTER_KEY={KEY}\nOPENAI_API_KEY=sk-old\n"
    (tmp_path / ".env").write_bytes(body.encode("cp1252"))
    shell.ensure_master_key(tmp_path, frozen=True)
    values = _backend_reads(tmp_path / ".env")  # raised before
    assert values["MASTER_KEY"] == KEY
    assert values["OPENAI_API_KEY"] == "sk-old"
    assert "café" in (tmp_path / ".env").read_text(encoding="utf-8")


def test_shell_env_key_wins_no_rival_generated(tmp_path, monkeypatch):
    monkeypatch.setenv("MASTER_KEY", KEY)
    (tmp_path / ".env").write_text("MASTER_KEY=\n", encoding="utf-8")
    shell.ensure_master_key(tmp_path, frozen=True)
    assert (tmp_path / ".env").read_text(encoding="utf-8") == "MASTER_KEY=\n"


def test_shell_env_key_still_transcodes_legacy_env(tmp_path, monkeypatch):
    monkeypatch.setenv("MASTER_KEY", KEY)
    (tmp_path / ".env").write_bytes(
        "# café\nOPENAI_API_KEY=sk-old\n".encode("cp1252"))
    shell.ensure_master_key(tmp_path, frozen=True)
    assert _backend_reads(tmp_path / ".env")["OPENAI_API_KEY"] == "sk-old"


def test_shell_writes_through_symlinked_env(tmp_path):
    target = tmp_path / "real.env"
    target.write_text("MASTER_KEY=\nOPENAI_API_KEY=sk-old\n",
                      encoding="utf-8")
    (tmp_path / ".env").symlink_to(target)
    shell.ensure_master_key(tmp_path, frozen=True)
    assert (tmp_path / ".env").is_symlink()
    values = _backend_reads(target)
    assert values["MASTER_KEY"] and values["MASTER_KEY"] != KEY
    assert values["OPENAI_API_KEY"] == "sk-old"


def test_shell_plain_utf8_env_untouched(tmp_path):
    (tmp_path / ".env").write_bytes(BODY.encode("utf-8"))
    shell.ensure_master_key(tmp_path, frozen=True)
    assert (tmp_path / ".env").read_bytes() == BODY.encode("utf-8")


@pytest.mark.parametrize("data", [BODY.encode("utf-16"),
                                  BODY.encode("utf-16-le")])
def test_start_preserves_utf16_env(tmp_path, data):
    start = _start_module()
    (tmp_path / ".env").write_bytes(data)
    start.ENV_FILE = tmp_path / ".env"
    start.ENV_EXAMPLE = tmp_path / ".env.example"
    start.ensure_env_file()
    assert _backend_reads(tmp_path / ".env") == {
        "MASTER_KEY": KEY, "OPENAI_API_KEY": "sk-old"}


@pytest.mark.parametrize("line", ['MASTER_KEY=" "', "MASTER_KEY= # fill me"])
def test_start_empty_key_shapes_generate(tmp_path, line):
    start = _start_module()
    (tmp_path / ".env").write_text(line + "\n", encoding="utf-8")
    start.ENV_FILE = tmp_path / ".env"
    start.ENV_EXAMPLE = tmp_path / ".env.example"
    start.ensure_env_file()
    value = _backend_reads(tmp_path / ".env")["MASTER_KEY"]
    assert value and len(value) >= 40


def test_start_env_key_transcodes_but_never_generates(tmp_path, monkeypatch):
    monkeypatch.setenv("MASTER_KEY", KEY)
    start = _start_module()
    (tmp_path / ".env").write_bytes(
        "# café\nMASTER_KEY=\n".encode("cp1252"))
    start.ENV_FILE = tmp_path / ".env"
    start.ENV_EXAMPLE = tmp_path / ".env.example"
    start.ensure_env_file()
    text = (tmp_path / ".env").read_text(encoding="utf-8")
    assert "café" in text and "MASTER_KEY=\n" in text


def test_start_writes_through_symlinked_env(tmp_path):
    start = _start_module()
    target = tmp_path / "real.env"
    target.write_text("MASTER_KEY=\n", encoding="utf-8")
    (tmp_path / ".env").symlink_to(target)
    start.ENV_FILE = tmp_path / ".env"
    start.ENV_EXAMPLE = tmp_path / ".env.example"
    start.ensure_env_file()
    assert (tmp_path / ".env").is_symlink()
    assert _backend_reads(target)["MASTER_KEY"]


def test_decode_helpers_stay_in_step():
    start = _start_module()
    for raw in (BODY.encode("utf-16"), BODY.encode("utf-16-le"),
                BODY.encode("utf-8"), "# café\n".encode("cp1252"),
                b"\xef\xbb\xbfMASTER_KEY=x\n", b"a\x00b\x00c\n"):
        assert shell._decode_env_bytes(raw) == start._decode_env_bytes(raw)


def test_installer_says_when_portable_data_not_copied():
    src = (ROOT / "desktop" / "install" / "install-sangam.ps1").read_text(
        encoding="utf-8")
    assert "was NOT copied over it" in src
    assert os.name  # pin is textual; Windows run is owner proof
