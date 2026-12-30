"""Polish-round pins (Phase B, D-POL-0b/D-POL-1/D-POL-0c, B2/B3).

Non-vacuity: every test here fails on the pristine base worktree
(c485ab73). Proven by stashing the batch and re-running (see the
batch record in RESUME.md / CODEX_PROGRESS.md).
"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
class _ShippedCss:
    """style.css + surfaces.css in cascade order (FIX13 seam split)."""

    def read_text(self, encoding="utf-8"):
        base = ROOT / "mainfiles/frontend/css"
        return ((base / "style.css").read_text(encoding=encoding)
                + (base / "surfaces.css").read_text(encoding=encoding))


CSS = _ShippedCss()
JS = ROOT / "mainfiles/frontend/js"
INDEX = ROOT / "mainfiles/frontend/index.html"
BACKEND = ROOT / "mainfiles/backend"


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")
GATE_DOC = ROOT / "docs/planning/UI_FINISH_GATE.md"
SLOP = ROOT / "scripts/design-slop-check.py"


def _load_slop():
    spec = importlib.util.spec_from_file_location("design_slop_check", SLOP)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["design_slop_check"] = mod  # dataclasses needs the module registered
    spec.loader.exec_module(mod)
    return mod


def test_btn_base_rule_exists():
    """D-POL-1 (R-01): plain .btn has a CSS rule (19 usages)."""
    text = CSS.read_text(encoding="utf-8")
    assert ".btn{" in text
    assert "background:var(--bg-elevated-2)" in text


def test_base_input_rule_themed():
    """D-POL-1 (R-06/R-07/R-30): the base input/select/textarea rule
    gives unclassed controls the themed background and border."""
    text = CSS.read_text(encoding="utf-8")
    # The standalone base rule (not a component rule that happens to share
    # the same declarations): input,select,textarea{ ... themed ... }.
    assert "input,select,textarea{\n  background:var(--input-bg); border:1px solid var(--border-soft);" in text


def test_new_chat_btn_single_definition():
    """D-POL-18 (R-49): exactly one .new-chat-btn block definition."""
    import re
    text = CSS.read_text(encoding="utf-8")
    # One base definition; the mobile hide (.sidebar .new-chat-btn) is a
    # media-query visibility rule, not a second definition.
    assert len(re.findall(r"^\.new-chat-btn\{", text, re.M)) == 1


def test_slop08_gradient_text_fails(tmp_path):
    """D-POL-0b: background-clip:text is a SLOP-08 FAIL."""
    mod = _load_slop()
    css = tmp_path / "style.css"
    css.write_text(".x{background:linear-gradient(red, blue); background-clip:text;}\n", encoding="utf-8")
    findings = []
    mod.check_css(css, findings)
    assert any(f.rule == "SLOP-08" for f in findings)


def test_slop09_diagram_shadow_fails(tmp_path):
    """D-POL-0b: a shadow literal in a diagram renderer is SLOP-09."""
    mod = _load_slop()
    diag = tmp_path / "diagrams.js"
    diag.write_text("node.style = { 'box-shadow': '0 2px 4px #000' };\n", encoding="utf-8")
    findings = []
    mod.DIAGRAM_FILES = (diag,)
    mod.check_diagram_style(tmp_path, findings)
    assert any(f.rule == "SLOP-09" for f in findings)


def test_diagram_verify_layout_style_pass():
    """D-POL-0b (P-08): verify_layout flags shadow/gradient/glow style."""
    sys.path.insert(0, str(ROOT / "mainfiles/backend"))
    from backend.diagram_ir import verify_layout
    nodes = [{"id": "a", "x": 0, "y": 0, "w": 120, "h": 48, "label": "A",
              "style": {"shadow": True}}]
    codes = [f["code"] for f in verify_layout(nodes)]
    assert "style" in codes
    clean = [{"id": "a", "x": 0, "y": 0, "w": 120, "h": 48, "label": "A"}]
    assert verify_layout(clean) == []


def test_finish_gate_round_cap():
    """D-POL-0c: the gate doc adopts the max-3-rounds cap + items 9-10."""
    text = GATE_DOC.read_text(encoding="utf-8")
    assert "at most **3 rounds**" in text
    assert "Rendered polish check" in text
    assert "Tinted-surface contrast" in text


# --- Batch 2 pins (D-POL-2..6, D-POL-9) -------------------------------------

def test_r04_inline_research_form_deleted():
    """D-POL-3 (R-04): the inline research form is gone from knowledge.js."""
    text = _read("mainfiles/frontend/js/features/knowledge/knowledge.js")
    assert "wireInlineResearch" not in text
    assert "mrResearchForm" not in text


def test_r04_kept_research_form_stacked():
    """D-POL-2 (R-03/R-05): the kept research form uses the stacked layout."""
    text = _read("mainfiles/frontend/js/features/knowledge/research.js")
    assert 'class="field-stack"' in text or "field-stack" in text


def test_r13_library_section_has_tablist():
    """D-POL-4 (R-13): the Library palette section renders the tablist."""
    text = _read("mainfiles/frontend/js/features/library/library.js")
    assert "wireSectionTabs" in text


def test_r02_usage_flag_off_unhides():
    """D-POL-9 (R-02): the flag-off Usage branch unhides its host and
    offers an in-place enable button."""
    text = _read("mainfiles/frontend/js/features/settings/settings_page.js")
    assert "Turn on Analytics" in text


# --- Batch 3 pins (D-POL-7..19, D-POL-11..15) -------------------------------

def test_r12_runs_links_one_row():
    """D-POL-8 (R-12): Runs home has one compact cross-link row, not three
    stacked sections — same three buttons, same labels."""
    text = _read("mainfiles/frontend/js/features/runs/runs.js")
    assert 'class="runs-links"' in text
    assert 'id="artifactsTitle"' not in text
    assert 'id="mediaJobsTitle"' not in text
    assert 'id="workflowRunsTitle"' not in text


def test_r24_one_model_label():
    """D-POL-15 (R-24): the composer hides the provider label when the
    model name already contains it; reply headers omit the redundant pill."""
    assert "providerEl.hidden" in _read("mainfiles/frontend/js/features/models/models.js")
    assert "includes(info.label.toLowerCase())" in _read("mainfiles/frontend/js/features/chat/message_view.js")


def test_r25_keyhints_wrap_as_units():
    """D-POL-2 (R-25): each empty-state shortcut is one nowrap unit."""
    assert 'class="keyhint"' in INDEX.read_text(encoding="utf-8")


def test_r31_features_are_switches():
    """D-POL-16 (R-31): Features rows use the .switch component, not On/Off pills."""
    text = _read("mainfiles/frontend/js/features/settings/sections.js")
    assert 'type="checkbox" data-feature' in text
    assert "aria-pressed" not in text.split("renderFeatureTogglesSection")[1].split("renderVoiceSection")[0]


def test_r48_data_cat_renamed():
    """D-POL-18 (R-48): Security uses data-tool-cat, not data-cat."""
    text = _read("mainfiles/frontend/js/features/security/security.js")
    assert "data-tool-cat" in text
    assert "'[data-cat]'" not in text
    assert "b.dataset.cat" not in text


def test_r37b_security_forms_stacked():
    """D-POL-2 (R-37b): the Security run/allow forms use the stacked layout."""
    text = _read("mainfiles/frontend/js/features/security/security.js")
    assert 'id="secRunForm" class="field-stack"' in text
    assert 'id="secAllowForm" class="field-stack"' in text


def test_r08_workflow_intro_short():
    """D-POL-17 (R-08): no node spec dump in the intro.

    P9-AUTO replaced the disclosure dump with a plain-language intro
    (steps palette named in words); the dump must not come back.
    """
    text = _read("mainfiles/frontend/js/features/workflows/workflows.js")
    assert "Typed DAG nodes" not in text
    assert "Nodes (17):" not in text
    assert "Build automations step by step" in text


def test_r09_diagram_descriptions_on_hover():
    """D-POL-17 (R-09): category descriptions are button titles, not a run-on line."""
    text = _read("mainfiles/frontend/js/features/create/diagrams.js")
    assert 'title="${escapeHtml(c.use)}"' in text
    assert " — ${escapeHtml(c.use)}`).join(' · ')" not in text


def test_r21_design_examples_and_preview_state():
    """D-POL-2 (R-21): Design has example briefs and a preview empty state."""
    text = _read("mainfiles/frontend/js/features/design/design-studio.js")
    assert "data-ds-example" in text
    assert "dsPreviewEmpty" in text


def test_r53_media_recent_jobs():
    """D-POL-2 (R-53), P7-UI-2: jobs collect in the Media lane gallery
    on the same surface; no circular hint."""
    text = _read("mainfiles/frontend/js/features/media/media.js")
    assert "data-mj-gallery" in text
    assert "create it in the Create tab" not in text


def test_r41_settings_sidebar_scroll_cue():
    """D-POL-7 (R-41), completed by D-P4-A3-5 (F-P2-15): the Settings
    category list fades on the scrolled edge only, driven by scroll
    state — the static 20px fade never signalled anything once the
    list was scrolled a full item."""
    text = CSS.read_text(encoding="utf-8")
    assert '.sp-cats[data-overflow-top="1"]{mask-image:linear-gradient(180deg, transparent, black 24px, black 100%);}' in text
    assert '.sp-cats[data-overflow-bottom="1"]{mask-image:linear-gradient(180deg, black, black calc(100% - 24px), transparent);}' in text
    assert "scrollbar-width:thin" in text
    settings = _read("mainfiles/frontend/js/features/settings/settings_page.js")
    assert "syncCatsOverflow" in settings
    assert "dataset.overflowTop" in settings


def test_r44_new_chat_in_open_drawer():
    """D-POL-11 (R-44): New chat hides only while the mobile drawer is closed."""
    assert ".sidebar:not(.mobile-open) .new-chat-btn{display:none;}" in CSS.read_text(encoding="utf-8")


def test_r45_mobile_composer_wraps():
    """D-P4-A1-4 (supersedes D-POL-2, R-45/F-P1-15): the mobile composer
    footer wraps instead of scrolling — the one-row horizontal scroller
    hid Tune / Runs / the token counter behind an invisible scroll at
    390px. The old nowrap rule must be gone."""
    css = CSS.read_text(encoding="utf-8")
    assert ".composer-controls{flex-wrap:wrap; overflow-x:visible;}" in css
    assert ".composer-controls{flex-wrap:nowrap; overflow-x:auto;" not in css


def test_r56_changelog_available_flag():
    """D-POL-2 (R-56): /about reports whether CHANGELOG.md was found, so the
    About page can tell a missing file from an empty changelog."""
    assert "changelog_available" in _read("mainfiles/backend/api_routes/providers_routes.py")
    assert "changelog_available === false" in _read("mainfiles/frontend/js/features/settings/sections.js")


def test_r40_reset_icon_contextual():
    """D-POL-2 (R-40): the per-row reset shows where a reset is meaningful."""
    assert ".sp-setting-row:has(.sp-changed-dot:not(.hidden)) .sp-reset-btn" in CSS.read_text(encoding="utf-8")


def test_r46_derived_values_are_chips():
    """D-POL-2 (R-46): Theme Studio derived values render as chips."""
    assert "derived-chip" in _read("mainfiles/frontend/js/features/settings/theme_tokens.js")


def test_r27b_home_empty_state_collapses():
    """D-POL-14 (R-27b, variant B): one combined empty line when recent
    work and attention are both empty; the Explore row fills the page."""
    text = _read("mainfiles/frontend/js/features/home/home.js")
    assert "syncHomeEmpty" in text
    assert "your recent chats, runs and anything needing you will land here" in text
    assert "Explore Sangam" in text


def test_r32_image_check_again_beside_message():
    """D-POL-2 (R-32): the availability message and its button share a row."""
    assert "image-avail-row" in _read("mainfiles/frontend/js/features/image/image.js")


def test_r10_agent_chips_pinned():
    """D-POL-2 (R-10): agent-card tool chips are pinned to the card bottom."""
    assert ".hub-tools{display:flex; flex-wrap:wrap; gap:var(--space-2); margin-top:auto;}" in CSS.read_text(encoding="utf-8")


def test_r57_sidebar_getting_started_hint():
    """D-POL-19 (R-57): fresh-account sidebar gets one hint line + link."""
    text = _read("mainfiles/frontend/js/features/sidebar/sidebar.js")
    assert "sidebar-empty-hint" in text
    assert "See suggested starts in Overview" in text
    assert "showStartsHint" in text


def test_r56_credits_button_not_duplicated():
    """D-POL-2 (R-56): the Credits button opens the doc without duplicating
    the docs-list data-about-doc hook (the About probe clicks it exactly once)."""
    text = _read("mainfiles/frontend/js/features/settings/sections.js")
    assert "data-about-credits-open" in text
    assert text.count('data-about-doc="credits"') == 1


def test_r38_voice_settings_reads_from_store():
    """D-POL-10 (R-38/R-38b): renderVoiceSettings reads voiceId /
    voiceAutoSpeak from the settings store — the bare identifiers threw
    a ReferenceError on every render, so the section never rendered."""
    text = _read("mainfiles/frontend/js/features/voice/voice.js")
    assert "getSetting('voiceId')" in text
    assert "getSetting('voiceAutoSpeak')" in text
    assert "${voiceAutoSpeak" not in text
    assert "voiceId === v.id" not in text
