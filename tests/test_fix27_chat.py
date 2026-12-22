"""FIX27-A pins: menu no-results hints, whitespace token, window
drag guard, edit auto-grow, message-menu placement/fade, focus
returns (scroll-to-latest, regenerate).

Geometry proven by tests/e2e/probe_fix27_chat.py +
probe_fix27b_chat.py + probe_fix27c_chat.py (before) and
probe_fix27d_chat.py (after) — real backend + Chromium,
1440/1280x480/641/768/900/390, internal shots only.
Measured before at 1440x900: "/zzzzqq", "@zzzzqq" and ":zzzzqq"
closed their menus silently and Enter sent the raw token (the $
menu already showed a hint row); whitespace alone showed a
"~1 token" pill beside Send's "type something first"; a file
dragged over the chat surface was not prevented outside the
composer box (dragover/drop defaultPrevented=false on body and
#chatScroll), so a missed drop opened the file and left Sangam;
the message-edit box was a fixed 80px slot for a 440px-tall
20-line edit; the user message More menu bottom (753px) slid
behind the composer top (748px) and the bottom fade masked the
last row of menus that fit whole (user menu scroll 250/250) and
of the assistant menu scrolled to its end; scroll-to-latest and
Regenerate both dropped keyboard focus to <body>.
Phone composer 374x134 before and after.
"""
import gzip
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
STYLE = (FE / "css/style.css").read_text(encoding="utf-8")
CHAT = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
MSG = (FE / "js/features/chat/message_view.js").read_text(encoding="utf-8")
AUTO = (FE / "js/features/chat/autoscroll.js").read_text(encoding="utf-8")
SLASH = (FE / "js/features/composer/slash.js").read_text(encoding="utf-8")
TRIG = (FE / "js/features/composer/triggers.js").read_text(encoding="utf-8")


def test_brace_balanced():
    clean = re.sub(r"/\*.*?\*/", "", STYLE, flags=re.S)
    assert clean.count("{") == clean.count("}")


def test_slash_no_results_hint_not_sent():
    assert "label: 'No matching command', disabled: true" in SLASH
    assert "Esc closes — Enter then sends your message as written" in SLASH
    # Enter on the hint neither runs nor falls through to send.
    assert "if (!command || command.disabled) return;" in SLASH


def test_trigger_no_results_hints():
    assert "label: 'No matching model', kind: 'model', disabled: true" in TRIG
    assert "label: 'No matching emoji', kind: 'emoji', disabled: true" in TRIG
    # Disabled hint rows never run (FIX19 rule, kept).
    assert "if (!item || !current || item.disabled) return;" in TRIG


def test_menu_fade_only_when_more_below():
    for src in (SLASH, TRIG, MSG):
        assert "menu-more-below" in src
        assert "scrollHeight - menu.scrollTop - menu.clientHeight > 4" in src
    assert ".slash-menu.menu-more-below,.trigger-menu.menu-more-below," \
        "\n.msg-more-menu.menu-more-below{" in STYLE
    # The unconditional fades are gone from these three menus.
    slash_block = STYLE[STYLE.index(".slash-menu,.trigger-menu{border-radius"):]
    slash_block = slash_block[:slash_block.index(".slash-item{")]
    assert slash_block.count("mask-image") == 1
    assert "menu-more-below" in slash_block


def test_whitespace_draft_has_no_token_estimate():
    assert "const draftTokens = draft.trim() ? estimateTextTokens(draft) : 0;" \
        in CHAT


def test_window_drag_guard_attaches_on_chat_surface_only():
    block = CHAT[CHAT.index("const chatView = composerEl?.closest('.chat-view');"):]
    block = block[:block.index("signal.addEventListener('abort', clearFileDrag")]
    assert "document.addEventListener('dragover'" in block
    assert "document.addEventListener('drop'" in block
    assert block.count("event.preventDefault();") == 2
    # Composer drops keep their own handler (no double attach);
    # other surfaces' drop zones are never hijacked.
    assert "&& !composerEl?.contains(event.target)" in block
    assert "if (onChat) handleFileSelection(event.dataTransfer.files);" in block


def test_edit_box_grows_with_text_capped():
    assert "const growEdit = () => {" in MSG
    assert "Math.min(Math.max(ta.scrollHeight, 80), 220)" in MSG
    block = MSG[MSG.index("const growEdit"):]
    assert "growEdit();" in block[:block.index("async function doSave")]


def test_message_menu_bounded_by_composer_top():
    block = MSG[MSG.index("const syncMenuFade"):]
    block = block[:block.index("const dismiss = () => {")]
    assert "composer.getBoundingClientRect().top - 8" in block
    assert "const up = natural > below && above > below;" in block
    assert "menu.style.maxHeight = `${Math.max(120," in block
    # The viewport-only flip that slid behind the composer is gone.
    assert "rect.bottom + menu.offsetHeight + 12 > window.innerHeight" \
        not in MSG


def test_scroll_to_latest_and_regenerate_keep_focus():
    assert "document.activeElement === scrollBottomBtn" in AUTO
    assert "'[data-chat-field=\"messageInput\"], #messageInput')?.focus();" \
        in AUTO
    block = CHAT[CHAT.index("function regenerate(response) {"):]
    block = block[:block.index("function restoreAudioDraft")]
    # Focus lands only after every refusal has returned.
    assert block.index("elements.messageInput?.focus();") > \
        block.index("Original model unavailable")
    assert block.index("elements.messageInput?.focus();") < \
        block.index("runGeneration({ ...options, replaceResponse")


def test_first_load_stays_under_budget():
    # Budget 455,000 unchanged; merged FIX26 seam measured 453,623.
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
    assert source_gz < 455_000, source_gz
