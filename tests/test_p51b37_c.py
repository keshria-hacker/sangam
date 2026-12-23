"""P51B37-C: high-contrast pins --bg-secondary/--surface-raised
dark (#0d0d0d/#141414); inside a light code block they kept that
dark ground under flipped text. Flipped now, both directions."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
CSS=(ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
def test_secondary_raised_flip():
    assert "--bg-secondary:#F8F3E8;--surface-raised:#FCF9F1; /* P51B37-C */" in CSS
    assert "--bg-secondary:#23201B;--surface-raised:#2A2620;" in CSS
    assert CSS.index("P51B36-C")<CSS.index("P51B37-C")
