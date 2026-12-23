"""P51B62-C: bare dfn/var kept UA italic, samp UA mono stack,
u UA underline; reset/token now. B61 comment shortened
(first-load reclaim), abbr rule kept."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def test_default_leak_closed():
    css=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    assert "dfn,var{font-style:normal;}" in css
    assert "samp{font-family:var(--font-mono);}" in css
    assert "u{text-decoration:none;}" in css
    assert "abbr{text-decoration:none;}" in css
