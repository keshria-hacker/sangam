"""P51B50-C: bare blockquote/hr/fieldset leaked browser
defaults (40px margins, groove hr, min-content fieldset).
Reset/token now; assistant/tool surfaces still win."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def test_default_leak_closed():
    css=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    for kept in ("blockquote{margin:0;}","hr{border:0;",
                 "fieldset{min-inline-size:0; border:0; margin:0; padding:0;}",
                 ".assistant-response blockquote {",
                 ".tool-tab-body fieldset{"):
        assert kept in css,kept
