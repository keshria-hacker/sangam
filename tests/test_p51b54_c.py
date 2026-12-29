"""P51B54-C: bare mark leaked UA yellow-on-black highlight."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def test_default_leak_closed():
    css=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    for kept in ("mark{background:color-mix(in srgb, var(--accent) 28%, transparent); color:inherit;}",
                 ".citation-passage-dialog .passage-view mark{"):
        assert kept in css + (ROOT/"mainfiles/frontend/css/surfaces.css").read_text(encoding="utf-8"), kept
