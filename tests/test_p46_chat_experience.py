"""P46-CHAT: real streaming, one expandable Thinking panel, calm chat.

Abhishek's Phase 44 laptop retest: reply arrived all at once after
29.9s, "Thinking..." plus animated dots (double animation), Thinking
not expandable, provider counters in the header, cluttered toolbar
and composer, broken avatar, floating failure link, wasted space.
"""
import asyncio
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


class _HttpxLikeResponse:
    """Mimics httpx 0.27 aiter_bytes: a chunk_size buffers decoded
    bytes until that many accumulate (ByteChunker); None yields each
    network chunk as it arrives."""

    def __init__(self):
        self.release_second = asyncio.Event()
        self.requested_chunk_size = "unset"

    async def aiter_bytes(self, chunk_size=None):
        self.requested_chunk_size = chunk_size
        first = b'{"message":{"content":"Hello"}}\n'
        second = b'{"message":{"content":" world"},"done":true}\n'
        if chunk_size is None:
            yield first
            await self.release_second.wait()
            yield second
        else:
            # ByteChunker: nothing is yielded until chunk_size bytes
            # accumulate or the stream ends.
            buffer = first
            await self.release_second.wait()
            buffer += second
            yield buffer


def test_provider_lines_stream_before_reply_finishes():
    """The first provider line must reach the caller while the reply
    is still generating — not buffered until 64 KiB or EOF."""
    from backend.providers.base import iter_bounded_lines

    async def run():
        response = _HttpxLikeResponse()
        lines = iter_bounded_lines(response, 1024 * 1024)
        first = await asyncio.wait_for(anext(lines), timeout=2)
        assert "Hello" in first
        response.release_second.set()
        rest = [line async for line in lines]
        assert any("world" in line for line in rest)

    asyncio.run(run())


def test_chat_stream_sse_declares_no_buffering():
    routes = (ROOT / "mainfiles/backend/api_routes/chat_stream_routes.py").read_text(
        encoding="utf-8")
    assert "X-Accel-Buffering" in routes
    assert "no-cache" in routes


def test_structured_fallback_text_streams_with_directive_holdback():
    """A model without native tools must still stream its prose; only
    a possible sangam-tool directive tail is held back."""
    from backend.tools.structured_fallback import streamable_prefix

    assert streamable_prefix("Hello wor", "") == "Hello wor"
    # Partial fence opener at the tail is held back.
    assert streamable_prefix("Hello\n``", "") == "Hello\n"
    assert streamable_prefix("Hello\n```sanga", "") == "Hello\n"
    # An open directive block is never streamed.
    assert streamable_prefix(
        'Hi\n```sangam-tool\n{"tool": "x"', "") == "Hi\n"
    # Already-emitted text is not re-emitted.
    assert streamable_prefix("Hello world", "Hello ") == "world"
    # A closed non-directive fence streams whole.
    text = "```python\nprint(1)\n```\nDone"
    assert streamable_prefix(text, "") == text


def test_one_expandable_thinking_panel_no_double_animation():
    chat = _read("js/features/chat/chat.js")
    view = _read("js/features/chat/message_view.js")
    # No typing dots beside the Thinking label.
    assert "typing-indicator" not in chat
    # One expandable panel with live status lines.
    assert "msg-thinking" in view
    assert "<details" in view
    assert "addThinkingStatus" in view
    # Expand/collapse choice is remembered.
    assert "sangam-thinking-open" in view


def test_avatar_photo_url_is_real_and_falls_back_to_initials():
    view = _read("js/features/chat/message_view.js")
    assert 'src="${escapeHtml' not in view  # literal ${...} broke the img
    assert "msg-avatar-initials" in view
    # FIX6-SEC: fallback is a delegated capture-phase error
    # listener, not an inline onerror handler.
    assert "onerror=" not in view
    assert "msg-avatar-photo" in view and "dataset.fallback" in view


def test_provider_counters_leave_the_chat_header():
    html = _read("index.html")
    strip = html[html.index('id="approvalStrip"'):html.index('id="chatView"')]
    assert "data-plan-pill" not in strip
    # The counters still exist, in a quiet menu.
    assert "data-plan-pill" in html


def test_composer_extras_behind_one_more():
    html = _read("index.html")
    main = html[html.index('id="composer"'):html.index('id="chatWorkspaceTemplate"')]
    more = main[main.index('id="composerMore"'):]
    for control in ('id="modeBtn"', 'id="toolsBtn"', 'id="tuneBtn"'):
        assert control in more, control
    # Model picker and More stay visible; send stays clear.
    controls = main[main.index('class="composer-controls"'):main.index('id="composerMore"')]
    assert 'id="modelSelectorBtn"' in controls
    assert 'id="composerMoreBtn"' in controls


def test_chat_space_is_tighter():
    css = _read("css/style.css")
    assert ".chat-column{max-width:var(--chat-max-w); margin:0 auto; padding:var(--space-6) var(--space-8) var(--space-4);}" in css
    assert ".messages{display:flex; flex-direction:column; gap:var(--space-9);" in css
