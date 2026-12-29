"""P51B43-C: --surface/--surface-muted were used (library form
inputs, learn hover) but defined nowhere, so those backgrounds
were transparent in both themes."""
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT=Path(__file__).resolve().parents[1]
CSS=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
def test_surface_vars_defined():
    assert "--surface:var(--bg-surface);" in CSS
    assert "--surface-muted:var(--bg-elevated-2);" in CSS
    assert "P51B43-C" in CSS
    assert "background:var(--surface)" in SURFACES
    assert "background:var(--surface-muted)" in SURFACES
