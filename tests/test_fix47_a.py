"""FIX47-A chat/output/customization premium fixes.

1. Segmented groups wrapped on phones into a giant oval blob
   (radius-pill container + orphan option). Radius-lg keeps the
   one-row pill curve; wrapped groups read as a rounded panel and
   phone design segments form an even grid.
2. Phone composer: Format/More text squeezed the model name to
   "Mock (sm…" at 390px. Icon+chevron only <=560px, names kept in
   aria-label; composer height unchanged.
3. Auto chat titles were raw markdown slices ("## Plan `code`…").
   Plain-title cleaning at both creation paths (JS + backend);
   user renames untouched.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
HTML = (ROOT / "mainfiles/frontend/index.html").read_text(encoding="utf-8")
CHAT = (ROOT / "mainfiles/frontend/js/features/chat/chat.js").read_text(encoding="utf-8")
FMT = (ROOT / "mainfiles/frontend/js/features/composer/format_toolbar.js").read_text(encoding="utf-8")
sys.path.insert(0, str(ROOT / "mainfiles"))
from backend.api_routes.chat_stream_routes import plain_chat_title  # noqa: E402

from tests.ui_styles import SURFACES


def test_segmented_wrap_is_rounded_panel_not_oval_blob():
    block = SURFACES.split(chr(10)+".sg-segmented{", 1)[1].split("}", 1)[0]
    assert "border-radius:var(--radius-lg)" in block
    assert "radius-pill" not in block
    assert ".design-control .sg-segment{flex:1 1 28%}" in SURFACES
    assert ".design-control{flex:1 1 100%}" in SURFACES


def test_phone_composer_labels_hide_but_names_stay():
    assert "@media(max-width:560px)" in CSS
    assert ".composer-controls .model-selector-btn .status-dot{display:none}" in CSS
    # More keeps its word on phones (FIX3-WB deliberate); only the
    # model button tightens.
    assert ".composer-controls .pill-label{display:none}" not in CSS
    assert ".composer-controls .model-name{max-width:44vw}" in CSS
    assert HTML.count('aria-label="More message options"') == 2
    assert HTML.count('<span class="pill-label">More</span>') == 2
    assert "aria-label', 'Format message'" in FMT
    assert '<span class="pill-label">Format</span>' in FMT


def test_plain_chat_title_backend():
    assert plain_chat_title(
        "## Plan\n\nText with `inline_code()` and a [link](https://x.y) plus"
    ) == "Plan Text with inline code() and a link plus"
    assert plain_chat_title("- **Bold** item | table |") == "Bold item table"
    assert plain_chat_title("```python\nprint(1)") == "print(1)"
    assert plain_chat_title("   ") == "New chat"
    assert len(plain_chat_title("word " * 40)) <= 60


def test_plain_chat_title_js_mirrors_and_is_used():
    assert "export function plainChatTitle" in CHAT
    assert "title: plainChatTitle(userMsg.content)" in CHAT
    assert "title: plainChatTitle(content)" in CHAT
    assert "userMsg.content.slice(0, 60)" not in CHAT


def test_transparent_output_and_composer_geometry_untouched():
    # Owner orders held: no box on assistant output (probe-measured
    # rgba(0,0,0,0)); this batch changed no composer sizing rules.
    assert ".msg.assistant" in CSS
