"""P51B44-C: --text-md was used (surfaces .lib-tools h3) but
defined nowhere, so that heading fell back to inherited size."""
import re
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
STYLE=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
SURF=(ROOT/"mainfiles/frontend/css/surfaces.css").read_text(encoding="utf-8")
def test_text_md_defined():
    assert "var(--text-md)" in SURF
    assert re.search(r"--text-md\s*:\s*var\(--text-base\)",STYLE)
    assert "P51B44-C" in STYLE
