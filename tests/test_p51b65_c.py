"""P51B65-C: bare dialog kept UA white/CanvasText/border;
theme surface now. B64 comment shortened (reclaim), i/em rule kept."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def test_default_leak_closed():
    css=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    assert "dialog{color:inherit; background:var(--bg-elevated); border:1px solid var(--border-soft);}" in css
    assert "i,em{font-style:normal;}" in css
    assert "b,strong{font-weight:600;}" in css
