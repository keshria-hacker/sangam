"""Phase 51 batch 11 agent D: desktop/taskbar/structure.

NEW defects found by execution and fixed this batch:
1. Frozen build: user stores whose defaults are BASE_DIR/... or
   config/... (extension state, gateway endpoint, setup-preset
   undo, skill pack state/pins, skills lock, skill drafts,
   instincts, default backups, app log) had no env redirect, so
   they wrote into _internal — the program folder — and were lost
   on update / failed read-only. Each module now honours an env
   override and the shell points them all at SangamData. The spec
   also bundled user-local skill pins/lock/drafts/backups when
   present on the build machine.
2. Hard 860x560 window minimum exceeded small/high-scaling
   screens (1366x768 at 175% = ~780x439 logical), forcing the
   minimize/maximize/close controls off-screen.
3. open_external opened Sangam in the browser via wildcard-DNS
   names embedding loopback (127.0.0.1.nip.io, 127-0-0-1.sslip.io,
   lvh.me) on Sangam's port.

Taskbar icon: measured enlarged inner logo kept as-is (16px ink
14x14 fill .88, 24px 21x22, 32px 28x30, 48px 40x44); no icon fix
needed. Windows GUI cannot run in this VM; owner's rebuilt .exe
is the proof.
"""

from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from desktop import shell  # noqa: E402
from desktop.titlebar import TITLEBAR_JS  # noqa: E402

_NEW_ENV = {
    "SANGAM_EXTENSIONS_STATE_PATH": "extensions_state.json",
    "SANGAM_GATEWAY_CONFIG_PATH": "gateway.json",
    "SANGAM_SETUP_PRESETS_PATH": "setup_presets.json",
    "SANGAM_SKILL_PACK_STATE_PATH": "config/skills/.pack_state.json",
    "SANGAM_SKILL_PACKS_LOCK_PATH": "config/skills/packs-lock.json",
    "SANGAM_SKILLS_LOCK_PATH": "config/skills/skills-lock.json",
    "SANGAM_SKILL_DRAFTS_ROOT": "config/skill-drafts",
    "SANGAM_INSTINCTS_PATH": "instincts.json",
    "SANGAM_BACKUP_DIR": "history/backups",
    "SANGAM_LOG_DIR": "logs",
}


def test_frozen_env_redirects_every_user_store_to_sangamdata(tmp_path):
    root = tmp_path / "SangamApp"
    env = shell.backend_env(root, host="127.0.0.1", port=8001,
                            frozen=True, base_env={})
    data = root / "SangamData"
    for key, rel in _NEW_ENV.items():
        assert env[key] == str(data / rel), key
    # A real user override still wins; empty does not.
    env2 = shell.backend_env(root, host="127.0.0.1", port=8001, frozen=True,
                             base_env={"SANGAM_BACKUP_DIR": "/elsewhere",
                                       "SANGAM_LOG_DIR": "  "})
    assert env2["SANGAM_BACKUP_DIR"] == "/elsewhere"
    assert env2["SANGAM_LOG_DIR"] == str(data / "logs")
    # Checkout mode must not redirect (data stays where start.py puts it).
    env3 = shell.backend_env(root, host="127.0.0.1", port=8001,
                             frozen=False, base_env={})
    for key in _NEW_ENV:
        assert key not in env3, key


def test_backend_modules_honour_the_env_overrides(tmp_path):
    """Import the store modules fresh with the env set (as the frozen
    backend child sees it) and check every path lands in SangamData."""
    data = tmp_path / "SangamData"
    child_env = {
        **os.environ,
        "TEST_MODE": "1",
        "PYTHONPATH": str(_ROOT / "mainfiles"),
        **{k: str(data / rel) for k, rel in _NEW_ENV.items()},
    }
    code = (
        "import json\n"
        "from backend.extensions.registry import DEFAULT_STATE_PATH\n"
        "from backend.gateway_config import _CONFIG_PATH\n"
        "from backend.setup_presets import STORE_PATH\n"
        "from backend.skills.packs import PACK_STATE_FILE, PACKS_LOCK_FILE\n"
        "from backend.skills.verify import LOCK_FILE\n"
        "from backend.instincts import _PATH\n"
        "from backend.backup_jobs import default_destination\n"
        "from backend.api_routes.skills_v2_routes import _skill_drafts_root\n"
        "print(json.dumps([str(p) for p in (DEFAULT_STATE_PATH, _CONFIG_PATH,"
        " STORE_PATH, PACK_STATE_FILE, PACKS_LOCK_FILE, LOCK_FILE, _PATH,"
        " default_destination(), _skill_drafts_root())]))\n"
    )
    out = subprocess.run([sys.executable, "-c", code], cwd=_ROOT,
                         env=child_env, capture_output=True, text=True,
                         timeout=120, check=False)
    assert out.returncode == 0, out.stderr[-2000:]
    paths = json.loads(out.stdout.strip().splitlines()[-1])
    expected = [str(data / _NEW_ENV[k]) for k in (
        "SANGAM_EXTENSIONS_STATE_PATH", "SANGAM_GATEWAY_CONFIG_PATH",
        "SANGAM_SETUP_PRESETS_PATH", "SANGAM_SKILL_PACK_STATE_PATH",
        "SANGAM_SKILL_PACKS_LOCK_PATH", "SANGAM_SKILLS_LOCK_PATH",
        "SANGAM_INSTINCTS_PATH", "SANGAM_BACKUP_DIR",
        "SANGAM_SKILL_DRAFTS_ROOT")]
    assert paths == expected


