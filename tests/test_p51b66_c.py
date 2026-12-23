"""P51B66-C: bare fieldset kept UA groove border/margin/padding;
theme reset now. B65 comment shortened (reclaim), dialog rule kept."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def test_default_leak_closed():
    css=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    assert "fieldset{min-inline-size:0; border:0; margin:0; padding:0;}" in css
    assert "dialog{color:inherit; background:var(--bg-elevated); border:1px solid var(--border-soft);}" in css
