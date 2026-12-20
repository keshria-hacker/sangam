"""Phase 51 batch 13D+14 agent D: desktop/structure/frozen.

NEW defects found and fixed this batch:
1. Build scripts claimed success when restoring SangamData/.env
   had failed (sh ``mv ... || true``, ps1 ``catch { }``): Done was
   printed while the data still sat hidden in
   dist/.sangam-preserved and the app opened empty. Restore now
   verifies nothing is left behind, warns plainly where the data
   is, and the build fails instead of saying Done.
2. The Linux build set its restore trap only after pip install,
   so an early failure (wrong Python, pip error) left an
   interrupted build's preserved data hidden with no message.
   Preserve/restore now runs before every other check.
3. User-installed skills live beside the 5 shipped skills in
   config/skills, so the spec's whole-tree bundling shipped the
   builder's private skills inside dist/Sangam (batch-11/12
   leftover); gitignored frontend test_*.html/js dev pages
   bundled the same way. Only shipped skills ship now.

Top row/icon re-verified: 40px merged row, tab strip before
46px minimize/maximize/close, no written Sangam in the bar,
26-entry ICO ladder covering every standard DPI step.
Windows GUI/taskbar cannot run in this VM; owner's rebuild is
the proof. Frozen Linux first-open is proved separately in
docs/planning/phase51/P51B14-D.md.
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

from desktop import shell  # noqa: E402
from desktop.titlebar import TITLEBAR_JS  # noqa: E402


def test_restore_failure_never_reads_as_done():
    sh = (_ROOT / "desktop" / "build-desktop.sh").read_text(encoding="utf-8")
    ps1 = (_ROOT / "desktop" / "build-desktop.ps1").read_text(encoding="utf-8")
    # No swallowed restore move in either script.
    assert 'mv "$PRESERVE_DIR/$item" "dist/Sangam/$item" || true' not in sh
    assert "could not be put back" in sh
    assert "could not be put back" in ps1
    # Success path checks the restore result before Done.
    assert sh.index("if ! restore_user_data") < sh.index("Done. Your desktop")
    assert ps1.index("if (-not (Restore-UserData))") < ps1.index(
        "Done. Your desktop"
    )
    # Linux preserve/restore is armed before Python/pip checks, so an
    # early failure still restores an interrupted build's data.
    assert sh.index("trap restore_user_data EXIT") < sh.index("PYVER=")
    assert sh.index("trap restore_user_data EXIT") < sh.index("-m pip install")


def test_sh_restore_logic_by_execution(tmp_path):
    """Run the real restore function: blocked target -> failure."""
    sh = (_ROOT / "desktop" / "build-desktop.sh").read_text(encoding="utf-8")
    fn = sh[sh.index("PRESERVE_DIR="):sh.index("trap restore_user_data EXIT")]
    script = (
        "set -uo pipefail\n"
        f"cd {tmp_path}\n"
        + fn
        + "mkdir -p dist/.sangam-preserved/SangamData dist/Sangam\n"
        + "echo keep > dist/.sangam-preserved/SangamData/keep.txt\n"
        # A file where SangamData belongs blocks the restore move.
        + "echo blocker > dist/Sangam/SangamData\n"
        + "if restore_user_data; then echo RESTORE-OK; else echo RESTORE-FAILED; fi\n"
        + "test -f dist/.sangam-preserved/SangamData/keep.txt && echo DATA-SAFE\n"
        + "rm dist/Sangam/SangamData\n"
        + "restore_user_data && echo RESTORE-OK-2\n"
        + "test -f dist/Sangam/SangamData/keep.txt && echo DATA-BACK\n"
    )
    out = subprocess.run(
        ["bash", "-c", script], check=False, capture_output=True,
        text=True, timeout=30
    )
    assert "RESTORE-FAILED" in out.stdout, out.stdout + out.stderr
    assert "could not be put back" in out.stdout
    assert "DATA-SAFE" in out.stdout
    assert "RESTORE-OK-2" in out.stdout
    assert "DATA-BACK" in out.stdout


def test_spec_ships_only_shipped_skills_and_no_dev_test_pages(tmp_path):
    spec = (_ROOT / "desktop" / "Sangam.spec").read_text(encoding="utf-8")
    # Execute the spec's own _tree_datas against a planted tree.
    start = spec.index("_NEVER_BUNDLE = {")
    end = spec.index("datas = _tree_datas")
    ns: dict = {"Path": Path}
    exec(spec[start:end], ns)  # noqa: S102 - the spec's own code
    config = tmp_path / "config"
    for skill in ("api-design", "my-private-skill"):
        d = config / "skills" / skill
        d.mkdir(parents=True)
        (d / "SKILL.md").write_text(skill, encoding="utf-8")
    (config / "providers.yaml").write_text("x", encoding="utf-8")
    got = {Path(s).name for s, _ in ns["_tree_datas"](config, "config")}
    shipped = {
        Path(s).parent.name for s, _ in ns["_tree_datas"](config, "config")
    }
    assert "api-design" in shipped
    assert "my-private-skill" not in shipped
    assert "providers.yaml" in got

    frontend = tmp_path / "frontend"
    (frontend / "js").mkdir(parents=True)
    (frontend / "index.html").write_text("x", encoding="utf-8")
    (frontend / "test_probe.html").write_text("x", encoding="utf-8")
    (frontend / "js" / "test_probe.js").write_text("x", encoding="utf-8")
    (frontend / "js" / "app.js").write_text("x", encoding="utf-8")
    names = {Path(s).name for s, _ in ns["_tree_datas"](frontend, "frontend")}
    assert names == {"index.html", "app.js"}


def test_top_row_icon_and_no_browser_rules_held():
    assert "--sangam-titlebar-h:40px" in TITLEBAR_JS
    assert TITLEBAR_JS.index("tabStrip") < TITLEBAR_JS.index("sg-controls")
    assert ">Sangam<" not in TITLEBAR_JS.split("sg-controls")[0]
    raw = (_ROOT / "desktop" / "Sangam.ico").read_bytes()
    count = int.from_bytes(raw[4:6], "little")
    sizes = {raw[6 + 16 * i] or 256 for i in range(count)}
    # Every standard Windows DPI step has an exact-size entry:
    # 16px at 100% through 256, no upscaled blurry taskbar icon.
    assert {16, 20, 24, 32, 40, 48, 64, 96, 128, 192, 256} <= sizes
    assert shell._ico_is_valid(_ROOT / "desktop" / "Sangam.ico")
    shell_src = (_ROOT / "desktop" / "shell.py").read_text(encoding="utf-8")
    assert 'webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False' in shell_src
    # One real opener (clicked outside links only); the other
    # mention is the module docstring stating the rule.
    assert shell_src.count("opener or webbrowser.open") == 1
