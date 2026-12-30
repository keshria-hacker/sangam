"""P51B59-C: bare meter kept UA fixed width/default accent,
sup/sub shifted line height; capped/token now. B58 comment
shortened (first-load reclaim), svg rule kept."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def test_default_leak_closed():
    css=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    assert "meter{accent-color:var(--accent); max-width:100%;}" in css
    assert "sup,sub{font-size:var(--text-xs); line-height:0;}" in css
    assert "svg{max-width:100%;}" in css
