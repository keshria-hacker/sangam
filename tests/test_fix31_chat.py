"""FIX31-A pins: composer menus stay on-screen in short windows,
431-640px menu widths.

Geometry proven by tests/e2e/probe_fix31_chat.py +
probe_fix31b_chat.py (before) and probe_fix31c_chat.py +
probe_fix31d_chat.py (after) — real backend + Chromium, internal
shots only. Measured before: model menu y=-40 at 1440x500 (focused
search cut off), More menu flipped down to bottom 837 in a 500px
window (rows unreachable), both stranded after resize-while-open,
slash menu clipped at 450px tall, model menu 602px wide at 640px
snapping to 360px at 641px. After: every menu y>=8, capped to the
space above its anchor and scrolling inside; phone 390 composer
374x134, model sheet 352px, More 358x298 unchanged.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
STYLE = (FE / "css/style.css").read_text(encoding="utf-8")
CHAT = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
MODELS = (FE / "js/features/models/models.js").read_text(encoding="utf-8")
SLASH = (FE / "js/features/composer/slash.js").read_text(encoding="utf-8")
TRIGGERS = (FE / "js/features/composer/triggers.js").read_text(encoding="utf-8")


def test_brace_balanced():
    clean = re.sub(r"/\*.*?\*/", "", STYLE, flags=re.S)
    assert clean.count("{") == clean.count("}")


def test_model_menu_capped_to_anchor_space():
    block = MODELS[MODELS.index("function fitModelDropdown()"):]
    block = block[:block.index("export function openModelDropdown()")]
    # Cap is the anchor bottom minus margin, never the dvh guess.
    assert "Math.max(160, Math.min(440," in block and "bottom - 14" in block
    assert "classList.contains('open')" in block
    # Resize while open re-fits instead of stranding the menu.
    assert "window.addEventListener('resize', fitModelDropdown);" in MODELS
    open_block = MODELS[MODELS.index("export function openModelDropdown()"):]
    assert "fitModelDropdown();" in open_block[:2000]


def test_more_menu_flips_only_when_below_has_more_room():
    block = CHAT[CHAT.index("FIX31-A: flip down only"):]
    block = block[:block.index("composer-more-left")]
    assert "if (below > above && below >= 160)" in block
    assert "more.style.maxHeight = `${Math.max(140, above)}px`;" in block
    assert "more.style.maxHeight = '';" in block


def test_slash_and_trigger_menus_capped_above_composer():
    for src in (SLASH, TRIGGERS):
        assert "composer.getBoundingClientRect().top - 16" in src
        assert "Math.max(120, Math.min(320," in src


def test_menu_widths_431_to_640():
    block = STYLE[STYLE.index("@media (min-width:431px) and (max-width:640px){"):]
    block = block[:block.index("\n}\n")]
    assert ".model-dropdown{right:auto;width:min(360px,calc(100vw - 24px));}" in block
    fine = STYLE[STYLE.index(
        "@media (min-width:431px) and (max-width:640px) and (pointer:fine){"):]
    fine = fine[:fine.index("\n}\n")]
    assert ".composer-more{grid-template-columns:minmax(0,1fr);" in fine
    assert "width:min(320px,94vw)" in fine
    # Phones <=430 keep their sheet: no rule reaches them.
    assert "max-width:430px" not in block + fine
