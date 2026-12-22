"""Phase 51 batch 22 agent D: desktop/frozen depth.

NEW defects found by probe and fixed this batch:

1. Spec destination spellings: batch 21 normalised names for
   MATCHING, but the destination kept the raw spelling, so
   innocent-looking files still bundled in forms Windows cannot
   copy faithfully — "assets/logo.png::$DATA" (alternate stream),
   "logo2.png " / "logo3.png." (trailing space/dot, stripped on
   copy and colliding with the real file), "assets/CON.png" /
   "aux.txt" / "com1.png" (reserved device names), "js /app.js",
   a shipped-skill "notes.md::$DATA", and a Linux backslash name
   ("..\\..\\evil.png") whose destination traverses out of
   _internal on Windows. Case/Unicode-variant duplicates
   ("Assets/LOGO.PNG" beside "assets/logo.png") also bundled
   both, colliding in COLLECT. The spec now refuses unsafe
   destination spellings and duplicate resolved destinations
   (tree and collected package data alike).

2. Frozen backend_env honoured RELATIVE store overrides: a
   leftover "UPLOAD_DIR=uploads" (web mode) or a relative sqlite
   DATABASE_URL resolved under the frozen backend's working
   folder — the program folder — so user data was lost when the
   folder was replaced on update. Absolute paths (and
   non-sqlite / in-memory DATABASE_URLs) are honoured as set;
   relative ones keep their name, anchored inside SangamData.
   A stale PYTHONPATH/PYTHONHOME also inherited into the frozen
   child, where an old checkout could shadow the bundled code;
   both are stripped frozen (checkout behaviour unchanged).

3. open_external with the app port not yet recorded opened
   loopback links in the browser; unknown port now refuses
   every own-machine host.

Frozen Linux first-open proof is in
docs/planning/phase51/P51B22-D.md. Windows GUI/taskbar cannot
run in this VM; the owner's rebuild is the proof.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from desktop.shell import WindowBridge, backend_env  # noqa: E402


def _tree_datas():
    spec = (_ROOT / "desktop" / "Sangam.spec").read_text(encoding="utf-8")
    ns: dict = {"Path": Path}
    exec(spec[spec.index("_NEVER_BUNDLE = {"):  # noqa: S102
              spec.index("datas = _tree_datas")], ns)
    return ns["_tree_datas"]


def _plant(root: Path, rels) -> None:
    for rel in rels:
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x", encoding="utf-8")


def test_unsafe_destination_spellings_never_bundle(tmp_path):
    frontend = tmp_path / "frontend"
    _plant(frontend, [
        "index.html", "assets/logo.png", "js/app.js",
        # bundled before this batch
        "assets/logo.png::$DATA", "assets/logo2.png ",
        "assets/logo3.png.", "assets/CON.png", "assets/aux.txt",
        "assets/com1.png", "assets/lpt9.txt", "assets/prn.css",
        "js /app.js", "css/app.css:stream", "..\\..\\evil.png",
        "assets\\evil.png",
    ])
    got = {str(Path(s).relative_to(frontend))
           for s, _ in _tree_datas()(frontend, "frontend")}
    assert got == {"index.html", str(Path("assets/logo.png")),
                   str(Path("js/app.js"))}

    config = tmp_path / "config"
    _plant(config, [
        "providers.yaml", "skills/api-design/SKILL.md",
        "skills/api-design/notes.md::$DATA",
        "skills/api-design/CON.md",
        "skills/api-design/notes2.md ",
        "skills/api-design/..\\..\\evil.md",
    ])
    got = {str(Path(s).relative_to(config))
           for s, _ in _tree_datas()(config, "config")}
    assert got == {"providers.yaml",
                   str(Path("skills/api-design/SKILL.md"))}


def test_duplicate_resolved_destination_bundles_once(tmp_path):
    frontend = tmp_path / "frontend"
    _plant(frontend, [
        "assets/logo.png", "Assets/LOGO.PNG",
        "css/app.css", "css/APP.CSS",
        "js/caf\u00e9.js", "js/cafe\u0301.js",  # NFC vs NFD
    ])
    got = [str(Path(s).relative_to(frontend))
           for s, _ in _tree_datas()(frontend, "frontend")]
    assert len(got) == 3, got
    # The canonical (tracked-shape) spelling wins: plain sorted
    # order put Assets/LOGO.PNG first and dropped the shipped
    # assets/logo.png as the duplicate.
    assert str(Path("assets/logo.png")) in got
    assert str(Path("css/app.css")) in got
    assert "js/caf\u00e9.js" in got


def test_clean_tree_bundles_exactly_the_tracked_files():
    if not (_ROOT / ".git").exists():
        return  # ZIP copy: no git to compare against
    tracked = set(subprocess.check_output(
        ["git", "ls-files", "mainfiles/frontend", "mainfiles/config"],
        cwd=_ROOT, text=True).splitlines())
    if not tracked:
        return
    tree_datas = _tree_datas()
    got = set()
    for dest in ("frontend", "config"):
        for src, _ in tree_datas(_ROOT / "mainfiles" / dest, dest):
            got.add(str(Path(src).relative_to(_ROOT)))
    assert got == tracked


def test_frozen_env_relative_overrides_get_sangamdata(tmp_path):
    env = backend_env(
        tmp_path, host="127.0.0.1", port=8001, frozen=True,
        base_env={
            "PYTHONPATH": "/old/sangam/mainfiles",
            "PYTHONHOME": "/old/python",
            "UPLOAD_DIR": "uploads",
            "WORKSPACE_ROOT": "./workspace",
            "SANGAM_LOG_DIR": "~/logs",
            "CHROMA_DB_PATH": "%APPDATA%\\sangam\\chroma",
            "DATABASE_URL": "sqlite+aiosqlite:///history/sangam.db",
            "LOCAL_MODELS_DIR": "/data/models",  # absolute: honoured
        },
    )
    data = tmp_path / "SangamData"
    assert "PYTHONPATH" not in env
    assert "PYTHONHOME" not in env
    assert env["UPLOAD_DIR"] == str(data / "uploads")
    assert env["WORKSPACE_ROOT"] == str(data / "workspace")
    assert env["SANGAM_LOG_DIR"] == str(data / "logs")
    assert env["CHROMA_DB_PATH"] == str(data / ".chromadb")
    assert env["DATABASE_URL"].endswith("/SangamData/history/sangam.db")
    assert env["LOCAL_MODELS_DIR"] == "/data/models"
    # A relative custom name is kept, anchored in SangamData;
    # one that climbs out falls back to the default home.
    env = backend_env(tmp_path, host="127.0.0.1", port=8001, frozen=True,
                      base_env={"UPLOAD_DIR": "my-uploads",
                                "WORKSPACE_ROOT": "../elsewhere"})
    assert env["UPLOAD_DIR"] == str(data / "my-uploads")
    assert env["WORKSPACE_ROOT"] == str(data / "workspace")


def test_frozen_env_real_database_urls_are_honoured(tmp_path):
    for url in (
        "sqlite+aiosqlite:////data/sangam.db",
        "sqlite+aiosqlite:///C:/data/sangam.db",
        "sqlite+aiosqlite:///:memory:",
        "postgresql+asyncpg://db.example/sangam",
    ):
        env = backend_env(tmp_path, host="127.0.0.1", port=8001,
                          frozen=True, base_env={"DATABASE_URL": url})
        assert env["DATABASE_URL"] == url, url
    # Checkout keeps the PYTHONPATH prepend (web parity).
    env = backend_env(tmp_path, host="127.0.0.1", port=8001,
                      frozen=False, base_env={"PYTHONPATH": "/elsewhere"})
    assert env["PYTHONPATH"].startswith(str(tmp_path / "mainfiles"))


def test_open_external_unknown_app_port_refuses_own_machine():
    opened = []
    bridge = WindowBridge(opener=lambda u: opened.append(u) or True)
    assert bridge.app_port is None
    assert bridge.open_external("http://127.0.0.1:8001/") is False
    assert bridge.open_external("http://localhost:3000/") is False
    assert bridge.open_external("https://example.com/") is True
    # Once the port is known, another local service is legitimate.
    bridge.app_port = 8001
    assert bridge.open_external("http://localhost:3000/") is True
    assert bridge.open_external("http://localhost:8001/") is False
