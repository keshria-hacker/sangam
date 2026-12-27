"""RAA seam browser-release failures: one fixture race, one real
product defect — pin both fixes so they cannot regress.

1. verify_workspace_tabs theme tokens: a fixed 1500 ms sleep stood
   in for the 800 ms debounced settings save; under load the PUT
   landed late and the Blue-swatch assert read the previous amber
   PUT. verify_theme_tokens must poll for the exact saved state
   (wait_put) and contain no fixed 1500 ms save sleep.
2. verify_app_smoke #modeBtn invisible for 30 s after 469 PASS —
   deterministic, a real RAAD defect: the image prompt discarded
   via the close confirm stayed in form-draft storage, so Write
   mode reopened Create already dirty, Delete raised the confirm
   instead of closing, and Chat stayed hidden behind it.
   discardWorkspaceFormDrafts forgets flagged workspace drafts on
   close (Round Y search words still survive). The helper also
   hardened: main composer's visible #composerMoreBtn on page
   scope, on-screen panel rects, no silent break on zero count,
   fail fast with state instead of returning unopened.
"""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _function_source(path: Path, name: str) -> str:
    text = path.read_text(encoding="utf-8")
    tree = ast.parse(text, filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return ast.get_source_segment(text, node) or ""
    raise AssertionError(f"{name} not found in {path}")


def test_theme_tokens_poll_for_saved_state_not_fixed_sleep():
    source = _function_source(
        ROOT / "tests" / "e2e" / "verify_workspace_tabs.py",
        "verify_theme_tokens",
    )
    assert "def wait_put(" in source
    assert source.count("wait_put(") >= 7  # definition + six saves
    assert "wait_for_timeout(1500)" not in source
    # The checks themselves stay: Blue really must be saved.
    assert "accentColor') == 'blue'" in source


def test_open_composer_more_targets_visible_main_button():
    source = _function_source(
        ROOT / "tests" / "e2e" / "verify_app_smoke.py",
        "_open_composer_more",
    )
    assert "'#composerMoreBtn'" in source
    assert "filter(visible=True)" in source
    assert "getClientRects" in source
    assert "raise AssertionError(f'composer More menu did not open" in source
    # No silent give-up: a zero count waits, it does not break out.
    tree = ast.parse(source)
    assert not any(
        isinstance(node, ast.Break) for node in ast.walk(tree)
    ), "_open_composer_more must not break out unopened"


def test_confirmed_close_forgets_flagged_workspace_form_drafts():
    back = (ROOT / "mainfiles" / "frontend" / "js" / "shared"
            / "inline_editor_back.js").read_text(encoding="utf-8")
    assert "export function discardWorkspaceFormDrafts(mount)" in back
    # Only flagged workspace drafts are forgotten; always-visible
    # search/filter words (Round Y) survive close/reopen.
    assert "closest('[data-workspace-draft=\"true\"]')" in back
    assert "localStorage.removeItem(formDraftScope + rec.key)" in back
    tabs = (ROOT / "mainfiles" / "frontend" / "js" / "features"
            / "tabs" / "tabs.js").read_text(encoding="utf-8")
    assert "formDrafts?.discardWorkspaceFormDrafts(" in tabs
    # Lazy import, like document drafts: first load must not grow.
    assert "await import('../../shared/inline_editor_back.js')" in tabs
