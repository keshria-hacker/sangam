"""Round K lane E: phone drawer/nav, accessibility, speed, pins.

Real-Chromium evidence (isolated backend, phone 390x844 touch +
desktop 1366, light/dark): drawer open/tap/scrim/Escape/Tab-trap/
focus-return clean; every settings category scanned at 390px for
unnamed controls, sub-24px targets and AA contrast (all clean);
menus (model/More/format/profile) focus + Escape clean; reduced
motion honoured; colour-vision palettes all >=4.5:1 on paper/ink
grounds (computed). Three genuine defects reproduced and fixed:

1. Composer targets stepped 44->40px at <=380px, so common 360px
   phones (and "Larger touch areas" accessibility mode at any
   <=380px width) got 40px targets. Measured: 44px fits one row at
   341-380px (360px: Send ends at 345px); the 40px step now applies
   only at <=340px, and accessibility mode keeps 44px there by
   wrapping the row instead of shrinking targets.
2. Pre-existing design-token violations (test_design_tokens red on
   the base): 18px/6px spacing literals migrated to --space-9/
   --space-3; the slide-present bar hex is allowlisted with its
   justification (theme-independent black scrim).
3. Speed: create/document_drafts.js (1,266 B gz) rode first load via
   static imports in auth.js and tabs.js although it is only needed
   after sign-in / when closing a workspace. Both now lazy-load it
   (one ordered promise in auth; closeTabs was already async).
   First load 454,944 -> 454,252 B gz (headroom 56 -> 748 B,
   budget 455,000 unchanged); exact pins re-pinned to the measured
   number with the reason in each pin comment.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "mainfiles/frontend"
CSS = (FRONTEND / "css/style.css").read_text(encoding="utf-8")
SURFACES = (FRONTEND / "css/surfaces.css").read_text(encoding="utf-8")
AUTH = (FRONTEND / "js/features/auth/auth.js").read_text(encoding="utf-8")
TABS = (FRONTEND / "js/features/tabs/tabs.js").read_text(encoding="utf-8")


def test_composer_44px_until_340_and_accessibility_always():
    # Gaps close and the model pill may narrow at <=380px, but the
    # 40px target step is confined to <=340px.
    assert "@media (max-width:380px){" in CSS
    # The 380px block itself no longer shrinks targets.
    block380 = CSS.split("/* 2. <=380px:", 1)[1].split("/* 3.", 1)[0]
    # The 40px step sits inside the <=340px block, after its opener.
    assert block380.index("@media (max-width:340px){") \
        < block380.index("width:40px")
    assert "width:40px;min-width:40px;height:40px;min-height:40px;" \
        in block380
    # Accessibility mode never shrinks: 44px + wrap at <=340px.
    assert 'body[data-pref-accessibility-mode="true"]' \
        ' .composer-controls:has(>[data-format-toggle]){\n' \
        '    flex-wrap:wrap;}' in block380
    assert 'body[data-pref-accessibility-mode="true"]' \
        ' .composer-controls:has(>[data-format-toggle])' \
        ' :is(.icon-btn,.send-btn){' in block380
    assert "width:44px;min-width:44px;height:44px;min-height:44px;" \
        in block380


def test_design_token_literals_migrated():
    assert ".tab-active span{padding-right:var(--space-9)}" in CSS
    assert "padding-right:18px" not in CSS
    assert ".sp-jump-links{display:flex;flex-wrap:wrap;" \
        "gap:var(--space-3);margin:var(--space-3) 0}" in SURFACES


def test_document_drafts_lazy_not_first_load():
    # No static import in either first-load module...
    assert "from '../create/document_drafts.js'" not in AUTH
    assert "from '../create/document_drafts.js'" not in TABS
    # ...only dynamic imports on the paths that need it.
    assert "import('../create/document_drafts.js')" in AUTH
    assert "await import('../create/document_drafts.js')" in TABS
    # Auth init/disable stay ordered on one shared promise.
    assert "_documentDrafts ??= import('../create/document_drafts.js')" \
        in AUTH
