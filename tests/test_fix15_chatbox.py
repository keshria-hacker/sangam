"""FIX15-CHATBOX pins: premium reference composer perfection.

Measured before/after in docs/planning/fix15/FIX15-CHATBOX.md
(real backend + Chromium, internal shots only).
"""
import gzip
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
CSS = (FE / "css/style.css").read_text(encoding="utf-8")
HTML = (FE / "index.html").read_text(encoding="utf-8")
SECTION = CSS[CSS.index("/* FIX15-CHATBOX"):]
SURFACES = (FE / "css/surfaces.css").read_text(encoding="utf-8")  # RBA-F


def test_breathing_room_and_one_axis():
    # Padding 8px / insets 9px cramped and asymmetric; three left
    # axes inside one box (9/17/21px). 12px sides, one 21px axis,
    # density choices keep their own padding.
    assert ('body:not([data-pref-composer-density="compact"])'
            ':not([data-pref-composer-density="roomy"]) .composer{'
            in SECTION)
    assert "padding:var(--space-5) var(--space-6) var(--space-5);" \
        in SECTION
    assert ".chat-temporary-banner,.chat-queue,.chat-background-bar," \
        in SECTION
    assert ".file-chips{padding-inline:var(--space-4);}" in SECTION
    assert ".format-bar{padding-inline:var(--space-4);}" in SURFACES
    # Phone layout the owner called okay stays out of the rules.
    assert "@media (min-width:641px){" in SECTION


def test_input_type_and_token_rhythm():
    # Typed words were 14px under 16px replies; token pill was a
    # 24px float in the 36px row, 4px from Send.
    # P51B95-G: 15px floor tokenised as --cmp-min (15px).
    assert ("font-size:max(var(--cmp-min),calc(var(--text-base) "
            "* var(--font-scale)));" in SECTION)
    assert "--cmp-min:15px;" in CSS
    assert ".composer-meta .token-counter{min-height:36px;" in SECTION
    assert ".file-chip{background:var(--bg-surface);" in SECTION


def test_one_icon_scale_and_quiet_focus():
    # Chevron 9px / pill glyph 11px / attach+Send 13px in one row;
    # focus was accent border + ring + shadow (heavy frame).
    assert (".composer-controls>.pill-control>i:first-child"
            "{font-size:var(--text-sm);}" in SECTION)
    assert ".composer-controls .send-btn i," in SECTION
    # P51B95-G: 15px icon size tokenised as --text-base (15px*u).
    assert "font-size:var(--text-base);}" in SECTION
    assert "--text-base:calc(15px*var(--u));" in CSS
    assert (".composer:focus-within{border-color:"
            "var(--border-control,var(--border-strong));}" in SECTION)


def test_mic_beside_send_phone_order_restored():
    # Dictation sat left of More (random middle); references put
    # mic in the right cluster with Send. DOM order = tab order;
    # phone visual order restored exactly.
    controls = HTML[HTML.index('<div class="composer-controls">'):]
    # P51B87-B: meta (provider/token, pushes right) now sits
    # before More in DOM/tab order; mic stays in the right
    # cluster immediately before Send (B85-B probe).
    order = [controls.index(marker) for marker in (
        'id="modelSelectorBtn"', 'id="attachBtn"', 'id="sourcesBtn"',
        'class="composer-meta"', 'id="composerMoreBtn"',
        'id="micBtn"', 'id="sendBtn"')]
    assert order == sorted(order)
    # P51B87-B: order juggling replaced by margin-inline-start
    # auto on the mic, pushing mic+Send to the right cluster.
    assert ".composer-controls #micBtn{margin-inline-start:auto}" in SECTION


def test_workspace_composer_same_standard():
    # Split composer: 40/34px text-row buttons, mixed control
    # heights. One 36px height, same as the main composer.
    assert ".chat-workspace .composer-row .composer-attach," in SECTION
    assert "width:36px;height:36px;flex:0 0 auto;" in SECTION
    assert ".chat-workspace .composer-controls .btn-secondary," \
        in SECTION


def test_first_load_budget():
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    files = list(seen) + [FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in files)
    assert source_gz <= 455_000, source_gz
