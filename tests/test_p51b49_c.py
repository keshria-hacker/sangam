"""P51B49-C: h5/h6 margins, bare figure/dl/dd margins and
off-token small leaked browser defaults (43 h5, bare figures
in motion/eval templates). Token/reset now; surfaces win."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def test_default_leak_closed():
    # RAC-F: analytics CSS lives in the deferred surfaces sheet now.
    css=((ROOT/"mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
         +(ROOT/"mainfiles/frontend/css/surfaces.css").read_text(encoding="utf-8"))
    for kept in ("h1,h2,h3,h4,h5,h6{font-family:var(--font-display);margin:0;",
                 "figure,dl{margin:0;}",
                 "dd{margin-inline-start:0;}",
                 "small{font-size:var(--text-xs);}",
                 ".tune-help dl{margin:",".analytics-usage dd{"):
        assert kept in css,kept