def test_spec_never_bundles_user_local_skill_files():
    spec = (_ROOT / "desktop" / "Sangam.spec").read_text(encoding="utf-8")
    for blocked in ("config/skills/packs-lock.json",
                    "config/skills/skills-lock.json",
                    "config/skill-drafts", "config/skill-backups",
                    "config/lan-cert", "config/lan-enabled"):
        assert blocked in spec, blocked


def test_min_size_fits_small_high_scaling_screen():
    # 1366x768 at 175% scaling, and a standard screen.
    assert shell.effective_min_size([(0, 0, 780, 439)]) == (780, 439)
    assert shell.effective_min_size([(0, 0, 1920, 1080)]) == (860, 560)
    assert shell.effective_min_size([]) == (860, 560)
    assert shell.effective_min_size([(0, 0, 780, 439), (780, 0, 1920, 1080)]) \
        == (860, 560)
    # Bridge resize honours the effective minimum, not the hard one.
    bridge = shell.WindowBridge(opener=lambda _u: True)
    bridge.min_width, bridge.min_height = shell.effective_min_size(
        [(0, 0, 780, 439)])

    class FakeWindow:
        def __init__(self):
            self.moved = self.resized = None

        def move(self, x, y):
            self.moved = (x, y)

        def resize(self, w, h):
            self.resized = (w, h)

    bridge.bind(FakeWindow())
    assert bridge.resize_to(700, 400, 0, 0, direction="se")
    assert bridge.window.resized == (780, 439)
    # main() wires the effective minimum into create_window.
    src = (_ROOT / "desktop" / "shell.py").read_text(encoding="utf-8")
    assert "min_size=(bridge.min_width, bridge.min_height)" in src
    assert "effective_min_size(screens)" in src


def test_open_external_refuses_embedded_loopback_dns_names():
    opened = []
    bridge = shell.WindowBridge(opener=lambda u: opened.append(u) or True)
    bridge.app_port = 8001
    for url in ("http://127.0.0.1.nip.io:8001/",
                "http://127-0-0-1.sslip.io:8001/",
                "http://app.127.0.0.1.nip.io:8001/",
                "http://lvh.me:8001/",
                "http://foo.localtest.me:8001/",
                "http://0.0.0.0.nip.io:8001/"):
        assert bridge.open_external(url) is False, url
    assert opened == []
    # Legitimate links still open: embedded public IP, another port,
    # plain outside site.
    for url in ("http://8.8.8.8.nip.io:8001/",
                "http://127.0.0.1.nip.io:9000/",
                "https://example.com/"):
        assert bridge.open_external(url) is True, url
    assert len(opened) == 3


def test_top_row_browser_rules_and_icon_ladder_held():
    assert "sangam-titlebar" in TITLEBAR_JS
    assert "tabStrip" in TITLEBAR_JS
    assert ">Sangam<" not in TITLEBAR_JS.split("sg-controls")[0].split(
        "sg-drag")[-1]
    src = (_ROOT / "desktop" / "shell.py").read_text(encoding="utf-8")
    assert 'webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False' in src
    assert src.count("webbrowser.open") == 2  # docstring + clicked link
    raw = (_ROOT / "desktop" / "Sangam.ico").read_bytes()
    count = struct.unpack("<H", raw[4:6])[0]
    sizes = [raw[6 + 16 * i] or 256 for i in range(count)]
    for want in (16, 20, 24, 28, 30, 32, 36, 40, 48, 56, 64, 80, 96,
                 120, 160, 256):
        assert want in sizes, want
