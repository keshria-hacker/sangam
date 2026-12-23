"""P51B56-C: bare img/video leaked intrinsic-size default."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def test_default_leak_closed():
    css=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    assert "img,video{max-width:100%; height:auto;}" in css
