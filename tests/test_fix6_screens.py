"""FIX6-SCREENS static pins: filled-account CLS + plain words.

Behaviour is proven by tests/e2e/probe_fix6_screens.py (Chromium,
desktop + mobile, fresh + filled, normal and slow-API, warm
second-open). These pins keep the measured mechanisms in place.
"""
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
CSS = (FE / "css" / "style.css").read_text(encoding="utf-8")
INDEX = (FE / "index.html").read_text(encoding="utf-8")
SURFACE = (FE / "js" / "shared" / "surface.js").read_text(encoding="utf-8")


def read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_remembered_shape_skeletons():
    # Filled Home CLS was 0.333: lists settled far taller than the
    # empty-state reserves. Loaders remember the settled row count
    # and render that many skeleton rows/cards next open.
    assert "export function rememberedCount" in SURFACE
    assert "export function skeletonRows" in SURFACE
    assert "export function skeletonCards" in SURFACE
    for rel, key in [
        ("js/features/home/everyday.js", "home-notes"),
        ("js/features/home/home.js", "home-recent"),
        ("js/features/library/library.js", "my-prompts"),
        ("js/features/automations/ui.js", "automations"),
        ("js/features/workflows/workflows.js", "workflows"),
        ("js/features/agents/hub.js", "my-agents"),
    ]:
        assert f"rememberedCount('{key}'" in read(rel), rel
        assert f"rememberCount('{key}'" in read(rel), rel


def test_home_first_page_capped():
    everyday = read("js/features/home/everyday.js")
    assert "let noteLimit = 5;" in everyday
    assert "apiFetch('/activity?limit=6')" in everyday
    assert "visible.slice(0, 5)" in read("js/features/home/home.js")


def test_icon_box_and_font_preload_stop_swap_shift():
    assert "i.fa-solid,i.fa-regular,i.fa-brands{width:1.25em;text-align:center;}" in CSS
    assert 'rel="preload" href="assets/fonts/Inter-400-latin.woff2"' in INDEX
    assert 'rel="preload" href="assets/fontawesome/webfonts/fa-solid-900-subset.woff2"' in INDEX
    assert 'width="256" height="256"' in INDEX


def test_knowledge_export_pinned():
    assert ".kn-stats{flex:1 1 auto;min-width:0;}" in SURFACES


def test_welcome_caption_and_shloka_reserved():
    assert ".auth-welcome-figure figcaption{min-height:1.2em;}" in CSS
    assert ".auth-welcome-shloka{min-height:7.5rem;}" in CSS


def test_telling_strip_remembered_reserve():
    strip = read("js/features/telling/strip.js")
    assert "sg-telling-h" in strip
    assert "sg-reserve" in strip
    assert ".telling-strip.sg-reserve{min-height:var(--sg-telling-h,3.5rem);}" in CSS


def test_my_prompts_heading_kept():
    # The loader replaced the section heading, losing the name and
    # shrinking the section 29px under the reader.
    library = read("js/features/library/library.js")
    assert "<h3>My prompts</h3>\n    <div class=\"lib-prompt-controls\">" in library


def test_activity_and_image_and_security_reserves():
    assert "[data-crew-list]{min-height:3.2rem;}" in CSS
    assert "#opsStrip{min-height:2.6rem;}" in CSS
    assert ".image-studio-form .image-avail-row{min-height:4.8rem;}" in CSS
    assert "#secScopeOut{min-height:1.6rem;}" in CSS
    assert "#hubMine:has(>.settings-hint:only-child){min-height:5.5rem;}" in CSS


def test_composer_model_name_reserved():
    assert ".composer-controls .model-selector-btn{min-width:9.5rem" in CSS


def test_auth_dots_reserved_width():
    assert ".auth-loading-text::after{display:inline-block;width:1.1em" in CSS


def test_plain_words_no_jargon_labels():
    runs = read("js/features/runs/runs.js")
    assert "Keep worktrees" not in runs
    assert "Fix loop bound" not in runs
    assert "Mask (inpaint)" not in read("js/features/image/image.js")
    assert "Dry-route preview" not in read("js/features/agents/hub.js")


def test_files_projects_selects_and_list_reserved():
    assert "[data-file-scope],[data-upload-project]{width:14rem" in CSS
    assert "[data-project-list]{min-height:1.7rem;}" in CSS
    projects = read("js/features/knowledge/projects.js")
    assert "rememberedCount('projects', 1)" in projects
    assert "rows.slice(0, 6)" in projects


def test_touch_fields_16px():
    assert "@media (pointer:coarse){\n  input,select,textarea{font-size:var(--text-input-mobile);}" in CSS
