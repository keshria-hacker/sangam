"""Phase 5 P5-A interface-refine pins.

Each assertion corresponds to a defect found in the data-filled sweep
(real Chromium, seeded data, 1280px + 390px; see
tests/e2e/probe_p5_a_interface.py for the rendered proof):
- Settings header actions overflowed 390px (no flex-wrap).
- Code file-tree long filenames overflowed 390px (no ellipsis cap).
- Library/Voice switch checkboxes had no accessible name.
- Mobile tab-close 44px sizing inflated tabs to 65px / strip to 74px.
- Runs Crew/Team form labels rendered inline instead of stacked.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8") + (ROOT / "mainfiles/frontend/css/surfaces.css").read_text(encoding="utf-8")  # Suite Y1: rules moved to deferred sheet
LIBRARY = (ROOT / "mainfiles/frontend/js/features/library/library.js").read_text(encoding="utf-8")
VOICE = (ROOT / "mainfiles/frontend/js/features/voice/voice.js").read_text(encoding="utf-8")
CODE_AGENT = (ROOT / "mainfiles/frontend/js/features/code-agent/code-agent.js").read_text(encoding="utf-8")


def test_settings_header_actions_wrap():
    assert ".sp-actions{display:flex; gap:var(--space-4); flex-wrap:wrap;" in CSS
    header = next(line for line in CSS.splitlines() if line.startswith(".sp-header{"))
    assert "flex-wrap:wrap" in header


def test_code_file_tree_long_names_ellipsise_with_title():
    assert ".ca-file-tree button{max-width:100%; overflow:hidden; text-overflow:ellipsis;" in CSS
    assert "button.title = group.label(row);" in CODE_AGENT


def test_switch_checkboxes_have_accessible_names():
    assert 'data-toggle-ext="${escapeHtml(ext.name)}" aria-label=' in LIBRARY
    assert 'data-pack-toggle="${escapeHtml(p.name)}" aria-label=' in LIBRARY
    assert 'data-voice-autospeak aria-label="Read responses aloud automatically"' in VOICE


def test_mobile_tab_close_hit_area_does_not_inflate_tab():
    # FIX3-SCREENS-SMOOTH supersedes the halo-only approach: the
    # ::after hit area was clipped by the strip's overflow, leaving
    # a measured 40px tall target on phones. The tab itself already
    # carries a 44px coarse floor, so a real 44px close fits inside
    # it (probe_fix3_screens measures tab + strip heights).
    assert ".tab .tab-close{width:44px;height:44px;min-width:44px;min-height:44px;}" in CSS
    assert ".tab .tab-close::after{content:\"\"; position:absolute; inset:-12px;}" in CSS


def test_artifact_filter_labels_stack_above_fields():
    assert '.artifact-filters label:has(textarea){flex:1 1 min(100%,20rem);' in CSS
    assert '.artifact-filters label:has(input[type="text"])' in CSS
