"""P51B91-D: desktop/frozen/installer audit.

Defects pinned here (probed present before the fix):
- Backend DATA files read from disk via Path(__file__) were never
  bundled frozen (only frontend/config were): personas {}, setup
  presets none, skill packs none, template-skill route raised
  FileNotFound, writing-lint wordlist empty, browser/render
  drivers missing - while source worked.
- build-desktop.sh: a python3/venv that exists but does not run
  exited silently under set -e; no running-app, symlinked-dist,
  or free-disk check (Windows build had all three).
- build-desktop.ps1 start check ran hidden with no redirect, so
  desktop-build.log contained none of the failure reason it told
  the owner to send.
- The installer proved the copy by total size only and never ran
  the installed exe's own start check before saying Done.
- start.bat never probed py -3.11, so 3.11 + too-new default
  refused to start.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def _spec_datas():
    spec = _read("desktop/Sangam.spec")
    slice_ = spec.split("# Dynamic-import")[0]
    g = {"SPECPATH": str(ROOT / "desktop")}
    exec(compile(slice_, "Sangam.spec", "exec"), g)  # noqa: S102 - own spec
    return {(d.replace("\\", "/"), Path(s).name) for s, d in g["datas"]}


def test_backend_data_bundled_at_file_layout():
    dests = _spec_datas()
    for dest, name in (
        ("backend/teams/personas/engineering", "coder.md"),
        ("backend/teams/personas", "divisions.json"),
        ("backend/setup_presets", "coder.json"),
        ("backend/setup_presets", "researcher.json"),
        ("backend/setup_presets", "writer.json"),
        ("backend/skills/packs/engineering", "pack.yaml"),
        ("backend/skills/template-skill", "SKILL.md"),
        ("backend/response_quality", "common_words.txt"),
        ("backend", "browser_driver.mjs"),
        ("backend", "render_snapshot.js"),
    ):
        assert (dest, name) in dests, (dest, name)
    # Pack skill scripts run from disk (SKILL.md tells the agent
    # to run scripts/generate.py), so they ship too.
    assert any(n == "generate.py" and "packs" in d for d, n in dests)
    # Every shipped pack is present, no unshipped pack tree.
    packs = {d.split("/")[3] for d, n in dests
             if d.startswith("backend/skills/packs/")}
    assert packs == {"agent-loop", "diagramming", "document-creation",
                     "engineering", "science-essentials", "spec-driven",
                     "taste-quality"}


def test_backend_data_allowlist_never_ships_user_state():
    dests = _spec_datas()
    names = {n for _, n in dests}
    # Whole-backend bundling would ship these; allowlist must not.
    for forbidden in ("instincts.json", "alembic.ini", "pyproject.toml",
                      "requirements-dev.txt"):
        assert forbidden not in names
    # No backend .py modules as data outside pack scripts (they
    # travel in the PYZ archive, not as loose source).
    loose = [(d, n) for d, n in dests
             if d.startswith("backend") and n.endswith(".py")
             and "packs" not in d]
    assert loose == []


def test_build_and_installer_require_backend_data():
    for rel in ("desktop/build-desktop.ps1", "desktop/build-desktop.sh",
                "desktop/install/install-sangam.ps1"):
        text = _read(rel)
        for needed in ("divisions.json", "coder.json", "pack.yaml",
                       "template-skill", "common_words.txt"):
            assert needed in text, (rel, needed)


def test_build_sh_damaged_python_and_guards():
    text = _read("desktop/build-desktop.sh")
    assert "venv-desktop folder is damaged" in text
    assert "Python 3 was found but does not run" in text
    assert '[ -L "$link_path" ]' in text
    assert "Sangam is running from dist/Sangam" in text
    assert "needs about 4 GB" in text


def test_build_ps1_smoke_output_reaches_log():
    text = _read("desktop/build-desktop.ps1")
    assert "-RedirectStandardOutput $SmokeOut" in text
    assert "-RedirectStandardError $SmokeErr" in text
    assert 'Write-Log "  check: $SmokeLine"' in text
    # Cleanup before Fail, so no temp check files leak.
    assert text.index("Remove-Item -LiteralPath $SmokeFile") < \
        text.index("if ($SmokeFailure) { Fail $SmokeFailure }")


def test_installer_runs_installed_start_check():
    text = _read("desktop/install/install-sangam.ps1")
    assert "-RedirectStandardOutput $CheckOut" in text
    assert 'Write-Log "  check: $CheckLine"' in text
    assert "if ($CheckFailure) { Fail $CheckFailure }" in text
    # Before shortcuts/registration call the install Done.
    assert text.index("installed app really starts") < \
        text.index("# --- Shortcuts:")
    assert "Your data was kept" in text


def test_start_bat_probes_py311():
    text = _read("start.bat")
    assert "py -3.11" in text
    assert text.index("py -3.12") < text.index("py -3.11") < \
        text.index(":py_any")


def test_windows_scripts_still_ascii_crlf():
    for rel in ("desktop/build-desktop.ps1",
                "desktop/install/install-sangam.ps1", "start.bat"):
        raw = (ROOT / rel).read_bytes()
        raw.decode("ascii")
        assert b"\r\n" in raw and raw.replace(b"\r\n", b"").find(b"\n") == -1, rel
