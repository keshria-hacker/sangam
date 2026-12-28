"""FIX12-CHATBOX pins: scroll button off the composer, narrow-desktop
composer, centred welcome, one message reading size, quiet meta.

Measured before/after in docs/planning/fix12/FIX12-CHATBOX.md
(real backend + Chromium, internal screenshots only).
"""
import gzip
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
CSS = (FE / "css/style.css").read_text(encoding="utf-8")
HTML = (FE / "index.html").read_text(encoding="utf-8")
CHAT_JS = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
SCROLL_JS = (FE / "js/features/chat/autoscroll.js").read_text(
    encoding="utf-8")
SECTION = CSS[CSS.index("/* FIX12-CHATBOX"):] + (FE / "css/surfaces.css").read_text(encoding="utf-8")


def test_scroll_button_floats_above_composer():
    # Was bottom:14px of the chat view: measured over the composer,
    # covering Format. CSS rests it above the composer and JS tracks
    # the composer-wrap height as chips/follow-ups/multiline grow it.
    assert ".scroll-bottom-btn{bottom:calc(100px + var(--space-6));}" \
        in SECTION
    assert "composerWrap.offsetHeight + 12" in SCROLL_JS
    assert "composerResize?.disconnect();" in SCROLL_JS


def test_narrow_desktop_composer_no_dead_space_send_in_corner():
    # 700px composer was 144px with ~50px dead; 481-640px Send sat
    # mid-row with Format + meta to its right, model pill 292px wide.
    assert "@media (min-width:641px) and (max-width:760px){" in SECTION
    assert "@media (min-width:481px) and (max-width:640px){" in SECTION
    assert ".composer-controls{min-height:0;}" in SECTION
    assert "order:8;}" in SECTION  # Send last again at 481-640
    assert ".composer-controls .model-selector{flex:0 1 auto;" in SECTION
    # Plain "Sends to X" duplicate steps aside; warnings never do.
    assert ".composer-provider:not(.has-warning){display:none;}" in SECTION
    assert "providerNotice.classList.toggle('has-warning'," in CHAT_JS
    # P51B87-B: FIX30-A later added a deliberate 401-480px
    # one-row phone band inside this section, Send still last.
    assert "@media (min-width:401px) and (max-width:480px){" in SECTION


def test_welcome_centred_and_suggestions_two_across():
    assert (".chat-scroll:has(.welcome-screen:not(.hidden)) "
            ".chat-column{") in SECTION
    assert "justify-content:center;}" in SECTION
    assert ".suggestion-grid{grid-template-columns:1fr 1fr;}" in SECTION
    assert ".welcome-screen h1{line-height:1.2;}" in SECTION
    # "Explain simply" carried the Tune sliders glyph.
    assert re.search(r'fa-lightbulb" aria-hidden="true"></i>\s*'
                     r'<span data-i18n="suggestion_explain">', HTML)


def test_one_message_reading_size_and_document_headings():
    # User bubble was 13.1px against 16px assistant prose / 14px box.
    assert (".msg.user .msg-content{\n"
            "  font-size:calc(var(--text-base) * var(--font-scale));"
            in SECTION)
    assert "max-width:min(75%,40rem);" in SECTION
    # h2 measured 32px over a 16px body.
    assert ".assistant-response h2{font-size:var(--text-chat-h2);}" in SECTION  # tokenised FIX13 seam, same 1.375rem
    assert ".assistant-response h1{font-size:var(--text-chat-h1);}" in SECTION  # tokenised FIX13 seam, same 1.625rem


def test_quiet_meta_and_compact_menus():
    assert (".composer-meta .token-counter{background:transparent;"
            "border-color:transparent;}") in SECTION
    assert ".token-counter[hidden]{display:none;}" in SECTION
    # Lone "~0 tokens" hides; context/cost/warnings still show.
    assert ("tokenCounter.hidden = draftTokens === 0 "
            "&& details.length === 1;") in CHAT_JS
    assert (".slash-menu,.trigger-menu{right:auto;"
            "width:min(560px,100%);") in SECTION
    assert ".file-chip{max-width:280px;}" in SECTION
    assert ".file-chip-info{flex:1 1 auto;}" in SECTION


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
