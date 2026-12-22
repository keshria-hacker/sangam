"""P51B123-I cosmetic round 4: raw-accent icon/badge mark pins.

Probe: tests/e2e/probe_p51b123_i_cosmetic.py (1280+390; pale/black
custom accents + amber preset, chat/home icon contrast, one fixture
element per swept selector, overflow/clipped/emoji0). Before the
sweep real icons measured 1.03-1.21:1 and fixture marks 1.02:1;
after, every mark clears 3:1 and badge words clear 4.5:1.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
SURF = (ROOT / "mainfiles/frontend/css/surfaces.css").read_text(encoding="utf-8")
ALL = CSS + SURF


def test_no_raw_accent_foreground_colour():
    # Every color: declaration that named the accent (or its soft
    # shift, only 10 lightness points from the raw value) now takes
    # the guarded --accent-text mix from P51B122-I.
    assert not re.search(r"(?<![-\w])color:\s*var\(--accent(?:-soft)?\)", ALL)
    assert ALL.count("var(--accent-text)") >= 80


def test_icon_and_badge_rules_take_accent_text():
    for rule in (".tab-active i{color:var(--accent-text);}",
                 ".suggestion-card i{color:var(--accent-text);",
                 ".home-card > i { font-size: var(--text-heading); "
                 "color: var(--accent-text); }",
                 ".badge.cat-engineering{background:rgba(var(--accent-rgb),.15); "
                 "color:var(--accent-text);}",
                 ".auth-link-btn{background:none;border:none;"
                 "color:var(--accent-text);",
                 ".sg-more-btn{"):
        assert rule in ALL, rule
    assert "color:var(--accent-text);font-size:var(--text-sm);" in SURF
    assert ".sp-cat.active i{color:var(--accent-text);}" in SURF
    assert ".create-new-menu button i{width:18px; color:var(--accent-text);}" in SURF


def test_lone_state_marks_and_strokes_take_accent_text():
    for rule in (".thinking-dot{width:7px; height:7px; border-radius:50%; "
                 "background:var(--accent-text);",
                 ".composer-more-dot{width:7px;height:7px;border-radius:50%;"
                 "background:var(--accent-text);",
                 ".stream-cursor{display:inline-block;",
                 ".chart-line-series{fill:none;stroke:var(--accent-text);",
                 ".chart-line-point{fill:var(--accent-text);}",
                 ".chart-bar{position:absolute;top:2px;bottom:2px;"
                 "background:var(--accent-text);",
                 ".switch input:checked + .switch-track{"
                 "background:var(--accent-text);}",
                 ".toast.info .toast-bar{background:var(--accent-text);}",
                 ".composer-textarea{caret-color:var(--accent-text);}"):
        assert rule in ALL, rule
    assert ".sp-changed-dot{width:8px; height:8px; border-radius:var(--radius-pill); " \
           "background:var(--accent-text);" in SURF
    assert ".cd-node{fill:var(--bg-elevated); stroke:var(--accent-text);" in SURF
    assert "background:var(--accent-text);\n  border-color:var(--accent-text);" in CSS \
        or "li.thinking-step-active .thinking-step-icon{background:var(--accent-text);" in CSS


def test_accent_grounds_under_on_accent_stay_raw():
    # The user's chosen accent remains the primary-action ground;
    # derived --on-accent text on it was measured readable in
    # P51B122-I (kept-primary/count/badge in the probe fixture).
    for rule in (".btn-primary{\n  background:var(--accent); color:var(--on-accent);",
                 ".new-chat-btn{",
                 "background:var(--accent); color:var(--on-accent); border:none; "
                 "border-radius:var(--radius-10);",
                 ".sp-cat-count{margin-left:auto; background:var(--accent); "
                 "color:var(--on-accent);",
                 ".studio-preview-badge{background:var(--accent); "
                 "color:var(--on-accent);"):
        assert rule in ALL, rule


def test_accent_text_token_unchanged():
    assert ("--accent-text:color-mix(in srgb,var(--accent) 30%,"
            "var(--text-primary));") in CSS
