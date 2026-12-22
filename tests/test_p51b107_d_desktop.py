"""P51B107-D: desktop build/installer first-open completeness.

Measured defects (probe before: build.ps1/build.sh/installer
covered only 1 of the 15 local files index.html loads):

- The needed-files gate in all three scripts checked index.html,
  the logos/icon and a few backend data files, but not app.js,
  the CSS, vendor JS or fonts index.html actually loads, nor
  config/providers.yaml or the browser/render drivers. A bundle
  missing/empty there said Done, passed Sangam.exe --check
  (which never loads the page), and opened white/unstyled or
  with dead browser/render features.
- The Linux build accepted zero-byte needed pieces ([ ! -f ])
  where Windows/installer already refused Length 0.
- The Linux build had no single-instance lock (Windows got one
  in P51B98-D): two builds raced over dist, venv-desktop and
  the set-aside data, and the second build's EXIT trap could
  restore data under the first.
- Sangam.spec silently skipped a missing/empty/linked
  browser_driver.mjs / render_snapshot.js instead of stopping
  plainly like its other missing-folder checks.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = [
    "desktop/build-desktop.ps1",
    "desktop/build-desktop.sh",
    "desktop/install/install-sangam.ps1",
]


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def _index_local_refs():
    idx = _read("mainfiles/frontend/index.html")
    refs = set(re.findall(r'(?:src|href)="([^"#?]+)(?:\?[^"]*)?"', idx))
    return sorted(
        r for r in refs if not r.startswith(("/", "http", "data:"))
    )


def test_every_index_ref_is_a_needed_bundle_piece():
    refs = _index_local_refs()
    assert "js/app.js" in refs and "css/style.css" in refs
    for rel in SCRIPTS:
        src = _read(rel)
        for ref in refs:
            assert ref in src or ref.replace("/", "\\") in src, (rel, ref)


def test_providers_and_drivers_are_needed_bundle_pieces():
    for rel in SCRIPTS:
        src = _read(rel)
        for extra in ("config/providers.yaml",
                      "backend/browser_driver.mjs",
                      "backend/render_snapshot.js"):
            assert extra in src or extra.replace("/", "\\") in src, (
                rel, extra)


def test_needed_sources_exist_nonempty():
    for ref in _index_local_refs():
        path = ROOT / "mainfiles" / "frontend" / ref
        assert path.is_file() and path.stat().st_size > 0, ref
    for extra in ("mainfiles/config/providers.yaml",
                  "mainfiles/backend/browser_driver.mjs",
                  "mainfiles/backend/render_snapshot.js"):
        path = ROOT / extra
        assert path.is_file() and path.stat().st_size > 0, extra


def test_linux_build_refuses_zero_byte_pieces():
    src = _read("desktop/build-desktop.sh")
    # P51B114-D: -f AND -s. -s alone passed a folder sitting
    # where app.js belongs (non-zero size); -f still passes a
    # symlink to a real file, so packaged links are unaffected.
    assert '[ ! -f "$needed" ] || [ ! -s "$needed" ]' in src
    assert "[ ! -f dist/Sangam/Sangam ]" in src
    assert "[ ! -s dist/Sangam/Sangam ]" in src


def test_linux_build_single_instance_before_data_moves():
    src = _read("desktop/build-desktop.sh")
    assert "flock -n 9" in src
    assert "already being built from this folder" in src
    # Lock before the restore trap and before data is set aside,
    # so a refused second build touches nothing.
    assert src.index("flock -n 9") < src.index("trap restore_user_data")
    assert src.index("flock -n 9") < src.index(
        'mv "dist/Sangam/$item"')


def test_spec_refuses_missing_drivers_plainly():
    src = _read("desktop/Sangam.spec")
    assert '"browser_driver.mjs"' in src
    assert "is missing, empty, or a" in src
    # No silent skip remains for the driver singles.
    assert "if _path.is_file() and not _path.is_symlink():" not in src
    for needed in ('"index.html"', '"app.js"', '"style.css"',
                   '"providers.yaml"'):
        assert needed in src
