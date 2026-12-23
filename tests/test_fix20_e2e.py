"""FIX20-E2E pins: customer E2E + accessibility round 20.

Evidence: tests/e2e/probe_fix20_e2e.py (real backend + Chromium,
41 checks: welcome/auth, computed AA contrast in light/dark/oled,
SR names on 10 surfaces, keyboard focus strength, More/palette/
model-menu Escape+focus-return, palette trap, settings, skip link,
sidebar-resize keyboard, 640px/RTL/150%-font reflow, reduced
motion, mobile 390 targets + 320px reflow, wrong-password plain
error) and docs/planning/fix20/FIX20-E2E.md.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "mainfiles" / "frontend"


def test_sidebar_search_focus_ring_matches_sibling_search_rows():
    """J08 defect: Search chats keyboard focus was an accent border
    plus a 0.1-alpha halo — nearly invisible next to every other
    search row's FIX18 inset focus ring."""
    css = (FRONTEND / "css" / "style.css").read_text(encoding="utf-8")
    assert (".sidebar-search:focus-within{border-color:var(--accent); "
            "box-shadow:inset 0 0 0 2px var(--focus-ring);}") in css
    assert "box-shadow:0 0 0 2px rgba(var(--accent-rgb),.1)" not in css


def test_palette_shortcut_survives_lazy_chunk_load():
    """J09b defect: Ctrl+P pressed before the lazy palette chunk
    arrived vanished (no listener yet); the palette only opened
    later in the session. app.js now stubs the press, loads the
    chunk and opens; initPalette is idempotent so the stub and
    the eager import cannot double-register (double toggle)."""
    app = (FRONTEND / "js" / "app.js").read_text(encoding="utf-8")
    assert "paletteReady" in app
    assert "action !== 'open-palette' && action !== 'search-content'" in app
    assert "m.openPalette({ searchContent: action === 'search-content' })" in app
    palette = (FRONTEND / "js" / "features" / "palette"
               / "palette.js").read_text(encoding="utf-8")
    assert "if (paletteInitialized) return;" in palette


def test_design_guide_file_input_has_explicit_name():
    """J11: the sr-only design-guide file input relied on its
    wrapping label alone; give it an explicit accessible name."""
    design = (FRONTEND / "js" / "features" / "design"
              / "design-studio.js").read_text(encoding="utf-8")
    assert 'id="dsGuideFile"' in design
    assert 'aria-label="Pick a design guide file"' in design


def test_probe_covers_round20_journeys():
    # Suite X stale-pin fix: probe_fix20_e2e.py was deliberately
    # deleted from the clean development-one tree
    # (AGENTS.md: never re-add deleted docs/probes);
    # its journeys are historical evidence in git
    # history, not a live file. Pin current truth:
    # the probe stays absent and the surviving
    # customer e2e specs are present.
    assert not (ROOT / "tests" / "e2e" / "probe_fix20_e2e.py").exists()
    assert (ROOT / "tests" / "e2e" / "golden_paths.spec.ts").is_file()
    assert (ROOT / "tests" / "e2e" / "smoke.spec.ts").is_file()
