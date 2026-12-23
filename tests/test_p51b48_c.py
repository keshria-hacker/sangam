"""P51B48-C: global heading voice covered h2/h3/h4 only; bare
h1/h5/h6 (43 h5 templates) leaked browser-default sizes.
Token sizes now; surface rules still win (more specific)."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def test_heading_voice_complete():
    css=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    for kept in ("h1{font-size:var(--text-display)",
                 "h5{font-size:var(--text-sm)",
                 "h6{font-size:var(--text-meta)",
                 "h2{font-size:var(--text-title)",
                 ".assistant-response h5{font-size:var(--text-chat-h5);}"):
        assert kept in css,kept
