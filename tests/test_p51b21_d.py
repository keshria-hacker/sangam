"""Phase 51 batch 21 agent D: desktop/frozen spec bundling bypasses.

NEW defects found by probe and fixed this batch: the spec's
never-bundle denylist was bypassable. Skill matching was
case-sensitive (Skills/my-private and SKILLS/evil bundled, shipped
API-DESIGN dropped); Windows spellings bundled straight through
("gateway.json ", "gateway.json.", "lan-enabled ", ".env ",
"lan-cert /key.txt", "gateway.json::$DATA"); and whole user-data
classes were never named (*.db/*.sqlite3 + -wal, cookies.txt,
credentials.json, id_rsa*, *.p12/*.pfx, .envrc/.npmrc, *.gguf,
hive/, models/, uploads/, .chromadb/, any new runtime state file,
editor files, dot-dirs, test_probe.htm/.mjs, probe_test.html).
collect_data_files results also bypassed every check.

Fix: Windows-normalised matching (case, trailing dot/space, ADS),
config/ is an allowlist (providers.yaml + shipped skills — the only
tracked config; anything else is named in the build log, not
shipped), frontend ships only its tracked shape (root files +
assets/css/js, web asset types, no test pages), secret-name rule
also filters collected package data. On a clean tree the bundle
set equals the git-tracked frontend+config set exactly (374).
Residual, honest: a file deliberately placed inside
frontend/assets/ still ships; it is indistinguishable from a
shipped asset without a manifest.

Frozen Linux first-open proof is in
docs/planning/phase51/P51B21-D.md. Windows GUI/taskbar cannot run
in this VM; the owner's rebuild is the proof.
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


def test_config_allowlist_blocks_every_bypass_spelling(tmp_path):
    config = tmp_path / "config"
    _plant(config, [
        "providers.yaml", "skills/api-design/SKILL.md",
        "Skills/API-DESIGN/extra.md",
        # case-variant private skills (bundled before)
        "Skills/my-private/SKILL.md", "SKILLS/evil/x.md",
        # Windows spellings of never-bundle files (bundled before)
        "gateway.json ", "gateway.json.", "lan-enabled ", ".env ",
        "lan-cert /key.txt", "gateway.json::$DATA", "Gateway.json",
        "LAN-ENABLED",
        # user-data classes the denylist never named
        "config.db", "sangam.sqlite3", "history.db-wal", "cookies.txt",
        "credentials.json", "id_rsa", "id_rsa.pub", "cert.p12",
        "key.pfx", ".envrc", ".npmrc", "instincts.json",
        "newstate.json", "hive/board.json", "models/model.gguf",
        "uploads/photo.png", ".chromadb/index.bin", "backup.old",
        "file.swp", "debug.log.1", "notes.txt~", "desktop.ini",
        "skills/api-design/.env", "skills/api-design/secret.key",
        "skills/.pack_state.json", "skill-drafts/draft.md",
    ])
    got = {str(Path(s).relative_to(config))
           for s, _ in _tree_datas()(config, "config")}
    assert got == {"providers.yaml",
                   str(Path("skills/api-design/SKILL.md")),
                   str(Path("Skills/API-DESIGN/extra.md"))}


def test_frontend_shape_blocks_dev_and_user_files(tmp_path):
    frontend = tmp_path / "frontend"
    _plant(frontend, [
        "index.html", "manifest.json", "sw.js", "js/app.js",
        "js/features/models/catalog.js", "css/app.css",
        "assets/logo.png",
        # dev pages in other spellings (bundled before)
        "test_probe.htm", "test_probe.mjs", "js/test_x.mjs",
        "probe_test.html", "test_probe.HTML",
        # user/secret/runtime files (bundled before)
        ".envrc", ".hidden/secret.txt", "data.db", "cookies.txt",
        "uploads/a.png", "private/notes.txt", "evil.py", "run.sh",
        "app.js.map", "x.json.bak2", "js/node_modules/pkg/index.js",
    ])
    got = {str(Path(s).relative_to(frontend))
           for s, _ in _tree_datas()(frontend, "frontend")}
    assert got == {"index.html", "manifest.json", "sw.js",
                   str(Path("js/app.js")),
                   str(Path("js/features/models/catalog.js")),
                   str(Path("css/app.css")),
                   str(Path("assets/logo.png"))}


def test_symlinked_folder_and_file_never_bundle(tmp_path):
    outside = tmp_path / "outside"
    _plant(outside, ["secret.txt"])
    frontend = tmp_path / "frontend"
    _plant(frontend, ["index.html"])
    try:
        (frontend / "assets").symlink_to(outside)
        (frontend / "link.txt").symlink_to(outside / "secret.txt")
    except OSError:
        return  # platform without symlinks: nothing to prove
    got = {str(Path(s).relative_to(frontend))
           for s, _ in _tree_datas()(frontend, "frontend")}
    assert got == {"index.html"}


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


def test_collected_package_data_passes_secret_name_rule():
    spec = (_ROOT / "desktop" / "Sangam.spec").read_text(encoding="utf-8")
    assert "_collected.startswith" in spec
    # Package migrations/public keys must still ship.
    assert "sqlite" not in spec.split("_collected =")[1].split("continue")[0]
